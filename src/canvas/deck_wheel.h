#pragma once
#ifdef _WIN32
#include "wheel_motion.h"
#include <chrono>

// Windows only. Adapted action section prefix from the public REAPER SDK.
// See preview_source_api.h for the SDK notice. All state lives on REAPER's UI thread.
namespace marine_wheel {
struct Section {
    int id;
    const char *name;
    void *actions;
    int count;
    const void *defaults;
    int ndefaults;
    bool (*onAction)(int,int,int,int,HWND);
};
static int (*reg)(const char *,void *);
static HWND (*mainHwnd)();
static void *(*current)(int,char *,int);
static void *(*takeOf)(HWND);
static int (*named)(const char *);
static int (*mainAction)(int,int,int,int,HWND,void *);
static void (*arrange)(void *,bool,int,int,double *,double *);
static Mode mode=Mode::Native;
static DWORD uiThread=0;
static HHOOK observer=nullptr;
static HWND clockWindow=nullptr;
static WNDPROC previous=nullptr;
static int period=0;
static bool replay=false;
static double now() {
    using namespace std::chrono;
    return duration<double,std::milli>(steady_clock::now().time_since_epoch()).count();
}
struct Input {
    HWND view=nullptr;
    POINT pt{};
    DWORD stamp=0;
};
static Input input;
struct Gesture {
    Motion motion;
    HWND owner=nullptr, view=nullptr;
    void *project=nullptr,*take=nullptr;
    Section *section=nullptr;
    int command=0;
    bool zoom=false;
    double anchor=0, fraction=0, span=0;
};
static Gesture g;
static void cancel() {
    if (period) KillTimer(clockWindow,1);
    period=0;
    g={};
}
static bool active(HWND owner) {
    HWND front=GetForegroundWindow();
    return front && (front==owner || front==GetAncestor(owner,GA_ROOT)) &&
        IsWindowVisible(owner) && !IsIconic(front) && !GetCapture();
}
static bool sameTarget() {
    return g.owner && active(g.owner) && IsWindowVisible(g.view) &&
        current(-1,nullptr,0)==g.project &&
        (!g.take || takeOf(g.owner)==g.take);
}
static bool arm() {
    int next=g.motion.interval();
    if (period==next) return true;
    if (!SetTimer(clockWindow,1,next,nullptr)) { cancel(); return false; }
    period=next;
    return true;
}
static void send(int amount) {
    if (!amount) return;
    double before=now();
    replay=true;
    if (g.zoom) {
        // Apply the whole time range in one call, anchored to the wheel event,
        // not the cursor's position several frames later. REAPER 7 horizontal
        // zoom is about 1.408 per standard 15-unit detent.
        double length=g.span*std::pow(1.40755,(g.command==979?amount:-amount)/15.);
        double from=g.anchor-g.fraction*length, to=from+length;
        if (std::isfinite(from) && std::isfinite(to) && to>from) {
            g.span=length;
            arrange(g.project,true,0,0,&from,&to);
        }
    } else {
        int value=amount<0?128+amount:amount;
        if (!g.take) mainAction(g.command,value,-1,1,g.owner,g.project);
        else g.section->onAction(g.command,value,-1,1,g.owner);
    }
    replay=false;
    if (!g.motion.pending()) cancel();
    else { g.motion.painted(now()-before); arm(); }
}
static LRESULT CALLBACK clockProc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp) {
    if (msg==WM_TIMER && wp==1) {
        if (replay) return 0;
        if (!sameTarget()) { cancel(); return 0; }
        int amount=g.motion.tick(now());
        if (amount) send(amount);
        else if (!g.motion.pending()) cancel();
        return 0;
    }
    return CallWindowProcW(previous,hwnd,msg,wp,lp);
}

// Observe only the host UI thread while opted in. Never eat, modify or
// synthesize input. Require a matching wheel event before handling an action
// so MIDI controllers, shortcuts and parameter wheels keep their semantics.
static LRESULT CALLBACK observe(int code,WPARAM wp,LPARAM lp) {
    // REAPER also drains input with PM_QS_* flags during redraws.
    if (code==HC_ACTION && (wp&PM_REMOVE) && lp && !replay) {
        auto *m=reinterpret_cast<const MSG *>(lp);
        input={};
        switch (m->message) {
        case WM_MOUSEWHEEL: case WM_MOUSEHWHEEL: {
            POINT pt{(short)LOWORD(m->lParam),(short)HIWORD(m->lParam)};
            HWND view=WindowFromPoint(pt);
            if (view && GetWindowThreadProcessId(view,nullptr)==uiThread) {
                input={view,pt,m->time};
            }
            if (g.owner && view!=g.view) cancel();
            break;
        }
        case WM_LBUTTONDOWN: case WM_RBUTTONDOWN: case WM_MBUTTONDOWN:
        case WM_NCLBUTTONDOWN: case WM_KEYDOWN: case WM_SYSKEYDOWN:
        case WM_CANCELMODE: case WM_CAPTURECHANGED:
            if (g.owner) cancel();
            break;
        }
    }
    return CallNextHookEx(nullptr,code,wp,lp);
}
static bool action(Section *section,int cmd,int value,int hi,int relative,HWND owner) {
    if (GetCurrentThreadId()!=uiThread || replay || mode==Mode::Native) return false;
    Input msg=input;
    input={};
    if (!msg.view || msg.stamp!=(DWORD)GetMessageTime()) return false;
    int id=section?section->id:-1;
    Kind kind=classify(id,cmd);
    auto pass=[](){cancel(); return false;};
    if (kind==Kind::Pass || !owner || !active(owner) || relative!=1 || hi!=-1 ||
        value<=0 || value>=128 || value==64) return pass();
    void *proj=current(-1,nullptr,0);
    void *take=nullptr;
    if (!proj) return pass();
    if (id==0) {
        if (owner!=mainHwnd() || msg.view!=GetDlgItem(owner,1000)) return pass();
    } else {
        if (!section->onAction || (msg.view!=GetDlgItem(owner,1001) &&
            msg.view!=GetDlgItem(owner,1003)) || !(take=takeOf(owner))) return pass();
    }
    if (g.command!=cmd || g.owner!=owner || g.project!=proj || g.take!=take || g.view!=msg.view)
        cancel();
    g.owner=owner; g.view=msg.view; g.project=proj; g.take=take;
    g.command=cmd; g.section=section;
    g.zoom=id==0 && kind==Kind::ZoomX;
    if (g.zoom) {
        double a=0,b=0,p=0,q=0;
        arrange(proj,false,0,0,&a,&b);
        arrange(proj,false,msg.pt.x,msg.pt.x+1,&p,&q);
        if (!(b>a && p>=a && p<=b)) return pass();
        g.anchor=p; g.fraction=(p-a)/(b-a); g.span=b-a;
    }
    int amount=g.motion.feed(mode,value>63?value-128:value,now());
    if (g.motion.pending() && !arm()) return false;
    send(amount);
    return true;
}

static void detach() {
    cancel();
    input={};
    if (observer) UnhookWindowsHookEx(observer);
    observer=nullptr;
    if (clockWindow) DestroyWindow(clockWindow);
    clockWindow=nullptr;
    previous=nullptr;
    if (mode!=Mode::Native) reg("-hookcommand2",(void *)action);
    mode=Mode::Native;
}
static int configure(int choice) {
    if (GetCurrentThreadId()!=uiThread || replay) return -1;
    if (choice==-1) return (int)mode;
    if (choice<0 || choice>2) return -1;
    if (choice==0) { detach(); return 0; }
    // The upstream extension has a separate zoom switch even when glide is off.
    if (named("_SWS_SCROLL_TUNE")) { detach(); return -2; }
    if (mode!=Mode::Native) { cancel(); mode=(Mode)choice; return choice; }
    clockWindow=CreateWindowExW(0,L"STATIC",L"MARINE Wheel",0,0,0,0,0,
                                 HWND_MESSAGE,nullptr,GetModuleHandleW(nullptr),nullptr);
    if (!clockWindow) return -1;
    previous=(WNDPROC)SetWindowLongPtrW(clockWindow,GWLP_WNDPROC,(LONG_PTR)clockProc);
    if (!previous) { detach(); return -1; }
    observer=SetWindowsHookExW(WH_GETMESSAGE,observe,nullptr,uiThread);
    if (!observer || !reg("hookcommand2",(void *)action)) { detach(); return -1; }
    mode=(Mode)choice;
    return choice;
}
static void *invoke(void **v,int n) {
    return (void *)(intptr_t)(n==1?configure((int)(intptr_t)v[0]):-1);
}
static char desc[]="int\0int\0mode\0MARINE wheel: -1 query, 0 native, 1 precise, 2 flow. -2 if SmoothWheelScroll is loaded.";
static void shutdown() {
    if (!reg) return;
    detach();
    reg("-APIdef_MarineDeck_Wheel",desc);
    reg("-APIvararg_MarineDeck_Wheel",(void *)invoke);
    reg("-API_MarineDeck_Wheel",(void *)configure);
    reg=nullptr;
}
static void setup(int (*add)(const char *,void *),void *(*get)(const char *)) {
#define WHEEL_FN(name,api) if (!(name=reinterpret_cast<decltype(name)>(get(api)))) return
    WHEEL_FN(mainHwnd,"GetMainHwnd");
    WHEEL_FN(current,"EnumProjects");
    WHEEL_FN(takeOf,"MIDIEditor_GetTake");
    WHEEL_FN(named,"NamedCommandLookup");
    WHEEL_FN(mainAction,"KBD_OnMainActionEx");
    WHEEL_FN(arrange,"GetSet_ArrangeView2");
#undef WHEEL_FN
    uiThread=GetCurrentThreadId();
    reg=add;
    if (!add("API_MarineDeck_Wheel",(void *)configure) ||
        !add("APIvararg_MarineDeck_Wheel",(void *)invoke) ||
        !add("APIdef_MarineDeck_Wheel",desc)) shutdown();
}
}
#endif