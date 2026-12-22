// Offline tests. This executable does not use any device or REAPER instance.
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#endif
#include "../src/canvas/preview_guard.h"
#include "../src/canvas/deck_preview.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <limits>
#include <vector>
using namespace marine_preview;
namespace {
int alive=0;
struct File;
void dispose(PCM_source *p);

// Deterministic synthetic decoder: frame value depends only on the frame
// index and channel, so any time mapping is visible in the output samples.
struct File final : PCM_source {
    File() { ++alive; }
    bool loud=false;
    double reads=0;
    static double val(long long idx,bool loud) {
        if (loud) return (idx&1) ? 2.0 : 1.5;
        return ((idx*7)%1000)*0.0005;
    }
    PCM_source *Duplicate() override { auto *c=new File; c->loud=loud; return c; }
    bool IsAvailable() override { return true; }
    const char *GetType() override { return "WAVE"; }
    const char *GetFileName() override { return "fake.wav"; }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return 2; }
    double GetSampleRate() override { return 1000; }
    double GetLength() override { return 4.0; }
    int PropertiesWindow(HWND) override { return 0; }
    void GetSamples(PCM_source_transfer_t *b) override {
        reads+=b->length;
        const long long total=4000;
        const long long start=static_cast<long long>(b->time_s*b->samplerate+0.5);
        int n=0;
        for (int i=0;i<b->length;++i) {
            const long long idx=start+i;
            if (idx<0 || idx>=total) break;
            const double v=val(idx,loud);
            for (int c=0;c<b->nch;++c) b->samples[i*b->nch+c]=v*(c==0 ? 1.0 : -.25);
            ++n;
        }
        b->samples_out=n;
    }
    void GetPeakInfo(PCM_source_peaktransfer_t *) override {}
    void SaveState(ProjectStateContext *) override {}
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool) override {}
    int PeaksBuild_Begin() override { return 0; }
    int PeaksBuild_Run() override { return 0; }
    void PeaksBuild_Finish() override {}
};
void dispose(PCM_source *p) { delete static_cast<File*>(p); --alive; }

// FIFO stand-in for REAPER's elastique-backed pitch shifter. It records the
// tempo / shift configuration and returns every fed frame in order, so the
// wrapper's time mapping, looping and guard can be checked exactly.
struct FakeShift final : IReaperPitchShift {
    double tempo=0, shift=0, formant=-1, srate=0;
    int nch=0, quality=99, resets=0, flushes=0;
    std::vector<double> q, buf;
    void set_srate(double s) override { srate=s; }
    void set_nch(int n) override { nch=n; }
    void set_shift(double s) override { shift=s; }
    void set_formant_shift(double s) override { formant=s; }
    void set_tempo(double t) override { tempo=t; }
    void Reset() override { ++resets; q.clear(); }
    ReaSample *GetBuffer(int size) override { buf.assign(static_cast<size_t>(size)*2,0.0); return buf.data(); }
    void BufferDone(int filled) override {
        for (int i=0;i<filled*2;++i) q.push_back(buf[static_cast<size_t>(i)]);
    }
    void FlushSamples() override { ++flushes; }
    bool IsReset() override { return q.empty(); }
    int GetSamples(int requested,ReaSample *out) override {
        const int frames=std::min<int>(requested,static_cast<int>(q.size()/2));
        for (int i=0;i<frames*2;++i) out[i]=q[static_cast<size_t>(i)];
        q.erase(q.begin(),q.begin()+frames*2);
        return frames;
    }
    void SetQualityParameter(int p) override { quality=p; }
};
FakeShift *lastShift=nullptr;
IReaperPitchShift *makeFake(int version) {
    if (version!=REAPER_PITCHSHIFT_API_VER) return nullptr;
    lastShift=new FakeShift;
    return lastShift;
}
struct Block {
    std::vector<double> samples;
    PCM_source_transfer_t t{};
    Block(int frames,int ch=2,double sr=1000.0):samples(static_cast<size_t>(frames)*ch,0) {
        t.nch=ch; t.samplerate=sr; t.length=frames; t.samples_out=0; t.samples=samples.data();
    }
    double at(int frame,int ch=0) const { return samples[static_cast<size_t>(frame)*t.nch+ch]; }
};
void closeTo(double a,double b,double eps=1e-9) { assert(std::fabs(a-b)<=eps); }
}

int main() {
    assert(previewGain(-49)==0);
    assert(previewGain(-18)<.126 && previewGain(-18)>.125);
    assert(previewGain(24)==previewGain(-12));
    for (int rate : {44100,48000,96000}) {
        PCM_source_transfer_t b{};
        double samples[512];
        b.nch=2;b.samplerate=rate;b.length=b.samples_out=256;b.samples=samples;
        Guard a;
        for (int i=0;i<256;++i) {
            samples[2*i]=.2; samples[2*i+1]=-.1;
        }
        a.process(b,true);
        assert(samples[510]==.2 && samples[511]==-.1);
        double worst=0;
        for (int block=0;block<150;++block) {
            b.time_s+=256./rate;
            for (int i=0;i<256;++i) {
                samples[2*i]=!block && i==101 ? 8 : 1;
                samples[2*i+1]=samples[2*i]*-.25;
            }
            a.process(b,true);
            for(int i=0;i<256;++i) {
                double p=samples[2*i];
                assert(std::isfinite(p) && std::abs(p)<=1.);
                assert(samples[2*i+1]==p*-.25);
                worst=std::max(worst,p*previewGain(50));
            }
        }
        assert(samples[510]<=.34 && samples[510]>.29);
        std::printf("%d Hz, maximum %.2f dBFS, dense %.2f dBFS at default\n",
            rate,20*std::log10(worst),20*std::log10(samples[510]*previewGain(-18)));
        Guard manual;
        b.time_s=0;
        std::fill(samples,samples+512,2.);
        manual.process(b,false);
        assert(samples[511]==1.);
        b.time_s=11.;
        samples[2]=std::numeric_limits<double>::infinity();
        samples[3]=std::numeric_limits<double>::quiet_NaN();
        manual.process(b,false);
        assert(samples[0]==0 && samples[2]==0 && samples[3]==0 && samples[511]==1);
    }
 // ---- Original speed passthrough, unchanged by the L03 additions. ----
    createPitchShift=makeFake;
    {
        lastShift=nullptr;
        std::atomic<bool> autoLv{false};
        auto *src=new PreviewSource(new File,dispose,autoLv,1.0,true,false);
        assert(src->ready() && lastShift==nullptr);
        closeTo(src->GetLength(),4.0);
        Block b(100);
        b.t.time_s=0.0;
        src->GetSamples(&b.t);
        assert(b.t.samples_out==100);
        for (int i=0;i<100;++i) {
            closeTo(b.at(i),File::val(i,false));
            closeTo(b.at(i,1),File::val(i,false)*-.25);
        }
        assert(src->positionMs(1.0)==1000);
        assert(src->positionMs(4.0)==4000);
        delete src;
        assert(alive==0);
    }
 // ---- 120 BPM 4 s loop at 150 BPM: effective length 3.2 s, tempo 1.25. ----
    {
        lastShift=nullptr;
        std::atomic<bool> autoLv{false};
        auto *f=new File;
        auto *src=new PreviewSource(f,dispose,autoLv,1.25,true,false);
        FakeShift *ps=lastShift;
        assert(src->ready() && ps);
        closeTo(ps->tempo,1.25);
        closeTo(ps->shift,1.0);
        closeTo(ps->formant,1.0);
        assert(ps->quality==-1);
        closeTo(src->GetLength(),3.2);
        // Output frames follow source frames 1:1 in order (FIFO stand-in);
        // 100 output frames pull 1.25x source frames.
        Block b(100);
        b.t.time_s=0.0;
        src->GetSamples(&b.t);
        assert(b.t.samples_out==100);
        closeTo(ps->srate,1000); assert(ps->nch==2);
        for (int i=0;i<100;++i) closeTo(b.at(i),File::val(i,false));
        assert(f->reads>=125 && f->reads<=150); // 1.25x source frames for 100 output frames
        const size_t buffered=ps->q.size()/2;
        assert(buffered>=25 && buffered<=60);
        // Next block is continuous: no reset, still aligned to the timeline.
        const int resets=ps->resets;
        b.t.time_s=0.1; b.t.samples_out=0;
        src->GetSamples(&b.t);
        assert(ps->resets==resets && b.t.samples_out==100);
        for (int i=0;i<100;++i) closeTo(b.at(i),File::val(100+i,false));
        // Source position reported to the panel follows output time * rate.
        assert(src->positionMs(0.8)==1000);
        assert(src->positionMs(1.6)==2000);
        assert(src->positionMs(3.2)==4000); // past the end, panel stops
        // A real seek resets the shifter and re-primes from the new source time.
        b.t.time_s=0.8; b.t.samples_out=0;
        src->GetSamples(&b.t);
        assert(ps->resets==resets+1 && b.t.samples_out==100);
        for (int i=4;i<100;++i) closeTo(b.at(i),File::val(1000+i,false));
        delete src;
        assert(alive==0);
    }
 // ---- Varispeed (no pitch preservation): shift follows the rate ratio. ----
    {
        lastShift=nullptr;
        std::atomic<bool> autoLv{false};
        auto *f=new File;
        auto *src=new PreviewSource(f,dispose,autoLv,0.5,false,false);
        FakeShift *ps=lastShift;
        assert(src->ready() && ps);
        closeTo(ps->tempo,0.5);
        closeTo(ps->shift,0.5);
        closeTo(src->GetLength(),8.0);
        Block b(100);
        b.t.time_s=0.0;
        src->GetSamples(&b.t);
        assert(b.t.samples_out==100);
        for (int i=0;i<100;++i) closeTo(b.at(i),File::val(i,false));
        // 0.5x never reads more than one source frame per output frame.
        assert(f->reads<=120);
        delete src;
        lastShift=nullptr;
        src=new PreviewSource(new File,dispose,autoLv,2.0,false,false);
        ps=lastShift;
        assert(ps);
        closeTo(ps->tempo,2.0);
        closeTo(ps->shift,2.0);
        closeTo(src->GetLength(),2.0);
        delete src;
    }
 // ---- Looping wraps the source seamlessly and never flushes. ----
    {
        lastShift=nullptr;
        std::atomic<bool> autoLv{false};
        auto *src=new PreviewSource(new File,dispose,autoLv,1.25,true,true);
        FakeShift *ps=lastShift;
        assert(src->ready() && ps && src->looping());
        closeTo(src->GetLength(),3.2);
        Block b(200);
        b.t.time_s=3.1; // 0.1 s before the loop point -> source 3.875 s
        src->GetSamples(&b.t);
        assert(b.t.samples_out==200);
        for (int i=4;i<200;++i) {
            const long long idx=(3875+i)%4000;
            closeTo(b.at(i),File::val(idx,false));
        }
        assert(ps->flushes==0);
        // Host wraps curpos to 0 at the loop boundary: the stream continues
        // without a shifter reset, so the loop point stays gapless.
        const int resets=ps->resets;
        b.t.time_s=0.0; b.t.samples_out=0;
        src->GetSamples(&b.t);
        assert(ps->resets==resets && b.t.samples_out==200);
        for (int i=0;i<200;++i) closeTo(b.at(i),File::val((3875+200+i)%4000,false));
        // Position wraps with the loop.
        assert(src->positionMs(0.0)==0);
        assert(src->positionMs(3.1)==3875);
        assert(src->positionMs(3.2)==0);
        delete src;
    }
 // ---- Original speed looping wraps at the source end as well. ----
    {
        std::atomic<bool> autoLv{false};
        auto *src=new PreviewSource(new File,dispose,autoLv,1.0,true,true);
        closeTo(src->GetLength(),4.0);
        Block b(200);
        b.t.time_s=3.9;
        src->GetSamples(&b.t);
        assert(b.t.samples_out==200);
        for (int i=4;i<200;++i) closeTo(b.at(i),File::val((3900+i)%4000,false));
        delete src;
    }
 // ---- Guard / limiter still bounds stretched and looping audio. ----
    {
        lastShift=nullptr;
        std::atomic<bool> autoLv{true};
        auto *f=new File; f->loud=true;
        auto *src=new PreviewSource(f,dispose,autoLv,1.25,true,true);
        FakeShift *ps=lastShift;
        assert(src->ready() && ps);
        Block b(256);
        double worst=0;
        for (int block=0;block<80;++block) {
            b.t.time_s=block*0.256;
            b.t.samples_out=0;
            src->GetSamples(&b.t);
            assert(b.t.samples_out==256);
            assert(ps->q.size()/2<=80); // queued output must not grow per block
            for (int i=0;i<256;++i) {
                const double p=b.at(i);
                assert(std::isfinite(p) && std::fabs(p)<=1.0);
                closeTo(b.at(i,1),p*-.25,1e-12);
                worst=std::max(worst,std::fabs(p));
            }
        }
        assert(worst<=1.0 && worst>.2);
        std::printf("stretched + looped loud input bounded at %.2f dBFS\n",20*std::log10(worst));
        delete src;
    }
 // ---- deck_preview.h: ABI, fallback and position queries. ----
    {
        static int failPlay=0;
        openFile=[](const char *p)->PCM_source *{ auto *f=new File; f->loud=p[0]=='L'; return f; };
        destroy=dispose;
        play=[](Preview *)->int { return failPlay ? 0 : 1; };
        stop=[](Preview *)->int { return 1; };
#ifdef _WIN32
        InitializeCriticalSection(&player.lock);
#else
        pthread_mutex_init(&player.lock,nullptr);
#endif
        int before=alive;
        createPitchShift=makeFake;
        assert(info(0)==1 && info(1)==0);
        // Original API: unchanged behaviour.
        assert(audition("a.wav",-18,1000,0)==1000);
        closeTo(player.position,1.0);
        assert(player.loop==false);
        assert(update(0,-1,0)==1000);
        player.position=1.5;
        assert(update(0,-1,0)==1500);
        // New API: 120 -> 150 BPM at 1.25x, pitch preserved, beat loop.
        assert(auditionEx("a.wav",-18,1000,0,125000,1,1)==1000);
        closeTo(player.position,0.8);
        assert(player.loop==true);
        closeTo(static_cast<PreviewSource*>(player.source)->GetLength(),3.2);
        assert(update(0,-1,0)==1000);
        player.position=1.6; // 1.6 s output -> 2.0 s source
        assert(update(0,-1,0)==2000);
        player.position=3.2; // loop point wraps to the source start
        assert(update(0,-1,0)==0);
        player.position=3.1;
        assert(update(0,-1,0)==3875);
        // Gain change and seek keep working on the same preview.
        assert(update(-24,-3,1)==3875);
        closeTo(player.volume,previewGain(-24));
        assert(update(-24,500,1)==500); // source 500 ms -> output 400 ms
        closeTo(player.position,0.4);
        // Stop releases the source and the pitch shifter.
        assert(audition("",0,-2,0)==-1 && player.source==nullptr);
        // Half speed without pitch preservation.
        assert(auditionEx("a.wav",-18,0,0,50000,0,0)==0);
        FakeShift *ps=lastShift;
        assert(ps && std::fabs(ps->tempo-0.5)<1e-9 && std::fabs(ps->shift-0.5)<1e-9);
        assert(audition("",0,-2,0)==-1);
        // Exercise the actual ReaScript declaration and vararg entry point.
        // Passing 125000 as a double and scaling twice used to play at 1x.
        assert(std::strcmp(definitionEx+4,"const char*,int,int,int,int,int,int")==0);
        auto arg=[](intptr_t v){return reinterpret_cast<void *>(v);};
        char path[]="a.wav";
        void *args[]={path,arg(-18),arg(1000),arg(0),arg(125000),arg(0),arg(1)};
        assert(varargEx(args,7)==arg(1000));
        closeTo(player.position,.8);
        closeTo(player.source->GetLength(),3.2);
        closeTo(lastShift->shift,1.25);
        closeTo(lastShift->formant,1.);
        assert(player.loop && varargEx(args,6)==arg(-1));
        args[4]=nullptr;
        assert(varargEx(args,7)==arg(-1));
        // Rate range and missing pitch API are refused instead of faked.
        assert(auditionEx("a.wav",-18,0,0,500000,1,0)==-1 && player.source==nullptr);
        createPitchShift=nullptr;
        assert(info(0)==0);
        assert(auditionEx("a.wav",-18,0,0,125000,1,0)==-1 && player.source==nullptr);
        assert(auditionEx("a.wav",-18,0,0,100000,1,0)==0);
        assert(audition("",0,-2,0)==-1);
        // Failed PlayPreview leaves nothing behind.
        failPlay=1;
        assert(audition("a.wav",-18,0,0)==-1 && player.source==nullptr);
        failPlay=0;
        createPitchShift=nullptr;
        assert(alive==before);
#ifdef _WIN32
        DeleteCriticalSection(&player.lock);
#else
        pthread_mutex_destroy(&player.lock);
#endif
    }
    std::printf("OK: preview guard, pitch-preserving stretch, loop, fallback and position mapping\n");
}
