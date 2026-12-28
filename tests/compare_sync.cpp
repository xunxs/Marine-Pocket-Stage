// B2. Exercise optional SYNC on the public, four-integer CompareAlign entry.
// The audio oracle lives in check_compare_sync_host.py and uses real REAPER.
#include <cassert>
#include <cmath>
#include <cstring>
#include "../src/canvas/deck_compare.h"

namespace mix=marine_compare;
using namespace marine_preview;

namespace {
double takeRate=1., semitones=0., ppitch=1., loops=0.;
double shift, speed;
int resets=0;
int project, item, take;
PCM_source *source;

class TestShift final : public IReaperPitchShift {
    // Model a granulated stretcher: the first 2048 input frames yield
    // 1022 frames. The next output arrives only after another full grain.
    ReaSample input[4096]{};
    int pending=0, ready=0;
    bool first=true;
public:
    void set_srate(double) override {}
    void set_nch(int) override {}
    void set_shift(double s) override { shift=s; }
    void set_formant_shift(double) override {}
    void set_tempo(double t) override { speed=t; }
    void Reset() override { ++resets; pending=ready=0; first=true; }
    ReaSample *GetBuffer(int frames) override { assert(frames<=4096); return input; }
    void BufferDone(int frames) override {
        pending+=frames;
        while (pending>=2048) {
            ready+=first ? 1022 : 1024;
            pending-=2048;
            first=false;
        }
    }
    void FlushSamples() override {}
    bool IsReset() override { return false; }
    int GetSamples(int want,ReaSample *out) override {
        const int n=std::min(want,ready);
        std::fill(out,out+n,1.);
        ready-=n;
        return n;
    }
    void SetQualityParameter(int) override {}
    int Extended(int,void *,void *,void *) override { return 0; }
};

class TestFile final : public PCM_source {
public:
    PCM_source *Duplicate() override { return new TestFile(); }
    bool IsAvailable() override { return true; }
    const char *GetType() override { return "WAVE"; }
    const char *GetFileName() override { return "fixture.wav"; }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return 1; }
    double GetSampleRate() override { return 48000.; }
    double GetLength() override { return 1.2; }
    int PropertiesWindow(HWND) override { return 0; }
    void GetSamples(PCM_source_transfer_t *b) override { b->samples_out=b->length; }
    void GetPeakInfo(PCM_source_peaktransfer_t *) override {}
    void SaveState(ProjectStateContext *) override {}
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool) override {}
    int PeaksBuild_Begin() override { return 0; }
    int PeaksBuild_Run() override { return 0; }
    void PeaksBuild_Finish() override {}
};
}

int main() {
    destroy=[](PCM_source *p){delete p;};
    openFile=[](const char *)->PCM_source *{return new TestFile();};
    createPitchShift=[](int)->IReaperPitchShift *{return new TestShift();};
    mix::current=[](int n,char *,int)->void *{return n==-1 ? &project : nullptr;};
    mix::count=[](void *){return 1;};
    mix::selected=[](void *,int)->void *{return &item;};
    mix::activeTake=[](void *)->void *{return &take;};
    mix::state=[](void *){return 0;};
    mix::valid=[](void *,void *,const char *){return true;};
    mix::sourceOf=[](void *){return source;};
    mix::setSource=[](void *,PCM_source *p){source=p;return true;};
    mix::refresh=[](void *){};
    source=new TestFile();
    constexpr int sync=256;
    assert(mix::alignSet(0,0,0,sync)==mix::ALIGN_ERROR);
    mix::takeInfo=[](void *t,const char *key) {
        assert(t==&take);
        if (!std::strcmp(key,"D_PLAYRATE")) return takeRate;
        if (!std::strcmp(key,"D_PITCH")) return semitones;
        assert(!std::strcmp(key,"B_PPITCH"));
        return ppitch;
    };
    mix::itemInfo=[](void *i,const char *key) {
        assert(i==&item && !std::strcmp(key,"B_LOOPSRC"));
        return loops;
    };
    assert(mix::alignSet(0,0,0,sync)==1);
    int id=mix::compare("B",0,1);
    assert(id>0 && mix::alignSet(id+1,0,200000,sync)==mix::ALIGN_ERROR);
    for (double r : {.625,1.25,2.}) for (double pitch : {-12.,0.,12.})
    for (double old : {0.,1.}) for (int preserve : {0,1}) {
        takeRate=r; semitones=pitch; ppitch=old;
        shift=speed=1.;
        auto mult=1.25/r;
        assert(mix::alignSet(id,0,int(std::lround(mult*100000)),sync+preserve)==0);
        double outer=(old ? 1. : r)*std::exp2(pitch/12.);
        assert(std::fabs(shift*outer-(preserve ? 1. : 1.25))<1e-9);
        assert(std::fabs(speed-mult)<1e-9);
    }
    takeRate=.625;
    semitones=0.; ppitch=0.;
    assert(mix::alignSet(id,-125000,200000,sync+1)==0);
    ReaSample audio[1024]{};
    PCM_source_transfer_t b{};
    b.length=1024; b.samples=audio; b.nch=1; b.samplerate=76800;
    for (int n=0; n<8; ++n) {
        b.time_s=.25+n*1024./76800;
        source->GetSamples(&b);
        assert(b.samples_out==1024 && audio[1023]==1. && resets==1);
    }
    assert(mix::alignSet(id,-100000,200000,sync+1)==0);
    assert(std::fabs(source->GetLength()-.7)<1e-9);  // .2 start + .8 project s * .625
    loops=1.;
    assert(mix::alignSet(id,-100000,200000,sync+1)==0);
    assert(std::fabs(source->GetLength()-.6)<1e-9);  // full source period
    assert(mix::alignSet(id,-100000,200000,0)==0 && shift==2.);  // legacy caller
    assert(mix::compare("",id,0)==0);
    delete source;
}
