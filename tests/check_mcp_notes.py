"""End-to-end note edits, private profile only. Requires the shared QA lock."""
import argparse
import asyncio
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
from unittest.mock import patch

import win32process
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from check_mcp import host, Bridge, ROOT, check_bound_tools
from check_mcp_writes import reviewed_client, decide, review
from build_lab import make_audio


def encode(rows):
    prior = 0
    data = bytearray()
    for ppq, flags, msg in rows:
        data.extend(struct.pack("<iBI", ppq-prior, flags, len(msg)))
        data.extend(msg)
        prior = ppq
    return bytes(data)


def decode(raw):
    ppq = offset = 0
    rows = []
    while offset < len(raw):
        delta, flags, n = struct.unpack_from("<iBI", raw, offset)
        ppq += delta
        offset += 9
        rows.append((ppq, flags, raw[offset:offset+n]))
        offset += n
    assert offset == len(raw)
    return rows


def row(ppq, flags, value):
    return (ppq, flags, bytes.fromhex(value))


def printable(rows):
    return " ".join(f"{ppq}/{flags:02x}/{msg.hex()}" for ppq, flags, msg in rows)


def size(obj):
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf8"))


END = row(1920, 0, "b0 7b 00")
PEER = [row(0, 3, "9f 46 53"), row(137, 3, "8f 46 2b"), END]
A, A_OFF = row(0, 1, "90 3d 50"), row(120, 1, "80 3d 07")
B, B_OFF = row(240, 2, "91 31 3c"), row(360, 2, "81 31 21")
A70, B70 = row(0, 1, "90 3d 46"), row(240, 2, "91 31 46")
CURVE = b"\xff\x0fCCBZ " + struct.pack("<Bf", 0, .25)
UNSORTED = [row(37, 0x50, "b0 0b 29"), (37, 0, CURVE), row(37, 0x50, "e0 24 40"),
         (37, 0, CURVE), row(37, 0, "e1 24 40"), (37, 0, b"\xff\x01E1"), row(37, 0, "f0 7d 01 02 f7")]
EXTRA = [*UNSORTED[-2:], *UNSORTED[:-2]]
PAIR = [A, *EXTRA, A_OFF, B, B_OFF, END]
LEGACY = [row(0, 0, "90 3d 46"), *EXTRA, row(120, 0, "80 3d 00"),
          row(240, 0, "90 31 3c"), row(360, 0, "80 31 00"), END]
CC = dict(tick=37, controller=11, value=42)
OLD = [dict(tick=0, duration=120, pitch=61, velocity=70), dict(tick=240, duration=120, pitch=49, velocity=60)]
FROZEN = """
local native=r
local r=setmetatable({},{__index=native})
function r.GetItemStateChunk(it,src,undo)
  local ok,chunk=native.GetItemStateChunk(it,src,undo)
  if ok and chunk:find("<SOURCE MIDIPOOL") and it==native.GetTrackMediaItem(native.GetTrack(0,5),0) then
    local f=assert(io.open(native.GetResourcePath().."/target.chunk","rb"))
    local text=f:read("a")
    f:close()
    return true,text
  end
  return ok,chunk
end
"""
HIGH = [event for i in range(127) for event in (row(i*4, 0, "90 30 50"), row(i*4+1, 0, "80 30 00"))]
HIGH += [row(510, 0, "90 3d 50"), row(511, 0, "80 3d 0a"), row(512, 1, "90 3d 50"),
         row(513, 1, "80 3d 07"), row(7680, 0, "b0 7b 00")]


class Fixture:
    def __init__(self, profile, qa, proc, dll):
        self.profile, self.qa, self.proc = profile, qa, proc
        assert profile.parents[1] == ROOT / "build" and profile.parent.name.startswith("MCP-qa-")
        assert (profile / "UserPlugins" / dll.name).read_bytes() == dll.read_bytes()
        assert proc.args[1:] == ["-newinst", "-nosplash", "-cfgfile", profile/"reaper.ini", profile.parent/"lab.rpp"]
        self.paths()

    def paths(self):
        check_owner()
        p, ini, rpp, hwnd = self.qa("notes paths").split("|")
        assert Path(p).samefile(self.profile) and Path(ini).samefile(self.profile/"reaper.ini")
        assert Path(rpp).samefile(self.profile.parent/"lab.rpp") and self.proc.poll() is None
        assert win32process.GetWindowThreadProcessId(int(re.search("[0-9a-fA-F]+$", hwnd)[0], 16))[1] == self.proc.pid

    def bound(self, readonly):
        self.paths()
        bridge = Bridge(self.profile)
        assert int(bridge.file.read_text("ascii").split()[0]) == self.proc.pid
        info = bridge.query("project")
        assert info["name"] == "lab.rpp" and info["saved"] and info["read_only"] == readonly
        print("Bound", self.proc.pid, info["reaper_version"], "readonly", readonly, self.profile/"reaper.ini",
              self.profile.parent/"lab.rpp")
        return info

    def inspect(self, created=False, pitch_expected=2):
        command = "notes facts3" if created else "notes facts"
        n, pitch, length, volume, undo, redo, item, take, details = self.qa(command).split("|")
        raw = (self.profile/"notes.output").read_bytes()
        peer = (self.profile/"peer.output").read_bytes()
        assert peer == encode(PEER), printable(decode(peer))
        assert float(pitch) == pitch_expected and abs(float(length) - self.length) < 1e-8
        return raw, int(n), float(volume), undo, redo, item, take, details

    def expect(self, rows, ident=None, pitch=2):
        facts = self.inspect(pitch_expected=pitch)
        if facts[0] != encode(rows):
            for i, (expected, got) in enumerate(zip(rows, decode(facts[0]))):
                if expected != got:
                    raise AssertionError((i, expected, got, len(rows), len(decode(facts[0]))))
            raise AssertionError((len(rows), len(decode(facts[0]))))
        if ident:
            assert facts[5:7] == ident[5:7]
        return facts

    def seed(self, rows=PAIR, ppq=960):
        self.paths()
        self.length = rows[-1][0] / ppq / 2
        (self.profile/"notes.input").write_bytes(encode(rows))
        assert self.qa(f"notes seed {ppq} {rows[-1][0]}") == "ok"
        facts = self.expect(rows)
        assert facts[2:4] == (.625, "Notes manual")
        return facts

    def external(self, rows):
        (self.profile/"notes.input").write_bytes(encode(rows))
        self.qa("notes external")
        return self.expect(rows)

    @contextmanager
    def fault(self, code, marker="verified[i]=mutate(step)"):
        self.paths()
        action = self.profile/"Scripts/MarineMCP/Read.lua"
        body = action.read_bytes()
        assert body.count(marker.encode()) == 1
        try:
            action.write_bytes(body.replace(marker.encode(), (marker+"\n"+code).encode()))
            yield
        finally:
            action.write_bytes(body)

    def native(self):
        raw = [A, *UNSORTED, A_OFF, B, B_OFF, END]
        for midi in (False, True):
            before = self.seed(raw)
            print("native initial", printable(raw))
            if midi:
                self.external([A70, *raw[1:]])
                print("native change", printable(decode(self.inspect()[0])))
            self.qa("notes undo")
            undone = self.inspect()
            print("native undo", undone[2:5], printable(decode(undone[0])))
            self.qa("notes redo")
            redone = self.inspect()
            print("native redo", redone[2:5], printable(decode(redone[0])))
            assert undone[5:7] == redone[5:7] == before[5:7]
            if midi:
                assert undone[0] == encode(PAIR) and redone[0] == encode([A70, *PAIR[1:]])
            else:
                assert undone[2] == 1 and redone[2] == .625
                assert undone[0] == redone[0] and undone[0] in (encode(raw), encode(PAIR))
        self.seed()
        self.external([A70, *PAIR[1:]])
        self.qa("notes undo")
        self.expect(PAIR)
        self.qa("notes redo")
        self.expect([A70, *PAIR[1:]])
        print("native stable on host-normalized order")

    def history(self, before, after):
        for command, wanted in [("undo", before), ("undo", before), ("redo", before), ("redo", after)]:
            self.qa("notes " + command)
            current = self.inspect()
            assert current[:2] == wanted[:2] and current[5:] == wanted[5:], (
                command, current[1:], wanted[1:], printable(decode(current[0])[:20]), printable(decode(wanted[0])[:20]))
            if command == "undo" and current[3] == "Notes fixture":
                assert current[2] == 1
            else:
                assert current[2] == .625 and current[3] == wanted[3]
            print(command, current[2:5], "raw exact, peer exact")


async def read_only(m):
    before = m.seed()
    state = m.qa("state")
    args = ["-B", str(ROOT/"src/mcp/server.py"), "--profile", str(m.profile)]
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        catalog = (await client.list_tools()).tools
        check_bound_tools(catalog)
        assert all(t.name!="marine_changes_apply" for t in catalog)
        info = (await client.call_tool("marine_project_get",{"full":True})).structuredContent
        assert info["read_only"] and not info["writes"] and "midi.edit_notes" in info["features"]
        ref = dict(project_ref=info["project_ref"])
        listing = (await client.call_tool("marine_timeline_get",ref)).structuredContent
        args = dict(ref,view="notes",note_refs=True,item_ref=listing["items"][0]["item_ref"])
        page = (await client.call_tool("marine_timeline_get",args)).structuredContent
        op = {k:page["item"][k] for k in ("item_ref","item_version","note_snapshot")}
        op.update(op="item.edit_notes",edits=[dict(note_ref=page["notes"][0]["note_ref"],velocity=70)])
        plan=(await client.call_tool("marine_changes_preview",dict(ref,operations=[op]))).structuredContent
        assert plan["state"]=="previewed" and "plan_id" not in plan and plan["writes_performed"]==0
        assert before==m.inspect() and m.qa("state")==state
        print("read-only catalog",len(catalog),"no apply, local preview without plan or writes")


async def first_readback(m, call, ref, preview, submit):
    """An inserted item's name and other attributes can change before its first readback."""
    tracks = (await call("tracks_list", project_ref=ref, fields=["track_ref"]))["tracks"]
    gain = dict(op="track.set_gain", track_ref=tracks[5]["track_ref"], delta_db=-1)
    expected = encode([row(40, 0, "90 38 50"), row(140, 0, "80 38 00"),
                       row(220, 0, "90 40 3c"), row(370, 0, "80 40 00"), row(960, 0, "b0 7b 00")])
    modes = ("name_success", "name_clean", "name_name", "name_position", "name_volume", "name_cleared",
             "name_gain", "name_mute", "name_pan", "name_itemgain", "name_snap", "name_events",
             "events_skip", "events_clean", "events_volume", "events_pan", "events_release", "events_failname",
             "loop_clean", "loop_volume", "loop_name", "pitch_clean", "pitch_gain", "pitch_volume",
             "update_name", "update_position", "update_gain", "gain_clean", "gain_gain",
             "name_frozen", "update_frozen", "gain_frozen", "create_name", "create_position",
             "create_note", "create_cc", "create_laternote", "create_latercc", "create_tail",
             "events_unknown", "pitch_unknown", "loop_unknown", "name_unknown",
             "events_user", "pitch_user", "loop_user", "name_user", "pitch_skip", "loop_skip", "name_skip")
    failures = []
    for mode in modes:
        before = m.seed()
        for path in m.profile.glob("owner.*"):
            path.unlink()
        phase, action = mode.split("_")
        clip = dict(op="item.insert_midi", track_ref=tracks[6]["track_ref"], name="NewStage",
                    start_tick=1920, length_ticks=960,
                    notes=[dict(tick=40, duration=100, pitch=56, velocity=80),
                           dict(tick=220, duration=150, pitch=64, velocity=60)])
        if phase == "pitch":
            clip["transpose_semitones"] = 3
        later = phase == "gain" or mode in ("name_gain", "pitch_gain") or action.startswith("later")
        ops = [clip, gain] if later else [clip]
        proxy = f'local r=assert(loadfile(r.GetResourcePath().."/../../../tests/mcp_notes_owner.lua"))("{mode}")'
        with m.fault(proxy, "local renderCopy=false"):
            try:
                receipt = await submit("birth_" + mode, await preview(*ops), None if action == "success" else "invalid")
            except AssertionError as exc:
                if not isinstance(exc.args[0], tuple) or exc.args[0][:2] != ("changes_status", None):
                    raise
                receipt = await call("changes_status", idempotency_key="birth_" + mode, full=True)
        def read(stage):
            return (m.profile/("owner." + stage)).read_text("utf8").split("|")
        initial, foreign = read("initial"), read("foreign")
        assert initial[:2] == foreign[:2] == read("birth")[:2]
        assert list(map(float, initial[3:10])) == [1, .5, 1, 0, 0, 1, 0]
        if phase in ("name", "update", "gain"):
            assert initial[2] == ("" if mode == "name_skip" else "NewStage")
        if phase == "pitch":
            assert float(initial[10]) == (0 if mode == "pitch_skip" else 3)
        if phase == "loop":
            assert float(initial[11]) == (1 if mode == "loop_skip" else 0)
        empty = phase == "create" or mode == "events_skip"
        assert bytes.fromhex(initial[-1]) == (encode([row(960, 0, "b0 7b 00")]) if empty else expected)
        if mode in ("name_success", "events_clean", "pitch_clean", "loop_clean"):
            for stage in ("birth", "initial"):
                print(mode, stage, (m.profile/f"owner.{stage}.chunk").read_text("utf8").splitlines())
        retained = m.qa("notes owned") == "kept"
        actual = read("final") if retained else None
        print("birth", mode, receipt["state"], "wrote", initial, "after", foreign, "final", actual)
        assert m.expect(PAIR, before)[2] == before[2]
        if phase == "create":
            assert not (m.profile/"owner.unexpected").exists() and receipt["failed_step"] == 1
        if action == "success":
            assert receipt["state"] == "applied" and actual == foreign
            assert m.qa("notes undo") == "ok" and m.qa("notes owned") == "missing"
            assert m.qa("notes redo") == "ok" and m.qa("notes owned") == "kept" and read("final") == actual
        elif action in ("unknown", "user"):
            assert initial == foreign == actual
            assert receipt["state"] == "partial" and receipt["failed_step"] == 1
            assert receipt["restored_steps"] == [] and receipt["remaining_steps"] == [1]
        elif action in ("skip", "clean"):
            if action == "clean" and phase != "gain":
                assert (m.profile/"owner.readfail").read_text("utf8") == {
                    "events": "MIDI_GetAllEvts", "pitch": "GetMediaItemTakeInfo_Value",
                    "loop": "GetMediaItemInfo_Value", "name": "GetSetMediaItemTakeInfo_String"}[phase]
                assert receipt["error"] == "WRITE_FAILED" and receipt["failed_step"] == 1
            assert receipt["state"] == "rolled_back" and not retained and 1 in receipt["restored_steps"]
            assert receipt["remaining_steps"] == []
        else:
            changed = action in ("release", "events", "note", "cc", "laternote", "latercc", "tail")
            assert initial != foreign and (initial[-1] != foreign[-1]) == changed
            if not (actual == foreign and receipt["state"] == "partial" and receipt["remaining_steps"] == [1]
                    and 1 not in receipt["restored_steps"]):
                failures.append((mode, receipt["state"], retained))
    assert not failures, failures
    print("first readback ownership passed", len(modes))


async def initial_controllers(m, timeline, preview, submit):
    """Count actual initial writes, including failures either side of the native sort."""
    proxy = """
local n=r
local r=setmetatable({},{__index=n})
local mode,take,trace="MODE",nil,""
local function record(key)
  trace=trace..key
  local f=assert(io.open(n.GetResourcePath().."/cc-MODE.txt","w"))
  f:write(trace)
  f:close()
end
local function lock()
  local it=n.GetMediaItemTake_Item(take)
  assert(n.SetMediaItemInfo_Value(it,"C_LOCK",1))
  assert(n.GetMediaItemInfo_Value(it,"C_LOCK")&1==1)
  record("!")
end
function r.MIDI_InsertCC(...) record("I");return n.MIDI_InsertCC(...) end
function r.MIDI_SetCCShape(...) record("H");return n.MIDI_SetCCShape(...) end
function r.MIDI_DisableSort(t)
  assert(t==take)
  n.MIDI_DisableSort(t)
  record("D")
  if mode=="before" then lock() end
end
function r.MIDI_SetAllEvts(t,raw)
  if not take then take=t;record("N");return n.MIDI_SetAllEvts(t,raw) end
  assert(t==take)
  record("C")
  if mode=="unwritten" then return false end
  if mode=="unknown" then
    assert(raw:byte(12)==70)
    raw=raw:sub(1,11)..string.char(99)..raw:sub(13)
  end
  local ok=n.MIDI_SetAllEvts(t,raw)
  if mode=="after" then lock() end
  return ok and mode~="written" and mode~="unknown"
end
function r.MIDI_Sort(t)
  assert(t==take)
  n.MIDI_Sort(t)
  record("S")
  if mode=="sorted" then lock() end
end
function r.SetMediaTrackInfo_Value(t,k,v)
  if mode=="rollback" and k=="D_VOL" then return false end
  return n.SetMediaTrackInfo_Value(t,k,v)
end"""
    pair = [dict(CC, tick=190), dict(tick=410, channel=2, controller=7, value=76)]
    chord = [dict(CC, tick=120, channel=ch) for ch in (16, 3, 1)]
    clean = {"single": pair[:1], "pair": pair, "same": chord}
    for mode in (*clean, "before", "after", "sorted", "unwritten", "written", "unknown", "rollback"):
        before = m.seed()
        track = (await timeline())["items"][0]["track_ref"]
        cc = clean.get(mode, pair)
        clip = dict(op="item.insert_midi", track_ref=track, name="InitialCC", start_tick=4800,
                    length_ticks=960, notes=[OLD[0], dict(OLD[1], tick=120)], cc=cc)
        gain = dict(op="track.set_gain", track_ref=track, delta_db=-1)
        ops = [clip, gain] if mode == "rollback" else [clip]
        with m.fault(proxy.replace("MODE", mode), "local renderCopy=false"):
            result = await submit("initialcc_"+mode, await preview(*ops), None if mode in clean else "invalid")
        trace = (m.profile/f"cc-{mode}.txt").read_text("ascii")
        assert trace == {"before":"ND!S", "after":"NDC!S", "sorted":"NDCS!"}.get(mode, "NDCS"), trace
        retained = mode not in ("unwritten", "rollback")
        assert m.inspect(created=retained)[0] == before[0]
        if not retained:
            assert result["state"] == "rolled_back" and not result["remaining_steps"]
            print("initial CC", mode, trace, "clean rollback")
            continue
        actual = (await timeline())["items"][2]
        if mode in clean:
            assert result["state"] == "applied" and actual["name"] == "InitialCC"
        else:
            assert result["state"] == "partial" and result["remaining_steps"] == [1]
            assert actual["name"] == "" and actual["locked"] == (mode in ("before", "after", "sorted"))
        assert m.qa("notes third") == "ok"
        expected = [row(0,0,"90 3d 63" if mode=="unknown" else "90 3d 46")]
        if mode != "before":
            expected.extend(row(c["tick"], 0, f'{175+c.get("channel",1):02x} {c["controller"]:02x} {c["value"]:02x}') for c in cc)
        expected += [row(120,0,"80 3d 00"),row(120,0,"90 31 3c"),row(240,0,"80 31 00"),row(960,0,"b0 7b 00")]
        expected.sort(key=lambda event:event[0])
        final = (m.profile/"third.output").read_bytes()
        print("initial CC", mode, trace, printable(decode(final)))
        assert final == encode(expected)


async def metadata_edits(m, timeline, preview, submit):
    """Item settings remain guarded when CC was requested but already satisfied."""
    edited = [row(37, 0x50, "b0 0b 2a") if e == row(37, 0x50, "b0 0b 29") else e for e in PAIR]
    for field, controller in (("name", None), ("name", 41), ("gain_db", 41), ("gain_db", 42), ("muted", 42)):
        for phase in ("update", "late", "fail"):
            before = m.seed()
            target = (await timeline())["items"][0]
            identity = {k: target[k] for k in ("item_ref", "item_version")}
            requested = {"name":"Edited", "gain_db":-6, "muted":True}
            op = dict(op="item.edit", **identity, **{field:requested[field]})
            if controller is not None:
                op["cc"] = [dict(CC, value=controller)]
            gain = dict(op="track.set_gain", track_ref=target["track_ref"], delta_db=-1)
            takeover = {
                "name": 'n.GetSetMediaItemTakeInfo_String(n.GetActiveTake(it),"P_NAME","Outside",true)',
                "gain_db": 'n.SetMediaItemInfo_Value(it,"D_VOL",.75)',
                "muted": 'n.SetMediaItemInfo_Value(it,"B_MUTE",0)',
            }[field]
            if phase == "update":
                ops, marker = [op], "local renderCopy=false"
                code = """
local n=r
local r=setmetatable({},{__index=n})
local fired=false
function r.UpdateItemInProject(it)
  n.UpdateItemInProject(it)
  if not fired and it==n.GetTrackMediaItem(n.GetTrack(0,5),0) then
    fired=true
    assert(TAKEOVER)
    n.UpdateItemInProject(it)
  end
end""".replace("TAKEOVER", takeover)
            else:
                ops, marker = [op, gain], "verified[i]=mutate(step)"
                fail = 'check(false,"INJECTED")' if phase == "fail" else ""
                code = f"""
if i==2 then
  local n,it=r,steps[1].it
  assert({takeover})
  n.UpdateItemInProject(it)
  {fail}
end"""
            with m.fault(code, marker):
                response = await submit("metadata_"+field+str(controller)+phase, await preview(*ops), "invalid")
            assert response["state"] == "partial" and response["remaining_steps"] == [1]
            assert response["restored_steps"] == ([] if phase == "update" else [2])
            actual = (await timeline())["items"][0]
            if field == "gain_db":
                assert actual[field] == -2.5 and float(m.qa("notes level")) == .75
            else:
                assert actual[field] == ("Outside" if field == "name" else False)
            m.expect(edited if controller == 42 else PAIR, before)
    for field, stop in (("volume", False), ("name", False), ("volume", True), ("name", True)):
        before = m.seed()
        target = (await timeline())["items"][0]
        identity = {k: target[k] for k in ("item_ref", "item_version")}
        op = dict(op="item.edit", **identity, cc=[CC], name="Edited", gain_db=-6)
        code = """
local n=r
local r=setmetatable({},{__index=n})
local fired=false
function r.MIDI_SetAllEvts(take,buf)
  local ok=n.MIDI_SetAllEvts(take,buf)
  if not fired then
    fired=true
    local it=n.GetMediaItemTake_Item(take)
    assert(TAKEOVER)
    n.UpdateItemInProject(it)
    if STOP then return false end
  end
  return ok
end"""
        name = "Edited" if stop else "Outside"
        value = 10**(-6/20) if stop else .75
        hand = (f'n.SetMediaItemInfo_Value(it,"D_VOL",{value!r})' if field == "volume" else
                f'n.GetSetMediaItemTakeInfo_String(take,"P_NAME","{name}",true)')
        with m.fault(code.replace("TAKEOVER", hand).replace("STOP", str(stop).lower()), "local renderCopy=false"):
            receipt = await submit("compound_"+field+str(stop), await preview(op), "invalid")
        assert receipt["state"] == "partial" and receipt["remaining_steps"] == [1]
        assert (await timeline())["items"][0]["name"] == (name if field == "name" else "E1")
        assert float(m.qa("notes level")) == (value if field == "volume" else 1)
        m.expect(edited, before)
    for mode in ("clean", "rollback", "unwritten", "target", "offset", "loop"):
        before = m.seed()
        target = (await timeline())["items"][0]
        identity = {k: target[k] for k in ("item_ref", "item_version")}
        op = dict(op="item.edit", **identity, transpose_semitones=-3, cc=[CC])
        gain = dict(op="track.set_gain", track_ref=target["track_ref"], delta_db=-1)
        code = """
local n=r
local r=setmetatable({},{__index=n})
local mode,fired="MODE",false
local function record(text)
  local f=assert(io.open(n.GetResourcePath().."/pitch-cc-MODE.txt","a"))
  f:write(text)
  f:close()
end
function r.SetMediaItemTakeInfo_Value(t,k,v)
  local ok=n.SetMediaItemTakeInfo_Value(t,k,v)
  if not fired and k=="D_PITCH" and v==-3 then
    fired=true
    record("P")
    if mode=="target" then
      local valid,raw=n.MIDI_GetAllEvts(t,"")
      assert(valid)
      local at=assert(raw:find(string.char(176,11,41),1,true))
      assert(n.MIDI_SetAllEvts(t,raw:sub(1,at+1)..string.char(42)..raw:sub(at+3)))
    elseif mode=="offset" then assert(n.SetMediaItemTakeInfo_Value(t,"D_STARTOFFS",.015625))
    elseif mode=="loop" then assert(n.SetMediaItemInfo_Value(n.GetMediaItemTake_Item(t),"B_LOOPSRC",1)) end
  end
  return ok
end
function r.MIDI_SetAllEvts(t,raw)
  record("C")
  if mode=="unwritten" then return false end
  return n.MIDI_SetAllEvts(t,raw)
end
function r.SetMediaTrackInfo_Value(t,k,v)
  if mode=="rollback" and fired and k=="D_VOL" then return false end
  return n.SetMediaTrackInfo_Value(t,k,v)
end"""
        ops = [op, gain] if mode == "rollback" else [op]
        with m.fault(code.replace("MODE", mode), "local renderCopy=false"):
            receipt = await submit("pitchcc_"+mode, await preview(*ops), None if mode == "clean" else "invalid")
        calls = (m.profile/f"pitch-cc-{mode}.txt").read_text("ascii")
        if mode in ("clean", "rollback", "unwritten"):
            assert calls == ("PCC" if mode == "rollback" else "PC"), calls
            assert receipt["state"] == ("applied" if mode == "clean" else "rolled_back")
        else:
            assert calls == "P" and receipt["state"] == "partial" and receipt["remaining_steps"] == [1]
        m.expect(edited if mode in ("target", "clean") else PAIR, before,
                 pitch=2 if mode in ("rollback", "unwritten") else -3)
        print("pitch stage", mode, calls, "target + peer exact")
    # Stop at the exact native setter where the handover took place.
    for stage in ("C", "V", "CC", "NN"):
        before = m.seed()
        target = (await timeline())["items"][0]
        identity = {k: target[k] for k in ("item_ref", "item_version")}
        op = dict(op="item.edit", **identity, cc=[CC], name="Edited", gain_db=-6, transpose_semitones=-3)
        gain = dict(op="track.set_gain", track_ref=target["track_ref"], delta_db=-1)
        code = """
local n=r
local r=setmetatable({},{__index=n})
local stage,trace,seen="STAGE","",{}
local it=n.GetTrackMediaItem(n.GetTrack(0,5),0)
local function record(key)
  trace=trace..key
  seen[key]=(seen[key] or 0)+1
  if key:rep(seen[key])==stage then
    assert(n.SetMediaItemInfo_Value(it,"C_LOCK",1))
    assert(n.GetMediaItemInfo_Value(it,"C_LOCK")&1==1)
    trace=trace.."!"
  end
  local f=assert(io.open(n.GetResourcePath().."/handover-STAGE.txt","w"))
  f:write(trace)
  f:close()
end
function r.MIDI_SetAllEvts(t,raw)
  local ok=n.MIDI_SetAllEvts(t,raw)
  record("C")
  return ok
end
function r.SetMediaItemTakeInfo_Value(t,k,x)
  local ok=n.SetMediaItemTakeInfo_Value(t,k,x)
  if k=="D_PITCH" then record("P") end
  return ok
end
function r.SetMediaItemInfo_Value(item,k,x)
  local ok=n.SetMediaItemInfo_Value(item,k,x)
  if k=="D_VOL" then record("V") end
  return ok
end
function r.GetSetMediaItemTakeInfo_String(t,k,x,set)
  local ok,v=n.GetSetMediaItemTakeInfo_String(t,k,x,set)
  if set and k=="P_NAME" then record("N") end
  return ok,v
end
function r.SetMediaTrackInfo_Value(t,k,x)
  if k=="D_VOL" then return false end
  return n.SetMediaTrackInfo_Value(t,k,x)
end"""
        with m.fault(code.replace("STAGE", stage), "local renderCopy=false"):
            result = await submit("handover_"+stage, await preview(op, gain), "invalid")
        assert result["state"] == "partial" and result["remaining_steps"] == [1]
        trace = (m.profile/f"handover-{stage}.txt").read_text("ascii")
        assert trace == dict(C="PC!", V="PCV!", CC="PCVNC!", NN="PCVNCPN!")[stage], trace
        actual = (await timeline())["items"][0]
        assert actual["locked"] and actual["name"] == ("Edited" if stage=="CC" else "E1")
        assert float(m.qa("notes level")) == (1 if stage=="C" else 10**(-6/20))
        m.expect(edited if len(stage)==1 else PAIR, before, pitch=2 if stage=="NN" else -3)
        print("stage lock", trace, "no later setter")
    for mode in ("loop", "offset", "rate", "file", "shared"):
        m.seed()
        m.qa("notes " + mode)
        before = m.inspect()
        target = (await timeline())["items"][0]
        identity = {k: target[k] for k in ("item_ref", "item_version")}
        rename = dict(op="item.edit", **identity, name="Properties")
        await submit("properties_"+mode, await preview(rename))
        assert (await timeline())["items"][0]["name"] == "Properties"
        after = m.inspect()
        assert after[:3] == before[:3] and after[5:] == before[5:]


async def exercise(m, baseline, old_action):
    m.qa("bind")
    info = m.bound(True)
    make_audio(m.profile.parent)
    m.native()
    if not baseline and not old_action:
        await read_only(m)
        events = bytes.fromhex("00 90 3d 50 78 80 3d 00 00 ff 2f 00")
        (m.profile/"synthetic.mid").write_bytes(struct.pack(">4sIHHH4sI",b"MThd",6,0,1,960,b"MTrk",len(events))+events)
        assert m.qa("notes file")=="ok"
    m.qa("bind")
    m.paths()
    m.qa("review")
    m.bound(False)
    async with reviewed_client(m.profile, deck=not (baseline or old_action)) as call:
        info = await call("project_get", full=True)
        ref = info["project_ref"]
        assert info["writes"] and info["confirmation_required"]
        assert ("midi.edit_notes" in info["features"]) == (not baseline and not old_action)

        async def timeline(view="items", error=None, **options):
            return await call("timeline_get", error, project_ref=ref, view=view, **options)

        async def preview(*ops, error=None, full=False):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops), full=full)

        async def submit(key, plan, error=None, during=None):
            req = dict(plan_id=plan["plan_id"], idempotency_key=key)
            pending = await call("changes_apply", **req)
            assert pending["state"] == "awaiting_confirmation", pending
            if during:
                during()
            decide(m.proc)
            receipt = await call("changes_status", error, idempotency_key=key, full=True)
            assert receipt["plan_id"] == plan["plan_id"] and receipt["idempotency_key"] == key
            if not error:
                assert receipt["state"] == "applied", receipt
                state = m.qa("state")
                compact = await call("changes_apply", **req)
                assert compact == await call("changes_status", idempotency_key=key)
                assert state == m.qa("state") and compact["state"] == "applied"
            print(key, {k: receipt[k] for k in ("state", "error", "writes_performed", "failed_step",
                                               "restored_steps", "remaining_steps") if k in receipt})
            return receipt

        async def source(rows=PAIR, ppq=960, details=False, limit=128):
            initial = m.seed(rows, ppq)
            item = (await timeline())["items"][0]
            extra = dict(note_refs=True) if details else {}
            page = await timeline("notes", item_ref=item["item_ref"], limit=limit, **extra)
            assert page["item"]["item_version"] == item["item_version"]
            assert item["note_count"] == initial[1]
            return initial, page

        if not baseline and not old_action:
            await first_readback(m, call, ref, preview, submit)
            await initial_controllers(m, timeline, preview, submit)
            await metadata_edits(m, timeline, preview, submit)
        for extended in (True, False):
            first, page = await source()
            print("initial", printable(decode(first[0])), first[7])
            assert first[7] == "0,120,1,61,80,1,0;240,360,2,49,60,0,1"
            item = page["item"]
            target = {k: item[k] for k in ("item_ref", "item_version")}
            notes = [OLD[0], dict(OLD[1], channel=2, muted=True)] if extended else OLD
            before = m.qa("state")
            plan = await preview(dict(op="item.replace_midi", **target, notes=notes),
                                 error="INVALID_ARGUMENTS" if extended else None)
            assert plan["writes_performed"] == 0 and before == m.qa("state")
            if extended:
                assert m.inspect() == first
                print("legacy channel/mute rejected, no writes")
                continue
            await submit("legacy", plan)
            actual = m.expect(LEGACY, first)
            assert actual[7] == "0,120,1,61,70,0,0;240,360,1,49,60,0,0"
            print("legacy physical", printable(decode(actual[0])), actual[7])
            m.history(first, actual)

        first, page = await source(HIGH, 3840)
        oldtail = await timeline("notes", item_ref=page["item"]["item_ref"], cursor=page["next_cursor"])
        assert page["notes"][-1] == oldtail["notes"][0] == dict(tick=128, duration=0, pitch=61, velocity=80)
        print("PPQ3840 physical", printable(HIGH[-5:]), "legacy page boundary", oldtail["notes"])

        for same_cc in (False,True):
            for mode in ("clean","foreign_success","foreign_failure"):
                before,page=await source()
                identity={k:page["item"][k] for k in ("item_ref","item_version")}
                pitch=dict(op="item.edit",**identity,transpose_semitones=5)
                if same_cc:
                    pitch["cc"]=[dict(CC,value=41)]
                gain=dict(op="track.set_gain",track_ref=page["item"]["track_ref"],delta_db=-1)
                fault="if i==2 then\n"
                if mode!="clean":
                    fault+="""
  check(r.SetMediaItemTakeInfo_Value(steps[1].take,"D_PITCH",7),"BAD_INJECTION")
  r.UpdateItemInProject(steps[1].it)
"""
                if mode!="foreign_success":
                    fault+='\n  check(false,"INJECTED")'
                fault+="\nend"
                older=baseline or old_action
                error = None if mode=="foreign_success" and older else "invalid"
                with m.fault(fault):
                    response=await submit("pitch_"+mode+str(same_cc),await preview(pitch,gain),error)
                got=(await timeline())["items"][0]
                value=got["transpose_semitones"]
                print("pitch actual",value,"with same CC",same_cc)
                if mode=="clean" or older and mode=="foreign_failure":
                    assert response["state"]=="rolled_back" and value==2
                elif older:
                    assert response["state"]=="applied" and value==7 and response["verified"][0]["transpose_semitones"]==5
                else:
                    assert response["state"]=="partial" and value==7 and response["remaining_steps"]==[1]
                m.expect(PAIR,before,pitch=value)

        for corrupt in (False,True):
            before,page=await source()
            clip=dict(op="item.insert_midi",track_ref=page["item"]["track_ref"],name="Insert",
                      start_tick=4800,length_ticks=960,notes=[OLD[0],dict(OLD[1],tick=120)],
                      cc=[dict(CC,tick=120,value=41)])
            fault="""
local native=r
local r=setmetatable({},{__index=native})
function r.MIDI_Sort(take)
  native.MIDI_Sort(take)
  local ok,raw=native.MIDI_GetAllEvts(take,"")
  assert(ok and raw:byte(12)==70)
  assert(native.MIDI_SetAllEvts(take,raw:sub(1,11)..string.char(99)..raw:sub(13)))
end"""
            error="invalid" if corrupt and not (baseline or old_action) else None
            with m.fault(fault,"local renderCopy=false") if corrupt else nullcontext():
                receipt=await submit("sorted"+str(corrupt),await preview(clip),error)
            if error:
                assert receipt["state"]=="partial" and receipt["remaining_steps"]==[1]
            assert m.qa("notes third")=="ok"
            obs=decode((m.profile/"third.output").read_bytes())
            print("post-sort",corrupt,printable(obs))
            assert obs[0]==row(0,0,"90 3d 63" if corrupt else "90 3d 46")
            assert row(120,0,"b0 0b 29") in obs and len(obs)==6
            assert m.inspect(created=True)[0]==before[0]
        for takeover in (False, True):
            initial, page = await source()
            clip = dict(op="item.insert_midi", track_ref=page["item"]["track_ref"], name="E1 synthetic",
                        start_tick=4800, length_ticks=960, notes=OLD)
            fault = 'if i==2 then check(false,"INJECTED") end'
            if takeover:
                fault = """
if i==2 then
  local t=r.GetActiveTake(steps[1].item)
  local ok,raw=r.MIDI_GetAllEvts(t,"")
  check(ok and raw:byte(12)==70,"BAD_INJECTION")
  check(r.MIDI_SetAllEvts(t,raw:sub(1,11)..string.char(77)..raw:sub(13)),"BAD_INJECTION")
  check(select(8,r.MIDI_GetNote(t,0))==77,"BAD_INJECTION")
  r.UpdateItemInProject(steps[1].item)
  check(false,"INJECTED")
end"""
            gain = dict(op="track.set_gain", track_ref=page["item"]["track_ref"], delta_db=-1)
            with m.fault(fault):
                result = await submit("created"+str(takeover), await preview(clip, gain), "INJECTED")
            items = (await timeline())["items"]
            if takeover and not (baseline or old_action):
                assert result["state"] == "partial" and 1 in result["remaining_steps"] and len(items) == 3
                assert (await timeline("notes", item_ref=items[-1]["item_ref"]))["notes"][0]["velocity"] == 77
            else:
                assert result["state"] == "rolled_back" and len(items) == 2
            print("insert later takeover", takeover, "clips left", len(items))
            assert m.inspect(created=len(items)==3)[0] == initial[0]
        for command, error in (("shared","ITEM_CHANGED"), ("separate",None), ("frozen","SHARED_MIDI_SOURCE")):
            initial, page = await source()
            target = {k: page["item"][k] for k in ("item_ref", "item_version")}
            plan = await preview(dict(op="item.replace_midi", **target, notes=OLD))
            state = []
            def share():
                print("pool", m.qa("notes " + ("shared" if command=="frozen" else command)))
                state.append(m.qa("state"))
            with m.fault(FROZEN, "local renderCopy=false") if command=="frozen" else nullcontext():
                result = await submit("legacy_" + command, plan, error, share)
                if error:
                    assert result["writes_performed"] == 0 and state == [m.qa("state")]
                    m.expect(PAIR, initial)
                    assert ((await timeline())["items"][0] == page["item"]) == (command=="frozen")
                else:
                    m.expect(LEGACY, initial)
        if baseline:
            await timeline("notes", "INVALID_ARGUMENTS", item_ref=target["item_ref"], note_refs=True)
            print("baseline cannot expand note_refs")
        elif old_action:
            start, page = await source()
            item = page["item"]
            state = m.qa("state")
            await timeline("notes", "BAD_QUERY", item_ref=item["item_ref"], note_refs=True)
            for n in (1, 500):
                op = dict(op="item.edit_notes", item_ref=item["item_ref"], item_version=item["item_version"],
                          note_snapshot="m"+"0"*16, edits=[dict(insert=True, tick=j, duration=1, pitch=66,
                                                             velocity=95) for j in range(n)])
                gain = dict(op="track.set_gain",track_ref=item["track_ref"],delta_db=-1)
                receipt = await preview(gain, op, error="BAD_QUERY")
                assert receipt["writes_performed"] == 0 and m.inspect() == start and m.qa("state") == state
                print("frozen G5 Action rejected edit count", n, "and retained the exact initial bytes")
        else:
            await local_cases(m, call, ref, timeline, preview, submit, source)
    m.qa("save")
    m.qa("exit")
    assert m.proc.wait(timeout=8) == 0


async def local_cases(m, call, ref, timeline, preview, submit, source):
    first, page = await source(details=True)
    item = page["item"]
    target = {k: item[k] for k in ("item_ref", "item_version", "note_snapshot")}
    note = page["notes"][0]
    assert note["selected"] and note["start_ppq"] == 0 and note["end_ppq"] == 120
    op = dict(op="item.edit_notes", **target, edits=[dict(note_ref=note["note_ref"], velocity=70)])
    await submit("A70", await preview(op))
    actual = m.expect([A70, *PAIR[1:]], first)
    assert actual[7] == "0,120,1,61,70,1,0;240,360,2,49,60,0,1"
    m.history(first, actual)

    print("A70 physical", printable(decode(actual[0])), actual[7])
    await preview(op, error="ITEM_CHANGED")

    def note_op(page, *edits):
        return dict(op="item.edit_notes", edits=list(edits),
                    **{k: page["item"][k] for k in ("item_ref", "item_version", "note_snapshot")})

    def change(page, index, **fields):
        return dict(note_ref=page["notes"][index]["note_ref"], **fields)

    async def apply_checked(key, before, page, edits, expected, counts, history=True):
        op = note_op(page, *edits)
        unchanged = m.qa("state")
        p = await preview(op, full=True)
        assert p["state"] == "previewed" and p["writes_performed"] == 0
        assert m.inspect() == before and m.qa("state") == unchanged
        response = await submit(key, p)
        data = response["verified"][0]
        compact = await call("changes_status", idempotency_key=key)
        keys = ("notes_updated","notes_inserted","notes_removed")
        for got in (data, compact["verified"][0], p["changes"][0]):
            assert got["op"] == op["op"] and tuple(got[k] for k in keys) == counts
        fresh = (await timeline())["items"][0]
        assert data["item_ref"] == fresh["item_ref"] == op["item_ref"]
        assert data["item_version"] == fresh["item_version"]
        after = m.expect(expected, before)
        assert after[1] == data["note_count"] == before[1]+counts[1]-counts[2]
        if len(expected)<25:
            print(key, printable(expected), after[7])
        if history:
            m.history(before, after)
        return after


    # Changing only pitch/channel can make an old On,Off ordering ambiguous.
    # Reposition only the changed endpoint across the exact same-PPQ boundary.
    for field, left, right, next_status, next_pitch in (
        ("pitch",60,62,0x90,62), ("channel",1,2,0x91,60)):
        def ev(time,status,pitch,velocity):
            return time,0,bytes([status,pitch,velocity])
        x,y=ev(0,0x90,60,70),ev(120,0x80,60,9)
        z,w=ev(120,next_status,next_pitch,71),ev(240,next_status-16,next_pitch,11)
        for reverse in (False,True):
            for old_order in (False,True):
                rows=[x,z,y,w,END] if old_order else [x,y,z,w,END]
                first,page=await source(rows,details=True)
                if reverse:
                    expected=[ev(0,next_status,next_pitch,70),ev(120,next_status-16,next_pitch,9),z,w,END]
                else:
                    expected=[x,y,ev(120,0x90,60,71),ev(240,0x80,60,11),END]
                target=change(page,0 if reverse else 1,**{field:right if reverse else left})
                await apply_checked(f"boundary_{field}_{reverse}_{old_order}",first,page,[target],expected,(1,0,0))

    # Same start and pitch, independent channels. Reordering is a stale source,
    # even if the user still sees the same set of notes.
    alt = row(0,2,"9f 3d 3c")
    alt_end = row(160,2,"8f 3d 08")
    twin = [A,alt,*EXTRA,A_OFF,alt_end,END]
    first,page = await source(twin,details=True)
    assert len(set(x["note_ref"] for x in page["notes"])) == 2
    idx = next(i for i,n in enumerate(page["notes"]) if n["channel"]==16)
    edit = change(page,idx,velocity=70)
    await apply_checked("ch16",first,page,[edit],[A,row(0,2,"9f 3d 46"),*EXTRA,A_OFF,alt_end,END],(1,0,0))
    first,page = await source(twin,details=True)
    stale = note_op(page,change(page,0,velocity=70))
    external = m.external([alt,A,*twin[2:]])
    fresh = await timeline("notes",note_refs=True,item_ref=stale["item_ref"])
    assert fresh["item"]["note_snapshot"]!=stale["note_snapshot"]
    result = await preview(stale,error="invalid")
    assert result["error"] in ("ITEM_CHANGED","STALE_NOTE") and result["writes_performed"]==0
    assert m.inspect()==external

    adjacent = [A,A_OFF,row(120,0,"90 3d 51"),row(240,0,"80 3d 2b"),END]
    first,page = await source(adjacent,details=True)
    await apply_checked("touch",first,page,[change(page,1,velocity=70)],
                        [A,A_OFF,row(120,0,"90 3d 46"),*adjacent[3:]],(1,0,0))
    first,page = await source([A,A_OFF,END],details=True)
    await apply_checked("join",first,page,[dict(insert=True,tick=120,duration=120,pitch=61,velocity=81)],
                        [A,A_OFF,row(120,0,"90 3d 51"),row(240,0,"80 3d 00"),END],(0,1,0))
    zero = [A,*EXTRA,row(120,1,"90 3d 00"),B,B_OFF,END]
    first,page = await source(zero,details=True)
    print("zero release form as read by host", printable(decode(first[0])),first[7])
    await apply_checked("zero_off",first,page,[change(page,0,velocity=70)],[A70,*zero[1:]],(1,0,0))

    # Pollute another lane without touching the selected channel/pitch.
    for name,a2,b2 in (("overlap",row(12,0,"92 41 50"),row(61,0,"82 41 17")),
                       ("duplicate",row(10,0,"92 41 50"),row(60,0,"82 41 08"))):
        rows = [A,row(10,0,"92 41 50"),a2,row(60,0,"82 41 08"),b2,A_OFF,END]
        first,page = await source(rows,details=True)
        assert "note_ref" in page["notes"][0]
        print(name, printable(rows), first[7], [(n.get("ambiguous"),n.get("note_ref") is not None)
                                              for n in page["notes"]])
        assert len(page["notes"])>=2
        assert all(n["ambiguous"] and "note_ref" not in n for n in page["notes"][1:])
        ambiguous = "n"+page["item"]["note_snapshot"][1:]+"_0000000a0241"
        before = m.qa("state")
        refused = await preview(note_op(page,dict(note_ref=ambiguous,velocity=70)),error="AMBIGUOUS_NOTE")
        assert refused["writes_performed"]==0 and m.qa("state")==before and m.inspect()==first
        await apply_checked(name,first,page,[change(page,0,velocity=70)],[A70,*rows[1:]],(1,0,0))

    add = dict(insert=True, tick=120, duration=90, channel=16, pitch=64, velocity=99, selected=True, muted=True)
    mid = [row(120, 3, "9f 40 63"), row(210, 3, "8f 40 00")]
    more = dict(insert=True, tick=384, duration=96, pitch=63, velocity=25)
    tail = [row(384, 0, "90 3f 19"), row(480, 0, "80 3f 00")]
    for name, changes, expected, counts in [
        ("B70", [(1, dict(velocity=70))], [A, *EXTRA, A_OFF, B70, B_OFF, END], (1,0,0)),
        ("both", [(1, dict(velocity=70)), (0, dict(velocity=70))],
         [A70, *EXTRA, A_OFF, B70, B_OFF, END], (2,0,0)),
        ("attributes", [(1, dict(tick=250,duration=60,pitch=127,velocity=127,channel=16,selected=True,muted=False))],
         [A,*EXTRA,A_OFF,row(250,1,"9f 7f 7f"),row(310,1,"8f 7f 21"),END], (1,0,0)),
        ("one_add", [add], [A,*EXTRA,A_OFF,*mid,B,B_OFF,END], (0,1,0)),
        ("two_add", [more,add], [A,*EXTRA,A_OFF,*mid,B,B_OFF,*tail,END], (0,2,0)),
        ("one_remove", [(0,dict(remove=True))], [*EXTRA,B,B_OFF,END], (0,0,1)),
        ("two_remove", [(0,dict(remove=True)),(1,dict(remove=True))], [*EXTRA,END], (0,0,2)),
        ("mixed", [add,(0,dict(remove=True)),(1,dict(velocity=70))], [*EXTRA,*mid,B70,B_OFF,END], (1,1,1)),
    ]:
        first, page = await source(details=True)
        edits = [change(page, spec[0], **spec[1]) if isinstance(spec,tuple) else spec for spec in changes]
        await apply_checked(name,first,page,edits,expected,counts)
    first, page = await source([A,A_OFF,END], details=True)
    await apply_checked("last", first, page, [change(page,0,remove=True)], [END], (0,0,1))
    first, page = await source([END], details=True)
    await apply_checked("empty", first, page, [more], [*tail,END], (0,1,0))

    for action, fields, index, replacement in [
        ("p510", dict(velocity=71), -5, row(510,0,"90 3d 47")),
        ("p512", dict(velocity=70), -3, row(512,1,"90 3d 46")),
        ("sel512", dict(selected=False), -3, row(512,0,"90 3d 50")),
        ("shift510", dict(tick=129), -5, row(516,0,"90 3d 50")),
    ]:
        first, page = await source(HIGH,3840,True)
        identity = dict(item_ref=page["item"]["item_ref"],cursor=page["next_cursor"])
        tail_page = await timeline("notes", note_refs=True, **identity)
        a, b = page["notes"][-1], tail_page["notes"][0]
        assert (a["tick"],a["duration"],b["tick"],b["duration"]) == (128,0,128,0)
        assert (a["start_ppq"],a["end_ppq"],b["start_ppq"],b["end_ppq"]) == (510,511,512,513)
        assert a["note_ref"] != b["note_ref"] and page["item"] == tail_page["item"]
        target = a if index==-5 else b
        selected = dict(note_ref=target["note_ref"],**fields)
        expected = HIGH.copy()
        expected[index] = replacement
        if action=="sel512":
            expected[-2] = row(513,0,"80 3d 07")
        if action=="shift510":
            expected = [*HIGH[:-5],*HIGH[-3:-1],replacement,row(517,0,"80 3d 0a"),HIGH[-1]]
        print(action, "physical", printable(HIGH[-5:]), "->", printable(expected[-5:]))
        await apply_checked(action,first,page,[selected],expected,(1,0,0))
        await timeline("notes","STALE_CURSOR", note_refs=True, **identity)
        await preview(note_op(page,selected), error="ITEM_CHANGED")

    first, page = await source(details=True)
    initial = m.qa("state")
    a = change(page,0,velocity=70)
    existing = note_op(page, change(page,0,velocity=80), change(page,1,muted=True))
    already = await preview(existing)
    assert already["state"] == "already_satisfied" and already["writes_performed"] == 0
    same = note_op(page,a)
    for error, operations in [
        ("INVALID_ARGUMENTS", [note_op(page)]),
        ("INVALID_ARGUMENTS", [note_op(page,change(page,0))]),
        ("INVALID_ARGUMENTS", [note_op(page,change(page,0,duration=0))]),
        ("INVALID_NOTE", [note_op(page,change(page,0,tick=1919))]),
        ("INVALID_NOTE", [note_op(page,dict(add,tick=1920))]),
        ("DUPLICATE_NOTE", [note_op(page,a,change(page,0,remove=True))]),
        ("DUPLICATE_NOTE", [note_op(page,a,change(page,0,velocity=69))]),
        ("DUPLICATE_OPERATION", [same,same]),
        ("DUPLICATE_OPERATION", [existing,same]),
        ("DUPLICATE_OPERATION", [same,dict(op="item.edit", item_ref=same["item_ref"],
                                            item_version=same["item_version"],cc=[CC])]),
        ("STALE_NOTE", [note_op(page,dict(a,note_ref="n"+"0"*16+"_00000000003d"))]),
        ("STALE_NOTE", [note_op(page,dict(a,note_ref=a["note_ref"][:18]+"00000000003e"))]),
        ("NOTE_OVERLAP", [note_op(page,add,add)]),
        ("NOTE_OVERLAP", [note_op(page,dict(add,tick=5,channel=1,pitch=61))]),
        ("NOTE_OVERLAP", [note_op(page,change(page,1,tick=5,channel=1,pitch=61))]),
    ]:
        refused = await preview(*operations, error=error)
        assert refused["writes_performed"] == 0 and refused["state"] == "rejected"
    assert m.inspect() == first and m.qa("state") == initial
    print("already satisfied, 15 invalid, stale, conflicting and overlapping edits: zero writes, no undo")

    for guard, error in (("lock","PROTECTED_ITEM"),("group","PROTECTED_ITEM"),("loop","UNSUPPORTED_MIDI_SOURCE"),
                         ("offset","UNSUPPORTED_MIDI_SOURCE"),("rate","UNSUPPORTED_MIDI_SOURCE")):
        m.seed()
        m.qa("notes "+guard)
        item = (await timeline())["items"][0]
        page = await timeline("notes",note_refs=True,item_ref=item["item_ref"])
        before = m.qa("state")
        refused = await preview(note_op(page,more),error=error)
        assert refused["writes_performed"] == 0 and m.qa("state") == before
        print(guard,error,"preflight zero writes")

    for frozen in (False, True):
        first,page = await source(details=True)
        local = note_op(page,change(page,0,velocity=70))
        state = []
        def join():
            print("local pool", m.qa("notes shared"))
            state.append(m.qa("state"))
        with m.fault(FROZEN,"local renderCopy=false") if frozen else nullcontext():
            receipt = await submit("local_pool"+str(frozen),await preview(local),
                                   "SHARED_MIDI_SOURCE" if frozen else "ITEM_CHANGED",join)
            assert receipt["writes_performed"] == 0 and state==[m.qa("state")]
            assert ((await timeline())["items"][0]["item_version"]==local["item_version"]) == frozen
            m.expect(PAIR,first)

    first, page = await source(details=True)
    same = note_op(page,change(page,0,velocity=70))
    p = await preview(same)
    reused = await call("changes_apply","IDEMPOTENCY_CONFLICT",plan_id=p["plan_id"],idempotency_key="A70")
    assert reused["error"]=="IDEMPOTENCY_CONFLICT" and first==m.inspect()
    inserted = [A,*EXTRA,A_OFF,*mid,B,B_OFF,END]
    altered = []
    res = await submit("new_peer",p,"ITEM_CHANGED",lambda: altered.append(m.external(inserted)))
    assert res["writes_performed"] == 0 and m.inspect()==altered[0]
    fresh = await timeline("notes",note_refs=True,item_ref=same["item_ref"])
    await preview(note_op(fresh,same["edits"][0]),error="STALE_NOTE")
    print("neighbor insertion during confirmation, reused key, previous snapshot all rejected")

    m.seed()
    assert m.qa("notes file")=="ok"
    item = (await timeline())["items"][0]
    page = await timeline("notes",note_refs=True,item_ref=item["item_ref"])
    before = m.qa("state")
    res = await preview(note_op(page,more),error="UNSUPPORTED_MIDI_SOURCE")
    assert res["writes_performed"]==0 and m.qa("state")==before
    print("file-backed synthetic source rejected before writing")

    first = m.seed()
    m.qa("notes loop")
    item=(await timeline())["items"][0]
    pitch=dict(op="item.edit",item_ref=item["item_ref"],item_version=item["item_version"],transpose_semitones=-3)
    await submit("looped_pitch",await preview(pitch))
    m.expect(PAIR,first,pitch=-3)
    print("standalone playback transpose remains available for looped MIDI")

    # Two independent sources of error: the host reports success despite a
    # different raw result, or a later step edits an earlier target.
    for kind in ("notes","cc","replace"):
        for mode in ("clean_fail","wrong_bend","late_neighbor","late_owner","empty_reject","same_reject"):
            first,page=await source(details=True)
            identity={k:page["item"][k] for k in ("item_ref","item_version")}
            if kind=="notes":
                target=note_op(page,change(page,0,velocity=70))
                intended=[A70,*PAIR[1:]]
            elif kind=="cc":
                target=dict(op="item.edit",**identity,cc=[CC])
                intended=[*PAIR]
                intended[3]=row(37,0x50,"b0 0b 2a")
            else:
                target=dict(op="item.replace_midi",**identity,notes=OLD)
                intended=LEGACY.copy()
            want=intended.copy()
            if mode=="wrong_bend":
                want[5]=row(37,0x50,"e0 25 40")
            if mode=="late_neighbor":
                want[-3]=(*want[-3][:2],want[-3][2][:2]+bytes([99]))
            if mode=="late_owner":
                idx=3 if kind=="cc" else 0
                want[idx]=(*want[idx][:2],want[idx][2][:2]+bytes([77]))
            marker="verified[i]=mutate(step)"
            extra=[dict(op="track.set_gain",track_ref=page["item"]["track_ref"],delta_db=-1)]
            (m.profile/"intended.bin").write_bytes(encode(intended))
            (m.profile/"intervened.bin").write_bytes(encode(want))
            read="""
local function bytes(name)
  local f=assert(io.open(r.GetResourcePath().."/"..name..".bin","rb"))
  local data=f:read("a")
  f:close()
  return data
end"""
            if mode in ("empty_reject","same_reject"):
                # The attempted setter never called its native counterpart.
                # The optional external write uses the independent fixture.
                inject=read+f"\nlocal same={str(mode=='same_reject').lower()}"+"""
local n=r
local r=setmetatable({},{__index=n})
local count=0
function r.MIDI_SetAllEvts(t,raw)
  count=count+1
  local f=assert(io.open(n.GetResourcePath().."/reject.txt","w"))
  f:write(count)
  f:close()
  if count>1 then return n.MIDI_SetAllEvts(t,raw) end
  local external=bytes("intended")
  assert(raw==external)
  if same then assert(n.MIDI_SetAllEvts(t,external)) end
  return false
end"""
                failure={"notes":"MIDI_WRITE_FAILED","cc":"CC_WRITE_FAILED","replace":"MIDI_INSERT_FAILED"}
                marker=m.profile/"reject.txt"
                marker.write_text("0")
                with m.fault(inject,"local renderCopy=false"):
                    receipt=await submit(kind+"_"+mode,await preview(target),failure[kind])
                assert marker.read_text()=="1"
                same=mode=="same_reject"
                assert receipt["failed_step"]==1
                assert receipt["state"]==("partial" if same else "rolled_back")
                assert receipt["restored_steps"]==([] if same else [1])
                assert receipt["remaining_steps"]==([1] if same else [])
                m.expect(intended if same else PAIR,first)
                print("declined event write",kind,mode,receipt["state"],"no later write")
                continue
            if mode=="wrong_bend":
                marker="local renderCopy=false"
                extra=[]
                inject=read+"""
local native=r
local r=setmetatable({},{__index=native})
local first=true
function r.MIDI_SetAllEvts(take,raw)
  if first then
    assert(raw==bytes("intended"))
    first=false
    return native.MIDI_SetAllEvts(take,bytes("intervened"))
  end
  return native.MIDI_SetAllEvts(take,raw)
end"""
            else:
                inject=read+"""
if i==2 then
  local take=steps[1].take
  check(select(2,r.MIDI_GetAllEvts(take,""))==bytes("intended"),"BAD_INJECTION")"""
                if mode!="clean_fail":
                    inject+="""
  check(r.MIDI_SetAllEvts(take,bytes("intervened")),"BAD_INJECTION")
  r.UpdateItemInProject(steps[1].it)"""
                if mode!="late_owner":
                    inject+='\n  check(false,"INJECTED")'
                inject+='\nend'
            with m.fault(inject,marker):
                receipt=await submit(kind+"_"+mode,await preview(target,*extra),"invalid")
            assert receipt["error"] not in ("BAD_INJECTION","WRITE_FAILED")
            if mode=="clean_fail":
                assert receipt["state"]=="rolled_back" and receipt["restored_steps"]==[2,1]
                m.expect(PAIR,first)
            else:
                assert receipt["state"]=="partial" and receipt["remaining_steps"]==[1]
                assert receipt["restored_steps"]==([2] if extra else [])
                assert receipt["failed_step"]==(2 if mode=="late_neighbor" else 1)
                print(kind,mode,printable(decode(m.expect(want,first)[0])))

    first,page=await source(details=True)
    target=note_op(page,change(page,0,velocity=70),change(page,1,velocity=70))
    partial="""
local native=r
local r=setmetatable({},{__index=native})
local first=true
function r.MIDI_SetAllEvts(take,raw)
  if first then
    first=false
    local ok,old=native.MIDI_GetAllEvts(take,"")
    assert(ok and old:byte(12)==80 and raw:byte(12)==70)
    assert(native.MIDI_SetAllEvts(take,raw:sub(1,12)..old:sub(13)))
    return false
  end
  return native.MIDI_SetAllEvts(take,raw)
end"""
    with m.fault(partial,"local renderCopy=false"):
        receipt=await submit("partial",await preview(target),"MIDI_WRITE_FAILED")
        assert receipt["state"]=="partial" and receipt["remaining_steps"]==[1]
        m.expect([A70,*PAIR[1:]],first)

    # Measure actual compact payloads separately from in-host ownership reads.
    counts="""
local native=r
local r=setmetatable({},{__index=native})
local streams,bytes,notes,chunks,sets=0,0,0,0,0
function r.MIDI_GetAllEvts(...)
  local ok,raw=native.MIDI_GetAllEvts(...)
  streams,bytes=streams+1,bytes+#raw
  return ok,raw
end
function r.MIDI_GetNote(...) notes=notes+1;return native.MIDI_GetNote(...) end
function r.GetItemStateChunk(...) chunks=chunks+1;return native.GetItemStateChunk(...) end
function r.MIDI_SetAllEvts(...) sets=sets+1;return native.MIDI_SetAllEvts(...) end
function r.MarineRead_Reply(...)
  local f=assert(io.open(native.GetResourcePath().."/counters.txt","a"))
  f:write(table.concat({request:match("^%S+ %S+ (%S+)"),streams,bytes,notes,chunks,sets}," ").."\\n")
  f:close()
  return native.MarineRead_Reply(...)
end"""
    large = [ev for i in range(1000) for ev in (row(2*i,0,"90 3c 50"),row(2*i+1,0,"80 3c 00"))]
    large.append(row(2048,0,"b0 7b 00"))
    first,legacy=await source(large)
    old_pages=[legacy]
    while "next_cursor" in old_pages[-1]:
        old_pages.append(await timeline("notes",item_ref=legacy["item"]["item_ref"],limit=128,
                                        cursor=old_pages[-1]["next_cursor"]))
    whole=[n for p in old_pages for n in p["notes"]]
    assert len(whole)==1000
    whole[0]=dict(whole[0],velocity=70)
    old=dict(op="item.replace_midi",item_ref=legacy["item"]["item_ref"],
             item_version=legacy["item"]["item_version"],notes=whole)
    await preview(old)
    with m.fault(counts,"local renderCopy=false"):
        current=await timeline("notes",item_ref=old["item_ref"],note_refs=True,limit=1)
        patch=change(current,0,velocity=70)
        local=note_op(current,patch)
        assert len(current["notes"])==1
        print("cost 1000 notes compact JSON; read records/pages/bytes, returned records/operation bytes",
              "old",len(whole),len(old_pages),sum(map(size,old_pages)),len(whole),size(old),
              "local",len(current["notes"]),1,size(current),1,size(local))
        assert size(local)*100 < size(old) and size(current)*30 < sum(map(size,old_pages))
        await apply_checked("one_of_1000",first,current,[patch],[row(0,0,"90 3c 46"),*large[1:]],(1,0,0))
    meter=(m.profile/"counters.txt").read_text("ascii").splitlines()
    print("per host request: mode raw_reads raw_bytes note_reads chunks writes",meter)
    assert sum(int(x.split()[-1]) for x in meter)==1

    # Count the actual ASCII command size, including its session prefix.
    last=row(16384,0,"b0 7b 00")
    first,page=await source([last],details=True)
    info=page["item"]
    header=f"batch e,{info['item_ref']},{info['item_version']},notes,{info['note_snapshot']},"
    overhead=len(header)+33
    n=(262144-overhead)//36
    insertions=[dict(insert=True,tick=j*2,duration=1,pitch=60,velocity=70) for j in range(n+1)]
    too_big=await preview(note_op(page,*insertions),error="BATCH_TOO_LARGE")
    assert too_big["request_bytes"]==overhead+36*(n+1) and too_big["max_request_bytes"]==262144
    assert too_big["writes_performed"]==0 and m.inspect()==first
    output=[ev for j in range(n) for ev in (row(2*j,0,"90 3c 46"),row(2*j+1,0,"80 3c 00"))]
    print("wire boundary records, request bytes, next refused",n,overhead+36*n,too_big["request_bytes"])
    await apply_checked("max_wire",first,page,insertions[:-1],[*output,last],(0,n,0))

    before,page=await source(details=True)
    p=await preview(note_op(page,change(page,0,velocity=70)))
    key="disconnected"
    pending=await call("changes_apply",plan_id=p["plan_id"],idempotency_key=key)
    assert pending["state"]=="awaiting_confirmation" and review(m.proc.pid)
    m.qa("review")
    m.qa("bind")
    m.bound(True)
    await call("changes_status","BINDING_CHANGED",idempotency_key=key)
    assert not review(m.proc.pid) and m.inspect()==before
    print("disconnect while awaiting approval, read-only rebound; original bytes and manual undo intact")


def check_owner():
    assert __debug__ and os.environ["MARINE_TEST_OWNER"].startswith(("E1 ", "GE1 "))
    assert Path(os.environ["MARINE_TEST_ROOT"]).resolve() == ROOT
    assert Path(os.environ["MARINE_TEST_LOCK"]).read_text("utf8") == os.environ["MARINE_TEST_OWNER"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--old-action", action="store_true")
    args = parser.parse_args()
    check_owner()
    assert args.dll.resolve(strict=True) == ROOT/"build/reaper_marine_read.dll"
    copy = shutil.copyfile

    def fixture(src, dst, *a, **kw):
        result = copy(src, dst, *a, **kw)
        if Path(src) == ROOT/"tests/mcp_fixture.lua":
            path = Path(dst)
            assert path.parents[3] == ROOT/"build" and path.parents[2].name.startswith("MCP-qa-")
            anchor = "local function run(cmd)\n"
            code = '  if cmd:match("^notes ") then return assert(loadfile(root.."../../../tests/mcp_notes.lua"))(cmd:sub(7)) end\n'
            text = path.read_text("utf8")
            assert text.count(anchor) == 1
            path.write_text(text.replace(anchor, anchor+code), "utf8")
        return result

    proc = None
    try:
        with patch.object(shutil, "copyfile", fixture), host(args.reaper, args.dll, None, size=7) as (profile, qa, proc):
            m = Fixture(profile, qa, proc, args.dll)
            asyncio.run(exercise(m, args.baseline, args.old_action))
    finally:
        if proc:
            print("exit PID", proc.pid, proc.poll())
            assert proc.poll() is not None
        check_owner()


if __name__ == "__main__":
    main()
