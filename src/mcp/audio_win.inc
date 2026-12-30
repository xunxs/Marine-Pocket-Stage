// Accessors live for one synchronous read on REAPER's main thread. Only
// summaries of accessor reads go to the bridge. A task holds at most four stems.
static void *(*trackAt)(void*,int);
static void *(*createAccessor)(void*);
static void (*destroyAccessor)(void*);
static int (*getSamples)(void*,int,int,double,int,double*);
static bool (*accessorChanged)(void*);
static int (*audioRevision)(void*);
static bool audioReady;
static void installAudio(Host *h){
    trackAt=(decltype(trackAt))h->get("GetTrack");
    createAccessor=(decltype(createAccessor))h->get("CreateTrackAudioAccessor");
    destroyAccessor=(decltype(destroyAccessor))h->get("DestroyAudioAccessor");
    getSamples=(decltype(getSamples))h->get("GetAudioAccessorSamples");
    accessorChanged=(decltype(accessorChanged))h->get("AudioAccessorStateChanged");
    audioRevision=(decltype(audioRevision))h->get("GetProjectStateChangeCount");
    audioReady=trackAt && createAccessor && destroyAccessor && getSamples && accessorChanged;
}
using Samples=std::vector<double>;
static constexpr int rate=48000;
struct Audition {
    static constexpr int localScale=28000; // Existing local playback headroom.
    std::vector<Samples> stems;
    Samples baseline,candidate;
    double baselinePeak=0,candidatePeak=0;
    double monitorPeak() const{return std::max({1.,baselinePeak,candidatePeak});}
    std::string summary;
    std::vector<char> wav;
    uint64_t playback=0;
    ULONGLONG startedUs=0;
    unsigned sliceStart=0,sliceEnd=0; // Last successful excerpt, in the original comparison clock.
    // PlaySoundW has no audible sample cursor. Never extrapolate past the
    // submitted PCM, or reuse the previous start after a failed replay.
    int elapsedMs() const{
        if(wav.empty())return -1;
        auto now=audioMicros();
        if(now<startedUs)return -1;
        auto ms=(now-startedUs)/1000;
        return ms<(wav.size()-44)/(rate/1000*4) ? int(sliceStart+ms) : -1;
    }
    void stop(){
        ++playback;
        if(!wav.empty())PlaySoundW(nullptr,nullptr,0);
        wav.clear();
    }
    template<class T> bool listen(const std::vector<T> &data,double peak,unsigned start=0,unsigned end=0){
        constexpr size_t perMs=(rate/1000)*2;
        const size_t first=start*perMs,last=end ? end*perMs : data.size();
        if((!end && start) || first>=last || last>data.size() || playState()!=0)return false;
        stop();
        sliceStart=sliceEnd=0;
        wav.resize(44+(last-first)*2);
        auto put=[this](int i,DWORD x){memcpy(wav.data()+i,&x,4);};
        memcpy(wav.data(),"RIFF",4);put(4,wav.size()-8);
        memcpy(wav.data()+8,"WAVEfmt ",8);put(16,16);put(20,0x00020001);
        put(24,rate);put(28,rate*4);put(32,0x00100004);
        memcpy(wav.data()+36,"data",4);put(40,(last-first)*2);
        for(size_t i=0;i<last-first;++i){
            short v=short(data[first+i]/peak*localScale);
            memcpy(wav.data()+44+2*i,&v,2);
        }
        if(PlaySoundW((LPCWSTR)wav.data(),nullptr,SND_MEMORY|SND_ASYNC|SND_NODEFAULT)){
            sliceStart=start;sliceEnd=end;
            startedUs=audioMicros();
            return true;
        }
        wav.clear();
        return false;
    }
};
static Audition audition;
static std::string metrics(const Samples &s,double *measuredPeak=nullptr){
    double peak=0,left=0,right=0,cross=0;
    for(size_t i=0;i<s.size();i+=2){
        double l=s[i],r=s[i+1];
        peak=std::max({peak,std::abs(l),std::abs(r)});
        left+=l*l;right+=r*r;cross+=l*r;
    }
    if(measuredPeak)*measuredPeak=peak;
    auto db=[](double x){return x>0 ? std::to_string(20*std::log10(x)) : std::string("null");};
    return std::string(R"("valid":true,"state":")")+(peak ? "measured" : "silent")+
        R"(","frames":)"+std::to_string(s.size()/2)+R"(,"sample_peak_dbfs":)"+db(peak)+
        R"(,"rms_dbfs":)"+db(std::sqrt((left+right)/s.size()))+
        R"(,"lr_correlation":)"+(left && right ? std::to_string(cross/std::sqrt(left*right)) : "null");
}
// A measurement can yield between tracks. Keep only the fixed Action's
// validated description and summaries, never a track, accessor or PCM buffer.
struct Measurement {
    uint64_t id=0;
    ULONGLONG stopAt=0;
    int revision=0,transport=0;
    size_t done=0,failed=0;
    std::string reply,items,retry,compare;
    const char *aborted=nullptr;
    const char *check(){
        if(aborted)return aborted;
        if(!measureLive(id))aborted="CANCELLED";
        else if(!current())aborted="PROJECT_CHANGED";
        else if(!audioRevision || audioRevision(bound)!=revision)aborted="SNAPSHOT_CHANGED";
        else if(playState()!=transport || (transport&4))aborted="TRANSPORT_CHANGED";
        return aborted;
    }
};
static std::string capture(int index,const std::string &id,int start,Samples &out,
                           ULONGLONG until,const char *&phase,Measurement *batch){
    phase="accessor";
    if(!audioReady)return "ACCESSOR_UNAVAILABLE";
    if(audioMicros()>=until)return "READ_TIMEOUT";
    auto t=trackAt(bound,index-1);
    if(!t)return "STALE_TARGET";
    if(batch && !audioTrackMatches(t,id))return batch->aborted="STALE_TARGET";
    std::unique_ptr<void,decltype(destroyAccessor)> source(createAccessor(t),destroyAccessor);
    if(!source)return "ACCESSOR_UNAVAILABLE";
    if(batch && batch->check())return batch->aborted;
    // On REAPER 7.86 successive reads on one accessor can repeat samples
    // across item boundaries. Read the bounded window (at most 4 s) once.
    if(audioMicros()>=until)return "READ_TIMEOUT";
    phase="samples";
    int rc=getSamples(source.get(),rate,2,start*.001,int(out.size()/2),out.data());
    if(batch && batch->check())return batch->aborted;
    if(audioMicros()>=until)return "READ_TIMEOUT";
    if(rc!=0 && rc!=1)return "READ_FAILED";
    phase="validate";
    bool changed=accessorChanged(source.get());
    if(audioMicros()>=until)return "READ_TIMEOUT";
    phase="cleanup";
    source.reset();
    if(audioMicros()>=until)return "READ_TIMEOUT";
    phase="validate";
    if(changed)return "SOURCE_CHANGED";
    if(!rc)return "NO_AUDIO";
    for(double v:out)if(!std::isfinite(v) || std::abs(v)>1e12)return "INVALID_SAMPLES";
    return audioMicros()>=until ? "READ_TIMEOUT" : "";
}
// Empty means the next unread stem needs a fresh UI turn. begin/trial
// always finish synchronously under their original shared 300 ms budget.
static std::string audioReply(const std::string &cmd,const std::string &reply,Measurement *batch=nullptr,
                              bool verifyStems=false){
    const bool initial=cmd.rfind("begin ",0)==0, trial=cmd.rfind("trial ",0)==0;
    auto error=[](std::string code){return R"({"state":"rejected","writes_performed":0,"error":")"+code+"\"}";};
    if(verifyStems && (!initial || batch || audition.stems.empty()))return error("SOURCE_CHANGED");
    if(!batch && !initial && !trial)return error("BAD_QUERY");
    if(batch && batch->check())return error(batch->aborted);
    auto split=reply.find('\n');
    if(split==std::string::npos || !current() || (playState()&4))return error("READ_UNAVAILABLE");
    std::istringstream input(reply.substr(5,split-5));
    int start,ms,index;
    if(!(input>>start>>ms) || start<0 || start>86400000 || ms<20 || ms>4000)return error("BAD_WINDOW");
    std::string id,reason,local;
    auto &items=batch ? batch->items : local;
    double before,after;
    size_t n=0;
    const size_t size=2*(rate/1000)*ms;
    Samples mix(!verifyStems && (initial || trial) ? size : 0);
    const auto slice=audioMicros();
    constexpr ULONGLONG budget=300000;
    while(input>>index>>id>>before>>after>>reason){
        if(index<1 || n>=4 || !std::isfinite(before) || !std::isfinite(after))return error("BAD_TARGETS");
        if(batch && n<batch->done){++n;continue;}
        const char *phase="media";
        Samples data;
        ULONGLONG elapsed=0;
        // The API returns status, not a frame count. Reject any unwritten samples.
        if(reason=="ok"){
            auto begin=audioMicros();
            if(batch && begin+budget>batch->stopAt){
                phase="queue";
                reason="BATCH_BUDGET_EXHAUSTED";
            }else{
                if(batch && begin-slice>=8000 && n>batch->done){
                    batch->done=n;
                    return {};
                }
                data.assign(size,std::nan(""));
                reason=capture(index,id,start,data,(batch ? begin : slice)+budget,phase,batch);
                elapsed=audioMicros()-begin;
                if(batch && batch->check())return error(batch->aborted);
            }
        }
        if(n)items+=",";
        items+=R"({"track_ref":")"+id+"\",";
        if(batch)items+=R"("elapsed_ms":)"+std::to_string(elapsed/1000.)+",";
        if(!reason.empty()){
            if(initial || trial)return error(reason);
            bool retry=reason=="READ_TIMEOUT" || reason=="BATCH_BUDGET_EXHAUSTED" || reason=="READ_FAILED";
            bool failed=retry || reason=="INVALID_SAMPLES" || reason=="SOURCE_CHANGED" ||
                        reason=="ACCESSOR_UNAVAILABLE" || reason=="STALE_TARGET" || reason=="SOURCE_UNAVAILABLE";
            if(failed){
                ++batch->failed;
                items+=std::string(R"("failure_stage":")")+phase+"\",";
                if(retry){
                    if(!batch->retry.empty())batch->retry+=",";
                    batch->retry+="\""+id+"\"";
                }
            }
            items+=std::string(R"("valid":false,"state":")")+(failed?"read_error":"unavailable")+
                   R"(","reason":")"+reason+"\"}";
        }else{
            if((trial || verifyStems) && (n>=audition.stems.size() || data!=audition.stems[n]))return error("SOURCE_CHANGED");
            if(verifyStems){++n;continue;}
            items+=metrics(data)+"}";
            for(size_t i=0;i<mix.size();++i)mix[i]+=data[i]*(initial ? before : after);
            if(initial)audition.stems.push_back(std::move(data));
        }
        ++n;
    }
    if(!n || !input.eof() || ((trial || verifyStems) && n!=audition.stems.size()))return error("READ_FAILED");
    if(batch && batch->check())return error(batch->aborted);
    if(!current() || (playState()&4))return error("PROJECT_CHANGED");
    auto json=reply.substr(split+1);
    if(json.empty() || json.back()!='}')return error("READ_FAILED");
    if(verifyStems)return json; // Do not replace the last round's samples, metrics or stems.
    json.pop_back();
    auto summary=R"("audio":{"stems":[)"+items+"]";
    if(batch){
        if(cmd.size()>2 && cmd.compare(cmd.size()-2,2," p")==0)summary+=R"(,"source":"project")";
        summary+=std::string(R"(,"partial":)")+(batch->failed ? "true" : "false")+
                 R"(,"failed_count":)"+std::to_string(batch->failed)+
                 R"(,"retryable_track_refs":[)"+batch->retry+"]";
    }
    if(initial || trial){
        if(initial)audition.baseline=std::move(mix);
        else audition.candidate=std::move(mix);
        summary+=R"(,"model":"pre_fx_media_times_fader_sum","excludes":["fx","pan","routing","mute_solo","fader_automation"],"baseline":{)"+
              metrics(audition.baseline,&audition.baselinePeak)+"}";
        if(trial)summary+=R"(,"candidate":{)"+metrics(audition.candidate,&audition.candidatePeak)+"}";
        audition.summary=summary+"}";
    }
    return json+","+summary+"}}";
}
