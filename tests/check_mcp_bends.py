"""Raw MIDI and independent enumeration in a disposable, reviewed REAPER instance."""
import ctypes
from contextlib import AsyncExitStack
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import struct
import sys
import time

import win32gui
import win32process

import check_mcp_notes as n


def check_owner():
    owner = os.environ["MARINE_TEST_OWNER"]
    assert __debug__ and sys.dont_write_bytecode and re.fullmatch(
        r"G?E5 pid=\d+ utc=\S+ suite=\w+ sha=[a-f0-9]{40}", owner)
    assert Path(os.environ["MARINE_TEST_ROOT"]).resolve(strict=True) == n.ROOT
    lock = Path(os.environ["MARINE_TEST_LOCK"]).resolve(strict=True)
    assert lock.name == "REAPER.lock" and lock.read_text("utf8") == owner


def bend(ppq, channel, value, flags=0):
    return ppq, flags, bytes((223+channel, value & 127, value >> 7))


BASE = [*n.PAIR[:5], bend(37, 1, 8192, 0x51), (37, 0, n.CURVE),
        bend(37, 1, 127), bend(37, 2, 8192, 2), bend(38, 16, 0), *n.PAIR[8:]]


def inspect_bends(m, src):
    count = int(m.qa("notes bend native"))
    lines = (m.profile/"bend.output").read_text("ascii").splitlines()
    facts = []
    for i, (ppq, flags, msg) in enumerate(src):
        if len(msg) != 3 or msg[0] >> 4 != 14:
            continue
        tension = struct.unpack_from("<f", src[i+1][2], 8)[0] if flags >> 4 == 5 else 0
        facts.append((ppq, msg[0]-223, msg[1]+128*msg[2], flags & 3, flags >> 4, tension))
    found = [tuple(map(float, line.split(","))) for line in lines]
    assert count == len(facts) and found == facts, (found[:6], facts[:6], count, len(facts))
    return facts


def event_op(page, *changes):
    note = "notes" in page
    kind = "note" if note else "bend"
    events = page["notes" if note else "pitch_bend"]
    field = "velocity" if note else "value14"
    return dict(op="item.edit_notes" if note else "item.edit_pitch_bend",
                edits=[{kind+"_ref": events[i][kind+"_ref"], field: v} for i, v in changes],
                **{k: page["item"][k] for k in ("item_ref", "item_version", kind+"_snapshot")})


def dialog(proc):
    hwnd = n.review(proc.pid)
    edit = win32gui.GetDlgItem(hwnd, 12)
    assert proc.poll() is None and win32process.GetWindowThreadProcessId(edit)[1] == proc.pid
    text = ctypes.create_unicode_buffer(65536)
    assert ctypes.windll.user32.SendMessageW(ctypes.c_void_p(edit), 13, len(text), text) > 0
    return text.value.replace("\r\n", "\n")


async def exercise(m, baseline, old_action):
    if old_action:
        lua = (n.ROOT/"build/old-e1.lua").read_bytes()
        assert hashlib.sha256(lua).hexdigest() == "3ee81bcb4e655e49ce1e488424d95a04a9717b3021fe113ad47475f5cf689607"
        (m.profile/"Scripts/MarineMCP/Read.lua").write_bytes(lua)
    m.qa("bind")
    m.bound(True)
    n.make_audio(m.profile.parent)
    if not (baseline or old_action):
        await readonly(m)
    m.qa("bind")
    m.paths()
    m.qa("review")
    m.bound(False)
    async with AsyncExitStack() as sessions:
        call = await sessions.enter_async_context(n.reviewed_client(m.profile, deck=not (baseline or old_action)))
        info = await call("project_get", full=True)
        ref = info["project_ref"]
        assert info["writes"] and info["confirmation_required"]
        assert ("midi.edit_pitch_bend" in info["features"]) == (not baseline and not old_action)

        async def reconnect():
            nonlocal call, ref
            await call("project_get", "PROJECT_CHANGED")
            m.qa("review")
            m.paths()
            m.qa("review")
            current = m.bound(False)
            call = await sessions.enter_async_context(n.reviewed_client(m.profile, deck=not (baseline or old_action)))
            assert (await call("project_get"))["project_ref"] == current["project_ref"] != ref
            ref = current["project_ref"]
            return call

        async def page(view="items", error=None, **params):
            return await call("timeline_get", error, view=view, project_ref=ref, **params)

        async def preview(*ops, error=None, full=True):
            return await call("changes_preview", error, project_ref=ref, operations=list(ops), full=full)

        async def submit(plan, key, error=None, before=None, accept=True):
            request = dict(plan_id=plan["plan_id"], idempotency_key=key)
            reply = await call("changes_apply", **request)
            assert reply["state"] == "awaiting_confirmation"
            text = dialog(m.proc)
            assert plan["confirmation_text"] in text, (text[:300], plan["confirmation_text"][:300])
            if before:
                before()
            n.decide(m.proc, accept)
            receipt = await call("changes_status", error, idempotency_key=key, full=True)
            assert all(request[k] == receipt[k] for k in request)
            if not error:
                state = m.qa("state")
                brief = await call("changes_apply", **request)
                assert brief == await call("changes_status", idempotency_key=key)
                assert state == m.qa("state") and brief["state"] == receipt["state"] == "applied"
            print(key, "window", text[:200], "receipt", {k: receipt[k] for k in (
                "state", "error", "writes_performed", "failed_step", "restored_steps", "remaining_steps") if k in receipt})
            return receipt

        before = m.seed(BASE)
        print("raw before", n.printable(BASE), "native", inspect_bends(m, BASE), "notes", before[7])
        target = dict(item_ref=(await page())["items"][0]["item_ref"])
        notes = await page("notes", **target, note_refs=True)
        cc = await page("cc", **target)
        print("legacy notes/cc", notes["notes"], cc["cc"])
        assert len(notes["notes"]) == 2 and cc["cc"] == [dict(n.CC, channel=1, value=41)]
        if baseline or old_action:
            await page("pitch_bend", "invalid", **target)
            await page("notes", "invalid", **target, start_ppq=10, end_ppq=11)
            await page("notes", "invalid", **target, channel=2)
            stamp = notes["item"]["note_snapshot"]
            op = dict(op="item.edit_pitch_bend", **target, item_version=notes["item"]["item_version"],
                      bend_snapshot=stamp, edits=[dict(bend_ref="b"+stamp[1:]+"_"+"0"*34, value14=16383)])
            refused = await preview(op, error="invalid")
            assert refused["error"] == ("BAD_QUERY" if old_action else "INVALID_ARGUMENTS")
            assert refused["writes_performed"] == 0
            print("unknown views and filters rejected, bend operation refused", refused)
        plans = [await preview(event_op(notes, pair)) for pair in [(0, 70), (1, 40), (0, 71)]]
        assert len({p["plan_id"] for p in plans}) == 3
        pairs = [await preview(event_op(notes, (0, x), (1, y))) for x, y in [(70, 40), (71, 40), (70, 41)]]
        again = await preview(event_op(notes, (0, 70), (1, 40)))
        for field in ("confirmation_text", "changes"):
            print(field, [p[field] for p in plans])
            assert len({json.dumps(p[field], sort_keys=True) for p in plans}) == (1 if baseline or old_action else 3)
            assert len({json.dumps(p[field], sort_keys=True) for p in pairs}) == (1 if baseline or old_action else 3)
            assert pairs[0][field] == again[field]
        if not (baseline or old_action):
            assert all(s in plans[0]["confirmation_text"] for s in ("通道 1", "PPQ 0", "力度 80", "力度 70"))
            assert "PPQ 0–240" in pairs[0]["confirmation_text"]
        assert m.inspect() == before
        await submit(plans[0], "noteA70")
        after = m.expect([n.A70, *BASE[1:]], before)
        print("first plan actually changed velocity 80 to 70", after[7])
        m.history(before, after)
        before = m.seed(BASE)
        item = (await page())["items"][0]
        op = dict(op="item.edit", cc=[n.CC], **{k: item[k] for k in ("item_ref", "item_version")})
        await submit(await preview(op), "legacyCC")
        after = m.expect([*BASE[:3], n.row(37, 0x50, "b0 0b 2a"), *BASE[4:]], before)
        assert inspect_bends(m, BASE)
        m.history(before, after)
        await batch_limits(m, page, preview, submit, legacy=baseline or old_action)
        if not (baseline or old_action):
            await aliases(m, page, preview, submit)
            await current(m, page, preview, submit, call, reconnect)
    m.qa("save")
    m.qa("exit")
    assert m.proc.wait(timeout=8) == 0


async def readonly(m):
    before = m.seed(BASE)
    params = n.StdioServerParameters(command=sys.executable,
                                    args=["-B", str(n.ROOT/"src/mcp/server.py"), "--profile", str(m.profile)])
    async with n.stdio_client(params) as (read, write), n.ClientSession(read, write) as client:
        await client.initialize()
        catalog = (await client.list_tools()).tools
        n.check_bound_tools(catalog)
        assert all(t.name != "marine_changes_apply" for t in catalog)
        info = (await client.call_tool("marine_project_get", {"full": True})).structuredContent
        assert "midi.edit_pitch_bend" in info["features"] and info["read_only"] and not info["writes"]
        ref = dict(project_ref=info["project_ref"])
        items = (await client.call_tool("marine_timeline_get", ref)).structuredContent
        args = dict(ref, view="pitch_bend", item_ref=items["items"][0]["item_ref"], channel=16)
        page = (await client.call_tool("marine_timeline_get", args)).structuredContent
        assert page["total"] == 1 and page["pitch_bend"][0]["value14"] == 0
        proposal = dict(ref, operations=[event_op(page, (0, 127))])
        plan = (await client.call_tool("marine_changes_preview", proposal)).structuredContent
        assert plan["state"] == "previewed" and "plan_id" not in plan and plan["writes_performed"] == 0
        assert before == m.inspect()
        print("read-only tools", len(catalog), "bend read and preview, no apply or writes")


async def current(m, page, preview, submit, call, reconnect):
    async def seed(src=BASE, ppq=960, **kwargs):
        before = m.seed(src, ppq)
        item = (await page())["items"][0]
        result = await page("pitch_bend", item_ref=item["item_ref"], **kwargs)
        assert result["item"]["item_version"] == item["item_version"]
        return before, result

    async def pages(first, **opts):
        points = first["pitch_bend"].copy()
        current = first
        size = n.size(first)
        while "next_cursor" in current:
            current = await page("pitch_bend", cursor=current["next_cursor"], item_ref=first["item"]["item_ref"], **opts)
            assert current["item"] == first["item"]
            points.extend(current["pitch_bend"])
            size += n.size(current)
        assert first["total"] == len(points)
        return dict(first, pitch_bend=points), size

    before, all_data = await seed()
    rows = all_data["pitch_bend"]
    for x, fact in zip(rows, inspect_bends(m, BASE), strict=True):
        assert (x["ppq"], x["channel"], x["value14"], x["flags"] & 3, x["flags"] >> 4, x.get("tension", 0)) == fact
        assert x["selected"] == bool(fact[3] & 1) and x["muted"] == bool(fact[3] & 2)
    item = dict(item_ref=all_data["item"]["item_ref"])
    for view in ("pitch_bend", "notes"):
        args = dict(**item, start_ppq=37, end_ppq=38, channel=1)
        result = await page(view, **args)
        assert result[view] == (rows[:2] if view == "pitch_bend" else [])
        assert result["item"]["ppq_origin"] == result["item"]["start_qn"] == 0
        assert result["item"]["ppq_per_qn"] == 960
        for invalid in (dict(start_ppq=0), dict(end_ppq=38), dict(start_ppq=37, end_ppq=37),
                        dict(channel=0), dict(channel=17), dict(channel=True), dict(start_ppq=True, end_ppq=20)):
            await page(view, "invalid", **item, **invalid)
    await page("cc", "invalid", **item, channel=1)
    assert (await preview(event_op(all_data, (0, 8192))))["state"] == "already_satisfied"
    await preview(event_op(all_data, (0, 0), (0, 1)), error="DUPLICATE_BEND")
    for value in (-1, 16384, 1.25, True):
        await preview(event_op(all_data, (0, value)), error="invalid")
    plans = [await preview(event_op(all_data, pair)) for pair in [(0, 16383), (1, 16383), (0, 16382)]]
    retry = await preview(event_op(all_data, (0, 16383)))
    for field in ("confirmation_text", "changes"):
        assert retry[field] == plans[0][field]
        assert len({json.dumps(p[field], sort_keys=True) for p in plans}) == 3
    for literal in ("通道 1", "PPQ 37", "8192", "16383"):
        assert literal in plans[0]["confirmation_text"]
    assert m.inspect() == before
    await submit(plans[1], "decline", "USER_DECLINED", accept=False)
    await call("changes_apply", "IDEMPOTENCY_CONFLICT", plan_id=plans[0]["plan_id"], idempotency_key="decline")
    assert before == m.inspect()
    receipt = await submit(plans[0], "center_max")
    verified = receipt["verified"][0]
    assert verified["op"] == "item.edit_pitch_bend" and verified["bends_updated"] == 1
    assert verified["event_summary"] == plans[0]["changes"][0]["event_summary"]
    target = [*BASE[:5], bend(37, 1, 16383, 0x51), *BASE[6:]]
    after = m.expect(target, before)
    inspect_bends(m, target)
    print("first readback", n.printable(target))
    m.history(before, after)
    await windows(m, page, preview, submit, seed)
    await ownership(m, page, preview, submit, seed)
    call = await native_history(m, page, preview, submit, seed, reconnect)
    await sizes(m, page, preview, submit, seed, pages)
    before, data = await seed()
    plan = await preview(event_op(data, (0, 0)))
    key = "revoked"
    reply = await call("changes_apply", plan_id=plan["plan_id"], idempotency_key=key)
    assert reply["state"] == "awaiting_confirmation" and n.review(m.proc.pid)
    m.qa("review")
    m.qa("bind")
    m.bound(True)
    await call("changes_status", "BINDING_CHANGED", idempotency_key=key)
    assert not n.review(m.proc.pid) and m.inspect() == before
    print("connection revoked during review, no write")


async def windows(m, page, preview, submit, seed):
    notes = [event for i in range(1025) for event in (
        n.row(i*4, 0, "9f 30 50"), n.row(i*4+3, 0, "8f 30 00"))]
    points = [bend(i*4, 16, i) for i in range(127)] + [bend(510, 16, 127), bend(512, 16, 128)]
    src = sorted([*notes, *points], key=lambda x: x[0]) + [n.row(7680, 0, "b0 7b 00")]
    before, bends = await seed(src, 3840, limit=128, channel=16)
    target = dict(item_ref=bends["item"]["item_ref"])
    for view in ("pitch_bend", "notes"):
        args = dict(**target, channel=16, start_ppq=0, end_ppq=7680, limit=128)
        if view == "notes":
            args["note_refs"] = True
        first = await page(view, **args)
        follow = await page(view, **args, cursor=first["next_cursor"])
        assert first["total"] == (129 if view == "pitch_bend" else 1025)
        if view == "pitch_bend":
            assert first[view] == bends[view]
            assert first[view][-1]["ppq"] == 510 and follow[view][0]["ppq"] == 512
            assert first[view][-1]["tick"] == follow[view][0]["tick"] == 128
        else:
            for i in (0, 127, 128, 1024):
                one = await page(view, **dict(args, start_ppq=4*i, end_ppq=4*i+1))
                assert one["total"] == 1 and one[view][0]["start_ppq"] == 4*i
                assert one[view][0]["end_ppq"] == 4*i+3 and one[view][0]["note_ref"]
                if i <= 128:
                    assert one[view][0] == (first if i < 128 else follow)[view][i % 128]
                print("1025 onset", i, "one reply", n.size(one), "bytes, first 128", n.size(first))
            assert not (await page(view, **dict(args, start_ppq=1, end_ppq=3)))[view]
        for change in [dict(channel=1), dict(start_ppq=1), dict(end_ppq=7679)]:
            await page(view, "STALE_CURSOR", **dict(args, cursor=first["next_cursor"], **change))
        m.external([*src[:-2], n.row(4099, 0, "8f 30 2a"), src[-1]])
        await page(view, "STALE_CURSOR", **args, cursor=first["next_cursor"])
        m.external(src)
    m.seed(src, 3840)
    assert m.qa("notes bend mapping") == "ok"
    mapped = (await page())["items"][0]
    same = dict(item_ref=mapped["item_ref"], start_ppq=100, end_ppq=101, channel=16)
    a = await page("pitch_bend", **same)
    b = await page("notes", **same, note_refs=True)
    assert a["pitch_bend"][0]["tick"] == b["notes"][0]["tick"] == 18
    for info in (a["item"], b["item"]):
        assert abs(info["ppq_origin"] - 7.25) < 1e-6 and abs(info["ppq_per_qn"]-4800) < 1e-6
        assert abs(info["start_qn"]*960-389.89) < 1e-6
    await preview(event_op(a, (0, 0)), error="UNSUPPORTED_MIDI_SOURCE")
    print("fractional grid, offset and rate", a["item"], a["pitch_bend"][0]["tick"])
    duplicate = points[:128] + [points[127], src[-1]]
    before, a = await seed(duplicate, 3840, limit=128)
    b = await page("pitch_bend", item_ref=a["item"]["item_ref"], cursor=a["next_cursor"])
    for row in (a["pitch_bend"][-1], b["pitch_bend"][0]):
        assert row["ambiguous"] and "bend_ref" not in row
    assert m.inspect() == before
    overlap = [n.A, n.row(30, 0, "90 3d 3f"), n.A_OFF, n.row(140, 0, "80 3d 00"), n.END]
    before = m.seed(overlap)
    args = dict(item_ref=(await page())["items"][0]["item_ref"], start_ppq=30, end_ppq=31, channel=1)
    hit = await page("notes", **args, note_refs=True)
    assert len(hit["notes"]) == 1 and hit["notes"][0]["ambiguous"] and "note_ref" not in hit["notes"][0]
    assert m.inspect() == before
    print("whole-source duplicate bends and overlap across window detected")


async def ownership(m, page, preview, submit, seed):
    rows = [bend(37, 1, 8192), bend(37, 1, 8193), bend(38, 1, 8191), n.A_OFF, n.B, n.B_OFF, n.END]
    rows = [n.A, *rows]
    new = [n.A, bend(37, 1, 8193), bend(37, 1, 8194), bend(38, 1, 8192), *rows[4:]]
    patch = [(0, 8193), (1, 8194), (2, 8192)]
    for i, req in enumerate(itertools.permutations(patch)):
        before, data = await seed(rows)
        await preview(event_op(data, (0, 8193)), error="AMBIGUOUS_BEND")
        await submit(await preview(event_op(data, *req)), "prefix"+str(i))
        after = m.expect(new, before)
        inspect_bends(m, new)
        if not i:
            m.history(before, after)
    before, data = await seed(rows)
    await submit(await preview(event_op(data, (1, 8192), (0, 8193))), "swap")
    swapped = [n.A, rows[2], rows[1], *rows[3:]]
    m.history(before, m.expect(swapped, before))

    for i, changed in enumerate(([n.A, bend(32, 1, 0), *rows[1:]], swapped)):
        before, data = await seed(rows)
        plan = await preview(event_op(data, (0, 999)))
        await submit(plan, "later"+str(i), "invalid", lambda: m.external(changed))
        m.expect(changed, before)
    for command in ("lock", "group", "loop", "offset", "rate", "shared"):
        before, data = await seed(rows)
        plan = await preview(event_op(data, (0, 999)))
        await submit(plan, "guard_"+command, "invalid", lambda: m.qa("notes "+command))
        assert m.inspect()[0] == before[0]

    def gain(data):
        return dict(op="track.set_gain", track_ref=data["item"]["track_ref"], delta_db=-1)

    for frozen in (False, True):
        before, data = await seed(rows)
        flag = str(int(frozen))
        code = """
local native,changedPeer=r,false
local r=setmetatable({},{__index=native})
function r.GetItemStateChunk(it,...)
  if FREEZE and changedPeer and it==native.GetTrackMediaItem(native.GetTrack(0,5),0) then
    local f=assert(io.open(native.GetResourcePath().."/target.chunk","rb"))
    local text=f:read("a")
    f:close()
    local witness=assert(io.open(native.GetResourcePath().."/frozen","w"))
    witness:write("exact");witness:close()
    return true,text
  end
  return native.GetItemStateChunk(it,...)
end
function r.MIDI_SetAllEvts(...)
  local f=assert(io.open(native.GetResourcePath().."/unexpected","w"))
  f:close()
  return native.MIDI_SetAllEvts(...)
end""".replace("FREEZE", str(frozen).lower())
        insert = """
if i==1 then
  local root=r.GetResourcePath().."/"
  local ok,detail=pcall(assert(loadfile(root.."../../../tests/mcp_notes.lua")),"during")
  local f=assert(io.open(root.."joined","w"));f:write("JOIN "..tostring(detail));f:close()
  assert(ok)
  changedPeer=true
end""".replace("JOIN", flag)
        with m.fault(code, "local renderCopy=false"), m.fault(insert):
            plan = await preview(gain(data), event_op(data, (0, 777)))
            receipt = await submit(plan, "joined"+flag, "invalid")
        joined = (m.profile/"joined").read_text("utf8")
        print("inside setter", joined)
        assert joined.startswith(flag+" active=audio inactive=midi same_pool=true") and not (m.profile/"unexpected").exists(), joined
        assert (m.profile/"frozen").exists() == frozen
        assert receipt["state"] == "rolled_back" and receipt["restored_steps"] == [1]
        assert receipt["error"] == "SHARED_MIDI_SOURCE" and receipt["failed_step"] == 2
        assert m.inspect()[0] == before[0]

    foreign = {
        "equal_failure": new,
        "clean_later": new,
        "first": [n.A, bend(37, 1, 8193), rows[2], new[3], *rows[4:]],
        "later": [n.row(0, 1, "90 3d 63"), *new[1:]],
        "successful_later": [n.row(0, 1, "90 3d 63"), *new[1:]],
        "double_fault": [n.row(0, 1, "90 3d 63"), *new[1:]],
        "target": [n.A, bend(37, 1, 33), *new[2:]],
        "release": [*new[:4], n.row(120, 1, "80 3d 42"), *new[5:]],
        "companion": [*new[:3], bend(38, 1, 8192, 0x50), (38, 0, n.CURVE[:-4]+struct.pack("<f", .5)), *new[4:]],
    }
    for mode, target in foreign.items():
        source = [*rows[:3], bend(38, 1, 8191, 0x50), (38, 0, n.CURVE), *rows[4:]] if mode == "companion" else rows
        before, data = await seed(source)
        (m.profile/"foreign.input").write_bytes(n.encode(target))
        code = """
local native=r
local r=setmetatable({},{__index=native})
local mode,edited="MODE"
local function foreign()
  local f=assert(io.open(native.GetResourcePath().."/foreign.input","rb"))
  local raw=f:read("a"); f:close()
  return raw
end
function r.MIDI_SetAllEvts(take,raw)
  if edited then return native.MIDI_SetAllEvts(take,raw) end
  edited=take
  if mode:find("later") or mode=="double_fault" then return native.MIDI_SetAllEvts(take,raw) end
  assert(native.MIDI_SetAllEvts(take,foreign()))
  return mode~="equal_failure" and mode~="first"
end
function r.SetMediaTrackInfo_Value(t,k,v)
  if k=="D_VOL" and edited then
    if mode=="successful_later" or mode=="double_fault" then
      if v<1 then assert(native.MIDI_SetAllEvts(edited,foreign()))
      elseif mode=="double_fault" then return false end
      return native.SetMediaTrackInfo_Value(t,k,v)
    end
    if mode=="later" then assert(native.MIDI_SetAllEvts(edited,foreign())) end
    return false
  end
  return native.SetMediaTrackInfo_Value(t,k,v)
end""".replace("MODE", mode)
        with m.fault(code, "local renderCopy=false"):
            plan = await preview(event_op(data, *reversed(patch)), gain(data))
            receipt = await submit(plan, "fault_"+mode, "invalid")
        if mode == "clean_later":
            assert receipt["state"] == "rolled_back" and receipt["restored_steps"] == [2, 1]
            m.expect(rows, before)
        elif mode == "double_fault":
            assert receipt["state"] == "partial" and receipt["remaining_steps"] == [2, 1]
            assert receipt["restored_steps"] == [] and m.qa("notes bend gain") != "1"
            m.expect(target, before)
            m.qa("notes bend reset")
        else:
            assert receipt["state"] == "partial" and receipt["remaining_steps"] == [1]
            assert m.qa("notes bend gain") == "1"
            if mode == "successful_later":
                assert receipt["restored_steps"] == [2]
            m.expect(target, before)
    before, data = await seed(rows)
    done = await submit(await preview(gain(data), event_op(data, *patch)), "combined")
    assert done["writes_performed"] == 2 and len(done["verified"]) == 2
    assert abs(float(m.qa("notes bend gain")) - 10**(-1/20)) < 1e-7
    m.history(before, m.expect(new, before))


async def native_history(m, page, preview, submit, seed, reconnect):
    a = bend(148, 1, 8192, 0x50)
    b = (148, 0, n.CURVE)
    c = (148, 0, n.CURVE[:-4]+struct.pack("<I", 0x3e800001))
    src = [n.A, n.row(148, 1, "80 3d 07"), a, b, a, c, bend(151, 16, 16383), n.row(7680, 0, "b0 7b 00")]
    stable = [n.A, a, b, a, b, src[1], *src[6:]]
    edit = bend(148, 1, 8191, 0x50)
    for native in (True, False):
        before, data = await seed(src, 3840)
        inspect_bends(m, src)
        x, y = data["pitch_bend"][:2]
        assert x["bend_ref"] != y["bend_ref"] and x["tension"] != y["tension"]
        changed = [*src[:4], edit, *src[5:]]
        if native:
            m.external(changed)
        else:
            p, q = [await preview(event_op(data, (i, 8191))) for i in (0, 1)]
            assert p["confirmation_text"] != q["confirmation_text"] and p["changes"] != q["changes"]
            await submit(q, "float32")
        m.expect(changed, before)
        inspect_bends(m, changed)
        m.qa("notes undo")
        print("native" if native else "product", "first undo", n.printable(n.decode(m.inspect()[0])))
        m.expect(stable, before)
        m.qa("notes redo")
        m.expect([*stable[:3], edit, *stable[4:]], before)
    before, data = await seed(src, 3840)
    for i in range(2):
        m.qa("save")
        m.qa("load")
        m.paths()
        call = await reconnect()
        print("reopen", i+1, n.printable(n.decode(m.inspect()[0])))
        m.expect(stable, before)
        inspect_bends(m, stable)
    await preview(event_op(data, (1, 8191)), error="invalid")
    fresh = await page("pitch_bend", item_ref=(await page())["items"][0]["item_ref"])
    await preview(dict(event_op(data, (1, 8191)), item_ref=fresh["item"]["item_ref"],
                       item_version=fresh["item"]["item_version"]), error="STALE_BEND")
    assert all(row["ambiguous"] and "bend_ref" not in row for row in fresh["pitch_bend"][:2])
    m.qa("notes bend manual")
    before = m.expect(stable)
    await submit(await preview(event_op(fresh, (2, 16382))), "stable")
    after = m.expect([*stable[:-2], bend(151, 16, 16382), stable[-1]], before)
    m.history(before, after)
    return call


async def sizes(m, page, preview, submit, seed, pages):
    for count in (128, 129, 426, 427, 1025, 4096, 60129):
        src = [bend(i*8+3, i%16+1, i%16384) for i in range(count)]
        src.append(n.row(8*(count+1), 0, "b0 7b 00"))
        single = count > 4096
        opts = dict(start_ppq=src[-2][0], end_ppq=src[-2][0]+1) if single else {}
        before, first = await seed(src, 3840, limit=128, **opts)
        start = time.monotonic()
        full, size = await pages(first, limit=128, **opts)
        loaded = time.monotonic()
        points = full["pitch_bend"]
        assert len(points) == (1 if single else count)
        desired = [16383-x["value14"] for x in points]
        if count == 129:
            desired[:4] = [8192, 0, 127, 128]
        pairs = list(enumerate(desired))[::-1]
        op = event_op(full, *pairs)
        header = f"batch e,{op['item_ref']},{op['item_version']},bend,{op['bend_snapshot']},"
        wire = len(header)+33+38*len(points)
        if count == 4096:
            middle = pairs.copy()
            middle[2048] = (2047, desired[2047]-1)
            other = await preview(event_op(full, *middle))
            await preview(op, op, error="CC_BATCH_TOO_LARGE")
            item = (await page())["items"][1]
            note = await page("notes", note_refs=True, item_ref=item["item_ref"])
            many = event_op(note, (0, 77))
            many["edits"] *= 4096
            refused = await preview(op, many, error="BATCH_TOO_LARGE")
            assert refused["request_bytes"] > refused["max_request_bytes"] == 262144 and refused["writes_performed"] == 0
            print("mixed MIDI rejected", refused["request_bytes"], "max", refused["max_request_bytes"])
        t = time.monotonic()
        plan = await preview(op)
        prepared = time.monotonic()
        assert before == m.inspect() and n.size(plan) < 5000
        if count == 4096:
            assert plan["confirmation_text"] != other["confirmation_text"] and plan["changes"] != other["changes"]
        receipt = await submit(plan, "bulk"+str(count))
        done = time.monotonic()
        assert receipt["verified"][0]["bends_updated"] == len(points)
        target = src.copy()
        for idx, value in pairs:
            row = points[idx]
            target[count-1 if single else idx] = bend(row["ppq"], row["channel"], value)
        after = m.expect(target, before)
        inspect_bends(m, target)
        post, readback = await pages(await page("pitch_bend", item_ref=op["item_ref"], limit=128, **opts), limit=128, **opts)
        assert [r["value14"] for r in post["pitch_bend"]] == desired
        print("points/raw bytes/changed/pages/read bytes/op JSON/wire/plan/receipt/readback", count,
              len(before[0]), len(points), (len(points)+127)//128, size, n.size(op), wire, n.size(plan),
              n.size(receipt), readback, "seconds additional pages / preview / submit+review+replay / raw+native+readback",
              [round(s, 3) for s in (loaded-start, prepared-t, done-prepared, time.monotonic()-done)])
        if count in (129, 4096, 60129):
            m.history(before, after)


async def batch_limits(m, page, preview, submit, *, legacy):
    before = m.seed(BASE)
    assert m.qa("notes bend many") == "ok"
    m.qa("notes bend manual")
    items = (await page())["items"][2:]
    assert len(items) == 32
    ops = [event_op(await page("notes", note_refs=True, item_ref=item["item_ref"]), (0, 70)) for item in items]
    plan = await preview(*ops)
    size = len(plan["confirmation_text"].encode())
    print("32 event items; confirmation / preview bytes", size, n.size(plan))
    assert len(plan["changes"]) == 32 and size <= 64000 and n.size(plan) <= 524288
    decoder = json.JSONDecoder()
    for line, item in zip(plan["confirmation_text"].splitlines(), items, strict=True):
        assert line.startswith("#7 ")
        track_name, end = decoder.raw_decode(line, 3)
        assert track_name == "T"+'"'*158
        stamp = format(item["start_ms"], ".3f")
        middle = " / " if legacy else f" · ms={stamp} / "
        assert line.startswith(middle, end)
        title, end = decoder.raw_decode(line, end + len(middle))
        assert title == item["name"]
        assert line.startswith((f" · {stamp} ms" if legacy else "") + " · 音符修改 ", end)

    def check(rows):
        assert m.qa("notes bend read32") == "ok"
        assert (m.profile/"batches.output").read_bytes() == n.encode(rows)*32
        m.expect(BASE, before)

    check(BASE)
    receipt = await submit(plan, "batch32")
    assert len(receipt["verified"]) == 32 and n.size(receipt) <= 524288
    print("32 verified, full receipt bytes", n.size(receipt))
    changed = [n.A70, *BASE[1:]]
    check(changed)
    for action, expected, level in [("undo", BASE, .625), ("undo", BASE, 1), ("redo", BASE, .625), ("redo", changed, .625)]:
        m.qa("notes "+action)
        check(expected)
        assert m.inspect()[2] == level
    print("32 sources and two neighbors exact, double undo and redo")
    before = m.seed(BASE)
    m.qa("notes bend many")
    m.qa("notes bend manual")
    items = (await page())["items"]
    short = await page("notes", note_refs=True, item_ref=items[0]["item_ref"])
    names = ["N"*103 + '"\\u000a' + f"{i:02d}" for i in range(31)]
    other = [dict(op="item.edit", name=name, item_ref=item["item_ref"], item_version=item["item_version"])
             for name, item in zip(names, items[2:33], strict=True)]
    plan = await preview(event_op(short, (0, 70)), *other)
    text = plan["confirmation_text"]
    print("mixed one short note and 31 item renames, confirmation / preview bytes", len(text.encode()), n.size(plan))
    assert len(text.encode()) <= 64000 and len(text.splitlines()) == 32 and text.count("改名") == 31
    assert [json.loads(line.split("改名 ")[1]) for line in text.splitlines()[1:]] == names
    assert [c["name"] for c in plan["changes"][1:]] == names
    check(BASE)
    receipt = await submit(plan, "mixed32")
    assert len(receipt["verified"]) == 32 and n.size(receipt) <= 524288
    print("mixed 32 verified, full receipt bytes", n.size(receipt))
    after = m.expect(changed, before)
    assert [x["name"] for x in (await page())["items"][2:33]] == names
    m.history(before, after)


async def aliases(m, page, preview, submit):
    before = m.seed(BASE)
    m.qa("notes bend long")
    m.qa("notes bend manual")
    listed = (await page())["items"][2:]
    assert len(listed) == 32 and all(row["name"].endswith("海"*550) for row in listed)
    ops = [event_op(await page("notes", item_ref=row["item_ref"], note_refs=True), (0, 70)) for row in listed]
    p = await preview(*ops)
    print("long names, confirmation / full preview bytes", len(p["confirmation_text"].encode()), n.size(p))
    for line, row, change in zip(p["confirmation_text"].splitlines(), listed, p["changes"], strict=True):
        assert row["item_ref"] in line and "原名已省略" in line and "力度 70" in line
        assert change["before"]["name"] == row["name"]
    await submit(p, "long32")
    m.qa("notes bend read32")
    assert (m.profile/"batches.output").read_bytes() == n.encode([n.A70, *BASE[1:]])*32
    m.expect(BASE, before)
    for view in ("notes", "pitch_bend"):
        before = m.seed(BASE)
        m.qa("notes bend aliases")
        m.qa("notes bend manual")
        listed = (await page())["items"][2:]
        assert len(listed) == len({x["item_ref"] for x in listed}) == 32
        assert {x["name"] for x in listed} == {"同名"} and {x["start_tick"] for x in listed} == {0}
        note = view == "notes"
        opts = dict(note_refs=True) if note else {}
        ops = []
        for index in (0, 31):
            data = await page(view, item_ref=listed[index]["item_ref"], **opts)
            ops.append(event_op(data, (0, 70 if note else 16383)))
        first, last, again = [await preview(op) for op in (*ops, ops[1])]
        for field in ("confirmation_text", "changes"):
            assert first[field] != last[field] == again[field]
        for p, op in zip((first, last), ops):
            suffix = op["item_ref"][-8:]
            print(view, "32 aliases", suffix, p["confirmation_text"])
            assert suffix in p["confirmation_text"] and suffix in p["changes"][0]["event_summary"]
        await submit(first, view+"_other", "USER_DECLINED", accept=False)
        done = await submit(last, view+"_last")
        assert done["verified"][0]["item_ref"] == listed[-1]["item_ref"]
        expected = [n.A70, *BASE[1:]] if note else [*BASE[:5], bend(37, 1, 16383, 0x51), *BASE[6:]]
        for action, target in ((None, expected), ("undo", BASE), ("undo", BASE), ("redo", BASE), ("redo", expected)):
            if action:
                m.qa("notes "+action)
            m.qa("notes bend read32")
            assert (m.profile/"batches.output").read_bytes() == n.encode(BASE)*31+n.encode(target)
            m.expect(BASE, before)
            assert [x["item_ref"] for x in (await page())["items"][2:]] == [x["item_ref"] for x in listed]


if __name__ == "__main__":
    n.check_owner, n.exercise = check_owner, exercise
    n.main()
