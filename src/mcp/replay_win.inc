// Pocket Stage and the review window hear the same task. This local API
// has no remote verb, file access, selection, authorization or write path.
static const char *localReplay(const char *choice){
    if(GetCurrentThreadId()!=uiThread || !choice || executing || !task.active || !stillValid() ||
       plans.at(waiting).listenOnce || audition.baseline.empty() || !offline.reply.empty())return "";
    // A native menu can pump messages. Tie every choice to what was visible
    // when it opened, including the last completed round and its monitor gain.
    auto stamp=std::to_string(gallery)+"."+std::to_string(task.rounds.size());
    if(!*choice){
        unsigned start=0,ms=0;
        if(std::sscanf(plans.at(waiting).ops.c_str(),"q,%*u,%*u,%*u,%u,%u",&start,&ms)!=2 || !ms)return "";
        const auto peak=std::max(task.localPeak,audition.monitorPeak());
        static std::string menu;
        menu=stamp+" "+(offline.position.empty() ? "pre_fx" : offline.position)+" "+
             std::to_string(start)+" "+std::to_string(ms)+" "+(offline.source=="in_mix" ? "in_mix" : "project")+
             " "+std::to_string(std::lround(200*std::log10(Audition::localScale/32767./peak)));
        return menu.c_str();
    }
    std::istringstream request(choice);
    std::string token,action,extra;
    if(!(request>>token>>action) || token!=stamp || request>>extra)return "changed";
    if(action=="stop"){audition.stop();return "ok";}
    if(playState()!=0)return "transport";
    for(unsigned n=0;n<=task.rounds.size();++n){
        if(action!=std::to_string(n))continue;
        executing=true;
        const bool played=playReview(n);
        executing=false;
        return played ? "ok" : "unavailable";
    }
    return "unavailable";
}
static void *localReplayArgs(void **args,int n){
    return (void*)localReplay(n==1 ? (const char*)args[0] : nullptr);
}
static char localReplayDef[]="const char*\0const char*\0choice\0List or replay completed comparison rounds locally. Never select or write.\0";
