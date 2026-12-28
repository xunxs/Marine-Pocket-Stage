#pragma once
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <new>
#include <cstdio>
#include <cstring>
#include <string>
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
static constexpr int ALIGN_ERROR=-32768;
static constexpr int ALIGN_RATE_MIN=12500;  // M03 affine map rate, x100000
static constexpr int ALIGN_RATE_MAX=800000;
static constexpr int ALIGN_SYNC=256; // opt in to final take pitch / source phase
static constexpr int ALIGN_TRANSIENT=512; // offset only, respect B_LOOPSRC
static void *(*current)(int,char *,int);
static void *(*selected)(void *,int);
static int (*count)(void *);
static void *(*activeTake)(void *);
static int (*state)(void *);
static bool (*valid)(void *,void *,const char *);
static PCM_source *(*sourceOf)(void *);
static bool (*setSource)(void *,PCM_source *);
static double (*takeInfo)(void *,const char *);
static double (*itemInfo)(void *,const char *);
static bool (*takeString)(void *,const char *,char *,bool);
static void (*refresh)(void *);
static int (*registration)(const char *,void *);
static bool watching=false;

// M03 candidate audition mapping: the host still reads the take at its own
// offset/rate, while this wrapper maps that source time to the candidate:
//   candidate time = (take source time + delta) * rate
// delta covers transient alignment (rate 1) or the offset/rate difference of
// SYNC. A rate change reuses REAPER's pitch-shift API exactly like L03/L04;
// without it a non-unity rate is refused. Configurations are created on the
// main thread and published atomically; older ones stay alive with the Trial
// so an audio callback finishing the previous block never reads freed state.
struct Align {
    double delta=0.;
    double rate=1.;
    bool preserve=true, sync=false, transient=false, loop=false;
    IReaperPitchShift *shifter=nullptr;
    double readTime=0., expectOut=0., formatRate=0.;
    int formatChannels=0;
    bool primed=false;
    ~Align() { delete shifter; }
};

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
    std::atomic<Align *> align{nullptr};
    std::vector<Align *> aligns;
#ifdef _WIN32
    // Only an explicitly approved offline audition may reopen this source.
    // A live comparison still works when there is no stable file on disk.
    BY_HANDLE_FILE_INFORMATION identity{};
#endif
    Trial(void *p,void *i,void *t,PCM_source *a,PCM_source *b):
        project(p),item(i),take(t),original(a),trial(b) {}
    ~Trial() override {
        Trial *expected=this;
        live.compare_exchange_strong(expected,nullptr);
        for (Align *a : aligns) delete a;
        aligns.clear();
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
    double GetLength() override {
        double length=trial->GetLength();
        const Align *a=align.load(std::memory_order_acquire);
        if (a && a->rate>0.) {
            length/=a->rate;
            // REAPER stops a non-looping take at this source time, before
            // applying our offset. A looping take needs the whole period.
            if ((a->sync || a->transient) && !a->loop) length-=a->delta;
        }
        return length;
    }
    double GetLengthBeats() override { return trial->GetLengthBeats(); }
    int GetBitsPerSample() override { return trial->GetBitsPerSample(); }
    double GetPreferredPosition() override { return original->GetPreferredPosition(); }
    int PropertiesWindow(HWND parent) override { return original->PropertiesWindow(parent); }
    // Identity alignment keeps the original pass-through path untouched.
    void mappedSamples(Align *a,PCM_source_transfer_t *block) {
        if (!block || !block->samples || block->length<=0 || block->nch<=0) { trial->GetSamples(block); return; }
        const int length=block->length, nch=block->nch;
        const double sr=block->samplerate>0. ? block->samplerate : (trial->GetSampleRate()>0. ? trial->GetSampleRate() : 48000.);
        std::fill(block->samples,block->samples+static_cast<size_t>(length)*nch,0.);
        const double t=block->time_s+a->delta;
        const bool wrap=a->transient && a->loop;
        const double period=wrap ? trial->GetLength() : 0.;
        // One rounding tolerance for both sides of a split. An exact frame
        // offset passed as integer microseconds may land just before zero.
        const double eps=a->transient ? 0.5001e-6 : 0.;
        block->samples_out=length;
        if (!std::isfinite(sr) || !std::isfinite(t) ||
            (wrap && (!(period>0.) || !std::isfinite(period)))) return;
        int pos=0;
        if (!wrap && t < -eps) {
            const double frames=std::ceil((-t-eps)*sr);
            if (frames>=length) return;
            pos=static_cast<int>(frames);
        }
        while (pos<length) {
            double phase=t+pos/sr;
            int count=length-pos;
            if (wrap) {
                // REAPER wraps before our offset. Split the buffer at the
                // actual candidate seam, keeping phase on the source clock.
                phase=std::fmod(phase,period);
                if (phase<0.) phase+=period;
                if (period-phase<=eps) phase=0.;
                const double until=std::ceil((period-phase-eps)*sr);
                if (until<count) count=std::max(1,static_cast<int>(until));
            }
            PCM_source_transfer_t in=*block;
            in.time_s=std::max(0.,phase);
            in.absolute_time_s+=pos/sr;
            in.length=count;
            in.samples=block->samples+static_cast<size_t>(pos)*nch;
            in.samples_out=0;
            trial->GetSamples(&in);
            const int got=std::clamp(in.samples_out,0,count);
            if (got<count) std::fill(in.samples+static_cast<size_t>(got)*nch,
                                     in.samples+static_cast<size_t>(count)*nch,0.);
            pos+=count;
        }
    }
    // Rate / pitch preserving audition. Mirrors PreviewSource's shifter loop
    // without its level guard: the take and track FX still own
    // gain, fades and routing.
    void shiftedSamples(Align *a,PCM_source_transfer_t *block) {
        if (!block) return;
        const int want=block->length, nch=block->nch;
        if (!block->samples || want<=0 || nch<=0 || !a->shifter) { block->samples_out=0; return; }
        std::fill(block->samples,block->samples+static_cast<size_t>(want)*nch,0.);
        block->samples_out=0;
        const double sr=block->samplerate;
        const double duration=trial->GetLength();
        const double rate=a->rate;
        const double length=duration/rate;
        if (!(sr>0.) || !(duration>0.) || !(length>0.)) return;
        double outTime=block->time_s+a->delta;
        // The host wraps its take time *before* alignment. For SYNC the
        // aligned phase may straddle that boundary in either direction.
        if (a->loop) {
            outTime-=std::floor(outTime/length)*length;
            if (outTime>=length-1e-9) outTime=0.;
        }
        if (outTime<0. || outTime>=length-1e-9) return;
        if (sr!=a->formatRate || nch!=a->formatChannels) {
            a->shifter->set_srate(sr);
            a->shifter->set_nch(nch);
            a->formatRate=sr;
            a->formatChannels=nch;
            a->primed=false;
        }
        bool seek=!a->primed;
        if (!seek && std::fabs(outTime-a->expectOut)>1.5/sr) seek=true;
        if (seek) {
            a->shifter->Reset();
            a->readTime=outTime*rate;
            a->primed=true;
        }
        int produced=seek ? 0 : drainPitch(a->shifter,want,block->samples), iterations=0;
        while (produced<want && iterations++<64) {
            const int need=want-produced;
            int request=static_cast<int>(std::ceil(need*rate));
            if (request>16384) request=16384;
            // The stretch engine emits whole grains. A two-frame tail can
            // require another full grain of input even at a small ratio.
            // Keep the bounded feed loop and drain any surplus next block.
            request=std::max(request,a->sync ? 512 : 16);
            ReaSample *buf=a->shifter->GetBuffer(request);
            if (!buf) break;
            int filled=0;
            bool eof=false;
            for (int pass=0; pass<32 && filled<request; ++pass) {
                double t=a->readTime;
                if (t<0.) t=0.;
                if (t>=duration-0.5/sr) {
                    if (!a->loop) { eof=true; break; }
                    a->readTime=t=0.;
                }
                const int chunk=request-filled;
                PCM_source_transfer_t in=*block;
                in.time_s=t;
                in.length=chunk;
                in.samples=buf+static_cast<size_t>(filled)*nch;
                in.samples_out=0;
                trial->GetSamples(&in);
                const int got=std::min(std::max(in.samples_out,0),chunk);
                if (got<=0) { eof=true; break; }
                filled+=got;
                a->readTime+=got/sr;
                if (got<chunk) {
                    if (!a->loop) { eof=true; break; }
                    a->readTime=0.;
                }
            }
            a->shifter->BufferDone(filled);
            if (eof) a->shifter->FlushSamples();
            int got=drainPitch(a->shifter,need,block->samples+static_cast<size_t>(produced)*nch);
            produced+=got;
            if (eof && got==0) break;
            if (filled==0 && got==0) break;
        }
        block->samples_out=produced;
        if (produced>0) {
            a->expectOut=outTime+produced/sr;
            if (a->loop) a->expectOut=std::fmod(a->expectOut,length);
        }
    }
    void GetSamples(PCM_source_transfer_t *block) override {
        if (!block) return;
        Align *a=align.load(std::memory_order_acquire);
        if (a && a->shifter) shiftedSamples(a,block);
        else if (a && a->delta!=0.) mappedSamples(a,block);
        else trial->GetSamples(block);
        const int centi=trim.load(std::memory_order_relaxed);
        if (!centi || !block->samples || block->samples_out<=0 || block->nch<=0) return;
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
// Read-only, current project only. No heartbeat, selection, path or restore.
// Serialize the mapping actually used by the audio thread, not a UI setting.
static const char *compareState() {
    auto *s=live.load();
    if (!s || current(-1,nullptr,0)!=s->project) return "";
    if (!attached(s) || !s->original) return "?";
    char guid[64]{};
    if (!takeString || !takeString(s->take,"GUID",guid,false) || std::strlen(guid)!=38) return "?";
    auto *a=s->align.load(std::memory_order_acquire);
    const int flags=a ? int(a->preserve)+(a->sync ? ALIGN_SYNC : a->transient ? ALIGN_TRANSIENT : 0) : -1;
    static char value[192];
    std::snprintf(value,sizeof(value),"%d|%d|%d|%d|%d|%.17g|%d|%s",sequence,
        s->trim.load(),a ? int(std::lround(a->delta*1e6)) : 0,
        a ? int(std::lround(a->rate*100000)) : 100000,flags,
        s->original->GetSampleRate(),s->original->GetNumChannels(),guid);
    return value;
}
#ifdef _WIN32
static bool fileInfo(const char *file,BY_HANDLE_FILE_INFORMATION &v) {
    if (!file || !*file) return false;
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,file,-1,nullptr,0);
    if (n<4 || n>32767) return false;
    std::wstring path(n,L'\0');
    if (!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,file,-1,path.data(),n) ||
        path[1]!=L':' || (path[2]!=L'\\' && path[2]!=L'/')) return false;
    HANDLE h=CreateFileW(path.c_str(),FILE_READ_ATTRIBUTES,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,
                         nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
    if (h==INVALID_HANDLE_VALUE) return false;
    bool ok=GetFileInformationByHandle(h,&v) && (v.nFileSizeLow || v.nFileSizeHigh)
        && (v.nFileIndexHigh || v.nFileIndexLow) && !(v.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY);
    CloseHandle(h);
    return ok;
}
// Native host-to-host only. No ReaScript binding, caller-provided path, or
// client-visible location. The bridge pins the file while the worker reads it.
static const char *renderSource(const char *expected) {
    auto *s=live.load();
    if (!expected || !s || !same(s) || std::strcmp(expected,compareState()) || *expected=='?') return nullptr;
    const char *file=s->trial->GetFileName();
    BY_HANDLE_FILE_INFORMATION v{};
    const auto &old=s->identity;
    if (!fileInfo(file,v) || v.dwVolumeSerialNumber!=old.dwVolumeSerialNumber ||
        v.nFileIndexHigh!=old.nFileIndexHigh || v.nFileIndexLow!=old.nFileIndexLow ||
        v.nFileSizeHigh!=old.nFileSizeHigh || v.nFileSizeLow!=old.nFileSizeLow ||
        CompareFileTime(&v.ftLastWriteTime,&old.ftLastWriteTime)) return nullptr;
    return file;
}
#endif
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
#ifdef _WIN32
    BY_HANDLE_FILE_INFORMATION identity{};
    if (!fileInfo(file,identity)) identity={};
#endif
    auto *b=openFile(file);
    if (!b) return -1;
    if (!b->IsAvailable() || b->GetSampleRate()<=0 || b->GetLength()<=0 ||
        b->GetNumChannels()<1 || b->GetNumChannels()>2) { destroy(b); return -1; }
    auto *next=new(std::nothrow) Trial(p,i,t,a,b);
    if (!next) { destroy(b); return -1; }
#ifdef _WIN32
    next->identity=identity;
#endif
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
// M03: align the live candidate Trial only. delta_us shifts the candidate
// source time and rate_x100000 scales it; preserve keeps pitch when the rate
// changes. A non-unity rate is refused when the host has no pitch API.
static int alignSet(int token,int deltaUs,int rateQ,int preserve) {
    // A read-only probe has no token, cannot change a Trial and returns
    // ALIGN_ERROR on older builds. Values 0/1 keep their original meaning.
    if (!token && !deltaUs && !rateQ && preserve==ALIGN_SYNC)
        return takeInfo && itemInfo && createPitchShift ? 1 : ALIGN_ERROR;
    if (!token && !deltaUs && !rateQ && preserve==ALIGN_TRANSIENT)
        return itemInfo ? 1 : ALIGN_ERROR;
    auto *s=live.load();
    if (!s || !token || token!=sequence) return ALIGN_ERROR;
    if (!same(s)) { restore(s); return ALIGN_ERROR; }
    seen=Clock::now();
    if (deltaUs<-2000000000 || deltaUs>2000000000) return ALIGN_ERROR;
    rateQ=std::clamp(rateQ,ALIGN_RATE_MIN,ALIGN_RATE_MAX);
    const double rate=rateQ/100000.;
    const bool unity=std::fabs(rate-1.)<1e-12;
    const bool transient=preserve==ALIGN_TRANSIENT || preserve==ALIGN_TRANSIENT+1;
    if (transient && (!unity || !itemInfo)) return ALIGN_ERROR;
    Align *a=new(std::nothrow) Align();
    if (!a) return ALIGN_ERROR;
    a->delta=deltaUs/1e6;
    a->rate=unity ? 1. : rate;
    a->sync=preserve==ALIGN_SYNC || preserve==ALIGN_SYNC+1;
    a->transient=transient;
    if (transient) {
        a->loop=itemInfo(s->item,"B_LOOPSRC")!=0.;
        if (!a->loop && !(s->trial->GetLength()>a->delta)) { delete a; return ALIGN_ERROR; }
    }
    a->preserve=a->sync ? preserve==ALIGN_SYNC+1 : preserve!=0;
    double shift=a->preserve ? 1. : rate;
    if (a->sync) {
        if (!takeInfo || !itemInfo) { delete a; return ALIGN_ERROR; }
        // REAPER still applies the old take's pitch after our PCM source.
        // Divide that out here; APPLY uses zero semitones and the target
        // rate, even when the Trial's relative rate is exactly one.
        const double oldRate=takeInfo(s->take,"D_PLAYRATE");
        const double pitch=takeInfo(s->take,"D_PITCH");
        const bool oldPreserve=takeInfo(s->take,"B_PPITCH")!=0.;
        const double outer=std::exp2(pitch/12.)*(oldPreserve ? 1. : oldRate);
        shift=(a->preserve ? 1. : oldRate*rate)/outer;
        if (!(oldRate>0.) || !(shift>0.) || !std::isfinite(shift)) { delete a; return ALIGN_ERROR; }
        a->loop=itemInfo(s->item,"B_LOOPSRC")!=0.;
    }
    if (!unity || std::fabs(shift-1.)>1e-12) {
        a->shifter=createPitchShift ? createPitchShift(REAPER_PITCHSHIFT_API_VER) : nullptr;
        if (!a->shifter) { delete a; return ALIGN_ERROR; }
        configurePitch(a->shifter,a->rate,a->preserve);
        if (a->sync) a->shifter->set_shift(shift);
    }
    try { s->aligns.push_back(a); }
    catch (...) { delete a; return ALIGN_ERROR; }
    s->align.store(a,std::memory_order_release);
    return 0;
}
static void *invokeState(void **,int n) {
    return (void *)(n==0 ? compareState() : "?");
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
static void *invokeAlign(void **v,int n) {
    auto integer=[&](int i){return static_cast<int>(reinterpret_cast<intptr_t>(v[i]));};
    int result=n==4 ? alignSet(integer(0),integer(1),integer(2),integer(3)) : ALIGN_ERROR;
    return reinterpret_cast<void *>(static_cast<intptr_t>(result));
}
static char desc[]="int\0const char*,int,int\0file,token,operation\0Compare audio on a single selected item. 1 listen (initial token 0), 2 heartbeat, 0 restore. Returns token or -1 on error.";
static char levelDesc[]="int\0const char*,int,int\0file,start_ms,window_ms\0Pre-FX source RMS in centi-dBFS for a fixed window from start_ms. -32768 error, -32767 silence.";
static char trimDesc[]="int\0int,int\0token,centi_db\0Set temporary candidate-only audition trim (-4800..1200 centi-dB) on the current comparison, before track FX. Never saved. -32768 on error.";
static char alignDesc[]="int\0int,int,int,int\0token,delta_us,rate_x100000,preserve\0Map the live comparison Trial: candidate time = (take source time + delta) * rate. Preserve 0/1 changes/keeps pitch. Add 256 for SYNC with zero take pitch or 512 for TRANS at unity rate with source looping respected. Probe 0,0,0,256 or 0,0,0,512 returns 1 when supported. Never saved. 0 or -32768.";
static char stateDesc[]="const char*\0\0\0Read current IN MIX source and mapping without renewing it. Empty if none, ? if uncertain. No file paths.";
static void shutdown() {
    if (!registration) return;
    if (auto *s=live.load()) restore(s);
    if (watching) registration("-timer",(void *)watch);
    watching=false;
    registration("-APIdef_MarineDeck_CompareState",stateDesc);
    registration("-APIvararg_MarineDeck_CompareState",(void *)invokeState);
    registration("-API_MarineDeck_CompareState",(void *)compareState);
#ifdef _WIN32
    registration("-API_MarineDeck_RenderSourceV1",(void *)renderSource);
#endif
    registration("-APIdef_MarineDeck_Compare",desc);
    registration("-APIvararg_MarineDeck_Compare",(void *)invoke);
    registration("-API_MarineDeck_Compare",(void *)compare);
    registration("-APIdef_MarineDeck_CompareLevel",levelDesc);
    registration("-APIvararg_MarineDeck_CompareLevel",(void *)invokeLevel);
    registration("-API_MarineDeck_CompareLevel",(void *)levelOf);
    registration("-APIdef_MarineDeck_CompareTrim",trimDesc);
    registration("-APIvararg_MarineDeck_CompareTrim",(void *)invokeTrim);
    registration("-API_MarineDeck_CompareTrim",(void *)trimSet);
    registration("-APIdef_MarineDeck_CompareAlign",alignDesc);
    registration("-APIvararg_MarineDeck_CompareAlign",(void *)invokeAlign);
    registration("-API_MarineDeck_CompareAlign",(void *)alignSet);
    registration=nullptr;
}
static void setup(int (*add)(const char *,void *),void *(*get)(const char *),bool renderer=false) {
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
    takeInfo=reinterpret_cast<decltype(takeInfo)>(get("GetMediaItemTakeInfo_Value"));
    itemInfo=reinterpret_cast<decltype(itemInfo)>(get("GetMediaItemInfo_Value"));
    takeString=reinterpret_cast<decltype(takeString)>(get("GetSetMediaItemTakeInfo_String"));
    registration=add;
    watching=!renderer && add("timer",(void *)watch);
    if ((!renderer && !watching) || !add("API_MarineDeck_Compare",(void *)compare) ||
        !add("API_MarineDeck_CompareState",(void *)compareState) ||
        !add("APIvararg_MarineDeck_CompareState",(void *)invokeState) ||
        !add("APIdef_MarineDeck_CompareState",stateDesc) ||
#ifdef _WIN32
        !add("API_MarineDeck_RenderSourceV1",(void *)renderSource) ||
#endif
        !add("APIvararg_MarineDeck_Compare",(void *)invoke) ||
        !add("APIdef_MarineDeck_Compare",desc) ||
        !add("API_MarineDeck_CompareLevel",(void *)levelOf) ||
        !add("APIvararg_MarineDeck_CompareLevel",(void *)invokeLevel) ||
        !add("APIdef_MarineDeck_CompareLevel",levelDesc) ||
        !add("API_MarineDeck_CompareTrim",(void *)trimSet) ||
        !add("APIvararg_MarineDeck_CompareTrim",(void *)invokeTrim) ||
        !add("APIdef_MarineDeck_CompareTrim",trimDesc) ||
        !add("API_MarineDeck_CompareAlign",(void *)alignSet) ||
        !add("APIvararg_MarineDeck_CompareAlign",(void *)invokeAlign) ||
        !add("APIdef_MarineDeck_CompareAlign",alignDesc)) shutdown();
}
}
