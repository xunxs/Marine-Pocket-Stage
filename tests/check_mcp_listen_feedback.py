"""Live listening feedback through the assembled deck, review dispatcher and Action. No DAW."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import check_mcp_recheck as review
from check_mcp_deck import MOCK, build_panel, gfx
from check_mcp_first_round import g, lua, patch as edit, preview, seed, server, setup_copy, write

# Extend the existing UI/render clock fixture with local calls only. No such
# commands are accepted by handle(), the real pipe dispatcher under test.
LOCAL = r"""
        if(cmd.rfind("@feedback ",0)==0 || cmd.rfind("@replay ",0)==0){
            bool feedback=cmd[1]=='f';
            void *arg=cmd.data()+(feedback ? 10 : 8);
            auto api=feedback ? localFeedbackArgs : localReplayArgs;
            auto text=(const char*)api(&arg,1);
            std::cout<<"result \""<<text<<"\""<<std::endl;
            continue;
        }
        else if(cmd=="@busy")executing=true;
        else if(cmd=="@idle")executing=false;
        else if(cmd=="@run")transport=1;
        else if(cmd=="@halt")transport=0;
        else if(cmd=="@switch")sameProject=false;
        else if(cmd=="@unbind"){clearReview();sameProject=true;reviewed=true;}
        else if(cmd=="@playing")assert(played>0 && task.focus==1);
        else if(cmd=="@guard"){
            assert(!*localFeedback(nullptr) && !*(const char*)localFeedbackArgs(nullptr,1));
            assert(!*(const char*)localFeedbackArgs(nullptr,0));
        }
        else
"""


def compile_model(path):
    driver = review.DRIVER.replace('bool current(){return true;}',
                                   'bool sameProject=true; bool current(){return sameProject;}')
    marker = 'if(cmd=="@start")'
    with patch.object(review, "DRIVER", driver.replace(marker, LOCAL+marker)):
        return review.compile_model(path)


def deck(host, root):
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = root / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.fit=fit\n"+entry), "utf8")
    extra = """
    function reaper.MarineRead_Replay(s) return H.call("@replay "..s) end
    function reaper.MarineRead_ListenFeedback(s) return H.call("@feedback "..s) end
    function gfx.showmenu(text) return H.pick(text) end
    """
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA+"H.folders=true\n"+MOCK+extra):
        panel = gfx.PanelPreview(str(script), scale=1, dock_size=(340, 720), auto_dock=False)
    h = panel.H
    h.mode, h.call = 3, host.query
    panel.step(.3)

    def click(item="", opinion=None, race=None, *, invalidate=None):
        menus = []

        def pick(text):
            if not menus and invalidate:
                invalidate()  # During the first popup, before the preference row is chosen.
            if menus and race:
                race()
            name = opinion if menus else item
            menus.append(text)
            if not name:
                return 0
            rows = [r.lstrip("!") for r in text.split("|") if r]
            return next(i for i, row in enumerate(rows, 1) if row.startswith(name))

        h.pick = pick
        panel.click(*h.fit.point(h.fit, 563+h.fit.extra, 13))
        expected = 2 if item == "试听偏好" and not invalidate else 1
        assert not h.err and not h.action and len(menus) == expected, (h.err, menus)
        return menus

    return click


def exercise(host, root):
    setup_copy()
    lua.execute("""
      function reaper.GetTrackEnvelopeByChunkName() end
      local info=reaper.GetMediaTrackInfo_Value
      function reaper.GetMediaTrackInfo_Value(t,k)
        return k=="I_NCHAN" and 2 or info(t,k)
      end
    """)
    page = seed()
    command = preview([edit(page, velocity_range=[50, 90])], dict(write, max_rounds=4))["command"]
    fixed = preview([edit(page, velocity=65)])["command"]
    query = host.query
    click = deck(host, root)

    def submit(key, plan=command):
        p = query(plan)
        assert p["state"] == "previewed", p
        return dict(plan_id=p["plan_id"], idempotency_key=key)

    def apply(request, **args):
        return server.invoke(host, review.APPLY, dict(request, full=True, **args))

    def status(request, **args):
        return server.invoke(host, review.STATUS, dict(idempotency_key=request["idempotency_key"], **args))

    def feedback(command):
        return query("@feedback "+command)

    def ticket():
        stamp = query("@replay ").split()[0]
        token, through, choice = feedback("open "+stamp).split()
        assert token.startswith(stamp+".")
        return token

    query("@guard")
    query("@ask")
    task = submit("first")
    first = dict(round=1, values=[66])
    assert apply(task)["state"] == "awaiting_confirmation"
    assert "回听" not in click()[0] and not feedback("open 1.0")
    query("@approve")
    query("@tick")
    assert "试听偏好" not in click()[0] and status(task)["state"] == "authorized"
    assert apply(task, proposal=first)["state"] == "rendering"
    query("@tick")
    initial = status(task, full=True)
    assert initial["round"] == 1 and "listen_feedback" not in initial
    assert "未表态" in click()[0]
    assert "#撤回偏好" in click("试听偏好")[1] and status(task, full=True) == initial
    click("播放第 1 轮")
    query("@playing")
    assert status(task, full=True) == initial
    jobs, phases = host.jobs.copy(), host.phases.copy()
    click("试听偏好", "喜欢原版")
    opinion = dict(choice="original", through_round=1, revision=1)
    assert status(task, full=True) == dict(initial, listen_feedback=opinion)
    assert status(task)["listen_feedback"] == opinion
    # A malformed field must not redirect a human's choice to a future
    # round, another task, or an application receipt.
    live = dict(initial, listen_feedback=opinion)
    with patch.object(host, "query", side_effect=lambda *_: live.copy()):
        assert "listen_feedback" not in apply(task)
        assert status(task)["listen_feedback"] == opinion
        for bad in (None, [], {}, dict(opinion, choice="apply"), dict(opinion, revision=True),
                    dict(opinion, choice="round"), dict(opinion, through_round=2),
                    dict(opinion, choice="round", round=2), dict(opinion, confirmed=True)):
            live["listen_feedback"] = bad
            assert status(task)["error"] == "INVALID_RESPONSE"
        live.update(listen_feedback=opinion, state="rendering")
        assert status(task)["error"] == "INVALID_RESPONSE"
        live.update(round=2)
        assert status(task)["listen_feedback"] == opinion
        for field, bad in (("plan_id", None), ("plan_id", "plan_"), ("writes_performed", 1),
                           ("writes_performed", False)):
            previous, live[field] = live[field], bad
            assert status(task)["error"] == "INVALID_RESPONSE"
            live[field] = previous
        live.update(idempotency_key="unrelated")
        assert status(task)["error"] == "INVALID_RESPONSE"
    query("@playing")
    assert query("!status first") == query("apply "+task["plan_id"]+" first")
    assert "listen_feedback" not in query("!status first")
    assert "listen_feedback" not in query("project")
    assert "listen_feedback" not in query(f"recheck {task['plan_id']} kfirst 0 0 0 -")
    assert query("feedback original")["error"] == "BAD_QUERY"
    assert query(f"clip {task['plan_id']} first 1 0")["error"] == "AUDIO_NOT_AUTHORIZED"
    assert apply(task, proposal=first) == initial
    assert host.jobs == jobs and host.phases == phases+["project"]
    click("停止回听")
    query("@silence")
    assert status(task)["listen_feedback"] == opinion and not g.sets and not g.blocks
    print("ASK, no proposal yet, cancellation, concurrent playback, owner-only status and unmodified replay OK")

    for bad in ("0", "01", "2", "round", "none ", "-1", "select 1", "approve", "stop", "9"*200):
        token = ticket()
        assert feedback(token+" "+bad) != "ok" and feedback(token+" 1") == "changed"
    old, fresh = ticket(), ticket()
    assert feedback("check "+old) == "changed"
    assert feedback("check "+fresh) == fresh+" 1 original"
    assert feedback(old+" none") == "changed" and feedback(fresh+" close") == "ok"
    assert feedback(fresh+" none") == "changed"
    for start, end in (("@busy", "@idle"), ("@run", "@halt")):
        late = ticket()
        query(start)
        assert feedback(late+" none") != "ok"
        query(end)
        assert feedback(late+" none") == "changed"
        click("试听偏好", invalidate=lambda: query(start))
        query(end)
    newer = []
    click("试听偏好", invalidate=lambda: newer.append(ticket()))
    assert feedback("check "+newer[0]) == newer[0]+" 1 original"
    assert feedback(newer[0]+" close") == "ok"
    assert status(task, full=True) == dict(initial, listen_feedback=opinion)
    late = ticket()
    click("试听偏好", "喜欢第 1 轮")
    assert feedback(late+" none") == "changed"
    opinion = dict(choice="round", round=1, through_round=1, revision=2)
    assert status(task)["listen_feedback"] == opinion
    assert "!喜欢第 1 轮" in click("试听偏好")[1]
    print("Malformed, busy, transport, used, dismissed and replaced menu tickets refused OK")

    def next_round():
        assert apply(task, proposal=dict(round=2, values=[78]))["state"] == "rendering"
        assert status(task)["listen_feedback"] == opinion and not feedback("open 1.1")
        query("@tick")

    click("试听偏好", "都不满意", next_round)
    assert status(task)["round"] == 2 and status(task)["listen_feedback"] == opinion
    assert "喜欢第 1 轮（截至第 1 轮）" in click()[0]
    jobs, phases = host.jobs.copy(), host.phases.copy()
    for rev, (label, choice) in enumerate((("都不满意", "none"), ("再试试", "try_again"),
                                           ("撤回偏好", "withdrawn"), ("喜欢第 2 轮", "round")), 3):
        click("试听偏好", label)
        expected = dict(choice=choice, revision=rev, through_round=2)
        if choice == "round":
            expected["round"] = 2
        assert status(task)["listen_feedback"] == expected
        result = asyncio.run(server._wait_status(host, dict(idempotency_key="first", wait_ms=2000)))
        assert result["listen_feedback"] == expected and result["writes_performed"] == 0
        if choice == "withdrawn":
            assert "已撤回" in click()[0] and feedback(ticket()+" withdrawn") != "ok"
    assert host.jobs == jobs and host.phases == phases and not g.sets and not g.blocks

    def render(number, complete=False):
        assert apply(task, proposal=dict(round=number, values=[70+number]))["state"] == "rendering"
        if complete:
            query("@tick")

    click("试听偏好", invalidate=lambda: render(3))
    query("@tick")
    click("试听偏好", invalidate=lambda: render(4, complete=True))
    assert status(task)["round"] == 4 and status(task)["listen_feedback"] == expected
    assert "喜欢第 2 轮（截至第 2 轮）" in click("试听偏好")[1]
    old = ticket()
    done = apply(task, select_round=1)
    assert done["selected_round"] == 1 and done["writes_performed"] == 1
    assert status(task, full=True) == done and "listen_feedback" not in done and g.sets == g.blocks == 1
    assert feedback(old+" 1") != "ok" and apply(task, select_round=2) == done
    print("New round during click, original range retained, updates, withdrawal and explicitly different selection OK")

    seed()
    query("@auto")
    old_task = submit("old", fixed)
    new_task = submit("new", fixed)
    assert apply(old_task)["state"] == "rendering"
    query("@tick")
    query("@tick")
    assert feedback(ticket()+" original") == "ok"

    def replace_task():
        assert apply(old_task, stop=True)["state"] == "cancelled"
        assert apply(new_task)["state"] == "rendering"
        query("@tick")
        query("@tick")
        newer.append(ticket())

    click("试听偏好", invalidate=replace_task)
    assert feedback(newer[-1]+" 1") == "ok"  # Checking the old menu must not replace or close the new ticket.
    click("试听偏好", invalidate=lambda: feedback(ticket()+" none"))
    assert status(new_task)["listen_feedback"]["choice"] == "none"
    click("试听偏好", invalidate=lambda: query("@decline"))
    assert status(new_task)["state"] == "cancelled"
    print("No stale submenu on busy, transport, render, newer ticket, same-mode replacement, update or stop OK")
    for signal in ("@expire", "@lost", "@record", "@decline", "@switch", "@unbind"):
        req = submit(signal[1:], fixed)
        assert apply(req)["state"] == "rendering"
        query("@tick")
        query("@tick")
        assert "listen_feedback" not in status(req)
        token = ticket()
        assert feedback(token+" 1") == "ok" and feedback(token+" none") == "changed"
        assert status(req)["listen_feedback"] == dict(revision=1, choice="round", round=1, through_round=1)
        assert "listen_feedback" not in status(task)
        token = ticket()
        query(signal)
        assert feedback(token+" original") != "ok"
        assert "listen_feedback" not in status(req) and not g.sets and not g.blocks
        if signal == "@switch":
            query("@unbind")
            query("@auto")
    query("@auto")
    one = submit("once", "audition q,0,120,0,0,4000 r,master,-,0")
    assert apply(one)["state"] == "rendering"
    query("@tick")
    assert status(one)["listen_once"] and not query("@replay ") and not feedback("open 1.0")
    assert apply(one, stop=True)["state"] == "cancelled"
    print("Fixed AUTO, expiry, process loss, recording, close, project change, unbind and single listen OK")


if __name__ == "__main__":
    assert __debug__
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        with review.model(compile_model(path)) as host:
            exercise(host, path)
