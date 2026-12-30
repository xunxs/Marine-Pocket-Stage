"""Real review dispatcher + assembled Lua, with a headless UI and manual render clock."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from check_mcp_note_audition import (g, lua, packet, patch, preview, project, query, seed, server,
                                     setup_copy, write)
from check_mcp_relative_notes import rename, track

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <iostream>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>

namespace fs=std::filesystem;
using ULONGLONG=unsigned long long;
using ULONG=unsigned long;
using UINT=unsigned;
using HWND=void*;
using HANDLE=void*;
using WPARAM=int;
using LPARAM=void*;
constexpr int TRUE=1,FALSE=0,WAIT_TIMEOUT=258,SYNCHRONIZE=1,WM_TIMER=1,WM_COMMAND=2,WM_CLOSE=3,
              WM_NCDESTROY=4,BN_CLICKED=0,SS_OWNERDRAW=1,ES_MULTILINE=2,ES_READONLY=4,
              ES_AUTOVSCROLL=8,WS_VSCROLL=16,SW_SHOWNOACTIVATE=4,SW_HIDE=0,rate=48000;
int LOWORD(int wp){return wp&65535;}
int HIWORD(int wp){return wp>>16;}
static ULONGLONG now=0;
static int transport=0;
static bool live=true,executing=false,audioReady=true;
static int ui;
static HWND mainWindow=&ui,bound=nullptr;
static std::string session(32,'a'),loadingQuery,loadingReply,answer,question;
static std::mutex gate;
static bool pending=false;
static HANDLE readyEvent=nullptr;
int playState(){return transport;}
bool current(){return true;}
ULONGLONG GetTickCount64(){return now;}
HANDLE OpenProcess(int,int,ULONG){return &ui;}
void CloseHandle(HANDLE){}
int WaitForSingleObject(HANDLE,int){return live?WAIT_TIMEOUT:0;}
void SetEvent(HANDLE){assert(false);}
void DestroyWindow(HWND){}
bool IsWindow(HWND w){return w!=nullptr;}
HWND GetDlgItem(HWND,int){return &ui;}
bool SetTimer(HWND,int,int,void*){return true;}
void ShowWindow(HWND,int){}
void EnableWindow(HWND,int){}
void SetWindowTextW(HWND,const wchar_t*){}
void projectName(void*,char*,int){}
std::wstring wide(const std::string &s){return {s.begin(),s.end()};}
static int textLength;
int GetWindowTextLengthW(HWND){return textLength;}
struct ReviewUI{
    enum {Review};
    HWND w=nullptr;
    HWND create(const wchar_t*,int){return &ui;}
    HWND child(const wchar_t*,const wchar_t* text,int id,int=0){
        if(id==12)textLength=std::wcslen(text);
        return &ui;
    }
    void refresh(){}
    void raise(){}
    void started(){}
    void label(int,const std::wstring&){}
    bool show(bool){return true;}
} reviewUI,infoUI;
static std::string nonce(){
    static unsigned n=0;
    auto id=std::to_string(++n);
    return std::string(32-id.size(),'0')+id;
}
static std::string invokeLua(const std::string &cmd,bool verifyStems=false){
    assert(!verifyStems); // This fixture exercises only the offline worker.
    std::cout<<"lua "<<cmd<<std::endl;
    std::string response;
    if(!std::getline(std::cin,response))std::abort();
    std::replace(response.begin(),response.end(),'\x1e','\n');
    return response;
}
constexpr size_t maxReply=512*1024;
struct Plan;
bool usesMix(const Plan&);
bool usesRack(const Plan&){return false;}
bool rackMatches(){return true;}
const char *firstTarget(const std::string&,fs::path&){std::abort();}
const char *saveFirst(std::string){std::abort();}
const char *saveSibling(std::string){std::abort();}
const char *publish(fs::path,fs::path){std::abort();}
struct StemDelivery{
    struct Item{bool dst;double peak;};
    std::vector<Item> items;
    std::string header;
    unsigned delivered=0;
    void release(){}
    bool parse(std::string){std::abort();}
    std::string receipt(bool,bool=false){std::abort();}
    const char *available(){std::abort();}
    const char *stage(){std::abort();}
    const char *publishOne(){std::abort();}
    const char *bind(std::string,std::string){std::abort();}
    bool staged=false;
};
static double played=0;
namespace point {
    static struct {std::string token; bool listenCues=false;} panel;
    bool cueLive(ULONG){return panel.listenCues && !panel.token.empty();}
}
static const int uiThread=1;
int GetCurrentThreadId(){return uiThread;}
struct Audition{
    static constexpr int localScale=28000;
    std::vector<double> baseline,candidate;
    std::string summary;
    void stop(){played=0;}
    double baselinePeak=0;
    template<class T> bool listen(const std::vector<T>&data,double peak){played=data.at(0)/peak;return true;}
    double monitorPeak(){return 1;}
} audition;
struct Offline{
    bool process=false,loading=false,ready=false,share=false;
    unsigned number=0,published=0;
    fs::path root,output;
    std::string reply,values,midi,position="post_fx",source,track;
    StemDelivery stems;
    std::vector<int> tones;
    std::string point(){return "";}
    std::string blockedDetails(){std::abort();}
    bool close(){*this={};return true;}
    bool queue(Plan&,unsigned,const std::string&,const std::string&);
    std::string read(){
        if(!ready)return "";
        ready=loading=false;
        (number ? audition.candidate : audition.baseline).assign(2,(number+1)/10.);
        audition.summary=R"("audio":{"baseline":{},"candidate":{}})";
        return "ready";
    }
} offline;
#include "review_win.inc"
#include "replay_win.inc"

bool Offline::queue(Plan &p,unsigned round,const std::string &v,const std::string &result){
    assert(!ready && reply.empty() && (!round || process));
    process=loading=true;number=round;values=v;reply=result;midi.clear();
    if(reply.rfind("@midi ",0)==0){
        midi="_midi"+reply.substr(6,16);
        reply.erase(0,23);
    }
    std::cout<<"queue "<<round<<" "<<v<<std::endl;
    p.result=R"({"state":"rendering","writes_performed":0,"round":)"+std::to_string(round)+"}";
    return true;
}
bool usesMix(const Plan &p){return p.evidence.find("_deckb")!=std::string::npos;}
int main(){
    reviewed=true;
    std::string cmd;
    while(std::getline(std::cin,cmd)){
        if(cmd=="@start"){assert(playReview(1) && played>0);}
        else if(cmd=="@silence"){assert(played==0);}
        else if(cmd=="@play"){
            auto menu=std::string(localReplay(""));
            assert(menu.find(".2 post_fx ")!=menu.npos);
            auto stamp=menu.substr(0,menu.find(' '));
            auto play=[&](std::string n){return std::string(localReplay((stamp+" "+n).c_str()));};
            assert(play("1")=="ok" && std::abs(played-.2)<1e-6 && task.focus==1);
            reviewMessage(reviewWindow,WM_COMMAND,8,&ui);
            assert(std::abs(played-.3)<1e-6 && task.focus==2);
            reviewMessage(reviewWindow,WM_COMMAND,7,&ui);
            assert(std::abs(played-.2)<1e-6 && task.focus==1);
            assert(play("0")=="ok" && std::abs(played-.1)<1e-6 && task.focus==1);
            assert(play("stop")=="ok" && played==0 && play("3")=="unavailable");
            assert(std::string(localReplay("0.1 1"))=="changed");
            transport=1;
            assert(play("1")=="transport" && played==0);
            transport=0;
        }
        else if(cmd=="@closed"){assert(!*localReplay("") && task.rounds.empty());}
        else if(cmd=="@read")reviewed=false;
        else if(cmd=="@review")reviewed=true;
        else if(cmd=="@auto")autoApprove=true;
        else if(cmd=="@ask")autoApprove=false;
        else if(cmd=="@approve")reviewMessage(reviewWindow,WM_COMMAND,3,approveButton);
        else if(cmd=="@decline")reviewMessage(reviewWindow,WM_CLOSE,0,nullptr);
        else if(cmd=="@expire"){now+=601000;countdown();}
        else if(cmd=="@record"){transport=4;countdown();transport=0;}
        else if(cmd=="@lost"){live=false;countdown();live=true;}
        else if(cmd=="@tick"){assert(!offline.reply.empty());offline.ready=true;countdown();}
        else{
            bool other=cmd.front()=='!';
            auto reply=handle(other ? cmd.substr(1) : cmd,other ? 2 : 1);
            std::cout<<"result "<<reply<<std::endl;
            continue;
        }
        std::cout<<"result {}"<<std::endl;
    }
    clearReview();
}
"""


class Host:
    def __init__(self, process):
        self.process = process
        self.jobs = []
        self.phases = []

    def send(self, text):
        print(text.replace("\n", "\x1e"), file=self.process.stdin, flush=True)

    def query(self, cmd, *args, **kwargs):
        self.send(cmd)
        while True:
            tag, _, body = self.process.stdout.readline().rstrip("\n").partition(" ")
            if tag == "lua":
                self.phases.append(body.split()[0])
                self.send(query(body))
            elif tag == "queue":
                self.jobs.append(body)
            else:
                assert tag == "result", (tag, body)
                return json.loads(body)


def check(host):
    setup_copy()
    lua.execute("""
      function reaper.GetTrackEnvelopeByChunkName() end
      local info=reaper.GetMediaTrackInfo_Value
      function reaper.GetMediaTrackInfo_Value(t,k)
        return k=="I_NCHAN" and 2 or info(t,k)
      end
    """)
    page = seed()
    operation = patch(page, shift_ms_range=[-50, 300], velocity_range=[51, 100])
    cmd = preview([operation], write)["command"]
    first = dict(round=1, values=[-12.5, 70])
    wrong = dict(round=1, values=[0, 80])
    second = dict(round=2, values=[250, 91])

    def new(key, command=cmd):
        plan = host.query(command)
        assert plan["state"] == "previewed", plan
        return dict(plan_id=plan["plan_id"], idempotency_key=key)

    def call(request, **args):
        result = server.invoke(host, "marine_changes_apply", dict(request, full=True, **args))
        return server._error_next_step(result)

    def status(request):
        return server.invoke(host, "marine_changes_status", dict(idempotency_key=request["idempotency_key"], full=True))

    def lose_reply(request, **args):
        sent = []

        class Lost:
            def query(self, command):
                sent.append(command)
                host.query(command)
                return {"error": "HOST_BUSY"}

        lost = server._error_next_step(server.invoke(Lost(), "marine_changes_apply", dict(request, **args)))
        assert len(sent) == 1 and lost["state"] == "unknown" and "writes_performed" not in lost
        assert "Do not replay" in lost["next_step"]

    def still_pending(request, state, round_number=None):
        current = status(request)
        assert current["state"] == state and current.get("round") == round_number, current
        assert current.get("pending_round") == (None if round_number == 1 else 1)
        assert call(request, proposal=first) == current == call(request)
        conflict = call(request, proposal=wrong)
        assert conflict["error"] == "ROUND_CONFLICT" and conflict["task_state"] == state
        assert host.query(f"!propose {request['plan_id']} K 1 0")["error"] == "WRONG_CLIENT"
        assert call(dict(request, idempotency_key="wrong"))["error"] == "PLAN_ALREADY_SUBMITTED"
        for extra in (dict(proposal=first), dict(select_round=1), dict(stop=True)):
            missed = call(dict(request, idempotency_key="wrong"), **extra)
            assert missed["error"] == "UNKNOWN_REQUEST" and "first apply" in missed["next_step"]
            assert "Prior writes" not in missed["next_step"]
        assert status(request) == current and not g.blocks and not g.sets

    request = new("K")
    host.query("@read")
    assert call(request, proposal=first)["error"] == "READ_ONLY"
    host.query("@review")
    plain = server.invoke(host, server.PREVIEW, dict(project_ref=project, operations=[rename]))
    fixed_write = dict(plan_id=plain["plan_id"], idempotency_key="noSlots")
    assert host.query(f"applylisten {fixed_write['plan_id']} noSlots")["error"] == "WAVEFORM_REQUIRES_SHARED_LISTEN"
    assert call(fixed_write, proposal=first)["error"] == "NO_PROPOSAL_SLOTS"
    assert status(fixed_write)["state"] == "not_found" and "commit" not in host.phases
    assert call(request, select_round=1)["error"] == call(request, stop=True)["error"] == "UNKNOWN_REQUEST"
    for proposal, code in ((second, "ROUND_SEQUENCE"), (dict(round=1, values=[0]), "BAD_VALUES"),
                           (dict(round=1, values=[0, 65.25]), "BAD_VALUES"),
                           (dict(round=1, values=[0, 51, 52]), "BAD_VALUES"),
                           (dict(round=1, values=[0, 50]), "SCOPE_EXCEEDED"),
                           (dict(round=1, values=[0.01, 90]), "MIDI_RESOLUTION")):
        refusal = call(request, proposal=proposal)
        assert refusal["error"] == code and refusal["task_state"] == "previewed", refusal
        assert refusal["next_round"] == 1 and refusal["writes_performed"] == 0
        assert status(request)["error"] == "UNKNOWN_REQUEST" and not host.jobs
    for packed in ("-", "0", "7ff8000000000001", "0,,0", "0000000000000000,"):
        refusal = host.query(f"propose {request['plan_id']} K 1 {packed}")
        assert refusal["error"] == "BAD_VALUES" and status(request)["state"] == "not_found"
    lose_reply(request, proposal=first)
    assert status(request)["state"] == "awaiting_confirmation"
    compact = server.invoke(host, "marine_changes_apply", dict(request, proposal=first))
    assert request.items() <= compact.items() and "marine_changes_status" in compact["next_step"]
    still_pending(request, "awaiting_confirmation")
    assert not host.jobs and "begin" not in host.phases and "trial" not in host.phases
    assert call(new("K"), proposal=first)["error"] == "IDEMPOTENCY_CONFLICT"
    assert call(new("other"), proposal=first)["error"] == "BUSY"
    host.query("@approve")
    still_pending(request, "rendering", 0)
    assert host.jobs == ["0 "] and call(request, select_round=1)["error"] == "RENDER_PENDING"
    host.query("@tick")
    still_pending(request, "rendering", 1)
    host.query("@tick")
    one = status(request)
    assert one["state"] == "candidate" and one["round"] == 1 and one["writes_performed"] == 0
    assert "proposal.round=2" in one["next_step"] and "writes" in one["next_step"], one
    assert [v["value"] for v in one["scope"]["ranges"]] == first["values"]
    assert call(request, proposal=first) == one
    assert call(request, proposal=wrong)["error"] == "ROUND_CONFLICT"
    host.query("@start")
    assert call(request, proposal=second)["round"] == 2
    host.query("@silence")
    host.query("@tick")
    host.query("@play")
    assert call(request, proposal=first) == one and status(request)["round"] == 2
    assert host.jobs == ["0 ", "1 " + server.packed(first["values"]), "2 " + server.packed(second["values"])]
    assert not g.blocks and not g.sets
    # Drop the selection reply. Recover by status, then stress historical replay.
    lose_reply(request, select_round=1)
    host.query("@closed")
    done = status(request)
    assert done["state"] == "applied" and done["selected_round"] == done["writes_performed"] == 1
    assert g.physical() == packet(960, 2616, 120, 70) and g.blocks == g.sets == 1
    assert call(request, select_round=2) == call(request, proposal=first) == call(request, stop=True) == done
    assert host.phases.count("choose") == 1 and len(host.jobs) == 3
    seed()
    assert call(request, select_round=1) == done and g.blocks == g.sets == 0
    print("ASK, value preflight, exact retries, ownership, all pending phases and single chosen write OK")

    for mode in ("@ask", "@auto"):
        host.query(mode)
        for signal, code in (("@expire", "PLAN_EXPIRED"), ("@lost", "CLIENT_DISCONNECTED"),
                             ("@record", "RECORDING"), ("@decline", "USER_DECLINED" if mode == "@ask" else "USER_STOPPED")):
            task = new(mode[1:] + signal[1:])
            call(task, proposal=first)
            host.query(signal)
            end = status(task)
            assert end["error"] == code and end["writes_performed"] == 0
            assert call(task, proposal=first) == end and not g.blocks and not g.sets
        task = new(mode[1:] + "stop")
        call(task, proposal=first)
        stop = call(task, stop=True)
        assert stop["state"] == "cancelled" and stop["cancel_reason"] == "CLIENT_STOPPED" and "error" not in stop
        assert call(task, proposal=first) == status(task) == stop
        task = new(mode[1:] + "changed")
        call(task, proposal=first)
        g.seed(960, packet(960, 2640, 120, 81))
        host.query("@approve" if mode == "@ask" else "@tick")
        assert status(task)["error"] in ("STALE_NOTE", "SOURCE_CHANGED")
        assert g.physical() == packet(960, 2640, 120, 81) and not g.blocks and not g.sets
        seed()
    print("ASK/AUTO expiry, disconnect, recording, local refusal, clean stop and source change OK")

    for direct in (True, False):
        task = new("auto" if direct else "split")
        if direct:
            lose_reply(task, proposal=first)
        else:
            call(task)
        start = status(task)
        assert start["state"] == "rendering" and start["round"] == 0
        host.query("@tick")
        if not direct:
            assert status(task)["state"] == "authorized"
            assert "proposal.round=1" in status(task)["next_step"]
            invalid = call(task, proposal=dict(round=1, values=[0, 50]))
            assert invalid["task_state"] == "authorized" and invalid["next_round"] == 1
            assert call(task, proposal=first)["state"] == "rendering"
        host.query("@tick")
        assert status(task)["state"] == "candidate" and call(task, proposal=first)["round"] == 1
        if direct:
            g.seed(960, packet(960, 2640, 120, 83))
            assert call(task, select_round=1)["state"] == "rejected"
            assert g.physical() == packet(960, 2640, 120, 83)
        else:
            assert call(task, select_round=0)["state"] == "compared"
        assert g.blocks == g.sets == 0
        seed()
    fixed = new("fixed", preview([patch(page, velocity=70)], write)["command"])
    assert call(fixed, proposal=first)["error"] == "NO_PROPOSAL_SLOTS"
    assert status(fixed)["state"] == "not_found" and call(fixed)["state"] == "rendering"
    host.query("@tick")
    host.query("@tick")
    assert "proposal" not in status(fixed)["next_step"] and "select_round=0" in status(fixed)["next_step"]
    assert status(fixed)["state"] == "candidate" and call(fixed, select_round=0)["state"] == "compared"
    assert host.jobs[-1] == "1 -" and not g.sets
    print("AUTO with or without first proposal, active retry, drift at choice and fixed patch OK")

    gain = dict(op="track.set_gain", track_ref=track, delta_db_range=[-6, 3])
    dry = preview([gain], dict(max_rounds=2, duration_seconds=60, delivery="compare_only"))["command"]
    jobs = host.jobs.copy()
    for mode in ("@auto", "@ask"):
        host.query(mode)
        task = new("gain" + mode[1:], dry)
        call(task, proposal=dict(round=1, values=[0]))
        if mode == "@ask":
            assert status(task)["state"] == "awaiting_confirmation"
            host.query("@approve")
        assert status(task)["state"] == "candidate" and status(task)["skipped"] == [1]
        assert call(task, proposal=dict(round=2, values=[-3]))["round"] == 2
        assert call(task, select_round=2)["state"] == "compared"
    assert host.jobs == jobs and host.phases.count("choose") == 1
    print("Immediate parameter scopes, satisfied round, no implicit writes or renders OK")

    host.query("@auto")
    lua.execute("""
      currentB='51|602|26000|100000|513|48000|2|{ABCDABCD-1111-4321-ABCD-123412341234}'
      function reaper.MarineDeck_CompareState() return currentB end
      function reaper.MarineRead_InMix() return true end
    """)
    scope = dict(write, render=dict(write["render"], source="in_mix"))
    mixed = server.invoke(host, server.PREVIEW, dict(project_ref=project, operations=[operation], scope=scope))
    assert mixed["confirmation"] == "required", mixed
    task = dict(plan_id=mixed["plan_id"], idempotency_key="mix")
    assert call(task, proposal=first)["state"] == "awaiting_confirmation"
    g.currentB = g.currentB.replace("51|", "52|")
    host.query("@approve")
    assert status(task)["error"] == "SOURCE_CHANGED"
    assert host.jobs == jobs and not g.blocks and not g.sets
    print("READ and fixed writes stay closed. IN MIX under AUTO still asks and rechecks its source OK")


if __name__ == "__main__":
    assert __debug__
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)
        for source in ("review_win.inc", "replay_win.inc", "listen_cue_win.inc"):
            shutil.copyfile(ROOT/"src/mcp"/source, path/source)
        for name in ("review_ui_win.inc", "render_win.inc"):
            (path/name).touch()
        (path/"driver.cpp").write_text(DRIVER, encoding="utf8")
        subprocess.run(["g++", "-std=c++17", "-static", "driver.cpp", "-o", "probe.exe"], cwd=path, check=True)
        with subprocess.Popen([str(path/"probe.exe")], cwd=path, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, encoding="utf8") as child:
            check(Host(child))
            child.stdin.close()
            assert child.wait(timeout=5) == 0
