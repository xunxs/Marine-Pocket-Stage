// Windows UI-thread regression. Use real queue, hook, timer and teardown.
// Model focus and hit-testing so no real desktop input or visible window is needed.
#define NOMINMAX
#include <windows.h>
#include <cassert>
#include <cstring>
#include <cstdio>
static HWND fakeForeground, target;
#define WindowFromPoint(pt) target
#define GetForegroundWindow() fakeForeground
#define IsWindowVisible(hwnd) IsWindow(hwnd)
#include "../src/canvas/deck_wheel.h"
#undef IsWindowVisible
#undef GetForegroundWindow
#undef WindowFromPoint

namespace w=marine_wheel;
static int hooks, project1, project2;
static bool conflict;
static void *project=&project1;
static double start=10, stop=22;
static int installed(const char *key,void *) {
    if (!std::strcmp(key,"hookcommand2")) ++hooks;
    if (!std::strcmp(key,"-hookcommand2")) --hooks;
    return 1;
}
static void view(void *p,bool set,int x,int x2,double *a,double *b) {
    assert(p==project);
    if (set) { start=*a; stop=*b; }
    else if (x2>x) *a=*b=start+(stop-start)*x/400.;
    else { *a=start; *b=stop; }
}
static void pump(int ms) {
    double until=w::now()+ms;
    do {
        MSG msg;
        while (PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)) DispatchMessageW(&msg);
        Sleep(2);
    } while (w::now()<until);
}
static void enqueue(UINT message) {
    assert(PostMessageW(target,message,MAKEWPARAM(0,120),MAKELPARAM(100,25)));
    MSG msg;
    assert(PeekMessageW(&msg,target,message,message,PM_REMOVE|PM_QS_POSTMESSAGE));
}
int main() {
    HWND owner=CreateWindowExW(0,L"STATIC",L"",WS_POPUP,0,0,500,500,nullptr,nullptr,nullptr,nullptr);
    HWND child=CreateWindowExW(0,L"STATIC",L"",WS_CHILD,0,0,400,300,owner,(HMENU)1000,nullptr,nullptr);
    assert(owner && child);
    target=child;fakeForeground=owner;
    w::uiThread=GetCurrentThreadId();
    w::reg=installed;
    w::named=[](const char *) {return conflict?123:0;};
    w::mainHwnd=[](){return fakeForeground;};
    w::current=[](int,char *,int){return project;};
    w::arrange=view;
    w::Section section{};
    auto zoom=[&](){return w::action(&section,990,15,-1,1,owner);};
    auto idle=[](){assert(!w::g.owner && !w::period && !w::g.motion.pending());};
    auto detached=[&](){
        idle();
        assert(hooks==0 && !w::observer && !w::clockWindow && w::configure(-1)==0);
    };
    detached();
    conflict=true;
    assert(w::configure(1)==-2);
    detached();
    conflict=false;
    for (int i=0;i<5;++i) {
        assert(w::configure(1)==1 && w::configure(2)==2 && hooks==1);
        assert(!zoom()); // controller or script without a wheel message
        enqueue(WM_MOUSEWHEEL);
        assert(!w::action(&section,40044,15,-1,1,owner));
        assert(!zoom());
        enqueue(WM_MOUSEWHEEL);
        assert(zoom() && w::period);
        enqueue(WM_LBUTTONDOWN);
        idle();
        enqueue(WM_MOUSEWHEEL);
        assert(zoom());
        project=&project2;
        pump(50);idle();
        project=&project1;
        enqueue(WM_MOUSEWHEEL);
        assert(zoom());
        fakeForeground=nullptr;
        pump(50);idle();
        fakeForeground=owner;
        enqueue(WM_MOUSEWHEEL);
        assert(zoom());
        assert(w::configure(0)==0);
        detached();
    }
    assert(w::configure(1)==1);
    start=10;stop=22;
    enqueue(WM_MOUSEWHEEL);
    assert(zoom() && stop-start<12);
    pump(160);
    idle();
    assert(std::abs((stop-start)*1.40755-12)<1e-6);
    assert(std::abs(start+(stop-start)*.25-13)<1e-6);
    w::shutdown();
    detached();
    DestroyWindow(owner);
    puts("PASS Windows navigation, guarded input, cursor anchor, cancel and unload");
}
