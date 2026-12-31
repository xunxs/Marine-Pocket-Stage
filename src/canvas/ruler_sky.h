// REAPERTimeDisplay. Native hit testing, markers, text, ticks, loop and cursor are kept.
// The header is rasterised once per resize or mode change. No per-frame asset I/O.
#pragma once
#include <cmath>
namespace ribbon {
constexpr UINT_PTR ident=0x4d535432;
HWND ruler=nullptr;
HMODULE pin=nullptr;
void* actor=nullptr;
bool night=false, blue=false;
bool quiet=false, busy=false;
Surface art, sample;
FrameBuffer presentation(&frames);
int divide=-1;
inline bool upper(unsigned c) {
    c&=0xffffff;
    return c==0x213a51 || c==0x36304d || c==0x493759 || c==0xf7bdd3 || c==0xffd4e2 || c==0xfbc9dc;
}
struct Glyph { unsigned char rows[7]; };
Glyph letter(char c) { // 5 x 7 subset of pxfont.py
    switch(c) {
      case 'M': return Glyph{{17,27,21,21,17,17,17}};
      case 'A': return Glyph{{14,17,17,31,17,17,17}};
      case 'R': return Glyph{{30,17,17,30,20,18,17}};
      case 'I': return Glyph{{31,4,4,4,4,4,31}};
      case 'N': return Glyph{{17,25,21,19,17,17,17}};
      case 'E': return Glyph{{31,16,16,30,16,16,31}};
      case 'P': return Glyph{{30,17,17,30,16,16,16}};
      case 'O': return Glyph{{14,17,17,17,17,17,14}};
      case 'C': return Glyph{{14,17,16,16,16,17,14}};
      case 'K': return Glyph{{17,18,20,24,20,18,17}};
      case 'S': return Glyph{{15,16,16,14,1,1,30}};
      case 'T': return Glyph{{31,4,4,4,4,4,4}};
      case 'G': return Glyph{{14,17,16,23,17,17,15}};
      case '/': return Glyph{{1,1,2,4,8,16,16}};
      case 'V': return Glyph{{17,17,17,17,17,10,4}};
      default: return Glyph{};
    }
}
struct Sky {
    int w,h;
    void dot(int x,int y,unsigned color,unsigned a=256){
        if(x<0 || x>=w || y<0 || y>=h)return;
        auto &p=art.data[y*w+x]; p=blend(color,p,a);
    }
    void box(int x,int y,int dx,int dy,unsigned c,int a=256){
        for(int i=0;i<dx;i++)for(int j=0;j<dy;j++)dot(x+i,y+j,c,a);
    }
    void text(int x,int y,const char* s,int k,unsigned c,int a) {
        for(;*s;++s){
            auto g=letter(*s);
            for(int j=0;j<7;++j)for(int i=0;i<5;++i)
                if(g.rows[j]&(16>>i))box(x+i*k,y+j*k,k,k,c,a);
            x+=(*s==' '?3:6)*k;
        }
    }
    void star(int x,int y,int rad,int a) {
        box(x-rad,y,2*rad+1,1,0xfffaff,a); box(x,y-rad,1,2*rad+1,0xfffaff,a);
        if(rad>=3)box(x-1,y-1,3,3,0xfff5ff,a/2);
        if(rad>3){ dot(x,y,0xffefac); dot(x,y+1,0xffefac); dot(x,y-1,0xffefac); }
    }
    void heart(int x,int y,int k,unsigned c,int a){
        static constexpr int pix[]={54,127,127,62,28,8};
        for(int j=0;j<6;++j)for(int i=0;i<7;++i)
            if(pix[j]&(1<<i))box(x+i*k,y+j*k,k,k,c,a);
    }
    void charm(int x,int y,int k){
        static constexpr const char* feather[]={
          ".........ooo",".......oowwo",".....oowwwso","...oowwwsso.",".oowwwwsswo.",
          "owwwsswwwso.","owwwwwssso..",".osssswwwo..","..owwwsso...","...ooooo...."};
        for(int j=0;j<10;++j) for(int i=0;i<12;++i){
            char t=feather[j][i]; if(t=='.')continue;
            unsigned c=t=='o'?0x8869bf:(t=='w'?0xfffdfd:0xeadfff);
            box(x+(i+3)*k,y+j*k,k,k,c);
            box(x-(i+4)*k,y+j*k,k,k,c);
        }
        heart(x-3*k,y+3*k,k,0xbf568b,256);
        heart(x-3*k,y+2*k,k,0xff95b2,256);
        box(x-2*k,y+3*k,k,k,0xfff8fc);
    }
    void clouds(int cx,int rad,int layer){
        int r=std::min(rad,h*3/5);
        for(int d=-r*2;d<=r*2;d++){
            int n=int(std::sqrt(r*r-0.25*d*d))-r/4-layer*2;
            if(n<=0)continue;
            box(cx+d,h-n-1,1,n,0xffe6f9,night?(layer?24:16):(layer?64:37));
            dot(cx+d,h-n-1,0xfff6ff,night?(layer?68:85):(layer?138:185));
        }
    }
    unsigned background(int x,int y) const {
        // Preserve the flat field behind native marker and tempo captions.
        if(quiet){
            if(blue){
                unsigned grad=x*10<w*6?blend(0x284887,0x0f527f,x*2560/(6*w)):blend(0x673e78,0x284887,(10*x-6*w)*256/(4*w));
                return blend(0x0c1a38,grad,80);
            }
            if(night){
                unsigned grad=x*10<w*6?blend(0x504680,0x214c68,x*2560/(6*w)):blend(0x884469,0x504680,(10*x-6*w)*256/(4*w));
                return blend(0x1e2036,grad,110);
            }
            unsigned grad=blend(0xfff2fa,blend(0x7c78d7,0xdf5d94,x*256/w),179);
            return blend(0xffd5f4,grad,(h-y)*18/h);
        }
        // Two shallow planes near the ends echo the static track headers.
        unsigned left=blue?0x13466f:night?0x2b4155:0xce4e87, middle=blue?0x263f74:night?0x423e58:0xa270c6;
        unsigned right=blue?0x503760:night?0x584053:0x637fd9;
        unsigned ramp=x*2<w?blend(middle,left,512*x/w):blend(right,middle,256*(2*x-w)/w);
        int plane=x+3*y/4;
        int lift=plane<w/7 || plane>w-w/8 ? 17 : 0;
        if(plane<w/19 || plane>w-w/19)lift=5;
        return blend(blue?0x9fd7ff:night?0xadc3d8:0xffeffd,ramp,lift+(h-y)*14/h);
    }
    void bake(int height){
        // Match the raspberry to periwinkle title bar of the dock.
        int mid=h/2;
        for(int x=0;x<w;++x) {
            for(int y=0;y<height;++y){
                unsigned val;
                if(y<h) val=background(x,y);
                else {
                    int q=y-h;
                    val=blue?blend(0x112544,0x1c385e,std::min(245,q*9)):
                              night?blend(0x25283b,0x363b53,std::min(245,q*9)):
                              blend(0x535b9b,0x6c67ac,std::min(238,q*7));
                    if(q==0)val=blue?0x3f6f9e:night?0x56648e:0x908fcc;
                    if(q==1)val=blue?0x112b4d:night?0x293452:0x615f9e;
                }
                art.data[y*w+x]=val;
            }
        }
        if(h<3)return;
        if(h>=12) {
            int start=quiet?0:(w>460?235:115);
            for(int b=start;b<w+130;b+=452) {
                clouds(b+24,12,0); clouds(b+74,24,0); clouds(b+129,15,0);
                clouds(b+294,13,0); clouds(b+329,21,0); clouds(b+361,11,0);
                clouds(b+38,13,1); clouds(b+89,19,1); clouds(b+140,12,1);
                clouds(b+271,11,1); clouds(b+308,19,1); clouds(b+363,14,1);
                star(b+16,h/3,3,150); star(b+99,h/3,2,210);
                star(b+153,h*2/3,3,236); star(b+327,h/4,4,231);
                star(b+341,h/3,1,172); star(b+382,h/2,2,238);
                heart(b+63,h/5,1,0xfff2fa,104);
                heart(b+274,h/3,1,0xfff2fa,112);
                for(int j=0;j<8;++j) dot(b+(j*73+27)%439,3+(j*29)%std::max(1,h-7),0xfff1fa,166);
            }
        }
        if(!quiet && h>=12 && w>=150) {
            // Let the feathers, flanking sparkles and end lights breathe.
            for(int x=0;x<w;++x){
                int fade=0;
                if(w>640)fade=std::clamp((99-std::abs(x-w/2))*6,0,256);
                if(w>365)fade=std::max(fade,std::clamp((x-w+160)*6,0,256));
                if(fade)for(int y=0;y<h;++y)dot(x,y,background(x,y),fade);
            }
            int k=h>=23?2:1, ty=mid-7*k/2, s=k==2?16:10;
            int badge=mid-s/2;
            box(10,badge+1,s,s,0x9c598c,194);
            box(10,badge,s,s,0xd59247); box(11,badge+1,s-2,s-2,0xffd242);
            box(11,badge+1,s-2,2,0xffec87); box(11,badge+s-3,s-2,2,0xefad30);
            heart(10+(s-7)/2,mid-3,1,0xa2446a,256);
            text(16+s,ty+2,"MARINE",k,0x753570,122);
            text(16+s,ty,"MARINE",k,0xfffefd,256);
            if(w>460) {
                int xx=16+s+36*k+6;
                text(xx,mid-2,"// POCKET STAGE",1,0x864b83,131);
                text(xx,mid-3,"// POCKET STAGE",1,0xfffdfd,248);
            }
            if(w>640){
                int cx=w/2, scale=h>=32?2:1;
                charm(cx,mid-5*scale,scale);
                for(int sign:{-1,1}){
                    int base=16*scale+5;
                    for(int j=0;j<54;++j){
                        dot(cx+sign*(base+12+j),mid,0xffecfb,175-j*3);
                        if(j%5==0)dot(cx+sign*(base+14+j),mid+3,0xffecfb,103-j);
                    }
                    star(cx+sign*(base+4),mid,3,252);
                }
            }
            if(w>365){
                const int bars[]={2,5,8,5,3,7,11,7,4,2,5,7,4,2};
                for(int i=0;i<14;++i){
                    int t=std::min(h/2-3,bars[i]);
                    for(int j=-t;j<=t;j+=2)box(w-106+i*4,mid+j,3,1,0xffefff,172);
                }
                for(int j=0;j<3;++j){
                    unsigned c[]={0xff9dbf,0xffdd60,0x96f4e3};
                    box(w-39+j*9,mid-2,6,6,0x67529c,167);
                    box(w-39+j*9,mid-3,6,5,c[j]);box(w-39+j*9,mid-3,6,1,0xfffdfa,190);
                }
            }
        }
        box(0,0,w,1,0x9d80ba); box(1,1,w-2,1,0xfff5fd,night?67:220);
        box(1,2,w-2,2,0xffebff,42);
        box(0,h-2,w,1,0xffeefc,night?48:165); box(0,h-1,w,1,0xa384bd);
        box(0,1,1,h-2,0xa885bc); box(w-1,1,1,h-2,0x9986c9);
    }
};
void draw(HWND hwnd,HDC dc,RECT dirty,bool publish){
    RECT client,r;
    if(!dc || !GetClientRect(hwnd,&client) || !IntersectRect(&r,&client,&dirty))return;
    int w=client.right,h=client.bottom,dx=r.right-r.left,dy=r.bottom-r.top;
    if(w<96 || h<15 || h>768 || w>8192)return;
    bool resized=art.w!=w || art.h!=h;
    if(!sample.resize(w,h) || !art.resize(w,h))return;
    // Keep the patch at its client coordinates for partial DComp uploads.
    if(!BitBlt(sample.dc,r.left,r.top,dx,dy,dc,r.left,r.top,SRCCOPY)){
        if(publish)presentation.finish();
        return;
    }
    GdiFlush();
    // Read the actual boundary from the first row of measure colour. Both empty
    // and collapsed lane configurations work without assuming a fixed ruler height.
    int edge=resized?-1:divide;
    bool previousNight=night,previousBlue=blue;
    if(!r.top && dy>=h-1){
        for(int y=0;y<dy;++y){
            int hits=0;
            auto row=sample.data+y*w+r.left;
            for(int x=0;x<dx;++x) {
                auto v=row[x]&0xffffff;
                if(v==0x1a3458 || v==0x444f84){hits++;night=true;blue=true;}
                else if(v==0x303653 || v==0x61537a){hits++;night=true;blue=false;}
                else if(v==0x7767ae || v==0xac75ad){hits++;night=false;blue=false;}
            }
            if(hits>dx/3){ edge=y; break; }
        }
    }
    if(edge<0) {
        if(publish)presentation.finish();
        if(resized && dy<h)InvalidateRect(hwnd,nullptr,FALSE);
        divide=-1;
        return;
    }
    if(resized || divide!=edge || previousNight!=night || previousBlue!=blue){
        divide=edge;
        Sky{w,edge}.bake(h);
    }
    bool change=false;
    for(int j=0;j<dy;j++){
        auto dst=sample.data+(r.top+j)*w+r.left;
        auto src=art.data+(r.top+j)*w+r.left;
        for(int i=0;i<dx;i++){
            bool onTop=(j+r.top<divide);
            if(onTop ? !upper(dst[i]) : (dst[i]&0xffffff)!=(blue?0x1a3458u:night?0x303653u:0x7767aeu))continue;
            dst[i]=src[i]; change=true;
        }
    }
    if(change)BitBlt(dc,r.left,r.top,dx,dy,sample.dc,r.left,r.top,SRCCOPY);
    if(publish)presentation.present(sample,r);
}
void clear(){presentation.clear(); art.clear(); sample.clear(); divide=-1;}
LRESULT CALLBACK paint(HWND hwnd,UINT m,WPARAM wp,LPARAM lp,UINT_PTR id,DWORD_PTR){
    if(m==WM_NCDESTROY){
        RemoveWindowSubclass(hwnd,paint,id); ruler=nullptr; clear();
        return DefSubclassProc(hwnd,m,wp,lp);
    }
    if(m==WM_TIMER && wp==FrameBuffer::timer){presentation.tick();return 0;}
    if(m==WM_SIZE)presentation.finish();
    if(m==WM_ERASEBKGND && art.dc && divide>=0)return 1;
    if(busy || (m!=WM_PAINT && m!=WM_PRINTCLIENT))return DefSubclassProc(hwnd,m,wp,lp);
    RECT r={};
    if(m==WM_PRINTCLIENT || wp)GetClientRect(hwnd,&r);
    else if(!GetUpdateRect(hwnd,&r,FALSE))return DefSubclassProc(hwnd,m,wp,lp);
    busy=true;
    HDC dc=wp?(HDC)wp:GetDC(hwnd);
    bool publish=!wp && m==WM_PAINT;
    RECT client;
    // Hold the last complete frame during native painting. A resize or the
    // first paint has no complete frame yet. Printing stays on its supplied DC.
    if(publish && divide>=0 && GetClientRect(hwnd,&client) &&
       client.right==sample.w && client.bottom==sample.h)
        presentation.before(hwnd,dc,sample,r);
    auto result=DefSubclassProc(hwnd,m,wp,lp);
    if(ruler==hwnd && IsWindow(hwnd) && dc)draw(hwnd,dc,r,publish);
    if(!wp && dc)ReleaseDC(hwnd,dc);
    busy=false;
    return result;
}
int stop(void* L){
    if(busy || !pin || L!=actor)return 0;
    if(ruler && IsWindow(ruler)){
        if(!RemoveWindowSubclass(ruler,paint,ident))return 0;
        InvalidateRect(ruler,nullptr,FALSE);
    }
    clear(); actor=nullptr; ruler=nullptr;
    auto mod=pin;pin=nullptr;FreeLibrary(mod);
    return 0;
}
int start(void* L,bool soft){
    if(busy || (actor && actor!=L))return 0;
    if(!pin){
        HWND track=nullptr;
        EnumThreadWindows(GetCurrentThreadId(),findView,(LPARAM)&track);
        if(!track)return 0;
        HWND wnd=GetDlgItem(GetParent(track),1005);
        if(!wnd || GetWindowThreadProcessId(wnd,nullptr)!=GetCurrentThreadId())return 0;
        wchar_t cl[80]={};GetClassNameW(wnd,cl,80);
        if(wcscmp(cl,L"REAPERTimeDisplay"))return 0;
        if(!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,(LPCWSTR)&paint,&pin))return 0;
        if(!SetWindowSubclass(wnd,paint,ident,0)){
            auto mod=pin;pin=nullptr;FreeLibrary(mod);return 0;
        }
        actor=L;ruler=wnd;
    }
    quiet=soft; divide=-1;
    if(ruler)InvalidateRect(ruler,nullptr,FALSE);
    return 0;
}
}
ENTRY(Ruler){return ribbon::start(L,false);}
ENTRY(RulerQuiet){return ribbon::start(L,true);}
ENTRY(RulerOff){return ribbon::stop(L);}
