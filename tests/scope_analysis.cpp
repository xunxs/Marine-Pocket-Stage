// Compile as C++17. Deterministic stereo signals, no host, disk or devices.
#include "../src/canvas/scope_screen.h"
#include <cassert>
#include <chrono>
#include <iostream>
using namespace marine_scope;
constexpr double tau=6.283185307179586;
template<class Make> Trace tone(int rate,Make sample) {
    std::vector<Pair> buf;
    for (int i=0;i<rate/10;++i) buf.push_back(sample(tau*i/rate));
    Trace tr;
    tr.window(buf,rate,Analysis::length(rate));
    return tr;
}
static Trace chord(int rate) {
    return tone(rate,[](double t){
        float low=.35f*float(sin(80*t)),mid=.28f*float(sin(710*t)),high=.21f*float(sin(4200*t));
        return Pair{low+mid+high,-low+mid+.21f*float(cos(4200*t))};
    });
}

int main() {
    Analysis a;
    for (int rate:{44100,48000,96000,192000,384000}) {
        for (int f:{55,440,880}) {
            auto mono=tone(rate,[=](double t){
                float v=float(.5*sin(f*t)+.12);
                return Pair{v,v};
            });
            a.compute(mono,View::FFT,false);
            float amp=a.amplitude[std::lround(f/a.step)].l;
            assert(std::abs(a.peakHz-f)<.34 && amp>.42 && amp<.51);
            assert(pitch(a.peakHz)==(f==55?"A1":f==440?"A4":"A5"));
            a.compute(mono,View::FFT,true);
            for (auto p:a.amplitude) assert(p.r<1e-6);
            a.compute(mono,View::Vector,false);
            int id=f<200?0:1;
            assert(a.bands[id].valid && a.bands[id].corr>.999 && !a.bands[2].valid);
            for (auto& v:mono.data) v.r=-v.l;
            a.compute(mono,View::FFT,true);
            for (auto p:a.amplitude) assert(p.l<1e-6);
            assert(std::abs(a.peakHz-f)<.34);
            a.compute(mono,View::Vector,false);
            assert(a.bands[id].valid && a.bands[id].corr<-.999);
        }
        a.compute(chord(rate),View::Vector,false);
        for (auto& b:a.bands) assert(b.valid);
        assert(a.bands[0].corr<-.99 && a.bands[1].corr>.99 && std::abs(a.bands[2].corr)<.01);
    }
    assert(pitch(277.18)=="C#4");
    auto silence=tone(48000,[](double){return Pair{};});
    a.compute(silence,View::FFT,false);
    assert(!a.peakHz);
    auto left=tone(48000,[](double t){return Pair{float(.1*sin(333*t)),0};});
    a.compute(left,View::Vector,false);
    for (auto& b:a.bands) assert(!b.valid);
    auto tr=chord(48000);
    Screen screen;
    for (auto box:{Box{0,0,424,170,30},place(0,0,1450,700,1.5),place(0,0,3000,1000,3)}) {
        for (auto view:{View::FFT,View::Vector}) {
            a.compute(tr,view,false);
            for (bool dark:{false,true}) for (int scale:{1,2,4}) {
                auto draw=[&](bool stop) { screen.render(box,dark,tr,20,0,true,"TR 12 PRE-FX","",scale,stop,view,&a); };
                draw(false);
                auto frame=screen.pixels;
                for (auto p:frame) for (int bit:{0,8,16}) assert(((p>>bit)&255)<=(p>>24));
                draw(true);
                assert(screen.pixels!=frame);
                assert(std::equal(frame.begin()+21*box.scale()*box.w,frame.end(),screen.pixels.begin()+21*box.scale()*box.w));
                screen.render(box,dark,{},20,0,false,"OUT 1/2","NO SIGNAL",scale,false,view,&a);
                assert(screen.pixels!=frame);
            }
        }
    }
    for (auto view:{View::FFT,View::Vector}) {
        auto box=place(0,0,1450,700,1.5);
        auto start=std::chrono::steady_clock::now();
        for (int i=0;i<180;++i) {
            a.compute(tr,view,false);
            screen.render(box,true,tr,20,0,false,"OUT 1/2","",1,false,view,&a);
        }
        std::cout<<(view==View::FFT?"FFT":"VEC")<<" 48k analysis + "<<box.w<<"x"<<box.h<<" raster: "
                 <<std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-start).count()/180<<" us/frame\n";
    }
    std::cout<<"OK: peaks, matrix, band correlation, silence, projection, HOLD and day/night\n";
}
