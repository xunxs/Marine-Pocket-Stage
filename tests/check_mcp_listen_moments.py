"""Real review, clock bookkeeping, deck and Lua Action. Silent player, no DAW."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_mcp_listen_feedback as feedback
from check_mcp_listen_feedback import review
from check_point_listen import ENTRY, FIXTURE, HOST, MCP, RACK, TREE, LISTEN, build_panel, gfx


PLAYER = r"""
using LPCWSTR=const wchar_t*;
using DWORD=unsigned;
using Samples=std::vector<double>;
constexpr int SND_MEMORY=1,SND_ASYNC=2,SND_NODEFAULT=4;
static bool device=true;
static ULONGLONG elapsed=0;
static ULONGLONG audioMicros(){return elapsed;}
bool PlaySoundW(LPCWSTR data,void*,int){
    played=data && device;
    return device;
}
namespace point {static struct {std::string token;} panel;}
"""
LOCAL = r"""
        if(cmd.rfind("@moment ",0)==0){
            auto sep=cmd.find('\t');
            assert(sep!=cmd.npos);
            cmd[sep]=0;
            void *args[]={cmd.data()+8,cmd.data()+sep+1};
            auto s=(const unsigned char*)listenMomentArgs(args,2);
            std::printf("result \"");
            while(*s)std::printf("%02x",*s++);
            std::puts("\"");std::fflush(stdout);
            continue;
        }
        else if(cmd.rfind("@panel ",0)==0)point::panel.token=cmd.substr(7);
        else if(cmd.rfind("@time ",0)==0)elapsed=std::stoull(cmd.substr(6));
        else if(cmd=="@fail")device=false;
        else if(cmd=="@ok")device=true;
        else if(cmd=="@original")assert(playReview(0) && task.focus==1);
        else if(cmd=="@once")plans.at(waiting).listenOnce=true;
        else if(cmd=="@post"){offline.position="post_fader";offline.source="in_mix";offline.track="t_fixture";}
        else if(cmd=="@pre"){offline.position.clear();offline.source.clear();}
        else if(cmd=="@args"){
            assert(!*listenMoment(nullptr,"") && !*listenMoment("",nullptr));
            assert(!*(const char*)listenMomentArgs(nullptr,2) && !*(const char*)listenMomentArgs(nullptr,0));
        }
        else
"""


def compile_model(path):
    src = review.ROOT / "src/mcp"
    audio = (src / "audio_win.inc").read_text("utf8")
    player = audio[audio.index("struct Audition {"):audio.index("static std::string metrics")]
    driver = review.DRIVER
    driver = driver[:driver.index("struct Audition{")] + PLAYER + player + driver[driver.index("struct Offline{"):]
    driver = driver.replace('position="post_fx",source', 'position="master",source')
    driver = driver.replace('.assign(2,', '.assign(96000,')  # A 1000 ms clip at 48 kHz stereo.
    driver = driver.replace('#include "replay_win.inc"', '#include "replay_win.inc"\n#include "listen_moment_win.inc"')
    (path / "listen_moment_win.inc").write_bytes((src / "listen_moment_win.inc").read_bytes())
    with patch.object(review, "DRIVER", driver.replace('if(cmd=="@start")', LOCAL+'if(cmd=="@start")')):
        return feedback.compile_model(path)


def exercise(host, root):
    feedback.setup_copy()
    feedback.lua.execute("""
      function reaper.GetTrackEnvelopeByChunkName() end
      local info=reaper.GetMediaTrackInfo_Value
      function reaper.GetMediaTrackInfo_Value(t,k) return k=='I_NCHAN' and 2 or info(t,k) end
    """)
    options = dict(feedback.write, render=dict(position="master", start_ms=250, duration_ms=1000))
    plan = feedback.preview([feedback.edit(feedback.seed(), velocity_range=[50, 90])], options)["command"]
    query = host.query

    def start():
        request = dict(plan_id=query(plan)["plan_id"], idempotency_key="test")
        assert feedback.server.invoke(host, review.APPLY, request)["state"] == "rendering"
        query("@tick")
        return request

    def cue(command, intent=""):
        return bytes.fromhex(query("@moment "+command+"\t"+intent)).decode()

    def replay(action=""):
        return query("@replay "+(stamp()+" "+action if action else ""))

    def stamp():
        return replay().split()[0]

    def status():
        return query("status test")["listen_moments"]

    def listing():
        return cue("list "+surface+" "+stamp())

    def ticket():
        return listing().split()[0]

    def set_item(fields, text="", old=None):
        return cue("set "+surface+" "+(old or ticket())+" "+fields, text)

    entry = "last_draw = reaper.time_precise()\nloop()"
    script = root/build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "do\n"+ENTRY+"\nend\n"+entry), encoding="utf8")
    config = gfx.MOCK_LUA+HOST+RACK+TREE+"H.folders=true\n"+MCP+FIXTURE+LISTEN+"""
      H.mode=4
      function reaper.MarineRead_ListenMoment(s,text) return H.call(s,text) end
      function gfx.showmenu(s) return H.pickMenu(s) end
      function reaper.GetUserInputs(...) return H.inputs(...) end
    """
    with patch.object(gfx, "MOCK_LUA", config):
        deck = gfx.PanelPreview(str(script), scale=1, dock_size=(1580, 880), auto_dock=False)
    h = deck.H
    h.root, h.call = str(root), cue
    deck.step(1.)
    w, surface = h.work, h.token
    query("@panel "+surface)
    tap = "tap "+surface

    def gesture(clock=False):
        mx, my = h.fit.point(h.fit, *((331, 61) if clock else (563+h.fit.extra, 13)))
        for edge in ((64 if clock else 17), 64, 0):
            deck.set_state(mx=mx, my=my, cap=edge)
            deck.step(.09)
        assert not h.err
        return w.msg

    def menu(*choices, inputs=None):
        def pick(s):
            assert "伪造" not in s and ">" not in s
            name = choices_left.pop(0)
            return next(i for i, row in enumerate(s.split("|"), 1) if row.startswith(name))

        choices_left = list(choices)
        h.pickMenu, h.inputs = pick, inputs
        w.point.listenMenu(w.point, h.mode, 563+h.fit.extra, stamp())
        assert not choices_left and not h.err

    query("@args")
    assert "START PLAYBACK" in gesture()
    h.ps = 1
    assert gesture(True).startswith("TIME 1 /") and len(h.times) == 1
    h.ps = 0
    task = start()
    initial = query("status test")
    assert initial["state"] == "authorized" and "listen_moments" not in initial
    assert cue(tap) == "stopped" and "listen_moments" not in query("status test")
    first = ticket()
    assert set_item("0 1 10 0") == "invalid"
    query("@busy")
    assert cue(tap) == "busy" and set_item("0 0 10 0", old=first) == "busy"
    query("@idle")
    assert replay("0") == "ok" and set_item("0 0 10 0") == "playing"
    query("@time 125999")
    assert gesture(True) == "ORIG / ~125 MS" and len(h.times) == 1
    estimate = "playback_elapsed_estimate"
    original = dict(id=1, round=0, clock=estimate, offset_ms=125, project_ms=375)
    assert status() == dict(position="master", source="project", start_ms=250, duration_ms=1000,
                            revision=1, items=[original])
    query("@time 1000000")
    assert cue(tap) == "stopped" and set_item("0 0 20 0", old=first) == "changed"
    assert "listen_moments" not in query("!status test") and "listen_moments" not in query("project")
    assert query("apply "+task["plan_id"]+" test") == initial
    print("Project fallback, original before round 1, time bounds and owner-only live status OK")

    for n in (1, 2):
        result = feedback.server.invoke(host, review.APPLY, dict(task, proposal=dict(round=n, values=[70+n])))
        assert result["state"] == "rendering" and "listen_moments" not in result
        assert not replay() and not cue(tap) and status()["items"][0] == original
        query("@tick")
        assert replay(str(n)) == "ok"
        query("@time "+str(1000000+n*300000))
        assert gesture() == f"R{n} / ~300 MS"
        if n == 1:
            query("@original")  # Switch in the review window, keeping round 1 focused.
            assert cue(tap) == "ok 0 0"
    assert [i["round"] for i in status()["items"]] == [0, 1, 0, 2]
    assert len(h.times) == 1
    opinion = query("@feedback open "+stamp()).split()[0]
    assert query("@feedback "+opinion+" original") == "ok"
    assert query("status test")["listen_feedback"]["choice"] == "original"
    query("@run")
    assert cue(tap) == "transport"
    query("@halt")
    query("@fail")
    assert replay("2") == "unavailable" and cue(tap) == "stopped"
    query("@ok")
    late = ticket()
    assert replay("2") == replay("stop") == "ok" and cue(tap) == "stopped"
    assert set_item("0 2 20 0", old=late) == "changed"
    print("Completion only, serial replay, review original vs focus, stop, busy transport, failed start OK")

    note = '保留 "尾音", \\|!#>伪造'
    sep = chr(31)

    def restart(*_):
        assert replay("1") == replay("stop") == "ok"
        return True, sep.join(["1", "1", "", "late"])

    menu("手动", inputs=restart)
    assert status()["revision"] == 4 and w.msg == "REOPEN MCP / CHECK TASK"
    before = len(host.phases), len(host.jobs)
    menu("手动", inputs=lambda *_: (True, sep.join(["1", "123", "600", note])))
    assert status()["items"][-1] == dict(id=5, round=1, clock="manual", offset_ms=123,
        end_offset_ms=600, project_ms=373, project_end_ms=850, intent=note)
    menu("原版", "查看", inputs=lambda *_: (True, sep.join(["125", "", note])))
    assert status()["items"][0] == dict(original, intent=note)
    menu("原版", "查看", inputs=lambda *fields: (True, fields[-1]))
    assert status()["revision"] == 6

    def edit(title, count, _, value):
        assert count == 3 and "发起人可见" in title and value.split(sep) == ["125", "", note]
        return True, sep.join(["40", "", ""])

    menu("原版", "查看", inputs=edit)
    assert status()["items"][0] == dict(original, clock="manual", offset_ms=40, project_ms=290)
    menu("原版", "撤回")
    assert [i["id"] for i in status()["items"]] == [2, 3, 4, 5]
    menu("清空", "确认")
    assert status()["items"] == [] and status()["revision"] == 9
    for fields in ("0 0 1000 0", "0 0 1 1", "0 0 2 1", "0 0 0 1001", "0 3 1 0", "1 0 0 0", "0 0 -1 0"):
        assert set_item(fields) != "ok"
    assert set_item("0 0 0 0", "声"*81) == set_item("0 0 0 0", "a\tb") == "invalid"
    for _ in range(16):
        assert set_item("0 0 0 1000", "声"*80) == "ok"
    assert set_item("0 0 0 0") == "full" and len(status()["items"]) == 16
    assert set_item("10 1 0 0") == "changed" and cue("tap wrong") == "stale"
    assert query("status test")["listen_feedback"]["choice"] == "original"
    assert "listen_moments" not in query("recheck "+task["plan_id"]+" ktest 0 0 0 -")
    assert before == (len(host.phases), len(host.jobs)) and not feedback.g.sets and not feedback.g.blocks
    assert query("moment add")["error"] == "BAD_QUERY"
    print("Menu note escaping, edits, withdrawal, clear, capacity, stale IDs, no extra jobs or writes OK")
    query("@expire")
    assert "listen_moments" not in query("status test") and cue(tap) == "project"
    for mode, end in (("@pre", "@lost"), ("@post", "@record"), ("@once", "@decline")):
        query("@unbind")
        query("@auto")
        start()
        query(mode)
        if mode == "@once":
            assert not replay() and not cue(tap)
        else:
            assert set_item("0 0 1 0", old=first) == "changed"
            assert set_item("0 0 999 0") == "ok"
            if mode == "@post":
                assert status()["source"] == "in_mix" and status()["track_ref"] == "t_fixture"
            else:
                assert status()["position"] == "pre_fx" and "track_ref" not in status()
        query(end)
        assert "listen_moments" not in query("status test")
    print("One-shot exclusion, pre-FX, IN MIX, expiry, recording and client loss OK")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        with review.model(compile_model(root)) as host:
            exercise(host, root)
