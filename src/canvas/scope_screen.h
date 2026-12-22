#pragma once
#include "scope_signal.h"
#include "scope_font.h"
#include <cstdio>
#include <string>

namespace marine_scope {
struct Box {
    int x=0,y=0,w=0,h=0,beam=0;
    bool fits() const { return w>=424 && h-beam>=140; }
    int scale() const { return std::min({3,w/410,(h-beam-1)/114}); }
    struct Key { int x,y,w,h; };
    Key zoomKey() const {
        const int s=scale();
        return {w-53*s,h-beam-1-17*s,38*s,16*s};
    }
};
// Layout in backing pixels. Mirror the variable-width star strip in
// night_transport.py. When there is no usable strip, stay inside arrange.
inline Box place(int x,int y,int width,int height,double scale,int barX=0,int barWidth=0,int barHeight=0) {
    scale=std::clamp(scale,1.,3.);
    int center=x+width/2,extra=0;
    int w=std::min(width-32,int(792*scale));
    if (barHeight>0) {
        double unit=barHeight/46.;
        int room=(int)(barWidth/unit);
        room-=room>=1660?1214:room>=1520?1098:room>=1140?720:648;
        int scene=room>=410?400:room>=234?224:room>=152?142:0;
        int slack=room-scene;
        int sky=slack>=890?880:slack>=550?540:slack>=310?300:slack>=156?146:0;
        int anchor=barX+barWidth-int((scene+sky*.5)*unit);
        if (sky>=300 && anchor>=x+w/2+16 && anchor<=x+width-w/2-16) {
            center=anchor;
            extra=barHeight/2;
        }
    }
    // Stay clear of the native scroll thumb when there is no sky to land on.
    int gutter=extra?0:int(18*scale);
    height-=gutter;
    int h=std::min(height-(height<255?10:28),int(278*scale));
    if (w<424 || h<168) return {};
    int beam=std::min(int(52*scale),h/6);
    return {std::clamp(center-w/2,x+16,x+width-w-16),y+height-h,w,h+extra,beam+extra};
}

using Color=uint32_t;
constexpr Color mint=0x86f1dc, iris=0xcbb2ff, ice=0xdce6ff, rose=0xff88ac, gold=0xf6d299;
inline Color mix(Color a,Color b,int k) {
    auto blend=[&](int s){return ((((a>>s)&255)*(255-k)+((b>>s)&255)*k)/255)<<s;};
    return blend(16)|blend(8)|blend(0);
}
inline std::string db(double value) {
    if (value<1e-6) return "-INF";
    char v[32]; std::snprintf(v,sizeof(v),"%.1f",20*std::log10(value));
    return v;
}

// Premultiplied BGRA for both Core Animation and UpdateLayeredWindow.
// Cache the glass, graticule and projector. Only the traces and readings change.
class Screen {
    int w=0,h=0,s=1,bottom=0,x0=0,x1=0,mid=0,amp=0,zoom=1;
    bool night=false;
    std::vector<Color> base;
    void dot(int x,int y,Color c,int a) {
        if ((unsigned)x>=(unsigned)w || (unsigned)y>=(unsigned)h || a<=0) return;
        auto& dst=pixels[y*w+x];
        if (a>=255) { dst=c|0xff000000u; return; }
        auto ch=[&](int k) { return ((((c>>k)&255)*a+((dst>>k)&255)*(255-a)+127)/255)<<k; };
        dst=((a+((dst>>24)*(255-a)+127)/255)<<24)|ch(16)|ch(8)|ch(0);
    }
    void block(int x,int y,int width,int height,Color c,int a=255) {
        for (int j=0;j<height;++j) for (int i=0;i<width;++i) dot(x+i,y+j,c,a);
    }
    void line(int ax,int ay,int bx,int by,Color c,int a) {
        bool steep=std::abs(by-ay)>std::abs(bx-ax);
        if (steep) { std::swap(ax,ay); std::swap(bx,by); }
        if (ax>bx) { std::swap(ax,bx); std::swap(ay,by); }
        int dx=std::max(1,bx-ax);
        for (int i=0;i<=bx-ax;++i) {
            double fy=ay+(by-ay)*i/(double)dx;
            int y=(int)std::floor(fy),k=int(a*(fy-y));
            if (steep) { dot(y,ax+i,c,a-k); dot(y+1,ax+i,c,k); }
            else { dot(ax+i,y,c,a-k); dot(ax+i,y+1,c,k); }
        }
    }
    void text(int x,int y,const std::string& str,Color c,int size=0,int align=0) {
        if (!size) size=s;
        x-=align*(int(str.size())*6-1)*size/2;
        for (char ch:str) {
            auto rows=glyph(ch);
            for (int j=0;j<7;++j) for (int i=0;i<5;++i)
                if ((rows[j]>>(4-i))&1) block(x+size*i,y+size*j,size,size,c);
            x+=6*size;
        }
    }
    void star(int x,int y,int r,Color c,int a) {
        for (int i=-r;i<=r;++i) {
            int k=a-(a-40)*std::abs(i)/r;
            dot(x+i,y,c,k); dot(x,y+i,c,k);
            if (std::abs(i)<=r/3) block(x-1,y+i,3,1,c,k/2);
        }
    }
    void wings(int x,int y,Color wing) {
        const int heart[]={54,127,127,62,28,8};
        for (int j=0;j<6;++j) for (int i=0;i<7;++i)
            if (heart[j]&(1<<i)) block(x+(i-3)*s,y+j*s,s,s,rose);
        for (int d:{-1,1}) for (int i=4;i<=14;++i) {
            int a=(i-4)/3,b=(i-4)/5;
            block(x+i*s*d,y+(2-a)*s,s,(4-b)*s,wing);
            block(x+i*s*d,y+(6-a-b)*s,s,s,iris);
        }
    }
    void background(Box box,bool dark) {
        w=box.w; h=box.h; bottom=h-box.beam-1; night=dark;
        s=box.scale();
        pixels.assign(w*h,0);
        int cx=w/2,cy=h-9*s;
        Color beam=dark?mint:0x6954c9;
        for (int y=bottom;y<cy;++y) {
            double t=(y-bottom)/double(cy-bottom);
            int radius=int((w*.46)*(1-t)+37*s*t);
            for (int x=-radius;x<=radius;++x) {
                double k=std::abs(x)/double(radius);
                int a=int((14+56*t*t)*(1-k*.5)+(k>.96?18:0));
                dot(cx+x,y,mix(beam,dark?iris:0xc24c86,127+x*127/radius),a);
            }
        }
        for (int d:{-1,1}) {
            line(cx+d*int(w*.46),bottom,cx+d*37*s,cy,beam,110);
            line(cx+d*int(w*.42),bottom,cx+d*25*s,cy,iris,75);
            line(cx+d*int(w*.18),bottom,cx+d*12*s,cy,ice,72);
            star(cx+d*55*s,cy-2*s,3*s,dark?gold:beam,235);
            star(cx+d*int(w*.225),bottom+(cy-bottom)/3,2*s,dark?ice:beam,168);
            star(cx+d*int(w*.15),bottom+(cy-bottom)*2/3,s,dark?rose:beam,198);
        }
        for (int j=6;j>=1;--j) block(cx-(38+j)*s,cy-j*s,(76+2*j)*s,(2*j)*s,beam,18);
        block(cx-38*s,cy-2*s,76*s,4*s,0x383859,225);
        block(cx-36*s,cy-s,72*s,2*s,beam);
        block(cx-20*s,cy-s,40*s,s,0xfff7ef);
        // Stepped corners and a thin spectral rim, matching the deck keys.
        for (int y=0;y<=bottom;++y) {
            int inset=std::max(0,6-std::min(y,bottom-y)/s)*s;
            bool head=y<21*s;
            Color glass=dark?mix(0x142037,0x29213e,210*y/bottom):mix(0x37335e,0x49416c,210*y/bottom);
            for (int x=inset;x<w-inset;++x) {
                bool rim=y<s || y>bottom-s || x<inset+s || x>=w-inset-s;
                if (rim || head) {
                    Color edge=mix(dark?0x70ddda:0x9885d9,dark?0xe08ab6:0xde719d,255*x/w);
                    Color header=mix(dark?0x203e59:0xe7e1ff,dark?0x563958:0xffe6ee,255*x/w);
                    dot(x,y,rim?edge:header,rim?228:244);
                } else dot(x,y,glass,night?205:219);
            }
        }
        wings(23*s,7*s,dark?ice:0x6d64a2);
        block(8*s,21*s,w-16*s,1,ice,106);
        block(8*s,bottom-19*s,w-16*s,1,ice,99);
        x0=37*s; x1=w-12*s;
        int top=29*s,low=bottom-36*s;
        mid=(top+low)/2; amp=(low-top)/2;
        for (int i=0;i<=20;++i) {
            int x=x0+(x1-x0)*i/20;
            block(x,mid-amp,1,2*amp+1,ice,i%2?28:57);
            block(x,mid-2*s,1,4*s+1,ice,188);
        }
        for (int i=-4;i<=4;++i) {
            int y=mid-i*amp/4;
            if (!(i%4)) block(x0,y,x1-x0+1,1,ice,i?84:148);
            else for (int x=x0;x<x1;x+=6*s) block(x,y,2*s,1,ice,i%2?38:98);
            if (!(i%2)) {
                const char *units[]={"1",".5",".25",".125"};
                int idx=(zoom==4?2:zoom==2?1:0)+(std::abs(i)==2);
                text(x0-5*s,y-3*s,i?std::string(i>0?"+":"-")+units[idx]:"0",ice,s,2);
                block(x0-2*s,y,3*s,1,ice,205);
            }
        }
        for (int x:{8*s,w-9*s}) star(x,bottom-8*s,3*s,gold,206);
        base=pixels;
    }
    void plot(const Trace& tr,bool right,Color c) {
        auto value=[&](size_t i){return right?tr.data[i].r:tr.data[i].l;};
        auto yy=[&](float v){return mid-std::clamp(v*zoom,-1.f,1.f)*amp;};
        int prevX=x0;
        float prevY=yy(value(0));
        // Keep local extrema in sample order when there are several samples
        // per pixel. A one-sample spike must survive a long timebase.
        for (size_t i=0,n=tr.data.size();i<n;) {
            auto xx=[&](size_t k){return x0+int(k*(x1-x0)/(n-1));};
            int x=xx(i);
            size_t lo=i,hi=i,j=i+1;
            for (;j<n && xx(j)==x;++j) {
                if (value(j)<value(lo)) lo=j;
                if (value(j)>value(hi)) hi=j;
            }
            for (auto k:{std::min(lo,hi),std::max(lo,hi),j-1}) {
                float y=yy(value(k));
                if (x!=prevX || y!=prevY) {
                    // Fractional Y avoids a stair-step on quiet signals.
                    int dx=x-prevX;
                    if (std::abs(y-prevY)<=dx) {
                        for (int j=1;j<=dx;++j) {
                            float v=prevY+(y-prevY)*j/dx;
                            int iy=int(v), u=int(180*(v-iy));
                            dot(prevX+j,iy-1,c,64-u/3);
                            dot(prevX+j,iy,c,245-u);
                            dot(prevX+j,iy+1,c,65+u);
                            dot(prevX+j,iy+2,c,u/3);
                        }
                    } else {
                        int a=int(prevY+.5f),b=int(y+.5f);
                        line(prevX-1,a,x-1,b,c,64);
                        line(prevX+1,a,x+1,b,c,64);
                        line(prevX,a,x,b,c,245);
                    }
                    prevX=x; prevY=y;
                }
            }
            for (auto v:{-value(lo),value(hi)}) {
                if (v>=1) block(x-s,mid-amp-4*s,2*s,3*s,rose);
                else if (v*zoom>1) dot(x,mid-amp-2*s,gold,225);
            }
            i=j;
        }
    }
public:
    std::vector<Color> pixels;
    void render(Box box,bool dark,const Trace& tr,int ms,int channel,bool hold,
                const std::string& source,const std::string& idle,int gain=1,bool stopped=false) {
        if (w!=box.w || h!=box.h || bottom!=box.h-box.beam-1 || night!=dark || zoom!=gain) {
            zoom=gain;
            background(box,dark);
        }
        else pixels=base;
        Color ink=dark?ice:0x4c4067, accent=dark?gold:0x963760;
        text(44*s,7*s,stopped?"STOPPED":"MARINE",stopped?accent:ink);
        text((stopped?90:84)*s,7*s,"// SCOPE",dark?0xf7bada:0xa23768);
        text(144*s,7*s,source,ink);
        if (w>465*s && tr.hz) text(244*s,7*s,std::to_string(tr.hz)+" HZ",ink);
        std::string mode=hold && !stopped?"HOLD":tr.trigger==1?"RISE L":tr.trigger==2?"RISE R":"FREE";
        int right=w-12*s;
        text(right-103*s,7*s,mode,accent,s,2);
        text(right-47*s,7*s,std::to_string(ms)+" MS",ink,s,2);
        for (int i=0;i<2;++i) {
            Color c=i?(dark?iris:0x8754a4):(dark?mint:0x13635c);
            if (channel && channel!=i+1) c=dark?0x887792:0xc29eb6;
            int xx=right-(33-i*20)*s;
            block(xx,8*s,5*s,5*s,c); text(xx+8*s,7*s,i?"R":"L",ink);
        }
        if (tr.trigger) {
            int x=x0+(x1-x0)/10;
            for (int y=mid-amp;y<mid+amp;y+=5*s) block(x,y,1,2*s,gold,152);
            for (int i=0;i<4*s;++i) block(x-i,mid-amp-i-1,2*i+1,1,gold);
        }
        for (int i=0;i<=5;++i) {
            int x=x0+(x1-x0)*i/5;
            text(x, bottom-30*s, std::to_string(ms*i/5)+(i==5?" MS":""),ice,s,i==5?2:1);
        }
        bool valid=idle.empty() && tr.data.size()>=2;
        if (valid) {
            if (channel!=1) plot(tr,true,iris);
            if (channel!=2) plot(tr,false,mint);
        } else if (idle!="STOPPED") {
            int hw=int(idle.size()*3+9)*s;
            block(w/2-hw,mid-8*s,2*hw,16*s,0x26253f,222);
            text(w/2,mid-3*s,idle,ice,s,1);
        }
        int y=bottom-13*s;
        text(17*s,y,"PEAK",ice);
        text(47*s,y,valid?db(tr.peak)+" DBFS":"--",tr.peak>=1?rose:mint);
        text(w*31/100,y,"RMS",ice);
        text(w*31/100+24*s,y,valid?db(tr.rms)+" DBFS":"--",gold);
        text(w*60/100,y,"CORR",ice);
        char v[24]; std::snprintf(v,sizeof(v),"%+.2f",tr.corr);
        text(w*60/100+30*s,y,valid && tr.stereo?v:"--",tr.corr<0?rose:iris);
        if (valid && tr.peak>=1) text(w-60*s,y,"0 DBFS",rose,s,2);
        // Same backing-pixel bounds for the key and its native hit target.
        auto k=box.zoomKey();
        Color edge=zoom>1?gold:iris,fill=zoom>1?0x564059:0x3b3864;
        for (int j=0;j<16;++j) {
            int cut=std::max(0,2-std::min(j,15-j))*s;
            block(k.x+cut,k.y+j*s,k.w-2*cut,s,edge);
            if (j>0 && j<15) block(k.x+cut+s,k.y+j*s,k.w-2*cut-2*s,s,fill);
        }
        text(k.x+8*s,y,std::to_string(zoom)+"X",zoom>1?gold:ice);
        for (int j=-3;j<=3;++j)
            block(k.x+(28-std::abs(j))*s,y+(3+j)*s,2*s,s,edge);
    }
    void reset() { *this=Screen{}; }
};
}
