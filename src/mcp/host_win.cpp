// Optional Win64 extension. No dependency from the base theme.
// IPC owns no REAPER objects. One bounded request, one fixed main-section
// ReaScript, one reply. No scripting/Action identifiers supplied by clients.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0602 // Declare FileIdInfo for GetFileInformationByHandleEx.
#endif
#include <windows.h>
#include <bcrypt.h>
#include <mmsystem.h>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <cmath>
#include <cstring>
#include <memory>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <sddl.h>
#include <objbase.h>
#include <atomic>
#include <cstdio>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>
#include <mutex>
#include <map>
#include <algorithm>

struct Host {
    int version;
    HWND main;
    int (*reg)(const char *,void *);
    void *(*get)(const char *);
};

namespace {
constexpr UINT wake=WM_APP+17;
constexpr size_t maxRequest=256*1024, maxReply=512*1024;
constexpr int deadline=2500;
constexpr wchar_t className[]=L"MarineMCPReadOnlyDispatcher";
static int (*reg)(const char *,void *);
static void *(*lookup)(const char *);
static const char *(*resource)();
static const char *(*iniFile)();
static void *(*project)(int,char*,int);
static int (*playState)();
static void (*projectName)(void*,char*,int);
static void (*recordingPath)(void*,char*,int);
static std::atomic<ULONG> lastClient{0};
static HANDLE bindingLock;
static int (*addScript)(bool,int,const char*,bool);
static void (*execute)(int,int);
static HWND mainWindow,dispatchWindow;
static HINSTANCE module;
static DWORD uiThread;
static int readAction;
static std::wstring manifest,entryPath;
static std::atomic<bool> stale{false};
static bool timerMode=false,executing=false;
static void *bound=nullptr;
static std::string session,secret;
static HANDLE stopEvent,readyEvent,pipeHandle;
static std::thread worker;
static std::mutex gate;
static std::string question,answer;
// Only an authenticated status lookup may read this immutable in-flight reply.
static std::string loadingQuery,loadingReply;
static uint64_t nextId=0, pending=0,active=0;
static ULONGLONG started=0;
static bool taken=false;
static unsigned long long ticks=0;
static bool timerInstalled=false;
static const char *busyError="{\"error\":\"HOST_BUSY\"}";

static std::wstring wide(const std::string &s){
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s.c_str(),-1,nullptr,0);
    if(!n)return {};
    std::wstring out(n,L' ');
    MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s.c_str(),-1,out.data(),n);
    out.pop_back();return out;
}
static std::string nonce(){
    GUID id;
    if(FAILED(CoCreateGuid(&id)))return {};
    char data[33];
    auto bytes=reinterpret_cast<unsigned char*>(&id);
    for(int i=0;i<16;i++)std::snprintf(data+2*i,3,"%02x",bytes[i]);
    return data;
}

// Restrict both the temporary connection record and the pipe to this user.
struct PrivateAccess {
    SECURITY_ATTRIBUTES sa{sizeof(sa),nullptr,FALSE};
    bool init(){
        HANDLE token=nullptr;
        if(!OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&token))return false;
        DWORD n=0;
        GetTokenInformation(token,TokenUser,nullptr,0,&n);
        std::vector<BYTE> buf(n);
        bool ok=GetTokenInformation(token,TokenUser,buf.data(),n,&n);
        CloseHandle(token);
        LPWSTR sid=nullptr;
        if(!ok || !ConvertSidToStringSidW(reinterpret_cast<TOKEN_USER*>(buf.data())->User.Sid,&sid))
            return false;
        auto acl=std::wstring(L"D:P(A;;GA;;;")+sid+L")";
        LocalFree(sid);
        return ConvertStringSecurityDescriptorToSecurityDescriptorW(acl.c_str(),SDDL_REVISION_1,&sa.lpSecurityDescriptor,nullptr);
    }
    ~PrivateAccess(){if(sa.lpSecurityDescriptor)LocalFree(sa.lpSecurityDescriptor);}
};

enum class IO { connect,read,write };
static bool transfer(IO kind,void *buffer,DWORD len,DWORD &done,DWORD timeout){
    OVERLAPPED op{};
    op.hEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    if(!op.hEvent)return false;
    BOOL ok=kind==IO::connect ? ConnectNamedPipe(pipeHandle,&op) :
            kind==IO::read ? ReadFile(pipeHandle,buffer,len,&done,&op) :
            WriteFile(pipeHandle,buffer,len,&done,&op);
    if(!ok){
        DWORD err=GetLastError();
        if(err==ERROR_PIPE_CONNECTED && kind==IO::connect)ok=TRUE;
        else if(err==ERROR_IO_PENDING){
            HANDLE events[]={stopEvent,op.hEvent};
            auto status=WaitForMultipleObjects(2,events,FALSE,timeout);
            if(status!=WAIT_OBJECT_0+1)CancelIoEx(pipeHandle,&op);
            ok=GetOverlappedResult(pipeHandle,&op,&done,TRUE) && status==WAIT_OBJECT_0+1;
        }
    }
    CloseHandle(op.hEvent);
    return ok!=FALSE;
}
// Only the payload of a separate, explicit envelope operation can exceed
// the ordinary request budget. The fixed Action validates every decoded
// point, target and interval again before any plan is made.
static bool envelopePayload(std::string_view op,size_t &extra){
    for(int i=0;i<6;++i){
        auto comma=op.find(',');
        if(comma==0 || comma==op.npos)return false;
        op.remove_prefix(comma+1);
    }
    auto comma=op.find(',');
    if(comma==op.npos)return false;
    auto unit=op.substr(0,comma);
    op.remove_prefix(comma+1);
    if(unit=="clear")return op=="-";
    bool text=unit=="display";
    if(!text && unit!="fx_raw" && unit!="pan" && unit!="db")return false;
    extra+=op.size();
    for(int n=0;n<4096;++n){
        auto sep=op.find('_');
        auto p=op.substr(0,sep);
        if(text ? (p.size()<35 || p.size()>545 || !(p.size()%2)) : p.size()!=49)return false;
        if(p[16]<'0' || p[16]>'5' || p.find_first_not_of("0123456789abcdefABCDEF")!=p.npos)return false;
        if(sep==op.npos)return true;
        op.remove_prefix(sep+1);
    }
    return false;
}
static std::string ask(std::string data){
    const auto prefix=secret+" ";
    if(data.compare(0,prefix.size(),prefix)!=0)return "{\"error\":\"ACCESS_DENIED\"}";
    ULONG pid=0;
    if(!GetNamedPipeClientProcessId(pipeHandle,&pid))return "{\"error\":\"CLIENT_UNAVAILABLE\"}";
    lastClient=pid;
    data.erase(0,prefix.size());
    if(data.empty()||data.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_ ,-")!=std::string::npos)
        return "{\"error\":\"BAD_QUERY\"}";
    size_t bytes=data.size()+prefix.size();
    if(data.rfind("batch_env ",0)==0){
        // Older extensions do not dispatch this verb, even in a mixed batch.
        std::string_view ops(data);
        ops.remove_prefix(10);
        bool found=false;
        size_t extra=0;
        while(!ops.empty()){
            auto end=ops.find(' ');
            auto op=ops.substr(0,end);
            if(op.substr(0,2)=="A,"){
                if(!envelopePayload(op,extra))return R"({"error":"BAD_ENVELOPE"})";
                found=true;
            }
            if(end==ops.npos)break;
            ops.remove_prefix(end+1);
        }
        if(!found)return R"({"error":"BAD_ENVELOPE"})";
        data.erase(5,4);
        bytes-=extra;
    }else if(data.find(" A,")!=std::string::npos)return R"({"error":"BAD_ENVELOPE"})";
    // Only MIDI payloads of a variant preview or a continuation use the
    // larger frame. The dispatcher still verifies plan, parent and owner.
    const bool variants=data.rfind("variants ",0)==0 && data.find(" e,")!=data.npos;
    const bool notePatch=data.rfind("propose ",0)==0 && data.substr(data.rfind(' '),2)==" v";
    if(bytes>16384 && !variants && !notePatch && !(data.rfind("batch ",0)==0 &&
        (data.find(" M,")!=std::string::npos || data.find(" E,")!=std::string::npos || data.find(" e,")!=std::string::npos)))
        return R"({"error":"BATCH_TOO_LARGE"})";
    uint64_t id;
    {
        std::lock_guard<std::mutex> lock(gate);
        if(!loadingQuery.empty() && data==loadingQuery)return loadingReply;
        ResetEvent(readyEvent);
        pending=id=++nextId;
        started=GetTickCount64();
        question=std::move(data);answer.clear();
    }
    bool posted=timerMode || PostMessageW(dispatchWindow,wake,WPARAM(id),0);
    HANDLE events[]={stopEvent,readyEvent};
    auto status=posted ? WaitForMultipleObjects(2,events,FALSE,deadline) : WAIT_FAILED;
    std::lock_guard<std::mutex> lock(gate);
    pending=0;question.clear();
    if(status!=WAIT_OBJECT_0+1 || answer.empty())return busyError;
    return std::move(answer);
}
static void serve(){
    std::vector<char> buf(maxRequest);
    while(WaitForSingleObject(stopEvent,0)==WAIT_TIMEOUT){
        DWORD n=0;
        if(transfer(IO::connect,nullptr,0,n,INFINITE) &&
           transfer(IO::read,buf.data(),DWORD(buf.size()),n,1000) && n>0){
            auto result=ask(std::string(buf.data(),n));
            if(WaitForSingleObject(stopEvent,0)==WAIT_TIMEOUT &&
               transfer(IO::write,result.data(),DWORD(result.size()),n,1000)){
                // Never use blocking FlushFileBuffers on an untrusted peer.
                transfer(IO::read,buf.data(),1,n,500);
            }
        }
        DisconnectNamedPipe(pipeHandle);
    }
}
namespace point { static void expire(); }
// Opening a replacement in the same tab can reuse its ReaProject pointer.
struct ProjectConfig {
    bool (*process)(const char*,void*,bool,ProjectConfig*);
    void (*save)(void*,bool,ProjectConfig*);
    void (*begin)(bool,ProjectConfig*);
    void *userData;
};
static ProjectConfig observer={
    [](const char*,void*,bool,ProjectConfig*){return false;},
    [](void*,bool,ProjectConfig*){},
    [](bool undo,ProjectConfig*){if(!undo){stale=true;point::expire();}},nullptr
};
static bool current(){
    if(!bound || project(-1,nullptr,0)!=bound)stale=true;
    point::expire();
    return !stale;
}
static bool enabled(){return stopEvent!=nullptr;}
static void finish(uint64_t id,const std::string &result){
    std::lock_guard<std::mutex> lock(gate);
    if(id && pending==id && answer.empty()){
        answer=result;
        SetEvent(readyEvent);
    }
}
static std::string payload,actionReply;
static const char *claim(){
    if(GetCurrentThreadId()!=uiThread || !active || taken || !current())return "";
    taken=true;
    return payload.c_str();
}
static void reply(const char *json){
    if(GetCurrentThreadId()!=uiThread || !active || !taken || !json)return;
    if(!actionReply.empty())return;
    if(!current())actionReply="{\"error\":\"PROJECT_CHANGED\"}";
    else if(strlen(json)>maxReply)actionReply="{\"error\":\"RESULT_TOO_LARGE\"}";
    else actionReply=json;
}
static void *claimArgs(void**,int){return (void*)claim();}
static void *replyArgs(void **args,int n){if(n==1)reply((const char*)args[0]);return nullptr;}
static char claimDef[]="const char*\0\0\0Claim the fixed MARINE Action payload.\0";
static char replyDef[]="void\0const char*\0result\0Return a result for this MARINE invocation.\0";

// Resolve at use, since the optional Deck extension can load after the MCP.
// Only the active fixed Action gets a boolean. No path crosses that boundary.
using DeckSource=const char *(*)(const char *);
static DeckSource deckSource(){
    return reinterpret_cast<DeckSource>(lookup("MarineDeck_RenderSourceV1"));
}
static std::string deckState(){
    auto read=reinterpret_cast<const char *(*)()>(lookup("MarineDeck_CompareState"));
    const char *value=read ? read() : "";
    return value ? value : "?";
}
static bool inMix(){
    if(GetCurrentThreadId()!=uiThread || !active || !taken || !current())return false;
    auto source=deckSource();
    return source && source(deckState().c_str());
}
static void *inMixArgs(void**,int n){return reinterpret_cast<void*>(intptr_t(n==0 && inMix()));}
static char inMixDef[]="bool\0\0\0Can the current IN MIX source be validated for an approved offline copy?\0";

static ULONGLONG audioMicros(){
    using namespace std::chrono;
    return duration_cast<microseconds>(steady_clock::now().time_since_epoch()).count();
}
static const GUID *(*audioTrackGuid)(void*);
static bool audioTrackMatches(void *track,const std::string &ref){
    auto guid=audioTrackGuid ? audioTrackGuid(track) : nullptr;
    wchar_t value[39]{};
    if(!guid || !StringFromGUID2(*guid,value,39))return false;
    std::string expected="t_"+session.substr(0,12)+"_";
    for(auto c:value)if(c && c!=L'{' && c!=L'}' && c!=L'-')expected+=char(c);
    return _stricmp(expected.c_str(),ref.c_str())==0;
}
static bool measureLive(uint64_t id){
    std::lock_guard<std::mutex> lock(gate);
    // The server owns this pipe and performs no I/O until finish or timeout.
    return id && pending==id && answer.empty() && GetTickCount64()-started<deadline &&
           PeekNamedPipe(pipeHandle,nullptr,0,nullptr,nullptr,nullptr);
}
#include "audio_win.inc"
#include "param_page_win.inc"
#include "sample_win.inc"
#include "point_win.inc"

static std::string invokeLua(const std::string &command,bool verifyStems=false){
    if(!current())return "{\"error\":\"PROJECT_CHANGED\"}";
    if(GetFileAttributesW(entryPath.c_str())==INVALID_FILE_ATTRIBUTES)
        return "{\"error\":\"ACTION_UNAVAILABLE\"}";
    payload=session+" "+std::to_string(ticks)+" "+command;
    active=1;taken=false;actionReply.clear();
    {
        sample::Action samples(command);
        execute(readAction,0);
    }
    active=0;payload.clear();
    if(actionReply.empty())return "{\"error\":\"ACTION_UNAVAILABLE\"}";
    if(actionReply.rfind("@pcm ",0)==0 && command.rfind("measure ",0)!=0)
        return audioReply(command,actionReply,nullptr,verifyStems);
    if(verifyStems)return R"({"error":"SOURCE_CHANGED"})";
    return std::move(actionReply);
}

#include "review_win.inc"
#include "replay_win.inc"
#include "listen_moment_win.inc"
#include "trial_adjust_win.inc"
#include "sample_picker_win.inc"

static Measurement measurement;
static void clearMeasurement(){
    if(measurement.id && !timerMode)KillTimer(dispatchWindow,measurement.id+1);
    measurement={};
}
static std::string measure(uint64_t id,const std::string &cmd,ULONG caller,ULONGLONG stopAt){
    if(!measurement.id){
        if(!audioRevision || !audioTrackGuid)return R"({"error":"READ_UNAVAILABLE"})";
        if(!measureLive(id))return busyError;
        measurement.id=id;
        measurement.stopAt=stopAt;
        measurement.revision=audioRevision(bound);
        measurement.transport=playState();
        measurement.compare=deckState();
        measurement.reply=handle(cmd,caller);
        if(measurement.reply.rfind("@pcm ",0)!=0)return std::move(measurement.reply);
    }
    auto result=audioReply(cmd,measurement.reply,&measurement);
    if((cmd.size()<2 || cmd.compare(cmd.size()-2,2," p")!=0) &&
        measurement.compare!=deckState())return failure("SOURCE_CHANGED");
    // Timer 1 belongs to the sample picker. A low-priority timer lets input
    // and repaint messages run before resuming the same pipe request.
    if(result.empty() && !timerMode && !SetTimer(dispatchWindow,id+1,USER_TIMER_MINIMUM,nullptr))return busyError;
    return result;
}
static void dispatch(uint64_t id){
    if(executing || !enabled())return;
    std::string cmd;
    ULONG caller;
    ULONGLONG stopAt=0;
    {
        std::lock_guard<std::mutex> lock(gate);
        const auto age=GetTickCount64()-started;
        if(measurement.id && (measurement.id!=pending || age>=deadline))clearMeasurement();
        if(!pending || (id && id!=pending) || !answer.empty() || age>=deadline)return;
        id=pending;cmd=question;caller=lastClient;
        // Keep a margin for scheduling, serialization and delivery.
        if(cmd.rfind("measure ",0)==0)stopAt=audioMicros()+1000*(deadline-std::min<ULONGLONG>(deadline,age+50));
    }
    if(!current()){clearMeasurement();finish(id,"{\"error\":\"PROJECT_CHANGED\"}");return;}
    executing=true;
    point::Request request(id,cmd,caller);
    auto res=stopAt ? measure(id,cmd,caller,stopAt) : handle(cmd,caller);
    executing=false;
    if(measurement.id){
        if(res.empty())return;
        clearMeasurement();
    }
    if(res.size()>maxReply)res=failure("RESULT_TOO_LARGE","unknown");
    finish(id,res);
}
static void poll(){++ticks;dispatch(0);}

static void disconnect(){
    clearMeasurement();
    picker::close();
    sample::revoke();
    clearReview();
    if(infoUI.w)DestroyWindow(infoUI.w);
    if(timerInstalled){reg("-timer",(void*)poll);timerInstalled=false;}
    if(stopEvent)SetEvent(stopEvent);
    if(worker.joinable())worker.join();
    if(!manifest.empty()){
        DeleteFileW(manifest.c_str());
        manifest.clear();
    }
    for(auto handle:{pipeHandle,stopEvent,readyEvent,bindingLock})
        if(handle && handle!=INVALID_HANDLE_VALUE)CloseHandle(handle);
    pipeHandle=stopEvent=readyEvent=bindingLock=nullptr;
    lastClient=0;
    point::expire();
    bound=nullptr;session.clear();secret.clear();
    question.clear();answer.clear();pending=0;
    if(dispatchWindow)DestroyWindow(dispatchWindow);
    dispatchWindow=nullptr;
}

static bool enable(){
    auto root=std::string(resource())+"/Scripts/MarineMCP/";
    auto lua=root+"Read.lua";
    entryPath=wide(lua);
    if(GetFileAttributesW(entryPath.c_str())==INVALID_FILE_ATTRIBUTES)return false;
    readAction=addScript(true,0,lua.c_str(),true);
    if(readAction<=0)return false;
    bound=project(-1,nullptr,0);stale=false;
    session=nonce();secret=nonce();auto address=nonce();
    if(!bound || session.empty() || secret.empty() || address.empty())return false;
    PrivateAccess access;
    if(!access.init())return false;
    // Do not let two REAPER instances claim the same launch profile.
    bindingLock=CreateFileW(wide(root+"binding.lock").c_str(),GENERIC_WRITE|DELETE,0,
        &access.sa,OPEN_ALWAYS,FILE_FLAG_DELETE_ON_CLOSE,nullptr);
    if(bindingLock==INVALID_HANDLE_VALUE)return false;
    dispatchWindow=CreateWindowExW(0,className,L"",0,0,0,0,0,HWND_MESSAGE,nullptr,module,nullptr);
    stopEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    readyEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
    if(!dispatchWindow || !stopEvent || !readyEvent)return false;
    auto path=wide("\\\\.\\pipe\\MarineRead-"+address);
    pipeHandle=CreateNamedPipeW(path.c_str(),PIPE_ACCESS_DUPLEX|FILE_FLAG_OVERLAPPED|FILE_FLAG_FIRST_PIPE_INSTANCE,
        PIPE_TYPE_MESSAGE|PIPE_READMODE_MESSAGE|PIPE_WAIT|PIPE_REJECT_REMOTE_CLIENTS,1,65536,maxRequest,1000,&access.sa);
    if(pipeHandle==INVALID_HANDLE_VALUE)return false;
    ticks=0;
    if(timerMode){
        timerInstalled=reg("timer",(void*)poll)!=0;
        if(!timerInstalled)return false;
    }
    auto info=std::to_string(GetCurrentProcessId())+" "+address+" "+secret+" "+session+
              (timerMode?" timer":" event");
    auto file=wide(root+"session.txt");
    auto temp=file+L"."+wide(address);
    HANDLE fd=CreateFileW(temp.c_str(),GENERIC_WRITE,0,&access.sa,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(fd==INVALID_HANDLE_VALUE)return false;
    DWORD written=0;
    bool ok=WriteFile(fd,info.data(),DWORD(info.size()),&written,nullptr) && written==info.size();
    CloseHandle(fd);
    if(!ok || !MoveFileExW(temp.c_str(),file.c_str(),MOVEFILE_REPLACE_EXISTING)){
        DeleteFileW(temp.c_str());return false;
    }
    manifest=file;
    try{worker=std::thread(serve);}catch(...){return false;}
    return true;
}

// Both small views are informational. They never create a binding or have
// access to the approval path. A pending review always takes priority.
static void *infoProject=nullptr;
static ULONGLONG demoUntil=0;
static void updateInfo(){
    infoUI.refresh();
    if(infoUI.mode==ReviewUI::Preview){
        auto now=GetTickCount64();
        if(now>=demoUntil || (playState()&4)){DestroyWindow(infoUI.w);return;}
        infoUI.label(13,std::to_wstring((demoUntil-now+999)/1000)+L" 秒后自动关闭");
        return;
    }
    bool live=enabled() && current();
    const wchar_t *access=!enabled() ? L"未连接" : !live ? L"工程已切换" :
                          autoApprove ? L"完全授权 · 自动同意" : reviewed ? L"逐批确认写入" : L"只读";
    infoUI.label(11,L"REAPER  PID "+std::to_wstring(GetCurrentProcessId())+L"     /     "+access);
    std::wstring text;
    if(!enabled())text=L"尚未绑定工程\n在动作列表中选择 Bind，绑定当前工程。";
    else if(!live)text=L"原绑定已失效\n请先断开连接，再绑定当前工程。";
    else{
        char name[512]{};projectName(bound,name,sizeof(name));
        text=L"工程    "+wide(name)+L"\n";
        auto client=lastClient.load();
        text+=client ? L"最近的本机桥接进程    PID "+std::to_wstring(client) : L"等待本机客户端连接";
    }
    infoUI.label(10,text);
    infoUI.label(13,live && autoApprove ? L"仅本次工程有效" : enabled() ? L"再次执行 Bind 可断开连接" : L"仅限本机");
}
static void showInfo(ReviewUI::Mode kind){
    bool demo=kind==ReviewUI::Preview;
    if(reviewWindow){
        if(!demo && stillValid())reviewUI.raise();
        return;
    }
    auto activeProject=project(-1,nullptr,0);
    if(!activeProject || (demo && (playState()&4)))return;
    if(infoUI.w && (activeProject!=infoProject || infoUI.mode!=kind))DestroyWindow(infoUI.w);
    if(infoUI.w){infoUI.raise();return;}
    infoProject=activeProject;
    HWND w=infoUI.create(demo ? L"MARINE  //  MCP   ·   模拟确认" : L"MARINE  //  MCP   ·   连接状态",kind);
    if(!w)return;
    if(!infoUI.child(L"STATIC",demo ? L"侧链发送预览     /     仅演示，不会修改工程" : L"",11) ||
       !infoUI.child(L"STATIC",demo ? L"Kick 1/2  →  Bass 3/4\n仅音频     ·     0 dB" : L"",10,SS_OWNERDRAW) ||
       !infoUI.child(L"STATIC",L"",13) ||
       !infoUI.child(L"BUTTON",demo ? L"拒绝" : L"关闭",2) ||
       (demo && !infoUI.child(L"BUTTON",L"模拟同意",3)) ||
       !SetTimer(w,1,demo ? 200 : 500,nullptr)){
        DestroyWindow(w);return;
    }
    demoUntil=GetTickCount64()+30000;
    updateInfo();
    if(infoUI.w && !infoUI.show())DestroyWindow(w);
}
static LRESULT CALLBACK proc(HWND win,UINT msg,WPARAM wp,LPARAM lp){
    if(msg==wake && win==dispatchWindow){dispatch(wp);return 0;}
    if(msg==WM_TIMER && win==dispatchWindow && wp>1 && wp-1==measurement.id){
        dispatch(wp-1);return 0;
    }
    if(msg==WM_TIMER && win==dispatchWindow && wp==1){
        if(!current())sample::revoke();
        return 0;
    }
    LRESULT themed=0;
    if(win==adjust::ui.w && adjust::message(msg,wp,lp,themed))return themed;
    auto ui=win==infoUI.w ? &infoUI : win==reviewUI.w ? &reviewUI : nullptr;
    if(ui && ui->message(msg,wp,lp,themed))return themed;
    if(reviewMessage(win,msg,wp,lp))return 0;
    if(ui==&infoUI){
        if(msg==WM_CLOSE || (msg==WM_TIMER && project(-1,nullptr,0)!=infoProject) ||
           (msg==WM_COMMAND && (LOWORD(wp)==2 || LOWORD(wp)==3))){
            DestroyWindow(win);return 0;
        }
        if(msg==WM_TIMER){updateInfo();return 0;}
    }
    return DefWindowProcW(win,msg,wp,lp);
}

struct Accel { unsigned char flags; unsigned short key,cmd; };
struct Action {Accel accel; const char *description;};
static Action actions[]={
    {{}, "MARINE MCP: Bind current project read-only / disconnect"},
    {{}, "MARINE MCP: Show simulated confirmation (no changes)"},
    {{}, "MARINE MCP: Show binding status / pending review"},
    {{}, "MARINE MCP: Bind current project for reviewed changes / disconnect"},
    {{}, "MARINE MCP: Toggle full access for this open project (writes, render and WAV)"},
    {{}, "MARINE MCP: Choose an extra sample folder for this binding..."},
    {{}, "MARINE MCP: Stop sharing the extra sample folder"},
#ifdef MARINE_BENCH
    {{}, "MARINE MCP: Benchmark timer / disconnect"},
#endif
};
static const char *names[]={"MARINE_MCP_READ","MARINE_MCP_EXAMPLE","MARINE_MCP_STATUS","MARINE_MCP_REVIEW",
                            "MARINE_MCP_AUTO","MARINE_MCP_SAMPLE_FOLDER","MARINE_MCP_SAMPLE_STOP","MARINE_MCP_TIMER"};
static int state(int id){
    if(id==actions[0].accel.cmd)return enabled() && !reviewed ? 1 : 0;
    if(id==actions[3].accel.cmd)return enabled() && reviewed ? 1 : 0;
    if(id==actions[4].accel.cmd){
        if(!enabled())return 0;
        return !current() ? -1 : autoApprove ? 1 : 0;
    }
    if(id==actions[5].accel.cmd)return enabled() && current() && !sample::selection.ref.empty() ? 1 : 0;
    return -1;
}
static bool command(int id,int){
    for(size_t i=0;i<std::size(actions);i++){
        if(!actions[i].accel.cmd || id!=actions[i].accel.cmd)continue;
        // A local stop also takes effect on a reentrant plug-in callback.
        if(i==6){sample::revoke();picker::close();return true;}
        if(executing)return true;
        if(i==5){
            if(enabled() && current())picker::show();
        }
        else if(i==1 || i==2)showInfo(i==1 ? ReviewUI::Preview : ReviewUI::Status);
        else if(i==4 && enabled()){
            // A local policy change never promotes a read-only session or
            // approves a request that is already pending.
            if(reviewed && current()){
                autoApprove=!autoApprove;
                if(!autoApprove && task.active)cancel("AUTHORIZATION_REVOKED","cancelled");
                if(infoUI.w)updateInfo();
            }
        }
        else if(enabled())disconnect();
        else{
            timerMode=i==7;reviewed=i==3 || i==4;
            autoApprove=i==4;
            if(!enable()){
                disconnect();
                MessageBoxW(mainWindow,L"Bridge unavailable. Check the REAPER resource directory and Scripts/MarineMCP/Read.lua.",
                            L"MARINE MCP",MB_OK|MB_ICONERROR);
            }
        }
        return true;
    }
    return false;
}
static struct Registration {const char *key;void *value;} apis[]={
    {"API_MarineRead_Claim",(void*)claim},{"APIvararg_MarineRead_Claim",(void*)claimArgs},
    {"APIdef_MarineRead_Claim",claimDef},{"API_MarineRead_Reply",(void*)reply},
    {"APIvararg_MarineRead_Reply",(void*)replyArgs},{"APIdef_MarineRead_Reply",replyDef},
    {"API_MarineRead_ParamPage",(void*)paramPage},{"APIvararg_MarineRead_ParamPage",(void*)paramPageArgs},
    {"APIdef_MarineRead_ParamPage",paramPageDef},
    {"API_MarineRead_Sample",(void*)sample::read},{"APIvararg_MarineRead_Sample",(void*)sample::args},
    {"APIdef_MarineRead_Sample",sample::def},
    {"API_MarineRead_Point",(void*)point::call},{"APIvararg_MarineRead_Point",(void*)point::args},
    {"APIdef_MarineRead_Point",point::def},
    {"API_MarineRead_InMix",(void*)inMix},{"APIvararg_MarineRead_InMix",(void*)inMixArgs},
    {"APIdef_MarineRead_InMix",inMixDef},
    {"API_MarineRead_Replay",(void*)localReplay},{"APIvararg_MarineRead_Replay",(void*)localReplayArgs},
    {"APIdef_MarineRead_Replay",localReplayDef},
    {"API_MarineRead_ListenFeedback",(void*)localFeedback},{"APIvararg_MarineRead_ListenFeedback",(void*)localFeedbackArgs},
    {"APIdef_MarineRead_ListenFeedback",localFeedbackDef},
    {"API_MarineRead_ListenMoment",(void*)listenMoment},{"APIvararg_MarineRead_ListenMoment",(void*)listenMomentArgs},
    {"APIdef_MarineRead_ListenMoment",listenMomentDef},
    {"API_MarineRead_TrialAdjust",(void*)adjust::call},{"APIvararg_MarineRead_TrialAdjust",(void*)adjust::args},
    {"APIdef_MarineRead_TrialAdjust",adjust::def},
    {"hookcommand",(void*)command},{"toggleaction",(void*)state},
    {"projectconfig",&observer}
};
static size_t registered=0,hotkeys=0;
static bool install(HINSTANCE instance,Host *h){
    reg=h->reg; mainWindow=h->main; module=instance; uiThread=GetCurrentThreadId();
    lookup=h->get;
    audioTrackGuid=(decltype(audioTrackGuid))h->get("GetTrackGUID");
    installAudio(h);
    installParamPage(h);
    saveCopy=(decltype(saveCopy))h->get("Main_SaveProjectEx");
    resource=(decltype(resource))h->get("GetResourcePath");
    iniFile=(decltype(iniFile))h->get("get_ini_file");
    project=(decltype(project))h->get("EnumProjects");
    playState=(decltype(playState))h->get("GetPlayState");
    addScript=(decltype(addScript))h->get("AddRemoveReaScript");
    execute=(decltype(execute))h->get("Main_OnCommand");
    projectName=(decltype(projectName))h->get("GetProjectName");
    recordingPath=(decltype(recordingPath))h->get("GetProjectPathEx");
    if(!resource||!project||!projectName||!playState||!addScript||!execute)return false;
    WNDCLASSW wc{};
    wc.lpfnWndProc=proc;wc.hInstance=module;wc.lpszClassName=className;
    wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);wc.hbrBackground=(HBRUSH)(COLOR_BTNFACE+1);
    if(!RegisterClassW(&wc))return false;
    themeFile=(decltype(themeFile))h->get("GetLastColorThemeFile");
    for(auto &api:apis){
        if(!reg(api.key,api.value))return false;
        ++registered;
    }
    for(auto &a:actions){
        int id=reg("command_id",(void*)names[hotkeys]);
        if(id<=0 || id>65535)return false;
        a.accel.cmd=(unsigned short)id;
        if(!reg("gaccel",&a))return false;
        ++hotkeys;
    }
    return true;
}
static void unload(){
    disconnect();
    picker::unload();
    while(hotkeys)reg("-gaccel",&actions[--hotkeys]);
    while(registered){
        auto &a=apis[--registered];
        reg((std::string("-")+a.key).c_str(),a.value);
    }
    UnregisterClassW(className,module);
}
}
extern "C" __declspec(dllexport) int ReaperPluginEntry(HINSTANCE instance,Host *host){
    if(host && host->version==0x20e && install(instance,host))return 1;
    unload();return 0;
}
