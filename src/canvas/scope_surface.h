#pragma once
#include "scope_screen.h"

#ifdef _WIN32
namespace marine_scope {
class Surface {
    HWND window=nullptr;
    HWND key=nullptr;
    WNDPROC keyProc=nullptr;
    int clicks=0;
    static LRESULT CALLBACK handleKey(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp) {
        auto *self=reinterpret_cast<Surface *>(GetWindowLongPtrW(hwnd,GWLP_USERDATA));
        switch (msg) {
            case WM_MOUSEACTIVATE: return MA_NOACTIVATE;
            case WM_SETCURSOR: SetCursor(LoadCursorW(nullptr,MAKEINTRESOURCEW(32649))); return TRUE;
            case WM_LBUTTONDOWN:
            case WM_LBUTTONDBLCLK: SetCapture(hwnd); return 0;
            case WM_LBUTTONUP:
                if (GetCapture()==hwnd) {
                    RECT r{};
                    POINT p{(short)LOWORD(lp),(short)HIWORD(lp)};
                    if (GetClientRect(hwnd,&r) && PtInRect(&r,p)) self->clicks=(self->clicks+1)%3;
                    ReleaseCapture();
                }
                return 0;
        }
        return CallWindowProcW(self->keyProc,hwnd,msg,wp,lp);
    }
    HDC dc=nullptr;
    HBITMAP bitmap=nullptr;
    HGDIOBJ original=nullptr;
    void *bits=nullptr;
    int w=0,h=0;
    void release() {
        if (original) SelectObject(dc,original);
        if (bitmap) DeleteObject(bitmap);
        if (dc) DeleteDC(dc);
        dc=nullptr; bitmap=nullptr; original=nullptr; bits=nullptr;
    }
public:
    int takeZoomClicks() { int n=clicks; clicks=0; return n; }
    Box locate(void *host) {
        HWND main=(HWND)host, arrange=GetDlgItem(main,1000),front=GetForegroundWindow();
        RECT a{},bar{};
        if (!IsWindowVisible(arrange) || IsIconic(main) || !GetWindowRect(arrange,&a)) return {};
        if (front!=main) {
            wchar_t cls[64]{};
            GetClassNameW(front,cls,64);
            if (GetWindowThreadProcessId(front,nullptr)!=GetCurrentThreadId() ||
                wcscmp(cls,L"Lua_LICE_gfx_standalone")) return {};
        }
        // The native transport has the same class as the toolbar. Match
        // the wide, shallow strip immediately below the arrange view.
        for (HWND child=nullptr;(child=FindWindowExW(main,child,L"REAPERVirtWndDlgHost",nullptr));) {
            RECT rc{};
            if (IsWindowVisible(child) && GetWindowRect(child,&rc) &&
                rc.top>=a.bottom-2 && rc.top-a.bottom<=9 && rc.right>=a.right-12 &&
                rc.left<=a.left+2 && rc.bottom-rc.top>=32 && rc.bottom-rc.top<=144) {
                bar=rc; break;
            }
        }
        double scale=bar.bottom>bar.top?(bar.bottom-bar.top)/46.:GetDpiForWindow(main)/96.;
        return place(a.left,a.top,a.right-a.left,a.bottom-a.top,scale,
                     bar.left,bar.right-bar.left,bar.bottom-bar.top);
    }
    bool show(void *host,const Box& b,const Color *frame) {
        if (!window) {
            // Keep the glass itself completely transparent to input. Only
            // the small key has a hit surface, even over other UI threads.
            window=CreateWindowExW(WS_EX_LAYERED|WS_EX_TRANSPARENT|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW,
                L"STATIC",L"MARINE // SCOPE",WS_POPUP|WS_DISABLED,0,0,b.w,b.h,
                (HWND)host,nullptr,GetModuleHandleW(nullptr),nullptr);
            if (!window) return false;
            key=CreateWindowExW(WS_EX_LAYERED|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW,
                L"STATIC",L"MARINE // SCOPE ZOOM",WS_POPUP|SS_NOTIFY,0,0,1,1,
                window,nullptr,GetModuleHandleW(nullptr),nullptr);
            if (!key) return false;
            SetWindowLongPtrW(key,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(this));
            keyProc=reinterpret_cast<WNDPROC>(SetWindowLongPtrW(key,GWLP_WNDPROC,
                reinterpret_cast<LONG_PTR>(handleKey)));
            if (!keyProc) return false;
        }
        if (b.w!=w || b.h!=h || !bits) {
            release();
            w=b.w; h=b.h;
            BITMAPINFO bi{};
            bi.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
            bi.bmiHeader.biWidth=w; bi.bmiHeader.biHeight=-h;
            bi.bmiHeader.biPlanes=1; bi.bmiHeader.biBitCount=32;
            dc=CreateCompatibleDC(nullptr);
            if (!dc) return false;
            bitmap=CreateDIBSection(dc,&bi,DIB_RGB_COLORS,&bits,nullptr,0);
            if (!bitmap || !bits) return false;
            original=SelectObject(dc,bitmap);
        }
        std::memcpy(bits,frame,w*h*4);
        POINT dest{b.x,b.y},origin{};
        SIZE size{w,h};
        BLENDFUNCTION blend{AC_SRC_OVER,0,255,AC_SRC_ALPHA};
        if (!UpdateLayeredWindow(window,nullptr,&dest,&size,dc,&origin,0,&blend,ULW_ALPHA)) return false;
        if (!IsWindowVisible(window)) ShowWindow(window,SW_SHOWNOACTIVATE);
        auto k=b.zoomKey();
        POINT at{b.x+k.x,b.y+k.y},from{k.x,k.y};
        SIZE keySize{k.w,k.h};
        if (!UpdateLayeredWindow(key,nullptr,&at,&keySize,dc,&from,0,&blend,ULW_ALPHA)) return false;
        if (!IsWindowVisible(key)) ShowWindow(key,SW_SHOWNOACTIVATE);
        return true;
    }
    void hide() {
        if (key) DestroyWindow(key);
        key=nullptr; keyProc=nullptr; clicks=0;
        if (window) DestroyWindow(window);
        window=nullptr;
        release();
    }
};
}
#elif defined(__APPLE__)
@interface MarineScopeGlass : NSView
@property(nonatomic) NSRect zoomKey;
@property(nonatomic) int clicks;
@property(nonatomic) BOOL pressed;
@end
@implementation MarineScopeGlass
- (BOOL)isOpaque { return NO; }
- (NSView *)hitTest:(NSPoint)p {
    return NSPointInRect([self convertPoint:p fromView:self.superview],self.zoomKey)?self:nil;
}
- (void)resetCursorRects { [self addCursorRect:self.zoomKey cursor:NSCursor.pointingHandCursor]; }
- (void)mouseDown:(NSEvent *)event { self.pressed=YES; }
- (void)mouseUp:(NSEvent *)event {
    if (self.pressed && NSPointInRect([self convertPoint:event.locationInWindow fromView:nil],self.zoomKey))
        self.clicks=(self.clicks+1)%3;
    self.pressed=NO;
}
- (BOOL)acceptsFirstResponder { return NO; }
- (BOOL)isAccessibilityElement { return NO; }
@end
namespace marine_scope {
class Surface {
    MarineScopeGlass *glass=nil;
    NSView *root=nil;
    CGFloat ratio=1;
public:
    int takeZoomClicks() { int n=glass.clicks; glass.clicks=0; return n; }
    Box locate(void *host) {
        id v=(__bridge id)host;
        if ([v isKindOfClass:NSWindow.class]) v=[(NSWindow *)v contentView];
        if (![v isKindOfClass:NSView.class] || !NSApp.active) return {};
        root=(NSView *)v;
        if (!root.window.visible || root.window.miniaturized) return {};
        NSView *arrange=nil;
        for (NSView *ch in root.subviews) {
            NSView *doc=nil;
            if ([ch isKindOfClass:NSScrollView.class]) doc=[(NSScrollView *)ch documentView];
            if ([ch isKindOfClass:NSClipView.class]) doc=[(NSClipView *)ch documentView];
            if (ch.tag==1000 || doc.tag==1000) { arrange=ch; break; }
        }
        if (!arrange || [arrange isHiddenOrHasHiddenAncestor]) return {};
        ratio=std::max<CGFloat>(1,root.window.backingScaleFactor);
        auto rect=[&](NSView *item) {
            NSRect r=[root convertRect:item.bounds fromView:item];
            if (!root.isFlipped) r.origin.y=NSHeight(root.bounds)-NSMaxY(r);
            return r;
        };
        NSRect a=rect(arrange),bar=NSZeroRect;
        for (NSView *ch in root.subviews) {
            if (ch==glass || ch.hidden) continue;
            NSRect r=rect(ch);
            if (std::abs(NSMinY(r)-NSMaxY(a))<6 && NSWidth(r)>=NSWidth(a) &&
                NSHeight(r)>=42 && NSHeight(r)<=50) { bar=r; break; }
        }
        return place(NSMinX(a)*ratio,NSMinY(a)*ratio,NSWidth(a)*ratio,NSHeight(a)*ratio,ratio,
                     NSMinX(bar)*ratio,NSWidth(bar)*ratio,NSHeight(bar)*ratio);
    }
    bool show(void *,const Box& b,const Color *frame) {
        if (!glass || glass.superview!=root) {
            [glass removeFromSuperview];
            glass=[[MarineScopeGlass alloc] initWithFrame:NSZeroRect];
            glass.wantsLayer=YES;
            [root addSubview:glass positioned:NSWindowAbove relativeTo:nil];
        }
        NSRect r=NSMakeRect(b.x/ratio,b.y/ratio,b.w/ratio,b.h/ratio);
        if (!root.isFlipped) r.origin.y=NSHeight(root.bounds)-NSMaxY(r);
        NSData *data=[NSData dataWithBytes:frame length:b.w*b.h*4];
        CGDataProviderRef provider=CGDataProviderCreateWithCFData((__bridge CFDataRef)data);
        CGColorSpaceRef rgb=CGColorSpaceCreateDeviceRGB();
        CGImageRef img=CGImageCreate(b.w,b.h,8,32,b.w*4,rgb,
            kCGBitmapByteOrder32Little|kCGImageAlphaPremultipliedFirst,provider,nullptr,false,kCGRenderingIntentDefault);
        CGColorSpaceRelease(rgb); CGDataProviderRelease(provider);
        if (!img) return false;
        [CATransaction begin]; [CATransaction setDisableActions:YES];
        glass.frame=r;
        auto k=b.zoomKey();
        NSRect key=NSMakeRect(k.x/ratio,k.y/ratio,k.w/ratio,k.h/ratio);
        if (!glass.isFlipped) key.origin.y=NSHeight(glass.bounds)-NSMaxY(key);
        if (!NSEqualRects(glass.zoomKey,key)) {
            glass.zoomKey=key;
            [glass.window invalidateCursorRectsForView:glass];
        }
        glass.layer.contentsScale=ratio;
        glass.layer.contents=(__bridge id)img;
        [CATransaction commit];
        CGImageRelease(img);
        return true;
    }
    void hide() { [glass removeFromSuperview]; glass=nil; root=nil; }
};
}
#endif
