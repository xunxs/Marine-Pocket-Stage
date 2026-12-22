// No device, real files, or REAPER instance required.
#include <cassert>
#include <cstring>
#include "../src/canvas/deck_compare.h"

namespace mix = marine_compare;
using namespace marine_preview;
static int alive, project, item, take, transport;
static bool fail, render;
static PCM_source *source;
static char saved;

class File final : public PCM_source {
    const char *path;
public:
    explicit File(const char *p):path(p){ ++alive; }
    ~File() override { --alive; }
    PCM_source *Duplicate() override { return new File(path); }
    bool IsAvailable() override { return true; }
    const char *GetType() override { return "WAVE"; }
    const char *GetFileName() override { return path; }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return 2; }
    double GetSampleRate() override { return 48000; }
    double GetLength() override { return 1; }
    int PropertiesWindow(HWND) override { return 0; }
    void GetSamples(PCM_source_transfer_t *block) override {
        block->samples[0]=path[0]=='A' ? .1 : .2;
        block->samples_out=1;
    }
    void GetPeakInfo(PCM_source_peaktransfer_t *) override {}
    void SaveState(ProjectStateContext *) override { saved=path[0]; }
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool) override {}
    int PeaksBuild_Begin() override { return 0; }
    int PeaksBuild_Run() override { return 0; }
    void PeaksBuild_Finish() override {}
};

int main() {
    destroy=[](PCM_source *p){delete p;};
    openFile=[](const char *p)->PCM_source *{return new File(p);};
    mix::current=[](int n,char *,int)->void *{return n==-1 || render ? &project : nullptr;};
    mix::count=[](void *){return 1;};
    mix::selected=[](void *,int)->void *{return &item;};
    mix::activeTake=[](void *)->void *{return &take;};
    mix::state=[](void *){return transport;};
    mix::valid=[](void *,void *,const char *){return true;};
    mix::sourceOf=[](void *){return source;};
    mix::setSource=[](void *,PCM_source *p){if (fail) return false;source=p;return true;};
    mix::refresh=[](void *){};
    auto *original=source=new File("A");
    int token=0;
    for (int i=0;i<100;++i) {
        token=mix::compare(i%2 ? "B" : "C",token,1);
        assert(token>0 && alive==2);
        assert(mix::compare("",token,2)==token);
        assert(mix::compare("",token+1,0)==-1);
        assert(!std::strcmp(source->GetFileName(),"A"));
        auto *copy=source->Duplicate();
        assert(!std::strcmp(copy->GetFileName(),"A"));
        delete copy;
        source->SaveState(nullptr);
        assert(saved=='A');
        PCM_source_transfer_t block{};
        double sample;
        block.samples=&sample;
        source->GetSamples(&block);
        assert(sample==.2);
    }
    fail=true;
    assert(mix::compare("B",token,1)==-1 && alive==2);
    fail=false;
    assert(mix::compare("",token,0)==0 && source==original && alive==1);
    for (int reason=0;reason<3;++reason) {
        assert(mix::compare("B",0,1)>0);
        if (reason==0) transport=4;
        if (reason==1) render=true;
        if (reason==2) mix::seen-=std::chrono::seconds(5);
        mix::watch();
        assert(source==original && alive==1);
        transport=0;render=false;
    }
    assert(mix::compare("B",0,1)>0);
    delete source; // item removed while a preview is active
    assert(!mix::live.load() && alive==0);
}