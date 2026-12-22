#pragma once
#include <chrono>
#include "scope_surface.h"

namespace marine_scope {
using Clock=std::chrono::steady_clock;
static int (*registration)(const char *,void *);
static void *(*mainWindow)();
static void *(*current)(int,char *,int);
static void *(*getTrack)(void *,int);
static int (*playState)(void *);
static double (*position)(void *);
static void *(*create)(void *);
static void (*destroy)(void *);
static bool (*validate)(void *);
static int (*samples)(void *,int,int,double,int,double *);

// Adapted audio_hook_register_t from the same public SDK as preview_source_api.h.
// No access to hardware inputs, project routing, effects or output gain.
struct Hook {
    void (*onBuffer)(bool,int,double,Hook *);
    void *user1,*user2;
    int inputs,outputs;
    double *(*buffer)(bool,int);
};
static int (*registerAudio)(bool,Hook *);
static int (*getOutputs)();
static std::atomic<int> outputs{0};
static Monitor monitor;
static void listen(bool post,int count,double rate,Hook *hook) noexcept {
    // Some hosts supply GetBuffer but leave both counts at zero, including
    // REAPER 7.86 Dummy Audio. Query the active output count on the UI thread.
    int n=hook->outputs>0?hook->outputs:outputs.load(std::memory_order_relaxed);
    if (post && n>0 && hook->buffer && rate>=8000 && rate<=384000) {
        const double *l=hook->buffer(true,0);
        const double *r=n>1?hook->buffer(true,1):nullptr;
        if (l && (n==1 || r)) monitor.push(l,r,count,(unsigned)rate);
    }
}
static Hook hook{listen,nullptr,nullptr,0,0,nullptr};

class Projection {
    Screen screen;
    Surface surface;
    Trace trace;
    Analysis analysis;
    Box last{};
    std::vector<double> audio;
    std::vector<Pair> buffer,pending;
    int source=0,number=0,span=0,flags=0,hz=0;
    bool attached=false,attempted=false,stopped=false;
    uint64_t cursor=0;
    void *project=nullptr,*track=nullptr,*accessor=nullptr;
    Clock::time_point lastBuffer{},heartbeat{};
    std::string idle;
    void release() {
        if (attached && registerAudio(false,&hook)>0) {
            attached=false;
            monitor.reset();
        }
        if (accessor) { destroy(accessor); accessor=nullptr; }
        attempted=false; cursor=0; lastBuffer={};
    }
    bool timeline(int rate) {
        if (!track) return false;
        if (!accessor) accessor=create(track);
        if (!accessor) return false;
        validate(accessor);
        hz=rate;
        double end=position(project);
        int count=int(std::clamp(end,0.,.1)*hz);
        if (!count) return false;
        double start=std::max(0.,end-count/double(hz));
        audio.resize(count*2);
        if (samples(accessor,hz,2,start,count,audio.data())!=1) return false;
        buffer.resize(count);
        for (int i=0;i<count;++i) buffer[i]={clean(audio[i*2]),clean(audio[i*2+1])};
        return true;
    }
public:
    void close() {
        release(); surface.hide(); screen.reset();
        project=track=nullptr; last={}; source=0; hz=0;
        trace.clear(); trace.hz=0; buffer.clear(); idle.clear();
    }
    void watch() {
        if (source && (current(-1,nullptr,0)!=project ||
            Clock::now()-heartbeat>std::chrono::seconds(2))) close();
    }
    // 0 off, 1 OUT 1/2, 2 selected track pre-FX. Flags: dark, hold, channel << 2, scale << 4, view << 6.
    int tick(int src,int index,int ms,int mode,int rate) {
        if (!src) { close(); return 0; }
        if (src<1 || src>2 || !(ms==5 || ms==10 || ms==20 || ms==50) ||
            mode<0 || mode>=192 || (mode&48)==48 || (mode&12)==12 ||
            (mode>=64 && (mode&8)) || (mode>=128 && (mode&4)) || rate<8000 || rate>384000) { close(); return -1; }
        heartbeat=Clock::now();
        void *main=mainWindow(),*proj=current(-1,nullptr,0);
        void *target=src==2 && index>0 ? getTrack(proj,index-1) : nullptr;
        if (src!=source || project!=proj || target!=track) close();
        int clicks=surface.takeZoomClicks();
        View view=View(mode>>6);
        if ((mode>>6)!=(flags>>6)) clicks=0;
        if (clicks) mode=(mode&~48)|(((((mode>>4)&3)+clicks)%3)<<4);
        bool dirty=!source || flags!=mode || ms!=span || (src==2 && index!=number);
        int channel=(mode>>2)&3, gain=1<<((mode>>4)&3);
        bool reinterpretFrame=((flags^mode)&(192|12)) || (view==View::Scope && ms!=span);
        project=proj; track=target; source=src; number=index; span=ms; flags=mode;
        bool frozen=(mode&2) && !buffer.empty();
        bool wasStopped=stopped;
        stopped=(src==2 || frozen) && (playState(project)&3)!=1;
        dirty=dirty || wasStopped!=stopped;
        bool dark=(mode&1)!=0;
        Box b=surface.locate(main);
        if (!b.fits()) {
            if (last.w) { surface.hide(); last={}; release(); }
            if (!frozen) { trace.clear(); buffer.clear(); }
            return 2;
        }
        dirty=dirty || last.w!=b.w || last.h!=b.h || last.x!=b.x || last.y!=b.y || last.beam!=b.beam;
        std::string reason;
        bool fresh=false;
        if (frozen) {
            if (attached || accessor) release();
        } else {
            if (src==1) {
                int channels=getOutputs?getOutputs():0;
                if (channels!=outputs.load(std::memory_order_relaxed)) {
                    release(); trace.clear(); buffer.clear(); dirty=true;
                    outputs.store(channels,std::memory_order_relaxed);
                }
                if (!attempted) {
                    attempted=true;
                    if (!attached) attached=registerAudio && registerAudio(true,&hook)>0;
                }
                if (!attached) reason="OUTPUT UNAVAILABLE";
                else if ((fresh=monitor.pull(pending,hz,cursor))) {
                    buffer.swap(pending); lastBuffer=heartbeat;
                }
                else if (heartbeat-lastBuffer>std::chrono::milliseconds(250)) reason="WAITING FOR OUTPUT";
                else reason=idle;
            } else if (!track) reason="SELECT TRACK";
            else if (stopped) reason="STOPPED";
            else if (!(fresh=timeline(rate))) reason="NO PRE-FX AUDIO";
            if (!fresh && !reason.empty()) { trace.clear(); buffer.clear(); }
        }
        // Keep the last complete stereo block for mode changes on HOLD. A
        // failed ring read may have partially overwritten pending, never buffer.
        if (fresh || (reinterpretFrame && !buffer.empty())) {
            int oldRate=trace.hz;
            if (view==View::Scope) trace.capture(buffer,hz,ms,channel);
            else trace.window(buffer,hz,Analysis::length(hz));
            if (src==1 && outputs.load(std::memory_order_relaxed)==1) trace.stereo=false;
            if (trace.peak<.000001) {
                reason="NO SIGNAL";
                trace.clear();
                if (!frozen) buffer.clear();
            } else if (view!=View::Scope) {
                analysis.compute(trace,view,channel==1);
                if (trace.data.size()<64) reason="WAITING FOR OUTPUT";
            }
            dirty=dirty || oldRate!=hz || reason.empty();
        }
        if (trace.data.empty() && reason.empty()) reason=frozen?"NO SIGNAL":"WAITING FOR OUTPUT";
        if (dirty || idle!=reason) {
            idle=reason;
            std::string name=src==1?(outputs.load()==1?"OUT 1 MONO":"OUT 1/2"):
                target?"TR "+std::to_string(index)+" PRE-FX":"TRACK PRE-FX";
            screen.render(b,dark,trace,span,channel,frozen,name,idle,gain,stopped,view,&analysis);
            if (!surface.show(main,b,screen.pixels.data())) { close(); return -1; }
            last=b;
        }
        // Keep the usual status in the low nibble. On a key click, tell the
        // panel which zoom to send back on subsequent heartbeats (also HOLD).
        int status=frozen?3:idle.empty()?1:4;
        return status | (clicks?((1+((mode>>4)&3))<<4):0);
    }
};
static Projection display;
static void watch() { display.watch(); }
static int scope(int source,int track,int ms,int flags,int rate) {
    try { return display.tick(source,track,ms,flags,rate); }
    catch (...) { display.close(); return -1; }
}
static void *invoke(void **v,int n) {
    auto arg=[&](int i){return (int)(intptr_t)v[i];};
    return (void *)(intptr_t)(n==5?scope(arg(0),arg(1),arg(2),arg(3),arg(4)):-1);
}
static char desc[]="int\0int,int,int,int,int\0source,track,ms,flags,rate\0Scope overlay heartbeat. 0 hide, 1 output, 2 pre-FX. Flags: dark=1, hold=2, L=4, R=8, 2x=16, 4x=32. FFT=64 (MS=4, tilt 3/4.5=16/32), VEC=128.";
static void shutdown() {
    if (!registration) return;
    display.close();
    registration("-timer",(void *)watch);
    registration("-APIdef_MarineDeck_ScopeView",desc);
    registration("-APIvararg_MarineDeck_ScopeView",(void *)invoke);
    registration("-API_MarineDeck_ScopeView",(void *)scope);
    registration("-APIdef_MarineDeck_Scope",desc);
    registration("-APIvararg_MarineDeck_Scope",(void *)invoke);
    registration("-API_MarineDeck_Scope",(void *)scope);
    registration=nullptr;
}
static void setup(int (*add)(const char *,void *),void *(*get)(const char *)) {
    if (registration) return;
#define SCOPE_FN(name,api) if (!(name=reinterpret_cast<decltype(name)>(get(api)))) return
    SCOPE_FN(mainWindow,"GetMainHwnd");
    SCOPE_FN(current,"EnumProjects");
    SCOPE_FN(getTrack,"GetTrack");
    SCOPE_FN(playState,"GetPlayStateEx");
    SCOPE_FN(position,"GetPlayPositionEx");
    SCOPE_FN(create,"CreateTrackAudioAccessor");
    SCOPE_FN(destroy,"DestroyAudioAccessor");
    SCOPE_FN(validate,"AudioAccessorValidateState");
    SCOPE_FN(samples,"GetAudioAccessorSamples");
#undef SCOPE_FN
    registerAudio=reinterpret_cast<decltype(registerAudio)>(get("Audio_RegHardwareHook"));
    getOutputs=reinterpret_cast<decltype(getOutputs)>(get("GetNumAudioOutputs"));
    registration=add;
    if (!add("timer",(void *)watch) || !add("API_MarineDeck_Scope",(void *)scope) ||
        !add("APIvararg_MarineDeck_Scope",(void *)invoke) ||
        !add("APIdef_MarineDeck_Scope",desc) ||
        !add("API_MarineDeck_ScopeView",(void *)scope) ||
        !add("APIvararg_MarineDeck_ScopeView",(void *)invoke) ||
        !add("APIdef_MarineDeck_ScopeView",desc)) shutdown();
}
}
