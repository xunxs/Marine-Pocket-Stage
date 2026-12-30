"""Win64. Hidden native controls, real dispatcher and Action, synthetic render clock, no DAW/audio."""
from pathlib import Path
import shutil
import subprocess
import tempfile

import check_mcp_first_round as base
import build_lab
from check_mcp_relative_notes import g, lua, packet, patch, rename, seed, server, track


DRIVER = r"""
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _WIN32_WINNT 0x0602
#include <windows.h>
#include <mmsystem.h>
#include <cassert>
#include <iostream>
static int plays=0,transport=0;
static double sampleLevel=.2;
static BOOL silent(LPCWSTR data,HMODULE,DWORD){plays+=!!data;return TRUE;}
static BOOL hidden(HWND w,HWND after,int x,int y,int cx,int cy,UINT flags){
    return SetWindowPos(w,after,x,y,cx,cy,(flags & ~SWP_SHOWWINDOW)|SWP_NOACTIVATE);
}
#define SetWindowPos hidden
#define PlaySoundW silent
#undef NOMINMAX
#include "host_win.cpp"

static std::string local(const std::string &command){
    void *arg=(void*)command.c_str();
    for(auto &api:apis)if(!std::strcmp(api.key,"APIvararg_MarineRead_TrialAdjust"))
        return (const char*)((void*(*)(void**,int))api.value)(&arg,1);
    std::abort();
}
static void action(int,int){
    std::string cmd=claim(),body;
    std::cout<<"lua "<<cmd.substr(cmd.find(' ',cmd.find(' ')+1)+1)<<std::endl;
    if(!std::getline(std::cin,body))std::abort();
    std::replace(body.begin(),body.end(),'\x1e','\n');
    auto pos=body.find('\x1d');
    if(pos!=body.npos){
        auto answer=local(body.substr(0,pos));
        assert(task.active || answer=="ok");
        body.erase(0,pos+1);
    }
    reply(body.c_str());
}
static std::wstring text(int id){
    wchar_t value[4096]{};
    GetWindowTextW(adjust::child(id),value,4096);
    return value;
}
static std::string run(const std::string &cmd){
    auto w=adjust::ui.w;
    if(cmd=="@tick"){assert(!offline.reply.empty());offline.ready=true;countdown();}
    else if(cmd=="@approve")reviewMessage(reviewWindow,WM_COMMAND,3,(LPARAM)approveButton);
    else if(cmd=="@ask")autoApprove=false;
    else if(cmd=="@auto")autoApprove=true;
    else if(cmd=="@moving")transport=1;
    else if(cmd=="@still")transport=0;
    else if(cmd=="@audio")sampleLevel=.3;
    else if(cmd=="@end"){assert(!w && !reviewWindow && !task.active && adjust::edit.slots.empty());}
    else if(cmd=="@stamp")return "\""+replayStamp()+"\"";
    else if(cmd=="@open")return "\""+local("open "+replayStamp())+"\"";
    else if(cmd=="@check")return "\""+local("check "+replayStamp())+"\"";
    else if(cmd.rfind("@api ",0)==0)return "\""+local(cmd.substr(5))+"\"";
    else if(cmd=="@expire"){plans.at(waiting).until=0;countdown();}
    else if(cmd=="@record"){transport=4;countdown();transport=0;}
    else if(cmd=="@lost"){CloseHandle(clientProcess);clientProcess=nullptr;countdown();}
    else if(cmd=="@switch"){stale=true;countdown();stale=false;}
    else if(cmd=="@close")DestroyWindow(reviewWindow);
    else if(cmd=="@cancel")SendMessageW(w,WM_CLOSE,0,0);
    else if(cmd=="@plays")return std::to_string(plays);
    else if(cmd=="@closed"){assert(!w && !adjust::edit.originals.size());}
    else if(cmd=="@ready")return IsWindowEnabled(adjust::child(3))?"true":"false";
    else if(cmd=="@value"){assert(w);auto s=text(28);return {s.begin(),s.end()};}
    else if(cmd=="@inspect"){
        assert(w && !IsWindowVisible(w) && GetWindow(w,GW_OWNER)==reviewWindow);
        assert(text(12).find(L"Keys")!=std::wstring::npos && text(12).find(L"PPQ 2640")!=std::wstring::npos);
        assert(text(25).find(L"ms")!=std::wstring::npos && text(26).find(L"-50")!=std::wstring::npos);
        for(int dpi:{96,144,192}){
            adjust::ui.layout(dpi);
            RECT box{},r{};GetWindowRect(w,&box);
            for(int id:{11,12,13,21,22,23,24,25,26,27,28,29,30,2,3,4,6}){
                assert(GetWindowRect(adjust::child(id),&r));
                assert(r.left>=box.left && r.top>=box.top && r.right<=box.right && r.bottom<=box.bottom);
            }
        }
    }
    else if(cmd.rfind("@edit ",0)==0){assert(w);SetWindowTextW(adjust::child(28),wide(cmd.substr(6)).c_str());}
    else if(cmd.rfind("@slot ",0)==0 || cmd.rfind("@from ",0)==0){
        assert(w);
        bool from=cmd[1]=='f';
        int id=from ? 22 : 24,n=std::stoi(cmd.substr(6));
        auto h=adjust::child(id);
        assert(SendMessageW(h,from ? CB_SETCURSEL : LB_SETCURSEL,n-1,0)==n-1);
        SendMessageW(w,WM_COMMAND,MAKEWPARAM(id,from ? CBN_SELCHANGE : LBN_SELCHANGE),(LPARAM)h);
    }
    else if(cmd.rfind("@click ",0)==0){
        assert(w);int id=std::stoi(cmd.substr(7));
        SendMessageW(w,WM_COMMAND,MAKEWPARAM(id,BN_CLICKED),(LPARAM)adjust::child(id));
    }
    else if(cmd=="@high")SendMessageW(w,WM_HSCROLL,SB_RIGHT,(LPARAM)adjust::child(27));
    else{
        executing=true;
        auto result=cmd.front()=='!' ? handle(cmd.substr(1),1) : handle(cmd,GetCurrentProcessId());
        executing=false;
        return result;
    }
    return "{}";
}
int main(){
    uiThread=GetCurrentThreadId();
    module=GetModuleHandleW(nullptr);
    WNDCLASSW wc{};wc.lpfnWndProc=proc;wc.hInstance=module;wc.lpszClassName=className;
    assert(RegisterClassW(&wc));
    mainWindow=CreateWindowExW(0,className,L"",WS_POPUP,0,0,800,600,nullptr,nullptr,module,nullptr);
    assert(mainWindow);
    projectName=[](void*,char*,int){};
    playState=[](){return transport;};
    project=[](int,char*,int){return bound;};bound=&module;
    audioReady=true;
    trackAt=[](void*,int){return bound;};
    createAccessor=[](void* t){return t;};
    destroyAccessor=[](void*){};
    accessorChanged=[](void*){return false;};
    getSamples=[](void*,int,int,double,int frames,double *data){
        std::fill(data,data+2*frames,sampleLevel);return 1;
    };
    execute=action;entryPath=L".";reviewed=true;session.assign(32,'a');
    std::string cmd;
    while(std::getline(std::cin,cmd)){auto response=run(cmd);std::cout<<"result "<<response<<std::endl;}
    clearReview();DestroyWindow(mainWindow);
}
"""


def compile_native(root):
    # Reuse the manual clock from the first-round regression. No worker
    # launcher or audio device is linked to this driver.
    source = base.ROOT / "src/mcp"
    for name in ("host_win.cpp", "review_win.inc"):
        shutil.copyfile(source / name, root / name)
    mock = ("namespace fs=std::filesystem;\nstatic void (*saveCopy)(void*,const char*,int);\n"
            + base.DRIVER[base.DRIVER.index("struct Plan;"):base.DRIVER.index("static double played")]
            + base.DRIVER[base.DRIVER.index("struct Offline{"):base.DRIVER.index('#include "review_win.inc"')]
            + base.DRIVER[base.DRIVER.index("bool Offline::queue"):base.DRIVER.index("int main()")])
    (root / "render_win.inc").write_text(mock, "utf8")
    (root / "driver.cpp").write_text(DRIVER, "utf8")
    build_lab.BUILD = root
    build_lab.bake_review_art()
    subprocess.run(["g++", "-I.", "-I", str(source), "-std=c++17", "-O1", "-Wall", "-Wextra", "-static",
                    "-DUNICODE", "-D_UNICODE", "driver.cpp", "-o", "probe.exe", "-lgdi32", "-luser32",
                    "-ladvapi32", "-lole32", "-lbcrypt"], cwd=root, check=True)
    return root / "probe.exe"


def exercise(host):
    base.setup_copy()
    lua.execute("""
      function reaper.GetTrackEnvelopeByChunkName() end
      local info=reaper.GetMediaTrackInfo_Value
      function reaper.GetMediaTrackInfo_Value(t,k)
        return k=="I_NCHAN" and 2 or info(t,k)
      end
      function reaper.MarineRead_TrialAdjust(s) ranges=s end
    """)
    action = base.query

    def capture(command):
        g.ranges = None
        result = action(command)
        return (g.ranges + "\x1d" if g.ranges else "") + result

    base.query = capture
    q = host.query
    page = seed()
    note = patch(page, shift_ms_range=[-50, 300], velocity_range=[51, 100])
    command = base.preview([note, rename], dict(base.write, max_rounds=5))["command"]
    first = server.packed([-12.5, 70])

    def start(key, request=command, values=first):
        plan = q(request)
        assert plan["state"] == "previewed", plan
        task = plan["plan_id"]+" "+key
        reply = q(f"propose {task} 1 {values}" if values else f"apply {task}")
        assert reply["state"] in {"awaiting_confirmation", "rendering"}, reply
        if reply["state"] == "awaiting_confirmation":
            assert q("@open") == ""
            q("@approve")
        for _ in range(2):
            assert q("@open") == ""
            q("@tick")
        assert q("status "+key)["round"] == 1
        return task

    task = start("trial")
    original = q("status trial")
    assert q("@api ranges forged") == "" and q("adjust")["error"] == "BAD_QUERY"
    assert q("@check") == q("@open") == "ok"
    stamp = q("@stamp")
    q("@inspect")
    assert q("@value") == -12.5 and not q("@ready")
    q("@edit 13.25")
    q("@slot 2")
    assert q("@value") == 70 and q("@ready")
    for invalid in ("NaN", "80.5", "-1", "101", "80a", "8"*100, ""):
        q("@edit "+invalid)
        assert not q("@ready")
        q("@click 3")
        assert q("status trial") == original
    q("@high")
    assert q("@value") == 100
    q("@click 29")
    assert q("@value") == 70
    q("@cancel")
    q("@closed")
    assert q("status trial") == original and not q("@plays")
    print("Hidden Win32 controls at three scales, entered fractions, integer ranges, slider, undo and draft cancel OK")
    q("@moving")
    assert q("@open") == "transport"
    q("@still")
    assert q("@open") == "ok"
    q("@edit 0.01")
    q("@click 3")  # Below MIDI resolution. Keep the previous candidate and its receipt.
    assert q("status trial") == original and len(host.jobs) == 2
    q("@edit 250")
    q("@click 4")
    assert q("@plays") == 1
    other = server.packed([250, 70])
    assert q(f"propose {task} 2 {other}")["state"] == "rendering"
    q("@click 3")
    q("@tick")
    q("@click 3")
    assert q("@api open "+stamp) == "changed" and not q("@ready")
    assert "local_trials" not in q("status trial") and len(host.jobs) == 3
    assert q("@open") == "ok"
    q("@edit 12.5")
    q("@from 1")
    assert q("@value") == -12.5
    q("@slot 2")
    q("@edit 90")
    q("@from 2")
    q("@slot 1")
    assert q("@value") == 12.5
    q("@from 1")
    q("@slot 2")
    assert q("@value") == 90
    q("@click 3")
    q("@closed")
    mine = server.packed([-12.5, 90])
    retry = f"propose {task} 3 {mine}"
    assert host.jobs[-1] == "3 "+mine and not g.sets and not g.blocks and q("@plays") == 1
    assert q(retry)["error"] == "ROUND_CONFLICT" and "local_trials" not in q("status trial")
    q("@tick")
    assert q(retry)["error"] == "ROUND_CONFLICT" and q(f"propose {task} 3 {first}")["error"] == "ROUND_CONFLICT"
    assert q(f"select {task} 3 local")["error"] == "LOCAL_TRIAL_UNSEEN"
    rows = [dict(round=3, from_round=1, values=[-12.5, 90])]
    assert q("status trial")["local_trials"] == rows
    assert q(f"select {task} 3")["error"] == "LOCAL_TRIAL_UNSEEN"
    assert q(f"select {task} 3local")["error"] == "BAD_QUERY"
    assert q(f"select {task} 1 local")["error"] == "ROUND_CONFLICT"
    assert q(f"select {task} 0 local")["error"] == "BAD_QUERY"
    assert q(f"propose {task} 1 {first}") == original
    assert "local_trials" not in q("apply "+task)
    assert q(f"clip {task} 3 0")["error"] == "AUDIO_NOT_AUTHORIZED"
    for cmd in ("status trial", "apply "+task, f"recheck {task.split()[0]} ktrial 0 0 0 -", f"select {task} 3 local"):
        assert q("!"+cmd) == {"state": "unknown", "error": "WRONG_CLIENT"}
    assert not g.blocks and not g.sets and len(host.jobs) == 4
    print("Stale menus, pending/completed same-value races in both directions, drafts and owner-only status OK")

    assert q(f"propose {task} 4 {other}")["round"] == 4 and q("status trial")["local_trials"] == rows
    q("@tick")
    assert q("@open") == "ok"
    q("@from 3")
    q("@edit -20.123456789012344")
    q("@click 3")
    assert q("status trial")["local_trials"] == rows
    q("@tick")
    rows.append(dict(round=5, from_round=3, values=[-20.123456789012344, 90]))
    assert q("status trial")["local_trials"] == rows and q("@open") == "limit"
    assert host.jobs[-1] == "5 "+server.packed(rows[-1]["values"])
    chosen = q(f"select {task} 3 local")
    assert chosen["state"] == "applied" and chosen["writes_performed"] == 2 and chosen["selected_round"] == 3
    assert q("status trial") == q(f"select {task} 5 local") == chosen and "local_trials" not in chosen
    assert q("!status trial")["error"] == "WRONG_CLIENT"
    assert g.physical() == packet(960, 2616, 120, 90) and g.blocks == g.sets == 1
    q("@end")
    print("Interleaved local and model rounds, exact binary64 proposals, explicit earlier selection + fixed rename once OK")

    q("@auto")
    seed()
    for name in ("expire", "record", "switch", "close", "lost"):
        req = start(name)
        assert q("@api open "+stamp) != "ok" and q("@open") == "ok"
        q("@edit 90")
        q("@"+name)
        q("@end")
        assert q("status "+name)["state"] in ("cancelled", "expired")
    assert not g.blocks and not g.sets
    for method in ("baseline", "earlier", "rollback", "stop"):
        seed()
        req = start(method)
        assert q("@open") == "ok"
        q("@edit 15")
        q("@click 3")
        q("@tick")
        assert q("status "+method)["local_trials"][0]["round"] == 2
        if method == "rollback":
            g.fault = "rename"
            result = q(f"select {req} 2 local")
            assert result["state"] == "rolled_back" and result["restored_steps"] == [2, 1]
            assert g.physical() == packet(960, 2640, 120)
        elif method == "earlier":
            result = q(f"select {req} 1")
            assert result["state"] == "applied" and g.physical() == packet(960, 2616, 120, 70)
        else:
            result = q("stop "+req if method == "stop" else f"select {req} 0")
            assert result["state"] == ("cancelled" if method == "stop" else "compared")
            assert not g.blocks and not g.sets
        assert q("status "+method) == result and "local_trials" not in result
        if method != "rollback":
            assert q("!status "+method) == result
    print("Earlier model selection, original, stop, selected local rollback and terminal retry OK")
    seed()
    fixed = base.preview([patch(page, velocity=66)])["command"]
    req = start("fixed", fixed, "")
    assert q("@open") == "fixed" and q(f"select {req} 0")["state"] == "compared"
    req = start("source")
    assert q("@open") == "ok"
    q("@edit -33")
    before = len(host.jobs)
    g.seed(960, packet(960, 2640, 120, 81))
    q("@click 3")
    q("@end")
    assert len(host.jobs) == before and q("status source")["error"] == "STALE_NOTE"
    assert g.physical() == packet(960, 2640, 120, 81) and not g.blocks and not g.sets
    print("AUTO, fixed task, expiry, recording, tab, close, client loss and changed source while editing OK")

    from check_mcp_fixed_fx import edits, fixture, reset, snapshot
    from check_mcp_note_delta_ranges import phrase
    from check_mcp_relative_notes import operation
    fixture()
    reset()
    param = edits()[0]
    del param["value_normalized"]
    param.update(range_normalized=[.1, .4])
    gain = dict(op="track.set_gain", track_ref=track, delta_db_range=[-6, 3])
    notes = phrase([77, 82, 85])
    group = operation(notes, dict(note_refs=[n["note_ref"] for n in notes["notes"]],
                                  velocity_delta_range=[-10, 5], shared_ranges=True))
    mixed = base.preview([gain, param, group], dict(base.write, delivery="compare_only"))["command"]
    before = snapshot()
    req = start("mixed", mixed, server.packed([0, .1, 0]))
    assert q("@open") == "ok" and q("@value") == 0
    q("@edit -1.25")
    q("@slot 2")
    assert q("@value") == .1
    q("@edit .287")
    q("@slot 3")
    q("@edit -4")
    q("@click 3")
    q("@tick")
    result = q("status mixed")
    assert result["local_trials"] == [dict(round=2, from_round=1, values=[-1.25, .287, -4])]
    assert [n["actual_velocity"] for n in result["scope"]["ranges"][2]["notes"]] == [73, 78, 81]
    assert q(f"select {req} 2 local")["state"] == "compared" and snapshot() == before and not g.blocks
    print("Mixed fader + FX + shared velocity delta, originally satisfied slots and comparison-only delivery OK")
    from check_mcp_note_delta_ranges import group as single_slots
    many = single_slots(phrase([80]*32), velocity_delta_range=[-12, 12])
    many_cmd = base.preview([many], dict(base.write, max_rounds=20))["command"]
    req = start("max", many_cmd, server.packed([0]*32))
    expected = []
    for n in range(2, 21):
        assert q("@open") == "ok"
        q("@slot 32")
        q("@edit "+str(n-10 if n < 10 else n-9))
        q("@click 3")
        q("@tick")
        expected.append(dict(round=n, from_round=n-1, values=[0]*31+[n-10 if n < 10 else n-9]))
        assert q("status max")["local_trials"] == expected
    assert q("@open") == "limit" and q(f"select {req} 0")["selected_round"] == 0
    assert not g.blocks and not g.sets
    print("Maximum 32 variables, 20 rounds, complete ordered attribution and budget exhausted OK")

    reset()
    lua.execute("""
      function reaper.TakeIsMIDI() return false end
      function reaper.GetMediaSourceNumChannels() return 2 end
      function reaper.GetMediaSourceSampleRate() return 48000 end
    """)
    dry = base.preview([gain], dict(base.write, duration_seconds=120, render=dict(start_ms=500, duration_ms=100)))["command"]
    req = q(dry)["plan_id"]+" dry"
    jobs = len(host.jobs)
    assert q(f"propose {req} 1 {server.packed([-3])}")["state"] == "candidate"
    assert q("@open") == "ok"
    q("@edit +2.25")
    q("@click 3")
    result = q("status dry")
    assert result["local_trials"] == [dict(round=2, from_round=1, values=[2.25])]
    assert result["audio"]["model"] == "pre_fx_media_times_fader_sum" and result["round"] == 2
    assert q("@open") == "ok"
    q("@edit 0")
    q("@audio")
    q("@click 3")
    assert q("status dry")["error"] == "SOURCE_CHANGED" and len(host.jobs) == jobs and not g.blocks
    print("Pre-FX accessors, synchronous local trial and drifted stem bytes rejected without rerender OK")


if __name__ == "__main__":
    assert __debug__
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        with subprocess.Popen([str(compile_native(path))], cwd=path, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, encoding="utf8") as child:
            exercise(base.Host(child))
            child.stdin.close()
            assert child.wait(timeout=5) == 0
