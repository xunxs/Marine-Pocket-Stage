// Offline tests. This executable does not use any device or REAPER instance.
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#endif
#include "../src/canvas/preview_guard.h"
#include <cassert>
#include <cstdio>
#include <limits>
using namespace marine_preview;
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
}