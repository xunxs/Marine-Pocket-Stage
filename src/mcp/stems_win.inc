// One ordered project.render target list, one worker. Never accept a client
// directory or use the order in which REAPER happens to enumerate its files.
struct StemDelivery {
    struct Item {
        std::string name,position,ref,temp;
        BY_HANDLE_FILE_INFORMATION published{};
        bool recorded=false;
        unsigned number=0;
        uint64_t expected=0,checksum=5381;
        DWORD remaining=0;
        double peak=0,rms=0;
        sample::Object src;
        sample::Handle dst{nullptr,CloseHandle};
    };
    std::vector<Item> items;
    std::vector<sample::Object> parents;
    fs::path media,rpp;
    std::string header,identity,source;
    unsigned start=0,frames=0,staged=0,delivered=0;
    bool verified=false;

    // The request is already validated by the planner. Record the same
    // ordered destinations for declines and pre-dispatch failures as well.
    bool parse(const std::string &ops){
        std::istringstream request(ops.substr(8));
        std::string part;
        if(!std::getline(request,part,',') || !std::getline(request,part,','))return false;
        while(std::getline(request,part,',')){
            if(request.eof() && (part=="p" || part=="b")){
                source=part=="p" ? "project" : "in_mix";
                break;
            }
            auto &item=items.emplace_back();
            item.name=part+".wav";
            // Output stems are single ASCII names. Sampler paths may have subfolders.
            if(part.empty() || part.size()>64 ||
               part.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-")!=part.npos ||
               !sample::validPart(wide(part)) || items.size()>9 ||
               !std::getline(request,item.position,',') || !std::getline(request,item.ref,','))return false;
        }
        return !items.empty();
    }
    // Retain directory handles without delete sharing. Don't lock the RPP
    // across the render: a genuine save-as or replacement must be observable.
    const char *bind(const std::string &ops,std::string &reply){
        size_t end=reply.find('\n');
        if(reply.rfind("@stems ",0)!=0 || end==reply.npos)return "INVALID_RENDER";
        header=reply.substr(0,end+1);
        reply.erase(0,end+1);
        std::istringstream meta(header.substr(7));
        std::string part;
        if(!(meta>>start>>frames) || frames<20*48 || frames>1800000*48 || !parse(ops))return "BAD_WINDOW";
        for(auto &item:items){
            if(!(meta>>item.number) || (item.number==0)!=(item.position=="master") ||
               (item.number==0)!=(item.ref=="-"))return "BAD_RENDER_TARGET";
        }
        if(meta>>part || items.size()*frames>1800000*48)return "BAD_WINDOW";
        char path[32768]{};
        if(project(-1,path,sizeof(path))!=bound || !*path)return "PROJECT_CHANGED";
        rpp=fs::u8path(path).make_preferred();
        auto dir=rpp.parent_path();
        auto drive=GetDriveTypeW(dir.root_path().c_str());
        if(!dir.is_absolute() || dir.root_name().native().size()!=2 ||
           (drive!=DRIVE_FIXED && drive!=DRIVE_REMOVABLE))return "OUTPUT_UNAVAILABLE";
        fs::path currentPath=dir.root_path();
        if(parents.emplace_back().open(currentPath.native(),true))return "OUTPUT_UNAVAILABLE";
        for(const auto &leaf:dir.relative_path()){
            currentPath/=leaf;
            if(leaf=="." || leaf==".." || parents.emplace_back().open(currentPath.native(),true))
                return "OUTPUT_UNAVAILABLE";
        }
        sample::Object original;
        if(original.open(rpp.native(),false))return "OUTPUT_UNAVAILABLE";
        identity=original.id();
        media=dir/"Media";
        if(!CreateDirectoryW(media.c_str(),nullptr) && GetLastError()!=ERROR_ALREADY_EXISTS)return "OUTPUT_UNAVAILABLE";
        // FileRenameInfo opens the destination directory for writing. Hold
        // it against deletion/replacement and revalidate before use.
        if(parents.emplace_back().open(media.native(),true,FILE_SHARE_READ|FILE_SHARE_WRITE))
            return "OUTPUT_UNAVAILABLE";
        return available();
    }
    const char *available() const{
        char path[32768]{};
        sample::Object original;
        if(project(-1,path,sizeof(path))!=bound || fs::u8path(path)!=rpp ||
           original.open(rpp.native(),false) || original.id()!=identity)return "PROJECT_CHANGED";
        sample::Object folder;
        if(folder.open(media.native(),true))return "OUTPUT_UNAVAILABLE";
        for(size_t i=delivered;i<items.size();++i){
            auto dst=media/items[i].name;
            if(GetFileAttributesW(dst.c_str())!=INVALID_FILE_ATTRIBUTES)return "OUTPUT_EXISTS";
            if(GetLastError()!=ERROR_FILE_NOT_FOUND)return "OUTPUT_UNAVAILABLE";
        }
        return nullptr;
    }
    bool space(const fs::path &root) const{
        ULARGE_INTEGER a{},b{};
        const uint64_t bytes=(uint64_t(frames)*8+65536)*items.size();
        // Reserve headroom for the snapshot and both copies even if the
        // source and destination happen to share one volume.
        return GetDiskFreeSpaceExW(root.c_str(),&a,nullptr,nullptr) &&
               GetDiskFreeSpaceExW(media.c_str(),&b,nullptr,nullptr) &&
               a.QuadPart>=2*bytes+16*1024*1024 && b.QuadPart>=bytes;
    }
    const char *accept(const fs::path &root,std::ifstream &file){
        if(!fs::is_empty(root/"stems"))
            return "RENDER_TARGET_MISMATCH";
        size_t files=0;
        for(const auto &entry:fs::directory_iterator(root)){
            auto ext=entry.path().extension();
            if(!_wcsicmp(ext.c_str(),L".wav"))++files;
        }
        if(files!=items.size())return "RENDER_TARGET_MISMATCH";
        char magic[5];
        if(!file.read(magic,5) || std::memcmp(magic,"stems",5))return "INVALID_RENDER";
        unsigned index=0;
        for(auto &item:items){
            uint32_t n,first,length;
            auto take=[&](auto &x){return bool(file.read(reinterpret_cast<char*>(&x),sizeof(x)));};
            if(!take(n) || !take(first) || !take(length) || !take(item.peak) || !take(item.rms) ||
               !take(item.expected) || n!=item.number || first!=start || length!=frames ||
               !(item.peak>=0 && item.peak<=1e12 && item.rms>=0 && item.rms<=1e12))return "INVALID_RENDER";
            auto src=root/("output"+std::to_string(++index)+".wav");
            if(item.src.open(src.native(),false))return "INVALID_RENDER";
            item.remaining=item.src.info.nFileSizeLow;
            if(item.src.info.nFileSizeHigh || item.remaining<=frames*8 || item.remaining>frames*8+65536)
                return "INVALID_RENDER";
        }
        return available();
    }
    // Bounded UI ticks. Hold every temporary file exclusively from CREATE_NEW
    // through rename or handle-based disposal, including cross-volume exports.
    const char *stage(){
        auto until=std::chrono::steady_clock::now()+std::chrono::milliseconds(5);
        std::vector<uint64_t> block(8192);
        for(int pass=0;pass<64 && staged<items.size();++pass){
            auto &item=items[staged];
            if(!item.dst){
                auto id=nonce();
                if(id.empty())return "OUTPUT_FAILED";
                item.temp="marine-"+id+".tmp";
                HANDLE h=CreateFileW((media/item.temp).c_str(),GENERIC_WRITE|DELETE,0,nullptr,
                                    CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
                if(h==INVALID_HANDLE_VALUE)return "OUTPUT_FAILED";
                item.dst.reset(h);
            }
            DWORD count=std::min<DWORD>(item.remaining,65536),n=0;
            block[(count-1)/8]=0;
            if(!ReadFile(item.src.file.get(),block.data(),count,&n,nullptr) || n!=count ||
               !WriteFile(item.dst.get(),block.data(),count,&n,nullptr) || n!=count)return "OUTPUT_FAILED";
            for(unsigned i=0;i<(count+7)/8;++i)item.checksum=(item.checksum*33)^block[i];
            item.remaining-=count;
            if(!item.remaining){
                if(item.checksum!=item.expected || !item.src.unchanged())return "RENDER_OUTPUT_CHANGED";
                ++staged;
            }
            if(std::chrono::steady_clock::now()>=until)break;
        }
        verified=staged==items.size();
        return nullptr;
    }
    const char *publishOne(){
        auto &item=items[delivered];
        const auto path=(media/item.name).native();
        const DWORD bytes=DWORD(path.size()*sizeof(wchar_t));
        std::vector<unsigned char> storage(sizeof(FILE_RENAME_INFO)+bytes,0);
        auto info=reinterpret_cast<FILE_RENAME_INFO*>(storage.data());
        info->FileNameLength=bytes;
        std::memcpy(info->FileName,path.data(),bytes);
        if(!SetFileInformationByHandle(item.dst.get(),FileRenameInfo,info,DWORD(storage.size()))){
            auto err=GetLastError();
            return err==ERROR_FILE_EXISTS || err==ERROR_ALREADY_EXISTS ? "OUTPUT_EXISTS" : "OUTPUT_FAILED";
        }
        ++delivered;
        item.recorded=GetFileInformationByHandle(item.dst.get(),&item.published);
        item.dst.reset(); // The file now belongs to the user. Never write it again.
        return nullptr;
    }
    // A receipt records the historical rename. On partial delivery also
    // report the path as observed at shutdown, without claiming byte identity.
    const char *observed(const Item &item) const{
        if(!item.recorded)return "unknown";
        HANDLE h=CreateFileW((media/item.name).c_str(),FILE_READ_ATTRIBUTES,
            FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,
            FILE_FLAG_OPEN_REPARSE_POINT,nullptr);
        if(h==INVALID_HANDLE_VALUE)return GetLastError()==ERROR_FILE_NOT_FOUND ? "missing" : "unknown";
        sample::Handle handle(h,CloseHandle);
        BY_HANDLE_FILE_INFORMATION info{};
        if(!GetFileInformationByHandle(h,&info))return "unknown";
        const auto &old=item.published;
        if(old.dwVolumeSerialNumber!=info.dwVolumeSerialNumber || old.nFileIndexHigh!=info.nFileIndexHigh ||
           old.nFileIndexLow!=info.nFileIndexLow || old.nFileSizeLow!=info.nFileSizeLow ||
           old.nFileSizeHigh!=info.nFileSizeHigh)return "changed";
        return "same_id_and_size";
    }
    void release(){
        for(auto &item:items){
            item.src.file.reset();
            if(item.dst){
                FILE_DISPOSITION_INFO remove{TRUE};
                if(SetFileInformationByHandle(item.dst.get(),FileDispositionInfo,&remove,sizeof(remove)))
                    item.temp.clear();
                item.dst.reset();
            }else item.temp.clear();
        }
        parents.clear();
    }
    std::string receipt(bool pending,bool running=false) const{
        std::string fields=R"("files_created":)"+std::to_string(delivered)+R"(,"files":[)";
        // A stopped group can have a delivered prefix and no longer carry
        // the preview window. Keep its source even in partial receipts.
        if(!source.empty())fields=R"("source":")"+source+"\","+fields;
        unsigned index=0;
        for(const auto &item:items){
            if(index)fields+=",";
            fields+=R"({"file":"Media/)"+item.name+R"(","position":")"+item.position+"\"";
            if(item.ref!="-")fields+=R"(,"track_ref":")"+item.ref+"\"";
            if(item.number)fields+=R"(,"track_number":)"+std::to_string(item.number);
            if(verified){
                auto db=[](double x){return x>0 ? std::to_string(20*std::log10(x)) : std::string("null");};
                fields+=R"(,"start_frame":)"+std::to_string(start)+R"(,"frames":)"+std::to_string(frames)+
                    R"(,"audio":{"sample_peak_dbfs":)"+db(item.peak)+R"(,"rms_dbfs":)"+db(item.rms)+
                    R"(,"over_0_dbfs":)"+(item.peak>1?"true":"false");
                if(!source.empty())fields+=R"(,"source":")"+source+"\"";
                fields+="}";
            }
            if(!running && !item.temp.empty()){
                pending=true;
                fields+=R"(,"residual":"Media/)"+item.temp+"\"";
            }
            if(!running && index<delivered && delivered<items.size())
                fields+=R"(,"path_at_close":")"+std::string(observed(item))+"\"";
            fields+=index++<delivered ? R"(,"state":"delivered"})" : R"(,"state":"not_delivered"})";
        }
        return running ? fields+"]" : fields+R"(],"cleanup_pending":)"+(pending?"true":"false");
    }
};
