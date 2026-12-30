"""E6. Only run from the card's locked, isolated QA desktop using the notes fixture."""
from contextlib import AsyncExitStack
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import time
from types import SimpleNamespace

import check_mcp_bends as b
import check_mcp_notes as n

EMPTY = [n.A, *n.EXTRA[:4], n.A_OFF, n.B, n.B_OFF, n.END]
VALUES = (0, 127, 128, 8191, 8192, 8193, 16383)


def addition(ppq, channel, value, linear=False):
    return dict(insert=True, ppq=ppq, channel=channel, value14=value, shape="linear" if linear else "hold")


def edit(page, *edits):
    return dict(b.event_op(page), edits=list(edits))


def clip(track, **opts):
    return dict(op="item.insert_midi", name="E6", start_tick=5760, length_ticks=1920,
                notes=[dict(tick=0, duration=15, pitch=49, velocity=70),
                       dict(tick=15, duration=30, pitch=49, velocity=80)],
                track_ref=track, **opts)


def initial():
    return [dict(tick=k, channel=c, value14=v, shape=s)
            for k, c, v, s in [(1919, 16, 16383, "linear"), (0, 2, 0, "hold"), (15, 1, 8193, "linear")]]


def checked(rows, expected):
    observed = [(v["ppq"], v["flags"], v["channel"], v["value14"], v["shape"]) for v in rows]
    desired = [(at, f, msg[0]-223, msg[1]+128*msg[2], f >> 4)
               for at, f, msg in expected if msg and msg[0] >> 4 == 14]
    assert observed == desired, (observed[:10], desired[:10], len(rows), len(desired))
    assert len({v["bend_ref"] for v in rows}) == len(rows)


async def insert_cases(m, seed, page, preview, submit):
    before, data = await seed()
    assert not data["pitch_bend"]
    one = addition(7, 2, 8193, True)
    op = edit(data, one)
    gain = dict(op="track.set_gain", track_ref=data["item"]["track_ref"], delta_db=-1)
    await preview(gain, op, op, error="DUPLICATE_OPERATION")
    await preview(gain, edit(data, one, one), error="DUPLICATE_BEND")
    await preview(gain, edit(data, dict(one, ppq=1920)), error="INVALID_BEND")
    await preview(edit(data, dict(one, ppq=1921)), error="INVALID_BEND")
    await preview(edit(data, dict(one, shape="bezier")), error="INVALID_ARGUMENTS")
    assert m.inspect() == before
    print("empty physical before", n.printable(EMPTY))
    assert not b.inspect_bends(m, EMPTY)
    plan = await preview(gain, op)
    assert m.inspect() == before
    receipt = await submit(plan, "one")
    row = receipt["verified"][1]
    assert row["op"] == op["op"] and row["bends_inserted"] == 1 and row["bends_updated"] == 0
    expected = [n.A, b.bend(7, 2, 8193, 16), *EMPTY[1:]]
    after = m.expect(expected, before)
    print("physical after", n.printable(expected), "native", b.inspect_bends(m, expected))
    post = await page("pitch_bend", item_ref=op["item_ref"])
    checked(post["pitch_bend"], expected)
    assert post["item"]["item_version"] != op["item_version"]
    await preview(op, error="ITEM_CHANGED")
    await preview(dict(op, item_version=post["item"]["item_version"]), error="STALE_BEND")
    await preview(edit(post, one), error="AMBIGUOUS_BEND")
    assert m.inspect() == after
    m.history(before, after)
    m.qa("notes bend reset")

    # A physical handoff, two adjacent CCBZ and a pre-existing edited point.
    ctrl = n.row(120, 0x50, "b0 0b 29")
    curve = (120, 0, n.CURVE)
    old = b.bend(120, 4, 8193, 0x53)
    on, off = n.row(120, 0, "90 3d 4f"), n.row(250, 0, "80 3d 27")
    src = [n.A, ctrl, curve, old, curve, n.A_OFF, on, off, n.END]
    before, p = await seed(src, 3840)
    change = b.event_op(p, (0, 8192))["edits"][0]
    pts = [addition(120, c, v, c == 16) for c, v in [(16, 128), (2, 8193), (1, 127)]]
    group = [addition(1919, 16, 16383), *pts[:2], change, pts[2], addition(0, 1, 0)]
    plans = [await preview(edit(p, *edits)) for edits in (
        group, [group[0], pts[1], pts[0], *group[3:]],
        [*group[:2], dict(pts[1], value14=8192), *group[3:]],
        [*group[:2], dict(pts[1], shape="linear"), *group[3:]],
        [*group[:3], dict(change, value14=8191), *group[4:]], group)]
    for key in ("confirmation_text", "changes"):
        assert plans[0][key] == plans[-1][key]
        assert len({json.dumps(x[key], sort_keys=True) for x in plans}) == 5
    r = await submit(plans[-1], "mixed")
    out = r["verified"][0]
    assert out["bends_inserted"] == 5 and out["bends_updated"] == 1
    expected = [b.bend(0, 1, 0), n.A, ctrl, curve, b.bend(120, 4, 8192, 0x53), curve,
                b.bend(120, 16, 128, 16), b.bend(120, 2, 8193), b.bend(120, 1, 127),
                n.A_OFF, on, off, b.bend(1919, 16, 16383), n.END]
    after = m.expect(expected, before)
    print("same time", n.printable(expected), b.inspect_bends(m, expected))
    post = await page("pitch_bend", item_ref=out["item_ref"])
    checked(post["pitch_bend"], expected)
    assert (await page("cc", item_ref=out["item_ref"]))["total"] == 1
    m.history(before, after)
    before, p = await seed([n.A, b.bend(37, 2, 127), n.A_OFF, n.END])
    old = b.event_op(p, (0, 128))["edits"][0]
    await preview(edit(p, addition(37, 2, 128), old), error="AMBIGUOUS_BEND")
    tie = edit(p, addition(37, 2, 8193, True), old, addition(37, 2, 127))
    await submit(await preview(tie), "reuseSlot")
    tied = [n.A, b.bend(37, 2, 128), b.bend(37, 2, 8193, 16), b.bend(37, 2, 127), n.A_OFF, n.END]
    after = m.expect(tied, before)
    checked((await page("pitch_bend", item_ref=tie["item_ref"]))["pitch_bend"], tied)
    m.history(before, after)


def third(m):
    m.qa("notes third")
    return (m.profile/"third.output").read_bytes()


async def clip_cases(m, seed, page, preview, submit):
    for i, cc in enumerate([False, True, True, False]):
        before, p = await seed()
        opts = {"cc": [dict(tick=15, controller=11, value=42)]} if cc else {}
        if i>=2:
            opts["transpose_semitones"] = -2
        op = clip(p["item"]["track_ref"], pitch_bend=initial(), **opts)
        plans = [await preview(dict(op, pitch_bend=points)) for points in (
            initial(), [initial()[0], dict(initial()[1], value14=1), initial()[2]],
            [initial()[0], dict(initial()[1], shape="linear"), initial()[2]])]
        for key in ("confirmation_text", "changes"):
            assert len({json.dumps(x[key], sort_keys=True) for x in plans}) == 3
        await preview(dict(op, pitch_bend=[dict(initial()[0], tick=1920)]), error="INVALID_BEND")
        assert m.inspect() == before
        result = await submit(plans[0], "clip"+str(i))
        item = result["verified"][0]
        assert item["op"] == op["op"] and item["bends_inserted"] == 3
        expected = [b.bend(0, 2, 0), n.row(0, 0, "90 31 46")]
        if cc:
            expected.append(n.row(15, 0, "b0 0b 2a"))
        expected += [b.bend(15, 1, 8193, 16), n.row(15, 0, "80 31 00"), n.row(15, 0, "90 31 50"),
                     n.row(45, 0, "80 31 00"), b.bend(1919, 16, 16383, 16), n.END]
        got = third(m)
        print("clip raw", n.printable(n.decode(got)))
        assert got == n.encode(expected)
        assert stats(m, True)[3:5] == [3, int(cc)]
        native = SimpleNamespace(profile=m.profile, qa=lambda _: m.qa("notes bend third"))
        print("clip native", b.inspect_bends(native, expected))
        target = dict(item_ref=item["item_ref"])
        result = await page("pitch_bend", **target)
        checked(result["pitch_bend"], expected)
        assert result["item"]["transpose_semitones"] == opts.get("transpose_semitones", 0)
        assert (await page("cc", **target))["total"] == int(cc)
        assert [x["velocity"] for x in (await page("notes", **target))["notes"]] == [70, 80]
        for k, command in enumerate(("undo", "undo", "redo", "redo")):
            m.qa("notes "+command)
            state = m.inspect(created=k==3)
            assert state[0] == before[0] and state[2] == (1 if k==1 else .625)
            if k == 3:
                assert third(m) == got
            print("clip", command, state[2:5])


async def dense(m, seed, page, preview, submit):
    for total in (259, 675, 676, 1025, 60129):
        end = total*8+1
        cc = n.row(183, 0, "b0 0b 22")
        src = [n.A, n.A_OFF, cc, n.row(end, 0, "b0 7b 00")]
        before, p = await seed(src, 3840)
        ref = p["item"]["item_ref"]
        reads = requested = plans = replies = pages = wire = 0
        start = time.monotonic()
        for base in range(0, total, 4096):
            finish = min(base+4096, total)
            ps = [(i*8+8, (1, 2, 16)[i%3] if i < 21 else i%16+1,
                   VALUES[i//3] if i < 21 else i%16384, i%2) for i in range(base, finish)]
            ps[-1] = (*ps[-1][:2], 16383, 1)
            if base == 0:
                ps[0] = (0, 1, 0, 0)
            q = edit(p, *(addition(*point) for point in reversed(ps)))
            header = f"batch e,{ref},{q['item_version']},bend,{q['bend_snapshot']},pb,,-"
            length = len(header)+33+24*len(ps)
            requested += n.size(q)
            wire += length
            if total == 60129 and not base:
                track = p["item"]["track_ref"]
                await preview(q, dict(op="item.edit", item_ref=ref, item_version=q["item_version"], cc=[n.CC]),
                              error="CC_BATCH_TOO_LARGE")
                notes = [dict(tick=i*2, duration=1, pitch=50, velocity=68) for i in range(8192)]
                count = 4080
                part = edit(p, *q["edits"][:count])
                for size in (262143, 262144, 262145):
                    at = 384000
                    def remaining():
                        clip_header = f" M,{track},{at},16384,,"
                        return size-33-len(header)-24*count-len(clip_header)-20*len(notes)
                    if remaining()%2:
                        at *= 10
                    assert 2 <= remaining() <= 256 and remaining()%2 == 0
                    new = dict(op="item.insert_midi", track_ref=track, start_tick=at,
                               length_ticks=16384, name="w"*(remaining()//2), notes=notes)
                    result = await preview(part, new, error="BATCH_TOO_LARGE" if size>262144 else None)
                    if size>262144:
                        assert result["request_bytes"] == size
                    print("wire boundary", size, result["state"])
            plan = await preview(q)
            assert m.inspect() == before
            r = await submit(plan, "bulk%d_%d" % (total, base))
            plans += n.size(plan)
            replies += n.size(r)
            assert r["verified"][0]["bends_inserted"] == len(ps)
            # Keep controls before note endpoints. No coincident controller
            # is present in this fixture except the separate end marker.
            src = sorted([*(b.bend(at, ch, v, s*16) for at, ch, v, s in ps), *src], key=lambda x: x[0])
            after = m.expect(src, before)
            assert len(b.inspect_bends(m, src)) == finish
            window = dict(item_ref=ref, start_ppq=ps[0][0], end_ppq=ps[-1][0]+1, limit=128)
            rows = []
            while True:
                part = await page("pitch_bend", **window)
                if rows:
                    assert part["item"]["bend_snapshot"] == p["item"]["bend_snapshot"]
                else:
                    assert part["item"]["bend_snapshot"] != q["bend_snapshot"]
                    assert part["item"]["item_version"] != q["item_version"]
                    p = part
                pages += 1
                reads += n.size(part)
                rows.extend(part["pitch_bend"])
                if "next_cursor" not in part:
                    break
                window["cursor"] = part["next_cursor"]
            checked(rows, [b.bend(a, c, v, s*16) for a, c, v, s in ps])
            assert (await page("cc", item_ref=ref))["total"] == 1
            print("verified", base, finish, "wire", length, "raw", len(after[0]), "sha256",
                  hashlib.sha256(after[0]).hexdigest(), "seconds cumulative", round(time.monotonic()-start, 3))
            if base == 0:
                await preview(q, error="ITEM_CHANGED")
                m.history(before, after)
            before = after
        print("total/batches/pages/op_json/wire/plan/receipt/paged_json/seconds", total, (total+4095)//4096,
              pages, requested, wire, plans, replies, reads, round(time.monotonic()-start, 3))


def stats(m, third=False):
    data = m.qa("notes bend " + ("thirdstats" if third else "stats")).split("|")
    raw = (m.profile/"bend.chunk").read_bytes()
    values = list(map(int, data[:-1]))
    assert values[-2] == len(raw)
    print("native notes/CC/text/bends/plain/mode/chunk_ok/chunk_bytes/raw_bytes/last_CC", *values, data[-1])
    if len(raw) < 1400:
        print("source chunk", raw.partition(b"POOLEDEVTS")[2].partition(b"\n")[2].decode("utf8"))
    return values


async def limits(m, seed, page, preview, submit):
    add = addition(7, 2, 8193, True)
    extra = addition(8, 16, 128)
    for group, count in (("bend", 99999), ("bend", 100000), ("cc", 99999),
                         ("cc", 100000), ("cc", 100001)):
        points = (b.bend(i+131, 1, i%16384) if group=="bend" else n.row(i+131, 0, "b0 0b 01")
                  for i in range(count))
        src = [n.A, n.A_OFF, *points, n.row(count+2048, 0, "b0 7b 00")]
        before, p = await seed(src, start_ppq=7, end_ppq=8)
        assert stats(m)[1] == count and not p["pitch_bend"]
        ref = p["item"]["item_ref"]
        err = "MIDI_UNAVAILABLE" if count>100000 else None
        old = await page("cc", err, item_ref=ref, limit=1)
        if not err:
            assert old["total"] == (count if group=="cc" else 0)
        gain = dict(op="track.set_gain", track_ref=p["item"]["track_ref"], delta_db=-1)
        if not err:
            await preview(gain, edit(p, extra, add), error="MIDI_UNAVAILABLE")
            assert m.qa("notes bend gain") == "1" and m.inspect() == before
        if count == 100000:
            await preview(edit(p, add), gain, error="MIDI_UNAVAILABLE")
            assert m.qa("notes bend gain") == "1" and m.inspect() == before
            continue
        key = group+str(count)
        await submit(await preview(edit(p, add)), key)
        target = [src[0], b.bend(7, 2, 8193, 16), *src[1:]]
        m.expect(target, before)
        assert stats(m)[1] == count+1
        checked((await page("pitch_bend", item_ref=ref, start_ppq=7, end_ppq=8))["pitch_bend"], target[:2])
        post = await page("cc", err, item_ref=ref, limit=1)
        if not err:
            assert post["total"] == old["total"] and post["cc"] == old["cc"]
    for size in (2815312, 2815282):
        src = padded(size, True)
        before, p = await seed(src)
        collected = stats(m)[7]
        assert 4194200 < collected <= 4194304
        gain = dict(op="track.set_gain", track_ref=p["item"]["track_ref"], delta_db=-1)
        await preview(gain, edit(p, add, *(addition(i, 16, 128) for i in range(8, 16))), error="ITEM_UNAVAILABLE")
        assert m.qa("notes bend gain") == "1" and m.inspect() == before
        if collected+23 > 4194304:
            await preview(edit(p, add), error="ITEM_UNAVAILABLE")
            assert m.inspect() == before
        else:
            await submit(await preview(edit(p, add)), "nearLimit")
            target = [src[0], b.bend(7, 2, 8193, 16), *src[1:]]
            after = m.expect(target, before)
            assert stats(m)[7] == collected+23
            checked((await page("pitch_bend", item_ref=p["item"]["item_ref"]))["pitch_bend"], target)
            m.history(before, after)


async def history(m, seed, page, preview, submit, reopen):
    # The host normalizes adjacent float32 tensions upon first history
    # restoration. Check the exact pre-restoration stream independently.
    a = b.bend(148, 1, 8192, 0x50)
    z = (148, 0, n.CURVE)
    ulp = (148, 0, n.CURVE[:-4]+struct.pack("<I", 0x3e800001))
    notes = [n.row(148, 1, "80 3d 07"), n.row(148, 0, "90 3d 3c"), n.row(224, 0, "80 3d 29"), n.END]
    raw = [n.A, a, z, a, ulp, *notes]
    stable = [n.A, a, z, a, z, *notes]
    pt = addition(148, 2, 8193, True)
    def expected(rows):
        return [*rows[:5], b.bend(148, 2, 8193, 16), *rows[5:]]
    before, old = await seed([n.A, notes[0], a, z, *notes[1:]])
    await preview(edit(old, pt), error="UNSUPPORTED_MIDI_SOURCE")
    assert m.inspect() == before
    for native in (True, False):
        before, p = await seed(raw)
        assert p["pitch_bend"][0]["tension"] != p["pitch_bend"][1]["tension"]
        if native:
            m.external(expected(raw))
        else:
            await submit(await preview(edit(p, pt)), "fresh")
        m.expect(expected(raw), before)
        print("first", "native" if native else "product", n.printable(expected(raw)), b.inspect_bends(m, expected(raw)))
        m.qa("notes undo")
        m.expect(stable, before)
        m.qa("notes redo")
        m.expect(expected(stable), before)
        print("restored", n.printable(expected(stable)))
    before, old = await seed(raw)
    for i in range(2):
        await reopen()
        m.expect(stable, before)
        print("stable reopen", i+1, b.inspect_bends(m, stable))
    m.qa("notes bend manual")
    prior = m.expect(stable)
    ref = (await page())["items"][0]["item_ref"]
    p = await page("pitch_bend", item_ref=ref)
    assert all(x["ambiguous"] and "bend_ref" not in x for x in p["pitch_bend"])
    await submit(await preview(edit(p, pt)), "stable")
    target = expected(stable)
    after = m.expect(target, before)
    m.history(prior, after)
    for i in range(2):
        await reopen()
        m.expect(target, before)
        print("after stable reopen", i+1, b.inspect_bends(m, target))
    before, p = await seed()
    track = p["item"]["track_ref"]
    plan = await preview(clip(track, pitch_bend=initial(), cc=[dict(tick=15, controller=11, value=42)]))
    await submit(plan, "initialStable")
    saved = third(m)
    for i in range(2):
        await reopen()
        assert third(m) == saved
        changed = (await page())["items"][2]
        checked((await page("pitch_bend", item_ref=changed["item_ref"]))["pitch_bend"], n.decode(saved))
        print("clip reopen", i+1, n.printable(n.decode(saved)))


async def faults(m, seed, page, preview, submit):
    add = addition(7, 2, 8193, True)
    for cmd in ("lock", "group", "loop", "offset", "rate", "shared"):
        before, p = await seed()
        plan = await preview(edit(p, add))
        result = await submit(plan, "guard_"+cmd, "invalid", lambda: m.qa("notes "+cmd))
        assert result["state"] == "rejected" and not result["writes_performed"]
        assert m.inspect()[0] == before[0]
    src = [n.A, n.A_OFF, n.END]
    before, p = await seed(src)
    other = [n.row(0, 1, "90 3d 63"), n.A_OFF, n.END]
    result = await submit(await preview(edit(p, add)), "stale", "invalid", lambda: m.external(other))
    assert not result["writes_performed"] and m.expect(other)[3] == "Notes external"
    for kind in ("edit", "new", "plain"):
        fresh = kind != "edit"
        for mode in ("partial", "drop", "swap", "decline", "clean", "later", "success"):
            if kind == "plain" and mode not in ("clean", "later"):
                continue
            before, p = await seed(src)
            track = p["item"]["track_ref"]
            gain = dict(op="track.set_gain", track_ref=track, delta_db=-1)
            pts = [addition(0, 16, 127), add, dict(add, ppq=8)]
            op = edit(p, *pts)
            want = [b.bend(0, 16, 127), n.A, b.bend(7, 2, 8193, 16), b.bend(8, 2, 8193, 16), n.A_OFF, n.END]
            if fresh:
                first = [dict(tick=v["ppq"], channel=v["channel"], shape=v["shape"], value14=v["value14"]) for v in pts]
                op = clip(track, pitch_bend=first, cc=[dict(tick=15, controller=11, value=42)])
                want = [want[0], n.row(0, 0, "90 31 46"), *want[2:4], n.row(15, 0, "b0 0b 2a"),
                        n.row(15, 0, "80 31 00"), n.row(15, 0, "90 31 50"), n.row(45, 0, "80 31 00"), n.END]
            bad = want.copy()
            if mode in ("later", "success"):
                bad[6 if fresh else 1] = n.row(15, 0, "90 31 63") if fresh else other[0]
            elif mode == "swap":
                bad[:2] = bad[:2][::-1]
            elif mode in ("partial", "drop"):
                del bad[3]
            if kind == "plain":
                del op["pitch_bend"]
                bad = [e for e in bad if e[2][0] >> 4 != 14]
            (m.profile/"fault.input").write_bytes(n.encode(bad))
            code = """
local native,edited,mode=r,nil,"MODE"
local r=setmetatable({},{__index=native})
local function change()
  local f=assert(io.open(native.GetResourcePath().."/fault.input","rb"))
  local data=f:read("a"); f:close()
  assert(native.MIDI_SetAllEvts(edited,data))
end
function r.MIDI_SetAllEvts(take,raw)
  if edited then return native.MIDI_SetAllEvts(take,raw) end
  edited=take
  if mode=="decline" then return false end
  if mode=="partial" or mode=="drop" or mode=="swap" then change();return mode~="partial" end
  return native.MIDI_SetAllEvts(take,raw)
end
function r.SetMediaTrackInfo_Value(t,k,v)
  if k=="D_VOL" and edited and v<1 then
    if mode=="later" or mode=="success" then change() end
    if mode~="success" then return false end
  end
  return native.SetMediaTrackInfo_Value(t,k,v)
end""".replace("MODE", mode)
            with m.fault(code, "local renderCopy=false"):
                plan = await preview(op, gain)
                result = await submit(plan, kind+mode, "invalid")
            if mode in ("clean", "decline"):
                assert result["state"] == "rolled_back" and result["remaining_steps"] == []
                assert m.inspect()[0] == before[0]
            else:
                assert result["state"] == "partial" and result["remaining_steps"] == [1]
                got = third(m) if fresh else m.inspect()[0]
                assert got == n.encode(bad)
                print("retained", mode, n.printable(n.decode(got)))
            assert m.qa("notes bend gain") == "1"


async def permissions(m, old):
    before = m.seed(EMPTY)
    params = n.StdioServerParameters(command=sys.executable,
                                    args=["-B", str(n.ROOT/"src/mcp/server.py"), "--profile", str(m.profile)])
    async with n.stdio_client(params) as (read, write), n.ClientSession(read, write) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        n.check_bound_tools(tools, deck=not old)
        project = (await client.call_tool("marine_project_get", {"full": True})).structuredContent
        assert ("midi.insert_pitch_bend" in project["features"]) != old
        ref = dict(project_ref=project["project_ref"])
        first = (await client.call_tool("marine_timeline_get", ref)).structuredContent["items"][0]
        page = (await client.call_tool("marine_timeline_get", dict(ref, view="pitch_bend",
                item_ref=first["item_ref"]))).structuredContent
        for op in (edit(page, addition(7, 2, 8193, True)), clip(first["track_ref"], pitch_bend=initial())):
            plan = (await client.call_tool("marine_changes_preview", dict(ref, operations=[op]))).structuredContent
            print("readonly", op["op"], plan.get("state"), plan.get("error"))
            assert "plan_id" not in plan and plan["writes_performed"]==0
            assert plan["state"] == ("rejected" if old else "previewed")
        assert before == m.inspect()


async def grid(m, seed, page, preview, submit, resolution):
    before, p = await seed(EMPTY, resolution)
    track = p["item"]["track_ref"]
    def at(tick, ch=2):
        return dict(tick=tick, channel=ch, value14=8193, shape="linear")
    def example(points):
        return dict(clip(track, pitch_bend=points), start_tick=23040, notes=[
            dict(tick=0, duration=960, pitch=49, velocity=70),
            dict(tick=960, duration=480, pitch=49, velocity=80)])
    if resolution < 960:
        for i, pts in enumerate(([at(1001), at(1000)], [at(1000), at(1001)], [at(1919)])):
            result = await submit(await preview(example(pts)), "unaligned"+str(i), "MIDI_RESOLUTION")
            assert result["state"] == "rolled_back" and result["restored_steps"] == [1]
            assert m.inspect()[0] == before[0] and len((await page())["items"]) == 2
    for i, channels in enumerate(((16, 2), (2, 16))):
        before, p = await seed(EMPTY, resolution)
        await submit(await preview(example([at(960, c) for c in channels])), "ordered"+str(i))
        r = resolution
        expected = [n.row(0, 0, "90 31 46"), *(b.bend(r, c, 8193, 16) for c in channels),
                    n.row(r, 0, "80 31 00"), n.row(r, 0, "90 31 50"), n.row(r*3//2, 0, "80 31 00"),
                    n.row(2*r, 0, "b0 7b 00")]
        print("native grid", r, n.printable(n.decode(third(m))))
        assert n.encode(expected) == third(m)
        item = (await page())["items"][2]
        post = await page("pitch_bend", item_ref=item["item_ref"])
        assert post["item"]["ppq_per_qn"] == resolution
        checked(post["pitch_bend"], expected)


async def exercise(m, suite):
    if suite == "legacy":
        action = (n.ROOT/"build/legacy.lua").read_bytes()
        assert hashlib.sha256(action).hexdigest()=="a56e9b7579759fdc5c84b6f49d1b4554df18aef41f4bcbb1bdd1f2b7766ff41a"
        (m.profile/"Scripts/MarineMCP/Read.lua").write_bytes(action)
    m.qa("bind")
    m.bound(True)
    n.make_audio(m.profile.parent)
    if suite in ("auth", "legacy"):
        await permissions(m, suite=="legacy")
    m.qa("bind")
    m.paths()
    m.qa("review")
    m.bound(False)
    async with AsyncExitStack() as sessions:
        call = await sessions.enter_async_context(n.reviewed_client(m.profile, deck=suite != "legacy"))
        project = await call("project_get", full=True)
        ref = project["project_ref"]
        assert project["writes"] and project["confirmation_required"]
        assert "midi.edit_pitch_bend" in project["features"]
        print("MIDI", [x for x in project["features"] if "midi" in x])

        async def page(view="items", error=None, **params):
            return await call("timeline_get", error, view=view, project_ref=ref, **params)

        async def reopen():
            nonlocal call, ref
            m.qa("save")
            m.qa("load")
            m.paths()
            await call("project_get", "PROJECT_CHANGED")
            m.qa("review")
            m.paths()
            m.qa("review")
            current = m.bound(False)
            call = await sessions.enter_async_context(n.reviewed_client(m.profile, deck=suite != "legacy"))
            assert (await call("project_get"))["project_ref"] == current["project_ref"] != ref
            ref = current["project_ref"]

        async def preview(*ops, error=None, full=True):
            result = await call("changes_preview", error, project_ref=ref, operations=list(ops), full=full)
            assert result.get("writes_performed") == 0
            if error:
                assert result["state"] == "rejected" and "plan_id" not in result
                print("denied", result["error"], result.get("reason"), result.get("request_bytes"))
            return result

        async def submit(plan, key, error=None, before=None, accept=True):
            request = dict(plan_id=plan["plan_id"], idempotency_key=key)
            reply = await call("changes_apply", **request)
            assert reply["state"] == "awaiting_confirmation"
            review = b.dialog(m.proc)
            assert plan["confirmation_text"] in review
            if before:
                before()
            n.decide(m.proc, accept)
            receipt = await call("changes_status", error, idempotency_key=key, full=True)
            assert all(request[k] == receipt[k] for k in request)
            print("review", key, plan["confirmation_text"][:350], "full bytes", n.size(receipt),
                  {k: receipt[k] for k in ("state", "error", "writes_performed", "failed_step",
                                             "restored_steps", "remaining_steps") if k in receipt})
            if not error:
                state = m.qa("state")
                brief = await call("changes_apply", **request)
                assert brief == await call("changes_status", idempotency_key=key)
                assert state == m.qa("state") and brief["state"] == receipt["state"] == "applied"
                for full, small in zip(receipt["verified"], brief["verified"], strict=True):
                    for key in ("item_ref", "item_version", "bends_updated", "bends_inserted", "event_summary"):
                        if key in full:
                            assert full[key] == small[key]
            return receipt

        async def seed(src=EMPTY, ppq=960, **opts):
            before = m.seed(src, ppq)
            item = (await page())["items"][0]
            return before, await page("pitch_bend", item_ref=item["item_ref"], **opts)

        if suite == "base":
            before, original = await seed(b.BASE)
            print("base raw", n.printable(b.BASE), "native", b.inspect_bends(m, b.BASE))
            print("original public", original["pitch_bend"])
            stats(m)
            change = b.event_op(original, (1, 128))
            result = await submit(await preview(change), "existing")
            assert result["verified"][0]["bends_updated"] == 1
            changed = [*b.BASE[:7], b.bend(37, 1, 128), *b.BASE[8:]]
            after = m.expect(changed, before)
            b.inspect_bends(m, changed)
            assert (await page("pitch_bend", item_ref=change["item_ref"]))["pitch_bend"][1]["value14"] == 128
            m.history(before, after)
            before, empty = await seed()
            assert not empty["pitch_bend"]
            print("empty", empty["item"]["bend_snapshot"], n.printable(EMPTY))
            track = empty["item"]["track_ref"]
            ordinary = clip(track, cc=[dict(tick=15, controller=11, value=42)])
            assert (await preview(ordinary))["state"] == "previewed"
            for op in (edit(empty, addition(7, 2, 8193, True)), dict(ordinary, pitch_bend=initial())):
                await preview(op, error="INVALID_ARGUMENTS")
                assert m.inspect() == before
            before, data = await seed()
            after = await submit(await preview(ordinary), "ordinary")
            assert after["verified"][0]["cc_changes"] == 1
            m.qa("notes third")
            print("ordinary initial", n.printable(n.decode((m.profile/"third.output").read_bytes())))
            stats(m, True)
        elif suite == "counter":
            await counter(m)
        elif suite == "pressure":
            await pressure(m)
        elif suite == "insert":
            await insert_cases(m, seed, page, preview, submit)
        elif suite == "clip":
            await clip_cases(m, seed, page, preview, submit)
        elif suite == "dense":
            await dense(m, seed, page, preview, submit)
        elif suite == "limits":
            await limits(m, seed, page, preview, submit)
        elif suite == "history":
            await history(m, seed, page, preview, submit, reopen)
        elif suite == "faults":
            await faults(m, seed, page, preview, submit)
        elif suite.startswith("grid"):
            await grid(m, seed, page, preview, submit, int(suite[4:]))
        elif suite in ("auth", "legacy"):
            before, p = await seed()
            op = edit(p, addition(7, 2, 8193, True))
            track = p["item"]["track_ref"]
            gain = dict(op="track.set_gain", track_ref=track, delta_db=-1)
            if suite == "legacy":
                assert "midi.insert_pitch_bend" not in project["features"]
                await preview(gain, op, error="BAD_QUERY")
                for count in (2, 813):
                    events = [dict(tick=i*2, duration=1, pitch=49, velocity=80) for i in range(count)]
                    for opts in ({}, {"cc": [n.CC]}, {"transpose_semitones": -2},
                                 {"cc": [n.CC], "transpose_semitones": 0}):
                        old = dict(clip(track, **opts), notes=events)
                        assert (await preview(gain, old))["state"] == "previewed"
                        await preview(gain, dict(old, pitch_bend=initial()), error="INVALID_MIDI")
                        assert m.inspect() == before and m.qa("notes bend gain") == "1"
                        print("legacy rejected whole plan", count, list(opts))
            else:
                assert "midi.insert_pitch_bend" in project["features"]
                new = clip(track, pitch_bend=initial())
                one, two = await preview(op), await preview(new)
                await submit(one, "decline", "USER_DECLINED", accept=False)
                await call("changes_apply", "IDEMPOTENCY_CONFLICT", plan_id=two["plan_id"], idempotency_key="decline")
                assert m.inspect() == before
                await call("changes_apply", plan_id=two["plan_id"], idempotency_key="disconnect")
                assert n.review(m.proc.pid)
        else:
            raise ValueError(suite)
    if suite == "auth":
        await asyncio.sleep(.6)
        assert not n.review(m.proc.pid) and m.inspect() == before
        assert n.Bridge(m.profile).query("status disconnect")["error"] == "CLIENT_DISCONNECTED"
        print("decline, key conflict and disconnect left the original stream and history")
    m.qa("save")
    m.qa("exit")
    assert m.proc.wait(timeout=8) == 0


async def counter(m):
    for c in (0, 1, 2, 3, 99998, 99999, 100000):
        src = [n.A, n.A_OFF, *(n.row(i+131, 0, "b0 0b 01") for i in range(c)),
               n.row(c+132, 0, "b9 7b 00"), n.row(c+2048, 0, "b0 7b 00")]
        m.seed(src)
        print("before native", c, "CC11 + one internal/one terminal mode")
        old = stats(m)
        changed = [src[0], b.bend(7, 2, 8193, 16), *src[1:]]
        m.external(changed)
        new = stats(m)
        assert new[1] == old[1]+1 and new[3] == old[3]+1 and new[4] == c
        print("linear delta", new[7]-old[7])
        m.external([src[0], b.bend(7, 2, 8193), *src[1:]])
        plain = stats(m)
        print("hold delta", plain[7]-old[7])


def padded(size, noise):
    pad = []
    for j in range(0, size, 192):
        count = min(192, size-j)
        chunk = (hashlib.shake_128(str(j).encode()).hexdigest(96) if noise else "a"*192)
        pad.append((200+j//192, 0, b"\xff\x01"+chunk[:count].encode()))
    return [n.A, n.A_OFF, *pad, n.row(100000, 0, "b0 7b 00")]


async def pressure(m):
    # Independent, freshly generated text fixtures, one raw stream at a time.
    for noise in (False, True):
        def load(size):
            src = padded(size, noise)
            m.seed(src)
            print("pad", noise, size, len(src)-3)
            out = stats(m)
            return out[7] if out[6] else sys.maxsize, src
        low, high = 0, 3200000
        before, data = load(low)
        top, _ = load(high)
        while low+1 < high:
            middle = (low+high)//2
            measured, src = load(middle)
            if measured <= 4194304:
                low, before, data = middle, measured, src
            else:
                high, top = middle, measured
        print("closest", noise, low, before, high, top)
        load(low)
        m.external([data[0], b.bend(7, 2, 8193, 16), *data[1:]])
        print("native addition", noise, stats(m))


def run(suite):
    assert __debug__ and sys.dont_write_bytecode
    assert re.fullmatch(r"G?E6 pid=\d+ utc=\S+ suite=\w+ sha=[a-f0-9]{40}", os.environ["MARINE_TEST_OWNER"])
    assert Path(os.environ["MARINE_TEST_LOCK"]).read_text("utf8") == os.environ["MARINE_TEST_OWNER"]
    if suite.startswith("grid"):
        import check_mcp as base
        create = base.make_profile
        def profile(*args, **kwargs):
            folder = create(*args, **kwargs)
            assert folder.parents[1] == n.ROOT/"build" and folder.parent.name.startswith("MCP-qa-")
            ini = folder/"reaper.ini"
            text = ini.read_text("utf8")
            assert text.count("[reaper]") == 1 and "miditicksperbeat" not in text
            ini.write_text(text.replace("[reaper]", "[reaper]\nmiditicksperbeat="+suite[4:]), "utf8")
            return folder
        base.make_profile = profile
    n.exercise = lambda m, *_: exercise(m, suite)
    n.main()
