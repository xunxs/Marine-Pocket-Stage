"""Real UI-thread comparison, deck and Action. Synthetic PCM and a silent device. No DAW."""
from io import BytesIO
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest.mock import patch
import wave

import check_mcp_listen_moments as moments
from check_mcp_listen_moments import feedback as fb, review
from check_point_listen import ENTRY, FIXTURE, HOST, MCP, RACK, TREE, LISTEN, build_panel, gfx


# Use the normal deck token and request guard, including loss of a live
# request during the source check. No real pipe or PlaySoundW is involved.
POINT = r"""
static bool active=false,taken=false,stale=false;
static std::string actionReply;
bool enabled(){return true;}
static void *(*lookup)(const char*)=nullptr;
static int (*audioRevision)(void*)=nullptr;
static int remaining=-1,starts=0;
bool measureLive(uint64_t id){return id==7 && (remaining<0 || remaining-->0);}
#include "point_win.inc"
"""
LOCAL = r"""
        if(cmd.rfind("@point ",0)==0){
            std::cout<<"result \""<<point::call(cmd.c_str()+7)<<"\""<<std::endl;
            continue;
        }
        else if(cmd=="@pause")transport=2;
        else if(cmd=="@late")remaining=1;
        else if(cmd=="@live")remaining=-1;
        else if(cmd=="@pcm"){
            std::printf("result \"");
            for(unsigned char c:audition.wav)std::printf("%02x",c);
            std::puts("\"");std::fflush(stdout);
            continue;
        }
        else if(cmd=="@readout"){
            std::cout<<"result ["<<starts<<","<<task.heard<<","<<task.focus<<","<<task.localSeen<<"]"<<std::endl;
            continue;
        }
        else if(cmd=="@seed"){
            auto fill=[](auto &v,unsigned n){
                for(size_t i=0;i<v.size();++i)v[i]=(int((i*73+n*131)%1048573)-524286)/524288.;
            };
            fill(audition.baseline,0);
            unsigned n=0;
            for(auto &round:task.rounds)fill(round.samples,++n);
            task.localPeak=2;
            assert(!offline.share);
        }
        else if(cmd=="@short")task.rounds.at(0).samples.pop_back();
        else if(cmd=="@restore")task.rounds.at(0).samples.push_back(0);
        else if(cmd=="@metrics")plans.at(waiting).metricsOnly=true;
        else if(cmd=="@normal")plans.at(waiting).metricsOnly=plans.at(waiting).listenOnce=false;
        else
"""


def compile_model(root):
    src = review.ROOT / "src/mcp"
    (root / "point_win.inc").write_bytes((src / "point_win.inc").read_bytes())
    driver = review.DRIVER
    driver = driver[:driver.index("namespace point {")] + driver[driver.index("static const int uiThread"):]
    driver = driver.replace("struct Audition{", POINT + "struct Audition{")
    driver = driver.replace('if(cmd=="@start")', LOCAL+'if(cmd=="@start")')
    driver = driver.replace("auto reply=handle(", """
            auto incoming=other ? cmd.substr(1) : cmd;
            point::Request request(7,incoming,other ? 2 : 1);
            executing=true;
            auto reply=handle(""").replace('std::cout<<"result "<<reply', 'executing=false;std::cout<<"result "<<reply')
    player = moments.PLAYER.replace("played=data && device;", "if(data && device)++starts;played=data && device;")
    with patch.object(review, "DRIVER", driver), patch.object(moments, "PLAYER", player):
        return moments.compile_model(root)


def verify_pcm(q, number, start, end):
    raw = bytes.fromhex(q("@pcm"))
    frames = 48*(end-start)
    assert len(raw) == 44+frames*4
    with wave.open(BytesIO(raw), "rb") as stream:
        assert stream.getparams()[:4] == (2, 2, 48000, frames)
        actual = struct.unpack(f"<{frames*2}h", stream.readframes(frames))
    expected = tuple(int(((i*73+number*131) % 1048573-524286)/524288/2*28000) for i in range(start*96, end*96))
    assert actual == expected
    print(f"R{number} [{start},{end}) ms, {frames} stereo frames, every PCM16 sample and monitor gain OK")


def deck_fixture(host, root):
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = root/build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "do\n"+ENTRY+"\nend\n"+entry), encoding="utf8")
    config = gfx.MOCK_LUA+HOST+RACK+TREE+"H.folders=true\n"+MCP+FIXTURE+LISTEN+"""
      H.mode=4
      function reaper.MarineRead_Point(s)
        local reply=H.remote("@point "..s)
        if s=="open" then H.token=reply end
        return reply
      end
      function reaper.MarineRead_ListenMoment(s,text) return H.call(s,text) end
      function reaper.MarineRead_Replay(s) return H.remote("@replay "..s) end
      function reaper.MarineRead_ListenFeedback(s) return H.remote("@feedback "..s) end
      function gfx.showmenu(s) return H.pickMenu(s) end
      function reaper.GetUserInputs(...) return H.inputs(...) end
    """
    with patch.object(gfx, "MOCK_LUA", config):
        deck = gfx.PanelPreview(str(script), scale=1, dock_size=(1580, 880), auto_dock=False)
    h = deck.H

    def local(cmd, text=""):
        return bytes.fromhex(host.query("@moment "+cmd+"\t"+text)).decode()

    h.root, h.remote, h.call = str(root), host.query, local
    deck.step(1.)
    assert h.work.point.listenCues and not h.err

    def menu(*names, inputs=None, race=None):
        left, menus = list(names), []

        def choose(s):
            assert "伪造" not in s
            menus.append(s)
            if not left:
                return 0
            name = left.pop(0)
            rows = [r for r in s.split("|") if r]
            if race and not left:
                race()
            return next(i for i, row in enumerate(rows, 1) if row.startswith(name))

        h.pickMenu, h.inputs = choose, inputs
        deck.click(*h.fit.point(h.fit, 563+h.fit.extra, 13))
        assert not left and not h.err and not h.action and not h.seek and not h.selectionChanged, (left, h.err)
        assert h.sel == 1 and h.writes == h.edits == h.undos == 0
        return menus

    return deck, menu, local


def exercise(host, root):
    fb.setup_copy()
    fb.lua.execute("""
      function reaper.GetTrackEnvelopeByChunkName() end
      local info=reaper.GetMediaTrackInfo_Value
      function reaper.GetMediaTrackInfo_Value(t,k) return k=='I_NCHAN' and 2 or info(t,k) end
      function reaper.MarineRead_Point(s) if s=="features" then return "p2" end end
      function reaper.MarineRead_ListenMoment(s,t) if s=="features" and t=="" then return cueVersion end end
    """)
    scope = dict(fb.write, render=dict(position="master", start_ms=250, duration_ms=1000))
    plan = fb.preview([fb.edit(fb.seed(), velocity_range=[50, 90])], scope)["command"]
    project, q = review.project, host.query
    deck, menu, local = deck_fixture(host, root)
    h = deck.H
    assert "audio.listen_cue" not in q("project")["features"]
    fb.g.cueVersion = local("features")
    assert fb.g.cueVersion == "c1" and "audio.listen_cue" in q("project")["features"]

    def start():
        nonlocal plan_id, key, wire
        preview = q(plan)
        assert preview["state"] == "previewed", preview
        plan_id = preview["plan_id"]
        key = "excerpt"
        wire = f"cue {project} {plan_id} {key} "
        q("@ask")
        assert q(f"apply {plan_id} {key}")["state"] == "awaiting_confirmation"
        assert q(wire+"0 0 0 1") == {"error": "NOT_AUTHORIZED"}
        q("@approve")
        assert q(wire+"0 0 0 1") == {"error": "RENDER_PENDING"}
        q("@tick")

    def propose(n):
        request = dict(plan_id=plan_id, idempotency_key=key, proposal=dict(round=n, values=[70+n]))
        assert fb.server.invoke(host, review.APPLY, request)["state"] == "rendering"
        q("@tick")
        q("@seed")

    def status():
        return q("status "+key)

    def offer(args, revision, n, a, b):
        expected = dict(state="offered", revision=revision, position="master", source="project", round=n,
                        start_ms=250, duration_ms=1000, offset_ms=a, end_offset_ms=b, project_ms=250+a, project_end_ms=250+b)
        result = q(wire+args)
        assert result == dict(project_ref=project, plan_id=plan_id, idempotency_key=key, listen_cue=expected), result
        assert status()["listen_cue"] == expected
        return result

    def snapshot():
        stamp = q("@replay ").split()[0]
        return local(f"range {h.token} {stamp}").split()[0]

    def play(ticket):
        return local(f"play {h.token} {ticket} cue")

    plan_id = key = wire = None
    start()
    original = offer("0 0 0 1", 1, 0, 0, 1)
    assert q("play "+h.token+" "+snapshot()+" cue") == {"error": "BAD_QUERY"}
    assert q("respond "+h.token+" "+snapshot()+" cue") == {"error": "BAD_QUERY"}
    assert q(wire+"0 0 0 1") == original and q("@readout") == [0, 0, 0, 0]
    assert "listen_cue" not in q("!status "+key) and "listen_cue" not in q(f"apply {plan_id} {key}")
    assert "listen_cue" not in q(f"recheck {plan_id} k{key} 0 0 0 -")
    assert q(f"clipbin {plan_id} {key} 0 0")["error"] == "AUDIO_NOT_AUTHORIZED"
    frozen = status()
    for a, error in (("0 0 1 2", "LISTEN_CUE_STALE"), ("0 withdraw", "LISTEN_CUE_STALE"),
                     ("1 1 0 1", "ROUND_UNAVAILABLE"), ("1 0 1 1", "INVALID_RANGE"),
                     ("1 0 5 4", "INVALID_RANGE"), ("1 0 999 1001", "INVALID_RANGE"),
                     ("1 0 0 1 extra", "BAD_QUERY"), ("1 0 -1 2", "BAD_QUERY"), ("1 0 2", "BAD_QUERY"),
                     ("1 0 0 0", "INVALID_RANGE"), ("9007199254740991 0 1 2", "BAD_QUERY")):
        assert q(wire+a) == {"error": error}, a
    for wrong in (wire.replace(key, "other"), wire.replace(project, "p_"+"b"*32), wire.replace(plan_id, "unknown")):
        assert q(wrong+"1 0 0 1") == {"error": "NOT_AUTHORIZED"}
    assert q("!"+wire+"1 0 0 1") == q("!"+wire+"1 withdraw") == {"error": "WRONG_CLIENT"}
    for flag, reset, error in (("@once", "@normal", "NOT_AUTHORIZED"), ("@metrics", "@normal", "NOT_AUTHORIZED"),
                               ("@late", "@live", "DECK_POINT_UNAVAILABLE")):
        q(flag)
        assert q(wire+"1 0 1 2") == {"error": error}
        q(reset)
    for flag in ("@run", "@pause"):
        q(flag)
        deck.step(.8)
        assert not h.work.point.hasCue and "只听这段" not in menu()[0]
        assert q(wire+"1 0 1 2") == {"error": "LISTEN_CUE_TRANSPORT"}
        q("@halt")
        deck.step(.8)
        assert h.work.point.hasCue and "只听这段" in menu()[0]
    assert status() == frozen
    print("Baseline, exact retry, strict scope, bounds, handshake, losing the request and no sharing OK")
    stale = snapshot()
    propose(1)
    assert play(stale) == "changed"
    propose(2)
    q("@short")
    assert q(wire+"1 1 0 50") == {"error": "ROUND_UNAVAILABLE"}
    q("@restore")
    q("@seed")
    assert q("@readout") == [0, 0, 2, 0]
    assert q(wire+"0 0 0 1") == original
    deck.step(.8)
    assert h.work.point.hasCue and "只听这段" in menu()[0] and not q("@pcm")
    menu("只听这段")
    verify_pcm(q, 0, 0, 1)
    q("@time 1000")
    assert local("tap "+h.token) == "stopped"
    menu("只听这段", race=lambda: offer("1 1 123 600", 2, 1, 123, 600))
    assert h.work.msg == "REOPEN MCP / CHECK TASK" and q("@readout") == [1, 0, 2, 0]
    text = menu("只听这段")[0]
    assert "第 1 轮" in text and "片内 123–600 ms" in text and "工程 373–850 ms" in text
    verify_pcm(q, 1, 123, 600)
    assert q("@readout") == [2, 1, 2, 0] and play(snapshot()) == "playing"
    q("@time 93999")
    assert local("tap "+h.token) == "ok 1 215"
    mark, = status()["listen_moments"]["items"]
    assert mark == dict(id=1, round=1, clock="playback_elapsed_estimate", offset_ms=215, project_ms=465)
    q("@time 477999")
    assert local("tap "+h.token) == "ok 1 599"
    q("@time 478000")
    assert local("tap "+h.token) == "stopped"
    print("No automatic playback, explicit old-round replay, menu correction, focus and bounded tap offsets OK")

    def correction(title, count, *_):
        assert "片内 123–600 ms" in title and count == 1
        offer("2 2 999 1000", 3, 2, 999, 1000)
        return True, "过期的反馈"

    menu("反馈这段", inputs=correction)
    assert status()["listen_moments"]["revision"] == 2 and h.work.msg == "REOPEN MCP / CHECK TASK"
    text = '保留 "尾音", \\|!#>伪造'
    menu("反馈刚听的片段", inputs=lambda *_: (True, text))
    old = dict(id=3, round=1, offset_ms=123, end_offset_ms=600, project_ms=373, project_end_ms=850,
               intent=text, clock="manual")
    assert status()["listen_moments"]["items"][-1] == old
    menu("只听这段")
    verify_pcm(q, 2, 999, 1000)
    assert q("@readout") == [3, 2, 2, 0]

    def during(title, count, *_):
        assert "第 2 轮" in title and "片内 999–1000 ms" in title and count == 1
        q("@time 479000")  # Natural end while the user is typing.
        return True, "再松一点"

    menu("反馈这段", inputs=during)
    newest = dict(id=4, round=2, offset_ms=999, end_offset_ms=1000, project_ms=1249, project_end_ms=1250,
                  intent="再松一点", clock="manual")
    assert status()["listen_moments"]["items"][-2:] == [old, newest]
    menu("试听偏好", "喜欢原版")
    assert status()["listen_feedback"]["choice"] == "original"
    for invalid in ("", " "*2, "声"*81):
        menu("反馈这段", inputs=lambda *_: (True, invalid))
        assert status()["listen_moments"]["revision"] == 4 and h.work.msg == "CHECK TIME OR TEXT"
    assert local("respond "+h.token+" "+snapshot()+" cue", "bad\ttext") == "invalid"
    before = status()
    menu("回听瞬间", "第 1 轮    123–600", "只听这段")
    verify_pcm(q, 1, 123, 600)
    assert status() == before
    menu("停止回听")
    assert not q("@pcm") and local("tap "+h.token) == "stopped"
    sep = chr(31)

    def manual(title, count, _, value):
        assert count == 4 and value.split(sep) == ["1", "", "", ""]
        return True, sep.join(["1", "25", "99", "起音"])

    menu("回听瞬间", "手动", inputs=manual)
    assert status()["listen_moments"]["items"][-1]["project_ms"] == 275
    menu("回听瞬间", "第 1 轮    25–99", "撤回")
    assert status()["listen_moments"]["items"] == before["listen_moments"]["items"]
    print("Separate actual-heard vs corrected ranges, feedback and global vote, mark replay and removal OK")

    # A full notebook must never open a dialog that silently loses new text.
    # A listener can still play the excerpt, edit a mark or free one slot.
    for i in range(12):
        assert local("respond "+h.token+" "+snapshot()+" cue", f"mark {i}") == "ok"
    saved = status()["listen_moments"]["items"]
    assert len(saved) == 16
    text = menu()[0]
    assert "只听这段" in text and "回听瞬间已满" in text
    assert "反馈这段" not in text and "反馈刚听的片段" not in text
    assert local("respond "+h.token+" "+snapshot()+" cue", "overflow") == "full"
    assert status()["listen_moments"]["items"] == saved
    for extra in reversed(saved[4:]):
        stamp = q("@replay ").split()[0]
        ticket = local(f"list {h.token} {stamp}").split()[0]
        assert local(f"drop {h.token} {ticket} {extra['id']}") == "ok"
        assert "反馈这段" in menu()[0]
    assert status()["listen_moments"]["items"] == saved[:4]
    print("No empty prompt during playback or pause. Capacity checked before input, playback and removal retained OK")

    old_ticket = snapshot()
    withdrawn = dict(project_ref=project, plan_id=plan_id, idempotency_key=key,
                     listen_cue=dict(revision=4, state="withdrawn"))

    def withdraw():
        assert q(wire+"3 withdraw") == withdrawn

    menu("只听这段", race=withdraw)
    withdraw()
    assert q(wire+"2 2 999 1000") == q(wire+"4 withdraw") == {"error": "LISTEN_CUE_STALE"}
    assert play(old_ticket) == "changed" and not q("@pcm") and q("@readout") == [4, 1, 2, 0]
    assert status()["listen_cue"] == withdrawn["listen_cue"] and status()["listen_feedback"] == before["listen_feedback"]
    assert "只听这段" not in menu()[0]
    offer("4 1 0 1000", 5, 1, 0, 1000)
    old_ticket = snapshot()
    q("@fail")
    assert play(old_ticket) == "unavailable" and not q("@pcm") and local("tap "+h.token) == "stopped"
    q("@ok")
    assert play(old_ticket) == "changed" and q("@readout")[0] == 4
    menu("只听这段")
    verify_pcm(q, 1, 0, 1000)
    assert q("@readout") == [5, 1, 2, 0]
    old_ticket = snapshot()
    old_surface = h.token
    assert q("@point close "+old_surface) == "ok"
    assert play(old_ticket) == "stale" and q(wire+"5 0 0 1") == {"error": "DECK_POINT_UNAVAILABLE"}
    assert status()["listen_cue"] == dict(revision=6, state="withdrawn")
    h.token = q("@point open")
    assert h.token != old_surface and q(wire+"6 0 0 1") == {"error": "DECK_POINT_UNAVAILABLE"}
    assert local("hello "+h.token) == "c1" and play(old_ticket) == "changed"
    assert local("tap "+h.token) == "stopped"
    assert local("respond "+h.token+" "+snapshot()+" heard", "旧掌机") == "changed"
    assert q(wire+"5 withdraw") == q(wire+"4 1 0 1000") == {"error": "LISTEN_CUE_STALE"}
    assert q("@readout")[0] == 5 and "selected_round" not in status()
    assert not fb.g.sets and not fb.g.blocks and len(host.jobs) == 3
    print("Withdrawal and lost reply, old menu, failed playback, closed or incompatible surface OK")

    def reset():
        q("@unbind")
        start()

    for mode, position, source in (("@pre", "pre_fx", "project"), ("@post", "post_fader", "in_mix")):
        reset()
        q(mode)
        cue = q(wire+"0 0 230 290")["listen_cue"]
        assert cue["position"] == position and cue["source"] == source
        assert ("track_ref" in cue) == (mode == "@post")
        assert (cue["project_ms"], cue["project_end_ms"]) == (480, 540)
    for terminal in ("@expire", "@lost", "@record", "@decline", "@switch"):
        reset()
        offer("0 0 50 100", 1, 0, 50, 100)
        old_ticket = snapshot()
        q(terminal)
        assert play(old_ticket) != "ok" and q(wire+"1 0 10 20") == {"error": "NOT_AUTHORIZED"}
        assert "listen_cue" not in status() and q("@readout")[0] == 5
    for remote in (True, False):
        reset()
        propose(1)
        offer("0 1 0 100", 1, 1, 0, 100)
        current = snapshot()
        fb.g.copy_muted = True
        if remote:
            assert q(wire+"1 1 200 300") == {"error": "SOURCE_CHANGED"}
        else:
            assert play(current) == "changed"
        assert status()["error"] == "SOURCE_CHANGED" and "listen_cue" not in status()
        assert not q("@pcm") and q("@readout")[0] == 5
        fb.g.copy_muted = None
    assert not fb.g.sets and not fb.g.blocks
    print("Point metadata, ended tasks, recording, owner loss, tab changes and source drift OK. Zero writes.")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        with review.model(compile_model(root)) as model:
            exercise(model, root)
