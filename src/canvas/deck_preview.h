#pragma once

#include <cstdint>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <pthread.h>
#endif

#include "preview_guard.h"

// One isolated hardware preview. The source and lock live until StopPreview
// returns. REAPER owns the audio callback, never the Lua panel.
//
// MarineDeck_Audition(file, db, ms, automatic) keeps its original behaviour
// (original speed, no loop). MarineDeck_AuditionEx adds a playback rate
// (rateX100000), pitch preservation and looping; it is only offered when the
// host exposes ReaperGetPitchShiftAPI, otherwise callers keep the original
// speed. Position queries always report the source position in milliseconds,
// so the panel's waveform and beat grid follow the sounding audio.
namespace marine_preview {
// Layout of preview_register_t in the public REAPER SDK (reaper_plugin.h).
struct Preview {
#ifdef _WIN32
    CRITICAL_SECTION lock;
#else
    pthread_mutex_t lock;
#endif
    PCM_source *source;
    int output;
    double position;
    bool loop;
    double volume;
    double peaks[2];
    void *track;
};
static Preview player{};
static std::atomic<bool> autoLevel{true};
static PCM_source *(*openFile)(const char *);
static void (*destroy)(PCM_source *);
static int (*play)(Preview *);
static int (*stop)(Preview *);
static int (*reg)(const char *,void *);
static constexpr double minRate=0.25, maxRate=4.0;

static void finish() {
    if (!player.source) return;
    stop(&player);
    delete player.source;
    player.source=nullptr;
}
static int update(int db,int ms,int automatic) {
    if (!player.source) return -1;
#ifdef _WIN32
    EnterCriticalSection(&player.lock);
    if (ms!=-1) {
        player.volume=previewGain(db);
        autoLevel.store(automatic!=0,std::memory_order_relaxed);
        if (ms>=0) player.position=ms*.001/static_cast<PreviewSource*>(player.source)->playbackRate();
    }
    const double t=player.position;
    LeaveCriticalSection(&player.lock);
#else
    pthread_mutex_lock(&player.lock);
    if (ms!=-1) {
        player.volume=previewGain(db);
        autoLevel.store(automatic!=0,std::memory_order_relaxed);
        if (ms>=0) player.position=ms*.001/static_cast<PreviewSource*>(player.source)->playbackRate();
    }
    const double t=player.position;
    pthread_mutex_unlock(&player.lock);
#endif
    return static_cast<PreviewSource*>(player.source)->positionMs(t);
}
// rate is the playback speed multiplier, ms the source start offset.
static int start(const char *path,int db,int ms,int automatic,double rate,bool preserve,bool loop) {
    if (!path || !*path) return -1;
    finish();
    if (!(rate>0)) rate=1.0;
    if (rate!=1.0 && (!pitchShiftAvailable() || rate<minRate || rate>maxRate)) return -1;
    auto *source=openFile(path);
    if (!source) return -1;
    if (ms<0 || ms*.001>=source->GetLength() || source->GetNumChannels()<1 ||
        source->GetSampleRate()<=0) { destroy(source); return -1; }
    autoLevel.store(automatic!=0,std::memory_order_relaxed);
    auto *wrapped=new PreviewSource(source,destroy,autoLevel,rate,preserve,loop);
    if (!wrapped->ready()) { delete wrapped; return -1; }
    player.source=wrapped;
    player.output=0;
    player.track=nullptr;
    player.position=ms*.001/rate;
    player.peaks[0]=player.peaks[1]=0;
    player.volume=previewGain(db);
    player.loop=loop;
    if (play(&player)) return ms;
    delete player.source;
    player.source=nullptr;
    return -1;
}
static int audition(const char *path,int db,int ms,int automatic) {
    if (!path || !*path) {
        if (ms==-2) { finish(); return -1; }
        return update(db,ms,automatic);
    }
    return start(path,db,ms,automatic,1.0,true,false);
}
// rate is passed as an integer scaled by 100000 (125000 = 1.25x) so the
// vararg fallback uses the same integer convention as the rest of the API.
static int auditionEx(const char *path,int db,int ms,int automatic,int rate,int preserve,int loop) {
    if (!path || !*path) return -1;
    return start(path,db,ms,automatic,rate/100000.0,preserve!=0,loop!=0);
}
// Bit 0: playback speed and pitch preservation are available in this host.
static int info(int what) {
    if (what!=0) return 0;
    return pitchShiftAvailable() ? 1 : 0;
}
static void *vararg(void **args,int n) {
    auto number=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(args[i]));};
    int result=n==4 ? audition(static_cast<const char *>(args[0]),number(1),number(2),number(3)) : -1;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static void *varargEx(void **args,int n) {
    if (n<4) return reinterpret_cast<void *>(static_cast<intptr_t>(-1));
    auto number=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(args[i]));};
    double rate=1.0;
    if (n>4 && args[4]) rate=*static_cast<double *>(args[4]);
    if (!(rate>0)) rate=1.0;
    const int preserve=n>5 && args[5] ? number(5) : 1;
    const int loop=n>6 && args[6] ? number(6) : 0;
    const int result=auditionEx(static_cast<const char *>(args[0]),number(1),number(2),number(3),
        static_cast<int>(rate*100000.0+0.5),preserve,loop);
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static void *varargInfo(void **,int) {
    return reinterpret_cast<void *>(static_cast<intptr_t>(info(0)));
}
static char definition[]="int\0const char*,int,int,int\0file,db,ms,automatic\0Preview audio with independent level. Empty file: ms -1 query, -2 stop, -3 change gain, otherwise seek.";
static char definitionEx[]="int\0const char*,int,int,int,double,int,int\0file,db,ms,automatic,rate,preserve,loop\0Preview at a playback rate (1=original), optional pitch preservation and looping. ms is the source start offset. Returns source ms or -1.";
static char definitionInfo[]="int\0int\0what\0Preview capabilities. what=0: bit 0 variable speed / pitch preservation.";
static void unload() {
    if (!reg) return;
    finish();
    createPitchShift=nullptr;
    reg("-APIdef_MarineDeck_Audition",definition);
    reg("-APIvararg_MarineDeck_Audition",(void *)vararg);
    reg("-API_MarineDeck_Audition",(void *)audition);
    reg("-APIdef_MarineDeck_AuditionEx",definitionEx);
    reg("-APIvararg_MarineDeck_AuditionEx",(void *)varargEx);
    reg("-API_MarineDeck_AuditionEx",(void *)auditionEx);
    reg("-APIdef_MarineDeck_AuditionInfo",definitionInfo);
    reg("-APIvararg_MarineDeck_AuditionInfo",(void *)varargInfo);
    reg("-API_MarineDeck_AuditionInfo",(void *)info);
    reg=nullptr;
#ifdef _WIN32
    DeleteCriticalSection(&player.lock);
#else
    pthread_mutex_destroy(&player.lock);
#endif
}
static void install(int (*registration)(const char *,void *),void *(*get)(const char *)) {
    if (reg) return;
    openFile=reinterpret_cast<decltype(openFile)>(get("PCM_Source_CreateFromFile"));
    destroy=reinterpret_cast<decltype(destroy)>(get("PCM_Source_Destroy"));
    play=reinterpret_cast<decltype(play)>(get("PlayPreview"));
    stop=reinterpret_cast<decltype(stop)>(get("StopPreview"));
    // Optional: older hosts or minimal SDK subsets may not provide it. Probe
    // the current API version once so the panel knows whether a real speed
    // change is possible before offering one.
    createPitchShift=reinterpret_cast<decltype(createPitchShift)>(get("ReaperGetPitchShiftAPI"));
    if (createPitchShift) {
        auto *probe=createPitchShift(REAPER_PITCHSHIFT_API_VER);
        if (probe) delete probe;
        else createPitchShift=nullptr;
    }
    if (!openFile || !destroy || !play || !stop) { createPitchShift=nullptr; return; }
#ifdef _WIN32
    InitializeCriticalSection(&player.lock);
#else
    if (pthread_mutex_init(&player.lock,nullptr)) { createPitchShift=nullptr; return; }
#endif
    reg=registration;
    if (!reg("API_MarineDeck_Audition",(void *)audition) ||
        !reg("APIvararg_MarineDeck_Audition",(void *)vararg) ||
        !reg("APIdef_MarineDeck_Audition",definition) ||
        !reg("API_MarineDeck_AuditionEx",(void *)auditionEx) ||
        !reg("APIvararg_MarineDeck_AuditionEx",(void *)varargEx) ||
        !reg("APIdef_MarineDeck_AuditionEx",definitionEx) ||
        !reg("API_MarineDeck_AuditionInfo",(void *)info) ||
        !reg("APIvararg_MarineDeck_AuditionInfo",(void *)varargInfo) ||
        !reg("APIdef_MarineDeck_AuditionInfo",definitionInfo)) unload();
}
}
