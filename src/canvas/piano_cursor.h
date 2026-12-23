#pragma once
// Win64 piano roll. Keep REAPER in charge of the time-to-pixel mapping.
// The program still paints its original playhead beneath the compositor.
// Retain only the strip around a confirmed moving line, never the whole roll.
namespace piano_cursor {
constexpr UINT_PTR id=0x4d504332;
constexpr int band=160;
static HWND window=nullptr;
static void *ownerScript=nullptr;
static HMODULE pin=nullptr;
static FrameBuffer layer;
static Surface scan,clean,next,output;
static int head=-1,left=0,wide=0,top=0,bottom=0;
static uint32_t ink=0;
static double moved=0,speed=0,shown=0,painted=0,heartbeat=0,retry=0;
static bool busy=false;
static double blockUntil=0;

// The horizontal thumb is part of MIDIWindow's non-client area. It can
// own capture for a long time without actually changing the viewport.
struct HorizontalScroll {
    bool tracking=false;
    double until=0;
    bool active(double t) const {return tracking || t<until;}
    bool permits(HWND capture,HWND roll) const {
        return !capture || (tracking && capture==roll);
    }
    bool handle(UINT msg,WPARAM wp,LPARAM lp,double t){
        if(msg==WM_NCLBUTTONDOWN && wp==HTHSCROLL){
            tracking=true;
            return true;
        }
        if(msg==WM_HSCROLL && !lp){
            const int action=LOWORD(wp);
            if(action==SB_THUMBTRACK || action==SB_THUMBPOSITION ||
               (action==SB_ENDSCROLL && active(t))){
                tracking=action==SB_THUMBTRACK;
                // The last paint can follow capture release / SB_ENDSCROLL.
                until=t+.055;
                return true;
            }
        }
        // Button-up, capture release and SB_ENDSCROLL can all arrive for
        // one release. None of them should detach the strip in between.
        if(active(t) && (msg==WM_LBUTTONUP || msg==WM_NCLBUTTONUP ||
                         (msg==WM_CAPTURECHANGED && !lp))){
            tracking=false;
            until=t+.055;
            return true;
        }
        return false;
    }
};
static HorizontalScroll scroll;

static double now(){
    LARGE_INTEGER q,f;
    QueryPerformanceCounter(&q);QueryPerformanceFrequency(&f);
    return double(q.QuadPart)/double(f.QuadPart);
}
static void reset(){
    layer.finish();head=-1;speed=0;painted=0;
}
static LRESULT CALLBACK idProc(HWND,UINT,WPARAM,LPARAM,UINT_PTR,DWORD_PTR);
static void detach(){
    if(window){
        KillTimer(window,id);
        RemoveWindowSubclass(window,idProc,id);
    }
    reset();layer.clear();scan.clear();clean.clear();next.clear();output.clear();
    window=nullptr;scroll={};blockUntil=0;
}
static bool isClass(HWND h,const wchar_t *name){
    wchar_t buf[80]={};
    return h && GetClassNameW(h,buf,80) && !wcscmp(name,buf);
}
static HWND roll(HWND ed){
    if(!isClass(ed,L"REAPERmidieditorwnd"))return nullptr;
    HWND v=GetDlgItem(ed,1001);
    return isClass(v,L"MIDIWindow") && IsWindowVisible(v) && !IsIconic(GetAncestor(v,GA_ROOT))
        && GetWindowThreadProcessId(v,nullptr)==GetCurrentThreadId()?v:nullptr;
}
static BOOL CALLBACK find(HWND h,LPARAM param){
    HWND v=roll(h);
    if(v){
        auto p=reinterpret_cast<HWND*>(param);
        if(*p){*p=nullptr;return FALSE;}
        *p=v;
    }
    return TRUE;
}
static HWND active(){
    for(HWND h=GetFocus();h;h=GetParent(h)){
        if(HWND v=roll(h))return v;
        if(!(GetWindowLongW(h,GWL_STYLE)&WS_CHILD))break;
    }
    // Floating editors can keep playing with keyboard focus on the deck.
    HWND v=nullptr;
    EnumThreadWindows(GetCurrentThreadId(),find,(LPARAM)&v);
    return v;
}
static int locate(HDC dc,int w,int h,int &width,uint32_t &color){
    if(!scan.resize(w,2))return -1;
    for(int j=0;j<2;j++)
        if(!BitBlt(scan.dc,0,j,w,1,dc,0,h*(j+1)/3,SRCCOPY))return -1;
    GdiFlush();
    int at=-1;
    for(int x=0;x<w;x++){
        const auto c=scan.data[x]&0xffffff;
        if(c!=0xb59b63 && c!=0xa9512d && c!=0xf8ce22)continue;
        if((scan.data[x+w]&0xffffff)!=c)continue;
        if(at<0){at=x;color=c;width=1;}
        else if(x==at+width && color==c)++width;
        else return -1;
    }
    return width>8?-1:at;
}
// Reconstruct only the native line's pixels from the previous observation.
// Reject any changes adjacent to the line (zoom, scroll or an edit).
static bool advance(HDC dc,int w,int h,int x,int width,uint32_t color,double t,bool follow=false){
    const int dest=std::clamp(x-44,0,w-band);
    if(!next.resize(band,h) || !output.resize(band,h) ||
       !BitBlt(next.dc,0,0,band,h,dc,dest,0,SRCCOPY))return false;
    GdiFlush();
    const int gap=x-head;
    const double elapsed=t-moved;
    bool valid=head>=0 && wide==width && color==ink && clean.h==h &&
               gap>0 && gap<=68 && elapsed>.009 && elapsed<.115 &&
               x>=left && x+width<=left+band;
    if(follow){
        // A pan can move the playhead left, or change the notes under a
        // stationary line. Keep the just-painted pixels, including the line.
        // Never reconstruct using coordinates from the previous viewport.
        shown=x;speed=0;painted=0;
    }else if(valid){
        int first=h,last=-1;
        for(int j=0;j<h;j++){
            auto dst=next.data+j*band;
            auto src=clean.data+j*band;
            for(int k=0;k<width;k++){
                auto &p=dst[x-dest+k];
                if((p&0xffffff)!=color)continue;
                auto before=src[x-left+k];
                if((before&0xffffff)==color)return false;
                p=before;
                first=min(j,first);last=j;
            }
            // Offsets on both images refer to the same client pixel.
            for(int test:{x-3,x+width+3}){
                if(test>=head && test<head+wide)continue;
                if(test>=left && test<left+band && test>=dest && test<dest+band &&
                   ((src[test-left]^dst[test-dest])&0xffffff))return false;
            }
        }
        if(last-first<h/2)return false;
        top=first;bottom=last;
        double sample=gap/elapsed;
        if(!speed){shown=x;speed=sample;painted=t;}
        else speed=.68*speed+.32*sample;
    }else reset();
    std::swap(clean,next);
    head=x;ink=color;wide=width;left=dest;moved=t;
    return true;
}
static void publish(const Surface &frame,double t){
    if(!layer.strip(window,frame,left)){reset();retry=t+15;}
}
static void tick(bool repaint=false){
    const double t=now();
    RECT area{};
    HWND capture=GetCapture();
    if(!capture && t>=scroll.until)scroll.tracking=false;
    // A busy UI thread can delay Lua while the thumb owns capture. Allow
    // one extra heartbeat interval, but only present confirmed native pixels.
    const bool late=t-heartbeat>.16;
    if((late && (!scroll.tracking || t-heartbeat>.32)) || t<retry || t<blockUntil ||
       !IsWindowVisible(window) || IsIconic(GetAncestor(window,GA_ROOT)) ||
       !scroll.permits(capture,window) || !GetClientRect(window,&area) || area.right<band || area.right>8192 ||
       area.bottom<120 || area.bottom>4320){reset();return;}
    int width=0;uint32_t color=0;
    HDC dc=GetDC(window);
    if(!dc){reset();return;}
    int x=locate(dc,area.right,area.bottom,width,color);
    const bool same=x==head && width==wide && ink==color;
    const bool discontinuity=x<head || x-head>68 || t-moved<=.009 || (!speed && x-head<width);
    const bool follow=repaint || late || (scroll.active(t) &&
        (head<0 || t-moved>.105 || (!same && (t<scroll.until || discontinuity))));
    bool ok=x<0 || (!follow && same) ||
            advance(dc,area.right,area.bottom,x,width,color,t,follow);
    ReleaseDC(window,dc);
    if(!ok || t-moved>.105 || (x<0 && (repaint || late || t-moved>.066))){reset();return;}
    if(follow && x>=0){publish(clean,t);return;}
    if(!speed || !painted)return;
    // Follow the measured travel rate between adjacent host updates. Limit
    // projection to one refresh, and never extrapolate through a loop/seek.
    double target=head+speed*min(.044,t-moved);
    double drift=max(0.,target-shown);
    double nextX=shown+min(drift,.7*speed*(t-painted)+.3*drift);
    shown=max(shown,std::clamp(nextX,double(head)-8.,head+min(45.,.044*speed)));
    painted=t;
    int column=int(shown+.5)-left;
    if(column<0 || column+wide>band || clean.h!=area.bottom){reset();return;}
    std::copy_n(clean.data,band*clean.h,output.data);
    for(int j=top;j<=bottom;j++)
        std::fill_n(output.data+j*band+column,wide,ink);
    publish(output,t);
}
static LRESULT CALLBACK idProc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp,UINT_PTR,DWORD_PTR){
    if(msg==WM_NCDESTROY){detach();return DefSubclassProc(hwnd,msg,wp,lp);}
    if(msg==WM_TIMER && wp==id){
        if(!busy){busy=true;tick();busy=false;}
        return 0;
    }
    if(!busy){
        if(msg==WM_PAINT && scroll.active(now())){
            // Keep the last complete strip over the host's erase/draw pair.
            // Replace it after the native paint, even when x did not change.
            LRESULT result=DefSubclassProc(hwnd,msg,wp,lp);
            if(window==hwnd && !busy){
                busy=true;tick(true);busy=false;
            }
            return result;
        }
        if(msg==WM_PAINT || msg==WM_SIZE || msg==WM_SHOWWINDOW || msg==WM_CANCELMODE){
            scroll={};reset();
        }else if(msg==WM_HSCROLL || msg==WM_VSCROLL || msg==WM_KEYDOWN ||
                 msg==WM_CAPTURECHANGED || msg==WM_NCLBUTTONDOWN || msg==WM_NCLBUTTONUP ||
                 (msg>=WM_LBUTTONDOWN && msg<=WM_MOUSELAST)){
            const double t=now();
            if(scroll.handle(msg,wp,lp,t))blockUntil=0;
            else{
                scroll={};reset();blockUntil=t+.12;
            }
        }
    }
    return DefSubclassProc(hwnd,msg,wp,lp);
}
}

ENTRY(PianoPlay){
    namespace p=piano_cursor;
    if(p::busy || (p::ownerScript && p::ownerScript!=L))return 0;
    p::heartbeat=p::now();
    HWND h=p::active();
    if(h==p::window)return 0;
    p::detach();
    if(!h)return 0;
    if(!p::pin && !GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,(LPCWSTR)&p::idProc,&p::pin))return 0;
    p::ownerScript=L;
    if(!SetWindowSubclass(h,p::idProc,p::id,0))return 0;
    p::window=h;
    if(!SetTimer(h,p::id,12,nullptr))p::detach();
    return 0;
}
ENTRY(PianoStop){
    namespace p=piano_cursor;
    if(p::ownerScript==L && !p::busy){
        p::detach();p::ownerScript=nullptr;
        if(p::pin){auto module=p::pin;p::pin=nullptr;FreeLibrary(module);}
    }
    return 0;
}
