// g++ -std=c++17 -O2 -static tests/wheel_motion.cpp -o build/wheel_motion.exe
#include "../src/canvas/wheel_motion.h"
#include <cassert>
#include <cstdio>
using namespace marine_wheel;

int main() {
    assert(classify(0,990)==Kind::ZoomX && classify(0,979)==Kind::ZoomX);
    assert(classify(0,988)==Kind::ScrollX && classify(0,978)==Kind::ScrollY);
    assert(classify(32060,40431)==Kind::ZoomX && classify(32060,40660)==Kind::ScrollX);
    for (int cmd:{1000,1001,40044,40431,40432,40430,40661,40663}) {
        assert(classify(0,cmd)==Kind::Pass);
        if (cmd!=40431) assert(classify(32060,cmd)==Kind::Pass);
    }
    assert(classify(32061,40431)==Kind::Pass);
    assert(classify(32060,990)==Kind::Pass);
    Motion m;
    assert(!m.feed(Mode::Native,15,0) && !m.tick(20));
    for (auto mode:{Mode::Precise,Mode::Flow}) {
        for (int cadence:{8,14,16,22,32,80,180}) {
            for (int value=-63;value<=63;++value) {
                m.reset();
                int sum=m.feed(mode,value,0);
                assert(value==0 || sum*value>0);
                for (int t=cadence;t<370;t+=cadence) {
                    int step=m.tick(t);
                    assert(step*value>=0 && std::abs(step)<=63);
                    sum+=step;
                    assert(std::abs(sum)<=std::abs(value));
                }
                assert(sum==value && !m.pending());
            }
        }
        m.reset();
        int sum=m.feed(mode,15,0);
        assert(sum==(mode==Mode::Precise?6:3));
        assert(!m.feed(mode,15,4));
        int frame=m.tick(16);
        assert(frame>0);
        assert(sum+frame+m.tick(180)==30);
        m.feed(mode,-15,200);
        assert(m.feed(mode,15,204)>0);
        assert(m.tick(220)>0);
        m.reset();
        assert(!m.pending());
        m.feed(mode,15,0);
        assert(!m.tick(300) && !m.pending());
        m.feed(mode,-15,500);
        for (int i=1;i<250;++i) m.feed(mode,-15,500+i*.04);
        assert(m.pending()==-180);
        for (int t=516;t<=700;t+=16) {
            int n=m.tick(t);
            assert(n<=0 && n>=-63);
        }
        assert(!m.pending());
    }
    m.painted(10);
    assert(m.interval()==32);
    m.painted(1);m.painted(1);
    assert(m.interval()==22);
    m.painted(1);
    assert(m.interval()==14);
    puts("PASS wheel activation, discrete actions, time, travel, reversal, burst and stalls");
}
