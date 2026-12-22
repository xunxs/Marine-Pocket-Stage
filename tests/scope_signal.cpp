// C++17. No host, device or filesystem required.
#include "../src/canvas/scope_screen.h"
#include <cassert>
#include <iostream>
#include <limits>
using namespace marine_scope;

int main() {
    static Monitor monitor;
    std::vector<Pair> buf;
    int hz=0;
    uint64_t seen=0;
    Trace tr;
    assert(!monitor.pull(buf,hz,seen));
    // Wrap the ring and change device rate. Never stitch the old rate into a new trace.
    std::vector<double> l(72000),r(72000);
    for (int i=0;i<72000;++i) { l[i]=.5*sin(6.283185307179586*i/480); r[i]=-l[i]; }
    monitor.push(l.data(),r.data(),72000,48000);
    assert(monitor.pull(buf,hz,seen) && hz==48000 && buf.size()==4800);
    assert(!monitor.pull(buf,hz,seen));
    tr.capture(buf,hz,20,0);
    assert(tr.trigger==1 && tr.data.size()==961);
    assert(tr.data[95].l<0 && tr.data[96].l>=0);
    assert(std::abs(tr.rms-.353553)<.001 && db(tr.peak)=="-6.0");
    assert(tr.stereo && std::abs(tr.corr+1)<.00001);
    tr.capture(buf,hz,10,2);
    assert(tr.trigger==2);
    monitor.push(l.data(),nullptr,25,96000);
    assert(monitor.pull(buf,hz,seen) && hz==96000 && buf.size()==25 && buf.back().l==buf.back().r);
    tr.capture(buf,hz,5,0);
    assert(tr.data.empty() && tr.peak==0);
    monitor.reset();
    assert(!monitor.pull(buf,hz,seen));
    // Steep primary edge plus a second small crossing on each falling edge.
    for (int start=0;start<480;start+=17) {
        for (int i=0;i<4800;++i) {
            double t=6.283185307179586*(i+start)/480;
            l[i]=.68*sin(t)+.17*sin(2*t-.1)+.14*sin(4*t+.1);
        }
        monitor.push(l.data(),nullptr,4800,48000);
        assert(monitor.pull(buf,hz,seen));
        for (int ms:{5,10,20,50}) {
            tr.capture(buf,hz,ms,0);
            assert(tr.trigger==1 && tr.corr>.999);
            assert(tr.data[ms*48/10+1].l>.01);
        }
    }
    assert(clean(std::numeric_limits<double>::quiet_NaN())==0);
    buf.assign(4800,{0,0});
    buf.back().l=1.21f;
    tr.capture(buf,48000,50,0);
    assert(tr.peak>1.2 && !tr.stereo && !tr.trigger);
    auto big=place(375,183,3460,736,1.5,4,3832,69);
    assert(big.fits() && big.y+big.h>919 && big.x+big.w/2==2576);
    auto small=place(375,183,940,442,1.5,4,1312,69);
    assert(small.fits() && small.y+small.h<=625-27);
    assert(!place(0,0,320,190,2).fits());
    Screen screen;
    for (auto b:{big,small,place(0,0,490,230,2)}) {
        assert(b.fits());
        for (int zoom:{1,2,4}) {
            screen.render(b,true,tr,50,0,false,"OUT 1/2","",zoom);
            assert((int)screen.pixels.size()==b.w*b.h);
            int s=b.scale();
            int marker=(26*s)*b.w+b.w-12*s;
            assert(screen.pixels[marker]==(0xff000000u|rose));
            for (auto px:screen.pixels)
                for (int bit:{0,8,16}) assert(((px>>bit)&255)<=(px>>24));
            // Zoom past the top of the graticule without a false full-scale alert.
            auto quiet=tr;
            quiet.data.back().l=.7f;quiet.peak=.7;
            screen.render(b,true,quiet,50,0,true,"OUT 1/2","",zoom);
            assert(screen.pixels[marker]!=(0xff000000u|rose));
            auto held=screen.pixels;
            screen.render(b,true,quiet,50,0,true,"OUT 1/2","",zoom,true);
            assert(screen.pixels!=held);
            assert(std::equal(held.begin()+21*s*b.w,held.end(),screen.pixels.begin()+21*s*b.w));
            screen.render(b,false,{},50,0,false,"OUT 1/2","WAITING FOR OUTPUT");
        }
    }
    std::cout<<"OK ring, rate switch, trigger, RMS, correlation, clip markers, layout and alpha\n";
}
