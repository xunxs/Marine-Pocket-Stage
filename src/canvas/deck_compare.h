#pragma once
#include <chrono>
#include <new>
#include "deck_preview.h"

// Audition through the actual take, including its track's FX and routing.
// Never serialize the trial, even if the user saves, copies or edits the
// item while listening. Only the panel's explicit Apply replaces a file.
namespace marine_compare {
using namespace marine_preview;
using Clock=std::chrono::steady_clock;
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
    void GetSamples(PCM_source_transfer_t *block) override { trial->GetSamples(block); }
    void GetPeakInfo(PCM_source_peaktransfer_t *block) override { original->GetPeakInfo(block); }
    void SaveState(ProjectStateContext *ctx) override { original->SaveState(ctx); }
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool erase) override { original->Peaks_Clear(erase); }
    int PeaksBuild_Begin() override { return original->PeaksBuild_Begin(); }
    int PeaksBuild_Run() override { return original->PeaksBuild_Run(); }
    void PeaksBuild_Finish() override { original->PeaksBuild_Finish(); }
};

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
static void *invoke(void **v,int n) {
    auto integer=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(v[i]));};
    int result=n==3 ? compare(static_cast<const char *>(v[0]),integer(1),integer(2)) : -1;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static char desc[]="int\0const char*,int,int\0file,token,operation\0Compare audio on a single selected item. 1 listen (initial token 0), 2 heartbeat, 0 restore. Returns token or -1 on error.";
static void shutdown() {
    if (!registration) return;
    if (auto *s=live.load()) restore(s);
    registration("-timer",(void *)watch);
    registration("-APIdef_MarineDeck_Compare",desc);
    registration("-APIvararg_MarineDeck_Compare",(void *)invoke);
    registration("-API_MarineDeck_Compare",(void *)compare);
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
        !add("APIdef_MarineDeck_Compare",desc)) shutdown();
}
}
