// Accessors live for one synchronous read on REAPER's main thread. Only
// summaries of accessor reads go to the bridge. A task holds at most four stems.
static void *(*trackAt)(void*,int);
static void *(*createAccessor)(void*);
static void (*destroyAccessor)(void*);
static int (*getSamples)(void*,int,int,double,int,double*);
static bool (*accessorChanged)(void*);
static bool audioReady;
static void installAudio(Host *h){
    trackAt=(decltype(trackAt))h->get("GetTrack");
    createAccessor=(decltype(createAccessor))h->get("CreateTrackAudioAccessor");
    destroyAccessor=(decltype(destroyAccessor))h->get("DestroyAudioAccessor");
    getSamples=(decltype(getSamples))h->get("GetAudioAccessorSamples");
    accessorChanged=(decltype(accessorChanged))h->get("AudioAccessorStateChanged");
    audioReady=trackAt && createAccessor && destroyAccessor && getSamples && accessorChanged;
}
using Samples=std::vector<double>;
static constexpr int rate=48000;
struct Audition {
    std::vector<Samples> stems;
    Samples baseline,candidate;
    double baselinePeak=0,candidatePeak=0;
    double monitorPeak() const{return std::max({1.,baselinePeak,candidatePeak});}
    std::string summary;
    std::vector<char> wav;
    void stop(){
        if(!wav.empty())PlaySoundW(nullptr,nullptr,0);
        wav.clear();
    }
    void listen(bool second){
        const auto &data=second ? candidate : baseline;
        if(data.empty() || playState()!=0)return;
        stop();
        const double peak=monitorPeak();
        wav.resize(44+data.size()*2);
        auto put=[this](int i,DWORD x){memcpy(wav.data()+i,&x,4);};
        memcpy(wav.data(),"RIFF",4);put(4,wav.size()-8);
        memcpy(wav.data()+8,"WAVEfmt ",8);put(16,16);put(20,0x00020001);
        put(24,rate);put(28,rate*4);put(32,0x00100004);
        memcpy(wav.data()+36,"data",4);put(40,data.size()*2);
        for(size_t i=0;i<data.size();++i){
            short v=short(data[i]/peak*28000);
            memcpy(wav.data()+44+2*i,&v,2);
        }
        PlaySoundW((LPCWSTR)wav.data(),nullptr,SND_MEMORY|SND_ASYNC|SND_NODEFAULT);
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
static std::string capture(int index,int start,Samples &out,ULONGLONG until){
    if(!audioReady)return "ACCESSOR_UNAVAILABLE";
    if(GetTickCount64()>=until)return "READ_TIMEOUT";
    auto t=trackAt(bound,index-1);
    if(!t)return "STALE_TARGET";
    std::unique_ptr<void,decltype(destroyAccessor)> source(createAccessor(t),destroyAccessor);
    if(!source)return "ACCESSOR_UNAVAILABLE";
    // On REAPER 7.86 successive reads on one accessor can repeat samples
    // across item boundaries. Read the bounded window (at most 4 s) once.
    if(GetTickCount64()>=until)return "READ_TIMEOUT";
    int rc=getSamples(source.get(),rate,2,start*.001,int(out.size()/2),out.data());
    if(GetTickCount64()>=until)return "READ_TIMEOUT";
    if(rc!=0 && rc!=1)return "READ_FAILED";
    bool changed=accessorChanged(source.get());
    source.reset();
    if(GetTickCount64()>=until)return "READ_TIMEOUT";
    if(changed)return "SOURCE_CHANGED";
    if(!rc)return "NO_AUDIO";
    for(double v:out)if(!std::isfinite(v) || std::abs(v)>1e12)return "INVALID_SAMPLES";
    return GetTickCount64()>=until ? "READ_TIMEOUT" : "";
}
static std::string audioReply(const std::string &cmd,const std::string &reply){
    const bool initial=cmd.rfind("begin ",0)==0, trial=cmd.rfind("trial ",0)==0;
    auto error=[](std::string code){return R"({"state":"rejected","writes_performed":0,"error":")"+code+"\"}";};
    auto split=reply.find('\n');
    if(split==std::string::npos || !current() || (playState()&4))return error("READ_UNAVAILABLE");
    std::istringstream input(reply.substr(5,split-5));
    int start,ms,index;
    if(!(input>>start>>ms) || start<0 || start>86400000 || ms<20 || ms>4000)return error("BAD_WINDOW");
    std::string id,reason,items;
    double before,after;
    size_t n=0;
    const size_t size=2*(rate/1000)*ms;
    Samples mix(initial || trial ? size : 0);
    auto until=GetTickCount64()+300;
    while(input>>index>>id>>before>>after>>reason){
        if(index<1 || n>=4 || !std::isfinite(before) || !std::isfinite(after))return error("BAD_TARGETS");
        // The API returns status, not a frame count. Reject any unwritten samples.
        Samples data(size,std::nan(""));
        if(reason=="ok")reason=capture(index,start,data,until);
        if(n)items+=",";
        items+=R"({"track_ref":")"+id+"\",";
        if(!reason.empty()){
            if(initial || trial)return error(reason);
            bool failed=reason=="READ_FAILED" || reason=="INVALID_SAMPLES" ||
                        reason=="SOURCE_CHANGED" || reason=="READ_TIMEOUT";
            items+=std::string(R"("valid":false,"state":")")+(failed?"read_error":"unavailable")+
                   R"(","reason":")"+reason+"\"}";
        }else{
            items+=metrics(data)+"}";
            if(trial && (n>=audition.stems.size() || data!=audition.stems[n]))return error("SOURCE_CHANGED");
            for(size_t i=0;i<mix.size();++i)mix[i]+=data[i]*(initial ? before : after);
            if(initial)audition.stems.push_back(std::move(data));
        }
        ++n;
    }
    if(!n || !input.eof() || (trial && n!=audition.stems.size()))return error("READ_FAILED");
    if(!current() || (playState()&4))return error("PROJECT_CHANGED");
    auto json=reply.substr(split+1);
    if(json.empty() || json.back()!='}')return error("READ_FAILED");
    json.pop_back();
    auto summary=R"("audio":{"stems":[)"+items+"]";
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
