#pragma once
// Transient arrange overlay. Screen hit testing must continue to see REAPER,
// including while a snap position stays still underneath the pointer.
namespace dropview {
static void *client;
static HWND parent,window;
static Surface bitmap;
constexpr int bins=192, header=33;
static unsigned char packet[header+bins],wave[bins];
static int used;
static bool hasWave;
static void clear(){
    if(window && IsWindow(window) && GetParent(window)==parent &&
       GetWindowThreadProcessId(window,nullptr)==GetCurrentThreadId())DestroyWindow(window);
    bitmap.clear();
    parent=window=nullptr;
    client=nullptr;
    hasWave=false;
}
static int coordinate(int i){
    uint32_t v=0;
    for(int k=i;k<i+8;++k)v=(v<<4)|packet[k];
    return static_cast<int32_t>(v);
}
static uint32_t color(int hex,int alpha){
    auto channel=[&](int shift){return (((hex>>shift)&255)*alpha+127)/255;};
    return (uint32_t(alpha)<<24)|(channel(16)<<16)|(channel(8)<<8)|channel(0);
}
static void paint(){
    if(used!=header && used!=header+1 && used!=header+bins){clear();return;}
    if(used>header){
        hasWave=used==header+bins;
        if(hasWave)std::copy_n(packet+header,bins,wave);
    }
    if(!parent)EnumThreadWindows(GetCurrentThreadId(),findView,(LPARAM)&parent);
    RECT rc{};
    if(!parent || !GetClientRect(parent,&rc) || !IsWindowVisible(parent)){clear();return;}
    const int l=coordinate(0),t=coordinate(8),r=coordinate(16),b=coordinate(24);
    if(l>=r || t>=b || l>=rc.right || r<=0 || t>=rc.bottom || b<=0){clear();return;}
    const int x=max(0,l),y=max(0,t),w=min(int(rc.right),r)-x,h=min(int(rc.bottom),b)-y;
    if(!bitmap.resize(w,h)){clear();return;}
    const bool dark=packet[32]!=0;
    const uint32_t body=dark ? color(0x305668,176) : color(0xdaedff,187);
    const uint32_t edge=dark ? color(0x79e7d3,250) : color(0x514398,247);
    const uint32_t ink=dark ? color(0xb0f4ed,224) : color(0x6353ad,209);
    const uint32_t marker=dark ? color(0xffce9d,255) : color(0xc73467,255);
    const int border=h>=42 ? 2 : 1;
    const double span=double(r)-l;
    const int middle=h/2;
    std::fill_n(bitmap.data,w*h,body);
    for(int i=0;i<w;++i){
        const int a=x+i-l;
        if(hasWave && h>=9 && (w<120 || a%4!=3)){
            const int k=min(bins-1,int(a*bins/span));
            const int end=min(bins,max(k+1,int((a+1.)*bins/span)));
            const int peak=*std::max_element(wave+k,wave+end);
            const int radius=(h-7)*peak/39;
            for(int j=middle-radius;j<=middle+radius;++j)bitmap.data[j*w+i]=ink;
        }
        for(int j=0;j<border;++j)bitmap.data[j*w+i]=bitmap.data[(h-1-j)*w+i]=edge;
        if(a<3 || r-(x+i)<=border){
            for(int j=0;j<h;++j)bitmap.data[j*w+i]=a<3 ? marker : edge;
        }else if(a<11 && a<h){
            for(int j=0;j<min(h,11-a);++j)bitmap.data[j*w+i]=marker;
        }
    }
    if(!window){
        const DWORD flags=WS_EX_LAYERED|WS_EX_TRANSPARENT|WS_EX_NOACTIVATE|WS_EX_NOPARENTNOTIFY;
        window=CreateWindowExW(flags,L"STATIC",L"MARINE sample preview",WS_CHILD|SS_BITMAP,
                               x,y,w,h,parent,nullptr,GetModuleHandleW(nullptr),nullptr);
    }
    POINT src{};
    SIZE size{w,h};
    BLENDFUNCTION blend{AC_SRC_OVER,0,255,AC_SRC_ALPHA};
    if(!window || !UpdateLayeredWindow(window,nullptr,nullptr,&size,bitmap.dc,&src,0,&blend,ULW_ALPHA) ||
       !SetWindowPos(window,HWND_TOP,x,y,w,h,SWP_NOACTIVATE|SWP_SHOWWINDOW))clear();
}
}
ENTRY(DropBegin){
    if(!dropview::client || dropview::client==L){dropview::used=0;dropview::client=L;}
    return 0;
}
#define DROP_DIGIT(d) ENTRY(Drop##d){ \
    if(dropview::client==L && dropview::used<int(sizeof dropview::packet)) \
        dropview::packet[dropview::used++]=0x##d; \
    return 0; }
DROP_DIGIT(0) DROP_DIGIT(1) DROP_DIGIT(2) DROP_DIGIT(3)
DROP_DIGIT(4) DROP_DIGIT(5) DROP_DIGIT(6) DROP_DIGIT(7)
DROP_DIGIT(8) DROP_DIGIT(9) DROP_DIGIT(A) DROP_DIGIT(B)
DROP_DIGIT(C) DROP_DIGIT(D) DROP_DIGIT(E) DROP_DIGIT(F)
#undef DROP_DIGIT
ENTRY(DropPaint){if(dropview::client==L)dropview::paint();return 0;}
ENTRY(DropHide){if(dropview::client==L)dropview::clear();return 0;}
