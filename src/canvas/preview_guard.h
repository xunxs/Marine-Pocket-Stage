#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstddef>
#include "preview_source_api.h"

namespace marine_preview {
// Host pitch-shift factory (ReaperGetPitchShiftAPI), filled in by
// deck_preview.h on install. Null on hosts or builds without it: playback
// speed changes are then refused and the panel keeps the original speed.
static IReaperPitchShift *(*createPitchShift)(int)=nullptr;
inline bool pitchShiftAvailable() { return createPitchShift!=nullptr; }

// REAPER uses ratios for both pitch and formants. Zero is not neutral.
inline void configurePitch(IReaperPitchShift *shifter,double rate,bool preserve) {
    shifter->SetQualityParameter(-1);
    shifter->set_tempo(rate);
    shifter->set_shift(preserve ? 1.0 : rate);
    shifter->set_formant_shift(1.0);
}

// A stretch engine can return more than a block per input block. Consume
// queued frames before feeding more, particularly for long slow loops.
inline int drainPitch(IReaperPitchShift *shifter,int want,ReaSample *samples) {
    return std::clamp(shifter->GetSamples(want,samples),0,want);
}

// All channels share the same attenuation. Never amplify quiet material.
// No allocations, locks, analysis of other files or project routing here.
class Guard {
    double power=0, trim=1, peakTrim=1, next=0, fade=1;
public:
    void process(PCM_source_transfer_t &b, bool autoLevel) {
        if (!b.samples || b.nch<=0 || b.samplerate<=0 || b.samples_out<=0) return;
        if (std::abs(next-b.time_s)>1.5/b.samplerate) {
            power=0; trim=peakTrim=1;
            fade=b.time_s>0 ? 0 : 1; // soften mid-file seeks, keep attacks at zero
        }
        const int frames=std::min(b.length,b.samples_out);
        next=b.time_s+frames/b.samplerate;
        const double avg=1-std::exp(-1/(.020*b.samplerate));
        const double release=1-std::exp(-1/(.400*b.samplerate));
        const double attack=1-std::exp(-1/(.004*b.samplerate));
        const double ramp=1/(.002*b.samplerate);
        for(int i=0;i<frames;++i) {
            auto *p=b.samples+i*b.nch;
            double peak=0;
            for(int c=0;c<b.nch;++c) {
                if(!std::isfinite(p[c])) p[c]=0;
                peak=std::max(peak,std::abs(p[c]));
            }
            // Bound overs in float media before measuring sustained energy.
            peakTrim=std::min(peakTrim+(1-peakTrim)*release,peak>1 ? 1/peak : 1.);
            const double normalized=peak*peakTrim;
            power+=(normalized*normalized-power)*avg;
            const double target=autoLevel && power>.1 ? std::sqrt(.1/power) : 1.;
            trim+=(target-trim)*(target<trim ? attack : release);
            const double scale=peakTrim*trim*fade;
            fade=std::min(1.,fade+ramp);
            for(int c=0;c<b.nch;++c) p[c]*=scale;
        }
    }
};

// Only this temporary decoder is passed to PlayPreview. Keep GetSource and
// Extended opaque so the host cannot accidentally bypass this preview path.
// The output timeline is always real time (the preview's curpos): GetLength()
// reports the effective duration (source length / rate), GetSamples maps the
// requested output time to source time * rate and feeds REAPER's pitch shift
// API. With rate=1 the source is passed through untouched. When looping, the
// source wraps seamlessly (also at rate=1) so the host never reads past the
// end of the file.
class PreviewSource final : public PCM_source {
    PCM_source *input;
    void (*dispose)(PCM_source *);
    std::atomic<bool> &level;
    Guard guard;
    double rate=1, duration=0, length=0;
    bool preserve=true, loop=false;
    IReaperPitchShift *shifter=nullptr;
    double readTime=0, expectOut=0, formatRate=0;
    int formatChannels=0;
    bool primed=false;

    static double wrapTime(double t,double span) {
        if (!(span>0)) return 0;
        t=std::fmod(t,span);
        if (t<0) t+=span;
        if (t>=span-1e-9*std::max(1.0,span)) t=0;
        return t;
    }
    // Pull source frames at a source-time position into dst.
    int readInput(double sourceTime,int frames,ReaSample *dst,const PCM_source_transfer_t &ref) {
        if (frames<=0) return 0;
        PCM_source_transfer_t in=ref;
        in.time_s=sourceTime;
        in.length=frames;
        in.samples=dst;
        in.samples_out=0;
        input->GetSamples(&in);
        if (in.samples_out<=0) return 0;
        return std::min(in.samples_out,frames);
    }
    void silence(PCM_source_transfer_t *b,int from) {
        if (from<0) from=0;
        if (from<(int)b->length)
            std::fill(b->samples+static_cast<size_t>(from)*b->nch,
                      b->samples+static_cast<size_t>(b->length)*b->nch,0.0);
    }
public:
    PreviewSource(PCM_source *s,void (*d)(PCM_source *),std::atomic<bool> &a,
                  double playbackRate=1.0,bool keepPitch=true,bool looping=false)
        : input(s),dispose(d),level(a),preserve(keepPitch),loop(looping) {
        duration=input && input->GetLength()>0 ? input->GetLength() : 0;
        rate=playbackRate>0 ? playbackRate : 1.0;
        if (std::fabs(rate-1.0)<1e-9) rate=1.0;
        if (rate!=1.0) {
            shifter=createPitchShift ? createPitchShift(REAPER_PITCHSHIFT_API_VER) : nullptr;
            if (shifter) configurePitch(shifter,rate,preserve);
        }
        length=duration/rate;
    }
    ~PreviewSource() override {
        if (shifter) { delete shifter; shifter=nullptr; }
        dispose(input);
    }
    // False when a speed change was requested but the host has no pitch API.
    bool ready() const { return rate==1.0 || shifter!=nullptr; }
    double playbackRate() const { return rate; }
    double effectiveLength() const { return length; }
    bool looping() const { return loop; }
    // Source position in seconds for an output timeline position. Non-loop
    // playback keeps growing past the source length so the panel can stop.
    double sourcePosition(double t) const {
        if (!(t>=0)) return -1;
        if (loop) t=wrapTime(t,length);
        const double s=t*rate;
        return loop ? wrapTime(s,duration) : s;
    }
    int positionMs(double t) const {
        if (!(t>=0) || t>=2147483) return -1;
        const double s=sourcePosition(t);
        return s>=0 && s<2147483 ? static_cast<int>(s*1000) : -1;
    }
    PCM_source *Duplicate() override {
        auto *copy=input->Duplicate();
        return copy ? new PreviewSource(copy,dispose,level,rate,preserve,loop) : nullptr;
    }
    bool IsAvailable() override { return input->IsAvailable(); }
    void SetAvailable(bool b) override { input->SetAvailable(b); }
    const char *GetType() override { return "MARINE_PREVIEW"; }
    const char *GetFileName() override { return input->GetFileName(); }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return input->GetNumChannels(); }
    double GetSampleRate() override { return input->GetSampleRate(); }
    double GetLength() override { return length; }
    int PropertiesWindow(HWND) override { return 0; }
    void GetSamples(PCM_source_transfer_t *b) override {
        if (!b) return;
        b->samples_out=0;
        if (!b->samples || b->length<=0 || b->nch<=0 || b->samplerate<=0) return;
        const int want=b->length, nch=b->nch;
        const double sr=b->samplerate;
        const bool autoLevel=level.load(std::memory_order_relaxed);
        if (rate==1.0) {
            if (!loop) {
                input->GetSamples(b);
                guard.process(*b,autoLevel);
                return;
            }
            // Original speed with seamless looping: wrap at the source end.
            double t=wrapTime(b->time_s,duration);
            int done=0,passes=0;
            while (done<want && passes++<64) {
                const int got=readInput(t,want-done,b->samples+static_cast<size_t>(done)*nch,*b);
                if (got<=0) {
                    if (t>0) { t=0; continue; }
                    break;
                }
                done+=got;
                t+=got/sr;
                if (t>=duration-0.5/sr) t=0;
            }
            if (done<want) silence(b,done);
            b->samples_out=done;
            guard.process(*b,autoLevel);
            return;
        }
        if (!shifter || !(duration>0) || !(length>0)) { silence(b,0); return; }
        double outTime=b->time_s;
        if (loop) outTime=wrapTime(outTime,length);
        if (outTime<0 || outTime>=length-1e-9 || (!loop && outTime*rate>=duration-1e-9)) {
            silence(b,0);
            return;
        }
        if (sr!=formatRate || nch!=formatChannels) {
            shifter->set_srate(sr);
            shifter->set_nch(nch);
            formatRate=sr;
            formatChannels=nch;
            primed=false;
        }
        // While looping the feed already wraps the file, so the shifter keeps
        // running across the loop point whichever way the host advances
        // curpos; only the first block primes the stream. Non-loop playback
        // resets on a real seek so the output stays aligned to the timeline.
        bool seek=!primed;
        if (!seek && !loop) seek=std::fabs(outTime-expectOut)>1.5/sr;
        if (seek) {
            shifter->Reset();
            readTime=loop ? wrapTime(outTime*rate,duration) : outTime*rate;
            primed=true;
        }
        int produced=seek ? 0 : drainPitch(shifter,want,b->samples),iterations=0;
        while (produced<want && iterations++<64) {
            const int need=want-produced;
            int request=static_cast<int>(std::ceil(need*rate));
            if (request>16384) request=16384;
            if (request<16) request=16;
            ReaSample *buf=shifter->GetBuffer(request);
            if (!buf) break;
            int filled=0;
            bool eof=false;
            for (int pass=0;pass<32 && filled<request;++pass) {
                double t=readTime;
                if (t<0) t=0;
                if (t>=duration-0.5/sr) {
                    if (loop) { readTime=t=0; }
                    else { eof=true; break; }
                }
                int chunk=request-filled;
                if (loop) {
                    const int untilEnd=static_cast<int>(std::floor((duration-t)*sr+1e-6));
                    if (untilEnd<=0) { readTime=0; continue; }
                    if (chunk>untilEnd) chunk=untilEnd;
                }
                const int got=readInput(t,chunk,buf+static_cast<size_t>(filled)*nch,*b);
                if (got<=0) { eof=true; break; }
                filled+=got;
                readTime+=got/sr;
                if (got<chunk) {
                    if (loop && readTime>=duration-1.0/sr) readTime=0;
                    else { eof=true; break; }
                }
            }
            shifter->BufferDone(filled);
            if (eof && !loop) shifter->FlushSamples();
            const int remaining=want-produced;
            int got=drainPitch(shifter,remaining,b->samples+static_cast<size_t>(produced)*nch);
            produced+=got;
            if (eof && got==0) break;
            if (filled==0 && got==0) break;
        }
        if (produced<want) silence(b,produced);
        b->samples_out=produced;
        expectOut=outTime+produced/sr;
        if (loop) expectOut=wrapTime(expectOut,length);
        guard.process(*b,autoLevel);
    }
    void GetPeakInfo(PCM_source_peaktransfer_t *p) override { input->GetPeakInfo(p); }
    void SaveState(ProjectStateContext *) override {}
    int LoadState(const char *,ProjectStateContext *) override { return -1; }
    void Peaks_Clear(bool) override {}
    int PeaksBuild_Begin() override { return 0; }
    int PeaksBuild_Run() override { return 0; }
    void PeaksBuild_Finish() override {}
};
inline double previewGain(int db) {
    return db < -48 ? 0. : std::pow(10.,std::min(-12,db)*.05);
}
}
