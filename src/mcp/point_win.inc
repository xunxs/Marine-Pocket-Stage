// A target (optionally with a reference) in each direction, plus explicit
// playback cues. All are transient and owned by the same UI-thread surface.
// Surface references and shared deltas never contain connection credentials.
// Service observations belong to the caller, independent of the UI surface.
namespace point {
static constexpr size_t maxTarget=4096;
// Explicit close/rebind is immediate. This only collects an abandoned panel.
// Synchronous REAPER menus block the deck's defer loop while a user reads.
static constexpr ULONGLONG abandonedAfterMs=120000;
static constexpr auto unavailable="unavailable";
// A short list of cues for the current surface. No samples, clock polling or
// inferred reaction-time offset. Two taps on a loop can have the same position.
struct Moments {
    struct Tap {
        uint64_t id;
        ULONGLONG when;
        long long us,ppm;
        int revision,repeat;
    };
    static constexpr size_t capacity=16;
    std::vector<Tap> taps;
    uint64_t dropped=0;
    std::string reply;

    const char *list(){
        const auto now=GetTickCount64();
        reply="m1 "+std::to_string(dropped);
        for(const auto &t:taps){
            reply+=" "+std::to_string(t.id)+" "+std::to_string(t.us)+" "+std::to_string(t.revision)+
                " "+std::to_string(t.ppm)+" "+std::to_string(t.repeat)+" "+std::to_string(now-t.when);
        }
        return reply.c_str();
    }
    const char *remove(std::string_view latest,bool all){
        if(taps.empty() || latest!=std::to_string(taps.back().id))return "changed";
        if(all)taps.clear();else taps.pop_back();
        if(taps.empty())dropped=0;
        return "ok";
    }
    const char *add(Tap t){
        const bool full=taps.size()==capacity;
        reply="ok "+std::to_string(t.id)+" "+std::to_string(t.us)+" "+
            std::to_string(std::min(taps.size()+1,capacity))+" "+std::to_string(dropped+full);
        taps.push_back(t);
        if(full){taps.erase(taps.begin());++dropped;}
        return reply.c_str();
    }
};

static struct {
    std::string token,shared,offered,demonstration;
    ULONGLONG heartbeat=0,serial=0;
    bool listenCues=false; // Registered by a deck that can display a comparison excerpt.
    Moments moments;
} panel;

// Private endpoint samples never travel over the pipe. At most 8 per
// binding (16 MiB total), with a caller check even for a valid reference.
struct Endpoint { ULONG owner; std::string ref,data; };
static std::vector<Endpoint> endpoints;
static constexpr size_t maxSample=2*1024*1024, maxDemo=180*1024;

// Checked by current() before every access, including a late heartbeat.
static void expire(){
    if(GetCurrentThreadId()!=uiThread)return;
    if(!enabled() || stale){endpoints.clear();panel={};}
    else if(!panel.token.empty() && GetTickCount64()-panel.heartbeat>=abandonedAfterMs)panel={};
}

// Query only on button-down. GetPlayPositionEx reports what is audible,
// unlike GetPlayPosition2Ex (the block being prepared) or the edit cursor.
static const char *tap(){
    const auto token=panel.token;
    if(!lookup || !playState || !audioRevision)return "changed";
    auto position=reinterpret_cast<double (*)(void*)>(lookup("GetPlayPositionEx"));
    auto speed=reinterpret_cast<double (*)(double,void*)>(lookup("Master_GetPlayRateAtTime"));
    auto repeat=reinterpret_cast<int (*)(void*,int)>(lookup("GetSetRepeatEx"));
    if(!position || !speed || !repeat)return "changed";
    const auto transport=playState();
    if(transport&4)return "recording";
    if((transport&3)!=1)return "stopped";
    const int revision=audioRevision(bound);
    const auto when=GetTickCount64();
    const auto seconds=position(bound);
    if(!std::isfinite(seconds) || std::abs(seconds)>9e9)return "changed";
    const auto rate=speed(seconds,bound);
    const auto loop=repeat(bound,-1);
    if(!std::isfinite(rate) || rate<.000001 || rate>9e9 || (loop!=0 && loop!=1) ||
       revision<0 || revision!=audioRevision(bound) || transport!=playState())return "changed";
    if(!current() || panel.token!=token)return unavailable;
    static uint64_t sequence=0; // No ID reuse on clear or reopening this panel.
    return panel.moments.add({++sequence,when,std::llround(seconds*1e6),std::llround(rate*1e6),revision,loop});
}

// A callback may close and reopen the panel while a fixed Action resolves
// its target. The original request must never acquire the new panel's token.
struct Request;
static Request *request;
struct Request {
    uint64_t id;
    std::string_view verb;
    std::string token;
    ULONG owner;
    Request(uint64_t id,std::string_view command,ULONG caller):id(id),verb(command.substr(0,command.find(' '))),owner(caller){
        if(verb=="observe" || ((verb=="point" || verb=="project" || verb=="cue") && !panel.token.empty())){
            token=panel.token;
            request=this;
        }
    }
    ~Request(){request=nullptr;}
};

static bool cueLive(ULONG caller){
    return panel.listenCues && !panel.token.empty() && request && request->verb=="cue" &&
           request->owner==caller && request->token==panel.token && measureLive(request->id);
}

static constexpr std::string_view with=" with ";
static bool valid(std::string_view target){
    return !target.empty() && target.size()<=maxTarget && target.front()!=' ' && target.back()!=' ' &&
        target.find("  ")==target.npos && target.find(with)==target.npos &&
        target.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ{} _.-")==target.npos;
}
static bool validPair(std::string_view payload){
    auto at=payload.find(with);
    if(at==payload.npos)return false;
    auto b=payload.substr(0,at),a=payload.substr(at+with.size());
    return a!=b && a.substr(0,3)=="p1 " && b.substr(0,3)=="p1 " && valid(a) && valid(b);
}
static const char *call(const char *input) try {
    if(GetCurrentThreadId()!=uiThread || !input || !enabled() || !current())return unavailable;
    constexpr size_t normal=5+32+1+2*maxTarget+with.size();
    const bool remember=std::strncmp(input,"remember ",9)==0;
    const size_t limit=remember ? maxSample+9 : std::strncmp(input,"demo_share ",11)==0 ? maxDemo+44 : normal;
    std::string_view cmd(input,strnlen(input,limit+1));
    if(cmd.size()>limit)return unavailable;
    if(cmd=="features")return "p2";
    if(cmd=="collaboration")return "c1";
    if(remember || cmd.substr(0,7)=="recall "){
        if(!active || !taken || !actionReply.empty() || !request || request->verb!="observe" ||
           !request->owner || !measureLive(request->id))return unavailable;
        if(!remember){
            auto ref=cmd.substr(7);
            for(auto &s:endpoints)if(s.owner==request->owner && s.ref==ref)return s.data.c_str();
            return "expired";
        }
        auto ref=nonce();
        if(ref.empty() || cmd.substr(9,2)!="o1")return unavailable;
        Endpoint sample{request->owner,"ob_"+ref,std::string(cmd.substr(9))};
        if(endpoints.size()==8)endpoints.erase(endpoints.begin());
        endpoints.emplace_back(std::move(sample));
        return endpoints.back().ref.c_str();
    }
    if(cmd=="open"){
        auto id=nonce();
        if(id.empty())return unavailable;
        panel={};
        panel.token=std::move(id);
        panel.heartbeat=GetTickCount64();
        return panel.token.c_str();
    }
    if(panel.token.empty())return unavailable;
    auto sep=cmd.find(' ');
    auto verb=cmd.substr(0,sep);
    auto rest=sep==cmd.npos ? std::string_view{} : cmd.substr(sep+1);
    const bool read=cmd=="read" || cmd=="moments" || cmd=="demo_read";
    if(read || verb=="offer" || verb=="offer_pair"){
        // Use the same request/peer deadline as the live audio reader.
        if(!active || !taken || !actionReply.empty() || !request || request->token!=panel.token ||
           !measureLive(request->id))return unavailable;
        if(read){
            if(request->verb!="project" && request->verb!="observe")return unavailable;
            if(cmd=="demo_read")return panel.demonstration.empty() ? "none" : panel.demonstration.c_str();
            if(cmd=="moments")return panel.moments.list();
            return panel.shared.empty() ? "none" : panel.shared.c_str();
        }
        if(request->verb!="point" || !(verb=="offer" ? valid(rest) : validPair(rest)))return unavailable;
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
        if(verb=="demo_key")return session.c_str(); // Public project identity, never the pipe secret.
        if(verb=="demo_clear"){panel.demonstration.clear();return "ok";}
        if(verb=="tap")return tap();
        if(verb=="list")return panel.moments.list();
        if(verb=="get")return panel.offered.empty() ? "none" : panel.offered.c_str();
        if(verb=="clear"){panel.shared.clear();return "ok";}
        if(verb=="close"){panel={};return "ok";}
        return unavailable;
    }
    rest.remove_prefix(space+1);
    if(verb=="demo_share" && rest.size()<=maxDemo && rest.substr(0,2)=="o1"){
        panel.demonstration=rest;
        return "ok";
    }
    if(verb=="pop" || verb=="wipe")return panel.moments.remove(rest,verb=="wipe");
    if((verb=="share" && valid(rest)) || (verb=="pair" && validPair(rest))){
        panel.shared=rest;
        return "ok";
    }
    if(verb=="dismiss"){
        if(panel.offered.empty() || rest!=std::to_string(panel.serial))return "stale";
        panel.offered.clear();
        return "ok";
    }
    return unavailable;
}catch(...){return unavailable;}
static void *args(void **a,int n){return (void*)(n==1 && a ? call((const char*)a[0]) : unavailable);}
static char def[]="const char*\0const char*\0command\0Exchange temporary targets and playback cues for this project and panel.\0";
}
