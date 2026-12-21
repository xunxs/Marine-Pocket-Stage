// Size the two existing, adjacent bottom dockers only. Never reparent a
// window, simulate a drag, or change the positions of any other dockers.
namespace deckrow {
struct Pair {
    HWND host=nullptr,mixer=nullptr,deck=nullptr,panel=nullptr;
    RECT l{},r{};
    bool same(const Pair& b) const {
        return mixer==b.mixer && deck==b.deck && host==b.host && panel==b.panel;
    }
};
struct Saved {
    Pair pair{};
    int applied=0;
    void *owner=nullptr;
    bool busy=false;
} saved;
bool nameIs(HWND h,const wchar_t *name){
    wchar_t cl[100]{};
    return GetClassNameW(h,cl,100) && wcscmp(cl,name)==0;
}
bool locate(Pair& p){
    HWND track=nullptr;
    EnumThreadWindows(GetCurrentThreadId(),findView,(LPARAM)&track);
    if(!track)return false;
    p.host=GetParent(track);
    if(!IsWindowVisible(p.host) || IsIconic(p.host))return false;
    // Limit work to direct dialog children. Never walk the project tracks or FX.
    for(HWND d=nullptr;(d=FindWindowExW(p.host,d,L"#32770",nullptr));){
        if(!IsWindowVisible(d) || GetWindowThreadProcessId(d,nullptr)!=GetCurrentThreadId()
           || !nameIs(GetDlgItem(d,1160),L"WDLTabCtrl"))continue;
        for(HWND h=nullptr;(h=FindWindowExW(d,h,L"Lua_LICE_gfx_standalone",nullptr));){
            if(!IsWindowVisible(h))continue;
            wchar_t text[128]{};
            GetWindowTextW(h,text,128);
            if(!wcscmp(text,L"MARINE // POCKET STAGE")){p.panel=h;p.deck=d;}
        }
        for(HWND m=nullptr;(m=FindWindowExW(d,m,L"#32770",nullptr));){
            if(IsWindowVisible(m) && FindWindowExW(m,nullptr,L"REAPERMCPDisplay",nullptr))p.mixer=d;
        }
    }
    if(!p.mixer || !p.deck || p.mixer==p.deck)return false;
    RECT area{};
    if(!GetClientRect(p.host,&area) || !GetWindowRect(p.mixer,&p.l) || !GetWindowRect(p.deck,&p.r))return false;
    MapWindowPoints(nullptr,p.host,(POINT*)&p.l,2);
    MapWindowPoints(nullptr,p.host,(POINT*)&p.r,2);
    return p.l.left==0 && p.l.right==p.r.left && p.r.right==area.right &&
           p.l.top==p.r.top && p.l.bottom==p.r.bottom && p.r.bottom==area.bottom;
}
bool position(const Pair& p,int seam){
    const UINT flags=SWP_NOACTIVATE|SWP_NOZORDER|SWP_NOOWNERZORDER;
    HDWP d=BeginDeferWindowPos(2);
    if(d)d=DeferWindowPos(d,p.mixer,nullptr,0,p.l.top,seam,p.l.bottom-p.l.top,flags);
    if(d)d=DeferWindowPos(d,p.deck,nullptr,seam,p.r.top,p.r.right-seam,p.r.bottom-p.r.top,flags);
    return d && EndDeferWindowPos(d);
}
void update(void* L,bool fit){
    if(saved.busy || (saved.owner && saved.owner!=L))return;
    if(!fit && !saved.owner)return;
    if(fit && GetCapture())return;
    Pair p;
    if(!locate(p)){
        // Keep the original split across minimize / temporary tab switches.
        if(!fit || !IsWindow(saved.pair.panel))saved=Saved{};
        return;
    }
    bool ours=saved.owner && p.same(saved.pair) && p.r.right==saved.pair.r.right && p.r.left==saved.applied;
    if(!ours)saved=Saved{};
    int seam=ours?saved.pair.r.left:p.r.left;
    // Respect hand-set split ratios. In the shipped layout the two dockers
    // initially divide the row equally. Give excess width to the mixer.
    if(fit && std::abs(2*seam-(int)p.r.right)<=2){
        RECT c{};
        if(!GetClientRect(p.panel,&c) || c.bottom<=0)return;
        int desired=max(960,MulDiv(926,(int)c.bottom,260));
        seam=max(seam,(int)p.r.right-desired);
    }
    if(p.r.left!=seam){
        saved.busy=true;
        bool ok=position(p,seam);
        saved.busy=false;
        if(ok && fit){
            if(!ours)saved.pair=p;
            saved.applied=seam;
            saved.owner=L;
        }
    }
    if(!fit)saved=Saved{};
}
}
ENTRY(FitRow){deckrow::update(L,true);return 0;}
ENTRY(ReleaseRow){deckrow::update(L,false);return 0;}
