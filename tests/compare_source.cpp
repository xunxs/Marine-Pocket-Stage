// No device, real files, or REAPER instance required.
#include <cassert>
#include <cmath>
#include <cstring>
#include "../src/canvas/deck_compare.h"

namespace mix = marine_compare;
using namespace marine_preview;
static int alive, project, item, take, transport;
static bool fail, render, otherTab;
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

// Deterministic pre-FX source for the level window tests: two equal channels
// of amplitude for `pulse` seconds, then silence until `duration`.
class Signal final : public PCM_source {
    const char *path;
    double amplitude, duration, pulse;
public:
    Signal(const char *p,double a,double d,double s):path(p),amplitude(a),duration(d),pulse(s){}
    PCM_source *Duplicate() override { return new Signal(path,amplitude,duration,pulse); }
    bool IsAvailable() override { return true; }
    const char *GetType() override { return "WAVE"; }
    const char *GetFileName() override { return path; }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return 2; }
    double GetSampleRate() override { return 48000; }
    double GetLength() override { return duration; }
    int PropertiesWindow(HWND) override { return 0; }
    void GetSamples(PCM_source_transfer_t *block) override {
        if (!block || !block->samples || block->nch<=0 || block->length<=0) return;
        const double rate=block->samplerate>0 ? block->samplerate : 48000.;
        int frames=block->length;
        if (block->time_s>=duration) frames=0;
        else frames=std::min(frames,int(std::ceil((duration-block->time_s)*rate)));
        if (frames<0) frames=0;
        const double value=amplitude;
        for (int i=0;i<frames;++i) {
            const double t=block->time_s+i/rate;
            const double v=t<pulse ? value : 0.;
            for (int c=0;c<block->nch;++c) block->samples[i*block->nch+c]=v;
        }
        block->samples_out=frames;
    }
    void GetPeakInfo(PCM_source_peaktransfer_t *) override {}
    void SaveState(ProjectStateContext *) override {}
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool) override {}
    int PeaksBuild_Begin() override { return 0; }
    int PeaksBuild_Run() override { return 0; }
    void PeaksBuild_Finish() override {}
};

// Offline stand-in for REAPER's pitch-shift API: remembers requested tempo /
// shift and returns the most recent input frames so the M03 Synced Trial's
// block plumbing and length can be verified without a host or audio device.
class FakeShift final : public marine_preview::IReaperPitchShift {
    std::vector<marine_preview::ReaSample> buf;
    int filled=0, read=0, channels=0;
public:
    double tempo=1., shift=0.;
    void set_srate(double) override {}
    void set_nch(int n) override { channels=n; }
    void set_shift(double s) override { shift=s; }
    void set_formant_shift(double) override {}
    void set_tempo(double t) override { tempo=t; }
    void Reset() override { filled=0; read=0; }
    marine_preview::ReaSample *GetBuffer(int size) override {
        assert(channels>0);
        buf.resize(static_cast<size_t>(size)*channels);
        return buf.data();
    }
    void BufferDone(int n) override { filled=n; read=0; }
    void FlushSamples() override {}
    bool IsReset() override { return false; }
    int GetSamples(int requested, marine_preview::ReaSample *out) override {
        const int n=std::min(requested,filled-read);
        std::copy_n(buf.data()+static_cast<size_t>(read)*channels,static_cast<size_t>(n)*channels,out);
        read+=n;
        return n;
    }
    void SetQualityParameter(int) override {}
};

static int nearCenti(int actual,double db,int tolerance=2) {
    return std::abs(actual-static_cast<int>(std::llround(db*100.)))<=tolerance;
}

int main() {
    destroy=[](PCM_source *p){delete p;};
    openFile=[](const char *p)->PCM_source *{
        if (!std::strcmp(p,"A") || !std::strcmp(p,"B") || !std::strcmp(p,"C"))
            return new File(p);
        if (!std::strcmp(p,"Loud"))
            return new Signal(p,0.5,2.0,2.0);
        if (!std::strcmp(p,"Gate"))
            return new Signal(p,0.5,2.0,1.0);
        if (!std::strcmp(p,"Quiet"))
            return new Signal(p,0.5*std::pow(10.,-12./20.),2.0,2.0);
        if (!std::strcmp(p,"Silent"))
            return new Signal(p,0.,1.0,1.0);
        if (!std::strcmp(p,"Pulse"))
            return new Signal(p,1.0,0.02,0.005);
        if (!std::strcmp(p,"FullScale"))
            return new Signal(p,1.0,1.0,1.0);
        return nullptr;
    };
    mix::current=[](int n,char *,int)->void *{return (n==-1 && !otherTab) || render ? &project : nullptr;};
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
    // A status reader must not own, renew or restore the comparison.
    assert(!std::strcmp(mix::compareState(),"?")); // missing take identity
    static constexpr char guid[]="{12345678-1234-5678-9ABC-DEF012345678}";
    mix::takeString=[](void *t,const char *key,char *text,bool set) {
        assert(t==&take && !std::strcmp(key,"GUID") && !set);
        std::memcpy(text,guid,sizeof(guid));
        return true;
    };
    auto snapshot=[&](int id,const char *mapping) {
        const auto prev=mix::seen;
        assert(mix::compareState()==std::to_string(id)+mapping+"|48000|2|"+guid);
        assert(mix::seen==prev);
    };
    snapshot(token,"|0|0|100000|-1");
    otherTab=true;
    assert(!*mix::compareState() && mix::live.load()==source);
    otherTab=false;
    fail=true;
    assert(mix::compare("B",token,1)==-1 && alive==2);
    fail=false;
    assert(mix::compare("",token,0)==0 && source==original && alive==1);

    // M02: declared pre-FX source level window (RMS, channel-averaged).
    // Full-scale stereo DC here has RMS 1.0 = 0 dBFS, 0.5 = -6.02 dBFS.
    assert(nearCenti(mix::levelOf("FullScale",0,1000),0.,1));
    const int loud=mix::levelOf("Loud",0,2000);
    const int quiet=mix::levelOf("Quiet",0,2000);
    assert(nearCenti(loud,20.*std::log10(0.5),1));
    assert(nearCenti(quiet,20.*std::log10(0.5)-12.,1));
    assert(std::abs((loud-quiet)-1200)<=2); // same source 12 dB apart
    assert(mix::levelOf("Silent",0,1000)==mix::LEVEL_SILENT);
    // Short transient: 5 ms of full scale inside a 20 ms file -> -6.02 dBFS.
    assert(nearCenti(mix::levelOf("Pulse",0,5000),-6.0206,2));
    assert(mix::levelOf("Pulse",25,100)==mix::LEVEL_ERROR); // start past the end
    // Start offset and window clipping: silence after 5 ms leaves only the tail window.
    const int tail=mix::levelOf("Pulse",10,5); // 10..15 ms is silent
    assert(tail==mix::LEVEL_SILENT);
    const int head=mix::levelOf("Pulse",0,5); // 0..5 ms full scale
    assert(nearCenti(head,0.,1));
    assert(mix::levelOf("Loud",0,0)==mix::LEVEL_ERROR);
    assert(mix::levelOf("Loud",-1,100)==mix::LEVEL_ERROR);
    assert(mix::levelOf("Missing",0,100)==mix::LEVEL_ERROR);
    assert(mix::levelOf(nullptr,0,100)==mix::LEVEL_ERROR);

    // M02: temporary candidate trim is applied before FX on the Trial only,
    // never saved, clamped, and gone once the Trial is restored.
    int trimmed=mix::compare("C",0,1);
    assert(trimmed>0 && alive==2 && source->GetSource()==nullptr);
    assert(mix::trimSet(trimmed,-1200)==-1200);
    double buf[4]={0,0,0,0};
    PCM_source_transfer_t block{};
    block.time_s=0; block.samplerate=48000; block.nch=2; block.length=2;
    block.samples=buf; block.samples_out=2;
    source->GetSamples(&block);
    const double gain=-1200, lin=std::pow(10.,gain/2000.);
    assert(buf[0]>.2*lin-.0001 && buf[0]<.2*lin+.0001); // candidate sample trimmed
    assert(buf[1]==0.); // both channels in the block scale by the same trim
    source->SaveState(nullptr);
    assert(saved=='A'); // serialization still comes from the original take
    assert(mix::trimSet(trimmed+1,-600)==mix::TRIM_ERROR);
    assert(mix::trimSet(0,-600)==mix::TRIM_ERROR);
    assert(mix::trimSet(trimmed,-99999)==mix::TRIM_MIN);
    assert(mix::trimSet(trimmed,99999)==mix::TRIM_MAX);
    // +12 dB is the documented boost cap; trial accepts it and eases pulses.
    block.samples_out=2;
    source->GetSamples(&block);
    assert(buf[0]>.2*3.98-.001 && buf[0]<.2*3.98+.001);
    assert(mix::trimSet(trimmed,0)==0);
    buf[0]=0;
    source->GetSamples(&block);
    assert(std::abs(buf[0]-.2)<1e-12);
    // Restoring A drops the Trial and its trim with it.
    assert(mix::compare("",trimmed,0)==0 && source==original && alive==1);
    assert(mix::trimSet(trimmed,-1200)==mix::TRIM_ERROR);
    block.samples_out=1; buf[0]=0;
    source->GetSamples(&block);
    assert(buf[0]==.1);

    // Recording, render and timeout still restore the original, losing trim.
    for (int reason=0;reason<3;++reason) {
        int tk=mix::compare("B",0,1);
        assert(tk>0);
        assert(mix::trimSet(tk,-1200)==-1200);
        if (reason==0) transport=4;
        if (reason==1) render=true;
        if (reason==2) {
            mix::seen-=std::chrono::seconds(5);
            snapshot(tk,"|-1200|0|100000|-1");
        }
        mix::watch();
        assert(source==original && alive==1);
        assert(!*mix::compareState());
        transport=0;render=false;
    }
    // Removing the item while trimmed frees the Trial without leaking trim.
    int last=mix::compare("B",0,1);
    assert(last>0 && mix::trimSet(last,-2400)==-2400);
    delete source; // item removed while a preview is active
    assert(!mix::live.load() && alive==0);

    // M03: affine candidate mapping on the live Trial only. TRANSIENT shifts
    // candidate time by delta; SYNC composes take rate with a tempo rate.
    // Non-unity rate needs the host pitch-shift API and is refused otherwise.
    source=new File("A");
    int aligned=mix::compare("Gate",0,1);
    assert(aligned>0 && alive==1);
    assert(mix::alignSet(aligned,0,125000,1)==mix::ALIGN_ERROR); // no pitch API yet
    assert(mix::alignSet(aligned+1,0,100000,1)==mix::ALIGN_ERROR);
    assert(mix::alignSet(0,0,100000,1)==mix::ALIGN_ERROR);
    assert(mix::alignSet(aligned,500000,100000,1)==0); // candidate time = t + 0.5 s
    double blockBuf[8]={0,0,0,0,0,0,0,0};
    PCM_source_transfer_t mb{};
    mb.time_s=0.; mb.samplerate=48000; mb.nch=2; mb.length=4;
    mb.samples=blockBuf; mb.samples_out=0;
    source->GetSamples(&mb);
    assert(mb.samples_out==4 && std::abs(blockBuf[0]-.5)<1e-9); // inside the 1 s gate
    assert(mix::alignSet(aligned,1500000,100000,1)==0); // +1.5 s -> past the gate
    mb.samples_out=0; blockBuf[0]=9;
    source->GetSamples(&mb);
    assert(mb.samples_out==4 && blockBuf[0]==0.);
    // Mapping is Trial-only; the original serialization still comes from A.
    source->SaveState(nullptr);
    assert(saved=='A');
    // Switching back to identity restores the raw candidate (t=0 -> .5).
    assert(mix::alignSet(aligned,0,100000,1)==0);
    mb.samples_out=0; blockBuf[0]=0;
    source->GetSamples(&mb);
    assert(mb.samples_out==4 && std::abs(blockBuf[0]-.5)<1e-9);

    // TRANS must preview the same source phase as applying D_STARTOFFS.
    // A two-second candidate is high for one second, then silent.
    static bool loops=true;
    mix::itemInfo=[](void *p,const char *k)->double {
        assert(p==&item && std::strcmp(k,"B_LOOPSRC")==0);
        return loops ? 1. : 0.;
    };
    auto checkFrames=[&](double t,double left,double right) {
        mb.time_s=t; mb.samples_out=0;
        std::fill_n(blockBuf,8,9.);
        source->GetSamples(&mb);
        assert(mb.samples_out==4);
        for (int i=0;i<8;i++) assert(blockBuf[i]==(i<4 ? left : right));
    };
    assert(mix::alignSet(aligned,5000,100000,513)==0);
    checkFrames(1.995-2./48000,0.,.5); // the seam falls within the block
    assert(source->GetLength()==2.);
    assert(mix::alignSet(aligned,-5000,100000,513)==0);
    snapshot(aligned,"|0|-5000|100000|513");
    checkFrames(.005-2./48000,0.,.5);
    checkFrames(0.,0.,0.);
    // A one-frame delta can round either way in the microsecond API.
    // Do not drop the first audible frame after a wrap in either case.
    for (int r : {44100,48000,96000}) {
        mb.samplerate=r;
        int us=static_cast<int>(std::round(1e6/r));
        assert(mix::alignSet(aligned,us,100000,513)==0);
        checkFrames(2.-3./r,0.,.5);
        assert(mix::alignSet(aligned,-us,100000,513)==0);
        checkFrames(-1./r,0.,.5);
    }
    mb.samplerate=48000;
    assert(mix::alignSet(0,0,0,512)==1);
    assert(mix::alignSet(aligned,0,125000,513)==mix::ALIGN_ERROR);
    loops=false;
    assert(mix::alignSet(aligned,-5000,100000,513)==0);
    assert(std::abs(source->GetLength()-2.005)<1e-10);
    assert(mix::alignSet(aligned,5000,100000,513)==0);
    assert(std::abs(source->GetLength()-1.995)<1e-10);
    checkFrames(1.995-2./48000,0.,0.);
    assert(mix::alignSet(aligned,2000000,100000,513)==mix::ALIGN_ERROR);
    // An invalid request must not replace a live mapping.
    assert(std::abs(source->GetLength()-1.995)<1e-10);
    loops=true;
    aligned=mix::compare("Pulse",aligned,1);
    assert(aligned>0 && mix::alignSet(aligned,-2500,100000,513)==0);
    std::vector<double> cycles(2*2500+2,9.);
    mb.time_s=0.; mb.samples=cycles.data(); mb.length=2500;
    source->GetSamples(&mb);
    assert(mb.samples_out==2500 && cycles[5000]==9. && cycles[5001]==9.);
    for (int i=0;i<2500;i++) {
        const double value=(i+960-120)%960<240 ? 1. : 0.;
        assert(cycles[2*i]==value && cycles[2*i+1]==value);
    }
    mb.length=4; mb.samples=blockBuf;
    mix::itemInfo=nullptr;
    assert(mix::alignSet(0,0,0,512)==mix::ALIGN_ERROR);
    assert(mix::alignSet(aligned,0,100000,513)==mix::ALIGN_ERROR);
    source->SaveState(nullptr); assert(saved=='A');
    mb.time_s=0.;

    // SYNC: 1.25x tempo rate shortens reported length and maps output time.
    int synced=mix::compare("Loud",aligned,1);
    assert(synced>0 && synced!=aligned && alive==1);
    assert(mix::alignSet(synced,0,125000,1)==mix::ALIGN_ERROR); // still no API
    static FakeShift *lastShift=nullptr;
    marine_preview::createPitchShift=[](int version)->marine_preview::IReaperPitchShift *{
        assert(version==REAPER_PITCHSHIFT_API_VER);
        lastShift=new FakeShift();
        return lastShift;
    };
    assert(mix::alignSet(synced,0,125000,1)==0);
    assert(lastShift && std::fabs(lastShift->tempo-1.25)<1e-9 && std::fabs(lastShift->shift-1.)<1e-9);
    // Loud is 2.0 s; at 1.25x the effective audition length is 1.6 s.
    assert(std::fabs(source->GetLength()-1.6)<1e-9);
    mb.samples_out=0; blockBuf[0]=0;
    mb.length=4;
    source->GetSamples(&mb);
    assert(mb.samples_out==4);
    for (double sample:blockBuf) assert(std::abs(sample-.5)<1e-9);
    // Beyond the effective 1.6 s end, the rate branch returns silence.
    mb.time_s=1.7; mb.samples_out=0; blockBuf[0]=7;
    source->GetSamples(&mb);
    assert(mb.samples_out==0 && blockBuf[0]==0.);
    // Pitch-off follows the speed ratio.
    assert(mix::alignSet(synced,0,125000,0)==0);
    assert(lastShift && std::fabs(lastShift->shift-1.25)<1e-9);
    // Trim still applies after the mapping, before track FX.
    assert(mix::trimSet(synced,-1200)==-1200);
    snapshot(synced,"|-1200|0|125000|0");
    mb.time_s=0; mb.samples_out=0; blockBuf[0]=0;
    source->GetSamples(&mb);
    assert(std::abs(blockBuf[0]-.5*std::pow(10.,-1200./2000.))<1e-9);
    assert(mix::compare("",synced,0)==0);
    delete source;
    source=nullptr;
    marine_preview::createPitchShift=nullptr;
    assert(alive==0);
}
