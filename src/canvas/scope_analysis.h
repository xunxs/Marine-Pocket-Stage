#pragma once
#include "scope_signal.h"
#include <complex>
#include <string>

namespace marine_scope {
enum class View { Scope, FFT, Vector };

inline std::string pitch(double hz) {
    if (hz<20) return "--";
    static constexpr const char *names[]={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};
    int note=int(std::lround(69+12*std::log2(hz/440.)));
    return names[note%12]+std::to_string(note/12-1);
}

// Main thread only. One packed complex transform recovers both real spectra.
// ~85-93 ms at normal device rates gives the bass more than one cycle.
class Analysis {
    using Z=std::complex<double>;
    std::vector<Z> data,roots;
    std::vector<double> hann;
    std::vector<int> reverse;
    void prepare(int n,int count) {
        constexpr double tau=6.283185307179586;
        if (int(data.size())!=n) {
            data.resize(n); roots.resize(n/2); reverse.resize(n);
            for (int i=0;i<n/2;++i) roots[i]=std::polar(1.,-tau*i/n);
            for (int i=0;i<n;++i) reverse[i]=(reverse[i/2]>>1)+(i%2)*(n/2);
        }
        if (int(hann.size())!=count) {
            hann.resize(count);
            for (int i=0;i<count;++i) hann[i]=(.5-.5*std::cos(tau*i/count))*(4./count);
        }
    }
public:
    struct Band {
        double ll=0,rr=0,lr=0,corr=0;
        bool valid=false;
    };
    Band bands[3]{};
    std::vector<Pair> amplitude;
    double step=0,peakHz=0;
    static int length(int rate) {
        int n=512;
        while (n<=rate/20) n*=2;
        return n;
    }
    void compute(const Trace& tr,View view,bool ms) {
        peakHz=0;
        for (auto& b:bands) b={};
        amplitude.clear();
        const int n=length(tr.hz), count=std::min(n,int(tr.data.size()));
        if (view==View::Scope || count<64 || !tr.hz) return;
        prepare(n,count);
        step=double(tr.hz)/n;
        const Pair* src=tr.data.data()+tr.data.size()-count;
        Z dc{};
        for (int i=0;i<count;++i) dc+=Z(src[i].l,src[i].r);
        dc/=double(count);
        for (int i=0;i<count;++i) data[reverse[i]]=(Z(src[i].l,src[i].r)-dc)*hann[i];
        for (int i=count;i<n;++i) data[reverse[i]]={};
        for (int half=1;half<n;half*=2) {
            for (int i=0;i<n;i+=2*half) for (int j=0;j<half;++j) {
                Z even=data[i+j],odd=data[i+j+half]*roots[j*(n/(2*half))];
                data[i+j]=even+odd; data[i+j+half]=even-odd;
            }
        }
        int end=std::min(n/2-1,int(20000/step));
        if (view==View::FFT) amplitude.resize(end+1);
        double greatest=0,total=0;
        int peak=0;
        for (int k=1;k<=end;++k) {
            Z z=data[k],mirror=std::conj(data[n-k]);
            Z l=(z+mirror)*.5,r=(z-mirror)*Z(0,-.5);
            double f=k*step,ll=std::norm(l),rr=std::norm(r);
            if (view==View::Vector) {
                if (f<20) continue;
                auto& b=bands[f<200?0:f<2000?1:2];
                b.ll+=ll; b.rr+=rr; b.lr+=std::real(l*std::conj(r));
                total+=ll+rr;
            } else {
                amplitude[k]=ms?Pair{float(std::abs(l+r)*.5),float(std::abs(l-r)*.5)}
                               :Pair{float(std::sqrt(ll)),float(std::sqrt(rr))};
                // Peak is independent of the display tilt and matrix.
                if (f>=20 && ll+rr>greatest) { greatest=ll+rr; peak=k; }
            }
        }
        if (view==View::Vector) {
            for (auto& b:bands) {
                // Suppress numerical noise, window leakage and one-sided bands.
                b.valid=tr.stereo && std::min(b.ll,b.rr)>std::max(1e-10,total*1e-6);
                if (b.valid) b.corr=std::clamp(b.lr/std::sqrt(b.ll*b.rr),-1.,1.);
            }
        } else if (peak && greatest>1e-10 && count>=tr.hz/25) {
            auto power=[&](int k){return std::norm(data[k])+std::norm(data[n-k]);};
            double left=power(peak-1),center=power(peak),right=power(peak+1);
            if (left>center || right>center) return;
            double a=std::log(std::max(1e-24,left)/center),b=std::log(std::max(1e-24,right)/center);
            double offset=a+b < -1e-9 ? .5*(a-b)/(a+b) : 0;
            double hz=(peak+offset)*step;
            if (hz>=20 && hz<=20000) peakHz=hz;
        }
    }
};
}
