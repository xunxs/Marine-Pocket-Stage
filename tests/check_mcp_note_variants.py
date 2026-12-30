"""Live review dispatcher, assembled Action and a separate in-memory renderer. No DAW."""
import json
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import check_mcp_first_round as base
import check_mcp_note_audition as audition
from check_mcp_note_bounds import PPQ, SOURCE, g, header, lua, packet, pair, project, ref, seed, window
from check_mcp_relative_notes import Memory, server


# Keep the real dispatcher, retries, deadline, permissions and review checks.
# Capture each private job at the worker boundary. The clock and PCM are fake.
DRIVER = (base.DRIVER
          .replace('std::cout<<"queue "<<round<<" "<<v<<std::endl;',
                   '''std::cout<<"queue "<<(round ? "trial " : "begin ")<<p.evidence<<midi<<" "
                         <<(round ? v+" " : "")<<p.ops<<std::endl;''')
          .replace('static bool live=true', 'static bool late=false,live=true')
          .replace('return response;', '''if(late && cmd.rfind("variant ",0)==0){late=false;live=false;}
    return response;''')
          .replace('if(cmd=="@start")', '''if(cmd=="@late")late=true;
        else if(cmd=="@back")live=true;
        else if(cmd.rfind("@listen ",0)==0){
            const auto n=unsigned(std::stoi(cmd.substr(8)));
            assert(playReview(n) && std::abs(played-(n+1)/10.)<1e-6);
        }
        else if(cmd=="@start")'''))


def command(page, edits, guard=None, rounds=5, write=True):
    return (f"variants q,{rounds},120,{int(write)},0,4000 r,master,-,0 " + header(page)
            + edits + (guard if guard is not None else window()) + ",variants")


def update(note, velocity=255, pitch=255, flags=0):
    return note[-12:]+"ff"*8+f"{pitch:02x}{velocity:02x}ff{flags:02x}"


def insert(a=104, b=105, pitch=60, ms=False):
    return "0"*12+"ff"*8+f"{pitch:02x}4f0410,at,0001"+pair(a, b, ms)


class Review(base.Host):
    def __init__(self, process):
        super().__init__(process)
        audition.setup_copy()
        # Independent global reaper table, callbacks, take pointers and undo.
        runtime = runpy.run_path(str(base.ROOT/"tests/check_mcp_relative_notes.py"))
        self.worker = runtime["g"]
        self.vm = runtime["lua"]
        with patch.object(audition, "lua", self.vm):
            self.render = audition.setup_copy()

    def open(self, key, cmd):
        self.key = key
        self.original = g.physical()
        self.preview = self.query(cmd)
        assert self.preview["scope"]["note_variants"] and not self.preview["scope"]["ranges"]
        assert "fixed_candidate" not in self.preview["scope"]
        self.plan = self.preview["plan_id"]
        self.task = self.plan+" "+key
        return self.query("apply "+self.task)

    def status(self):
        return self.query("status "+self.key)

    def page(self, n, offset=0, limit=128):
        return self.query(f"candidate {self.key} {n} {offset} {limit}")

    def proposal(self, n, parent, source, edits):
        stamp = source["note_snapshot"] if isinstance(source, dict) else source
        return f"propose {self.task} {n} v{parent}_{stamp}_{edits}"

    def choose(self, n):
        return self.query(f"select {self.task} {n}")

    def copy(self, request):
        self.worker.seed(PPQ, self.original)
        metadata = self.vm.table(controls=self.vm.table())
        result = self.render(project[2:]+" 0 "+request, metadata)
        if metadata.verifyTakes:
            metadata.verifyTakes()
        return result

    def finish(self, n, expected=None):
        status = self.status()
        assert status["state"] == "rendering" and status["round"] == n, status
        job = self.jobs[-1]
        result = self.copy(job)
        assert result.state in ("authorized", "already_satisfied", "applied"), (result.error, result.state)
        if expected is not None:
            assert self.worker.physical() == expected
        assert self.worker.sets == self.worker.blocks == int(result.state == "applied")
        self.query("@tick")
        assert not g.sets and not g.blocks and g.physical() == self.original
        return self.worker.physical()

    def ready(self, key, cmd):
        self.query("@auto")
        assert self.open(key, cmd)["state"] == "rendering"
        self.finish(0, self.original)
        self.finish(1)
        return self.page(1)


def branches(host):
    src = seed()
    guard = window(keep=[ref(src, 103, 3)])
    cmd = command(src, update(ref(src), 91), guard, rounds=4)
    host.query("@ask")
    assert host.open("listen", cmd)["state"] == "awaiting_confirmation"
    text = host.preview["confirmation_text"]
    assert "保护 1" in text and "最多 4 轮" in text and "读取各版音符" in text
    assert host.page(0)["error"] == "NOT_AUTHORIZED"
    host.query("@approve")
    assert host.page(0)["error"] == host.page(1)["error"] == "RENDER_PENDING"
    host.finish(0, packet(SOURCE))
    original = host.page(0)
    assert original["notes"][2]["velocity"] == 85 and "from_round" not in original
    b = SOURCE.copy()
    b[7] = (103, 3, "933c5b")
    host.finish(1, packet(b))
    one = host.page(1)
    assert one["from_round"] == 0 and one["total"] == 6 and one["writes_performed"] == 0
    assert one["note_snapshot"] != original["note_snapshot"] and one["note_snapshot"][0] == "v"
    assert [row["within"] for row in one["notes"]] == ["before","crossing","inside","inside","crossing","after"]
    assert [row["editable"] for row in one["notes"]] == [False,False,True,False,False,False]
    assert one["notes"][3]["kept"] and one["notes"][2]["velocity"] == 91
    assert one["notes"][2]["project_ms"] == 500+103*500/PPQ
    assert one["notes"][2]["project_end_ms"] == 500+104*500/PPQ
    assert host.page(1, 2, 2)["notes"] == one["notes"][2:4] and host.page(1, 2, 2)["next_offset"] == 4
    assert "next_offset" not in host.page(1, 4, 2) and host.page(1, 6)["notes"] == []
    assert host.page(1, 0, 257)["error"] == "BAD_QUERY"
    assert host.query("!candidate listen 1 0 1")["error"] == "WRONG_CLIENT"
    assert host.query("candidate other 1 0 1")["error"] == "UNKNOWN_REQUEST"
    assert host.page(2)["error"] == "ROUND_UNAVAILABLE"
    assert host.query("clipbin "+host.task+" 1 0")["error"] == "AUDIO_NOT_AUTHORIZED"
    assert "notes" not in host.status() and "note_snapshot" not in host.status()
    # B1 adds a one-pulse note with a millisecond placement. B2 is a
    # different continuation of B. Neither can reuse the other's IDs.
    add = insert(104*500/PPQ, 500/PPQ, ms=True)
    two = host.proposal(2, 1, "-", add)
    assert host.query("!"+two)["error"] == "WRONG_CLIENT"
    assert host.query(two)["state"] == "rendering"
    assert host.query(two) == host.status() and host.page(1) == one
    assert host.query(host.proposal(2, 0, "-", add))["error"] == "ROUND_CONFLICT"
    assert host.page(2)["error"] == host.choose(1)["error"] == "RENDER_PENDING"
    first_child = b[:12]+[(104, 0, "933c4f"), (105, 0, "833c00")]+b[12:]
    job = host.jobs[-1]
    # Corrupt the parent stamp carried by the worker's private request.
    prior = job.split("~", 1)[1][:16]
    bad = job.replace("~"+prior, "~"+"0"*16)
    check = host.vm.eval("function(f,...) local ok,v=pcall(f,...) return ok,v.error end")
    host.worker.seed(PPQ, host.original)
    assert check(host.render, project[2:]+" 0 "+bad, host.vm.table()) == (False, "PLAN_CHANGED")
    assert host.worker.sets == 0
    child_bytes = host.finish(2, packet(first_child))
    child = host.page(2)
    assert child["total"] == 7 and child["from_round"] == 1
    assert child["notes"][5]["start_ppq"] == 104 and child["notes"][5]["end_ppq"] == 105
    two_reply = host.status()
    assert host.query(two) == two_reply
    host.query("@play")
    three = host.proposal(3, 1, one, update(ref(one), flags=32))
    assert host.query(three)["state"] == "rendering"
    host.finish(3, packet([v for i, v in enumerate(SOURCE) if i not in (7,9)]))
    sibling = host.page(3)
    assert sibling["total"] == 5 and sibling["from_round"] == 1
    assert host.page(1) == one and host.page(2) == child and host.page(0) == original
    assert host.query(two) == two_reply and host.status()["round"] == 3
    # Edit the new note on B1, then choose the older unmodified B1.
    four = host.proposal(4, 2, child, update(ref(child, 104), 44))
    assert host.query(four)["state"] == "rendering"
    descendant = first_child.copy()
    descendant[12] = (104, 0, "933c2c")
    host.finish(4, packet(descendant))
    assert host.page(4)["from_round"] == 2
    for n in (0, 1, 2, 3, 4, 1):
        host.query(f"@listen {n}")
    assert host.query(host.proposal(5, 1, "-", add))["error"] == "ROUND_LIMIT"
    done = host.choose(2)
    assert done["state"] == "applied" and done["selected_round"] == 2 and done["from_round"] == 1
    assert done["writes_performed"] == g.blocks == g.sets == 1 and done["undo_label"] == g.title
    assert g.physical() == child_bytes and done["verified"][0]["note_count"] == 7
    assert host.page(2)["error"] == "ROUND_UNAVAILABLE"
    assert host.choose(1) == host.query(two) == host.status() == done and g.sets == 1
    check = host.query(f"recheck {host.plan} klisten 1 0 64 -")
    assert check["_check"]["checks"][0]["difference_count"] == 0, check
    print("Original, B, B1, B2 and B1 child: page, render bytes, parent pin, replay, choice and recheck OK")
    return one


def permissions(host, prior):
    src = seed()
    field = window(allow="008", keep=[ref(src, 103, 3)])
    cmd = command(src, update(ref(src), 91), field, write=False)
    for bad in (cmd.removesuffix(",variants"), cmd.replace("variants q", "batch q"),
                cmd.replace("variants q", "batch q")+" ", cmd.replace("q,5", "q,1"),
                cmd.replace(" r,master,-,0", ""), cmd.replace(field, ""),
                cmd.replace(field, window("-", "008")), cmd.replace(field, field+",vary,0001v"),
                cmd.replace(field, field+" "+header(src)+update(ref(src), 7)+field)):
        result = host.query(bad)
        assert result["error"] == "BAD_SCOPE", result
    host.query("@read")
    assert "plan_id" not in host.query(cmd)
    host.query("@review")
    one = host.ready("readonly", cmd)
    original = host.page(0)
    assert "禁止写回" in host.preview["confirmation_text"] and "仅限力度" in host.preview["confirmation_text"]
    assert prior["note_snapshot"] != one["note_snapshot"]
    before = host.status()
    change = update(ref(one), 73)
    for parent, page, payload, code in (
            (1, prior, change, "STALE_CANDIDATE"),
            (1, original, change, "STALE_CANDIDATE"),
            (1, src["item"]["note_snapshot"], change, "STALE_CANDIDATE"),
            (1, "-", change, "STALE_CANDIDATE"),
            (2, one, change, "UNKNOWN_ROUND"),
            (1, one, change+field, "BAD_VALUES"),
            (1, one, change+",replace", "BAD_VALUES"),
            (1, one, "", "BAD_VALUES"),
            (1, one, update(ref(one), flags=32), "NOTE_FIELD_DENIED"),
            (1, one, update(ref(one), pitch=62), "NOTE_FIELD_DENIED"),
            (1, one, update(ref(one, 103, 3), 99), "NOTE_PROTECTED"),
            (1, one, update(ref(one, 101, 2), 52), "NOTE_OUTSIDE_WINDOW"),
            (1, one, update(ref(one, 104, 3), 52), "NOTE_OUTSIDE_WINDOW"),
            (1, "-", insert(), "NOTE_FIELD_DENIED"),
            (1, one, change+change, "DUPLICATE_NOTE")):
        error = host.query(host.proposal(2, parent, page, payload))
        assert error["error"] == code and error["proposal_only"], (error, code)
        assert host.status() == before and host.page(1) == one and not g.sets and not g.blocks
    assert host.query(host.proposal(3, 1, one, change))["error"] == "ROUND_SEQUENCE"
    assert host.query(host.proposal(2, 1, one, change))["state"] == "rendering"
    host.finish(2)
    # The host decision and the shared Lua planner independently block a write.
    denied = json.loads(audition.query(host.jobs[-1].replace("trial ", "choose ", 1)))
    assert denied["error"] == "BAD_SCOPE"
    assert host.choose(2)["state"] == "compared" and g.blocks == g.sets == 0
    assert g.physical() == packet(SOURCE)
    print("Scope downgrade, foreign identities, correction, field/keep/boundary and compare-only guards OK")


def replacement(host):
    src = seed()
    both = window(allow="180", keep=[ref(src, 103, 3)])
    start = command(src, "-", both+",replace")
    one = host.ready("replace", start)
    assert "删后换成新音" in host.preview["confirmation_text"]
    assert one["total"] == 5 and host.status()["changes"][0]["replace_within"]
    assert host.query(host.proposal(2, 1, "-", insert(105, 107)))["error"] == "NOTE_OUTSIDE_WINDOW"
    assert host.query(host.proposal(2, 1, "-", insert(103, 104, 67)))["state"] == "rendering"
    host.finish(2)
    two = host.page(2)
    assert two["notes"][3]["pitch"] == 67 and two["notes"][3]["channel"] == 4
    assert host.query(host.proposal(3, 2, two, update(ref(two, 103, 3), flags=32)))["error"] == "NOTE_PROTECTED"
    assert host.query(host.proposal(3, 2, two, update(ref(two), 42)))["error"] == "NOTE_FIELD_DENIED"
    # A continuation from the original must not silently perform the
    # replacement that formed the first branch.
    assert host.query(host.proposal(3, 0, "-", insert()))["state"] == "rendering"
    wanted = packet(SOURCE[:12]+[(104, 0, "933c4f"), (105, 0, "833c00")]+SOURCE[12:])
    host.finish(3, wanted)
    three = host.page(3)
    assert three["from_round"] == 0 and three["total"] == 7
    assert "replace_within" not in host.status()["changes"][0]
    assert host.choose(3)["state"] == "applied" and g.physical() == wanted
    src = seed()
    one = host.ready("same", command(src, update(ref(src), 85)))
    assert host.status()["skipped"] == [1] and host.page(0)["note_snapshot"] != one["note_snapshot"]
    assert host.choose(1)["state"] == "already_satisfied" and g.blocks == g.sets == 0
    one = host.ready("empty", command(src, "-", window(pair(500, 550), "080")+",replace"))
    assert all(not n["editable"] for n in one["notes"]) and host.status()["skipped"] == [1]
    assert host.query(host.proposal(2, 1, "-", insert(510, 521)))["state"] == "rendering"
    host.finish(2, packet(SOURCE[:-1]+[(510, 0, "933c4f"), (521, 0, "833c00"), SOURCE[-1]]))
    assert host.choose(0)["state"] == "compared" and not g.blocks and not g.sets
    print("Local clear, protected voices, from-original branch and no-op or empty first patch OK")

    # Reinserting the identical note can move its onset behind co-timed
    # controllers. Compare with a byte-identical rewrite without neighbours.
    note, off = (103, 0, "933c4f"), (104, 0, "833c00")
    for key, neighbours in (("ordered", SOURCE[3:7]), ("identical", [])):
        src = seed([note, *neighbours, off, SOURCE[-1]])
        host.ready(key, command(src, update(ref(src), 91)))
        zero = host.page(0)
        edits = update(ref(zero), flags=32) + insert(103, 104).replace("at,0001", "at,0002")
        assert host.query(host.proposal(2, 0, zero, edits))["state"] == "rendering"
        wanted = packet([*neighbours, note, off, SOURCE[-1]])
        host.finish(2, wanted)
        status = host.status()
        done = host.choose(2)
        assert g.physical() == wanted
        if neighbours:
            assert done["state"] == "applied" and done["writes_performed"] == g.blocks == g.sets == 1
            for row in (status["changes"][0], done["verified"][0]):
                assert row["notes_inserted"] == row["notes_removed"] == row["notes_updated"] == 0
                assert row["midi_bytes_changed"] and "原始 MIDI 字节已变化" in row["event_summary"]
        else:
            assert not status["changes"] and status["skipped"] == [1]
            assert done["state"] == "already_satisfied" and g.blocks == g.sets == 0
    print("Zero net address counts with reordered MIDI bytes and a byte-identical no-op distinguished OK")


def stale(host):
    src = seed()
    cmd = command(src, update(ref(src), 91))
    for key, signal, expected in (("expiry", "@expire", "PLAN_EXPIRED"),
                                  ("disconnect", "@lost", "CLIENT_DISCONNECTED"),
                                  ("recording", "@record", "RECORDING"),
                                  ("cancel", "@decline", "USER_STOPPED"),
                                  ("late", "@late", "CLIENT_DISCONNECTED")):
        host.ready(key, cmd)
        host.query(signal)
        assert host.page(1)["error"] == "ROUND_UNAVAILABLE"
        host.query("@back")
        assert host.status()["error"] == expected and host.choose(1) == host.status()
        assert g.blocks == g.sets == 0
    host.ready("drift", cmd)
    edited = SOURCE.copy()
    edited[7] = (103, 3, "933c04")
    seed(edited)
    assert host.page(1)["error"] == "SOURCE_CHANGED"
    assert host.choose(1)["state"] == "rejected" and g.physical() == packet(edited)
    seed()
    one = host.ready("before_render", cmd)
    assert host.query(host.proposal(2, 1, one, update(ref(one), 37)))["state"] == "rendering"
    g.takeGuid = "other"
    host.query("@tick")
    assert host.status()["error"] == "SOURCE_CHANGED" and "notes" not in host.page(2)
    seed()
    host.ready("before_choice", cmd)
    g.version = "new"
    assert host.choose(1)["error"] == "ITEM_CHANGED" and g.blocks == g.sets == 0
    timed = window(pair(500+102*500/PPQ, 500+106*500/PPQ, True))
    for key, bounds in (("during_page", window()), ("during_window", timed)):
        seed()
        host.ready(key, command(src, update(ref(src), 91), bounds))
        lua.execute("""
          local r=reaper
          local time=r.MIDI_GetProjTimeFromPPQPos
          function r.MIDI_GetProjTimeFromPPQPos(...)
            takeGuid="other"
            r.MIDI_GetProjTimeFromPPQPos=time
            return time(...)
          end
        """)
        assert host.page(1)["error"] == "SOURCE_CHANGED" and g.blocks == g.sets == 0
    print("Expiry, cancellation, client loss mid-page, source drift at delivery, projection and choice OK")


def identity(host):
    # Two additional overlapping notes cannot be addressed. Their ambiguous
    # pairing must not depend on page limits or disable the other channels.
    events = sorted(SOURCE+[(100, 0, "943c40"), (101, 0, "943c50"),
                            (104, 0, "843c21"), (105, 0, "843c22")], key=lambda row: row[0])
    src = seed(events)
    one = host.ready("overlap", command(src, update(ref(src), 71)))
    seen = 0
    for i, row in enumerate(one["notes"]):
        assert host.page(1, i, 1)["notes"] == [row]
        if row["channel"] == 5:
            assert row["ambiguous"] and not row["editable"] and "end_ppq" not in row and "note_ref" not in row
            seen += 1
    assert seen == 2 and ref(one)
    assert host.choose(0)["state"] == "compared"
    # Real arrange-selection stamp in the live Action. The independent
    # renderer has no arrange UI, but still proves the exact same source.
    seed()
    lua.execute("""
      selected=true
      function reaper.CountSelectedMediaItems() return selected and 1 or 0 end
      function reaper.GetSelectedMediaItem() return it end
      function reaper.IsMediaItemSelected(t) return selected and t==it end
    """)
    args = dict(project_ref=project, view="notes", selected_items=True, note_refs=True)
    src, = server.invoke(Memory(), "marine_timeline_get", args)["results"]
    assert src["item"]["note_snapshot"].startswith("s")
    one = host.ready("selection", command(src, update(ref(src), 70)))
    assert host.query(host.proposal(2, 1, one, update(ref(one), 72)))["state"] == "rendering"
    host.finish(2)
    g.selected = False
    assert host.choose(2)["error"] == "STALE_ITEM_SELECTION" and g.blocks == g.sets == 0
    src = seed()
    for vm in (lua, host.vm):
        vm.execute("""
          local r=reaper
          cue={B_ISREGION=1,I_NUMBER=9,D_STARTPOS=.5+102/7680,D_ENDPOS=.5+106/7680,
               B_HIDDEN=0,B_VISIBLE=1,B_UISEL=1,P_NAME="Notes",GUID=string.rep("A",32)}
          function r.CountProjectMarkers() return 1 end
          function r.GetRegionOrMarker(_,i) return i==0 and cue end
          function r.GetRegionOrMarkerInfo_Value(_,x,k) return x[k] end
          function r.GetSetRegionOrMarkerInfo_String(_,x,k,s,w) assert(not w);return true,x[k] end
        """)
    args = dict(project_ref=project, view="markers", selected_only=True)
    region, = server.invoke(Memory(), "marine_timeline_get", args)["markers"]
    one = host.ready("region", command(src, update(ref(src), 70), window(region["region_ref"])))
    assert host.query(host.proposal(2, 1, one, update(ref(one), 72)))["state"] == "rendering"
    host.finish(2)
    g.cue.D_ENDPOS += .05
    assert host.page(1)["error"] == "SOURCE_CHANGED" and g.blocks == g.sets == 0
    print("Ambiguous neighbours across pages, selection authority and frozen region checked OK")


def recovery(host):
    src = seed()
    cmd = command(src, update(ref(src), 91))
    one = host.ready("compensate", cmd)
    assert host.query(host.proposal(2, 1, one, update(ref(one), 11)))["state"] == "rendering"
    host.finish(2)
    lua.execute("""
      local r=reaper
      local update=r.UpdateItemInProject
      function r.UpdateItemInProject()
        r.UpdateItemInProject=update
        error("model failure")
      end
    """)
    failed = host.choose(2)
    assert failed["state"] == "rolled_back" and failed["restored_steps"] == [1], failed
    assert g.physical() == packet(SOURCE) and g.sets == 2 and g.blocks == 1
    assert host.choose(1) == failed and g.sets == 2
    seed()
    host.ready("takeover", cmd)
    lua.execute("""
      local r=reaper
      local close=r.Undo_EndBlock2
      function r.Undo_EndBlock2(...)
        close(...)
        r.Undo_EndBlock2=close
        it.raw=it.raw:gsub("\\x93\\x3c%[","\\x93\\x3c\\x16")
      end
    """)
    failed = host.choose(1)
    assert failed["state"] == "partial" and failed["remaining_steps"] == [1], failed
    wanted = SOURCE.copy()
    wanted[7] = (103, 3, "933c16")
    assert g.physical() == packet(wanted) and g.sets == g.blocks == 1
    print("A refused final selection restores the original. A post-undo takeover remains intact OK")


def limits(host):
    src = seed()
    page = host.ready("depth", command(src, update(ref(src), 91), rounds=20))
    for n in range(2, 21):
        req = host.proposal(n, n-1, page, update(ref(page), 20+n))
        assert host.query(req)["state"] == "rendering"
        host.finish(n)
        page = host.page(n)
        assert page["notes"][2]["velocity"] == 20+n and page["from_round"] == n-1
    assert host.choose(0)["state"] == "compared" and g.blocks == g.sets == 0
    count = 3600
    many = [e for n in range(count) for e in ((2*n, 0, "903c4c"), (2*n+1, 0, "803c2a"))]
    src = seed(many+[SOURCE[-1]])
    def payload(v):
        return "".join(update(f"{2*i:08x}003c", v) for i in range(count))
    page = host.ready("large", command(src, payload(45), window(pair(0, 2*count))))
    assert page["next_offset"] == 128 and page["total"] == count
    assert host.query(host.proposal(2, 1, page, payload(77)))["state"] == "rendering"
    host.finish(2)
    page = host.page(2, count-1, 1)
    assert page["notes"][0]["velocity"] == 77 and "next_offset" not in page
    before = host.status()
    assert len(json.dumps(before).encode()) < 8192
    refused = host.query(host.proposal(3, 2, page, payload(94)))
    assert refused["error"] == "ROUND_HISTORY_TOO_LARGE" and host.status() == before
    assert host.query(host.proposal(3, 2, page, update(page["notes"][0]["note_ref"], 89)))["state"] == "rendering"
    host.finish(3)
    assert host.page(3, count-1, 1)["notes"][0]["velocity"] == 89
    assert host.choose(0)["state"] == "compared" and g.blocks == g.sets == 0
    print("20-deep path, 3600-note pagination, compact status and recoverable history overflow OK")


def public_variants(host):
    """Model-facing proposals reuse the approved window, with no timeline write in between."""
    from check_mcp_phrase import APPLY, PREVIEW, STATUS, W, operation, refuse, request

    page = seed()
    op = dict(operation(page, dict(note_ref=ref(page), velocity=90)),
              within=dict(W, keep_note_refs=[ref(page, 103, 3)]))
    scope = dict(note_variants=True, render=dict(start_ms=0, duration_ms=4000, position="master"))
    req = dict(project_ref=project, operations=[op], scope=scope)
    refuse(PREVIEW, dict(req, scope=dict(scope, max_rounds=1)))
    for bad in ([operation(page, dict(note_ref=ref(page), velocity=91))], [op, op],
                [dict(op, edits=[dict(note_ref=ref(page), velocity_range=[81,92])])]):
        err = request(host, PREVIEW, dict(req, operations=bad))
        assert err["state"] == "rejected" and err["writes_performed"] == 0 and err["path"]
    host.query("@auto")
    plan = request(host, PREVIEW, req)
    assert plan["scope"]["delivery"] == "compare_only" and plan["scope"]["max_rounds"] == 3, plan
    lookup = dict(idempotency_key="phrases")
    link = dict(lookup, plan_id=plan["plan_id"])

    def status(**kw):
        return request(host, STATUS, dict(lookup, **kw))

    def propose(parent, edit, n=2):
        return request(host, APPLY, dict(link, proposal=dict(round=n, from_round=parent, edits=[edit])))

    host.original, host.key = g.physical(), lookup["idempotency_key"]
    assert request(host, APPLY, link)["state"] == "rendering"
    host.finish(0)
    host.finish(1)
    assert status()["state"] == "candidate" and "from_round" in status()["next_step"]
    zero = status(candidate=dict(round=0))
    one = status(candidate=dict(round=1))
    assert one == host.page(1) and zero == host.page(0), (one, zero)
    ambiguous = {k: v for k, v in one["notes"][0].items()
                 if k not in ("note_ref", "end_ppq", "project_end_ms", "within", "kept", "fully_in_item")}
    ambiguous.update(ambiguous=True, editable=False)
    fake = dict(one, notes=[ambiguous, *one["notes"][1:]])
    with patch.object(host, "query", return_value=fake):
        assert status(candidate=dict(round=1)) == fake
        for unexpected in ("selected_round", "listen_cue", "local_trials"):
            fake[unexpected] = 1
            assert status(candidate=dict(round=1))["error"] == "INVALID_RESPONSE"
            del fake[unexpected]
        fake["error"] = "ROUND_UNAVAILABLE"
        assert status(candidate=dict(round=1)) == {"error": "INVALID_RESPONSE"}
        del fake["error"]
        ambiguous["end_ppq"] = -1
        assert status(candidate=dict(round=1))["error"] == "INVALID_RESPONSE"
    hidden = [dict(n, fully_in_item=False) if n["editable"] else n for n in one["notes"]]
    assert hidden != one["notes"]
    with patch.object(host, "query", return_value=dict(one, notes=hidden)):
        assert status(candidate=dict(round=1))["error"] == "INVALID_RESPONSE"
    assert status(candidate=dict(round=1, offset=2, limit=2))["next_offset"] == 4
    refuse(STATUS, dict(lookup, wait_ms=1, candidate=dict(round=1)))
    refuse(APPLY, dict(link, proposal=dict(round=2, from_round=1, values=[0])))
    refuse(APPLY, dict(link, proposal=dict(round=2, from_round=1,
                                           edits=[dict(note_ref=ref(one), velocity_range=[30,40])])))
    denied = propose(1, dict(note_ref=ref(one, 103, 3), remove=True))
    assert denied["error"] == "NOTE_PROTECTED" and denied["proposal_only"] and denied["next_round"] == 2, denied
    assert "unprotected" in denied["next_step"] and "Round 2" in denied["next_step"]
    wrong_parent = propose(0, dict(note_ref=ref(one), pitch=61))
    assert wrong_parent["error"] == "STALE_CANDIDATE" and "candidate={round}" in wrong_parent["next_step"]
    assert propose(1, dict(note_refs=[ref(one),ref(zero)], velocity=60))["error"] == "STALE_CANDIDATE"
    assert propose(1, dict(note_ref=ref(one), remove=True))["state"] == "rendering"
    host.finish(2)
    child = status(candidate=dict(round=2, offset=6))
    assert child["total"] == 5 and child["offset"] == 6 and not child["notes"] and "next_offset" not in child
    edit = dict(insert=True, channel=4, start_ppq=104, end_ppq=105, pitch=60, velocity=49)
    assert propose(1, edit, 3)["state"] == "rendering"
    host.finish(3)
    sibling = status(candidate=dict(round=3))
    assert sibling["total"] == 7 and sibling["from_round"] == 1
    assert status(candidate=dict(round=1)) == one
    assert request(host, APPLY, dict(link, select_round=2))["state"] == "compared"
    assert not g.blocks and not g.sets and g.physical() == host.original
    print("Public variant contract, default comparison, older parent, denied patch and shorter last page OK")


def run():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        for source in ("review_win.inc", "replay_win.inc", "listen_cue_win.inc"):
            shutil.copyfile(base.ROOT/"src/mcp"/source, path/source)
        for source in ("review_ui_win.inc", "render_win.inc"):
            (path/source).touch()
        (path/"driver.cpp").write_text(DRIVER, "utf8")
        subprocess.run(["g++", "-save-temps=obj", "-std=c++17", "-static", "driver.cpp", "-o", "probe.exe"],
                       cwd=path, check=True)
        with subprocess.Popen([str(path/"probe.exe")], cwd=path, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, encoding="utf8") as child:
            host = Review(child)
            try:
                prior = branches(host)
                permissions(host, prior)
                replacement(host)
                stale(host)
                identity(host)
                recovery(host)
                limits(host)
                public_variants(host)
            finally:
                child.stdin.close()
                assert child.wait(timeout=5) == 0


if __name__ == "__main__":
    assert __debug__
    run()
