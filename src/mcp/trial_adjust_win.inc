// The panel can only show this editor. Only its explicit Generate button
// proposes values, on the same UI thread as the client's advance().
namespace adjust {
struct Slot {
    std::wstring unit,label;
    double low=0,high=0;
    bool integer=false;
    bool accepts(double v)const{
        return std::isfinite(v) && v>=low && v<=high && (!integer || v==std::trunc(v));
    }
};
struct Editor {
    std::string stamp;
    bool automatic=false;
    std::vector<Slot> slots;
    std::vector<std::vector<double>> originals,drafts;
    unsigned source=0,index=0; // Both zero based inside this editor.
    bool valid=true,stale=false;
};
static ReviewUI ui;
static Editor edit;
static std::string decimal(double v){
    if(v==0 && std::signbit(v))return "-0.0";
    char text[64];
    return {text,std::to_chars(text,text+sizeof(text),v).ptr};
}
static bool parse(std::string_view text,double &value){
    if(text.empty())return false;
    auto end=text.data()+text.size();
    auto result=std::from_chars(text.data(),end,value);
    return result.ec==std::errc{} && result.ptr==end && std::isfinite(value);
}
static bool load(Editor &e){
    std::istringstream input(task.adjustRanges);
    std::string line;
    while(std::getline(input,line)){
        std::istringstream row(line);
        std::string unit,a,b,label;
        Slot s;
        if(e.slots.size()>=32 || !(row>>unit>>a>>b) || !std::getline(row,label) ||
           !parse(a,s.low) || !parse(b,s.high) || s.low>=s.high)return false;
        if(unit=="normalized")s.unit=L"FX 归一值";
        else if(unit=="delta_db")s.unit=L"推子变化 dB";
        else if(unit=="shift_ms")s.unit=L"起音偏移 ms";
        else if(unit=="velocity"){s.unit=L"目标力度";s.integer=true;}
        else if(unit=="velocity_delta"){s.unit=L"力度增量";s.integer=true;}
        else return false;
        s.label=wide(label.substr(1));
        if(s.label.empty() || !s.accepts(s.low) || !s.accepts(s.high))return false;
        e.slots.push_back(std::move(s));
    }
    if(e.slots.empty())return false;
    for(const auto &round:task.rounds){
        std::vector<double> values;
        std::string_view data=round.values;
        if(data.size()!=17*e.slots.size()-1)return false;
        for(const auto &s:e.slots){
            if(!values.empty()){
                if(data.front()!=',')return false;
                data.remove_prefix(1);
            }
            uint64_t bits=0;
            auto end=data.data()+16;
            auto result=std::from_chars(data.data(),end,bits,16);
            double v;
            std::memcpy(&v,&bits,sizeof v);
            if(result.ec!=std::errc{} || result.ptr!=end || !s.accepts(v))return false;
            values.push_back(v);
            data.remove_prefix(16);
        }
        e.originals.push_back(std::move(values));
    }
    e.drafts=e.originals;
    e.source=task.focus && task.focus<=task.rounds.size() ? task.focus-1 : unsigned(task.rounds.size()-1);
    return true;
}
static HWND child(int id){return GetDlgItem(ui.w,id);}
static unsigned changed(){
    unsigned n=0;
    for(unsigned i=0;i<edit.slots.size();++i)
        if(edit.drafts[edit.source][i]!=edit.originals[edit.source][i])++n;
    return n;
}
static std::wstring label(unsigned i){
    auto mark=edit.drafts[edit.source][i]!=edit.originals[edit.source][i] ? L"* " : L"  ";
    return mark+std::to_wstring(i+1)+L"   "+edit.slots[i].unit;
}
static void update(){
    if(!ui.w || edit.slots.empty() || edit.stale)return;
    const auto &s=edit.slots[edit.index];
    wchar_t value[80]{};
    GetWindowTextW(child(28),value,80);
    std::string text;
    for(auto c:value){
        if(!c)break;
        text+=c<128 ? char(c) : '?';
    }
    if(text.size()>1 && text[0]=='+' && text[1]!='-')text.erase(0,1);
    double v;
    edit.valid=GetWindowTextLengthW(child(28))<=64 && parse(text,v) && s.accepts(v);
    if(edit.valid){
        auto &draft=edit.drafts[edit.source][edit.index];
        auto old=label(edit.index);
        draft=v;
        auto next=label(edit.index);
        if(old!=next){
            auto list=child(24);
            auto top=SendMessageW(list,LB_GETTOPINDEX,0,0);
            SendMessageW(list,LB_DELETESTRING,edit.index,0);
            SendMessageW(list,LB_INSERTSTRING,edit.index,(LPARAM)next.c_str());
            SendMessageW(list,LB_SETCURSEL,edit.index,0);
            SendMessageW(list,LB_SETTOPINDEX,top,0);
        }
        int pos=s.integer ? int(v-s.low) : int(std::lround((v-s.low)/(s.high-s.low)*1000));
        SetScrollPos(child(27),SB_CTL,pos,TRUE);
    }
    unsigned n=changed();
    EnableWindow(child(3),edit.valid && n);
    ui.label(13,!edit.valid ? (s.integer ? L"请输入范围内的整数" : L"请输入范围内的数值") :
             n ? L"本轮已调 "+std::to_wstring(n)+L" 项 · 生成后点选回听" : L"改动后可生成新一轮，原轮保留");
}
static void refreshSlot(){
    const auto &s=edit.slots[edit.index];
    auto original=edit.originals[edit.source][edit.index];
    ui.label(25,L"参数 "+std::to_wstring(edit.index+1)+L"   /   "+s.unit+(s.integer ? L"（整数）" : L""));
    SetWindowTextW(child(12),s.label.c_str());
    ui.label(26,L"范围   "+wide(decimal(s.low))+L"   至   "+wide(decimal(s.high)));
    ui.label(30,L"来源值   "+wide(decimal(original))+L"     ·     拖动粗调，输入数值精调");
    SetScrollRange(child(27),SB_CTL,0,s.integer ? int(s.high-s.low) : 1000,TRUE);
    SetWindowTextW(child(28),wide(decimal(edit.drafts[edit.source][edit.index])).c_str());
    update();
}
static void refreshList(){
    auto list=child(24);
    SendMessageW(list,LB_RESETCONTENT,0,0);
    for(unsigned i=0;i<edit.slots.size();++i)
        SendMessageW(list,LB_ADDSTRING,0,(LPARAM)label(i).c_str());
    SendMessageW(list,LB_SETCURSEL,edit.index,0);
    refreshSlot();
}
static void scroll(WPARAM wp){
    const auto &s=edit.slots[edit.index];
    int pos=GetScrollPos(child(27),SB_CTL);
    int end=s.integer ? int(s.high-s.low) : 1000;
    switch(LOWORD(wp)){
        case SB_THUMBPOSITION:case SB_THUMBTRACK:pos=HIWORD(wp);break;
        case SB_LINELEFT:--pos;break;
        case SB_LINERIGHT:++pos;break;
        case SB_PAGELEFT:pos-=std::max(end/10,1);break;
        case SB_PAGERIGHT:pos+=std::max(end/10,1);break;
        case SB_LEFT:pos=0;break;
        case SB_RIGHT:pos=end;break;
        default:return;
    }
    double v=pos<=0 ? s.low : pos>=end ? s.high : s.low+(s.high-s.low)*pos/end;
    SetWindowTextW(child(28),wide(decimal(v)).c_str());
}
static bool live(){
    return reviewed && task.active && stillValid() && !plans.at(waiting).listenOnce &&
           !audition.baseline.empty() && !task.rounds.empty() && offline.reply.empty();
}
static bool fresh(){
    return !edit.stale && live() && edit.stamp==replayStamp() && edit.automatic==autoApprove &&
           task.rounds.size()<task.limit;
}
static void remaining(){
    const auto until=plans.at(waiting).until,now=GetTickCount64();
    auto seconds=until>now ? (until-now+999)/1000 : 0;
    ui.label(21,L"来源轮   ·   剩余 "+std::to_wstring(seconds)+L" 秒");
}
static void generate(){
    if(!edit.valid || !changed())return;
    std::string packed,values;
    for(double v:edit.drafts[edit.source]){
        if(!packed.empty()){packed+=',';values+=',';}
        uint64_t bits;
        std::memcpy(&bits,&v,sizeof bits);
        char hex[16];
        auto end=std::to_chars(hex,hex+16,bits,16).ptr;
        packed.append(16-(end-hex),'0').append(hex,end);
        values+=decimal(v);
    }
    auto n=unsigned(task.rounds.size()+1);
    std::string row=R"({"round":)"+std::to_string(n)+R"(,"from_round":)"+
        std::to_string(edit.source+1)+R"(,"values":[)"+values+"]}";
    auto args=waiting+" "+plans.at(waiting).key+" "+std::to_string(n)+" "+packed;
    auto result=advance("propose",args,task.owner,row);
    if(!ui.w)return; // A source conflict or cancellation already dismissed the whole review.
    if(task.localTrials.count(n)){
        DestroyWindow(ui.w);
        if(reviewWindow)reviewUI.raise(); // Playback always needs another explicit click.
        return;
    }
    ui.label(13,result.find("MIDI_RESOLUTION")!=result.npos ? L"偏移不足一个脉冲，请重新调整" :
                result.find("NOTE_OVERLAP")!=result.npos ? L"音符重叠，请重新调整" : L"本轮未提交，请核对参数和任务");
}
static bool show(){
    auto n=std::to_wstring(task.rounds.size()+1)+L"/"+std::to_wstring(task.limit);
    std::wstring header=L"仅调下列参数，其余固定  ·  提交后对方可见数值";
    if(offline.share)header+=L"和 WAV";
    header+=task.write ? L"  ·  对方选轮后可写入" : L"  ·  仅比较";
    auto w=ui.create(L"MARINE  //  MCP   ·   接着调",ReviewUI::Adjust);
    if(!w)return false;
    if(!ui.child(L"STATIC",header.c_str(),11,SS_OWNERDRAW) ||
       !ui.child(L"STATIC",L"",21) ||
       !ui.child(L"COMBOBOX",L"",22,CBS_DROPDOWNLIST|WS_VSCROLL) ||
       !ui.child(L"STATIC",L"可调参数   * 已改",23) ||
       !ui.child(L"LISTBOX",L"",24,LBS_NOTIFY|LBS_NOINTEGRALHEIGHT|WS_VSCROLL|WS_BORDER) ||
       !ui.child(L"STATIC",L"",25) ||
       !ui.child(L"EDIT",L"",12,ES_MULTILINE|ES_READONLY|ES_AUTOVSCROLL|WS_VSCROLL) ||
       !ui.child(L"STATIC",L"",26) ||
       !ui.child(L"SCROLLBAR",L"",27,SBS_HORZ) ||
       !ui.child(L"EDIT",L"",28,ES_AUTOHSCROLL|WS_BORDER) ||
       !ui.child(L"BUTTON",L"还原该参数",29) ||
       !ui.child(L"STATIC",L"",30) ||
       !ui.child(L"STATIC",L"",13) ||
       !ui.child(L"BUTTON",L"回听来源轮",4) ||
       !ui.child(L"BUTTON",L"取消",2) ||
       !ui.child(L"BUTTON",(L"生成第 "+n+L" 轮").c_str(),3) ||
       !SetTimer(w,1,250,nullptr) || !ui.show(false))return false;
    for(unsigned i=1;i<=task.rounds.size();++i){
        auto row=L"第 "+std::to_wstring(i)+L" 轮"+(task.localTrials.count(i) ? L" · 本机调整" : L"");
        if(SendMessageW(child(22),CB_ADDSTRING,0,(LPARAM)row.c_str())!=i-1)return false;
    }
    SendMessageW(child(22),CB_SETCURSEL,edit.source,0);
    refreshList();remaining();
    if(!SetWindowPos(w,HWND_TOP,0,0,0,0,SWP_NOMOVE|SWP_NOSIZE|SWP_SHOWWINDOW))return false;
    SetFocus(child(28));SendMessageW(child(28),EM_SETSEL,0,-1);
    return true;
}
static bool message(UINT msg,WPARAM wp,LPARAM lp,LRESULT &result){
    if(msg==WM_NCDESTROY)edit={};
    if(ui.message(msg,wp,lp,result))return true;
    if(msg==WM_CLOSE){DestroyWindow(ui.w);return true;}
    if(msg!=WM_TIMER && msg!=WM_COMMAND && msg!=WM_HSCROLL)return false;
    auto id=LOWORD(wp),code=HIWORD(wp);
    if(msg==WM_COMMAND && (!lp || child(id)!=HWND(lp)))return false;
    if(msg==WM_COMMAND && id==2 && code==BN_CLICKED){DestroyWindow(ui.w);return true;}
    if(msg==WM_COMMAND && id==28){
        if(code==EN_CHANGE)update();
        return true;
    }
    if(executing)return true;
    if(!fresh()){
        if(ui.w && !edit.stale){
            edit.stale=true;
            KillTimer(ui.w,1);
            for(int id:{3,4,22,24,27,28,29})EnableWindow(child(id),FALSE);
            ui.label(21,L"来源轮   ·   已失效");
            ui.label(13,L"任务或轮次已变化，请重新打开");
        }
        return true;
    }
    if(msg==WM_TIMER){ui.refresh();remaining();return true;}
    if(msg==WM_HSCROLL){
        if(HWND(lp)==child(27))scroll(wp);
        return true;
    }
    if(id==22 && code==CBN_SELCHANGE){
        auto n=SendMessageW(child(22),CB_GETCURSEL,0,0);
        if(n>=0 && size_t(n)<edit.drafts.size()){edit.source=unsigned(n);refreshList();}
    }else if(id==24 && code==LBN_SELCHANGE){
        auto i=SendMessageW(child(24),LB_GETCURSEL,0,0);
        if(i>=0 && size_t(i)<edit.slots.size()){edit.index=unsigned(i);refreshSlot();}
    }else if(id==29 && code==BN_CLICKED){
        edit.drafts[edit.source][edit.index]=edit.originals[edit.source][edit.index];
        refreshList();
    }else if((id==3 || id==4) && code==BN_CLICKED){
        if(playState()!=0){ui.label(13,L"请先停止走带");return true;}
        executing=true;
        if(id==3)generate();
        else if(!playReview(edit.source+1) && ui.w)ui.label(13,L"无法回听，请核对任务");
        executing=false;
    }
    return true;
}
static const char *call(const char *command) try {
    if(GetCurrentThreadId()!=uiThread || !command)return "";
    std::string_view cmd(command,strnlen(command,131073));
    if(cmd.substr(0,7)=="ranges "){
        // Only the fixed, currently claimed 'begin' Action can supply labels.
        if(cmd.size()>131072 || !executing || !active || !taken || !actionReply.empty() ||
           waiting.empty() || task.active || !task.adjustRanges.empty() || !current())return "";
        auto sep=payload.find(' ',session.size()+1);
        const auto &p=plans.at(waiting);
        if(sep==payload.npos || payload.compare(sep+1,payload.npos,"begin "+p.evidence+" "+p.ops))return "";
        task.adjustRanges=cmd.substr(7);
        return "ok";
    }
    if(cmd.size()>64 || executing || !live())return "";
    auto stamp=replayStamp();
    bool open=cmd=="open "+stamp;
    if(!open && cmd!="check "+stamp)return "changed";
    if(task.rounds.front().values=="-")return "fixed";
    if(task.rounds.size()>=task.limit)return "limit";
    if(task.adjustRanges.empty())return "";
    if(!open)return "ok";
    if(playState()!=0)return "transport";
    if(ui.w && fresh()){SetForegroundWindow(ui.w);return "ok";}
    if(ui.w)DestroyWindow(ui.w);
    Editor next;
    next.stamp=stamp;next.automatic=autoApprove;
    if(!load(next))return "";
    edit=std::move(next);
    if(show())return "ok";
    if(ui.w)DestroyWindow(ui.w);
    edit={};
    return "";
}catch(...){return "";}
static void *args(void **argv,int n){
    return (void*)call(n==1 && argv ? (const char*)argv[0] : nullptr);
}
static char def[]="const char*\0const char*\0command\0Open the local comparison editor. No selection, authorization or writes.\0";
}
