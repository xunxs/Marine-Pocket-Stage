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

// One isolated, non-looping hardware preview. The source and lock live until
// StopPreview returns. REAPER owns the audio callback, never the Lua panel.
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
        if (ms>=0) player.position=ms*.001;
    }
    const double t=player.position;
    LeaveCriticalSection(&player.lock);
#else
    pthread_mutex_lock(&player.lock);
    if (ms!=-1) {
        player.volume=previewGain(db);
        autoLevel.store(automatic!=0,std::memory_order_relaxed);
        if (ms>=0) player.position=ms*.001;
    }
    const double t=player.position;
    pthread_mutex_unlock(&player.lock);
#endif
    return t>=0 && t<2147483 ? static_cast<int>(t*1000) : -1;
}
static int audition(const char *path,int db,int ms,int automatic) {
    if (!path || !*path) {
        if (ms==-2) { finish(); return -1; }
        return update(db,ms,automatic);
    }
    finish();
    auto *source=openFile(path);
    if (!source) return -1;
    if (ms<0 || ms*.001>=source->GetLength() || source->GetNumChannels()<1 ||
        source->GetSampleRate()<=0) { destroy(source); return -1; }
    autoLevel.store(automatic!=0,std::memory_order_relaxed);
    player.source=new PreviewSource(source,destroy,autoLevel);
    player.output=0;
    player.track=nullptr;
    player.position=ms*.001;
    player.peaks[0]=player.peaks[1]=0;
    player.volume=previewGain(db);
    player.loop=false;
    if (play(&player)) return ms;
    delete player.source;
    player.source=nullptr;
    return -1;
}
static void *vararg(void **args,int n) {
    auto number=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(args[i]));};
    int result=n==4 ? audition(static_cast<const char *>(args[0]),number(1),number(2),number(3)) : -1;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static char definition[]="int\0const char*,int,int,int\0file,db,ms,automatic\0Preview audio with independent level. Empty file: ms -1 query, -2 stop, -3 change gain, otherwise seek.";
static void unload() {
    if (!reg) return;
    finish();
    reg("-APIdef_MarineDeck_Audition",definition);
    reg("-APIvararg_MarineDeck_Audition",(void *)vararg);
    reg("-API_MarineDeck_Audition",(void *)audition);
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
    if (!openFile || !destroy || !play || !stop) return;
#ifdef _WIN32
    InitializeCriticalSection(&player.lock);
#else
    if (pthread_mutex_init(&player.lock,nullptr)) return;
#endif
    reg=registration;
    if (!reg("API_MarineDeck_Audition",(void *)audition) ||
        !reg("APIvararg_MarineDeck_Audition",(void *)vararg) ||
        !reg("APIdef_MarineDeck_Audition",definition)) unload();
}
}
