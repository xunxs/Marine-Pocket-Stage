// MARINE Pocket Stage. Local Windows x64 Lua module. Targets the track view,
// ruler and active piano roll on the current REAPER UI thread. No input hooks.
// Exports return zero Lua values and require no private REAPER or Lua symbols.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <commctrl.h>
#include <d3d11.h>
#include <dcomp.h>
#include <objidl.h>
#include <gdiplus.h>
#include <stdint.h>
#include <algorithm>
#include <cwchar>
using std::min;
using std::max;
namespace {
constexpr UINT_PTR canvasID=0x4d535431;
struct Surface {
    HDC dc=nullptr; HBITMAP bmp=nullptr; HGDIOBJ old=nullptr;
    uint32_t *data=nullptr; int w=0,h=0;
    void clear(){
        if(dc && old) SelectObject(dc,old);
        if(bmp) DeleteObject(bmp);
        if(dc) DeleteDC(dc);
        *this=Surface{};
    }
    bool resize(int width,int height){
        if(dc && width==w && height==h) return true;
        clear();
        if(width<=0 || height<=0 || width>8192 || height>4320 ||
           (int64_t)width*height>12800000) return false;
        BITMAPINFO bi={};
        bi.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
        bi.bmiHeader.biWidth=width; bi.bmiHeader.biHeight=-height;
        bi.bmiHeader.biBitCount=32; bi.bmiHeader.biPlanes=1;
        bi.bmiHeader.biCompression=BI_RGB;
        dc=CreateCompatibleDC(nullptr);
        if(dc) bmp=CreateDIBSection(dc,&bi,DIB_RGB_COLORS,(void**)&data,nullptr,0);
        if(bmp) old=SelectObject(dc,bmp);
        if(!old || !data){ clear(); return false; }
        w=width; h=height;
        return true;
    }
};
// A native WM_PAINT can present untextured lanes before the second
// GDI pass. During a burst keep only complete client frames on the track
// view's own DirectComposition target. No new HWND or input surface.
// Ordinary playback, printing and idle time use the native DC.
class FrameBuffer {
    FrameBuffer *peer=nullptr;
    ID3D11Device *gpu=nullptr;
    ID3D11DeviceContext *ctx=nullptr;
    IDCompositionDevice *device=nullptr;
    IDCompositionTarget *target=nullptr;
    IDCompositionVisual *visual=nullptr;
    IDCompositionSurface *surface=nullptr;
    HWND window=nullptr;
    int width=0,height=0;
    bool shown=false,tracking=false;
    ULONGLONG retryAt=0,until=0;
    template<typename T> static void drop(T*&p){if(p){p->Release();p=nullptr;}}
    bool create(HWND hwnd){
        if(device)return true;
        window=hwnd;
        // The ruler and arrange view paint on the same UI thread. Keep
        // independent presentation targets but share one healthy D3D device.
        if(peer && peer->gpu && peer->ctx && SUCCEEDED(peer->gpu->GetDeviceRemovedReason())){
            gpu=peer->gpu; gpu->AddRef();
            ctx=peer->ctx; ctx->AddRef();
        }else{
            const auto flags=D3D11_CREATE_DEVICE_BGRA_SUPPORT;
            for(auto driver:{D3D_DRIVER_TYPE_HARDWARE,D3D_DRIVER_TYPE_WARP}){
                if(SUCCEEDED(D3D11CreateDevice(nullptr,driver,nullptr,flags,nullptr,0,
                             D3D11_SDK_VERSION,&gpu,nullptr,&ctx)))break;
            }
        }
        if(!gpu || !ctx)return false;
        IDXGIDevice *dxgi=nullptr;
        if(FAILED(gpu->QueryInterface(IID_PPV_ARGS(&dxgi))))return false;
        const IID iid={0xc37ea93a,0xe7aa,0x450d,{0xb1,0x6f,0x97,0x46,0xcb,0x04,0x07,0xf3}};
        HRESULT hr=DCompositionCreateDevice(dxgi,iid,(void**)&device);
        drop(dxgi);
        return SUCCEEDED(hr) && SUCCEEDED(device->CreateTargetForHwnd(hwnd,FALSE,&target))
            && SUCCEEDED(device->CreateVisual(&visual));
    }
    bool upload(const Surface &frame,RECT r){
        IDXGISurface *dst=nullptr;
        POINT pos{};
        if(FAILED(surface->BeginDraw(&r,IID_PPV_ARGS(&dst),&pos)))return false;
        ID3D11Texture2D *tex=nullptr;
        HRESULT hr=dst->QueryInterface(IID_PPV_ARGS(&tex));
        if(SUCCEEDED(hr)){
            UINT x=pos.x,y=pos.y;
            D3D11_BOX area{x,y,0,x+UINT(r.right-r.left),y+UINT(r.bottom-r.top),1};
            ctx->UpdateSubresource(tex,0,&area,frame.data+r.top*frame.w+r.left,frame.w*4,0);
            drop(tex);
        }
        drop(dst);
        return SUCCEEDED(surface->EndDraw()) && SUCCEEDED(hr);
    }
    bool start(HWND hwnd,HDC native,Surface &frame){
        if(!create(hwnd))return false;
        if(!surface || width!=frame.w || height!=frame.h){
            drop(surface);
            width=frame.w;height=frame.h;
            if(FAILED(device->CreateSurface(width,height,DXGI_FORMAT_B8G8R8A8_UNORM,
                    DXGI_ALPHA_MODE_IGNORE,&surface)) || FAILED(visual->SetContent(surface)))return false;
        }
        if(!BitBlt(frame.dc,0,0,width,height,native,0,0,SRCCOPY))return false;
        GdiFlush();
        if(!upload(frame,{0,0,width,height}) || FAILED(target->SetRoot(visual)) ||
           FAILED(device->Commit()) || FAILED(device->WaitForCommitCompletion()))return false;
        shown=true;
        return true;
    }
    void fail(){
        clear();
        retryAt=GetTickCount64()+15000;
    }
public:
    // Move a small opaque strip and its pixels in a single compositor
    // transaction. No additional window and no writes to the host DC.
    bool strip(HWND hwnd,const Surface &frame,int x){
        if(GetTickCount64()<retryAt)return false;
        if(!create(hwnd)){fail();return false;}
        if(!surface || width!=frame.w || height!=frame.h){
            drop(surface);
            width=frame.w;height=frame.h;
            if(FAILED(device->CreateSurface(width,height,DXGI_FORMAT_B8G8R8A8_UNORM,
                     DXGI_ALPHA_MODE_IGNORE,&surface)) || FAILED(visual->SetContent(surface))){
                fail();return false;
            }
        }
        if(!upload(frame,{0,0,width,height}) || FAILED(visual->SetOffsetX(float(x))) ||
           (!shown && FAILED(target->SetRoot(visual))) || FAILED(device->Commit())){
            fail();return false;
        }
        shown=true;
        return true;
    }
    explicit FrameBuffer(FrameBuffer *other=nullptr):peer(other){
        if(peer)peer->peer=this;
    }
    static constexpr UINT_PTR timer=0x4d535446;
    void clear(){
        if(window)KillTimer(window,timer);
        if(target){target->SetRoot(nullptr);device->Commit();}
        drop(surface);drop(visual);drop(target);drop(device);drop(ctx);drop(gpu);
        window=nullptr;shown=false;tracking=false;retryAt=0;
    }
    void finish(){
        if(!shown)return;
        KillTimer(window,timer);
        shown=false;tracking=false;
        if(FAILED(target->SetRoot(nullptr)) || FAILED(device->Commit()))fail();
    }
    void tick(){
        if(shown && GetTickCount64()>=until){
            // A scrollbar or gain drag can pause before reversing direction.
            if(tracking && GetCapture()==window && (GetKeyState(VK_LBUTTON)&0x8000))return;
            finish();
        }
    }
    void before(HWND hwnd,HDC native,Surface &frame,RECT r,bool track=false){
        if(shown && (frame.w!=width || frame.h!=height))finish();
        if(!native || GetTickCount64()<retryAt || !IsWindowVisible(hwnd)
            || IsIconic(GetAncestor(hwnd,GA_ROOT)))return;
        if(!track && !tracking && ((r.right-r.left)*3<frame.w || (r.bottom-r.top)*4<frame.h))return;
        if(!shown && !start(hwnd,native,frame)){fail();return;}
        tracking|=track;
        until=GetTickCount64()+80;
        if(!SetTimer(hwnd,timer,85,nullptr))finish();
    }
    void present(const Surface &frame,RECT r){
        if(!shown)return;
        if(frame.w!=width || frame.h!=height){finish();return;}
        if(!upload(frame,r) || FAILED(device->Commit()))fail();
    }
};
FrameBuffer frames;
HWND view=nullptr;
Surface original,scaled,work;
bool painting=false;
int choice=0, opacity=72;
int lastHead=-1;
UINT afterPlayback=0;
bool frameQueued=false;
void playbackFrame();
HMODULE owner=nullptr;
void *script=nullptr;
BOOL CALLBACK findView(HWND hwnd,LPARAM arg){
    wchar_t cl[80]={};
    GetClassNameW(hwnd,cl,80);
    if(wcscmp(cl,L"REAPERwnd")) return TRUE;
    HWND child=GetDlgItem(hwnd,1000);
    if(!child || GetWindowThreadProcessId(child,nullptr)!=GetCurrentThreadId()) return TRUE;
    GetClassNameW(child,cl,80);
    if(wcscmp(cl,L"REAPERTrackListWindow")) return TRUE;
    *(HWND*)arg=child;
    return FALSE;
}
bool loadSource(int index){
    wchar_t path[2048]={};
    DWORD n=GetModuleFileNameW(owner,path,2048);
    if(!n || n>1980) return false;
    wchar_t *slash=wcsrchr(path,L'\\');
    if(!slash) return false;
    const wchar_t *leaves[]={L"stage.jpg",L"wings.jpg",L"sing.jpg",L"wink.png",L"MidnightStage.png"};
    wcscpy(slash+1,leaves[index]);
    ULONG_PTR gd=0;
    Gdiplus::GdiplusStartupInput input;
    if(Gdiplus::GdiplusStartup(&gd,&input,nullptr)!=Gdiplus::Ok) return false;
    bool ok=false;
    Surface tmp;
    {
        Gdiplus::Bitmap img(path,FALSE);
        if(img.GetLastStatus()==Gdiplus::Ok && tmp.resize((int)img.GetWidth(),(int)img.GetHeight())){
            Gdiplus::Graphics g(tmp.dc);
            ok=g.DrawImage(&img,0,0,tmp.w,tmp.h)==Gdiplus::Ok;
            g.Flush(Gdiplus::FlushIntentionSync);
        }
    }
    Gdiplus::GdiplusShutdown(gd);
    if(!ok){tmp.clear();return false;}
    original.clear(); original=tmp; scaled.clear(); choice=index;
    return true;
}
// Only exposed Marine lane fills. Notes, peaks, ticks and grid stay native.
bool bluePalette=false;
inline bool lane(uint32_t c){
    if(bluePalette){
        switch(c&0xffffff){
        // Odd, even and selected. Measured with #091327 on Win64 7.86.
        case 0x0f1f36: case 0x152542: case 0x213d60: case 0x244366:
        case 0x0b172c: case 0x0d1930: case 0x11213b: case 0x12233d: return true;
        default:return false;
        }
    }
    switch(c&0xffffff){
    case 0x161a29: case 0x1b2032: case 0x222d43: case 0x27324a:
    case 0xefe9f2: case 0xe7dfee: case 0xe8e1f4: case 0xe1d9f0:
    // REAPER paints mute_overlay_col over muted and non-solo lanes before
    // we see them. Match the resulting fills (odd, even, selected) exactly,
    // and blend over them, not over the unmuted colours.
    case 0x2d2f42: case 0x2e3145: case 0x31364b: case 0x32374d:
    case 0xb9abc7: case 0xb6a7c5: case 0xb6a8c7: case 0xb4a5c6:
    // Time selection fills.
    case 0xe6dae9: case 0xdfd1e5: case 0xdacce7: case 0xe0d4eb:
    case 0xdfd2eb: case 0xdfd3eb: case 0xe0d3eb: case 0xe0d3ea: case 0xe0d4ea: return true;
    default: return false;
    }
}
inline unsigned blend(unsigned src,unsigned dst,unsigned a){
    unsigned k=256u-a;
    return ((((src&0xff00ff)*a+(dst&0xff00ff)*k)>>8)&0xff00ff) |
           ((((src&0x00ff00)*a+(dst&0x00ff00)*k)>>8)&0x00ff00) | (dst&0xff000000u);
}
bool prepareCanvas(HWND hwnd){
    RECT client;
    if(!original.dc || !GetClientRect(hwnd,&client))return false;
    int W=client.right,H=client.bottom;
    if(W<190 || H<90 || W>8192 || H>4320)return false;
    // Full viewport cover. No project data, scroll offsets or item positions enter the layout.
    const int dw=W,dh=H;
    if(dw!=scaled.w || dh!=scaled.h || !scaled.dc){
        lastHead=-1; frameQueued=false;
        if(!scaled.resize(dw,dh))return false;
        const int sw=max(1,min(original.w,int(double(original.h)*W/H+0.5)));
        const int sh=max(1,min(original.h,int(double(original.w)*H/W+0.5)));
        const int cropY[]={19,25,25,50,6};
        const int sx=(original.w-sw)/2,sy=(original.h-sh)*cropY[choice]/100;
        SetStretchBltMode(scaled.dc,HALFTONE);
        SetBrushOrgEx(scaled.dc,0,0,nullptr);
        if(!StretchBlt(scaled.dc,0,0,dw,dh,original.dc,sx,sy,sw,sh,SRCCOPY)){
            scaled.clear();return false;
        }
    }
    return work.resize(dw,dh);
}
bool composite(RECT part){
    const int dw=work.w, w=part.right-part.left, h=part.bottom-part.top;
    GdiFlush();
    bool changed=false;
    for(int j=0;j<h;j++){
        uint32_t* dst=work.data+(part.top+j)*dw+part.left;
        const uint32_t* src=scaled.data+(part.top+j)*dw+part.left;
        for(int i=0;i<w;i++){
            const unsigned c=dst[i]&0xffffff;
            // Only the one-pixel, pale item bevel has these two dedicated colours.
            // Use the same coordinates as the underlying full-viewport wallpaper.
            // At the default 28% wallpaper level the rim contribution is just 7%.
            const bool edge=c==0xf9f8fe || c==0xfff6e5;
            if(!edge && !lane(c))continue;
            unsigned painted=blend(src[i],dst[i],edge?opacity/4:opacity);
            // Re-reading an already composited strip must not tint it twice.
            // A rare rounded blend can land on another native colour key.
            if(lane(painted) || (painted&0xffffff)==0xf9f8fe || (painted&0xffffff)==0xfff6e5)
                painted^=0x000100;
            dst[i]=painted;
            changed=true;
        }
    }
    return changed;
}
void render(HWND hwnd,HDC out,RECT dirty,bool publish=true){
    RECT client,part;
    if(!out || !GetClientRect(hwnd,&client) || !IntersectRect(&part,&dirty,&client) || !prepareCanvas(hwnd))return;
    int x=part.left,y=part.top,w=part.right-x,h=part.bottom-y;
    if(!BitBlt(work.dc,x,y,w,h,out,x,y,SRCCOPY)){if(publish)frames.finish();return;}
    if(composite(part))BitBlt(out,x,y,w,h,work.dc,x,y,SRCCOPY);
    if(publish)frames.present(work,part);
}
void releaseSurfaces(){
    lastHead=-1; frameQueued=false;
    frames.clear();
    work.clear(); scaled.clear(); original.clear();
}
LRESULT CALLBACK paintProc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp,UINT_PTR id,DWORD_PTR){
    if(msg==WM_TIMER && wp==FrameBuffer::timer){frames.tick();return 0;}
    if(msg==WM_SIZE)frames.finish();
    if(afterPlayback && msg==afterPlayback){
        if(frameQueued && view==hwnd){
            frameQueued=false;
            playbackFrame();
        }
        return 0;
    }
    if(msg==WM_NCDESTROY){
        RemoveWindowSubclass(hwnd,paintProc,id);
        view=nullptr;
        releaseSurfaces();
        return DefSubclassProc(hwnd,msg,wp,lp);
    }
    // Protect the first movement as well as small exposed strips. The host
    // owns the scrollbar and the capture. Never consume its input messages.
    if(!painting && (msg==WM_HSCROLL || msg==WM_VSCROLL ||
             (msg==WM_NCLBUTTONDOWN && (wp==HTHSCROLL || wp==HTVSCROLL)))){
        painting=true;
        if(prepareCanvas(hwnd)){
            HDC dc=GetDC(hwnd);
            if(dc){
                frames.before(hwnd,dc,work,{0,0,work.w,work.h},true);
                ReleaseDC(hwnd,dc);
            }
        }
        painting=false;
    }
    if(msg==WM_ERASEBKGND && original.dc && work.dc)return 1;
    if(painting || (msg!=WM_PAINT && msg!=WM_PRINTCLIENT))
        return DefSubclassProc(hwnd,msg,wp,lp);
    RECT dirty={};
    if(msg==WM_PRINTCLIENT || wp) GetClientRect(hwnd,&dirty);
    else if(!GetUpdateRect(hwnd,&dirty,FALSE)) return DefSubclassProc(hwnd,msg,wp,lp);
    painting=true;
    HDC dc=wp ? (HDC)wp : GetDC(hwnd);
    if(!wp && msg==WM_PAINT && prepareCanvas(hwnd)){
        // REAPER captures the arrange view while turning an item's volume
        // knob. Each step repaints a wide strip only one track high, often
        // below the normal height threshold. Protect it from the first step.
        const bool rowDrag=GetCapture()==hwnd && (dirty.right-dirty.left)*3>=work.w;
        frames.before(hwnd,dc,work,dirty,rowDrag);
    }
    LRESULT r=DefSubclassProc(hwnd,msg,wp,lp);
    if(view==hwnd && IsWindow(hwnd) && dc)render(hwnd,dc,dirty,!wp);
    if(!wp && dc)ReleaseDC(hwnd,dc);
    painting=false;
    return r;
}
int attach(void* L,int index){
    if(painting || (script && L!=script))return 0;
    if(!owner){
        HWND child=nullptr;
        EnumThreadWindows(GetCurrentThreadId(),findView,(LPARAM)&child);
        if(!child)return 0;
        // Hold a module reference for exactly as long as the subclass is registered.
        if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,(LPCWSTR)&paintProc,&owner))return 0;
        if(!loadSource(index) || !SetWindowSubclass(child,paintProc,canvasID,0)){
            releaseSurfaces();
            HMODULE m=owner;owner=nullptr; FreeLibrary(m);return 0;
        }
        view=child;script=L;
        afterPlayback=RegisterWindowMessageW(L"MARINE.PocketStage.AfterPlayCursor.32");
    }else if(index!=choice && !loadSource(index))return 0;
    if(view)InvalidateRect(view,nullptr,FALSE);
    return 0;
}
int strength(void* L,int a){
    if(L==script && view){opacity=a; InvalidateRect(view,nullptr,FALSE);}
    return 0;
}
}
#define ENTRY(name) extern "C" __declspec(dllexport) int name(void* L)
// Only style the main window of this REAPER instance, on its own UI thread.
// Older Windows versions reject the two attributes and keep their original colors.
#include <dwmapi.h>
namespace stagecaption {
constexpr DWORD background=35, text=36;
HWND target=nullptr;
COLORREF savedBg=0xffffffffu, savedText=0xffffffffu;
bool valid(HWND h){
    return h && IsWindow(h) && GetWindowThreadProcessId(h,nullptr)==GetCurrentThreadId();
}
void restore(){
    if(valid(target)){
        DwmSetWindowAttribute(target,background,&savedBg,sizeof(savedBg));
        DwmSetWindowAttribute(target,text,&savedText,sizeof(savedText));
    }
    target=nullptr;
}
void apply(){
    HWND child=nullptr;
    EnumThreadWindows(GetCurrentThreadId(),findView,(LPARAM)&child);
    if(!child)return;
    HWND main=GetAncestor(child,GA_ROOT);
    if(!valid(main) || main==target)return;
    restore();
    // Some Windows builds expose caption colors only as setters.
    if(FAILED(DwmGetWindowAttribute(main,background,&savedBg,sizeof(savedBg))))savedBg=0xffffffffu;
    if(FAILED(DwmGetWindowAttribute(main,text,&savedText,sizeof(savedText))))savedText=0xffffffffu;
    target=main;
    COLORREF bg=bluePalette?RGB(10,21,42):RGB(20,24,38);
    COLORREF fg=bluePalette?RGB(228,241,255):RGB(234,230,245);
    if(FAILED(DwmSetWindowAttribute(main,background,&bg,sizeof(bg))) ||
       FAILED(DwmSetWindowAttribute(main,text,&fg,sizeof(fg))))restore();
}
}
static void selectNight(bool blue){
    if(bluePalette!=blue)stagecaption::restore();
    bluePalette=blue;
    stagecaption::apply();
}
ENTRY(NightCaption){(void)L;selectNight(false);return 0;}
ENTRY(BlueCaption){(void)L;selectNight(true);return 0;}
ENTRY(RestoreCaption){(void)L;bluePalette=false;stagecaption::restore();return 0;}

ENTRY(Midnight){return attach(L,4);}
ENTRY(Dim){return strength(L,15);}
ENTRY(Dusk){return strength(L,26);}
ENTRY(Glow){return strength(L,38);}
ENTRY(Stage){return attach(L,0);}
ENTRY(Wings){return attach(L,1);}
ENTRY(Sing){return attach(L,2);}
ENTRY(Wink){return attach(L,3);}
ENTRY(Soft){return strength(L,44);}
ENTRY(Normal){return strength(L,72);}
ENTRY(Bright){return strength(L,100);}
ENTRY(Detach){
    if(!owner || script!=L || painting)return 0;
    if(view && IsWindow(view)){
        if(!RemoveWindowSubclass(view,paintProc,canvasID))return 0;
        InvalidateRect(view,nullptr,FALSE);
    }
    view=nullptr;script=nullptr;releaseSurfaces();
    HMODULE m=owner;owner=nullptr;FreeLibrary(m);
    return 0;
}
#include "ruler_sky.h"
#include "deck_row.h"
#include "drop_overlay.h"
#include "piano_cursor.h"

// REAPER 7 also restores strips directly from its backing store when moving
// the play cursor. Those writes bypass WM_PAINT. Look for the actual themed
// play line on two scan lines, independent of tempo, zoom and DPI.
namespace {
int cursorColumn(HDC dc,int width,int height){
    if(width!=work.w || height!=work.h || !work.dc)return -1;
    if(!BitBlt(work.dc,0,0,width,1,dc,0,height/3,SRCCOPY) ||
       !BitBlt(work.dc,0,1,width,1,dc,0,2*height/3,SRCCOPY))return -1;
    GdiFlush();
    int single=-1;
    for(int x=0;x<width;++x){
        const auto color=work.data[x]&0xffffff;
        // DEBUT, MIDNIGHT, and the original yellow of older releases.
        if(color!=0xa9512d && color!=0xb59b63 && color!=0xf8ce22)continue;
        if((work.data[x+width]&0xffffff)!=color)continue;
        if(x==single+1 && single>=0)return single;
        single=x;
    }
    return single;
}
void repair(int head,int width,int height,HDC dc){
    // Only pixels whose native colours have reappeared are eligible.
    // Never copy a past image over media, the play line, or a changed edit.
    auto strip=[&](int x0,int x1){
        RECT r{max(0,x0),0,min(width,x1),height};
        if(r.right<=r.left)return;
        render(view,dc,r);
    };
    if(head<0)return;
    if(lastHead<0){
        // The first defer can arrive after playback has already advanced.
        strip(0,width);
    }else{
        // REAPER also clears the entire gap when looping back or seeking.
        strip(min(lastHead,head)-4,max(lastHead,head)+6);
    }
    lastHead=head;
}
void playbackFrame(){
    if(!view || painting || !scaled.dc || !IsWindowVisible(view) ||
       IsIconic(GetAncestor(view,GA_ROOT)))return;
    RECT client;
    if(!GetClientRect(view,&client) || client.right!=scaled.w || client.bottom!=scaled.h)return;
    painting=true;
    HDC dc=GetDC(view);
    if(dc){
        const int head=cursorColumn(dc,client.right,client.bottom);
        repair(head,client.right,client.bottom,dc);
        ReleaseDC(view,dc);
    }
    painting=false;
}
}
ENTRY(Playback){
    // A deferred Lua script runs before the host finishes its transport draw.
    // Queue a single callback on this same window, after the cursor restore.
    if(view && script==L && !painting && !frameQueued){
        frameQueued=afterPlayback && PostMessageW(view,afterPlayback,0,0);
        if(!frameQueued)playbackFrame();
    }
    return 0;
}
ENTRY(PlaybackEnd){
    if(view && script==L && !painting){
        lastHead=-1; frameQueued=false;
        InvalidateRect(view,nullptr,FALSE);
    }
    return 0;
}
