// Native, non-activating popup. Layout uses client units at 96 DPI.
// No host hooks, external assets or changes to the process DPI mode.
#include "mcp_art.h"
static const char *(*themeFile)();
struct MarineColors {
    COLORREF rim, left, mid, right, paper, panel, ink, soft, line, key, accent, lcd, grid;
};
static constexpr MarineColors debut{
    RGB(112,76,125),RGB(198,67,124),RGB(161,86,157),RGB(112,106,198),
    RGB(240,233,243),RGB(253,250,255),RGB(63,46,82),RGB(90,72,110),
    RGB(192,172,208),RGB(250,247,253),RGB(158,61,103),RGB(54,46,92),RGB(62,54,101)};
static constexpr MarineColors midnight{
    RGB(86,92,127),RGB(33,76,104),RGB(80,70,128),RGB(136,68,105),
    RGB(20,24,38),RGB(32,37,59),RGB(225,231,251),RGB(177,188,218),
    RGB(75,82,116),RGB(46,55,81),RGB(246,163,187),RGB(29,34,59),RGB(34,39,65)};
static constexpr auto frost=RGB(245,244,255),coral=RGB(243,154,177),mint=RGB(143,235,216);

static const MarineColors *marineColors(){
    const char *path=themeFile ? themeFile() : nullptr;
    if(path){
        auto leaf=std::string_view(path);
        leaf.remove_prefix(leaf.find_last_of("/\\")+1);
        constexpr char name[]="MarinePocketStage_Night.ReaperTheme";
        if(!_strnicmp(leaf.data(),name,sizeof(name)-1))return &midnight;
    }
    return &debut;
}
static COLORREF mixColor(COLORREF a,COLORREF b,int i,int n){
    auto blend=[=](int x,int y){return x+(y-x)*i/n;};
    return RGB(blend(GetRValue(a),GetRValue(b)),blend(GetGValue(a),GetGValue(b)),blend(GetBValue(a),GetBValue(b)));
}
static void block(HDC dc,RECT r,COLORREF color){
    SetDCBrushColor(dc,color);
    FillRect(dc,&r,(HBRUSH)GetStockObject(DC_BRUSH));
}
struct ReviewUI {
    HWND w=nullptr;
    const MarineColors *colors=nullptr;
    int dpi=96,reviewHeight=352;
    enum Mode { Preview, Status, Review, Adjust };
    Mode mode=Review;
    bool running=false;
    bool compact()const{return mode==Preview || mode==Status;}
    HFONT body=nullptr,key=nullptr;
    int px(int v)const{return MulDiv(v,dpi,96);}
    int width()const{return compact() ? 428 : 660;}
    int height()const{return compact() ? 202 : reviewHeight;}
    int footer()const{return height()-48;}
    RECT box(int x,int y,int right,int bottom)const{return {px(x),px(y),px(right),px(bottom)};}

    void releaseFonts(){
        for(auto f:{body,key})if(f)DeleteObject(f);
        body=key=nullptr;
    }
    void layout(int scale, const RECT *target=nullptr){
        RECT owner{};
        GetWindowRect(mainWindow,&owner);
        MONITORINFO m{sizeof(m),{},{},0};
        GetMonitorInfoW(MonitorFromRect(target ? target : &owner,MONITOR_DEFAULTTONEAREST),&m);
        auto area=m.rcWork;
        // A small work area at high scale must still leave room for the footer.
        int fit=std::min((area.right-area.left)*96/width(),(area.bottom-area.top)*96/(compact() ? height() : 378));
        dpi=std::min(scale,std::max(72,fit));
        auto font=[&](int size,int weight){
            return CreateFontW(-px(size),0,0,0,weight,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
                OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH,L"Microsoft YaHei UI");
        };
        auto old={body,key};
        body=font(14,FW_NORMAL);key=font(14,FW_BOLD);
        auto place=[&](int id,HFONT f,int x,int y,int right,int bottom){
            HWND child=GetDlgItem(w,id);
            if(!child)return;
            auto r=box(x,y,right,bottom);
            MoveWindow(child,r.left,r.top,r.right-r.left,r.bottom-r.top,FALSE);
            SendMessageW(child,WM_SETFONT,(WPARAM)f,FALSE);
        };
        int right=width()-14;
        place(6,key,width()-35,5,width()-7,27);
        if(mode==Adjust){
            reviewHeight=378;
            place(11,key,12,38,right,69);
            place(21,body,22,86,193,110);
            place(22,body,22,113,193,310); // Source round
            place(23,body,22,153,193,177);
            place(24,body,22,180,193,306); // Adjustable slots
            place(25,key,209,86,right-9,110);
            place(12,body,209,114,right-9,177);
            place(26,body,209,180,right-9,205);
            place(27,body,209,210,right-9,235);
            place(28,body,209,246,452,278);
            place(29,key,466,245,right-9,279);
            place(30,body,209,282,right-9,307);
            place(13,body,14,footer(),303,footer()+34);
            place(4,key,304,footer(),418,footer()+34);
            place(2,key,426,footer(),508,footer()+34);
            place(3,key,516,footer(),right,footer()+34);
        }else if(compact()){
            place(11,body,16,35,right,63);
            place(10,body,12,64,width()-12,footer()-12);
        }else{
            place(11,body,12,42,width()-12,77);
            // Ask EDIT for its wrapped line count at the final width and font.
            place(12,body,23,89,right-10,301);
            auto edit=GetDlgItem(w,12);
            ShowScrollBar(edit,SB_VERT,TRUE);
            auto dc=GetDC(edit);
            auto prior=SelectObject(dc,body);TEXTMETRICW metrics{};GetTextMetricsW(dc,&metrics);
            SelectObject(dc,prior);ReleaseDC(edit,dc);
            int lines=int(SendMessageW(edit,EM_GETLINECOUNT,0,0));
            reviewHeight=166+std::clamp(MulDiv(std::min(12,lines)*metrics.tmHeight,96,dpi),80,212);
            place(12,body,23,89,right-10,footer()-23);
            // Keep the native scroll control on long batches only.
            if(lines*metrics.tmHeight+2<=px(footer()-23)-px(89))ShowScrollBar(edit,SB_VERT,FALSE);
        }
        if(mode!=Adjust){
            int y=footer();
            place(13,body,17,y,mode==Status ? 290 : compact() ? 188 : 222,y+34);
            place(4,key,224,y,306,y+34);
            place(7,key,314,y,347,y+34);
            place(5,key,351,y,435,y+34);
            place(8,key,439,y,472,y+34);
            int primary=right-(compact() ? 114 : 166);
            if(running || mode==Status)place(2,key,primary,y,right,y+34);
            else place(2,key,primary-(compact() ? 98 : 119),y,primary-10,y+34);
            place(3,key,primary,y,right,y+34);
        }
        for(auto f:old)if(f)DeleteObject(f);

        int cx=px(width()),cy=px(height());
        int x=target ? target->left : (owner.left+owner.right-cx)/2;
        int top=target ? target->top : (owner.top+owner.bottom-cy)/2;
        x=std::max<LONG>(area.left,std::min<LONG>(x,area.right-cx));
        top=std::max<LONG>(area.top,std::min<LONG>(top,area.bottom-cy));
        SetWindowPos(w,nullptr,x,top,cx,cy,SWP_NOACTIVATE|SWP_NOZORDER);
        auto region=CreateRoundRectRgn(0,0,cx+1,cy+1,px(8),px(8));
        if(region && !SetWindowRgn(w,region,FALSE))DeleteObject(region);
        RedrawWindow(w,nullptr,nullptr,RDW_INVALIDATE|RDW_ALLCHILDREN);
    }
    HWND create(const wchar_t *caption,Mode kind){
        mode=kind;running=false;
        colors=marineColors();
        RECT r{};GetWindowRect(mainWindow,&r);
        auto owner=kind==Adjust ? reviewWindow : mainWindow;
        w=CreateWindowExW(WS_EX_TOOLWINDOW|(kind==Adjust ? 0 : WS_EX_NOACTIVATE),className,caption,
            WS_POPUP|WS_CLIPCHILDREN,(r.left+r.right)/2,(r.top+r.bottom)/2,1,1,owner,nullptr,module,nullptr);
        return w;
    }
    HWND child(const wchar_t *kind,const wchar_t *text,int id,DWORD style=0){
        if(std::wcscmp(kind,L"BUTTON")==0)style|=BS_OWNERDRAW;
        if(std::wcscmp(kind,L"STATIC")==0 && style!=SS_OWNERDRAW)style|=SS_NOPREFIX|SS_CENTERIMAGE|SS_ENDELLIPSIS;
        return CreateWindowExW(0,kind,text,WS_CHILD|WS_VISIBLE|style,0,0,0,0,w,
            (HMENU)(intptr_t)id,module,nullptr);
    }
    bool show(bool visible=true){
        if(!child(L"BUTTON",L"关闭",6))return false;
        using GetDpi=UINT(WINAPI*)(HWND);
        static auto getDpi=(GetDpi)(void*)GetProcAddress(GetModuleHandleW(L"user32.dll"),"GetDpiForWindow");
        layout(getDpi ? int(getDpi(w)) : 96);
        return !visible || raise();
    }
    bool raise(){
        return SetWindowPos(w,HWND_TOP,0,0,0,0,SWP_NOACTIVATE|SWP_NOMOVE|SWP_NOSIZE|SWP_SHOWWINDOW)!=0;
    }
    void started(){
        running=true;
        auto stop=GetDlgItem(w,2);
        RECT r{};GetWindowRect(GetDlgItem(w,3),&r);
        MapWindowPoints(nullptr,w,(POINT*)&r,2);
        MoveWindow(stop,r.left,r.top,r.right-r.left,r.bottom-r.top,TRUE);
        InvalidateRect(w,nullptr,FALSE);
    }
    void label(int id,const std::wstring &value){
        auto item=GetDlgItem(w,id);
        wchar_t prev[1024]{};GetWindowTextW(item,prev,1024);
        if(value!=prev){
            SetWindowTextW(item,value.c_str());
            InvalidateRect(item,nullptr,FALSE);
        }
    }
    void refresh(){
        auto next=marineColors();
        if(next==colors)return;
        colors=next;
        RedrawWindow(w,nullptr,nullptr,RDW_INVALIDATE|RDW_ALLCHILDREN);
    }
    void outline(HDC dc,RECT r,COLORREF edge,int radius){
        SelectObject(dc,GetStockObject(NULL_BRUSH));SelectObject(dc,GetStockObject(DC_PEN));
        SetDCPenColor(dc,edge);
        RoundRect(dc,r.left,r.top,r.right,r.bottom,px(radius),px(radius));
    }
    // Draw the original sprite masks on a logical pixel grid. Both ends of
    // each run are scaled independently to avoid gaps at fractional DPI.
    int sprite(HDC dc,int x,int y,const char *mask,COLORREF color,int scale=1,bool mirror=false){
        int i=0;
        for(;*mask;){
            char cell=*mask++;
            if(cell=='/'){i=0;y+=scale;continue;}
            int start=i;i+=scale;
            while(*mask==cell){i+=scale;mask++;}
            if(cell=='0' || cell=='.')continue;
            auto ink=cell=='o' ? RGB(189,173,215) : cell=='s' ? RGB(226,217,250) : color;
            block(dc,box(mirror ? x-i : x+start,y,mirror ? x-start : x+i,y+scale),ink);
        }
        return x+i+scale;
    }
    void pixels(HDC dc,int x,int y,const char *str,COLORREF ink,int scale=2){
        for(;*str;str++)x=sprite(dc,x,y,deckFont[*str & 127],ink,scale);
    }
    void paint(HDC dc){
        auto &c=*colors;
        int a=width(),b=height();
        block(dc,box(0,0,a,b),c.paper);
        // Narrow horizontal title strip, with the deck's midnight/debut gradient.
        const int end=px(a),middle=end*3/5;
        for(int x=0;x<end;x++){
            auto col=x<middle ? mixColor(c.left,c.mid,x,middle) : mixColor(c.mid,c.right,x-middle,end-middle);
            block(dc,{x,1,x+1,px(32)},col);
        }
        block(dc,box(3,1,a-3,2),mixColor(c.mid,frost,1,3));
        outline(dc,box(0,0,a,b),c.rim,8);
        block(dc,box(10,9,24,23),RGB(255,213,91));
        sprite(dc,14,13,deck_heart,RGB(183,53,108));
        pixels(dc,29,10,"MARINE // MCP",mixColor(c.left,c.lcd,1,2));
        pixels(dc,29,9,"MARINE // MCP",frost);
        wchar_t caption[180]{};GetWindowTextW(w,caption,180);
        auto detail=std::wcsrchr(caption,L'·');
        auto text=box(185,1,a-122,31);
        SetBkMode(dc,TRANSPARENT);SelectObject(dc,key);
        SetTextColor(dc,frost);
        if(detail){++detail;while(*detail==L' ')++detail;}
        DrawTextW(dc,detail ? detail : caption,-1,&text,DT_VCENTER|DT_SINGLELINE|DT_NOPREFIX|DT_END_ELLIPSIS);
        int cx=a-73;
        sprite(dc,cx-49,8,deck_spark,mixColor(c.mid,frost,3,5));
        sprite(dc,cx-32,17,deck_spark,coral);
        sprite(dc,cx+21,9,deck_spark,RGB(231,197,244));
        sprite(dc,cx+3,11,deck_wing,frost);
        sprite(dc,cx-3,11,deck_wing,frost,1,true);
        sprite(dc,cx-3,14,deck_heart,RGB(189,75,112));
        sprite(dc,cx-3,13,deck_heart,coral);
        block(dc,box(cx-2,14,cx-1,15),frost);
        if(!compact()){
            auto panel=box(12,75,a-12,footer()-12);
            block(dc,panel,c.panel);
            outline(dc,panel,c.line,5);
        }
    }

    void display(const DRAWITEMSTRUCT &d){
        auto dc=d.hDC;auto r=d.rcItem;
        const auto &c=*colors;
        block(dc,r,c.lcd);
        for(int y=3;y<r.bottom;y+=4)
            block(dc,{1,y,r.right-1,y+1},c.grid);
        // A faint reflection at the edge of the LCD. Never behind the review list.
        for(int y=1;y<r.bottom-1;y++){
            int x=r.right-px(38)-y/2;
            block(dc,{x,y,x+px(18),y+1},mixColor(c.lcd,frost,5,100));
            block(dc,{x+px(22),y,x+px(26),y+1},mixColor(c.lcd,frost,4,100));
        }
        outline(dc,r,mixColor(c.lcd,frost,1,4),5);
        wchar_t text[1024]{};GetWindowTextW(d.hwndItem,text,1024);
        SetBkMode(dc,TRANSPARENT);SelectObject(dc,body);
        const auto flags=DT_SINGLELINE|DT_VCENTER|DT_NOPREFIX|DT_END_ELLIPSIS;
        if(mode==Preview){
            // The example is fixed. Real project and track names always use Unicode.
            int x=28;
            COLORREF channel=mint;
            for(const wchar_t *p=text;*p && *p!=L'\n';p++){
                if(*p==L'→'){
                    sprite(dc,x+8,21,"0000001000/0000001100/0000000110/1111111111/0000000110/0000001100/0000001000",coral,2);
                    channel=RGB(255,216,105);
                    x+=38;continue;
                }
                auto ch=(*p>=L'a' && *p<=L'z') ? *p-32 : *p;
                auto ink=ch>='A' ? frost : channel;
                x=sprite(dc,x,18,deckFont[ch & 127],ink,3);
            }
            r.top=px(43);r.bottom-=px(5);
            SetTextColor(dc,RGB(205,207,237));
            auto detail=std::wcschr(text,L'\n');
            if(detail)DrawTextW(dc,detail+1,-1,&r,flags|DT_CENTER);
        }else if(mode==Status){
            block(dc,box(15,22,22,29),enabled() && !stale ? mint : coral);
            auto detail=std::wcschr(text,L'\n');
            if(detail)*detail++=0;
            r.left=px(32);r.right-=px(12);r.top=px(10);r.bottom=px(39);
            SelectObject(dc,key);SetTextColor(dc,frost);DrawTextW(dc,text,-1,&r,flags);
            r.top=px(39);r.bottom=px(67);
            SelectObject(dc,body);SetTextColor(dc,RGB(205,207,237));
            if(detail)DrawTextW(dc,detail,-1,&r,flags);
        }else{
            block(dc,box(11,14,18,21),running ? mint : coral);
            r.left=px(27);r.right-=px(10);SetTextColor(dc,frost);
            DrawTextW(dc,text,-1,&r,flags);
        }
    }
    void button(const DRAWITEMSTRUCT &d){
        auto dc=d.hDC;int saved=SaveDC(dc);auto &c=*colors;
        bool close=d.CtlID==6,primary=d.CtlID==3;
        bool down=d.itemState&ODS_SELECTED,disabled=d.itemState&ODS_DISABLED;
        auto fill=close ? c.lcd : c.key,ink=close ? frost : c.ink;
        if(primary || d.CtlID==4 || d.CtlID==5){
            fill=primary ? coral : d.CtlID==4 ? RGB(192,183,242) : mint;
            ink=RGB(51,38,72);
        }
        if(running && d.CtlID==2)ink=c.accent;
        if(disabled){fill=c.paper;ink=c.soft;}
        auto r=d.rcItem;
        block(dc,r,close ? c.right : c.paper);
        if(down){fill=mixColor(fill,c.lcd,1,6);r.top+=px(2);}
        auto surface=[&](COLORREF col){
            SelectObject(dc,GetStockObject(DC_BRUSH));SelectObject(dc,GetStockObject(DC_PEN));
            SetDCBrushColor(dc,col);SetDCPenColor(dc,col);
            RoundRect(dc,r.left,r.top,r.right,r.bottom,px(5),px(5));
        };
        surface(mixColor(fill,c.lcd,2,5));
        r.bottom-=px(2);
        surface(fill);
        if(!down && !disabled){
            for(int y=1;y<px(10);y++){
                int edge=std::min<LONG>(r.right-1,(px(11)-y)*r.right/px(10));
                int inset=y<px(3) ? px(3) : 1;
                block(dc,{inset,y,std::min<LONG>(edge,r.right-inset),y+1},mixColor(fill,RGB(255,255,255),primary ? 30 : 16,100));
            }
        }
        outline(dc,r,close ? RGB(173,158,198) : c.line,5);
        if(close){
            for(int y=0;y<5;y++)for(int x:{y,4-y})
                block(dc,box(9+2*x,5+2*y+down,11+2*x,7+2*y+down),ink);
        }else{
            wchar_t label[80]{};GetWindowTextW(d.hwndItem,label,80);
            SetBkMode(dc,TRANSPARENT);SetTextColor(dc,ink);SelectObject(dc,key);
            DrawTextW(dc,label,-1,&r,DT_CENTER|DT_VCENTER|DT_SINGLELINE|DT_NOPREFIX);
        }
        RestoreDC(dc,saved);
    }
    bool message(UINT msg,WPARAM wp,LPARAM lp,LRESULT &result){
        if(msg==WM_NCDESTROY){releaseFonts();w=nullptr;return false;}
        if(msg==WM_DPICHANGED){layout(HIWORD(wp),(RECT*)lp);return true;}
        if(msg==WM_MOUSEACTIVATE && mode!=Adjust){result=MA_NOACTIVATE;return true;}
        if(msg==WM_NCHITTEST){
            POINT p{(short)LOWORD(lp),(short)HIWORD(lp)};ScreenToClient(w,&p);
            result=p.y<px(32) && p.x<px(width()-35) ? HTCAPTION : HTCLIENT;
            return true;
        }
        if(msg==WM_COMMAND && LOWORD(wp)==6){SendMessageW(w,WM_CLOSE,0,0);return true;}
        if(msg==WM_ERASEBKGND){result=1;return true;}
        if(msg==WM_PAINT){
            PAINTSTRUCT ps{};auto dc=BeginPaint(w,&ps);
            paint(dc);EndPaint(w,&ps);return true;
        }
        if(msg==WM_PRINTCLIENT){
            auto dc=(HDC)wp;int saved=SaveDC(dc);paint(dc);RestoreDC(dc,saved);return true;
        }
        if(msg==WM_DRAWITEM && lp){
            auto &item=*(DRAWITEMSTRUCT*)lp;
            if(item.CtlType==ODT_STATIC){
                int saved=SaveDC(item.hDC);display(item);RestoreDC(item.hDC,saved);
            }else if(item.CtlType==ODT_BUTTON)button(item);
            else return false;
            result=TRUE;return true;
        }
        if(msg==WM_CTLCOLORSTATIC || msg==WM_CTLCOLOREDIT || (mode==Adjust && msg==WM_CTLCOLORLISTBOX)){
            auto dc=(HDC)wp;auto &c=*colors;int id=GetDlgCtrlID((HWND)lp);
            bool inner=mode==Adjust && (id==12 || id>=21);
            auto bg=id==28 ? c.key : inner || id==12 ? c.panel : c.paper;
            SetTextColor(dc,id==13 ? c.accent : inner || id==12 ? c.ink : c.soft);
            SetBkColor(dc,bg);SetDCBrushColor(dc,bg);
            result=(LRESULT)GetStockObject(DC_BRUSH);
            return true;
        }
        return false;
    }
};
static ReviewUI infoUI,reviewUI;
