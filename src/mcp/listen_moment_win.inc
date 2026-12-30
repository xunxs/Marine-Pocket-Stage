// Only the local deck can annotate a live comparison. A button-down is one
// synchronous sample. "project" is the sole hand-off to ordinary point::tap.
// Menus can pump messages, so pin task, completed rounds, revision and play.
static const char *listenMoment(const char *command,const char *text) try {
    if(GetCurrentThreadId()!=uiThread || !command || !text || !current())return "";
    std::string cmd(command,strnlen(command,161));
    if(cmd.size()>160 || cmd.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyz. ")!=cmd.npos)return "";
    std::istringstream input(cmd);
    std::string op,surface,key,extra;
    if(!(input>>op>>surface) || surface!=point::panel.token)return "stale";
    if(*text && op!="set")return "";
    bool tap=op=="tap";
    if(tap && cmd!="tap "+surface)return "";
    if(!reviewed || !task.active)return tap ? "project" : "";
    const int elapsed=audition.elapsedMs();
    if(tap && elapsed<0 && playState()!=0)return "project";
    if(executing)return "busy";
    if(!stillValid() || surface!=point::panel.token)return "changed";
    if(playState()!=0)return "transport";
    auto &plan=plans.at(waiting);
    ReplayWindow window;
    if(plan.listenOnce || plan.metricsOnly || !offline.reply.empty() || !window.read() ||
       audition.baseline.size()!=window.ms*(rate/1000)*2)return "";
    auto &marks=task.moments;
    auto &items=marks.items;
    static constexpr unsigned limit=16;
    auto &reply=marks.reply;
    if(!tap){
        if(!(input>>key))return "changed";
        auto stamp=replayStamp();
        auto ticket=stamp+"."+std::to_string(marks.revision)+"."+std::to_string(audition.playback)+
                    (elapsed<0 ? ".0" : ".1");
        if(op=="list"){
            if(key!=stamp || input>>extra)return "changed";
            reply=ticket+" "+std::to_string(window.ms)+" "+(elapsed<0 ? "0" : "1")+"\n";
            for(const auto &m:items){
                reply+=std::to_string(m.id)+" "+std::to_string(m.round)+" "+std::to_string(m.offset)+
                       " "+std::to_string(m.end)+" "+(m.estimate ? "1" : "0")+" "+m.intent+"\n";
            }
            return reply.c_str();
        }
        if(key!=ticket)return "changed";
        if(elapsed>=0)return "playing";
    }
    uint64_t id=0;
    if(op=="wipe"){
        if(items.empty() || input>>extra)return "changed";
        items.clear();reply.clear();++marks.revision;
        return "ok";
    }
    if(!tap && !(input>>id))return "changed";
    auto item=std::find_if(items.begin(),items.end(),[id](const auto &m){return m.id==id;});
    if(id && item==items.end())return "changed";
    if(op=="drop"){
        if(!id || input>>extra)return "changed";
        items.erase(item);reply.clear();++marks.revision;
        return "ok";
    }
    unsigned round=task.heard,at=0,end=0;
    bool estimate=tap;
    if(tap){
        if(elapsed<0)return "stopped";
        at=unsigned(elapsed);
    }else{
        if(op!="set" || !(input>>round>>at>>end) || input>>extra)return "invalid";
        if(id && round!=item->round)return "changed";
        if(id && at==item->offset && end==item->end)estimate=item->estimate;
    }
    if(round>task.rounds.size() || at>=window.ms || (end && (end<=at || end>window.ms)) ||
       (round && task.rounds[round-1].samples.size()!=audition.baseline.size()))return "invalid";
    if(!id && items.size()>=limit)return "full";
    std::string intent(text,strnlen(text,241));
    if(!intent.empty() && (intent.size()>240 || wide(intent).empty() ||
        std::any_of(intent.begin(),intent.end(),[](unsigned char c){return c<32 || c==127;})))return "invalid";
    if(id && item->offset==at && item->end==end && item->intent==intent)return "ok";
    if(!marks.revision){
        if(window.position=="post_fx" || window.position=="post_fader")window.track=offline.track;
        marks.window=std::move(window);
    }
    reply=tap ? "ok "+std::to_string(round)+" "+std::to_string(at) : "ok";
    ListenMoments::Item next{id ? id : marks.revision+1,round,at,end,estimate,std::move(intent)};
    if(id)*item=std::move(next);else items.push_back(std::move(next));
    ++marks.revision;
    return reply.c_str();
}catch(...){return "";}
static void *listenMomentArgs(void **args,int n){
    return (void*)(args && n==2 ? listenMoment((const char*)args[0],(const char*)args[1]) : "");
}
static char listenMomentDef[]="const char*\0const char*,const char*\0command,intent\0Mark a local comparison time for its caller. Never select, authorize or write.\0";
