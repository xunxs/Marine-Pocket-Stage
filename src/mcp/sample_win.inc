// One synchronous, read-only invocation. The bound project always supplies Media.
// Only the local folder picker can select one more root for this binding.
// Hold the directory chain and checked files with read sharing until the
// fixed Action exits. A later preview, verification or commit starts over.
namespace sample {
using Clock=std::chrono::steady_clock;
using Handle=std::unique_ptr<void,decltype(&CloseHandle)>;
constexpr const char *unavailable="ERR SAMPLE_UNAVAILABLE", *unsafe="ERR SAMPLE_UNSAFE",
                     *unreadable="ERR SAMPLE_UNREADABLE", *limit="ERR SAMPLE_LIMIT",
                     *bad="ERR INVALID_WAV", *clipLimit="ERR MEDIA_SCAN_LIMIT";

// A slash-delimited root-relative name, never a native path. Validate every
// component before opening anything, including device names in the middle.
static bool validPart(std::wstring_view part){
    if(part.empty() || part.size()>80 || part.front()==L' ' || part.back()==L' ')return false;
    std::wstring upper(part);
    for(auto &c:upper){
        if(c>=L'a' && c<=L'z')c-=32;
        else if(!(c>=L'A' && c<=L'Z') && !(c>=L'0' && c<=L'9') &&
                !(c>=0x3400 && c<=0x4dbf) && !(c>=0x4e00 && c<=0x9fff) &&
                std::wstring_view(L" _-+#()[]").find(c)==part.npos)return false;
    }
    return upper!=L"CON" && upper!=L"PRN" && upper!=L"AUX" && upper!=L"NUL" &&
        !(upper.size()==4 && upper[3]>=L'0' && upper[3]<=L'9' &&
          (upper.compare(0,3,L"COM")==0 || upper.compare(0,3,L"LPT")==0));
}
static bool validName(std::wstring_view name){
    if(name.size()<5 || name.substr(name.size()-4)!=L".wav")return false;
    name.remove_suffix(4);
    for(int depth=0;depth<=8;++depth){
        auto slash=name.find(L'/');
        if(!validPart(name.substr(0,slash)))return false;
        if(slash==name.npos)return true;
        name.remove_prefix(slash+1);
    }
    return false;
}

struct Sha256 {
    BCRYPT_HASH_HANDLE h=nullptr;
    explicit Sha256(BCRYPT_ALG_HANDLE alg){
        if(BCryptCreateHash(alg,&h,nullptr,0,nullptr,0,0)<0)h=nullptr;
    }
    ~Sha256(){if(h)BCryptDestroyHash(h);}
    bool add(BYTE *bytes,ULONG count){return h && BCryptHashData(h,bytes,count,0)>=0;}
    std::string finish(){
        BYTE bytes[32];
        if(!h || BCryptFinishHash(h,bytes,sizeof(bytes),0)<0)return {};
        const char digits[]="0123456789abcdef";
        std::string hex;
        for(BYTE b:bytes){hex+=digits[b>>4];hex+=digits[b&15];}
        return hex;
    }
};

// Windows x64, little-endian. Hash every byte, including metadata and RIFF
// padding. No PCM bytes, paths or file system identifiers are returned.
static const char *wav(HANDLE file,DWORD size,Sha256 &hash,Clock::time_point until,std::string &geometry){
    if(size<44)return bad;
    std::vector<BYTE> block(64*1024);
    auto p=block.data();
    auto read=[&](DWORD count)->const char*{
        if(Clock::now()>=until)return limit;
        DWORD got=0;
        if(!ReadFile(file,p,count,&got,nullptr) || got!=count)return unreadable;
        return hash.add(p,count) ? nullptr : unavailable;
    };
    auto word=[&](DWORD i){WORD x;std::memcpy(&x,p+i,2);return x;};
    auto dword=[&](DWORD i){DWORD x;std::memcpy(&x,p+i,4);return x;};
    if(auto err=read(12))return err;
    if(std::memcmp(p,"RIFF",4) || std::memcmp(p+8,"WAVE",4) || dword(4)!=size-8)return bad;

    DWORD stride=0,channels=0,hz=0,frames=0,chunks=0,fact=0;
    bool floating=false;
    for(DWORD left=size-12;left;){
        if(left<8)return bad;
        if(++chunks>1024)return limit;
        if(auto err=read(8))return err;
        DWORD n=dword(4),pad=n%2;
        if(n>left-8 || n+pad>left-8)return bad;
        left-=8+n+pad;
        bool audio=!std::memcmp(p,"data",4);
        if(!std::memcmp(p,"fmt ",4)){
            if(stride || (n!=16 && n!=18 && n!=40))return bad;
            if(auto err=read(n))return err;
            DWORD kind=word(0),bits=word(14);
            channels=word(2);hz=dword(4);stride=word(12);
            if(n==40){
                const BYTE suffix[]={0,0,16,0,128,0,0,170,0,56,155,113};
                if(kind!=65534 || word(16)!=22 || word(18)!=bits || std::memcmp(p+28,suffix,12))return bad;
                DWORD mapped=0;
                for(DWORD mask=dword(20);mask;mask&=mask-1)++mapped;
                if(mapped && mapped!=channels)return bad;
                kind=dword(24);
            }else if(n==18 && word(16))return bad;
            floating=kind==3;
            if((kind!=1 && !floating) || (bits!=32 && (floating || (bits!=16 && bits!=24))) ||
               !hz || (channels!=1 && channels!=2) || stride!=channels*bits/8 ||
               uint64_t(hz)*stride!=dword(8))return bad;
            continue;
        }
        if(audio){
            if(!stride || frames || !n || n%stride)return bad;
            frames=n/stride;
        }else if(!std::memcmp(p,"fact",4)){
            if(fact || n<4)return bad;
            if(auto err=read(4))return err;
            fact=dword(0);
            if(!fact)return bad;
            n-=4;
        }
        while(n){
            DWORD take=std::min<DWORD>(n,block.size());
            if(auto err=read(take))return err;
            if(audio && floating)for(DWORD i=0;i<take;i+=4)
                if((dword(i)&0x7f800000u)==0x7f800000u)return bad;
            n-=take;
        }
        if(pad)if(auto err=read(1))return err;
    }
    if(!frames || (fact && fact!=frames))return bad;
    geometry=std::to_string(size)+" "+std::to_string(channels)+" "+std::to_string(hz)+" "+std::to_string(frames);
    return nullptr;
}

// Timeline clips can be much longer than sampler hits. Preserve the native
// decoder's WAV support and bind every byte without loading the whole clip.
static const char *clipWav(HANDLE file,uint64_t size,Sha256 &hash,Clock::time_point until){
    if(size<44)return bad;
    std::vector<BYTE> block(std::min<uint64_t>(size,256*1024));
    for(uint64_t left=size;left;){
        if(Clock::now()>=until)return clipLimit;
        DWORD count=DWORD(std::min<uint64_t>(left,block.size())),got=0;
        if(!ReadFile(file,block.data(),count,&got,nullptr) || got!=count)return unreadable;
        if(left==size && (std::memcmp(block.data(),"RIFF",4) || std::memcmp(block.data()+8,"WAVE",4)))return bad;
        if(!hash.add(block.data(),count))return unavailable;
        left-=count;
    }
    return nullptr;
}

struct Object {
    Handle file{nullptr,CloseHandle};
    BY_HANDLE_FILE_INFORMATION info{};
    FILE_ID_INFO identity{};
    const char *open(const std::wstring &path,bool directory,DWORD share=FILE_SHARE_READ){
        auto expected=L"\\\\?\\"+path;
        HANDLE h=CreateFileW(expected.c_str(),GENERIC_READ,share,nullptr,OPEN_EXISTING,
                            FILE_FLAG_OPEN_REPARSE_POINT|FILE_FLAG_BACKUP_SEMANTICS,nullptr);
        if(h==INVALID_HANDLE_VALUE){
            auto err=GetLastError();
            return err==ERROR_FILE_NOT_FOUND || err==ERROR_PATH_NOT_FOUND ? "ERR SAMPLE_MISSING" : unreadable;
        }
        file.reset(h);
        // Some file systems do not supply a unique 64-bit index. Require
        // the full volume and 128-bit file ID, including for every parent.
        if(GetFileType(h)!=FILE_TYPE_DISK || !GetFileInformationByHandle(h,&info) ||
           (info.dwFileAttributes&(FILE_ATTRIBUTE_REPARSE_POINT|FILE_ATTRIBUTE_DEVICE|FILE_ATTRIBUTE_OFFLINE)) ||
           bool(info.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY)!=directory ||
           (!directory && info.nNumberOfLinks!=1) ||
           !GetFileInformationByHandleEx(h,FileIdInfo,&identity,sizeof(identity)) ||
           !identity.VolumeSerialNumber || std::all_of(std::begin(identity.FileId.Identifier),
               std::end(identity.FileId.Identifier),[](BYTE b){return !b;}))return unsafe;
        std::wstring actual(expected.size()+1,L'\0');
        if(GetFinalPathNameByHandleW(h,actual.data(),DWORD(actual.size()),FILE_NAME_NORMALIZED)!=expected.size() ||
           CompareStringOrdinal(actual.c_str(),-1,expected.c_str(),-1,TRUE)!=CSTR_EQUAL)return unsafe;
        return nullptr;
    }
    bool unchanged() const{
        BY_HANDLE_FILE_INFORMATION now{};
        return GetFileInformationByHandle(file.get(),&now) && now.nNumberOfLinks==1 &&
            now.dwFileAttributes==info.dwFileAttributes &&
            now.nFileSizeLow==info.nFileSizeLow && now.nFileSizeHigh==info.nFileSizeHigh &&
            !CompareFileTime(&now.ftLastWriteTime,&info.ftLastWriteTime);
    }
    std::string id() const{
        return std::string(reinterpret_cast<const char*>(&identity),sizeof(identity))+
            std::string(reinterpret_cast<const char*>(&info.ftCreationTime),sizeof(info.ftCreationTime));
    }
};

constexpr const char *noRoot="ERR SAMPLE_ROOT_UNAVAILABLE";
static bool validFolder(std::wstring_view name){
    if(name.empty() || name.size()>256)return false;
    int bytes=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,name.data(),int(name.size()),nullptr,0,nullptr,nullptr);
    if(bytes<=0 || bytes>256)return false;
    auto first=name.substr(0,name.find(L'/'));
    if(CompareStringOrdinal(first.data(),int(first.size()),L"Media",5,TRUE)==CSTR_EQUAL)return false;
    for(;;){
        auto slash=name.find(L'/');
        if(!validPart(name.substr(0,slash)))return false;
        if(slash==name.npos)return true;
        name.remove_prefix(slash+1);
    }
}

// A picker row and each subsequent Action independently pin the entire chain.
// Never keep an RPP or directory locked across user interactions.
struct Folder {
    std::wstring path,rpp,allowed;
    std::string proof;
    std::vector<Object> parents;
    const char *open(const char *raw,std::wstring_view relative,Clock::time_point until,
                     const std::string *expected=nullptr){
        rpp=wide(raw);
        std::replace(rpp.begin(),rpp.end(),L'/',L'\\');
        if(rpp.size()<4 || !((rpp[0]>=L'A' && rpp[0]<=L'Z') || (rpp[0]>=L'a' && rpp[0]<=L'z')) ||
           rpp[1]!=L':' || rpp[2]!=L'\\' || rpp.find(L':',2)!=rpp.npos)return unsafe;
        proof=session+raw+'\0';
        auto matches=[&](){return !expected || !expected->compare(0,proof.size(),proof);};
        if(!matches())return noRoot;
        auto drive=GetDriveTypeW(rpp.substr(0,3).c_str());
        if(drive!=DRIVE_FIXED && drive!=DRIVE_REMOVABLE)return unsafe;
        auto keep=[&](const std::wstring &prefix,bool dir)->const char*{
            if(Clock::now()>=until)return limit;
            auto &object=parents.emplace_back();
            if(auto err=object.open(prefix,dir))return err;
            if(object.identity.VolumeSerialNumber!=parents.front().identity.VolumeSerialNumber)return unsafe;
            proof+=object.id();
            return matches() ? nullptr : noRoot;
        };
        if(auto err=keep(rpp.substr(0,3),true))return err;
        for(size_t start=3;;){
            auto slash=rpp.find(L'\\',start);
            auto end=slash==rpp.npos ? rpp.size() : slash;
            if(start==end || rpp[end-1]==L'.' || rpp[end-1]==L' ')return unsafe;
            if(auto err=keep(rpp.substr(0,end),slash!=rpp.npos))return err;
            if(slash==rpp.npos)break;
            start=slash+1;
        }
        path=rpp.substr(0,rpp.rfind(L'\\'));
        while(!relative.empty()){
            auto slash=relative.find(L'/');
            path+=L'\\';
            path+=relative.substr(0,slash);
            if(auto err=keep(path,true))return err;
            if(slash==relative.npos)break;
            relative.remove_prefix(slash+1);
        }
        if(expected && proof!=*expected)return noRoot;
        return nullptr;
    }
};

static struct {
    std::wstring relative;
    std::string ref,proof,header;
} selection;
static void revoke(){
    if(dispatchWindow)KillTimer(dispatchWindow,1);
    selection={};
}
static bool saved(char (&path)[32769]){
    return enabled() && current() && project(-1,path,sizeof(path)-1)==bound &&
        *path && std::strlen(path)<sizeof(path)-2;
}
static bool folder(const std::wstring &relative,Folder &out){
    char path[32769]{};
    if(!saved(path) || (!relative.empty() && !validFolder(relative)))return false;
    auto until=Clock::now()+std::chrono::milliseconds(300);
    if(out.open(path,relative,until))return false;
    if(!selection.ref.empty()){
        Folder checked;
        if(checked.open(path,selection.relative,until,&selection.proof))revoke();
        else out.allowed=selection.relative;
    }
    return true;
}
static bool permit(const std::wstring &relative,const std::string &proof){
    char path[32769]{},utf8[257]{};
    if(executing || !saved(path) || session.empty() || !validFolder(relative) ||
       !dispatchWindow || (playState()&4))return false;
    Folder checked;
    if(checked.open(path,relative,Clock::now()+std::chrono::milliseconds(300),&proof))return false;
    auto id=nonce();
    if(id.empty() || !WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,relative.c_str(),-1,
                                          utf8,sizeof(utf8),nullptr,nullptr))return false;
    auto ref="sr_"+id;
    // Only watch project identity while a selection exists. No background file IO.
    if(!SetTimer(dispatchWindow,1,150,nullptr))return false;
    selection={relative,ref,proof,"ROOT "+ref+" "+utf8};
    return true;
}

struct Entry : Object {
    std::vector<Object> folders;
    std::string answer;
};
struct Action;
static Action *invocation;
struct Action {
    std::string rpp,ref;
    bool metadataOnly=false,allowClips=false;
    Folder media,extra;
    std::map<std::string,Entry> files;
    BCRYPT_ALG_HANDLE alg=nullptr;
    DWORD count=0,budget=32*1024*1024;
    Clock::duration remaining=std::chrono::milliseconds(300);
    Clock::duration clipRemaining=std::chrono::milliseconds(500);

    explicit Action(std::string_view command){
        auto verb=command.substr(0,command.find(' '));
        metadataOnly=verb=="project";
        allowClips=(verb=="batch" || verb=="prepare" || verb=="verify" || verb=="commit") &&
                   command.find(" w,")!=command.npos;
        if(metadataOnly || verb=="fx" || verb=="preview" || verb=="batch" || verb=="prepare" ||
           verb=="verify" || verb=="commit")invocation=this;
    }
    ~Action(){
        invocation=nullptr;
        if(alg)BCryptCloseAlgorithmProvider(alg,0);
    }
    const char *pin(const char *path,Clock::time_point until){
        if(selection.ref.empty() || (!ref.empty() && ref!=selection.ref))return noRoot;
        if(!ref.empty())return nullptr;
        Folder root;
        if(auto err=root.open(path,selection.relative,until,&selection.proof)){
            if(err==limit)return limit;
            revoke();
            return noRoot;
        }
        extra=std::move(root);
        ref=selection.ref;
        rpp=path;
        return nullptr;
    }
    const char *inspect(const Folder &root,std::wstring_view name,Entry &entry,Clock::time_point until,bool clip){
        if(!alg && BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,nullptr,0)<0)return unavailable;
        // Never traverse an unchecked component. Keep the handles and bind
        // this file's proof to its own directory chain, independent of order.
        std::wstring full=root.path;
        std::string proof=root.proof;
        for(;;){
            if(Clock::now()>=until)return limit;
            auto slash=name.find(L'/');
            full+=L'\\';
            full+=name.substr(0,slash);
            bool directory=slash!=name.npos;
            Object &object=directory ? entry.folders.emplace_back() : static_cast<Object&>(entry);
            if(auto err=object.open(full,directory))return err;
            if(object.identity.VolumeSerialNumber!=root.parents.back().identity.VolumeSerialNumber)return unsafe;
            proof+=object.id();
            if(!directory)break;
            name.remove_prefix(slash+1);
        }
        // Two differently cased names can identify the same file. Reuse only
        // after opening it and matching the actual ID, never by folding a path.
        for(auto &pair:files){
            // A clip check cannot satisfy the stricter sampler parser or its quota.
            if((pair.first.front()=='|')!=clip)continue;
            const auto &known=pair.second;
            if(!std::memcmp(&entry.identity,&known.identity,sizeof(entry.identity))){
                if(!known.unchanged())return unsafe;
                entry.answer=known.answer;
                return nullptr;
            }
        }
        uint64_t size=(uint64_t(entry.info.nFileSizeHigh)<<32)|entry.info.nFileSizeLow;
        Sha256 content(alg),identity(alg);
        std::string geometry;
        if(!identity.add(reinterpret_cast<BYTE*>(proof.data()),ULONG(proof.size())))return unavailable;
        if(clip){
            if(auto err=clipWav(entry.file.get(),size,content,until))return err;
            geometry=std::to_string(size);
        }else{
            if(size>16*1024*1024 || size>budget)return limit;
            budget-=DWORD(size);
            if(auto err=wav(entry.file.get(),DWORD(size),content,until,geometry))return err;
        }
        auto digest=content.finish(),id=identity.finish();
        if(digest.empty() || id.empty())return unavailable;
        if(!entry.unchanged())return unsafe;
        entry.answer=(clip ? "CLIP " : "OK ")+digest+" "+id+" "+geometry;
        return nullptr;
    }
    const char *read(const char *name){
        if(!name)return "ERR INVALID_MEDIA_NAME";
        std::string_view request(name);
        bool query=request=="?",guard=request=="!";
        if(metadataOnly && !query)return unavailable;
        auto sep=request.find('|');
        // An empty root prefix is reserved for the fixed timeline planner.
        // It never resolves the user's selected sampler folder.
        bool clip=sep==0 && allowClips;
        bool selected=sep!=request.npos && !clip;
        if(selected && (selection.ref.empty() || request.substr(0,sep)!=selection.ref))return noRoot;
        if(query && selection.ref.empty())return noRoot;
        if(selected || clip)request.remove_prefix(sep+1);
        if(request.size()>256)return "ERR INVALID_MEDIA_NAME";
        auto relative=wide(std::string(request));
        if(!query && !guard && !validName(relative))return "ERR INVALID_MEDIA_NAME";
        char path[32769]{};
        if(!current() || project(-1,path,sizeof(path)-1)!=bound || (!rpp.empty() && rpp!=path))
            return "ERR PROJECT_CHANGED";
        if(guard)return !ref.empty() && ref==selection.ref ? "OK" : noRoot;
        if(!*path)return "ERR SAVE_PROJECT_FIRST";
        if(std::strlen(path)>=sizeof(path)-2)return unsafe;
        if(query || selected){
            auto start=Clock::now();
            auto err=pin(path,start+remaining);
            remaining-=Clock::now()-start;
            if(err)return err;
            if(query)return selection.header.c_str();
        }
        auto it=files.find(name);
        if(it!=files.end())return it->second.unchanged() ? it->second.answer.c_str() : unsafe;
        auto &timeLeft=clip ? clipRemaining : remaining;
        if(timeLeft<=Clock::duration::zero())return clip ? clipLimit : limit;
        if(!clip){
            if(count>=128)return limit;
            ++count;
        }
        Entry entry;
        auto begin=Clock::now();
        const char *err=nullptr;
        if(!selected && media.path.empty()){
            Folder root;
            err=root.open(path,L"Media",begin+timeLeft);
            if(!err){media=std::move(root);rpp=path;}
        }
        if(!err)err=inspect(selected ? extra : media,relative,entry,begin+timeLeft,clip);
        timeLeft-=Clock::now()-begin;
        if(timeLeft<=Clock::duration::zero() || err==limit)return clip ? clipLimit : limit;
        if(err)return err;
        return files.emplace(name,std::move(entry)).first->second.answer.c_str();
    }
};

static const char *read(const char *name) try {
    if(GetCurrentThreadId()!=uiThread || !active || !taken || !actionReply.empty() ||
       !enabled() || !invocation)return unavailable;
    return invocation->read(name);
}catch(...){return unavailable;}
static void *args(void **a,int n){return (void*)(n==1 && a ? read((const char*)a[0]) : unavailable);}
static char def[]="const char*\0const char*\0name\0Check an allowed project WAV for the active MARINE Action.\0";
}
