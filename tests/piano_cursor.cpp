// Win64 native cursor recovery, without opening a REAPER project.
#include "../src/canvas/arrange_canvas.cpp"
#include <cassert>
#include <cstdio>

namespace pc=piano_cursor;

static void thumbGesture(){
    pc::HorizontalScroll gesture;
    HWND roll=reinterpret_cast<HWND>(1),other=reinterpret_cast<HWND>(2);
    assert(!gesture.permits(roll,roll));
    assert(!gesture.handle(WM_NCLBUTTONDOWN,HTVSCROLL,0,1));
    assert(!gesture.handle(WM_HSCROLL,SB_THUMBTRACK,2,1));
    assert(!gesture.handle(WM_LBUTTONDOWN,0,0,1));
    assert(gesture.handle(WM_NCLBUTTONDOWN,HTHSCROLL,0,1));
    assert(gesture.active(3) && gesture.permits(roll,roll));
    assert(!gesture.permits(other,roll));
    assert(gesture.handle(WM_HSCROLL,MAKEWPARAM(SB_THUMBTRACK,165),0,3));
    assert(gesture.handle(WM_HSCROLL,MAKEWPARAM(SB_THUMBTRACK,49),0,3.02));
    assert(gesture.active(4));
    assert(gesture.handle(WM_LBUTTONUP,0,0,4));
    assert(gesture.handle(WM_CAPTURECHANGED,0,0,4.001));
    assert(gesture.handle(WM_HSCROLL,SB_THUMBPOSITION,0,4.002));
    assert(gesture.handle(WM_HSCROLL,SB_ENDSCROLL,0,4.003));
    assert(gesture.active(4.01) && !gesture.active(4.1));
    assert(!gesture.permits(roll,roll));
    assert(gesture.handle(WM_HSCROLL,SB_THUMBTRACK,0,5));
    assert(!gesture.handle(WM_CAPTURECHANGED,0,2,5.1));
}

int main(){
    thumbGesture();
    constexpr int w=720,h=390;
    Surface native;
    assert(native.resize(w,h));
    auto base=[](int x,int y){return uint32_t(0x181f37+(y%12)*256+x%79);};
    for(uint32_t c:{0xf8ce22u,0xb59b63u,0xa9512du}){
        for(int width:{1,2,4}){
            pc::reset();
            double t=1;
            for(int x:{3,13,26,39,59,66,4,23,600,620,632,655,685,710}){
                GdiFlush();
                for(int y=0;y<h;++y)
                    for(int i=0;i<w;++i)
                        native.data[y*w+i]=(i>=x && i<x+width)?c:base(i,y);
                int size=0;uint32_t color=0;
                assert(pc::locate(native.dc,w,h,size,color)==x);
                assert(size==width && color==c);
                const int dx=x-pc::head;
                bool jump=pc::head<0 || dx<=0 || dx>68;
                assert(pc::advance(native.dc,w,h,x,width,c,t));
                assert(jump==(pc::speed==0));
                t+=.047;
                if(jump)continue;
                for(int y=0;y<h;++y)
                    for(int i=0;i<pc::band;++i)
                        assert((pc::clean.data[y*pc::band+i]&0xffffff)==base(pc::left+i,y));
            }
        }
    }
    // The thumb can shift the grid under the same x, pan backwards or jump
    // more than a strip. The submitted pixels must be from this frame.
    int shift=0;
    double stamp=3;
    for(int x:{330,330,317,95,550,570,590}){
        const bool pan=x<=550;
        if(pan)shift+=7;
        for(int y=0;y<h;y++)
            for(int i=0;i<w;i++)
                native.data[y*w+i]=(i>=x && i<x+2)?0xa9512d:base(i+shift,y);
        stamp+=.04;
        assert(pc::advance(native.dc,w,h,x,2,0xa9512d,stamp,pan));
        assert(pan==(pc::speed==0));
        if(pan)assert(pc::shown==x);
        for(int y=0;y<h;y++)
            for(int i=0;i<pc::band;i++)
                assert(pc::clean.data[y*pc::band+i]==(pan?native.data[y*w+pc::left+i]:base(pc::left+i+shift,y)));
    }
    // Additional same-coloured columns make the cursor ambiguous.
    for(int y=0;y<h;++y)native.data[w*y+2]=0xa9512d;
    int size=0;uint32_t color=0;
    assert(pc::locate(native.dc,w,h,size,color)<0);
    pc::detach();
    native.clear();
    puts("PASS native playhead, horizontal thumb hold/pan/release, background, loop/seek and ambiguous input");
}
