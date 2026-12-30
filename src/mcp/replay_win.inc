// Pocket Stage and the review window hear the same task. This local API
// has no remote verb, file access, selection, authorization or write path.
static std::string replayStamp(){
    return std::to_string(gallery)+"."+std::to_string(task.rounds.size());
}
bool ReplayWindow::read(){
    position=offline.position.empty() ? "pre_fx" : offline.position;
    source=offline.source=="in_mix" ? "in_mix" : "project";
    if(position=="post_fx" || position=="post_fader")track=offline.track;
    return std::sscanf(plans.at(waiting).ops.c_str(),"q,%*u,%*u,%*u,%u,%u",&start,&ms)==2 &&
           start<=86400000 && ms>=20 && ms<=localRenderMs &&
           (ms<=4000 || (position!="pre_fx" && !plans.at(waiting).sharesAudio && !plans.at(waiting).metricsOnly));
}
std::string ReplayWindow::fields() const{
    auto out=R"("position":")"+position+R"(","source":")"+source+R"(","start_ms":)"+std::to_string(start)+
        R"(,"duration_ms":)"+std::to_string(ms);
    if(!track.empty())out+=R"(,"track_ref":")"+track+"\"";
    return out;
}
std::string ListenMoments::field() const{
    const auto &w=window;
    auto out=R"("listen_moments":{"revision":)"+std::to_string(revision)+","+w.fields()+R"(,"items":[)";
    for(const auto &m:items){
        if(out.back()!='[')out+=",";
        out+=R"({"id":)"+std::to_string(m.id)+R"(,"round":)"+std::to_string(m.round)+
             R"(,"offset_ms":)"+std::to_string(m.offset)+R"(,"project_ms":)"+std::to_string(w.start+m.offset)+
             R"(,"clock":")"+(m.estimate ? "playback_elapsed_estimate" : "manual")+"\"";
        if(m.end)out+=R"(,"end_offset_ms":)"+std::to_string(m.end)+R"(,"project_end_ms":)"+std::to_string(w.start+m.end);
        if(!m.intent.empty()){
            out+=R"(,"intent":")";
            for(char c:m.intent){
                if(c=='"' || c=='\\')out+='\\';
                out+=c;
            }
            out+='"';
        }
        out+="}";
    }
    return out+"]}";
}
static const char *localReplay(const char *choice){
    if(GetCurrentThreadId()!=uiThread || !choice || executing || !task.active || !stillValid() ||
       plans.at(waiting).listenOnce || audition.baseline.empty() || !offline.reply.empty())return "";
    // A native menu can pump messages. Tie every choice to what was visible
    // when it opened, including the last completed round and its monitor gain.
    auto stamp=replayStamp();
    if(!*choice){
        ReplayWindow w;
        if(!w.read())return "";
        const auto peak=std::max(task.localPeak,audition.monitorPeak());
        static std::string menu;
        menu=stamp+" "+w.position+" "+std::to_string(w.start)+" "+std::to_string(w.ms)+" "+w.source+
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

// A separate local API lets older panels and hosts keep their replay protocol.
// One menu, one decision. Neither the playback cursor nor any permission is
// read as a vote. Never invoke a project Action, the renderer or the player.
// open <replay stamp> -> <ticket> <through round> <opinion or unset>
// check <ticket> -> the same snapshot, without issuing or consuming a ticket.
// <ticket> <opinion or close> -> ok on success. Numbered opinions start at 1.
static const char *localFeedback(const char *input) try {
    if(GetCurrentThreadId()!=uiThread || !input)return "";
    std::string_view cmd(input,strnlen(input,97));
    auto split=cmd.find(' ');
    if(!split || split==cmd.npos)return "changed";
    auto key=cmd.substr(0,split),value=cmd.substr(split+1);
    const bool open=key=="open",check=key=="check";
    auto ticket=check ? value : key;
    if(!open && (ticket.empty() || ticket!=task.feedbackTicket))return "changed";
    if(!open && !check){
        task.feedbackTicket.clear(); // Consume even on cancellation or a late busy result.
        if(value=="close")return "ok";
    }
    if(cmd.size()>96)return "changed";
    if(executing || !reviewed || !task.active || !stillValid() || plans.at(waiting).listenOnce ||
       task.rounds.empty() || audition.baseline.empty() || !offline.reply.empty())return "";
    auto &f=task.feedback;
    auto stamp=replayStamp();
    auto prefix=stamp+"."+std::to_string(f.revision)+".";
    if(open){
        if(value!=stamp)return "changed";
        auto id=nonce();
        if(id.empty())return "";
        task.feedbackTicket=prefix+id;
    }else if(ticket.substr(0,prefix.size())!=prefix)return "changed";
    else if(playState()!=0)return "transport";
    if(open || check){
        static std::string menu;
        menu=task.feedbackTicket+" "+std::to_string(f.through)+" "+(f.round ? std::to_string(f.round) : f.choice);
        return menu.c_str();
    }
    unsigned round=0;
    for(unsigned n=1;n<=task.rounds.size();++n)if(value==std::to_string(n))round=n;
    if(!round && value!="original" && value!="none" && value!="try_again" &&
       !(value=="withdrawn" && f.revision && f.choice!="withdrawn"))return "unavailable";
    f={f.revision+1,unsigned(task.rounds.size()),round,round ? "round" : std::string(value)};
    return "ok";
}catch(...){return "";}
static void *localFeedbackArgs(void **args,int n){
    return (void*)localFeedback(n==1 && args ? (const char*)args[0] : nullptr);
}
static char localFeedbackDef[]="const char*\0const char*\0command\0Express a listening preference on a live comparison. Never select, authorize or write.\0";
