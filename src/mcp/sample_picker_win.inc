// Owned, modeless window. Only the local menu opens it. No shell history,
// editable path, preselection, or choice based on an incoming string.
namespace picker {
constexpr wchar_t name[]=L"MarineMCPSamplePicker";
enum { List=7101, Enter, Up, Allow, Stop, Cancel, Project, Choice, Location, Scope, Hint };
static HWND w;
static HFONT font;
static int em;
static bool registered,busy;
struct Guard {
    Guard(){busy=true;}
    ~Guard(){busy=false;}
};
struct Row { std::wstring name; std::string id; };
struct View {
    std::wstring relative,allowed;
    std::string proof;
    std::vector<Row> rows;
    int selected=-1;
    std::wstring child(const std::wstring &part) const{
        return relative.empty() ? part : relative+L"/"+part;
    }
};
static View view;

// The caller holds the verified project and parent chain. Visit only the
// immediate children. Keep object identities, never handles across user input.
static bool children(const sample::Folder &parent,View &next){
    WIN32_FIND_DATAW data{};
    auto pattern=L"\\\\?\\"+parent.path+L"\\*";
    auto h=FindFirstFileExW(pattern.c_str(),FindExInfoBasic,&data,FindExSearchLimitToDirectories,nullptr,0);
    if(h==INVALID_HANDLE_VALUE)return GetLastError()==ERROR_FILE_NOT_FOUND;
    std::unique_ptr<void,decltype(&FindClose)> search(h,FindClose);
    do{
        auto flags=data.dwFileAttributes;
        if(!(flags&FILE_ATTRIBUTE_DIRECTORY) ||
           (flags&(FILE_ATTRIBUTE_REPARSE_POINT|FILE_ATTRIBUTE_OFFLINE|FILE_ATTRIBUTE_DEVICE)))continue;
        std::wstring part=data.cFileName;
        if(!sample::validFolder(next.child(part)))continue;
        sample::Object dir;
        if(!dir.open(parent.path+L"\\"+part,true) &&
           dir.identity.VolumeSerialNumber==parent.parents.front().identity.VolumeSerialNumber)
            next.rows.push_back({part,dir.id()});
    }while(FindNextFileW(h,&data));
    if(GetLastError()!=ERROR_NO_MORE_FILES)return false;
    std::sort(next.rows.begin(),next.rows.end(),[](const Row &a,const Row &b){return a.name<b.name;});
    return true;
}

static void close(){if(w)DestroyWindow(w);}
static void unload(){
    close();
    if(registered){UnregisterClassW(name,module);registered=false;}
}
static void enable(int id,bool on){EnableWindow(GetDlgItem(w,id),on);}
static LRESULT list(UINT msg,WPARAM wp=0,LPARAM lp=0){return SendDlgItemMessageW(w,List,msg,wp,lp);}
static int index(){
    int i=int(list(LB_GETCURSEL));
    if(i<0 || size_t(i)>=view.rows.size() || size_t(list(LB_GETCOUNT))!=view.rows.size())return -1;
    const auto &part=view.rows[i].name;
    if(size_t(list(LB_GETTEXTLEN,i))!=part.size())return -1;
    std::wstring label(part.size()+1,L'\0');
    return size_t(list(LB_GETTEXT,i,(LPARAM)label.data()))==part.size() && part==label.c_str() ? i : -1;
}
static bool selectRow(int i){
    view.selected=i;
    enable(Allow,false);enable(Enter,false);
    auto label=L"当前许可    "+(view.allowed.empty() ? L"无" : L"./"+view.allowed)+
        L"\r\n待允许        "+(i<0 ? L"未选择" : L"./"+view.child(view.rows[i].name));
    if(!SetDlgItemTextW(w,Choice,label.c_str()))return false;
    if(i>=0){enable(Allow,true);enable(Enter,true);}
    return true;
}
static bool display(const sample::Folder &parent,const std::wstring &relative){
    View next;
    next.relative=relative;next.allowed=parent.allowed;next.proof=parent.proof;
    if(!children(parent,next))return false;
    view=std::move(next);
    if(!SetDlgItemTextW(w,Project,(L"绑定工程    "+parent.rpp).c_str()) ||
       !SetDlgItemTextW(w,Location,(L"浏览位置    "+(relative.empty() ? L"工程根目录" : L"./"+relative)).c_str()))
        return false;
    list(LB_RESETCONTENT);
    size_t longest=0;
    for(size_t i=0;i<view.rows.size();++i){
        const auto &part=view.rows[i].name;
        if(size_t(list(LB_ADDSTRING,0,(LPARAM)part.c_str()))!=i)return false;
        longest=std::max(longest,part.size());
    }
    list(LB_SETHORIZONTALEXTENT,longest*em+8);
    list(LB_SETCURSEL,WPARAM(-1));
    SetDlgItemTextW(w,Hint,view.rows.empty() ? L"此处没有可选子目录。" :
        L"单击选择目录，双击仅查看下一级。工程根目录和 Media 目录树不可选。");
    enable(Stop,!view.allowed.empty());enable(Up,!relative.empty());
    return selectRow(-1);
}
static void unavailable(){
    view={};list(LB_RESETCONTENT);
    for(int id:{List,Enter,Up,Allow})enable(id,false);
    bool canStop=!sample::selection.ref.empty();
    enable(Stop,canStop);
    SetDlgItemTextW(w,Project,L"请检查当前工程是否已保存并绑定。");
    SetDlgItemTextW(w,Location,L"无法核实工程或目录，请关闭后重试。");
    SetDlgItemTextW(w,Hint,L"未授予新许可。");
    SetDlgItemTextW(w,Choice,canStop ? L"当前许可未能核实，仍可停止。" : L"当前无许可。");
}
static bool navigate(int id){
    int i=index();
    if(id!=Up && (i<0 || i!=view.selected))return selectRow(-1);
    sample::Folder parent,child;
    if(!sample::folder(view.relative,parent) || view.proof!=parent.proof || view.allowed!=parent.allowed)return false;
    if(id==Up){
        auto slash=view.relative.rfind(L'/');
        auto path=slash==view.relative.npos ? L"" : view.relative.substr(0,slash);
        return sample::folder(path,child) && display(child,path);
    }
    const auto &row=view.rows[i];
    auto path=view.child(row.name);
    sample::Object dir;
    if(dir.open(parent.path+L"\\"+row.name,true) || dir.id()!=row.id ||
       !sample::folder(path,child) || !w || child.allowed!=view.allowed)return false;
    if(id==Enter)return display(child,path);
    // Both parent and row are still pinned. The host rechecks the complete
    // binding and folder proof before replacing an existing grant.
    if(id!=Allow || !IsWindowVisible(w) || index()!=i || !sample::permit(path,child.proof))return false;
    close();return true;
}
static LRESULT CALLBACK proc(HWND win,UINT msg,WPARAM wp,LPARAM lp) try {
    if(win==w && msg==WM_NCDESTROY){
        w=nullptr;view={};
        if(font){DeleteObject(font);font=nullptr;}
    }
    if(win!=w || (msg!=WM_COMMAND && msg!=WM_TIMER))return DefWindowProcW(win,msg,wp,lp);
    if(busy)return 0;
    Guard guard;
    if(!enabled() || !current()){close();return 0;}
    if(msg==WM_TIMER){
        if(IsWindowEnabled(GetDlgItem(w,Stop)) && sample::selection.ref.empty())close();
        return 0;
    }
    int id=LOWORD(wp),code=HIWORD(wp);
    if(!lp || (HWND)lp!=GetDlgItem(w,id) || !IsWindowEnabled((HWND)lp))return 0;
    if(id==List){
        if(code==LBN_SELCHANGE && !selectRow(index()))unavailable();
        if(code==LBN_DBLCLK && !navigate(Enter))unavailable();
    }else if(code==BN_CLICKED){
        if(id==Cancel)close();
        else if(id==Stop){sample::revoke();close();}
        else if((id==Up || id==Enter || id==Allow) && !navigate(id))unavailable();
    }
    return 0;
}catch(...){close();return 0;}

static bool controls(){
    RECT owner{};GetWindowRect(mainWindow,&owner);
    MONITORINFO m{sizeof(m),{},{},0};
    if(!GetMonitorInfoW(MonitorFromRect(&owner,MONITOR_DEFAULTTONEAREST),&m))return false;
    auto area=m.rcWork;
    using GetDpi=UINT(WINAPI*)(HWND);
    auto getDpi=(GetDpi)(void*)GetProcAddress(GetModuleHandleW(L"user32.dll"),"GetDpiForWindow");
    int fit=std::min((area.right-area.left-24)*96/680,(area.bottom-area.top-64)*96/480);
    int dpi=std::min(getDpi ? int(getDpi(mainWindow)) : 96,std::max(72,fit));
    auto px=[&](int n){return MulDiv(n,dpi,96);};
    em=px(14);
    font=CreateFontW(-em,0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
        OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,DEFAULT_QUALITY,DEFAULT_PITCH,L"Microsoft YaHei UI");
    RECT outer{0,0,px(680),px(480)};
    if(!font || !AdjustWindowRectEx(&outer,WS_POPUP|WS_CAPTION|WS_SYSMENU,FALSE,WS_EX_TOOLWINDOW))return false;
    int width=outer.right-outer.left,height=outer.bottom-outer.top;
    auto x=std::max(area.left,std::min((owner.left+owner.right-width)/2,area.right-width));
    auto y=std::max(area.top,std::min((owner.top+owner.bottom-height)/2,area.bottom-height));
    if(!SetWindowPos(w,nullptr,x,y,width,height,SWP_NOACTIVATE|SWP_NOZORDER))return false;
    auto item=[&](int id,const wchar_t *kind,const wchar_t *text,DWORD style,int left,int top,int cx,int cy){
        auto c=CreateWindowExW(0,kind,text,WS_CHILD|WS_VISIBLE|style,px(left),px(top),px(cx),px(cy),
                               w,(HMENU)(intptr_t)id,module,nullptr);
        if(!c)return false;
        SendMessageW(c,WM_SETFONT,(WPARAM)font,FALSE);
        return true;
    };
    constexpr DWORD field=ES_READONLY|ES_MULTILINE|WS_VSCROLL;
    return item(Project,L"EDIT",L"",field,14,10,652,44) &&
        item(Scope,L"STATIC",L"本次绑定的所有 MCP 客户端（含已连接者）可按文件名核验所选目录及子目录中的 WAV，"
             L"并按原权限装样。只读、逐批确认或自动执行规则不变。停止、重选、断开、切换或重开工程、"
             L"替换目录都会使旧许可失效。停止许可不移除已加载的采样。",SS_NOPREFIX,14,60,652,72) &&
        item(Location,L"EDIT",L"",field,14,136,442,44) &&
        item(Up,L"BUTTON",L"上一级",0,466,138,96,32) &&
        item(Enter,L"BUTTON",L"进入目录",0,570,138,96,32) &&
        item(Hint,L"STATIC",L"",SS_NOPREFIX,14,184,652,24) &&
        item(List,L"LISTBOX",L"",WS_BORDER|WS_VSCROLL|WS_HSCROLL|LBS_NOTIFY|LBS_NOINTEGRALHEIGHT,14,208,652,142) &&
        item(Choice,L"EDIT",L"",field,14,358,652,64) &&
        item(Stop,L"BUTTON",L"停止许可",0,14,434,116,32) &&
        item(Cancel,L"BUTTON",L"取消",0,414,434,100,32) &&
        item(Allow,L"BUTTON",L"允许所选目录",0,522,434,144,32);
}
static bool show() try {
    if(busy || executing || GetCurrentThreadId()!=uiThread || !enabled() || !current())return false;
    if(w)return SetWindowPos(w,HWND_TOP,0,0,0,0,SWP_NOMOVE|SWP_NOSIZE|SWP_SHOWWINDOW)!=0;
    Guard guard;
    if(!registered){
        WNDCLASSW wc{};
        wc.lpfnWndProc=proc;wc.hInstance=module;wc.lpszClassName=name;
        wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);wc.hbrBackground=(HBRUSH)(COLOR_BTNFACE+1);
        if(!RegisterClassW(&wc))return false;
        registered=true;
    }
    w=CreateWindowExW(WS_EX_TOOLWINDOW,name,L"MARINE MCP · 额外采样目录",WS_POPUP|WS_CAPTION|WS_SYSMENU,
                      0,0,0,0,mainWindow,nullptr,module,nullptr);
    if(!w || !controls() || !SetTimer(w,1,500,nullptr)){close();return false;}
    {
        sample::Folder root;
        if(!sample::folder(L"",root) || !display(root,L""))unavailable();
    }
    ShowWindow(w,SW_SHOW);
    return w!=nullptr;
}catch(...){close();return false;}
}
