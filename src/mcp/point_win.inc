// One pair of targets on the UI thread. No project handles, names, history
// or connection credentials cross the panel API. Lua validates target types.
namespace point {
static constexpr size_t maxTarget=4096;
// Explicit close/rebind is immediate. This only collects an abandoned panel.
// Synchronous REAPER menus block the deck's defer loop while a user reads.
static constexpr ULONGLONG abandonedAfterMs=120000;
static constexpr auto unavailable="unavailable";
static struct {
    std::string token,shared,offered;
    ULONGLONG heartbeat=0,serial=0;
} panel;

// Checked by current() before every access, including a late heartbeat.
static void expire(){
    if(GetCurrentThreadId()!=uiThread || panel.token.empty())return;
    if(!enabled() || stale || GetTickCount64()-panel.heartbeat>=abandonedAfterMs)panel={};
}

// A callback may close and reopen the panel while a fixed Action resolves
// its target. The original request must never acquire the new panel's token.
struct Request;
static Request *request;
struct Request {
    uint64_t id;
    std::string_view verb;
    std::string token;
    Request(uint64_t id,std::string_view command):id(id),verb(command.substr(0,command.find(' '))){
        if((verb=="point" || verb=="project") && !panel.token.empty()){
            token=panel.token;
            request=this;
        }
    }
    ~Request(){request=nullptr;}
};

static bool valid(std::string_view target){
    return !target.empty() && target.size()<=maxTarget && target.front()!=' ' && target.back()!=' ' &&
        target.find("  ")==target.npos &&
        target.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ{} _.-")==target.npos;
}
static const char *call(const char *input) try {
    if(GetCurrentThreadId()!=uiThread || !input || !enabled() || !current())return unavailable;
    constexpr size_t limit=6+32+1+maxTarget; // "share " + token + space + target
    std::string_view cmd(input,strnlen(input,limit+1));
    if(cmd.size()>limit)return unavailable;
    if(cmd=="open"){
        auto id=nonce();
        if(id.empty())return unavailable;
        panel={std::move(id),{},{},GetTickCount64(),0};
        return panel.token.c_str();
    }
    if(panel.token.empty())return unavailable;
    auto sep=cmd.find(' ');
    auto verb=cmd.substr(0,sep);
    auto rest=sep==cmd.npos ? std::string_view{} : cmd.substr(sep+1);
    if(cmd=="read" || verb=="offer"){
        // Use the same request/peer deadline as the live audio reader.
        if(!active || !taken || !actionReply.empty() || !request || request->token!=panel.token ||
           !measureLive(request->id))return unavailable;
        if(cmd=="read"){
            if(request->verb!="project")return unavailable;
            return panel.shared.empty() ? "none" : panel.shared.c_str();
        }
        if(request->verb!="point" || !valid(rest))return unavailable;
        auto serial=panel.serial+1;
        panel.offered=std::to_string(serial)+" "+std::string(rest);
        panel.serial=serial;
        return "ok";
    }
    auto space=rest.find(' ');
    if(rest.substr(0,space)!=panel.token)return "stale";
    if(space==rest.npos){
        if(verb=="ping"){
            panel.heartbeat=GetTickCount64();
            static char status[24];
            std::snprintf(status,sizeof(status),"ok %llu",panel.offered.empty() ? 0 : panel.serial);
            return status;
        }
        if(verb=="get")return panel.offered.empty() ? "none" : panel.offered.c_str();
        if(verb=="clear"){panel.shared.clear();return "ok";}
        if(verb=="close"){panel={};return "ok";}
        return unavailable;
    }
    rest.remove_prefix(space+1);
    if(verb=="share" && valid(rest)){panel.shared=rest;return "ok";}
    if(verb=="dismiss"){
        if(panel.offered.empty() || rest!=std::to_string(panel.serial))return "stale";
        panel.offered.clear();
        return "ok";
    }
    return unavailable;
}catch(...){return unavailable;}
static void *args(void **a,int n){return (void*)(n==1 && a ? call((const char*)a[0]) : unavailable);}
static char def[]="const char*\0const char*\0command\0Exchange temporary MARINE targets for this project and panel.\0";
}
