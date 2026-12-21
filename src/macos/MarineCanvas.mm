// macOS REAPER extension. ReaScript calls this on the UI thread, never on the audio thread.
// Only the public REAPER plugin ABI and Cocoa are used. No access to other apps or windows.
#import <Cocoa/Cocoa.h>
#import <QuartzCore/QuartzCore.h>
#include <algorithm>
#include <cmath>
#include <vector>
#include "../canvas/deck_action.h"

// Prefix of reaper_plugin_info_t in Cockos' SDK, sdk/reaper_plugin.h.
struct MarineHost {
    int version;
    void *mainWindow;
    int (*reg)(const char *, void *);
    void *(*function)(const char *);
};

@interface MarineStageCanvasView : NSView
@end
@implementation MarineStageCanvasView
- (BOOL)isOpaque { return NO; }
- (BOOL)isFlipped { return YES; }
- (NSView *)hitTest:(NSPoint)p { return nil; }
- (BOOL)acceptsFirstResponder { return NO; }
- (BOOL)isAccessibilityElement { return NO; }
@end

namespace {
using Handle = void *;
static int (*reg)(const char *, void *);
static Handle (*mainWindow)();
static const char *(*resourcePath)();
static void (*arrangeRange)(Handle,bool,int,int,double*,double*);
static double (*zoom)();
static int (*revision)(Handle);
static int (*tracks)(Handle);
static Handle (*trackAt)(Handle,int);
static double (*trackValue)(Handle,const char *);
static int (*items)(Handle);
static Handle (*itemAt)(Handle,int);
static double (*itemValue)(Handle,const char *);
static Handle (*currentProject)(int,char*,int);

static MarineStageCanvasView *view;
static CALayer *picture;
static int currentArt;
static double lastStart, lastZoom;
static CGSize lastSize;
static int lastRevision;
static Handle lastProject;
struct Row {
    Handle track;
    int top, height;
    bool operator==(const Row &b) const {
        return track==b.track && top==b.top && height==b.height;
    }
};
static std::vector<Row> visible;
static void detach() {
    [view removeFromSuperview];
    picture=nil;
    view=nil;
    currentArt=0;
    lastSize=CGSizeZero;
    visible.clear();
}

// SWELL's GetDlgItem(main, 1000) is the arrange view. Limit the search to
// the main view's immediate children and their standard scroll containers.
static NSView *arrangeView() {
    id main=(__bridge id)mainWindow();
    if ([main isKindOfClass:NSWindow.class]) main=[(NSWindow *)main contentView];
    if (![main isKindOfClass:NSView.class]) return nil;
    for (NSView *child in [(NSView *)main subviews]) {
        if (child.tag==1000) return child;
        NSView *doc=nil;
        if ([child isKindOfClass:NSScrollView.class]) doc=[(NSScrollView *)child documentView];
        if ([child isKindOfClass:NSClipView.class]) doc=[(NSClipView *)child documentView];
        if (doc.tag==1000) return doc;
    }
    return nil;
}

// Keep the layer out of media rectangles. Merge overlaps in each item lane,
// so overlapping takes do not open a window through the even-odd mask.
static void maskItems(CGSize sz) {
    Handle project=currentProject(-1,nullptr,0);
    int rev=revision(project);
    double start=0,end=0, scale=zoom();
    arrangeRange(project,false,0,0,&start,&end);
    if (!(scale>0 && end>start)) { picture.hidden=YES; return; }
    picture.hidden=NO;
    std::vector<Row> rows;
    for (int i=0,n=tracks(project);i<n;++i) {
        Handle t=trackAt(project,i);
        if (!t) continue;
        int top=trackValue(t,"I_TCPY"), height=trackValue(t,"I_TCPH");
        if (height>0 && top<sz.height && top+height>0) rows.push_back({t,top,height});
    }
    if (CGSizeEqualToSize(lastSize,sz) && project==lastProject && rev==lastRevision &&
        lastStart==start && lastZoom==scale && rows==visible) return;
    lastStart=start; lastZoom=scale; lastRevision=rev; lastSize=sz;
    lastProject=project;
    visible.swap(rows);
    CGRect bounds=CGRectMake(0,0,sz.width,sz.height);
    CGMutablePathRef path=CGPathCreateMutable();
    CGPathAddRect(path,nullptr,bounds);
    for (const Row &row:visible) {
        std::vector<CGRect> boxes;
        for (int i=0,n=items(row.track);i<n;++i) {
            Handle item=itemAt(row.track,i);
            if (!item) continue;
            double pos=itemValue(item,"D_POSITION");
            if (pos>end) continue;
            double finish=pos+itemValue(item,"D_LENGTH");
            if (finish<start) continue;
            int y=itemValue(item,"I_LASTY"), h=itemValue(item,"I_LASTH");
            if (h<1) { y=0; h=row.height; }
            double x=floor((pos-start)*scale);
            CGRect box=CGRectIntersection(bounds,CGRectMake(x,row.top+y,
                            ceil((finish-start)*scale)-x,h));
            if (!CGRectIsEmpty(box)) boxes.push_back(box);
        }
        std::sort(boxes.begin(),boxes.end(),[](CGRect a,CGRect b){
            if (a.origin.y!=b.origin.y) return a.origin.y<b.origin.y;
            if (a.size.height!=b.size.height) return a.size.height<b.size.height;
            return a.origin.x<b.origin.x;
        });
        CGRect previous=CGRectNull;
        for (CGRect box:boxes) {
            if (previous.origin.y==box.origin.y && previous.size.height==box.size.height &&
                CGRectGetMaxX(previous)>=box.origin.x) previous=CGRectUnion(previous,box);
            else {
                if (!CGRectIsNull(previous)) CGPathAddRect(path,nullptr,previous);
                previous=box;
            }
        }
        if (!CGRectIsNull(previous)) CGPathAddRect(path,nullptr,previous);
    }
    CAShapeLayer *mask=[CAShapeLayer layer];
    mask.frame=bounds;
    mask.fillRule=kCAFillRuleEvenOdd;
    mask.path=path;
    CGPathRelease(path);
    picture.mask=mask;
}

static int display(int art,int percent) {
    if (![NSThread isMainThread]) return -3;
    if (art<1 || art>5 || percent<=0) { detach(); return 0; }
    NSView *target=arrangeView();
    if (!target || NSIsEmptyRect(target.bounds)) { detach(); return -1; }
    if (view.superview!=target) {
        detach();
        view=[[MarineStageCanvasView alloc] initWithFrame:target.bounds];
        view.autoresizingMask=NSViewWidthSizable|NSViewHeightSizable;
        view.wantsLayer=YES;
        view.layer.masksToBounds=YES;
        picture=[CALayer layer];
        picture.contentsGravity=kCAGravityResizeAspectFill;
        picture.masksToBounds=YES;
        [view.layer addSublayer:picture];
        [target addSubview:view positioned:NSWindowBelow relativeTo:nil];
    }
    if (currentArt!=art) {
        const char *root=resourcePath();
        if (!root) { detach(); return -2; }
        NSString *dir=[[NSString stringWithUTF8String:root]
            stringByAppendingPathComponent:@"Scripts/MarineVSTAGE/assets/arrange"];
        NSString *name=@[@"wings.jpg",@"stage.jpg",@"sing.jpg",@"wink.png",@"MidnightStage.png"][art-1];
        NSImage *image=[[NSImage alloc] initWithContentsOfFile:[dir stringByAppendingPathComponent:name]];
        CGImageRef cg=[image CGImageForProposedRect:nullptr context:nil hints:nil];
        if (!cg) { detach(); return -2; }
        picture.contents=(__bridge id)cg;
        currentArt=art;
    }
    if (!NSEqualRects(view.frame,target.bounds)) view.frame=target.bounds;
    if (!CGRectEqualToRect(picture.frame,view.bounds)) picture.frame=view.bounds;
    float alpha=std::min(percent,39)/100.f;
    if (picture.opacity!=alpha) picture.opacity=alpha;
    maskItems(view.bounds.size);
    return 1;
}

static int update(int art,int percent) {
    @autoreleasepool {
        [CATransaction begin];
        [CATransaction setDisableActions:YES];
        int result;
        @try { result=display(art,percent); }
        @catch (NSException *error) { detach(); result=-3; }
        @finally { [CATransaction commit]; }
        return result;
    }
}
static void *vararg(void **args,int n) {
    if (n!=2) return nullptr;
    return reinterpret_cast<void *>((intptr_t)update((intptr_t)args[0],(intptr_t)args[1]));
}
static char definition[]="int\0int,int\0art,percent\0Show MARINE arrange art 1-5. Zero detaches it.";
static void unregisterAPI() {
    if (!reg) return;
    reg("-APIvararg_MarineCanvas_Set",(void *)vararg);
    reg("-APIdef_MarineCanvas_Set",definition);
    reg("-API_MarineCanvas_Set",(void *)update);
    reg=nullptr;
}
}

extern "C" __attribute__((visibility("default")))
int ReaperPluginEntry(void *,MarineHost *host) {
    if (!host) { marine_deck::unload(); detach(); unregisterAPI(); return 0; }
    if (host->version!=0x20e || !host->function || !host->reg) return 0;
#define IMPORT(name,api) if (!(name=reinterpret_cast<decltype(name)>(host->function(api)))) return 0
    IMPORT(mainWindow,"GetMainHwnd");
    IMPORT(resourcePath,"GetResourcePath");
    IMPORT(arrangeRange,"GetSet_ArrangeView2");
    IMPORT(zoom,"GetHZoomLevel");
    IMPORT(revision,"GetProjectStateChangeCount");
    IMPORT(tracks,"CountTracks");
    IMPORT(trackAt,"GetTrack");
    IMPORT(trackValue,"GetMediaTrackInfo_Value");
    IMPORT(items,"CountTrackMediaItems");
    IMPORT(itemAt,"GetTrackMediaItem");
    IMPORT(itemValue,"GetMediaItemInfo_Value");
    IMPORT(currentProject,"EnumProjects");
#undef IMPORT
    reg=host->reg;
    if (!reg("API_MarineCanvas_Set",(void *)update) ||
        !reg("APIvararg_MarineCanvas_Set",(void *)vararg) ||
        !reg("APIdef_MarineCanvas_Set",definition)) {
        unregisterAPI();
        return 0;
    }
    // The wallpaper is independent of action registration.
    marine_deck::install(host->reg,host->function);
    return 1;
}
