#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace marine_scope {
struct Pair { float l,r; };
inline float clean(double v) {
    return std::isfinite(v) ? (float)std::clamp(v,-1e6,1e6) : 0;
}

// One writer, one reader. Store one stereo pair per atomic slot, so even
// a GUI stall cannot race a wrapping write. Never wait in the audio callback.
class Monitor {
    static constexpr unsigned capacity=65536;
    static_assert(sizeof(Pair)==8 && std::atomic<uint64_t>::is_always_lock_free);
    std::atomic<uint64_t> slots[capacity]{}, published{0};
    std::atomic<unsigned> rate{0}, revision{0};
    uint64_t cursor=0;
public:
    uint64_t head() const { return published.load(std::memory_order_acquire); }
    void push(const double *l,const double *r,int n,unsigned hz) noexcept {
        if (!l || n<1 || hz<8000 || hz>384000) return;
        if (!r) r=l;
        revision.fetch_add(1,std::memory_order_acq_rel);
        if (hz!=rate.load(std::memory_order_relaxed)) {
            rate.store(hz,std::memory_order_relaxed);
            cursor=0;
        }
        for (int i=std::max(0,n-(int)capacity);i<n;++i) {
            Pair p{clean(l[i]),clean(r[i])};
            uint64_t bits;
            std::memcpy(&bits,&p,8);
            slots[cursor++ % capacity].store(bits,std::memory_order_relaxed);
        }
        published.store(cursor,std::memory_order_release);
        revision.fetch_add(1,std::memory_order_release);
    }
    // Only after the host has unregistered the callback.
    void reset() { cursor=0; published.store(0); rate.store(0); }
    bool pull(std::vector<Pair>& dst,int& hz,uint64_t& seen) const {
        unsigned before=revision.load(std::memory_order_acquire);
        uint64_t end=head();
        int sr=(int)rate.load(std::memory_order_relaxed);
        if ((before&1) || !end || (end==seen && sr==hz)) return false;
        size_t n=(size_t)std::min<uint64_t>(end,sr/10);
        dst.resize(n);
        for (size_t i=0;i<n;++i) {
            auto bits=slots[(end-n+i)%capacity].load(std::memory_order_relaxed);
            std::memcpy(&dst[i],&bits,8);
        }
        std::atomic_thread_fence(std::memory_order_acquire);
        if (before!=revision.load(std::memory_order_relaxed)) return false;
        hz=sr; seen=end;
        return true;
    }
};

struct Trace {
    std::vector<Pair> data;
    int hz=0, trigger=0;
    double peak=0,rms=0,corr=0;
    bool stereo=false;
    void clear() { data.clear(); peak=rms=corr=0; trigger=0; stereo=false; }
    // A fixed timebase, independent of frame rate and display width.
    // Use a little hysteresis and leave 10% of the view before the crossing.
    void capture(const std::vector<Pair>& src,int rate,int ms,int channel) {
        clear();
        hz=rate;
        int n=std::max(2,(int)std::lround(hz*ms*.001)+1);
        int last=(int)src.size()-n;
        if (last<0) return;
        int first=std::max(0,last-hz/25), start=last, lead=n/10;
        float l=0,r=0;
        for (int i=first;i<(int)src.size();++i) {
            l=std::max(l,std::abs(src[i].l));
            r=std::max(r,std::abs(src[i].r));
        }
        bool right=channel==2 || (!channel && l<r*.1f);
        float gate=std::max(.00001f,(right?r:l)*.08f);
        bool armed=false;
        float prev=0,best=0;
        for (int i=first;i<=last+lead;++i) {
            float y=right?src[i].r:src[i].l;
            if (y < -gate) armed=true;
            if (armed && prev<0 && y>=0 && i>=first+lead) {
                // Harmonics can cross zero several times per period. Prefer
                // the strongest edge, taking the newest comparable crossing.
                float slope=y-prev;
                if (slope>=best*.90f) {
                    start=i-lead;
                    trigger=right?2:1;
                    best=std::max(best,slope);
                }
                armed=false;
            }
            prev=y;
        }
        data.assign(src.begin()+start,src.begin()+start+n);
        measure(channel);
    }
    void window(const std::vector<Pair>& src,int rate,int length) {
        clear(); hz=rate;
        if (src.size()<2) return;
        data.assign(src.end()-std::min(src.size(),size_t(length)),src.end());
        measure(0);
    }
private:
    void measure(int channel) {
        const int n=int(data.size());
        double ll=0,rr=0,lr=0;
        for (auto p:data) {
            double a=p.l,b=p.r;
            ll+=a*a; rr+=b*b; lr+=a*b;
            peak=std::max(peak,channel==1?std::abs(a):channel==2?std::abs(b):std::max(std::abs(a),std::abs(b)));
        }
        rms=std::sqrt((channel==1?ll:channel==2?rr:(ll+rr)*.5)/n);
        stereo=std::min(ll,rr)>1e-12*n;
        if (stereo) corr=std::clamp(lr/std::sqrt(ll*rr),-1.,1.);
    }
};
}
