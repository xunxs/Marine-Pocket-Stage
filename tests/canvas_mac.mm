// Disposable Cocoa host for the real universal plugin. No REAPER installation needed.
#import <Cocoa/Cocoa.h>
#import <QuartzCore/QuartzCore.h>
#include <cassert>
#include <cstring>
#include <dlfcn.h>

struct Host { int version; void *window; int (*reg)(const char *,void *); void *(*get)(const char *); };
static NSView *mainView;
static const char *root;
static void *(*script)(void **,int);
static int (*set)(int,int);
static int (*drop)(int,int,int,int,int,const char *);
static int nread;
struct Entry { struct { unsigned char flags; unsigned short key,id; } accel; const char *desc; };
static bool (*hook)(int,int);
static bool registered, running;
static int calls,requests;
static double top=50, start=0;
static int rev=0;
static int registration(const char *name,void *ptr) {
    if (!strcmp(name,"command_id")) {
        assert(!strcmp((char *)ptr,"MARINEPOCKETSTAGE")); return 53000;
    }
    if (!strcmp(name,"hookcommand")) hook=(decltype(hook))ptr;
    if (!strcmp(name,"-hookcommand")) hook=nullptr;
    if (!strcmp(name,"gaccel_global")) {
        auto a=(Entry *)ptr;
        assert(a->accel.flags==13 && a->accel.key=='P' && a->accel.id==53000);
        registered=true;
    }
    if (!strcmp(name,"-gaccel_global")) registered=false;
    if (!strcmp(name,"APIvararg_MarineCanvas_Set")) script=(decltype(script))ptr;
    if (!strcmp(name,"API_MarineCanvas_Set")) set=(decltype(set))ptr;
    if (!strcmp(name,"-API_MarineCanvas_Set")) set=nullptr;
    if (!strcmp(name,"API_MarineCanvas_Drop")) drop=(decltype(drop))ptr;
    if (!strcmp(name,"-API_MarineCanvas_Drop")) drop=nullptr;
    return 1;
}
static void *get(const char *name) {
#define API(n,func) if (!strcmp(name,n)) return (void *) +func
    API("GetMainHwnd",[](){return (__bridge void *)mainView;});
    API("GetResourcePath",[](){return root;});
    API("GetExtState",[](const char *,const char *){return running?"1":"";});
    API("SetExtState",[](const char *,const char *key,const char *v,bool persist){
        assert(!strcmp(key,"deckRequest") && !strcmp(v,"toggle") && !persist); ++requests;
    });
    API("file_exists",[](const char *file){return strstr(file,"/MarineVSTAGE/MARINE_VSTAGE_Panel.lua")!=nullptr;});
    API("AddRemoveReaScript",[](bool add,int sec,const char *,bool commit){assert(add && !sec && commit);return 53123;});
    API("Main_OnCommand",[](int cmd,int){assert(cmd==53123);++calls;});
    API("GetSet_ArrangeView2",[](void *,bool write,int,int,double *a,double *b){assert(!write);*a=start;*b=start+10;});
    API("GetHZoomLevel",[](){return 100.;});
    API("EnumProjects",[](int,char *,int){return (void *)10;});
    API("GetProjectStateChangeCount",[](void *){return rev;});
    API("CountTracks",[](void *){return 1;});
    API("GetTrack",[](void *,int){return (void *)11;});
    API("GetMediaTrackInfo_Value",[](void *,const char *k){return !strcmp(k,"I_TCPY")?top:60.;});
    API("CountTrackMediaItems",[](void *){return 2;});
    API("GetTrackMediaItem",[](void *,int i){++nread;return (void *)(intptr_t)(i+1);});
    API("GetMediaItemInfo_Value",[](void *p,const char *k){
        if (!strcmp(k,"D_POSITION")) return double((intptr_t)p);
        if (!strcmp(k,"D_LENGTH")) return 3.;
        return !strcmp(k,"I_LASTH")?50.:5.;
    });
    return nullptr;
}
int main(int argc,char **argv) {
    @autoreleasepool {
        assert(argc==3);
        root=argv[2];
        [NSApplication sharedApplication];
        mainView=[[NSView alloc] initWithFrame:NSMakeRect(0,0,1000,380)];
        NSWindow *window=[[NSWindow alloc] initWithContentRect:mainView.bounds styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
        window.contentView=mainView;
        NSControl *surface=[[NSControl alloc] initWithFrame:mainView.bounds];
        [mainView addSubview:surface];
        void *lib=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);
        if (!lib) { fprintf(stderr,"%s\n",dlerror());return 2; }
        auto entry=(int(*)(void *,Host *))dlsym(lib,"ReaperPluginEntry");
        Host host{0x20e,(__bridge void *)mainView,registration,get};
        assert(entry && entry(nullptr,&host) && set && script);
        assert(registered && hook && !hook(40078,0));
        assert(hook(53000,0) && calls==1);
        running=true;
        assert(hook(53000,0) && calls==1 && requests==1);
        printf("PASS Pocket Stage action, open and toggle\n");
        assert(set(1,17)==-1 && !surface.subviews.count);
        surface.tag=1000;
        char wave[193]={};
        memset(wave,'B',192);
        assert(drop && drop(-20,40,120,120,1,wave)==1);
        assert(surface.subviews.count==1 && surface.subviews.lastObject.frame.size.width==120);
        assert([surface hitTest:NSMakePoint(40,300)]==surface);
        assert(drop(300,120,530,200,0,"")==1 && surface.subviews.count==1);
        assert(drop(0,0,0,0,0,"")==0 && !surface.subviews.count);
        for (int i=1;i<=5;i++) {
            void *args[]={(void *)(intptr_t)i,(void *)10};
            assert((intptr_t)script(args,2)==1);
            assert(surface.subviews.count==1);
            NSView *v=surface.subviews.firstObject;
            assert([v hitTest:NSMakePoint(40,50)]==nil);
            assert([surface hitTest:NSMakePoint(40,50)]==surface);
            CALayer *layer=v.layer.sublayers.firstObject;
            assert(layer.contents && fabs(layer.opacity-.1)<.001);
            auto cut=(CAShapeLayer *)layer.mask;
            assert(CGPathContainsPoint(cut.path,nullptr,CGPointMake(55,80),true));
            assert(!CGPathContainsPoint(cut.path,nullptr,CGPointMake(225,80),true));
            unsigned char pixels[4*400*152]={};
            auto cs=CGColorSpaceCreateDeviceRGB();
            auto ctx=CGBitmapContextCreate(pixels,400,152,8,400*4,cs,kCGImageAlphaPremultipliedLast);
            CGContextScaleCTM(ctx,.4,.4);
            [layer renderInContext:ctx];
            int filled=0;
            for (int p=0;p<400*152;p++) if (pixels[p*4+3]>0) ++filled;
            assert(filled>48000 && filled<60000);
            CGContextRelease(ctx); CGColorSpaceRelease(cs);
            printf("PASS image %d, rendered %d pixels, mask and click-through\n",i,filled);
        }
        assert(nread==2);
        top=140; start=1;
        assert(set(5,15)==1 && nread==4);
        CALayer *layer=surface.subviews.firstObject.layer.sublayers.firstObject;
        assert(!CGPathContainsPoint(((CAShapeLayer *)layer.mask).path,nullptr,CGPointMake(20,170),true));
        surface.frame=NSMakeRect(0,0,800,260);
        assert(set(5,6)==1 && layer.frame.size.width==800);
        assert(!set(0,0) && !surface.subviews.count);
        root="/nonexistent/marine-test";
        assert(set(5,10)==-2 && !surface.subviews.count);
        assert(entry(nullptr,nullptr)==0 && !set && !drop);
        assert(!registered && !hook);
        puts("PASS cached geometry, overlapping items, scrolling, resize, detach, missing image, unload");
    }
}
