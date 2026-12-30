// UI-thread only. Plans belong to the bound REAPER instance, never to the
// stdio adapter. There is deliberately no wire verb for approving a write.
// Positioned audio kept on this computer. Remote clips still use the
// original four-second payload. The candidate cache has the same budget.
static constexpr unsigned localRenderMs=16000, candidateMs=80000;
struct Plan {
    std::string ops, evidence, key, result;
    ULONGLONG until;
    bool listenOnce=false; // Only the explicit, zero-edit audition entry point.
    bool metricsOnly=false; // A one-shot measurement never opens a playback or download slot.
    bool sharesAudio=false; // Part of the immutable preview, even after the operation text is released.
    unsigned requested=0;
    std::string readback;
    ULONG localOwner=0; // A local trial's ordinary receipt can itself contain the edited values.
};
static bool reviewed=false;
// A host-only choice for this open project binding. A reconnect can start
// a new task, but clientProcess and task.owner still guard an existing one.
// The project-load observer invalidates this binding even on same-path reload.
static bool autoApprove=false;

static std::map<std::string,Plan> plans;
static std::map<std::string,std::string> keys;
// Private post-write images are optional. Evict images only, never receipts or keys.
static std::vector<std::string> recentImages;
static std::string waiting;
static HWND reviewWindow,approveButton,clockLabel;
static HANDLE clientProcess;
#include "render_win.inc"
#include "review_ui_win.inc"
struct Round {
    std::string values,reply,audio,midi;
    // The renderer's original float format. At most 80 seconds of stereo candidates
    // in one live task (30,720,000 bytes). Never persisted in status history.
    std::vector<float> samples;
    double peak;
};
// Only the latest explicit opinion lives with the comparison. The completed
// range is frozen at the click, even when the next round arrives.
struct ListenFeedback {
    uint64_t revision=0;
    unsigned through=0,round=0;
    std::string choice="unset";

    std::string field() const{
        return R"("listen_feedback":{"revision":)"+std::to_string(revision)+
               R"(,"through_round":)"+std::to_string(through)+R"(,"choice":")"+choice+"\""+
               (round ? R"(,"round":)"+std::to_string(round) : "")+"}";
    }
};
struct ReplayWindow {
    unsigned start=0,ms=0;
    std::string position,source,track;
    bool read();
    std::string fields() const;
};
struct ListenMoments {
    struct Item {
        uint64_t id;
        unsigned round,offset,end;
        bool estimate;
        std::string intent;
    };
    std::vector<Item> items;
    uint64_t revision=0;
    ReplayWindow window;
    std::string reply;
    std::string field() const;
};
struct ListenCue {
    uint64_t revision=0;
    unsigned round=0,offset=0,end=0;
    std::string surface,field;
    void expire();
};
struct Task {
    ULONG owner=0;
    unsigned limit=0;
    bool write=false,active=false;
    std::string first; // Explicit proposal (or "-" for a fixed patch), until the baseline is ready.
    std::vector<Round> rounds;
    unsigned focus=0; // Local playback only. Never a selection for writeback.
    double localPeak=1;
    ListenFeedback feedback;
    std::string feedbackTicket;
    unsigned heard=0; // Last successful play, including original (0). Independent of focus.
    std::string heardSurface; // A reopened deck never inherits the previous excerpt controls.
    ListenMoments moments;
    ListenCue cue;
    std::string adjustRanges;
    std::map<unsigned,std::string> localTrials; // Includes a pending render, private until completed.
    unsigned localSeen=0;
};
static Task task;
static uint64_t gallery=0; // Invalidate a menu left open across reviews.
static constexpr int ttl=600,reviewSeconds=120;
static std::string failure(const char *code,const char *state="rejected"){
    auto s=std::string("{\"error\":\"")+code+"\",\"state\":\""+state+"\"";
    if(std::string(state)!="unknown")s+=",\"writes_performed\":0";
    return s+"}";
}
static std::string extend(std::string json,const std::string &fields){
    if(json.size()<2 || json.front()!='{' || json.back()!='}')return failure("INVALID_RESULT","unknown");
    json.pop_back();return json+","+fields+"}";
}
static std::string linked(const std::string &id,const Plan &p){
    std::string projectField=p.result.find("\"project_ref\":")==std::string::npos ?
        "\"project_ref\":\"p_"+session+"\"," : "";
    if(p.listenOnce)projectField+=R"("listen_once":true,)";
    if(p.metricsOnly)projectField+=R"("metrics_only":true,)";
    if(id==waiting && !task.first.empty() && task.first!="-")projectField+=R"("pending_round":1,)";
    if(id==waiting && offline.loading)projectField+=R"("phase":"loading_snapshot",)";
    if(p.ops.rfind("y,stems,",0)==0 && p.result.find("\"files_created\":")==p.result.npos){
        StemDelivery requested;
        if(requested.parse(p.ops))projectField+=requested.receipt(false,id==waiting)+",";
    }
    return extend(p.result,projectField+"\"plan_id\":\""+id+
                           "\",\"idempotency_key\":\""+p.key+"\"");
}
static void dismiss(){
    HWND w=reviewWindow;
    auto *measurement=!waiting.empty() && plans.at(waiting).metricsOnly ? &plans.at(waiting) : nullptr;
    reviewWindow=approveButton=clockLabel=nullptr;
    waiting.clear();
    task={};audition.stop();audition={};
    const bool clean=offline.close();
    if(measurement)measurement->result=extend(measurement->result,
        clean ? R"("cleanup_pending":false)" : R"("cleanup_pending":true)");
    if(clientProcess)CloseHandle(clientProcess);
    clientProcess=nullptr;
    if(w)DestroyWindow(w);
}
static void finishComparison(Plan &p){
    p.result=R"({"state":"compared","writes_performed":0,"selected_round":0})";
    p.localOwner=0; // Baseline and clean cancellations carry no local values.
    if(!audition.summary.empty())p.result=extend(p.result,audition.summary);
    p.ops.clear();p.evidence.clear();
    dismiss();
}
static void clearReview(){
    autoApprove=false;
    dismiss();plans.clear();keys.clear();recentImages.clear();reviewed=false;
}
static bool keepEvents(std::string_view ops){
    while(!ops.empty()){
        auto end=ops.find(' ');
        auto op=ops.substr(0,end);
        if(op.substr(0,2)=="A," || op.substr(0,2)=="a,")return true;
        if(op.substr(0,2)=="e,"){
            auto item=op.find(',',2);
            if(item!=op.npos && op.find(",notes,",item+1)==item+17)return true;
        }
        if(end==ops.npos)break;
        ops.remove_prefix(end+1);
    }
    return false;
}
static std::string writePlan(Plan &p,const std::string &cmd){
    if(!keepEvents(p.ops))return invokeLua(cmd);
    auto body=invokeLua(cmd+" @capture");
    if(body.rfind("@readback ",0)!=0)return body;
    auto end=body.find('\n');
    if(end==body.npos)return failure("COMPLETION_UNVERIFIED","unknown");
    if(end>10 && end-10<=448*1024){
        if(recentImages.size()==16){
            std::string().swap(plans.at(keys.at(recentImages.front())).readback);
            recentImages.erase(recentImages.begin());
        }
        recentImages.push_back(p.key);
        p.readback=body.substr(10,end-10);
    }
    return body.substr(end+1);
}
static void finishStems(std::string base){
    auto &p=plans.at(waiting);
    offline.stems.release();
    auto stems=std::move(offline.stems);
    bool clean=offline.close();
    p.result=extend(base,stems.receipt(!clean));
    p.ops.clear();p.evidence.clear();
    dismiss();
}
static void cancel(const char *code,const char *state){
    if(!waiting.empty() && !offline.stems.items.empty()){
        finishStems(offline.stems.delivered ?
            extend(failure("OUTPUT_PARTIAL","partial"),std::string("\"cause\":\"")+code+"\"") : failure(code,state));
        return;
    }
    if(!waiting.empty()){
        auto &p=plans.at(waiting);
        p.result=failure(code,state);p.localOwner=0;
    }
    dismiss();
}
static bool stillValid(){
    if(waiting.empty())return false;
    if(!current())cancel("PROJECT_CHANGED","cancelled");
    else if(playState()&4)cancel("RECORDING","cancelled");
    else if(WaitForSingleObject(clientProcess,0)!=WAIT_TIMEOUT)cancel("CLIENT_DISCONNECTED","cancelled");
    else if(GetTickCount64()>=plans.at(waiting).until)cancel("PLAN_EXPIRED","expired");
    return !waiting.empty();
}
static void showRound(unsigned index){
    task.focus=index;
    reviewUI.label(5,L"试听第 "+std::to_wstring(index)+L" 轮");
    EnableWindow(GetDlgItem(reviewWindow,5),TRUE);
    if(task.rounds.size()>1){
        for(int id:{7,8})ShowWindow(GetDlgItem(reviewWindow,id),SW_SHOWNOACTIVATE);
        EnableWindow(GetDlgItem(reviewWindow,7),index>1);
        EnableWindow(GetDlgItem(reviewWindow,8),index<task.rounds.size());
    }
}
static void candidate(Plan &p,const std::string &trial,const std::string &values){
    auto round=task.rounds.size()+1;
    p.result=extend(trial,"\"round\":"+std::to_string(round));
    const auto &pcm=audition.candidate;
    task.rounds.push_back({values,linked(waiting,p),audition.summary,offline.midi,
                           {pcm.begin(),pcm.end()},audition.monitorPeak()});
    audition.stop();
    if(!pcm.empty()){
        task.localPeak=std::max(task.localPeak,task.rounds.back().peak);
        showRound(unsigned(round));
    }
}
static void queueTrial(Plan &p,unsigned round,const std::string &values,const std::string &trial){
    if(offline.process){
        if(!offline.queue(p,round,values,trial))cancel("RENDERER_UNAVAILABLE","rejected");
        else audition.stop(); // The local replay menu is unavailable until this render finishes.
    }else candidate(p,trial,values);
}
// The host owns this continuation through ASK and asynchronous baseline
// rendering. A lost apply reply never requires a second submission.
static void firstTrial(Plan &p){
    if(!stillValid())return;
    if(usesRack(p) && !rackMatches()){cancel("RACK_OUTPUT_UNAVAILABLE","rejected");return;}
    auto values=std::move(task.first);
    task.first.clear();
    auto trial=invokeLua("trial "+p.evidence+" "+values+" "+p.ops);
    if(!stillValid())return;
    if(trial.find(R"("state":"candidate")")==trial.npos){
        p.result=std::move(trial);dismiss();return;
    }
    queueTrial(p,1,values,trial);
}
static void fileDone(Plan &p,std::string result){
    const std::string state=R"("state":"file_ready")";
    result.replace(result.find(state),state.size(),R"("state":"exported","files_created":)"+
                   std::to_string(offline.tones.empty()?1:offline.published));
    p.result=std::move(result);
    p.ops.clear();p.evidence.clear();
    dismiss();
}
// Re-read the original (including the full dependency proof) once before
// staging and again at every publication boundary. Keep cancellation live
// between ticks. There is no rerender or rollback of already released files.
static void deliverStems(const std::string &state){
    auto &p=plans.at(waiting);
    auto &group=offline.stems;
    if((!group.staged && !group.items.front().dst) || state=="deliver"){
        if(usesRack(p) && !rackMatches()){cancel("RACK_OUTPUT_UNAVAILABLE","rejected");return;}
        auto checked=invokeLua("commit "+p.evidence+" "+p.ops);
        if(!stillValid())return;
        if(checked.rfind(group.header,0)!=0){
            cancel("SOURCE_CHANGED","rejected");return;
        }
        if(auto err=group.available()){cancel(err,"rejected");return;}
        if(!stillValid())return;
    }
    if(state=="stage"){
        if(auto err=group.stage())cancel(err,"rejected");
        return;
    }
    if(auto err=group.publishOne()){cancel(err,"rejected");return;}
    if(group.delivered==group.items.size()){
        auto &result=offline.reply;
        const std::string ready=R"("state":"file_ready")";
        result.replace(result.find(ready),ready.size(),R"("state":"exported")");
        const std::string warnings=R"("warnings":[])";
        if(std::any_of(group.items.begin(),group.items.end(),[](const auto &item){return item.peak>1;}) &&
           result.find(warnings)!=result.npos)
            result.replace(result.find(warnings),warnings.size(),R"("warnings":["SAMPLE_PEAK_OVER_0_DBFS"])");
        finishStems(result);
    }else{
        p.result=extend(R"({"state":"rendering","writes_performed":0})",group.receipt(false,true));
    }
}
// A ready worker result is still private. Reuse the same non-writing proof
// used for approval, so a newer audition, FX edit or temporary solo cannot
// publish a stale file. A selection or loop alone is not an audio dependency.
static bool currentAudio(const Round *replay=nullptr){
    if(!stillValid())return false;
    auto &p=plans.at(waiting);
    if(usesRack(p) && !rackMatches()){cancel("RACK_OUTPUT_UNAVAILABLE","rejected");return false;}
    const bool file=!offline.output.empty();
    const auto phase=file ? "commit " : offline.number ? "trial " : "begin ";
    const auto expected=file ? R"("state":"file_ready")" :
                     offline.number ? R"("state":"candidate")" : R"("state":"authorized")";
    // A stored round has its own proposal and copy readback, including new
    // MIDI take identities. Never prove it with the latest round's evidence.
    const auto &midi=replay ? replay->midi : offline.midi;
    const auto &values=replay ? replay->values : offline.values;
    auto checked=invokeLua(phase+p.evidence+midi+" "+(offline.number ? values+" " : "")+p.ops,!offline.process);
    if(!stillValid())return false;
    if(checked.find(expected)==checked.npos){
        cancel(file && checked.find(R"("error":"OUTPUT_EXISTS")")!=checked.npos ?
               "OUTPUT_EXISTS" : "SOURCE_CHANGED","rejected");
        return false;
    }
    return true;
}
// Human playback is independent of remote WAV permission and explicit
// selection. Check the exact same live review and source before any replay.
static bool playReview(unsigned index){
    if(!task.active || !stillValid() || plans.at(waiting).metricsOnly || playState()!=0 ||
       !offline.reply.empty() || index>task.rounds.size() || audition.baseline.empty())return false;
    const Round *take=index ? &task.rounds[index-1] : nullptr;
    // The pre-FX estimator has no worker. Recheck its baseline stem bytes
    // without replacing either the latest trial or the local replay choice.
    if(!currentAudio(offline.process ? take : nullptr))return false;
    bool played=take ? audition.listen(take->samples,task.localPeak) :
                       audition.listen(audition.baseline,std::max(task.localPeak,audition.monitorPeak()));
    if(!played)return false;
    task.heard=index;
    if(take)showRound(index);
    return true;
}
static void countdown(){
    if(!stillValid())return;
    reviewUI.refresh();
    if(!offline.reply.empty()){
        std::string state;
        try{
            state=offline.read();
            if(state=="stage" || state=="deliver"){deliverStems(state);return;}
            if(state=="single" || state=="ready"){
                if(!currentAudio())return;
                if(state=="single"){
                    if(auto err=publish(offline.root/"output.wav",offline.output)){cancel(err,"rejected");return;}
                    state="published";
                }
            }
        }catch(const fs::filesystem_error &){cancel("OUTPUT_FAILED","rejected");return;}
        if(!state.empty()){
            if(state=="published"){fileDone(plans.at(waiting),offline.reply);return;}
            if(offline.published){
                // Only a prefix of the ordered changes was published. Never
                // unlink another process's file or silently retry this batch.
                plans.at(waiting).result=extend(failure("OUTPUT_PARTIAL","partial"),
                    "\"files_created\":"+std::to_string(offline.published));
                dismiss();return;
            }
            if(state=="RENDERER_DIALOG_BLOCKED"){
                if(!offline.stems.items.empty()){finishStems(extend(failure(state.c_str()),offline.blockedDetails()));return;}
                plans.at(waiting).result=extend(failure(state.c_str()),offline.blockedDetails());
                dismiss();return;
            }
            if(state!="ready"){cancel(state.c_str(),"rejected");return;}
            auto &p=plans.at(waiting);
            // currentAudio() rechecked the original and the approved source.
            // Finish here even if the client stopped polling or lost its reply.
            if(p.metricsOnly){finishComparison(p);return;}
            auto result=extend(offline.reply,audition.summary);
            if(offline.number)candidate(p,result,offline.values);
            else{
                p.result=std::move(result);
                ShowWindow(GetDlgItem(reviewWindow,4),SW_SHOWNOACTIVATE);
                if(p.listenOnce && !offline.share){
                    reviewUI.label(4,L"播放片段");
                    reviewUI.label(2,L"结束试听");
                    if(autoApprove)reviewUI.raise(); // Show controls without starting playback.
                }
                if(task.limit)ShowWindow(GetDlgItem(reviewWindow,5),SW_SHOWNOACTIVATE);
                EnableWindow(GetDlgItem(reviewWindow,5),FALSE);
            }
            offline.reply.clear();
            if(!offline.number && !task.first.empty()){
                firstTrial(p);
                if(waiting.empty())return;
            }
        }
    }
    auto end=plans.at(waiting).until,now=GetTickCount64();
    auto n=(end>now ? end-now+999 : 0)/1000;
    auto suffix=offline.loading ? L" 秒   ·   正在打开渲染副本" :
        !offline.reply.empty() ? L" 秒   ·   渲染中" :
        task.active && plans.at(waiting).listenOnce ? L" 秒   ·   单次试听" : task.active ? L" 秒   ·   "+std::to_wstring(task.rounds.size())+L"/"+std::to_wstring(task.limit)+L" 轮" : L" 秒  ·  超时取消";
    if(playState()!=0)audition.stop();
    reviewUI.label(13,L"剩余 "+std::to_wstring(n)+suffix);
}
static void executeReviewed();
static bool showReview(const std::string &id,ULONG caller,const std::string &summary,const std::string &first){
    if(!caller || summary.empty() || summary.size()>64000 || !IsWindow(mainWindow))return false;
    auto text=wide(summary);
    if(text.empty())return false;
    for(size_t i=0;(i=text.find(L'\n',i))!=std::wstring::npos;i+=2)text.replace(i,1,L"\r\n");
    clientProcess=OpenProcess(SYNCHRONIZE,FALSE,caller);
    if(!clientProcess)return false;
    waiting=id;task.owner=caller;task.first=first;
    ++gallery;
    bool scoped=plans.at(id).ops.rfind("q,",0)==0;
    bool output=plans.at(id).ops.rfind("y,",0)==0;
    if(plans.at(id).ops.rfind("y,first,",0)==0){
        fs::path dst;
        if(auto err=firstTarget(plans.at(id).ops,dst)){cancel(err,"rejected");return true;}
        text+=L"\r\n"+dst.wstring();
    }
    if(autoApprove && !scoped && !output){
        if(stillValid())executeReviewed();
        return true;
    }
    if(infoUI.w)DestroyWindow(infoUI.w);
    reviewWindow=reviewUI.create(scoped ? L"MARINE  //  MCP   ·   确认本批任务范围" :
                                         L"MARINE  //  MCP   ·   确认本批工程修改",ReviewUI::Review);
    if(!reviewWindow)return false;
    char name[512]{};
    projectName(bound,name,sizeof(name));
    std::wstring header=L"本机桥接  PID "+std::to_wstring(caller)+L"     /     工程  "+wide(name);
    if(!reviewUI.child(L"STATIC",header.c_str(),11,SS_OWNERDRAW))return false;
    auto edit=reviewUI.child(L"EDIT",text.c_str(),12,
                             ES_MULTILINE|ES_READONLY|ES_AUTOVSCROLL|WS_VSCROLL);
    if(!edit || GetWindowTextLengthW(edit)!=int(text.size()))return false;
    clockLabel=reviewUI.child(L"STATIC",L"",13);
    if(scoped){
        for(int i:{4,5,7,8}){
            // The comparison is between rounds. Both can use the same IN MIX B.
            auto b=reviewUI.child(L"BUTTON",i==4 ? L"试听基线" : i==5 ? L"试听候选" : i==7 ? L"‹" : L"›",i);
            if(!b)return false;
            ShowWindow(b,SW_HIDE);
        }
    }
    if(!reviewUI.child(L"BUTTON",L"拒绝",2))return false;
    const bool share=plans.at(id).sharesAudio;
    approveButton=reviewUI.child(L"BUTTON",share ? L"授权并允许发送音频" :
                        scoped ? L"授权此范围" : output ? L"生成本地文件" : L"应用这批修改",3);
    if(!approveButton || !clockLabel || !SetTimer(reviewWindow,1,180,nullptr))return false;
    countdown();
    // The user may only be trying an out-of-project file. AUTO for the
    // project never implicitly includes that uncommitted source.
    const bool automatic=autoApprove && !usesMix(plans.at(id));
    if(!reviewWindow || !reviewUI.show(!automatic))return false;
    // A scoped task still needs the existing timer and A/B controls. Keep the
    // window hidden until the user asks for status. Never bypass Lua checks.
    if(automatic && stillValid())executeReviewed();
    return true;
}
// Called with the dispatch/reentrancy guard held, for both approval modes.
static void executeReviewed(){
    auto &p=plans.at(waiting);
    if(usesRack(p) && !rackMatches()){cancel("RACK_OUTPUT_UNAVAILABLE","rejected");return;}
    if(p.ops.rfind("y,",0)==0){
        auto checked=invokeLua("commit "+p.evidence+" "+p.ops);
        if(checked.find(R"("state":"file_ready")")==std::string::npos){
            p.result=checked;dismiss();return;
        }
        if(!stillValid())return;
        if(p.ops.rfind("y,first,",0)==0){
            if(auto err=saveFirst(p.ops))cancel(err,!std::strcmp(err,"FIRST_SAVE_UNVERIFIED") ? "unknown" : "rejected");
            else fileDone(p,std::move(checked));
        }else if(p.ops.rfind("y,save,",0)==0){
            if(auto err=saveSibling(p.ops))cancel(err,"rejected");
            else fileDone(p,std::move(checked));
        }else{
            if(p.ops.rfind("y,stems,",0)==0){
                try{
                    if(auto err=offline.stems.bind(p.ops,checked)){cancel(err,"rejected");return;}
                }catch(const fs::filesystem_error &){cancel("OUTPUT_UNAVAILABLE","rejected");return;}
                if(!stillValid())return;
            }
            if(!offline.queue(p,0,"",checked)){
                cancel(usesMix(p) ? "DECK_SOURCE_UNAVAILABLE" : "RENDERER_UNAVAILABLE","rejected");return;
            }
            task.active=true;p.until=GetTickCount64()+600000;
            ShowWindow(approveButton,SW_HIDE);
            SetWindowTextW(GetDlgItem(reviewWindow,2),L"终止任务");
            SetWindowTextW(reviewWindow,L"MARINE  //  MCP   ·   本地文件输出");
            reviewUI.started();
        }
        return;
    }
    if(p.ops.rfind("q,",0)==0){
        unsigned rounds,seconds,write;
        const bool native=p.ops.find(" r,")!=std::string::npos;
        if(std::sscanf(p.ops.c_str(),"q,%u,%u,%u,",&rounds,&seconds,&write)!=3 ||
           (!rounds && !native) || rounds>20 || seconds<5 || seconds>600 || write>1){
            cancel("BAD_SCOPE","rejected");
        }else{
            // The Action can pump window messages. A close or cancellation
            // during the source check already owns the terminal receipt.
            auto result=invokeLua("begin "+p.evidence+" "+p.ops);
            if(waiting.empty() || &plans.at(waiting)!=&p)return;
            p.result=std::move(result);
            if(p.result.find("\"state\":\"authorized\"")==std::string::npos)dismiss();
            else if(stillValid()){
                const bool fixed=native && p.result.find(R"("fixed_candidate":true)")!=p.result.npos;
                if(fixed)task.first="-";
                task.limit=fixed ? 1 : rounds;
                task.write=write;task.active=true;
                if(native && !offline.queue(p,0,"",p.result)){
                    cancel(usesMix(p) ? "DECK_SOURCE_UNAVAILABLE" : "RENDERER_UNAVAILABLE","rejected");
                    return;
                }
                p.until=GetTickCount64()+1000*seconds;
                ShowWindow(approveButton,SW_HIDE);
                SetWindowTextW(GetDlgItem(reviewWindow,2),L"终止任务");
                SetWindowTextW(reviewWindow,write ? L"MARINE  //  MCP   ·   运行中，选定后写入" : L"MARINE  //  MCP   ·   运行中，仅比较");
                reviewUI.started();
                if(!audition.baseline.empty()){
                    ShowWindow(GetDlgItem(reviewWindow,4),SW_SHOWNOACTIVATE);
                    ShowWindow(GetDlgItem(reviewWindow,5),SW_SHOWNOACTIVATE);
                    EnableWindow(GetDlgItem(reviewWindow,5),FALSE);
                }
                if(!native && !task.first.empty())firstTrial(p);
                countdown();
            }
        }
        return;
    }
    // Loading a VST can take longer than the pipe deadline. Acknowledge the
    // original request before entering the plug-in, retaining the same plan/key.
    const bool loading=p.ops.find(",v_")!=std::string::npos;
    if(loading){
        p.result=R"({"state":"running"})";
        std::lock_guard<std::mutex> lock(gate);
        loadingQuery="status "+p.key;
        loadingReply=linked(waiting,p);
        if(pending && answer.empty() && question=="apply "+waiting+" "+p.key){
            answer=loadingReply;
            SetEvent(readyEvent);
        }
    }
    dismiss(); // consume before invoking the fixed Action, including re-entrant messages
    p.result=writePlan(p,"commit "+p.evidence+" "+p.ops);
    if(loading){
        std::lock_guard<std::mutex> lock(gate);
        loadingQuery.clear();loadingReply.clear();
    }
    if(p.result.find("\"state\":")==std::string::npos)p.result=failure("COMPLETION_UNVERIFIED","unknown");
    p.ops.clear();p.evidence.clear();
}
static bool reviewMessage(HWND w,UINT msg,WPARAM wp,LPARAM lp){
    if(!w || w!=reviewWindow)return false;
    if(msg==WM_TIMER){
        if(!executing){executing=true;countdown();executing=false;}
        return true;
    }
    const int id=LOWORD(wp);
    if(msg==WM_COMMAND && (id==4 || id==5 || id==7 || id==8)){
        if(!executing && HIWORD(wp)==BN_CLICKED && lp && HWND(lp)==GetDlgItem(w,id)){
            unsigned n=id==4 ? 0 : id==7 ? task.focus-1 : id==8 ? task.focus+1 : task.focus;
            if(id==4 || n){
                executing=true;
                playReview(n);
                executing=false;
            }
        }
        return true;
    }
    if(msg==WM_COMMAND && LOWORD(wp)==2 && HIWORD(wp)==BN_CLICKED &&
       HWND(lp)==GetDlgItem(w,2) && !executing && task.active && !offline.share &&
       offline.reply.empty() && !audition.baseline.empty() && plans.at(waiting).listenOnce){
        if(stillValid())finishComparison(plans.at(waiting));
        return true;
    }
    if(msg==WM_CLOSE || (msg==WM_COMMAND && LOWORD(wp)==2)){
        if(task.active)cancel("USER_STOPPED","cancelled");
        else cancel("USER_DECLINED","rejected");
        return true;
    }
    if(msg==WM_COMMAND && LOWORD(wp)==3 && HIWORD(wp)==BN_CLICKED && HWND(lp)==approveButton){
        if(!executing && !task.active && reviewed && stillValid()){
            executing=true;
            executeReviewed();
            executing=false;
        }
        return true;
    }
    if(msg==WM_NCDESTROY){reviewWindow=nullptr;cancel("WINDOW_CLOSED","cancelled");}
    return false;
}
// Private successful prepare/verify reply = evidence LF public JSON LF review lines.
// A no-op, error or already-satisfied request returns plain JSON.
static bool unpack(std::string &value,std::string &evidence,std::string &summary){
    auto a=value.find('\n');
    if(a==std::string::npos)return false;
    auto b=value.find('\n',a+1);
    if(!a || b==std::string::npos || b+1>=value.size())return false;
    evidence=value.substr(0,a);summary=value.substr(b+1);
    value=value.substr(a+1,b-a-1);
    return true;
}
static bool token(const std::string &s){
    return !s.empty() && s.size()<=64 && s.find_first_not_of(
        "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-")==std::string::npos;
}
static bool noteVariants(const std::string &ops){
    return ops.size()>=9 && ops.compare(ops.size()-9,9,",variants")==0;
}
// A client supplies one patch, never an edit history. Reconstruct the
// path from completed rounds of this one task. Only the dispatcher emits
// '|', ':' and '~', and every ancestor carries its own copy-checked image.
static const char *continueNotes(const Plan &p,unsigned round,std::string &patch){
    auto end=patch.find('_');
    if(patch.empty() || patch.front()!='v' || (end!=2 && end!=3) ||
       patch.find_first_not_of("0123456789",1)!=end || patch.find_first_of("|:~")!=patch.npos)
        return "BAD_VALUES";
    const auto split=patch.find('_',end+1);
    if(split==patch.npos || split==end+1 || split+1==patch.size())return "BAD_VALUES";
    auto stamp=patch.substr(end+1,split-end-1);
    if(stamp!="-" && (stamp.size()!=17 || stamp.front()!='v' ||
                       stamp.find_first_not_of("0123456789abcdef",1)!=stamp.npos))return "STALE_CANDIDATE";
    const auto parent=unsigned(std::stoi(patch.substr(1,end-1)));
    if(patch.substr(1,end-1)!=std::to_string(parent))return "BAD_VALUES";
    if(parent>=round || parent>task.rounds.size())return "UNKNOWN_ROUND";
    std::string path="V"+waiting.substr(5);
    if(parent){
        const auto &source=task.rounds[parent-1];
        if(source.midi.size()!=21 || source.midi.rfind("_midi",0)!=0)return "ROUND_UNAVAILABLE";
        path=source.values+"~"+source.midi.substr(5);
    }
    path+="|"+std::to_string(round)+":";
    if(p.ops.size()+path.size()+patch.size()>256*1024)return "ROUND_HISTORY_TOO_LARGE";
    patch=path+patch;
    return nullptr;
}
// Unlike status, this never marks a local trial seen or exposes the latest
// receipt. An older, completed page remains readable during another render.
static std::string candidateNotes(const std::string &args,ULONG caller){
    if(!reviewed)return failure("READ_ONLY");
    std::istringstream input(args);
    std::string key,extra;
    unsigned round,offset,limit;
    if(!(input>>key>>round>>offset>>limit) || !token(key) || input>>extra || round>20 ||
       !limit || limit>256 || args!=key+" "+std::to_string(round)+" "+std::to_string(offset)+" "+std::to_string(limit))
        return failure("BAD_QUERY");
    auto used=keys.find(key);
    if(used==keys.end())return failure("UNKNOWN_REQUEST","not_found");
    if(used->second!=waiting || !stillValid())return failure("ROUND_UNAVAILABLE");
    if(task.owner!=caller)return failure("WRONG_CLIENT");
    const auto &p=plans.at(waiting);
    if(!task.active || !noteVariants(p.ops))return failure("NOT_AUTHORIZED");
    if(audition.baseline.empty() || round>task.rounds.size())
        return failure(!offline.reply.empty() && (round==offline.number ||
                       (round==1 && !task.first.empty())) ? "RENDER_PENDING" : "ROUND_UNAVAILABLE");
    if(usesRack(p) && !rackMatches()){cancel("RACK_OUTPUT_UNAVAILABLE","rejected");return failure("RACK_OUTPUT_UNAVAILABLE");}
    const auto id=used->second;
    const auto take=round ? p.evidence+task.rounds[round-1].midi+" "+task.rounds[round-1].values :
                            p.evidence+" V"+id.substr(5);
    auto page=invokeLua("variant "+take+" "+std::to_string(offset)+" "+std::to_string(limit)+" "+p.ops);
    if(!stillValid() || waiting!=id)return failure("ROUND_UNAVAILABLE");
    if(page.find(R"("state":"candidate")")==page.npos || page.find(R"("note_snapshot":"v)")==page.npos){
        cancel("SOURCE_CHANGED","rejected");
        return failure("SOURCE_CHANGED");
    }
    return extend(std::move(page),R"("plan_id":")"+id+R"(","idempotency_key":")"+key+"\"");
}
static std::string submit(const std::string &id,const std::string &key,ULONG caller,const std::string &first);
// No new targets or executable commands are accepted after the local decision.
// The same review slot, client handle, key, clock and cancellation paths stay live.
static std::string advance(const std::string &verb,const std::string &args,ULONG caller,
                           const std::string &localTrial={}){
    if(!reviewed)return failure("READ_ONLY");
    std::string id,key,values,extra;
    std::istringstream input(args);
    unsigned round=0;
    if(!(input>>id>>key) || !token(id) || !token(key) ||
       (verb!="stop" && !(input>>round)) ||
       (verb=="propose" && !(input>>values)))return failure("BAD_QUERY");
    bool marked=false;
    if(input>>extra){
        if(verb!="select" || !round || args!=id+" "+key+" "+std::to_string(round)+" local")return failure("BAD_QUERY");
        marked=true;
    }
    auto it=plans.find(id);
    auto used=keys.find(key);
    if(used==keys.end()){
        // Only a known, unsubmitted preview can start here. Never fall back
        // to apply on a missing record, different key or terminal history.
        if(verb=="propose" && it!=plans.end() && it->second.key.empty()){
            if(round!=1)return extend(failure("ROUND_SEQUENCE"),R"("task_state":"previewed")");
            return submit(id,key,caller,values);
        }
        return failure("UNKNOWN_REQUEST","not_found");
    }
    if(used->second!=id)return failure("IDEMPOTENCY_CONFLICT");
    if(it==plans.end() || it->second.key!=key)return failure("COMPLETION_UNVERIFIED","unknown");
    auto &p=it->second;
    if(p.localOwner && p.localOwner!=caller)return failure("WRONG_CLIENT","unknown");
    if(id!=waiting || !stillValid())return linked(id,p);
    if(task.owner!=caller)return failure("WRONG_CLIENT");
    if(verb=="stop"){
        cancel("CLIENT_STOPPED","cancelled");
        return linked(id,p);
    }
    if(verb=="propose" && round==1 && !task.first.empty() && task.first!="-")
        return values==task.first ? linked(id,p) : failure("ROUND_CONFLICT");
    if(!task.active || !offline.output.empty())return failure("NOT_AUTHORIZED");
    // Even identical numbers do not make another author's trial a retry.
    bool local=task.localTrials.count(round)!=0;
    if(verb=="propose" && local)return failure("ROUND_CONFLICT");
    const bool variants=noteVariants(p.ops);
    auto same=[&](const std::string &prior){
        if(!variants)return values==prior;
        auto at=prior.rfind(':');
        return at!=prior.npos && prior.compare(at+1,prior.npos,values)==0;
    };
    if(verb=="propose" && round && round<=task.rounds.size()){
        auto &prior=task.rounds[round-1];
        return same(prior.values) ? prior.reply : failure("ROUND_CONFLICT");
    }
    if(!offline.reply.empty()){
        if(verb!="propose" || round!=offline.number)return failure("RENDER_PENDING");
        return same(offline.values) ? linked(id,p) : failure("ROUND_CONFLICT");
    }
    if(!round){
        // Keeping the baseline ends any active scope without running the writer.
        if(verb!="select")return failure("UNKNOWN_ROUND");
        const bool release=p.listenOnce && offline.share;
        if(release && !currentAudio())return linked(id,p);
        finishComparison(p);
        // Only the caller that actually closed this live share may attach
        // its WAV. Never store this flag in a replayable status receipt.
        auto result=linked(id,p);
        return release ? extend(result,R"("closed_now":true)") : result;
    }
    bool select=verb=="select";
    if(select){
        if(round>task.rounds.size())return failure("UNKNOWN_ROUND");
        if(local && (!marked || round>task.localSeen))return failure("LOCAL_TRIAL_UNSEEN");
        if(!local && marked)return failure("ROUND_CONFLICT");
        values=task.rounds[round-1].values;
    }else{
        if(round>task.limit)return failure("ROUND_LIMIT");
        if(round!=task.rounds.size()+1)return failure("ROUND_SEQUENCE");
        if(variants){
            if(auto err=continueNotes(p,round,values))return extend(failure(err),R"("proposal_only":true)");
        }
    }
    if(usesRack(p) && !rackMatches()){
        cancel("RACK_OUTPUT_UNAVAILABLE","rejected");
        return linked(id,p);
    }
    auto evidence=p.evidence;
    if(select)evidence+=task.rounds[round-1].midi;
    auto trial=invokeLua("trial "+evidence+" "+values+" "+p.ops);
    if(!stillValid())return linked(id,p);
    if(trial.find("\"state\":\"candidate\"")==std::string::npos){
        if(!select && !variants && (trial.find(R"("error":"SCOPE_EXCEEDED")")!=trial.npos ||
                       trial.find(R"("error":"BAD_VALUES")")!=trial.npos))return trial;
        if(!select && ((variants && trial.find(R"("proposal_only":true)")!=trial.npos) ||
                       trial.find(R"("error":"MIDI_RESOLUTION")")!=trial.npos ||
                       trial.find(R"("error":"NOTE_OVERLAP")")!=trial.npos)){
            // A value inside an approved interval can still hit a neighbour
            // or round to no motion. Keep prior rounds only on a fresh source.
            auto checked=invokeLua("begin "+p.evidence+" "+p.ops);
            if(!stillValid())return linked(id,p);
            if(checked.find(R"("state":"authorized")")!=checked.npos)return trial;
            trial=std::move(checked);
        }
        if(!localTrial.empty())p.localOwner=caller;
        p.result=trial;
        dismiss();
    }else if(!select){
        if(!localTrial.empty()){
            p.localOwner=caller;
            task.localTrials.emplace(round,localTrial);
        }
        queueTrial(p,round,values,trial);
        countdown();
    }else{
        bool write=task.write;
        auto audio=task.rounds[round-1].audio;
        if(!write && offline.process)trial=extend(trial,audio);
        dismiss(); // consume before entering the existing transaction
        if(write){
            p.result=writePlan(p,"choose "+evidence+" "+values+" "+p.ops);
            if(p.result.find("\"state\":")==std::string::npos)p.result=failure("COMPLETION_UNVERIFIED","unknown");
        }else{
            const std::string candidate=R"("state":"candidate")";
            trial.replace(trial.find(candidate),candidate.size(),R"("state":"compared")");
            p.result=std::move(trial);
        }
        if(write && !audio.empty())p.result=extend(p.result,audio);
        p.result=extend(p.result,"\"selected_round\":"+std::to_string(round));
        if(!local)p.localOwner=0;
        p.ops.clear();p.evidence.clear();
    }
    return linked(id,p);
}
// Both formats use the same owner, lifetime and sample checks. Old bridges
// request one second of hex. PCM16 fits two seconds under the same pipe cap.
static std::string clip(const std::string &args,ULONG caller,bool binary,bool single){
    std::istringstream in(args);
    std::string id,key,extra;
    unsigned round,part;
    if(!(in>>id>>key>>round>>part) || part>=(binary?2u:4u))return failure("BAD_QUERY");
    unsigned paired=round ? round : unsigned(task.rounds.size());
    if(in>>extra){
        if(single || !binary || round || extra.size()>2 || extra.find_first_not_of("0123456789")!=extra.npos)
            return failure("BAD_QUERY");
        paired=unsigned(std::stoi(extra));
        if(in>>extra)return failure("BAD_QUERY");
    }
    if(!reviewed || !stillValid() || !task.active || waiting!=id || task.owner!=caller ||
       plans.at(id).key!=key || !offline.share || plans.at(id).listenOnce!=single)return failure("AUDIO_NOT_AUTHORIZED");
    if(!offline.reply.empty())return failure("RENDER_PENDING");
    if(paired>task.rounds.size())return failure("ROUND_UNAVAILABLE");
    // A one-shot WAV stays private in the adapter until select 0 checks the
    // complete clip. Normal multi-part fetches have no such final handshake.
    const Round *take=paired ? &task.rounds[paired-1] : nullptr;
    if(!single && !currentAudio(take))return linked(id,plans.at(id));
    const auto size=round ? take->samples.size() : audition.baseline.size();
    const size_t count=rate*2*(binary?2:1);
    size_t start=part*count;
    if(start>=size)return failure("ROUND_UNAVAILABLE");
#ifdef MARINE_BENCH
    auto begin=std::chrono::steady_clock::now();
#endif
    const double peak=take ? take->peak : std::max(1.,audition.baselinePeak);
    std::string payload;
    const char *alphabet="0123456789abcdef";
    auto end=std::min(size,start+count);
    payload.reserve((binary?2:4)*(end-start));
    for(size_t i=start;i<end;i++){
        const double sample=round ? take->samples[i] : audition.baseline[i];
        auto v=uint16_t(int16_t(std::lround(32767*sample/peak)));
        if(binary){
            payload+=char(v&255);
            payload+=char(v>>8);
        }else for(int shift:{4,0,12,8})payload+=alphabet[(v>>shift)&15];
    }
    auto header=R"({"project_ref":"p_)"+session+"\","+offline.point()+
        R"(,"paired_round":)"+std::to_string(paired)+
        R"(,"frames":)"+std::to_string(size/2)+R"(,"monitor_gain_db":)"+
        std::to_string(-20*std::log10(peak));
#ifdef MARINE_BENCH
    auto elapsed=std::chrono::steady_clock::now()-begin;
    header+=R"(,"_encode_us":)"+std::to_string(std::chrono::duration_cast<std::chrono::microseconds>(elapsed).count());
#endif
    if(binary)return "MPCM1 "+header+R"(,"round":)"+std::to_string(round)+
        R"(,"offset_frames":)"+std::to_string(start/2)+"}\n"+payload;
    return header+R"(,"pcm16":")"+payload+"\"}";
}
#include "listen_cue_win.inc"
static std::string handle(const std::string &cmd,ULONG caller){
    auto pos=cmd.find(' ');
    auto verb=cmd.substr(0,pos);
    auto args=pos==std::string::npos ? std::string() : cmd.substr(pos+1);
    if(verb=="cue")return offerCue(args,caller);
    if(verb=="project" || verb=="observe"){
        // Only the host supplies permissions, audio availability and support for context.
        if((args.find(' ')==args.npos)!=(verb=="project"))return R"({"error":"BAD_QUERY"})";
        std::string query=reviewed ? "project reviewed" : "project read";
        query+=audioReady ? " pcm context" : " - context";
        if(!args.empty())query+=" "+args;
        auto reply=invokeLua(query);
        return autoApprove ? extend(reply,R"("auto_approve":true)") : reply;
    }
    // Single listens are collected by apply only. Ordinary rounds remain replayable.
    if(verb=="clip" || verb=="clipbin" || verb=="cliponce")return clip(args,caller,verb!="clip",verb=="cliponce");
    if(verb=="measure" || verb=="point")return invokeLua(cmd);
    if(verb=="envelope" || verb=="timeline" || verb=="tracks" || verb=="fx" || verb=="routes" || verb=="preview")return invokeLua(cmd);
    if(verb=="candidate")return candidateNotes(args,caller);
    if(verb=="batch" || verb=="variants" || verb=="audition" || verb=="measureonce"){
        const bool variants=verb=="variants";
        if(variants ? !noteVariants(args) || args.rfind("q,",0)!=0 : args.find(",variants")!=args.npos)
            return failure("BAD_SCOPE");
        // The regular Lua verifier checks the render target, window and
        // compare-only scope. This variant must never carry an edit.
        const bool metricsOnly=verb=="measureonce",single=metricsOnly || verb=="audition";
        if(single && (args.rfind("q,0,",0)!=0 || args.find(" r,")==std::string::npos ||
           args.find_first_of(" \t\r\n",args.find(" r,")+1)!=std::string::npos ||
           args.find_first_of(" \t\r\n")!=args.find(" r,")))return failure("BAD_SCOPE");
        // An older extension rejects the verb, an older Action rejects the
        // render marker. Neither may silently offer local playback or sharing.
        if(args.find(" r,")!=args.npos){
            std::string header,render;
            std::istringstream(args)>>header>>render;
            if(metricsOnly!=(render.rfind("r,",0)==0 && render.back()=='m'))return failure("BAD_SCOPE");
        }
        if(!reviewed)return invokeLua(single || variants ? "batch "+args : cmd);
        std::string summary,evidence;
        auto res=invokeLua("prepare "+args);
        if(!unpack(res,evidence,summary))return res;
        if(args.rfind("y,first,",0)==0){
            fs::path dst;
            if(auto err=firstTarget(args,dst))return failure(err);
        }
        auto now=GetTickCount64();
        for(auto it=plans.begin();it!=plans.end();){
            if(it->second.key.empty() && it->second.until<=now)it=plans.erase(it);
            else ++it;
        }
        if(plans.size()-keys.size()>=64)return failure("TOO_MANY_PREVIEWS");
        auto id="plan_"+nonce();
        if(id.size()!=37 || plans.count(id))return failure("PLAN_UNAVAILABLE");
        std::string header,render;
        std::istringstream(args)>>header>>render;
        bool share=header.rfind("q,",0)==0 && render.rfind("r,",0)==0 && render.back()=='1';
        unsigned count=1+std::count(args.begin(),args.end(),' ');
        if(args.rfind("q,",0)==0)count-=args.find(" r,")==args.npos ? 1 : 2;
        Plan plan{args,evidence,"","",now+ttl*1000,single,metricsOnly,share,count,{}};
        if(usesRack(plan) && !rackMatches())return failure("RACK_OUTPUT_UNAVAILABLE");
        plans.emplace(id,std::move(plan));
        auto mode=autoApprove && !usesMix(plans.at(id)) ? "automatic" : "required";
        if(single)res=extend(res,R"("listen_once":true)");
        return extend(res,"\"plan_id\":\""+id+"\",\"confirmation\":\""+mode+"\",\"expires_in_seconds\":"+std::to_string(ttl)+",\"review_seconds\":"+std::to_string(reviewSeconds));
    }
    if(verb=="propose" || verb=="select" || verb=="stop")return advance(verb,args,caller);
    if(verb=="recheck"){
        if(!reviewed)return failure("READ_ONLY","unknown");
        std::string id,key,version,extra;
        unsigned op,offset,limit;
        std::istringstream input(args);
        if(!(input>>id>>key>>op>>offset>>limit>>version) || input>>extra || !token(id) ||
           (key!="-" && (key.front()!='k' || !token(key.substr(1)))) ||
           !token(version) || op>80 || limit>64)return failure("BAD_QUERY","unknown");
        auto it=plans.find(id);
        if(it==plans.end())return failure("UNKNOWN_REQUEST","unknown");
        const auto &p=it->second;
        const auto requested="\"_requested\":"+std::to_string(p.requested);
        if(key=="-" && p.key.empty()){
            return "{\"state\":\"not_submitted\",\"project_ref\":\"p_"+session+"\",\"plan_id\":\""+id+
                   "\",\"writes_performed\":0,"+requested+"}";
        }
        if(p.key.empty() || key!="k"+p.key)return failure("IDEMPOTENCY_CONFLICT","unknown");
        if(p.localOwner && p.localOwner!=caller)return failure("WRONG_CLIENT","unknown");
        auto body=linked(id,p);
        if(body.size()+requested.size()+2>512*1024)return body;
        if(p.readback.empty())return extend(body,requested);
        auto check=invokeLua("recheck "+std::to_string(op)+" "+std::to_string(offset)+" "+
                             std::to_string(limit)+" "+version+" "+p.readback);
        if(check.empty() || check.front()!='{' || check.back()!='}' ||
           body.size()+check.size()+128>512*1024)return extend(body,requested);
        return extend(body,requested+",\"_check\":"+check);
    }
    if(verb!="apply" && verb!="applylisten" && verb!="status")return "{\"error\":\"BAD_QUERY\"}";
    if(!reviewed)return failure("READ_ONLY",verb=="status" ? "unknown" : "rejected");
    if(verb=="status"){
        if(!waiting.empty())stillValid();
        if(!token(args))return failure("BAD_QUERY");
        auto found=keys.find(args);
        if(found==keys.end())return failure("UNKNOWN_REQUEST","not_found");
        const auto &p=plans.at(found->second);
        if(p.localOwner && p.localOwner!=caller)return failure("WRONG_CLIENT","unknown");
        auto result=linked(found->second,p);
        // Deliberately outside linked(): no history, cached proposal replies,
        // apply retries, other clients or unrelated status keys inherit it.
        if(task.active && task.owner==caller && found->second==waiting){
            std::string rows;
            unsigned seen=0;
            for(const auto &[round,item]:task.localTrials)if(round<=task.rounds.size()){
                if(!rows.empty())rows+=',';
                rows+=item;
                seen=round;
            }
            if(!rows.empty())result=extend(std::move(result),R"("local_trials":[)"+rows+"]");
            if(task.moments.revision)result=extend(std::move(result),task.moments.field());
            task.cue.expire();
            if(task.cue.revision)result=extend(std::move(result),task.cue.field);
            if(task.feedback.revision)result=extend(std::move(result),task.feedback.field());
            // Never acknowledge a local proposal hidden by the frame limit.
            if(result.size()>maxReply)return failure("RESULT_TOO_LARGE","unknown");
            task.localSeen=seen;
        }
        return result;
    }
    auto sep=args.find(' ');
    auto id=args.substr(0,sep);
    if(sep==std::string::npos || !token(id))return failure("BAD_QUERY");
    auto key=args.substr(sep+1);
    if(!token(key))return failure("BAD_QUERY");
    if(verb=="applylisten"){
        const auto it=plans.find(id);
        if(it==plans.end())return failure("PLAN_NOT_FOUND","expired");
        const auto &p=it->second;
        if(!p.listenOnce || p.metricsOnly || !p.sharesAudio)return failure("WAVEFORM_REQUIRES_SHARED_LISTEN");
    }
    return submit(id,key,caller,"");
}
static std::string submit(const std::string &id,const std::string &key,ULONG caller,const std::string &first){
    if(!waiting.empty())stillValid();
    auto used=keys.find(key);
    if(used!=keys.end()){
        if(used->second!=id)return failure("IDEMPOTENCY_CONFLICT");
        const auto owner=plans.at(id).localOwner;
        if(owner && owner!=caller)return failure("WRONG_CLIENT","unknown");
        return linked(id,plans.at(id));
    }
    auto it=plans.find(id);
    if(it==plans.end())return failure("PLAN_NOT_FOUND","expired");
    Plan &p=it->second;
    if(!p.key.empty())return failure("PLAN_ALREADY_SUBMITTED");
    if(!waiting.empty())return failure("BUSY");
    if(keys.size()>=256)return failure("SESSION_LIMIT");
    if(!first.empty() && GetTickCount64()<p.until){
        if(p.ops.rfind("q,",0)!=0 || p.listenOnce || noteVariants(p.ops))return failure("NO_PROPOSAL_SLOTS");
        // Validate the exact proposal without consuming a key. The ordinary
        // verify below still reviews the entire scope, including fixed items
        // and targets that happen to be satisfied by this particular round.
        auto check=invokeLua("verify "+p.evidence+" first,"+first+" "+p.ops);
        if(check.find(R"("state":"proposal_checked")")==check.npos){
            if(check.find(R"("state":"rejected")")!=check.npos)
                return extend(check,R"("task_state":"previewed")");
            return failure("INVALID_RESULT","unknown");
        }
    }
    p.key=key;keys.emplace(key,id);
    if(GetTickCount64()>=p.until)p.result=failure("PLAN_EXPIRED","expired");
    else if(usesRack(p) && !rackMatches())p.result=failure("RACK_OUTPUT_UNAVAILABLE");
    else{
        std::string evidence,summary;
        p.result=invokeLua("verify "+p.evidence+" "+p.ops);
        if(unpack(p.result,evidence,summary)){
            if(evidence!=p.evidence)p.result=failure("PLAN_CHANGED");
            else{
                p.result="{\"state\":\"awaiting_confirmation\",\"writes_performed\":0}";
                p.until=GetTickCount64()+reviewSeconds*1000;
                if(!showReview(id,caller,summary,noteVariants(p.ops) ? "V"+id.substr(5)+"|1" : first)){
                    dismiss();
                    if(p.result.find("awaiting_confirmation")!=std::string::npos)
                        p.result=failure("CONFIRMATION_UNAVAILABLE");
                }
            }
        }
    }
    return linked(id,p);
}
