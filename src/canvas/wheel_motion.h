#pragma once
#include <algorithm>
#include <cmath>

// MARINE wheel response in REAPER relative-action units. Time is monotonic ms.
// One bounded remainder per gesture, no queue of delayed wheel messages.
namespace marine_wheel {
enum class Mode { Native, Precise, Flow };
enum class Kind { Pass, ScrollX, ScrollY, ZoomX };
// REAPER rounds vertical zoom to whole heights, and piano roll scrolling
// to whole notes. Splitting those commands would multiply their travel.
inline Kind classify(int section,int action) {
    if (section==0) switch (action) {
        case 988: case 977: return Kind::ScrollX;
        case 989: case 978: return Kind::ScrollY;
        case 990: case 979: return Kind::ZoomX;
    }
    if (section==32060) switch (action) {
        case 40433: case 40660: return Kind::ScrollX;
        case 40431: case 40662: return Kind::ZoomX;
    }
    return Kind::Pass;
}

struct Motion {
    double start=0, end=0, last=0, cost=0;
    int total=0, sent=0, initial=0;
    int pending() const { return total-sent; }
    void reset() { *this=Motion{}; }
    // Elapsed time drives the curve. Under load, spend fewer frames, never
    // extend the tail or replay a backlog of missed ticks.
    int interval() const { return cost>=7?32:cost>=4?22:14; }
    void painted(double ms) { cost=std::max(cost*.7,ms); }
    int feed(Mode mode,int value,double now) {
        if (mode==Mode::Native || value==0) return 0;
        int remaining=pending();
        bool merge=remaining && (remaining>0)==(value>0) && now-last<=220;
        if (!merge) reset(); // brake before reversing, even between ticks
        total=std::clamp(pending()+value,-180,180);
        initial=sent=0;
        start=merge?last:now;
        end=start+(mode==Mode::Precise?72.:144.);
        if (merge) return 0; // combine dense messages into one host update
        last=now;
        int first=std::max(1,int(std::round(std::abs(value)*(mode==Mode::Precise?.4:.2))));
        initial=sent=value<0?-first:first;
        return sent;
    }
    int tick(double now) {
        if (!pending()) return 0;
        if (now-last>220) { reset(); return 0; } // host was blocked
        // Never restart the ease from zero velocity on fast continuous input.
        double t=std::clamp((now-start)/(end-start),0.,1.);
        int target=initial+(int)std::round((total-initial)*(1.-(1.-t)*(1.-t)));
        int amount=target-sent;
        amount=std::clamp(amount,std::min(pending(),0),std::max(pending(),0));
        amount=std::clamp(amount,-63,63);
        sent+=amount;
        last=now;
        return amount;
    }
};
}
