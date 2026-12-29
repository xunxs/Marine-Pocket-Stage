"""Run the assembled host and disposable planner against independent fresh MIDI takes."""
import json
import re

from check_mcp_midi_timing import (g, insert, lua, ms, plan, preview, project, query,
                                   rename, server, setup_copy, setup_new_sources, stream, tick, track)


def fixture():
    setup_new_sources()
    lua.execute(r"""
    local r=reaper
    local tr=r.GetTrack()
    local make,read,chunk=r.CreateNewMIDIItemInProj,r.GetSetMediaItemTakeInfo_String,r.GetItemStateChunk
    local undo,finish=r.Undo_BeginBlock2,r.Undo_EndBlock2
    local current,other=r.EnumProjects,{}
    local write,time=r.MIDI_SetAllEvts,r.MIDI_GetProjTimeFromPPQPos
    function reset(ppq)
      empty(ppq)
      override,recording=nil,nil
      lane,peer,first,switched,fader=nil,nil,nil,nil,1
      items,grid,copy_muted={},ppq,false
      tr.name="Keys"
    end
    function r.EnumProjects(...)
      if switched then return other,"" end
      return current(...)
    end
    function r.get_config_var_string(k)
      assert(k=="miditicksperbeat")
      if fault=="unsupported" then return false,"" end
      if fault=="exception" then error("unknown setting") end
      return true,tostring(fault=="late_grid" and blocks>0 and 480 or grid)
    end
    function r.CreateNewMIDIItemInProj(...)
      it=nil
      local x=make(...)
      items[#items+1]=x
      x.GUID=string.format("%032x",#items)
      if fault=="gain" then x.D_VOL=.25 end
      if fault=="pitch" then x.D_PITCH=7 end
      if fault=="fade" then x.D_FADEINLEN=.01 end
      if lane then x.I_FIXEDLANE,x.C_LANEPLAYS=lane,1-lane end
      if fault=="switch" then switched=true;first=physical() end
      return x
    end
    function r.MIDI_GetProjTimeFromPPQPos(t,p)
      if not first and (fault=="C_LOCK" or fault=="P_NAME" or fault=="B_MUTE") then
        t[fault]=fault=="P_NAME" and "USER" or 1
        first=physical()
      end
      return time(t,p)
    end
    function r.Undo_BeginBlock2()
      undo()
      if fault=="occupied" then items[1]={D_POSITION=1,D_LENGTH=1} end
    end
    function late()
      assert(write(it,(it.raw:gsub("\x93\x3c\x46","\x93\x3c\x17"))))
    end
    function r.Undo_EndBlock2(...)
      finish(...)
      if fault=="late" and it then late() end
      if fault=="late_gain" then fader=.625 end
    end
    function r.GetSetMediaItemTakeInfo_String(t,k,v,set)
      if k=="GUID" then return true,"take"..t.GUID end
      return read(t,k,v,set)
    end
    function r.GetItemStateChunk(t)
      if t==peer then t=peer.source end
      local ok,s=chunk(t)
      return ok,(s:gsub("{ABC}","{"..t.GUID.."}"))
    end
    function r.CountTrackMediaItems() return #items end
    function r.GetTrackMediaItem(_,i) return items[i+1] end
    -- A peer on a different track never changes the destination's item count.
    function r.CountMediaItems() return #items+(peer and 1 or 0) end
    function r.GetMediaItem(_,i) return i==#items and peer or items[i+1] end
    function r.ValidatePtr2(_,t)
      if t==tr then return true end
      for _,item in ipairs(items) do if item==t then return true end end
      return false
    end
    function r.DeleteTrackMediaItem(t,item)
      assert(t==tr and item==items[#items])
      table.remove(items)
      it=items[#items]
      return true
    end
    function r.MIDI_SetAllEvts(t,s)
      local ok=write(t,s)
      if fault=="pool" and not peer then peer,first={source=t},physical() end
      return ok
    end
    function r.MIDI_DisableSort(t)
      if fault=="pool_sort" then peer,first={source=t},physical() end
    end
    function r.MIDI_Sort() end
    function r.GetTrackEnvelopeByChunkName() end
    local info=r.GetMediaTrackInfo_Value
    function r.GetMediaTrackInfo_Value(t,k)
      if lane and (k=="I_FREEMODE" or k=="I_NUMFIXEDLANES") then return 2 end
      return k=="I_NCHAN" and 2 or info(t,k)
    end
    """)
    worker = setup_copy()
    lua.execute(r"""
    local r=reaper
    local get,tr=r.GetMediaTrackInfo_Value,r.GetTrack()
    function r.GetMediaTrackInfo_Value(t,k)
      if t==tr and k=="D_VOL" then return fader end
      return get(t,k)
    end
    function r.SetMediaTrackInfo_Value(t,k,v)
      assert(t==tr and k=="D_VOL")
      fader=v
      return true
    end
    """)
    return worker


scope = dict(delivery="apply_selected", duration_seconds=120, max_rounds=3,
             render=dict(position="master", start_ms=0, duration_ms=4000, recipient="mcp_client"))
clip = insert(ms(), tick(0, 120), ms(1375, 62.5, channel=16, velocity=72),
              start_ms=500, duration_ms=4500,
              cc=[dict(tick=0, channel=2, controller=11, value=64)], transpose_semitones=1,
              pitch_bend=[dict(tick=0, channel=2, value14=8193, shape="hold")])
clip["name"] = "铜管 2"


def frozen(*ops, options=scope, values="-"):
    cmd, proof, data = plan(*ops, options=options)
    assert proof.endswith("_ppq"+str(g.grid))
    if values == "-":
        assert data["scope"]["fixed_candidate"] and data["scope"]["max_rounds"] == 1
    assert "_ppq" not in json.dumps(data) and clip["name"] in data["confirmation_text"]
    public = query(f"trial {proof} {values} {cmd}")
    head, candidate = public.split("\n", 1)
    assert re.fullmatch("@midi [a-f0-9]{16}", head)
    assert json.loads(candidate)["state"] == "candidate"
    assert g.creates == g.blocks == g.sets == 0
    return f"{proof}_midi{head[6:]} {values} {cmd}"


def worker_request(worker, body):
    side = lua.table(controls=lua.table())
    result = worker(project[2:]+" 0 trial "+body, side)
    assert result.state == "applied", result.error
    assert re.fullmatch("[a-f0-9]{32}"*g.creates, side.takes)
    proof, rest = body.split(" ", 1)
    return proof+"_takes"+side.takes+" "+rest


def reject(command, code):
    result = json.loads(query(command))
    assert result["state"] == "rejected" and result["error"] == code, result
    assert result["writes_performed"] == g.creates == g.sets == g.blocks == 0


def run():
    worker = fixture()
    for value, fault in ((960, "exception"), (960, "unsupported"), (0, None), (0.5, None), (2**31, None)):
        g.reset(value)
        g.fault = fault
        assert "midi.audition_insert" not in json.loads(query("project read pcm context"))["features"]
        reject(preview([clip], scope)["command"], "MIDI_UNAVAILABLE")
    g.reset(960)
    assert "midi.audition_insert" in json.loads(query("project read pcm context"))["features"]
    baseline = frozen(clip, options=dict(scope, delivery="compare_only"))
    proof, body = baseline.split("_midi")
    assert worker(project[2:]+f" 0 begin {proof} "+body.split(" ", 2)[2], lua.table()).state == "authorized"
    assert g.creates == 0
    compared = worker_request(worker, baseline)
    g.reset(960)
    reject("choose "+compared, "BAD_SCOPE")
    for ppq in (480, 960, 3840):
        g.reset(ppq)
        body = frozen(clip)
        reject("choose "+body, "PLAN_CHANGED")
        g.copy_muted = True
        assert worker(project[2:]+" 0 trial "+body, lua.table()).error == "PLAN_CHANGED"
        assert not g.creates
        g.copy_muted = False
        selected = worker_request(worker, body)
        expected = stream((0, 0, "b10b40"), (0, 0, "e10140"), (0, 0, "933c46"),
                          (ppq//8, 0, "833c00"), (ppq*11//4, 0, "933c46"), (ppq*11//4, 0, "9f3c48"),
                          (ppq*23//8, 0, "8f3c00"), (ppq*25//8, 0, "833c00"), (6*ppq, 0, "b07b00"))
        assert g.physical() == expected
        g.reset(ppq)
        assert json.loads(query("trial "+selected))["state"] == "candidate" and not g.creates
        raw = query("choose "+selected)
        assert "_takes" not in raw and f"_ppq{ppq}" not in raw and "_midi"+body.split("_midi")[1][:16] not in raw
        result = json.loads(raw)
        assert result["state"] == "applied" and result["writes_performed"] == g.blocks == g.creates == 1
        assert g.physical() == expected and g.it.P_NAME == clip["name"] and g.it.B_LOOPSRC == 0
        row, = result["verified"]
        assert row["bends_inserted"] == row["cc_changes"] == row["transpose_semitones"] == 1
    print("Compare-only, three source grids, variable tempo, mixed units, CC/bend order and selected bytes OK")

    g.reset(960)
    body = frozen(clip)
    selected = worker_request(worker, body)
    for old, new in (("2001,", "2002,"), ("00000000010b40", "00000000010b3f"),
                     ("3c4684", "3c4784"), (",cc,1,", ",cc,0,"), ("_takes", "_takes0")):
        bad = selected.replace(old, new)
        assert bad != selected
        g.reset(960)
        reject("choose "+bad, "PLAN_CHANGED")
    g.grid = 480
    reject("choose "+selected, "PLAN_CHANGED")
    g.reset(960)
    g.remap = True
    reject("choose "+selected, "PLAN_CHANGED")
    for fault, error in (("occupied", "ITEM_OVERLAP"), ("late_grid", "MIDI_AUDITION_CHANGED")):
        g.reset(960)
        g.fault = fault
        result = json.loads(query("choose "+selected))
        assert result["error"] == error and result["state"] == "rejected" and g.creates == g.sets == 0, result
    for block, sets in ((0, 0), (1, 1)):
        g.reset(960)
        i = selected.index("_takes")+6+block*16
        result = json.loads(query("choose "+selected[:i]+"0"*16+selected[i+16:]))
        assert result["error"] == "MIDI_AUDITION_CHANGED" and result["state"] == "rolled_back", result
        assert not len(g["items"]) and g.sets == sets
    for fault, key, expected in (("gain", "D_VOL", .25), ("pitch", "D_PITCH", 7), ("fade", "D_FADEINLEN", .01)):
        g.reset(960)
        g.fault = fault
        result = json.loads(query("choose "+selected))
        assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        assert g.it[key] == expected and g.it.P_NAME == "" and not g.sets
    g.reset(960)
    g.fault = "fade"
    same_defaults = worker_request(worker, body)
    g.reset(960)
    g.fault = "fade"
    assert json.loads(query("choose "+same_defaults))["state"] == "applied" and g.it.D_FADEINLEN == .01
    print("Bad proof, changed notes, bend, CC, pitch, grid, occupied slot, rollback and non-neutral takeover OK")

    for fault in ("switch", "C_LOCK", "P_NAME", "B_MUTE"):
        g.reset(960)
        g.fault = fault
        result = json.loads(query("choose "+selected))
        assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        assert g.sets == 0 and g.first == g.physical() and not g.it.D_PITCH
        assert g.it.P_NAME == ("USER" if fault == "P_NAME" else "")
    plain = dict(clip)
    del plain["transpose_semitones"], plain["pitch_bend"]
    g.reset(960)
    with_cc = worker_request(worker, frozen(plain))
    for fault in ("pool", "pool_sort"):
        g.reset(960)
        g.fault = fault
        result = json.loads(query("choose "+with_cc))
        assert result["state"] == "partial" and result["remaining_steps"] == [1], result
        assert result["error"] == "SHARED_MIDI_SOURCE" and g.sets == 1 and g.first == g.physical()
    g.reset(960)
    g.lane = 0
    on_lane = worker_request(worker, frozen(plain))
    for lane in (0, 1):
        g.reset(960)
        g.lane = lane
        result = json.loads(query("choose "+on_lane))
        if lane:
            assert result["error"] == "MIDI_AUDITION_CHANGED" and result["state"] == "rolled_back", result
            assert not len(g["items"])
        else:
            assert result["state"] == "applied", result
    print("Project switch, edits during timing, pooled peer before CC and fixed-lane playback drift OK")

    for fault in ("late", None):
        g.reset(960)
        g.fault = fault
        side = lua.table(controls=lua.table())
        check = worker(project[2:]+" 0 trial "+body, side)
        if fault:
            assert check.state == "partial" and side.takes is None
        else:
            assert check.state == "applied" and side.verifyTakes is not None
            side.verifyTakes()
            g.late()
            assert not g.pcall(side.verifyTakes)[0]
    g.reset(960)
    g.fault = "late"
    result = json.loads(query("choose "+selected))
    assert result["error"] == "MIDI_AUDITION_CHANGED"
    assert result["state"] == "partial" and result["remaining_steps"] == [1] and "933c17" in g.physical(), result
    print("Changes at undo close and before rendering invalidate the candidate, preserving later edits OK")

    second = insert(tick(120, 240), start_tick=0, length_ticks=960,
                    cc=[dict(tick=0, channel=4, controller=10, value=64)])
    g.reset(480)
    opts = dict(scope, render=dict(position="post_fx", track_ref=track, start_ms=100, duration_ms=2000, pre_roll_ms=100))
    selected = worker_request(worker, frozen(clip, second, options=opts))
    g.reset(480)
    result = json.loads(query("choose "+selected))
    assert result["state"] == "applied" and result["writes_performed"] == g.creates == 2 and g.blocks == 1, result
    assert [r["name"] for r in result["verified"]] == [clip["name"], second["name"]]
    g.reset(960)
    both = worker_request(worker, frozen(clip, rename))
    for fault, state in (("rename", "rolled_back"), ("takeover", "partial"), ("armed", "partial"),
                         ("global", "partial"), ("record", "partial")):
        g.reset(960)
        g.fault = fault
        result = json.loads(query("choose "+both))
        assert result["state"] == state, result
        if fault == "rename":
            assert result["restored_steps"] == [2, 1] and not len(g["items"])
        else:
            assert 1 in result["remaining_steps"] and len(g["items"]) == 1
            if fault == "takeover":
                assert g.handed == g.physical()
    g.reset(960)
    gain = dict(op="track.set_gain", track_ref=track, delta_db_range=[-2, 0])
    mixed = frozen(clip, gain, values=server.packed([0]))
    selected = worker_request(worker, mixed)
    g.reset(960)
    proof, value, ops = selected.split(" ", 2)
    assert value == server.packed([0])
    reject(f"choose {proof} {server.packed([-1])} {ops}", "PLAN_CHANGED")
    assert json.loads(query("choose "+selected))["state"] == "applied"
    for db in (0, -1.25):
        g.reset(960)
        mixed = frozen(clip, gain, values=server.packed([db]))
        g.fault = "late_gain"
        side = lua.table(controls=lua.table())
        changed = worker(project[2:]+" 0 trial "+mixed, side)
        assert changed.state == "partial" and side.takes is None and g.fader == .625
        g.reset(960)
        selected = worker_request(worker, mixed)
        g.reset(960)
        g.fault = "late_gain"
        result = json.loads(query("choose "+selected))
        assert result["state"] == "partial" and g.fader == .625, result
        assert result["remaining_steps"] == ([2, 1] if db else [1]), result
    g.reset(960)
    cmd = preview([clip], scope)["command"]
    reject(cmd+" x,"+track+",ReaEQ", "UNSUPPORTED_RENDER_OPERATION")
    reject(cmd+" w,"+track+",0,61", "UNSUPPORTED_RENDER_OPERATION")
    reject(cmd+" "+cmd[cmd.index("M,"):], "ITEM_OVERLAP")
    print("Two clips, post-FX pre-roll, subsequent failure, user handover, automation and mixed slot binding OK")


if __name__ == "__main__":
    run()
