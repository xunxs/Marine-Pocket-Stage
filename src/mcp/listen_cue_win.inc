// One transient suggestion per live comparison. A receipt never says the
// user heard it. Losing the surface retires the suggestion, including its
// retry, without changing any of the user's independent marks or votes.
static ListenCue withdrawnCue(uint64_t revision){
    ListenCue next;
    next.revision=revision;
    next.field=R"("listen_cue":{"revision":)"+std::to_string(revision)+R"(,"state":"withdrawn"})";
    return next;
}
void ListenCue::expire(){
    if(end && surface!=point::panel.token)*this=withdrawnCue(revision+1);
}
static bool cueAudio(unsigned round){
    // Match playReview: pre-FX proves the source stems, a rendered trial
    // proves its own proposal and private MIDI readbacks, even after later rounds.
    return currentAudio(offline.process && round ? &task.rounds[round-1] : nullptr);
}
static std::string offerCue(const std::string &args,ULONG caller){
    auto error=[](const char *code){return std::string(R"({"error":")")+code+"\"}";};
    std::string projectRef,id,key,word;
    uint64_t expected=0;
    unsigned round=0,at=0,end=0;
    std::istringstream in(args);
    if(!(in>>projectRef>>id>>key>>expected>>word) || !token(id) || !token(key) ||
       expected>(uint64_t(1)<<53)-2)return error("BAD_QUERY");
    const bool withdraw=word=="withdraw";
    auto prefix=projectRef+" "+id+" "+key+" "+std::to_string(expected)+" ";
    if(withdraw){
        if(args!=prefix+word)return error("BAD_QUERY");
    }else{
        std::istringstream number(word);
        if(!(number>>round) || !(in>>at>>end) ||
           args!=prefix+std::to_string(round)+" "+std::to_string(at)+" "+std::to_string(end))
            return error("BAD_QUERY");
    }
    if(!reviewed || projectRef!="p_"+session || !stillValid() || !task.active || id!=waiting ||
       plans.at(id).key!=key || plans.at(id).listenOnce || plans.at(id).metricsOnly ||
       !offline.output.empty())return error("NOT_AUTHORIZED");
    if(!caller || caller!=task.owner)return error("WRONG_CLIENT");
    if(!point::cueLive(caller))return error("DECK_POINT_UNAVAILABLE");
    auto &cue=task.cue;
    cue.expire();
    // A lost reply may be retried only while that exact suggestion is current.
    const bool retry=cue.revision && expected==cue.revision-1 && cue.surface==point::panel.token && cue.round==round &&
                     cue.offset==at && cue.end==end && withdraw==!cue.end;
    if(!retry && (expected!=cue.revision || (withdraw && !cue.end)))return error("LISTEN_CUE_STALE");
    if(!withdraw){
        if(!offline.reply.empty())return error("RENDER_PENDING");
        if(playState()!=0)return error("LISTEN_CUE_TRANSPORT");
        ReplayWindow w;
        if(!w.read() || audition.baseline.size()!=w.ms*(rate/1000)*2 ||
           round>task.rounds.size() || (round && task.rounds[round-1].samples.size()!=audition.baseline.size()))
            return error("ROUND_UNAVAILABLE");
        if(at>=end || end>w.ms)return error("INVALID_RANGE");
        if(!cueAudio(round))return error("SOURCE_CHANGED");
        // The source check invokes the fixed Action and can pump UI messages.
        if(!point::cueLive(caller))return error("DECK_POINT_UNAVAILABLE");
        if(playState()!=0)return error("LISTEN_CUE_TRANSPORT");
        if(!retry){
            ListenCue next{expected+1,round,at,end,point::panel.token,{}};
            next.field=R"("listen_cue":{"revision":)"+std::to_string(next.revision)+
                R"(,"state":"offered","round":)"+std::to_string(round)+
                R"(,"offset_ms":)"+std::to_string(at)+R"(,"end_offset_ms":)"+std::to_string(end)+
                R"(,"project_ms":)"+std::to_string(w.start+at)+R"(,"project_end_ms":)"+std::to_string(w.start+end)+
                ","+w.fields()+"}";
            cue=std::move(next);
        }
    }else if(!retry){
        cue=withdrawnCue(expected+1);
        cue.surface=point::panel.token; // Only an explicit withdrawal on this surface can be retried.
    }
    return R"({"project_ref":")"+projectRef+R"(","plan_id":")"+id+
           R"(","idempotency_key":")"+key+"\","+cue.field+"}";
}
