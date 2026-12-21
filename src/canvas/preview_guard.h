#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include "preview_source_api.h"

namespace marine_preview {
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
class PreviewSource final : public PCM_source {
    PCM_source *input;
    void (*dispose)(PCM_source *);
    std::atomic<bool> &level;
    Guard guard;
public:
    PreviewSource(PCM_source *s,void (*d)(PCM_source *),std::atomic<bool> &a)
        : input(s),dispose(d),level(a) {}
    ~PreviewSource() override { dispose(input); }
    PCM_source *Duplicate() override {
        auto *copy=input->Duplicate();
        return copy ? new PreviewSource(copy,dispose,level) : nullptr;
    }
    bool IsAvailable() override { return input->IsAvailable(); }
    void SetAvailable(bool b) override { input->SetAvailable(b); }
    const char *GetType() override { return "MARINE_PREVIEW"; }
    const char *GetFileName() override { return input->GetFileName(); }
    bool SetFileName(const char *) override { return false; }
    int GetNumChannels() override { return input->GetNumChannels(); }
    double GetSampleRate() override { return input->GetSampleRate(); }
    double GetLength() override { return input->GetLength(); }
    int PropertiesWindow(HWND) override { return 0; }
    void GetSamples(PCM_source_transfer_t *b) override {
        input->GetSamples(b);
        guard.process(*b,level.load(std::memory_order_relaxed));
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
