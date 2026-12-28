"""Run the assembled send planner and executor with a two-ended in-memory REAPER fixture."""
from copy import deepcopy
import json
from pathlib import Path
import struct
import sys

from lupa.lua54 import LuaRuntime

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src/mcp"))
import build_lab
import server

SCENE = (HERE / "mcp_sends.lua").read_text("utf8")
KEY = "0123456789abcdef"  # 固定的内存请求样例，不读取真实绑定
A, B, C = ("t_" + KEY[:12] + "_" + letter for letter in "ABC")
ADD = f"s,{A},{B},1,3,0"
FREE = f"s,{A},{B},1,5,0"
RENAME = f"n,{C},74657374"
FADER = f"g,{A}," + struct.pack(">d", -2).hex()
MAIN = f"h,{A},0"
MINUS6 = 10 ** (-6 / 20)
B1 = ["normal", *(f"{side}{i}" for side in ("src", "dst", "global") for i in (2, 3, 4)), "record", "read"]
FIELDS = "I_SRCCHAN I_DSTCHAN I_SENDMODE I_MIDIFLAGS D_VOL B_MUTE D_PAN D_PANLAW B_PHASE B_MONO I_AUTOMODE".split()


def changed(snapshot, ident, **fields):
    want = deepcopy(snapshot)
    for side in ("tx", "rx"):
        for k, v in fields.items():
            assert k in want[side][ident]
            want[side][ident][k] = v
    return want


class Scene:
    def __init__(self, action):
        self.vm = LuaRuntime(unpack_returned_tuples=True)
        self.vm.execute(SCENE)
        self.g = self.vm.globals()
        self.action = self.vm.compile(action)
        self.at_fault = None
        self.g.snapshotFault = self._on_fault

    def _on_fault(self):
        self.at_fault = self.snapshot()

    def external(self, name):
        self.g.external(name)

    def ask(self, cmd, key=KEY):
        g = self.g
        assert not g.request and not g.missing
        g.request, g.response, g.observing = key + " 0 " + cmd, None, True
        try:
            self.action()
        finally:
            g.observing = False
        assert not g.request and not g.missing and g.response, (cmd.split()[0], g.missing, g.response)
        parts = g.response.split("\n", 2)
        if len(parts) == 1:
            body, proof = json.loads(parts[0]), None
        else:
            assert len(parts) == 3 and cmd.startswith(("prepare ", "verify "))
            body, proof = json.loads(parts[1]), parts[0]
        assert body.get("error") != "READ_FAILED", body
        return body, proof

    @property
    def events(self):
        return [dict(self.g.events[i]) for i in range(1, len(self.g.events) + 1)]

    @property
    def reads(self):
        return [dict(self.g.reads[i]) for i in range(1, len(self.g.reads) + 1)]

    def counts(self):
        g = self.g
        return g.mutations, g.begun, g.ended, g.last, len(g.events)

    def snapshot(self, require_agreement=True):
        # 逐端读原始线性值，不使用 MCP 的百分之一 dB 显示值判断归属。
        r = self.g.reaper
        data = dict(tx={}, rx={}, tracks={}, override=r.GetGlobalAutomationOverride(), play=r.GetPlayState())
        project = r.EnumProjects()
        for n in range(r.CountTracks(project)):
            t = r.GetTrack(project, n)
            guid = r.GetTrackGUID(t)
            ok, name = r.GetSetMediaTrackInfo_String(t, "P_NAME", "", False)
            assert ok and guid not in data["tracks"]
            state = {k: r.GetMediaTrackInfo_Value(t, k)
                     for k in ("I_NCHAN", "B_MAINSEND", "I_AUTOMODE", "D_VOL", "IP_TRACKNUMBER")}
            data["tracks"][guid] = dict(state, name=name, counts=tuple(r.GetTrackNumSends(t, d) for d in (0, -1, 1)))
            for category, side in ((0, "tx"), (-1, "rx")):
                for index in range(r.GetTrackNumSends(t, category)):
                    def get(k):
                        return r.GetTrackSendInfo_Value(t, category, index, k)
                    entry = {k: get(k) for k in FIELDS}
                    entry["source"] = guid if category == 0 else r.GetTrackGUID(get("P_SRCTRACK"))
                    entry["dest"] = guid if category == -1 else r.GetTrackGUID(get("P_DESTTRACK"))
                    v, p = get("P_ENV:<VOLENV"), get("P_ENV:<PANENV")
                    # 只有测试观测器可访问模拟包络的序号。动作只能通过只读 API 取得 GUID。
                    ident = v.id if v is not None else p.id - 100
                    assert ident not in data[side]
                    for which, env in (("vol", v), ("pan", p)):
                        entry[which] = None if env is None else (
                            r.GetSetEnvelopeInfo_String(env, "GUID", "", False),
                            r.CountEnvelopePoints(env), r.CountAutomationItems(env), r.GetEnvelopeStateChunk(env, "", False))
                    data[side][ident] = dict(entry, index=index)
        if require_agreement:
            def without_index(side):
                return {uid: {k: v for k, v in row.items() if k != "index"} for uid, row in side.items()}
            assert without_index(data["tx"]) == without_index(data["rx"]), data
        return data

    def preview(self, batch, *, before="prepare"):
        snap, counts = self.snapshot(), self.counts()
        body, proof = self.ask(before + " " + batch)
        assert self.counts() == counts and snap == self.snapshot(), body
        assert body["writes_performed"] == 0 and body["preview_only"] is True
        if body["state"] == "previewed" and before == "prepare":
            assert proof
        return body, proof

    def plan(self, batch):
        body, proof = self.preview(batch)
        assert body["state"] == "previewed" and proof, body
        return proof

    def commit(self, batch, proof, *, key=KEY):
        body, extra = self.ask("commit " + proof + " " + batch, key)
        assert not extra and self.g.begun == self.g.ended
        return body

    def reject_commit(self, batch, proof, *, key=KEY):
        snap, counts = self.snapshot(), self.counts()
        body = self.commit(batch, proof, key=key)
        assert body["state"] == "rejected" and body["error"] and body["writes_performed"] == 0, body
        assert self.counts() == counts and self.snapshot() == snap, (self.events, body)
        return body["error"]


def read_pair(s):
    # 单独请求两侧。模拟宿主把另一条同名源轨的相同映射放在 B 首行。
    data, _ = s.ask("routes " + ",".join((A, B, C)) + " both")
    src, dst, peer = data["tracks"]
    assert src["name"] == peer["name"] and src["track_ref"] != peer["track_ref"]
    assert src["channels"] == peer["channels"] == 2 and dst["channels"] == 6
    assert len(src["sends"]) == 2 and len(dst["receives"]) == 3 and len(peer["sends"]) == 1
    tx, = (v for v in src["sends"] if v["destination_first"] == 3 and v["peer"]["track_ref"] == B)
    rx, = (v for v in dst["receives"] if v["destination_first"] == 3 and v["peer"]["track_ref"] == A)
    assert tx["index"] != rx["index"] and dst["receives"][0]["peer"]["track_ref"] == C
    for key in ("source_first", "source_count", "destination_count", "mode_id",
                "muted", "gain_db", "silent_gain", "midi_enabled"):
        assert tx.get(key) == rx.get(key), (key, tx, rx)
    return tx, rx


BLOCK = [x for x in B1 if x not in ("normal", "read")] + [
    "send2", "send3", "send4", "feedback", "active", "armed", "point", "item",
    "chunk", "hidden", "noguid", "zero-guid", "duplicate", "lost",
]
STALE = ["swap", "swap-order", "replace", "reuse", "volume", "tiny-step"]


def one_write(s, before, body, actual=MINUS6):
    assert body["state"] == "applied" and body["writes_performed"] == 1, body
    assert s.g.begun == s.g.ended == 1 and s.g.mutations == 1
    assert s.events == [dict(op="set", id=1, key="D_VOL", old=before["tx"][1]["D_VOL"],
                             request=MINUS6, actual=actual)], s.events
    assert s.snapshot() == changed(before, 1, D_VOL=actual)
    assert {r["cat"] for r in s.reads if r["after"] == 1 and r["id"] == 1 and
            r["value"] == actual} == {0, -1}, s.reads
    tx, rx = read_pair(s)
    assert tx["gain_db"] == rx["gain_db"] == -6 and not tx["silent_gain"]
    assert tx["muted"] is bool(before["tx"][1]["B_MUTE"])


def check_preflight(action, op):
    for case in BLOCK:
        s = Scene(action)
        s.external(case)
        body, _ = s.preview(op)
        assert body["state"] == "rejected" and body["error"], (case, body)
        print("预览拦截", case, body["error"])
    for case in BLOCK + STALE:
        s = Scene(action)
        proof = s.plan(op)
        s.external(case)
        print("确认拦截", case, s.reject_commit(op, proof))
    s = Scene(action)
    print("请求上下文变化", s.reject_commit(op, s.plan(op), key="fedcba9876543210"))
    s = Scene(action)
    proof = s.plan(op)
    s.g.s0.D_VOL = MINUS6
    assert s.reject_commit(op, proof) == "PLAN_CHANGED"
    for case in ("normal", "read", "order", "pan", "tracks"):
        s = Scene(action)
        proof = s.plan(op)
        s.external(case)
        before = s.snapshot()
        body = s.commit(op, proof)
        if body["state"] == "rejected" and case in ("order", "pan", "tracks"):
            assert s.counts() == (0, 0, 0, None, 0) and s.snapshot() == before and body["error"]
            # 保守拒绝后，从新现场重新预览必须能合法定位。
            print("需重新预览", case, body["error"])
            body = s.commit(op, s.plan(op))
        one_write(s, before, body)
        assert s.preview(op)[0]["state"] == "already_satisfied"
        print("原地成功并重查", case, s.events)
    for case in ("mix", "zero", "tiny", "round"):
        s = Scene(action)
        expected = MINUS6
        if case == "round":
            s.g.injectSetter = "round"
            expected = struct.unpack("f", struct.pack("f", MINUS6))[0]
        else:
            s.external(case)
        snap = s.snapshot()
        one_write(s, snap, s.commit(op, s.plan(op)), expected)
        assert s.preview(op)[0]["state"] == "already_satisfied"
        print("非默认值与实际回读", case, s.events)


def check_recovery(action, op):
    batch = op + " " + RENAME
    for case in ("normal", "order", "pan", *STALE, "src3", "dst4", "global2", "send3",
                 "record", "point", "item", "active", "lost", "duplicate"):
        s = Scene(action)
        s.g.onRename, s.g.failRename = case, "throw" if case == "normal" else True
        body = s.commit(batch, s.plan(batch))
        assert s.at_fault is not None and body["error"] and body["failed_step"] == 2, (case, body)
        assert s.events[0] == dict(op="set", id=1, key="D_VOL", old=1, request=MINUS6, actual=MINUS6)
        assert s.events[1]["op"] == "rename"
        if case in ("normal", "order", "pan"):
            assert body["state"] == "rolled_back" and not body["remaining_steps"], (case, body)
            assert s.events[2:] == [dict(op="set", id=1, key="D_VOL", old=MINUS6, request=1, actual=1)]
            assert s.snapshot() == changed(s.at_fault, 1, D_VOL=1)
        else:
            assert body["state"] == "partial" and body["remaining_steps"] == [1], (case, body)
            assert len(s.events) == 2 and s.snapshot() == s.at_fault
        print("后续故障", case, body["state"], body["restored_steps"], body["remaining_steps"], s.events)
    # 第一物理步骤触发变化，第二步临写时再次确认。
    for case in ("replace", "swap", "tiny-step", "point", "send4", "record"):
        s = Scene(action)
        s.g.onRename = case
        combo = RENAME + " " + op
        body = s.commit(combo, s.plan(combo))
        assert s.at_fault and body["state"] in ("partial", "rolled_back") and body["error"], (case, body)
        assert all(e["op"] == "rename" for e in s.events)
        after = s.snapshot()
        assert after["tx"] == s.at_fault["tx"] and after["rx"] == s.at_fault["rx"]
        print("临写拦截", case, body["state"], body["remaining_steps"])
    for case in ("ignore", "wrong", "rx", "throw", "false"):
        s = Scene(action)
        previous = s.snapshot()
        s.g.injectSetter = case
        body = s.commit(op, s.plan(op))
        assert body["state"] in ("partial", "rolled_back", "unknown", "rejected") and body["error"], body
        assert 1 <= len(s.events) <= 2
        assert all((e["op"], e["id"], e["key"]) == ("set", 1, "D_VOL") for e in s.events)
        assert s.events[0]["request"] == MINUS6 and all(e["request"] == 1 for e in s.events[1:])
        post = s.snapshot(require_agreement=case != "rx")
        if case in ("throw", "false"):
            assert len(s.events) == 1 and body["remaining_steps"] == [1]
            assert post == changed(previous, 1, D_VOL=MINUS6)
        if body["state"] in ("rolled_back", "rejected"):
            assert post == previous, (case, body, post)
        for side in ("tx", "rx"):
            post[side][1]["D_VOL"] = previous[side][1]["D_VOL"]
        assert post == previous
        print("setter 故障", case, body["state"], body["error"], s.events)


def check_batches(action, edit, op):
    for combo in (ADD + " " + op, op + " " + ADD, op + " " + edit(3, -9)):
        body, _ = Scene(action).preview(combo)
        assert body["state"] == "rejected" and body["error"], body
        print("同一发送目标冲突", body["error"])
    for second in (edit(1, -9), FADER):
        for combo in (op + " " + second, second + " " + op):
            s = Scene(action)
            expected = changed(s.snapshot(), 1, D_VOL=MINUS6)
            if second == FADER:
                expected["tracks"]["A"]["D_VOL"] = 10**(-.1)
            else:
                expected = changed(expected, 2, D_VOL=10**(-9/20))
            body = s.commit(combo, s.plan(combo))
            assert body["state"] == "applied" and body["writes_performed"] == len(s.events) == 2
            assert s.snapshot() == expected and s.g.begun == s.g.ended == 1
            print("可组合", s.events)
    for preserve in (ADD, edit(3, 0), MAIN):
        for combo in (preserve + " " + FADER, FADER + " " + preserve):
            s = Scene(action)
            if preserve == MAIN:
                s.g.a.B_MAINSEND, s.g.onFader = 0, "main"
            else:
                s.g.onFader = "volume"
            result = s.commit(combo, s.plan(combo))
            assert result["state"] == "rolled_back" and s.g.a.D_VOL == 1
            assert s.g.a.B_MAINSEND == 1 and s.g.s0.D_VOL == (1 if preserve == MAIN else .375)
            assert [e["key"] for e in s.events] == ["A.D_VOL", "A.D_VOL"]


def edit(to, db):
    class Wire:
        def query(self, cmd, ref):
            assert cmd.startswith("batch S,")
            return {"wire": cmd[6:]}
    spec = dict(op="routing.set_send", source_ref=A, destination_ref=B,
                source_channels=[1, 2], destination_channels=[to, to + 1], gain_db=db)
    return server.preview(Wire(), None, dict(operations=[spec]))["wire"]


def check_creation(action):
    for when in ("during", "late"):
        for how in ("point", "panpoint", "replace", "reuse", "occupy"):
            s = Scene(action)
            batch = FREE + " " + RENAME
            if when == "during":
                s.g.interfere = how
            else:
                s.g.onRename, s.g.focusAdded, s.g.failRename = how, True, True
            result = s.commit(batch, s.plan(batch))
            assert result["state"] == "partial" and result["remaining_steps"] == [1], (how, result)
            assert [e["id"] for e in s.events if e["op"] == "remove"] == []
            if when == "during":
                assert [e.get("key") for e in s.events] == [None, "I_SRCCHAN", "I_DSTCHAN"]
            else:
                assert s.at_fault == s.snapshot()
            if how == "occupy":
                tx = s.snapshot()["tx"]
                assert tx[4]["index"] == 1 and tx[5]["index"] == 2
                assert tx[4]["I_DSTCHAN"] == tx[5]["I_DSTCHAN"] == 4
            print("新增期间接手", when, how, result["state"])
    for same in (True, False):
        s = Scene(action)
        # The host did append a new instance. Its stale return names an old instance.
        s.vm.execute("local create=reaper.CreateTrackSend; function reaper.CreateTrackSend(...) create(...);return 1 end")
        if not same:
            s.g.a.sends[2].D_PAN = .4
        before = s.snapshot()
        result = s.commit(FREE, s.plan(FREE))
        assert all(e["id"] == 4 for e in s.events)
        after = s.snapshot()
        for key, row in before["tx"].items():
            assert after["tx"][key] == row
        assert result["state"] in ("partial", "unknown") and result["error"]
        assert len(s.events) == 1 and set(after["rx"]) == {1, 2, 3, 4}


def check_exact_pairs(action):
    for left, right in ((-1, 0), (-1, 2), (1024, 2), (1025, 2), (0, 1026), (2048, 2), (1, 2), (0, 1)):
        for reverse in (False, True):
            dest = 1 if right < 2 else 3
            ident = 2 if dest == 1 else 1
            op = edit(dest, -6)
            for fail in (False, True):
                s = Scene(action)
                s.g.a.I_NCHAN = 4
                peer = s.g.a.sends[3-ident]
                peer.I_SRCCHAN, peer.I_DSTCHAN, peer.D_VOL = left, right, .375
                if left < 0:
                    peer.I_MIDIFLAGS = 0
                if reverse:
                    s.external("order")
                if fail:
                    s.g.failRename, s.g.onRename = True, "order"
                before = s.snapshot()
                batch = op + (" " + RENAME if fail else "")
                result = s.commit(batch, s.plan(batch))
                calls = [e["id"] for e in s.events if e["op"] == "set"]
                if fail:
                    assert result["state"] == "rolled_back" and calls == [ident, ident]
                    assert s.snapshot() == changed(s.at_fault, ident, D_VOL=1)
                else:
                    assert result["state"] == "applied" and calls == [ident]
                    assert s.snapshot() == changed(before, ident, D_VOL=MINUS6)
                    row = result["verified"][0]["send"]
                    assert (row["source_first"], row["source_count"], row["destination_first"],
                            row["destination_count"]) == (1, 2, dest, 2)
                    assert s.preview(op)[0]["state"] == "already_satisfied"
    for src, dst in ((0, 2), (-2, 2), (0, -1), (.5, 2), (0, 2050)):
        s = Scene(action)
        s.g.a.sends[2].I_SRCCHAN, s.g.a.sends[2].I_DSTCHAN = src, dst
        body, proof = s.preview(edit(3, -6))
        assert not proof and body["error"] == ("AMBIGUOUS_SEND" if src == 0 and dst == 2 else "ROUTE_UNAVAILABLE")


def check_feedback(action):
    for stage in range(8):
        s = Scene(action)
        batch = FREE + "," + struct.pack(">d", -6).hex() + ",1,0 " + RENAME
        s.g.stage = stage
        s.vm.execute("""
            local create,set,n=reaper.CreateTrackSend,reaper.SetTrackSendInfo_Value,-1
            local function after(value)
              n=n+1
              if n==stage then external("feedback") end
              return value
            end
            function reaper.CreateTrackSend(...) return after(create(...)) end
            function reaper.SetTrackSendInfo_Value(...) return after(set(...)) end
        """)
        result = s.commit(batch, s.plan(batch))
        assert result["state"] == "rolled_back" and result["error"] == "FEEDBACK_BLOCKED"
        assert [e["op"] for e in s.events] == ["create"] + ["set"]*stage + ["remove"]
        assert all(e["id"] == 4 for e in s.events)
        tx = s.snapshot()["tx"]
        assert set(tx) == {1, 2, 3, 5} and (tx[5]["source"], tx[5]["dest"]) == ("B", "A")

    for start, desired, immediate in ((0, 1, True), (0, 1, False), (1, 1, False), (1, 0, False)):
        s = Scene(action)
        s.g.immediate = immediate
        s.g.c.B_MAINSEND, s.g.failRename = start, desired == 0
        s.vm.execute("""
            c.sends={}
            b.I_FOLDERDEPTH,c.I_FOLDERDEPTH=1,-1
            function reaper.GetParentTrack(t) if t==c then return b end end
            local track,set=reaper.SetMediaTrackInfo_Value,reaper.SetTrackSendInfo_Value
            function reaper.SetMediaTrackInfo_Value(...)
              local done=track(...)
              if immediate and #b.sends==0 then reaper.CreateTrackSend(b,c) end
              return done
            end
            function reaper.SetTrackSendInfo_Value(...)
              local done=set(...)
              if #b.sends==0 then reaper.CreateTrackSend(b,c) end
              return done
            end
        """)
        batch = f"h,{C},{desired} " + edit(3, -6) + (" " + RENAME if not desired else "")
        result = s.commit(batch, s.plan(batch))
        if desired:
            assert result["error"] == "FEEDBACK_BLOCKED" and result["state"] == "rolled_back"
        else:
            assert result["state"] == "partial" and result["remaining_steps"] == [1]
        assert s.g.c.B_MAINSEND == (start if desired else 0)
        assert s.snapshot()["tx"][1]["D_VOL"] == 1 and len(s.g.b.sends) == 1
        if immediate:
            assert not any(e["op"] == "set" for e in s.events)


def check_main_parent(action):
    for mode in ("move", "satisfied", "during", "reopen", "unconfirmed"):
        s = Scene(action)
        recovery = mode in ("reopen", "unconfirmed")
        s.g.mode, s.g.failRename = mode, recovery
        s.g.c.B_MAINSEND = int(recovery or mode == "satisfied")
        s.vm.execute("""
            c.sends={}
            b.I_FOLDERDEPTH,c.I_FOLDERDEPTH,c.parent=1,-1,b
            function reaper.GetParentTrack(t) return t.parent end
            local set,track=reaper.SetTrackSendInfo_Value,reaper.SetMediaTrackInfo_Value
            function reaper.SetTrackSendInfo_Value(...)
              local done=set(...)
              if mode=="move" or mode=="satisfied" then c.parent=nil end
              return done
            end
            function reaper.SetMediaTrackInfo_Value(t,k,v)
              local done=track(t,k,v)
              if t==c and k=="B_MAINSEND" and v==1 then
                if mode=="during" then c.parent=nil
                else reaper.CreateTrackSend(b,c) end
                if mode=="unconfirmed" then return false end
              end
              return done
            end
        """)
        main, level = f"h,{C},{int(not recovery)}", edit(3, -6)
        batch = main + " " + level + " " + RENAME if recovery else level + " " + main
        body = s.commit(batch, s.plan(batch))
        calls = [e["request"] for e in s.events if e.get("key") == "C.B_MAINSEND"]
        expected = {"move": [], "satisfied": [], "during": [1], "reopen": [0, 1, 0], "unconfirmed": [0, 1]}
        assert calls == expected[mode] and s.snapshot()["tx"][1]["D_VOL"] == 1
        assert body["state"] == ("partial" if calls else "rolled_back")
        if recovery:
            assert body["remaining_steps"] == [1] and len(s.g.b.sends) == 1
            assert s.g.c.B_MAINSEND == int(mode == "unconfirmed")


def check_send_precision(action):
    def scene(level, advance=1):
        s = Scene(action)
        s.g.s0.D_VOL = level
        s.g.advance = advance
        s.vm.execute("""
            last="MARINE MCP - 1 operation(s)"
            cursorReads=0
            function reaper.Undo_GetCurEntry()
              cursorReads=cursorReads+1
              return 5+ended*advance
            end
        """)
        return s

    for initial, db in ((1, -1e-7), (.5, -6.0206000132796245), (.5, -6.020599813279624),
                        (.5, -6.020599913277696), (10**(-4/20), -4.004),
                        (0.5011872053146362, -6), (0.6309573650360107, -4)):
        s, op = scene(initial), edit(3, db)
        before = s.snapshot()
        body = s.commit(op, s.plan(op))
        assert body["state"] == "applied" and body["undo_label"] == s.g.last
        assert body["writes_performed"] == len(s.events) == 1 and s.g.cursorReads == 2
        assert s.snapshot() == changed(before, 1, D_VOL=10**(db/20))

    op = edit(3, -6)
    for initial, db in ((1, -1e-14), (10**(-4/20), -4.00000000000001)):
        tiny = edit(3, db)
        for batch in (tiny, MAIN + " " + tiny, tiny + " " + FADER):
            body, proof = scene(initial).preview(batch)
            assert not proof and body["error"] == "SEND_BELOW_RESOLUTION"

    for initial, history, flag in ((.50118723362727, True, "SEND_AT_STORED_PRECISION"),
                                   (.5011872053146362, False, "SEND_SINGLE_PRECISION")):
        s = scene(initial) if history else Scene(action)
        s.g.s0.D_VOL = initial
        body, proof = s.preview(op)
        assert not proof and body["state"] == "already_satisfied" and flag in body["warnings"]
        batch = op + " " + FREE
        body, _ = s.preview(batch)
        assert body["skipped"] == [1] and set(body["warnings"]) == {flag, "DETECTOR_INPUT_NOT_VERIFIED"}

    for batch in (op, FADER + " " + op, op + " " + FADER):
        for advance in (0, 1, 2):
            s = scene(1, advance)
            body = s.commit(batch, s.plan(batch))
            assert s.g.cursorReads == 2 and s.g.s0.D_VOL == MINUS6
            assert len(s.events) == (1 if batch == op else 2)
            if advance == 1:
                assert body["state"] == "applied" and body["undo_label"] == s.g.last
            else:
                assert body["state"] == "unknown" and body["error"] == "COMPLETION_UNVERIFIED"
                assert body["verified"] and "writes_performed" not in body and "undo_label" not in body
    s = scene(1, 0)
    s.g.injectSetter = "ignore"
    body = s.commit(op, s.plan(op))
    assert body["state"] == "rolled_back" and "undo_label" not in body and s.g.s0.D_VOL == 1
    for second in (op, FADER, RENAME):
        s = scene(1)
        s.vm.execute("""
            last="MARINE MCP - 2 operation(s)"
            failRename=true
            function reaper.Undo_GetCurEntry() return -1 end
            function reaper.Undo_EndBlock2() ended=ended+1 end
        """)
        batch, before = MAIN + " " + second, s.snapshot()
        body = s.commit(batch, s.plan(batch))
        assert body["state"] == "rolled_back" and s.snapshot() == before
        assert body["error"] == ("TRACK_NAME_FAILED" if second == RENAME else "UNDO_UNAVAILABLE")
        assert "undo_label" not in body
    s = scene(1)
    s.g.injectSetter = "false"
    body = s.commit(op, s.plan(op))
    assert body["state"] == "partial" and body["remaining_steps"] == [1] and body["undo_label"] == s.g.last
    for advance in (0, 1, None):
        s = scene(1, advance)
        if advance is None:
            s.vm.execute('function reaper.Undo_GetCurEntry() error("cursor unavailable") end')
        s.vm.execute("""
            last="MARINE MCP - 2 operation(s)"
            failRename=true
            local set=reaper.SetMediaTrackInfo_Value
            function reaper.SetMediaTrackInfo_Value(t,k,v)
              if k=="B_MAINSEND" and v==1 then return false end
              return set(t,k,v)
            end
        """)
        batch = MAIN + " " + RENAME
        body = s.commit(batch, s.plan(batch))
        assert body["state"] == "partial" and body["error"] == "TRACK_NAME_FAILED"
        assert body["remaining_steps"] == [1] and body["restored_steps"] == [2]
        assert ("undo_label" in body) == (advance == 1)
    s = scene(1)
    s.g.injectSetter = "round"
    body = s.commit(op, s.plan(op))
    assert body["state"] == "applied" and "SEND_SINGLE_PRECISION" in body["warnings"]
    assert s.g.s0.D_VOL == struct.unpack("f", struct.pack("f", MINUS6))[0]
    s = scene(1)
    s.vm.execute('function reaper.Undo_CanUndo2() error("title unavailable") end')
    body = s.commit(op, s.plan(op))
    assert body["state"] == "unknown" and body["error"] == "COMPLETION_UNVERIFIED"
    assert "writes_performed" not in body and "undo_label" not in body and s.g.s0.D_VOL == MINUS6
    print("Send precision, restored levels and shared fader/send undo cursor OK")


def exercise(action):
    check_send_precision(action)
    check_main_parent(action)
    check_exact_pairs(action)
    check_feedback(action)
    check_creation(action)
    op = edit(3, -6)
    assert op and " " not in op and not op.startswith(("s,", "d,"))
    check_preflight(action, op)
    check_recovery(action, op)
    check_batches(action, edit, op)
    for db in (-61, .000001, float("inf"), float("nan")):
        invalid = f"S,{A},{B},1,3," + struct.pack(">d", db).hex()
        assert Scene(action).preview(invalid)[0]["error"] in ("INVALID_GAIN", "BAD_VALUES")
    for db in (-60, -1.25, 0):
        s = Scene(action)
        s.external("zero")
        change = edit(3, db)
        result = s.commit(change, s.plan(change))
        assert result["state"] == "applied" and s.snapshot()["tx"][1]["D_VOL"] == 10 ** (db / 20)
    print("Send level changes, guards, ownership and compensation OK")


if __name__ == "__main__":
    exercise(build_lab.assemble_action())
