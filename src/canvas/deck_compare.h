#pragma once
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <new>
#include <vector>
#include "deck_preview.h"

// Audition through the actual take, including its track's FX and routing.
// Never serialize the trial, even if the user saves, copies or edits the
// item while listening. Only the panel's explicit Apply replaces a file.
namespace marine_compare {
using namespace marine_preview;
using Clock=std::chrono::steady_clock;
static constexpr int LEVEL_ERROR=-32768;
static constexpr int LEVEL_SILENT=-32767;
static constexpr int TRIM_ERROR=-32768;
static constexpr int TRIM_MIN=-4800; // -48 dB, candidate audition cut
static constexpr int TRIM_MAX=1200;  // +12 dB, candidate audition boost cap
static void *(*current)(int,char *,int);
static void *(*selected)(void *,int);
static int (*count)(void *);
static void *(*activeTake)(void *);
static int (*state)(void *);
static bool (*valid)(void *,void *,const char *);
static PCM_source *(*sourceOf)(void *);
static bool (*setSource)(void *,PCM_source *);
static void (*refresh)(void *);
static int (*registration)(const char *,void *);

class Trial;
static std::atomic<Trial *> live{nullptr};
static Clock::time_point seen;
static int sequence=0;
class Trial final : public PCM_source {
public:
    void *const project;
    void *const item;
    void *const take;
    PCM_source *original;
    PCM_source *const trial;
    // Temporary candidate-only audition trim in centi-dB, applied to the raw
    // source before take/track FX. It lives and dies with this Trial, so a
    // cancel, save, record, render, project change or crash restore drops it.
    std::atomic<int> trim{0};
    Trial(void *p,void *i,void *t,PCM_source *a,PCM_source *b):
        project(p),item(i),take(t),original(a),trial(b) {}
    ~Trial() override {
        Trial *expected=this;
        live.compare_exchange_strong(expected,nullptr);
        if (original) destroy(original);
        destroy(trial);
    }
    PCM_source *Duplicate() override { return original->Duplicate(); }
    bool IsAvailable() override { return original->IsAvailable() && trial->IsAvailable(); }
    void SetAvailable(bool on) override { original->SetAvailable(on); trial->SetAvailable(on); }
    const char *GetType() override { return original->GetType(); }
    const char *GetFileName() override { return original->GetFileName(); }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return trial->GetNumChannels(); }
    double GetSampleRate() override { return trial->GetSampleRate(); }
    double GetLength() override { return trial->GetLength(); }
    double GetLengthBeats() override { return trial->GetLengthBeats(); }
    int GetBitsPerSample() override { return trial->GetBitsPerSample(); }
    double GetPreferredPosition() override { return original->GetPreferredPosition(); }
    int PropertiesWindow(HWND parent) override { return original->PropertiesWindow(parent); }
    void GetSamples(PCM_source_transfer_t *block) override {
        trial->GetSamples(block);
        const int centi=trim.load(std::memory_order_relaxed);
        if (!centi || !block || !block->samples || block->samples_out<=0 || block->nch<=0) return;
        const double gain=std::pow(10.,centi/2000.);
        const long long samples=static_cast<long long>(block->samples_out)*block->nch;
        for (long long i=0;i<samples;++i) block->samples[i]*=gain;
    }
    void GetPeakInfo(PCM_source_peaktransfer_t *block) override { original->GetPeakInfo(block); }
    void SaveState(ProjectStateContext *ctx) override { original->SaveState(ctx); }
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool erase) override { original->Peaks_Clear(erase); }
    int PeaksBuild_Begin() override { return original->PeaksBuild_Begin(); }
    int PeaksBuild_Run() override { return original->PeaksBuild_Run(); }
    void PeaksBuild_Finish() override { original->PeaksBuild_Finish(); }
};

// Main-thread measurement of a plain source file before any take/track FX.
// Window is [startMs, startMs + windowMs), limited to the source length.
// Returns channel-averaged RMS as centi-dBFS, or LEVEL_SILENT / LEVEL_ERROR.
static int levelOf(const char *file,int startMs,int windowMs) {
    if (!file || !*file || startMs<0 || windowMs<=0 || !openFile || !destroy) return LEVEL_ERROR;
    PCM_source *src=openFile(file);
    if (!src) return LEVEL_ERROR;
    struct Release {
        PCM_source *s;
        ~Release() { if (s) destroy(s); }
    } release{src};
    if (!src->IsAvailable() || src->GetSampleRate()<1. || src->GetNumChannels()<1) return LEVEL_ERROR;
    const double rate=src->GetSampleRate();
    const double length=src->GetLength();
    if (!(length>0.)) return LEVEL_ERROR;
    const double start=startMs*.001;
    if (!(start>=0.) || start>=length) return LEVEL_ERROR;
    const double end=std::min(length,start+windowMs*.001);
    if (!(end>start)) return LEVEL_ERROR;
    const int nch=std::min(2,src->GetNumChannels());
    const int blockFrames=4096;
    std::vector<double> buffer(static_cast<size_t>(blockFrames)*nch);
    double power=0.;
    long long count=0;
    double position=start;
    while (position<end-1e-9) {
        const int frames=static_cast<int>(std::min<double>(blockFrames,(end-position)*rate+.5));
        if (frames<=0) break;
        PCM_source_transfer_t block{};
        block.time_s=position;
        block.samplerate=rate;
        block.nch=nch;
        block.length=frames;
        block.samples=buffer.data();
        block.samples_out=frames;
        block.approximate_playback_latency=0.;
        block.absolute_time_s=position;
        block.force_bpm=0.;
        std::fill(buffer.begin(),buffer.end(),0.);
        src->GetSamples(&block);
        const int got=std::min(std::max(block.samples_out,0),frames);
        if (got<=0) break;
        for (int i=0;i<got;++i) {
            for (int c=0;c<nch;++c) {
                const double v=buffer[static_cast<size_t>(i)*nch+c];
                if (std::isfinite(v)) power+=v*v;
            }
        }
        count+=static_cast<long long>(got)*nch;
        position+=got/rate;
        if (got<frames) break;
    }
    if (count<=0) return LEVEL_ERROR;
    const double mean=power/count;
    if (!(mean>1e-24)) return LEVEL_SILENT;
    const double db=10.*std::log10(mean);
    if (!std::isfinite(db)) return LEVEL_SILENT;
    const long long centi=std::llround(db*100.);
    if (centi<=-30000) return LEVEL_SILENT;
    return static_cast<int>(std::clamp<long long>(centi,-29999,30000));
}

static bool attached(Trial *s) {
    return valid(s->project,s->take,"MediaItem_Take*") && sourceOf(s->take)==s;
}
static bool restore(Trial *s) {
    if (!attached(s) || !setSource(s->take,s->original)) return false;
    void *item=s->item;
    s->original=nullptr; // Ownership returned to REAPER.
    delete s;
    refresh(item);
    return true;
}
static bool same(Trial *s) {
    return current(-1,nullptr,0)==s->project && current(0x40000000,nullptr,0)!=s->project &&
        !(state(s->project)&4) &&
        count(s->project)==1 && selected(s->project,0)==s->item &&
        activeTake(s->item)==s->take && attached(s);
}
static void watch() {
    auto *s=live.load();
    if (s && (!same(s) || Clock::now()-seen>std::chrono::seconds(3))) restore(s);
}
// A positive token is required for all subsequent calls. A stale panel
// or a second REAPER script cannot cancel another panel's current audition.
static int compare(const char *file,int token,int operation) {
    auto *s=live.load();
    if (s && (token!=sequence || !token)) return -1;
    if (operation==0) return !s || restore(s) ? 0 : -1;
    if (s && !same(s)) { restore(s); return -1; }
    seen=Clock::now();
    if (operation==2) return s ? sequence : -1;
    if (operation!=1 || !file || !*file || (!s && token!=0)) return -1;
    void *p=current(-1,nullptr,0);
    if (!p || current(0x40000000,nullptr,0)==p || (state(p)&4) || count(p)!=1) return -1;
    void *i=selected(p,0);
    void *t=i ? activeTake(i) : nullptr;
    auto *a=s ? s->original : t ? sourceOf(t) : nullptr;
    if (!a || !a->GetFileName() || !*a->GetFileName() || a->GetSource() ||
        !a->IsAvailable() || a->GetSampleRate()<=0) return -1;
    auto *b=openFile(file);
    if (!b) return -1;
    if (!b->IsAvailable() || b->GetSampleRate()<=0 || b->GetLength()<=0 ||
        b->GetNumChannels()<1 || b->GetNumChannels()>2) { destroy(b); return -1; }
    auto *next=new(std::nothrow) Trial(p,i,t,a,b);
    if (!next) { destroy(b); return -1; }
    if (!setSource(t,next)) { next->original=nullptr; delete next; return -1; }
    if (s) { s->original=nullptr; delete s; }
    live.store(next);
    sequence=sequence>=0x7ffffffe ? 1 : sequence+1;
    refresh(i);
    return sequence;
}
// Only the live comparison Trial accepts a trim. The value is clamped to
// the panel's documented audition range and is never serialized.
static int trimSet(int token,int centiDb) {
    auto *s=live.load();
    if (!s || !token || token!=sequence) return TRIM_ERROR;
    if (!same(s)) { restore(s); return TRIM_ERROR; }
    seen=Clock::now();
    centiDb=std::clamp(centiDb,TRIM_MIN,TRIM_MAX);
    s->trim.store(centiDb,std::memory_order_relaxed);
    return centiDb;
}
static void *invoke(void **v,int n) {
    auto integer=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(v[i]));};
    int result=n==3 ? compare(static_cast<const char *>(v[0]),integer(1),integer(2)) : -1;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static void *invokeLevel(void **v,int n) {
    auto integer=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(v[i]));};
    int result=n==3 ? levelOf(static_cast<const char *>(v[0]),integer(1),integer(2)) : LEVEL_ERROR;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static void *invokeTrim(void **v,int n) {
    auto integer=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(v[i]));};
    int result=n==2 ? trimSet(integer(0),integer(1)) : TRIM_ERROR;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static char desc[]="int\0const char*,int,int\0file,token,operation\0Compare audio on a single selected item. 1 listen (initial token 0), 2 heartbeat, 0 restore. Returns token or -1 on error.";
static char levelDesc[]="int\0const char*,int,int\0file,start_ms,window_ms\0Pre-FX source RMS in centi-dBFS for a fixed window from start_ms. -32768 error, -32767 silence.";
static char trimDesc[]="int\0int,int\0token,centi_db\0Set temporary candidate-only audition trim (-4800..1200 centi-dB) on the current comparison, before track FX. Never saved. -32768 on error.";
static void shutdown() {
    if (!registration) return;
    if (auto *s=live.load()) restore(s);
    registration("-timer",(void *)watch);
    registration("-APIdef_MarineDeck_Compare",desc);
    registration("-APIvararg_MarineDeck_Compare",(void *)invoke);
    registration("-API_MarineDeck_Compare",(void *)compare);
    registration("-APIdef_MarineDeck_CompareLevel",levelDesc);
    registration("-APIvararg_MarineDeck_CompareLevel",(void *)invokeLevel);
    registration("-API_MarineDeck_CompareLevel",(void *)levelOf);
    registration("-APIdef_MarineDeck_CompareTrim",trimDesc);
    registration("-APIvararg_MarineDeck_CompareTrim",(void *)invokeTrim);
    registration("-API_MarineDeck_CompareTrim",(void *)trimSet);
    registration=nullptr;
}
static void setup(int (*add)(const char *,void *),void *(*get)(const char *)) {
    if (!marine_preview::reg || registration) return;
#define MIX_FN(name,api) if (!(name=reinterpret_cast<decltype(name)>(get(api)))) return
    MIX_FN(current,"EnumProjects");
    MIX_FN(count,"CountSelectedMediaItems");
    MIX_FN(selected,"GetSelectedMediaItem");
    MIX_FN(activeTake,"GetActiveTake");
    MIX_FN(state,"GetPlayStateEx");
    MIX_FN(valid,"ValidatePtr2");
    MIX_FN(sourceOf,"GetMediaItemTake_Source");
    MIX_FN(setSource,"SetMediaItemTake_Source");
    MIX_FN(refresh,"UpdateItemInProject");
#undef MIX_FN
    registration=add;
    if (!add("timer",(void *)watch) || !add("API_MarineDeck_Compare",(void *)compare) ||
        !add("APIvararg_MarineDeck_Compare",(void *)invoke) ||
        !add("APIdef_MarineDeck_Compare",desc) ||
        !add("API_MarineDeck_CompareLevel",(void *)levelOf) ||
        !add("APIvararg_MarineDeck_CompareLevel",(void *)invokeLevel) ||
        !add("APIdef_MarineDeck_CompareLevel",levelDesc) ||
        !add("API_MarineDeck_CompareTrim",(void *)trimSet) ||
        !add("APIvararg_MarineDeck_CompareTrim",(void *)invokeTrim) ||
        !add("APIdef_MarineDeck_CompareTrim",trimDesc)) shutdown();
}
}
