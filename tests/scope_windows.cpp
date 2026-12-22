// Build using a Windows C++17 compiler and link user32 + gdi32.
// Off-screen windows only. No input synthesis, DAW or active desktop changes.
#define NOMINMAX
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include "../src/canvas/scope_surface.h"
#include <cassert>
#include <iostream>
int main() {
    SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    HWND previous=GetForegroundWindow();
    HWND owner=CreateWindowExW(WS_EX_TOOLWINDOW|WS_EX_NOACTIVATE,L"STATIC",L"test",
                               WS_POPUP,-20000,-12000,1800,1200,nullptr,nullptr,nullptr,nullptr);
    HWND view=CreateWindowW(L"STATIC",L"arrange",WS_VISIBLE|WS_CHILD|SS_NOTIFY,
                            0,0,1800,1200,owner,(HMENU)1000,nullptr,nullptr);
    assert(view && owner);
    ShowWindow(owner,SW_SHOWNOACTIVATE);
    using namespace marine_scope;
    Surface overlay;
    Screen screen;
    Box a{};
    POINT target{};
    DWORD resources=GetGuiResources(GetCurrentProcess(),GR_GDIOBJECTS);
    for (int i=0;i<30;++i) {
        a=place(-20000,-12000,i%3==0?480:1800,1200,1.+(i%3));
        target={a.x+a.w/2,a.y+a.h/2};
        assert(WindowFromPoint(target)==view);
        screen.render(a,(i&1)!=0,{},20,0,false,"OUT 1/2","NO SIGNAL");
        assert(overlay.show(owner,a,screen.pixels.data()));
        HWND window=nullptr;
        do {
            window=FindWindowExW(nullptr,window,L"Static",L"MARINE // SCOPE");
        } while (window && GetWindow(window,GW_OWNER)!=owner);
        assert(window && GetWindow(window,GW_OWNER)==owner && IsWindowVisible(window));
        assert(WindowFromPoint(target)==view && GetForegroundWindow()==previous);
        auto button=[&]() {
            auto k=a.zoomKey();
            POINT p{a.x+k.x+k.w/2,a.y+k.y+k.h/2};
            HWND key=WindowFromPoint(p);
            assert(key && GetWindow(key,GW_OWNER)==window);
            assert(WindowFromPoint({a.x+k.x-1,p.y})==view);
            assert(WindowFromPoint({p.x,a.y+k.y-1})==view);
            assert(WindowFromPoint({a.x+k.x+k.w,p.y})==view);
            assert(WindowFromPoint({p.x,a.y+k.y+k.h})==view);
            assert(SendMessageW(key,WM_MOUSEACTIVATE,(WPARAM)owner,0)==MA_NOACTIVATE);
            auto tap=[&](int down,int x){
                SendMessageW(key,down,MK_LBUTTON,MAKELPARAM(k.w/2,k.h/2));
                SendMessageW(key,WM_LBUTTONUP,0,MAKELPARAM(x,k.h/2));
                assert(!GetCapture() && GetForegroundWindow()==previous);
            };
            tap(WM_LBUTTONDOWN,k.w+4);
            assert(!overlay.takeZoomClicks());
            tap(WM_LBUTTONDOWN,k.w/2);
            assert(overlay.takeZoomClicks()==1 && !overlay.takeZoomClicks());
            tap(WM_LBUTTONDOWN,k.w/2);
            tap(WM_LBUTTONDBLCLK,k.w/2);
            assert(overlay.takeZoomClicks()==2);
            return key;
        };
        HWND key=button();
        a.x+=3; a.w-=4;
        screen.render(a,true,{},20,0,false,"TRACK PRE-FX","SELECT TRACK");
        assert(overlay.show(owner,a,screen.pixels.data()));
        RECT actual{};
        assert(GetWindowRect(window,&actual) && actual.left==a.x && actual.right==a.x+a.w);
        assert(WindowFromPoint(target)==view);
        assert(button()==key);
        overlay.hide();
        assert(!IsWindow(window) && !IsWindow(key));
    }
    DestroyWindow(owner);
    assert(GetGuiResources(GetCurrentProcess(),GR_GDIOBJECTS)<=resources+1);
    std::cout<<"OK 30 project, resize, hit-test through visible glass, retract and release cycles\n";
}
