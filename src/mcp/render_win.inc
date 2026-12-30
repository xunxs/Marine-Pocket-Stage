// Only an approved, bounded task owns a renderer. The worker never reads a
// pipe or accepts paths, actions or source code from the client.
namespace fs=std::filesystem;
#include "mcp_rack.h"
static bool usesRack(const Plan &p){
    return p.evidence.size()>=5 && p.evidence.compare(p.evidence.size()-5,5,"_rack")==0;
}
// Only the host planner writes this private suffix. Never parse client names
// or review text to decide whether a B source requires local permission.
static bool usesMix(const Plan &p){
    return p.evidence.find("_deckb")!=std::string::npos;
}
static bool rackMatches() try {
    auto path=fs::u8path(resource())/"Effects"/rackPath;
    if(!fs::is_regular_file(path) || fs::file_size(path)!=sizeof(rackSource)-1)return false;
    std::ifstream file(path,std::ios::binary);
    char body[sizeof(rackSource)];
    return file.read(body,sizeof(body)-1) && !std::memcmp(body,rackSource,sizeof(body)-1);
}catch(const fs::filesystem_error &){return false;}
static void (*saveCopy)(void*,const char*,int);
// File operations get a basename only. Resolve the parent from the current
// bound tab on the UI thread and publish without replacing existing files.
static std::string outputStem(const std::string &ops){
    auto comma=ops.find(',',2);
    auto name=ops.substr(comma+1,ops.find(',',comma+1)-comma-1);
    if(name.empty() || name.size()>64 ||
        name.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-")!=std::string::npos)return {};
    return name;
}
static fs::path outputPath(const std::string &ops){
    auto name=outputStem(ops);
    if(name.empty())return {};
    char path[32768]{};
    if(project(-1,path,sizeof(path))!=bound || !*path)return {};
    auto dir=fs::u8path(path).parent_path();
    if(!dir.is_absolute())return {};
    if(ops.rfind("y,save,",0)==0)return dir/(name+".rpp");
    auto media=dir/"Media";
    fs::create_directory(media);
    auto attr=GetFileAttributesW(media.c_str());
    if(attr==INVALID_FILE_ATTRIBUTES || !(attr&FILE_ATTRIBUTE_DIRECTORY) || (attr&FILE_ATTRIBUTE_REPARSE_POINT))return {};
    return media/(name+".wav");
}
// The path stays in REAPER's review window. No caller-supplied directory,
// no reusing an existing folder and no save-as on an already named tab.
static const char *firstTarget(const std::string &ops,fs::path &dst) try {
    auto name=outputStem(ops);
    if(!recordingPath || !saveCopy || name.empty())return "SAVE_LOCATION_UNAVAILABLE";
    char path[32768]{};
    if(!current() || project(-1,path,sizeof(path))!=bound)return "PROJECT_CHANGED";
    if(*path)return "PROJECT_ALREADY_SAVED";
    if(playState()!=0)return "STOP_TRANSPORT";
    recordingPath(bound,path,sizeof(path));
    auto dir=fs::u8path(path);
    if(!dir.is_absolute() || dir.root_name().native().size()!=2 ||
        GetDriveTypeW(dir.root_path().c_str())==DRIVE_REMOTE)return "SAVE_LOCATION_UNAVAILABLE";
    auto attr=GetFileAttributesW(dir.c_str());
    if(attr==INVALID_FILE_ATTRIBUTES || !(attr&FILE_ATTRIBUTE_DIRECTORY) ||
        (attr&FILE_ATTRIBUTE_REPARSE_POINT))return "SAVE_LOCATION_UNAVAILABLE";
    dst=dir/name/(name+".rpp");
    const auto folder=dst.parent_path();
    if(GetFileAttributesW(folder.c_str())!=INVALID_FILE_ATTRIBUTES)return "OUTPUT_EXISTS";
    return GetLastError()==ERROR_FILE_NOT_FOUND ? nullptr : "SAVE_LOCATION_UNAVAILABLE";
}catch(const fs::filesystem_error &){return "SAVE_LOCATION_UNAVAILABLE";}
static const char *saveFirst(const std::string &ops) try {
    fs::path dst;
    if(auto err=firstTarget(ops,dst))return err;
    // Claim a fresh namespace even if someone took this name during approval.
    const auto folder=dst.parent_path();
    if(!CreateDirectoryW(folder.c_str(),nullptr))
        return GetLastError()==ERROR_ALREADY_EXISTS ? "OUTPUT_EXISTS" : "SAVE_LOCATION_UNAVAILABLE";
    if(GetFileAttributesW(folder.c_str())&FILE_ATTRIBUTE_REPARSE_POINT ||
       GetFileAttributesW(dst.c_str())!=INVALID_FILE_ATTRIBUTES || GetLastError()!=ERROR_FILE_NOT_FOUND)
        return "FIRST_SAVE_UNVERIFIED";
    saveCopy(bound,dst.u8string().c_str(),8); // Bind this tab, unlike the copy-only flag 0.
    char actual[32768]{};
    std::ifstream in(dst,std::ios::binary);
    std::string header;
    if(!current() || project(-1,actual,sizeof(actual))!=bound || fs::u8path(actual)!=dst ||
       !std::getline(in,header) || header.rfind("<REAPER_PROJECT",0)!=0)return "FIRST_SAVE_UNVERIFIED";
    return nullptr;
}catch(const fs::filesystem_error &){return "FIRST_SAVE_UNVERIFIED";}
static const char *publish(const fs::path &src,const fs::path &dst){
    if(!MoveFileExW(src.c_str(),dst.c_str(),MOVEFILE_COPY_ALLOWED)){
        auto err=GetLastError();
        return err==ERROR_ALREADY_EXISTS || err==ERROR_FILE_EXISTS ? "OUTPUT_EXISTS" : "OUTPUT_FAILED";
    }
    return nullptr;
}
static const char *saveSibling(const std::string &ops){
    try{
        auto dst=outputPath(ops);
        auto id=nonce();
        if(!saveCopy || dst.empty() || id.empty())return "OUTPUT_UNAVAILABLE";
        if(fs::exists(dst))return "OUTPUT_EXISTS";
        auto tmp=dst.parent_path()/("marine-"+id+".rpp");
        if(fs::exists(tmp))return "OUTPUT_EXISTS";
        saveCopy(bound,tmp.u8string().c_str(),0);
        std::ifstream check(tmp,std::ios::binary);
        std::string header;
        std::getline(check,header);
        check.close();
        auto err=current() && header.rfind("<REAPER_PROJECT",0)==0 ? publish(tmp,dst) : "SAVE_FAILED";
        if(err){std::error_code ec;fs::remove(tmp,ec);}
        return err;
    }catch(const fs::filesystem_error &){return "OUTPUT_FAILED";}
}
// Read just the host's search path, including custom -cfgfile profiles.
// Preserve REAPER's original encoding and path order. Never import other settings,
// startup actions or any path supplied by the client or the project.
static std::string vstPaths(const fs::path &profile,const std::string &fallback){
    const char *path=iniFile ? iniFile() : nullptr;
    std::ifstream ini(path && *path ? fs::u8path(path) : profile/"reaper.ini");
    bool reaper=false;
    std::string line;
    while(std::getline(ini,line)){
        if(line.compare(0,3,"\xef\xbb\xbf")==0)line.erase(0,3);
        if(!line.empty() && line.front()=='[')reaper=_stricmp(line.c_str(),"[reaper]")==0;
        if(reaper && _strnicmp(line.c_str(),"vstpath64=",10)==0){
            if(line.size()>10 && line.find_first_of("\r\0",0,2)==std::string::npos)return line.substr(10);
            break;
        }
    }
    return fallback;
}
#include "stems_win.inc"
struct Offline {
    StemDelivery stems;
    sample::Handle sourceFile{nullptr,CloseHandle};
    bool received=false;
    fs::path root,output;
    std::vector<fs::path> tones;
    unsigned published=0;
    HANDLE process=nullptr,job=nullptr;
    DWORD workerThread=0;
    HWND dialog=nullptr;
    ULONGLONG nextCheck=0,dialogSince=0;
    bool loading=false;
    unsigned frames=0,start=0,number=0,preRoll=0,newTakes=0;
    std::string position,track,reply,values,source,midi;
    bool share=false;
    ULONGLONG deadlineAt=0;

    bool close(){
        stems.release();
        bool clean=true;
        if(job)CloseHandle(job); // kill-on-close, including host exit
        if(process){clean=WaitForSingleObject(process,500)==WAIT_OBJECT_0;CloseHandle(process);}
        if(!root.empty()){
            std::error_code ec;
            auto parent=fs::canonical(fs::path(entryPath).parent_path(),ec);
            if(!ec && root.parent_path()==parent && root.filename().wstring().rfind(L"Render-",0)==0 &&
               fs::canonical(root,ec)==root && !ec)fs::remove_all(root,ec);
            else clean=false;
            clean=clean && !ec;
        }
        *this=Offline{};
        return clean;
    }
    bool stageMix(const Plan &p,const fs::path &profile){
        auto get=deckSource();
        auto first=p.evidence.find("_deckb")+6;
        auto state=p.evidence.substr(first,p.evidence.find('_',first)-first);
        const char *file=get ? get(state.c_str()) : nullptr;
        if(!file || !*file)return false;
        std::string path=file;
        HANDLE h=CreateFileW(wide(path).c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,
                             OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
        if(h==INVALID_HANDLE_VALUE)return false;
        sourceFile.reset(h);
        file=get(state.c_str()); // recheck the live identity after pinning
        if(!file || file!=path || GetFileType(h)!=FILE_TYPE_DISK)return false;
        // Copy only the exact loaded Pocket Stage binary. The worker invokes
        // the very same PCM mapping, not an approximation using take volume.
        HMODULE deck=nullptr;
        if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                               reinterpret_cast<LPCWSTR>(get),&deck))return false;
        wchar_t dll[32768];
        DWORD len=GetModuleFileNameW(deck,dll,std::size(dll));
        const fs::path expected=profile/"UserPlugins"/"reaper_marine_deck.dll";
        if(!len || len>=std::size(dll) || !fs::equivalent(dll,expected) ||
           !fs::create_directory(root/"UserPlugins"))return false;
        fs::copy_file(dll,root/"UserPlugins"/"reaper_marine_in_mix.dll");
        // The worker profile is private and short-lived like the RPP itself.
        // Neither the source name nor any path is in the command or reply.
        std::ofstream meta(root/"mix",std::ios::binary);
        meta<<path;
        meta.close();
        return !!meta;
    }
    bool open(const Plan &p){
        const auto &ops=p.ops;
        int newGrid=0;
        if(usesMix(p))source="in_mix";
        else if(p.evidence.find("_deckp")!=p.evidence.npos)source="project";
        if(!saveCopy && ops.rfind("y,tone,",0)!=0)return false;
        if(!stems.items.empty()){
            output=stems.media;
        }else if(ops.rfind("y,",0)==0){
            std::istringstream input(ops);
            std::string spec;
            while(input>>spec){
                auto path=outputPath(spec);
                if(path.empty() || fs::exists(path))return false;
                if(spec.rfind("y,tone,",0)==0)tones.push_back(path);
                if(output.empty())output=path;
            }
            if(output.empty() || tones.size()>8)return false;
        }else{
            std::istringstream in(ops);
            std::string q,spec;
            in>>q>>spec;
            unsigned seconds,count,write,ms;
            if(std::sscanf(q.c_str(),"q,%u,%u,%u,%u,%u",&count,&seconds,&write,&start,&ms)!=5 ||
               ms<20 || ms>localRenderMs || count>20 || count*ms>candidateMs || spec.rfind("r,",0)!=0 ||
               (ms>4000 && (spec.back()!='0' || p.sharesAudio || p.metricsOnly)))return false;
            auto i=spec.find(',',2),j=spec.find(',',i+1),last=spec.rfind(',');
            if(i>=j || j>last || last+2!=spec.size())return false;
            preRoll=0;
            if(j<last && (std::sscanf(spec.c_str()+j+1,"%u",&preRoll)!=1 ||
                          !preRoll || preRoll>4000 || preRoll>start))return false;
            position=spec.substr(2,i-2);track=spec.substr(i+1,j-i-1);
            share=spec.back()=='1';frames=ms*48;
            while(in>>spec)if(spec.rfind("M,",0)==0)++newTakes;
            if(newTakes){
                // Match this one host preference in the disposable profile.
                // Never copy the host INI or accept a setting from a client.
                auto at=p.evidence.find("_ppq");
                if(newTakes>32 || at==p.evidence.npos)return false;
                auto end=p.evidence.data()+p.evidence.size();
                auto parsed=std::from_chars(p.evidence.data()+at+4,end,newGrid);
                if(parsed.ec!=std::errc{} || newGrid<=0 ||
                   (parsed.ptr!=end && std::string_view(parsed.ptr,end-parsed.ptr)!="_rack"))return false;
            }
        }
        wchar_t modulePath[32768];
        DWORD len=GetModuleFileNameW(nullptr,modulePath,std::size(modulePath));
        if(!len || len>=std::size(modulePath))return false;
        fs::path exe(modulePath);
        auto dir=fs::canonical(fs::path(entryPath).parent_path());
        auto id=nonce();
        auto location=dir/("Render-"+id);
        PrivateAccess acl;
        if(id.empty() || !acl.init() || !CreateDirectoryW(location.c_str(),&acl.sa))return false;
        root=location;
        if(!stems.items.empty() && (!stems.space(root) || !fs::create_directory(root/"stems") ||
           stems.parents.emplace_back().open(root.native(),true,FILE_SHARE_READ|FILE_SHARE_WRITE) ||
           stems.parents.emplace_back().open((root/"stems").native(),true,FILE_SHARE_READ|FILE_SHARE_WRITE)))return false;
        fs::create_directory(root/"Scripts");
        fs::copy_file(dir/"Render.lua",root/"Scripts"/"__startup.lua");
        // Pair the host's discovery cache with its own VST search paths.
        auto profile=fs::u8path(resource());
        if(usesMix(p) && !stageMix(p,profile))return false;
        for(auto name:{"reaper-install-rev.txt","reaper-vstplugins64.ini","reaper-clap-win64.ini","reaper-jsfx.ini"})
            if(fs::is_regular_file(profile/name))fs::copy_file(profile/name,root/name);
        // Multi-plugin modules also need the host's per-module list of class IDs.
        constexpr auto shells="reaper-vstshells64.ini";
        if(fs::is_regular_file(root/"reaper-vstplugins64.ini") && fs::is_regular_file(fs::symlink_status(profile/shells)))
            fs::copy_file(profile/shells,root/shells);
        auto effects=exe.parent_path()/"InstallData"/"Effects";
        if(fs::is_directory(effects))fs::copy(effects,root/"Effects",fs::copy_options::recursive|fs::copy_options::skip_symlinks);
        if(usesRack(p)){
            // Stage only the built-in JSFX. Never import the user's Effects tree.
            auto dst=root/"Effects"/rackPath;
            fs::create_directories(dst.parent_path());
            std::ofstream out(dst,std::ios::binary);
            out.write(rackSource,sizeof(rackSource)-1);
            out.close();
            if(!out)return false;
        }
        auto cfg=root/"reaper.ini",snapshot=root/"snapshot.rpp";
        std::ofstream ini(cfg);
        const bool synth=ops.rfind("y,tone,",0)==0;
        auto stock=(exe.parent_path()/"Plugins"/"FX").u8string();
        ini<<"[reaper]\n";
        if(newTakes)ini<<"miditicksperbeat="<<newGrid<<"\n";
        ini<<"offlineinact=0\nvstpath64="<<(synth ? stock : vstPaths(profile,stock))
           <<"\nvstfullstate=49989\nwnd_state=0\nwnd_x=-5100\nwnd_y=-3300\n"
             "[audioconfig]\nmode=4\nwaveout_srate=48000\nwaveout_nch_out=2\n";
        ini.close();
        if(!ini || !current() || (playState()&4))return false;
        if(synth){
            std::ofstream(snapshot)<<"<REAPER_PROJECT 0.1 \"7.86/x64\" 0\n>\n";
        }else saveCopy(bound,snapshot.u8string().c_str(),0);
        if(!current() || !fs::is_regular_file(snapshot) || fs::file_size(snapshot)>16*1024*1024)return false;
        // The same worker prepares snapshot and wet reloads. On a map that
        // needs the lost decimal digits, do this before loading plug-ins.
        if(p.evidence.find("_exact")!=std::string::npos){
            snapshot=root/"clock.rpp";
            std::ofstream blank(snapshot);
            blank<<"<REAPER_PROJECT 0.1 \"7.86/x64\" 0\n>\n";
            blank.close();
            if(!blank)return false;
        }
        job=CreateJobObjectW(nullptr,nullptr);
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
        limits.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if(!job || !SetInformationJobObject(job,JobObjectExtendedLimitInformation,&limits,sizeof(limits)))return false;
        auto cmd=L"\""+exe.wstring()+L"\" -newinst -nosplash -cfgfile \""+cfg.wstring()+L"\" \""+snapshot.wstring()+L"\"";
        STARTUPINFOW si{};si.cb=sizeof(si);si.dwFlags=STARTF_USESHOWWINDOW;si.wShowWindow=SW_HIDE;
        PROCESS_INFORMATION pi{};
        if(!CreateProcessW(exe.c_str(),cmd.data(),nullptr,nullptr,FALSE,CREATE_SUSPENDED,nullptr,
                           root.c_str(),&si,&pi))return false;
        process=pi.hProcess;workerThread=pi.dwThreadId;
        bool ok=AssignProcessToJobObject(job,process) && ResumeThread(pi.hThread)!=DWORD(-1);
        if(!ok)TerminateProcess(process,1);
        CloseHandle(pi.hThread);
        return ok;
    }
    bool queue(Plan &p,unsigned round,const std::string &v,const std::string &result){
        try{
            if(!round && !open(p))return false;
            number=round;values=v;reply=result;
            midi.clear();
            if(round && reply.rfind("@midi ",0)==0){
                if(reply.find('\n')!=22 || reply.find_first_not_of("0123456789abcdef",6)!=22)return false;
                midi="_midi"+reply.substr(6,16);
                reply.erase(0,23); // private evidence, never part of a client reply
            }
            if(round && newTakes && midi.empty())return false;
            auto prefix=std::to_string(number);
            std::ofstream request(root/"next.tmp",std::ios::binary);
            request<<session<<" 0 "<<(!output.empty() ? "commit " : round ? "trial " : "begin ")<<p.evidence<<midi<<" ";
            if(round)request<<values<<" ";
            request<<p.ops;
            request.close();
            if(!request)return false;
            fs::rename(root/"next.tmp",root/(prefix+".request"));
            loading=tones.empty();dialog=nullptr;nextCheck=0;
            deadlineAt=GetTickCount64()+(output.empty()?30000:600000);
            p.result=R"({"state":"rendering","writes_performed":0,"round":)"+prefix+"}";
            return true;
        }catch(const fs::filesystem_error &){return false;}
    }
    std::string point() const{
        auto fields=R"("position":")"+position+R"(","start_ms":)"+std::to_string(start)+
            R"(,"duration_ms":)"+std::to_string(frames/48)+R"(,"channels":2,"sample_rate_hz":48000)";
        if(preRoll)fields+=R"(,"pre_roll_ms":)"+std::to_string(preRoll);
        if(track!="-")fields+=R"(,"track_ref":")"+track+"\"";
        if(!source.empty())fields+=R"(,"source":")"+source+"\"";
        return fields;
    }
    // Run once on rejection, before dismiss() tears down the worker. Its fresh
    // profile uses English. Never forward arbitrary captions or message bodies.
    std::string blockedDetails() const{
        std::string fields=R"("details":{"phase":"loading_snapshot")";
        DWORD pid=0;
        wchar_t title[96]{};
        if(!dialog || GetWindowThreadProcessId(dialog,&pid)!=workerThread ||
           pid!=GetProcessId(process) || !GetWindowTextW(dialog,title,std::size(title)))return fields+"}";
        if(wcscmp(title,L"VST Plug-in Scan")){
            for(auto known:{L"REAPER",L"Project Load Warning",L"Missing Files",L"ReaScript Error"})
                if(!wcscmp(title,known))fields+=",\"window_title\":\""+std::string(known,known+wcslen(known))+"\"";
            return fields+"}";
        }
        fields+=R"(,"window_title":"VST Plug-in Scan")";
        // REAPER 7's scan warning has a dedicated read-only module field.
        // Never fall back to a generic edit, a password or a search of all windows.
        HWND moduleName=GetDlgItem(dialog,1007);
        wchar_t type[16]{},name[512]{};
        auto style=moduleName ? GetWindowLongW(moduleName,GWL_STYLE) : 0;
        DWORD_PTR length=0;
        if(!moduleName || GetWindowThreadProcessId(moduleName,nullptr)!=workerThread ||
           !IsWindowVisible(moduleName) || (style&(ES_PASSWORD|ES_READONLY))!=ES_READONLY ||
           !GetClassNameW(moduleName,type,std::size(type)) || _wcsicmp(type,L"Edit") ||
           !SendMessageTimeoutW(moduleName,WM_GETTEXT,std::size(name),reinterpret_cast<LPARAM>(name),
               SMTO_ABORTIFHUNG|SMTO_BLOCK|SMTO_ERRORONEXIT,40,&length) ||
           !length || length>=std::size(name)-1)return fields+"}";
        std::wstring file(name,length);
        file.erase(0,file.find_last_of(L"\\/")+1);
        auto dot=file.rfind(L'.');
        if(file.size()>128 || !dot || dot==std::wstring::npos ||
           (_wcsicmp(file.c_str()+dot,L".dll") && _wcsicmp(file.c_str()+dot,L".vst3")))return fields+"}";
        for(auto ch:file)
            if(ch<32 || (ch>=127 && ch<=159) || wcschr(L"\"<>:|?*@",ch) ||
               (ch>=0x200b && ch<=0x202e) || (ch>=0x2066 && ch<=0x2069))return fields+"}";
        char utf8[512];
        int size=WideCharToMultiByte(CP_UTF8,WC_ERR_INVALID_CHARS,file.data(),int(file.size()),utf8,sizeof(utf8),nullptr,nullptr);
        if(size>0)fields+=",\"suspected_plugin\":\""+std::string(utf8,size)+"\"";
        return fields+"}";
    }
    // Only inspect this worker's UI thread while it opens the snapshot.
    // The render progress window itself can be modal. Never click through
    // warnings or infer failure from slow loading alone.
    bool loadBlocked(ULONGLONG now){
        if(!loading || now<nextCheck)return false;
        nextCheck=now+500;
        auto request=root/(std::to_string(number)+".request");
        if(GetFileAttributesW(request.c_str())==INVALID_FILE_ATTRIBUTES){
            if(GetLastError()==ERROR_FILE_NOT_FOUND)loading=false;
            return false;
        }
        HWND found=nullptr;
        EnumThreadWindows(workerThread,[](HWND w,LPARAM out)->BOOL{
            auto owner=GetWindow(w,GW_OWNER);
            wchar_t type[32]{};
            if(!owner || IsWindowEnabled(owner) || !IsWindowVisible(w) || !IsWindowEnabled(w) ||
               !GetClassNameW(w,type,std::size(type)) || wcscmp(type,L"#32770"))return TRUE;
            // REAPER's single-button MB uses IDCANCEL for its default OK
            // button beside a static message. Ignore plain progress controls.
            for(int id:{IDOK,IDYES,IDRETRY,IDCANCEL}){
                auto button=GetDlgItem(w,id);
                if(!button || !IsWindowVisible(button) || !IsWindowEnabled(button) ||
                   !GetClassNameW(button,type,std::size(type)) || _wcsicmp(type,L"Button"))continue;
                if(id==IDCANCEL && (!GetDlgItem(w,0xffff) ||
                   (GetWindowLongW(button,GWL_STYLE)&BS_TYPEMASK)!=BS_DEFPUSHBUTTON))continue;
                if(FindWindowExW(w,nullptr,L"msctls_progress32",nullptr))return TRUE;
                *reinterpret_cast<HWND*>(out)=w;
                return FALSE;
            }
            return TRUE;
        },reinterpret_cast<LPARAM>(&found));
        if(dialog!=found){dialog=found;dialogSince=now;}
        return dialog && now-dialogSince>=5000;
    }
    // Returns an empty string until the atomic handoff or a terminal error.
    std::string read(){
        if(WaitForSingleObject(process,0)!=WAIT_TIMEOUT)return "RENDERER_EXITED";
        auto now=GetTickCount64();
        if(now>=deadlineAt)return "RENDER_TIMEOUT";
        if(received)return stems.verified ? "deliver" : "stage";
        auto path=root/(std::to_string(number)+".ready");
        std::ifstream file(path,std::ios::binary|std::ios::ate);
        if(!file)return loadBlocked(now) ? "RENDERER_DIALOG_BLOCKED" : "";
        loading=false;
        auto size=file.tellg();file.seekg(0);
        if(!stems.items.empty() && size==std::streamoff(5+36*stems.items.size()) && file.peek()=='s'){
            if(auto err=stems.accept(root,file))return err;
            received=true;
            return "stage";
        }
        if(size>0 && size<80){
            std::string code(size_t(size),' ');
            if(!file.read(code.data(),size))return "INVALID_RENDER";
            if(!tones.empty() && code=="published"){
                for(const auto &path:tones){
                    auto src=root/("output"+std::to_string(published+1)+".wav");
                    if(const char *err=publish(src,path))return err;
                    ++published;
                }
                return "published";
            }
            if(stems.items.empty() && !output.empty() && tones.empty() && size==22 && code.compare(0,6,"levels")==0){
                double peak,rms;
                std::memcpy(&peak,code.data()+6,8);
                std::memcpy(&rms,code.data()+14,8);
                if(!(peak>=0 && peak<=1e12 && rms>=0 && rms<=1e12))return "INVALID_SAMPLES";
                auto db=[](double x){return x>0 ? std::to_string(20*std::log10(x)) : std::string("null");};
                const std::string emptyWarnings=R"("warnings":[])";
                auto warnings=reply.find(emptyWarnings);
                if(warnings==std::string::npos || reply.back()!='}')return "INVALID_RENDER";
                if(peak>1)reply.replace(warnings,emptyWarnings.size(),R"("warnings":["SAMPLE_PEAK_OVER_0_DBFS"])");
                reply.pop_back();
                reply+=R"(,"audio":{"sample_peak_dbfs":)"+db(peak)+R"(,"rms_dbfs":)"+db(rms)+
                       R"(,"over_0_dbfs":)"+(peak>1?"true":"false");
                if(!source.empty())reply+=R"(,"source":")"+source+"\"";
                reply+="}}";
                return "single"; // recheck the original before first publication
            }
            if(code.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")==std::string::npos)return code;
        }
        if(!output.empty())return "INVALID_RENDER";
        std::vector<float> raw(2*frames);
        const size_t prefix=number ? newTakes*32 : 0;
        if(size!=std::streamoff(prefix+raw.size()*4))return "INVALID_RENDER";
        if(prefix){
            // Two private readbacks per clip (empty and heard), in order.
            // Retain it with this round only. Never interpret it as PCM.
            std::string facts(prefix,' ');
            if(!file.read(facts.data(),prefix) ||
               facts.find_first_not_of("0123456789abcdef")!=facts.npos)return "INVALID_RENDER";
            midi+="_takes"+facts;
        }
        if(!file.read((char*)raw.data(),raw.size()*4))return "INVALID_RENDER";
        file.close();
        std::error_code ec;fs::remove(path,ec);
        for(auto v:raw)if(!std::isfinite(v) || std::abs(v)>1e12)return "INVALID_SAMPLES";
        audition.stop();
        auto &samples=number ? audition.candidate : audition.baseline;
        samples.assign(raw.begin(),raw.end());
        audition.summary=R"("audio":{"model":"reaper_offline",)"+point()+
            R"(,"baseline":{)"+metrics(audition.baseline,&audition.baselinePeak)+"}";
        if(number)audition.summary+=R"(,"candidate":{)"+metrics(samples,&audition.candidatePeak)+"}";
        audition.summary+="}";
        return "ready";
    }
} offline;
