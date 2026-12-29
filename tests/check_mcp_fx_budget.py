"""FX capacity study. Default is an offline, assertion-only run.

Use --host only via a launcher holding the shared REAPER.lock. Each request
is a read or a preview, never an apply. JSON lines contain counts and sizes,
not project/session refs, proofs, media or parameter tables.
"""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys
from time import perf_counter

from jsonschema import Draft202012Validator
from lupa import LuaRuntime

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import assemble_action
from server import MAX_REPLY, catalog_for, invoke, _error_next_step

ACTION = assemble_action()
APPEND = "s.order[#s.order+1]=node"
assert ACTION.count(APPEND) == 1
PROBE = (TESTS / "fx_budget_probe.lua").read_text("utf8") + "\n" + ACTION.replace(
    APPEND, APPEND + ";reaper.A3_indexed()")
SCHEMAS = {t.name: Draft202012Validator(t.inputSchema) for t in catalog_for(True)}
BIG = "RESULT_TOO_LARGE"
LAYOUTS = ("remote", "single", "spread", "nested", "master", "split", "wide", "routes")


def emit(**fields):
    print(json.dumps(fields, ensure_ascii=False, separators=(",", ":")), flush=True)


def size(obj):
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


@dataclass(frozen=True)
class Scene:
    layout: str
    n: int
    route: str = "none"
    sends: int = 0
    reverse: bool = False
    alias: str = ""
    fault: str = ""
    params: int = 4  # Model only. Read the real parameter count independently.

    @property
    def roles(self):
        # Bus, voice, relay, remote. Move just the remote to the front.
        return (2, 3, 4, 1) if self.reverse else (1, 2, 3, 8)

    @property
    def per(self):
        _, voice, _, remote = self.roles
        counts = [0] * (201 if self.layout == "wide" else 9)
        counts[voice] = 1
        if self.layout in ("single", "nested", "routes"):
            counts[voice] = self.n
        elif self.layout == "spread":
            for j in range(self.n-1):
                counts[3+j % 6] += 1
        elif self.layout == "wide":
            for j in range(self.n-1):
                counts[1+(j+2) % 200] += 1
        elif self.layout == "master":
            counts[0] = self.n-1
        elif self.layout == "split":
            counts[0] = int(self.n > 1)
            counts[remote] = self.n-1-counts[0]
        else:
            assert self.layout == "remote"
            counts[remote] = self.n-1
        assert sum(counts) == self.n
        return counts

    @property
    def nested(self):
        return self.layout == "nested" and self.n > 1

    def describe(self):
        return dict(layout=self.layout, n=self.n, route=self.route, sends=self.sends, reverse=self.reverse,
                    alias=self.alias, fault=self.fault, tracks=len(self.per)-1, master=self.per[0],
                    containers=2 if self.nested else 0, inner_nodes=self.n-2 if self.nested else 0,
                    trim=int(self.nested), voice=self.roles[1])


class Model:
    """Actual server encoder and Lua Action with a local REAPER substitute."""
    host = False
    project = "p_" + "a"*32

    def __init__(self, timed=False):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((TESTS / "fx_budget_model.lua").read_text("utf8"))
        self.run = self.lua.compile(PROBE)
        self.env = self.lua.globals()
        self.timed = timed
        if timed:
            self.env.reaper.time_precise = perf_counter

    def stage(self, scene):
        alias = {"": "", "plain": "a"*90, "escape": '"'*90}[scene.alias]
        fx = self.env.setup(self.lua.table_from(scene.per), scene.roles[1], scene.roles[0], *scene.roles[2:],
                            scene.nested, scene.route, scene.sends, scene.params, alias, scene.fault)
        self.params, self.search, self.value = scene.params, "Target", .5
        r = self.env.reaper
        self.ids = {i: "t_" + "a"*12 + "_" + r.GetTrackGUID(r.GetTrack(None, i-1)).strip("{}")
                    for i in range(1, len(scene.per))}
        self.fx = self.ids[scene.roles[1]] + "_fx_" + fx.strip("{}")
        emit(event="fixture", platform="model", **scene.describe(), per=scene.per, target_params=self.params)

    def query(self, command, project):
        assert project == self.project and command.split()[0] in {"fx", "routes", "tracks", "batch"}
        self.request = 33 + len(command.encode("ascii"))
        self.env.request = self.project[2:] + " 0 " + command.replace("batch ", "prepare ", 1)
        self.env.reply = self.env.metrics = None
        self.run()
        self.probe = json.loads(self.env.metrics)
        elapsed = self.probe.pop("action_us")
        if self.timed:
            self.probe["model_lua_us"] = elapsed
        raw = self.env.reply
        assert self.probe["reply_bytes"] == len(raw.encode())
        # Emulate the native reply-size check before removing the private proof.
        if self.probe["reply_bytes"] > MAX_REPLY:
            return {"error": BIG}
        if "\n" in raw:
            evidence, raw, summary = raw.split("\n", 2)
            assert evidence and summary and json.loads(raw)["state"] == "previewed"
        return json.loads(raw)


def receipt(data):
    keys = ("state", "error", "writes_performed", "preview_only", "total",
            "request_bytes", "max_request_bytes", "next_step")
    out = {k: data[k] for k in keys if k in data}
    if "tracks" in data:
        rows = data["tracks"]
        out.update(rows=len(rows), fx=sum(len(t.get("fx", ())) for t in rows),
                   values=sum(len(f.get("parameters", ())) for t in rows for f in t.get("fx", ())),
                   sends=sum(len(t.get("sends", ())) for t in rows), more="next_cursor" in data)
        if len(rows) == 1 and "fx_count" in rows[0]:
            out["top_level"] = rows[0]["fx_count"]
    if "changes" in data:
        out.update(changes=len(data["changes"]), skipped=len(data["skipped"]), plan="plan_id" in data)
    if "window" in data:
        out.update({k: data["window"][k] for k in ("position", "start_ms", "duration_ms")})
    return out


def measured(api, scene, label, method, args, **details):
    name = "marine_" + method
    args = dict(args, full=True, project_ref=api.project)
    assert SCHEMAS[name].is_valid(args), (label, "bad test input")
    api.probe, api.request, api.response = {}, 0, None
    observed = {}
    if api.host:
        # The clean measurement includes the adapter, binding, IPC and host.
        # Compare it with an instrumented repeat on exactly the same project.
        api.instrument(False)
        start = perf_counter()
        clean = _error_next_step(invoke(api, name, args))
        observed["clean_ms"] = round((perf_counter()-start)*1000, 4)
        observed["clean_pipe_bytes"] = api.response
        api.unchanged()
        api.instrument(True)
    elif api.timed:
        start = perf_counter()
    data = _error_next_step(invoke(api, name, args))
    if not api.host and api.timed:
        observed["model_ms"] = round((perf_counter()-start)*1000, 4)
    if api.host:
        api.unchanged()
        observed.update(checked_twice=True, peak_working_set=api.peak(), pipe_bytes=api.response)

        def stable(x):
            return {k: v for k, v in x.items() if k not in {"sampled_at_host_seconds", "plan_id"}}
        assert stable(clean) == stable(data), (label, receipt(clean), receipt(data))
    emit(event="case", platform="reaper" if api.host else "model", **scene.describe(),
         task=label, method=method, limit=args.get("limit"), target_params=api.params,
         request_bytes=api.request, args_bytes=size(args), structured_bytes=size(data),
         probe=api.probe, receipt=receipt(data), **details, **observed)
    if api.host and (observed["clean_ms"] > 400 or api.probe.get("action_us", 0) > 400000):
        raise RuntimeError("Stop loading after a 400 ms request")
    if method == "changes_preview":
        assert data["writes_performed"] == 0
        if "error" in data:
            assert data["state"] == "rejected" and not data.get("changes") and "plan_id" not in data
        else:
            assert data["state"] == "previewed" and data["preview_only"]
            if api.host:
                assert data["plan_id"] and data["confirmation"] == "required"
    if "error" in data:
        assert "tracks" not in data and "next_cursor" not in data and "total" not in data
    if api.probe:
        assert api.probe["indexed"] + api.probe["routes"] <= 512
        if not (args.get("scope", {}).get("render") or
                any(row["op"] == "project.render" for row in args.get("operations", []))):
            assert api.probe["nodes"] == api.probe["indexed"]
        assert api.probe["mute_reads"] == api.probe["routes"] + api.probe["identity_reads"]
    return data, api.probe


def exercise(api, s, minimal=False):
    api.stage(s)
    bus, voice, _, remote = s.roles
    ids, fx = api.ids, api.fx
    per = s.per

    def ask(label, method, args, **kw):
        return measured(api, s, label, method, args, **kw)

    def scan(p, tracks, allowance=512):
        order, counts = [], []
        for i in tracks:
            order.append(i if i else -1)
            counts.append(min(per[i], allowance))
            if per[i] > allowance:
                break
            allowance -= per[i]
        assert p["order"] == order and p["counts"] == counts and p["nodes"] == sum(counts), (s, p, counts)
        return sum(per[i] for i in tracks) > 512

    def params(limit, search=False):
        req = dict(fx_ref=fx, limit=limit)
        if search:
            req["search"] = api.search
        data, p = ask("filter" if search else "param", "fx_list", req)
        too_many = scan(p, [voice])
        assert p["tracks"] == len(ids) and p["fx_counts"] == 1
        if too_many:
            assert data["error"] == BIG and p["values"] == p["names"] == p["native_names"] == 0
            return
        entry, = data["tracks"][0]["fx"]
        page = entry["parameters"]
        assert entry["fx_ref"] == fx and entry["param_count"] == api.params
        assert data["total"] == (1 if search else api.params)
        assert len(page) == p["values"] == min(limit, data["total"])
        assert ("next_cursor" in data) == (data["total"] > limit)
        assert page[0]["index"] == 0 and abs(page[0]["value_normalized"]-api.value) < 1e-7
        scans = api.params if search or api.params > limit else 0
        assert p["names"] + p["native_names"] == scans + 2*len(page)
        return page[0]["param_ref"]

    def tree(label, tracks):
        data, p = ask(label, "fx_list", dict(track_refs=[ids[i] for i in tracks]))
        overflow = scan(p, tracks)
        assert p["tracks"] == len(ids) and p["fx_counts"] == len(p["order"])
        if overflow or s.alias == "escape":
            assert data["error"] == BIG and (p["reply_bytes"] > MAX_REPLY) == bool(s.alias)
            return
        assert len(data["tracks"]) == len(tracks)
        for i, row in zip(tracks, data["tracks"]):
            assert row["track_ref"] == ids[i] and len(row["fx"]) == per[i]
            if i == voice:
                assert row["fx"][0]["fx_ref"] == fx
                if s.nested:
                    assert [f["kind"] for f in row["fx"][1:3]] == ["rack", "chain"]
                    assert row["fx"][-1]["kind"] == "trim"
                    assert all(f["parent_fx_ref"] == row["fx"][2]["fx_ref"] for f in row["fx"][3:])

    def listen(label, pos, dest=None, duration=500, ops=None, export=False):
        win = dict(start_ms=0, duration_ms=duration, position=pos)
        if dest:
            win["track_ref"] = ids[dest]
        if export:
            req = dict(operations=[dict(op="project.render", stem="A3Probe", **win)])
        else:
            req = dict(operations=ops or [], scope=dict(delivery="compare_only", max_rounds=int(bool(ops)),
                       duration_seconds=60, render=dict(recipient="local", **win)))
        data, p = ask(label, "changes_preview", req, duration=duration, target=dest or 0, position=pos)
        tracks = list(range(len(per)))
        problem = {"offline": "FX_OFFLINE", "missing": "FX_UNAVAILABLE"}.get(s.fault)
        counts = per.copy()
        if problem:
            tracks = tracks[:remote+1]
            # The first remote node is the faulty one. Stop at it.
            counts[remote] = 1
        # The first pass reads every root twice. The final pass reads it
        # once more, including empty tracks, without enumerating names.
        first = [i or -1 for i in tracks]
        final = [] if problem else first
        assert p["order"] == first + final
        assert p["root_reads"] == [2]*len(first) + [1]*len(final)
        assert p["counts"] == counts[:len(first)] + [0]*len(final) and p["nodes"] == sum(counts[:len(first)])
        assert p["indexed"] == (per[voice] if ops else 0)
        assert p["fx_counts"] == 2*len(first) + len(final) and p["routes"] == 0
        if problem:
            assert data["error"] == problem and p["chunks"] == 0
            assert data["details"]["fx_checked"] == p["nodes"] - 1
            assert data["details"]["track_number"] == remote
            assert p["reply_bytes"] < MAX_REPLY
            return
        assert p["chunks"] == len(per) and p["media"] == 1
        # One identity read on enumeration, one on inspection, and one on
        # the final pass, plus one per ancestor on each final path. The
        # inner container has one ancestor, its n-3 children have two.
        ancestors = 1 + 2*(s.n-3) if s.nested else 0
        assert p["ident"] == 3*s.n + ancestors + (2 if ops else 0)
        assert p["parallel"] == 2*s.n
        assert p["io_sizes"] == 2*s.n
        assert p["pins"] >= 16*s.n  # both banks, in and out, on both passes for these fixtures
        # The source is checked before scanning and again after a complete
        # snapshot. Each check binds its marker to the master GUID.
        assert p["source_guards"] == (1 if s.fault == "8MiB+1" else 2)
        assert p["tracks"] == 3*len(ids) and p["master"] - p["source_guards"] == 2
        if s.fault == "8MiB+1":
            assert data["error"] == "SNAPSHOT_TOO_LARGE" and p["chunk_bytes"] == 8*1024**2+1
            detail = data["details"]
            assert detail["phase"] == "render_preflight" and detail["resource"] == "snapshot_bytes"
            assert detail["observed"] == p["chunk_bytes"] == detail["limit"]+1
            return
        assert all(data["window"].get(k) == v for k, v in win.items())
        assert data["window"].get("track_ref") == win.get("track_ref")
        if ops:
            assert data["changes"][0]["fx_ref"] == fx
        if export:
            assert data["changes"][0]["file"] == "Media/A3Probe.wav"
        if s.fault == "8MiB":
            assert p["chunk_bytes"] == 8*1024**2

    if s.n == 1 or (api.host and getattr(api, "confirmed", None) != fx):
        # Check the independently enumerated GUID against the public reference
        # before growing this chain. A new session also needs its own reference.
        assert per[voice] <= 512
        tree("resolve", [voice])
        api.confirmed = fx
    if s.alias:
        tree("alias", [voice])
        params(1)
        return
    if s.layout == "routes":
        if s.fault:
            assert not api.host and s.n == s.sends == 1
        routing(ask, s, ids, fx)
        if not s.fault:
            listen("bus", "post_fader", bus)
        return
    if s.fault:
        params(1)
        listen("guard", "post_fx", voice)
        listen("guard_export", "master", export=True)
        return
    if s.route != "none":
        listen("bus", "post_fader", bus)
        listen("master", "master")
        listen("full_mix", "master", duration=4000)
        return
    param = params(1)
    if minimal:
        listen("voice", "post_fx", voice)
        return
    assert params(64) == params(1, True) == param
    tree("target", [voice])
    if len(ids) <= 80:
        tree("ordinary", list(ids))
    else:
        for i in range(0, len(ids), 80):
            tree("part"+str(1+i//80), list(ids)[i:i+80])
        for n in (29, 30):
            ops = [dict(op="track.rename", track_ref=ids[i], name="音"*85) for i in range(1, n+1)]
            data, p = ask("batch"+str(n), "changes_preview", dict(operations=ops))
            if n == 30:
                assert data["error"] == "BATCH_TOO_LARGE" and not p and api.request == 0
            else:
                assert len(data["changes"]) == n and not p["nodes"]
    if s.layout == "remote":
        tree("remote_only", [remote])
    listen("voice", "post_fx", voice)
    listen("bus", "post_fader", bus)
    listen("master", "master")
    listen("full_mix", "master", duration=4000)
    listen("export", "master", export=True)
    if s.layout in ("remote", "single"):
        for duration in (20, 4000):
            listen("duration", "post_fx", voice, duration)
    if s.nested:
        data, p = ask("top_level", "tracks_list", dict(fields=["fx_count"], name_contains="Voice"))
        assert data["tracks"][0]["fx_count"] == 2 and p["nodes"] == 0
    if param and s.n >= 512:
        edit = dict(op="fx.set_param", fx_ref=fx, param_ref=param, range_normalized=[.2, .8])
        listen("reuse", "post_fx", voice, ops=[edit])


def routing(ask, s, ids, fx):
    bus, voice, via, _ = s.roles
    req = dict(track_refs=[ids[voice]], direction="sends")
    data, p = ask("sends", "routing_get", req)
    assert p["nodes"] == 0 and p["peers"] == p["routes"] == min(s.sends, 512)
    if s.sends > 512:
        assert data["error"] == BIG
    else:
        assert len(data["tracks"][0]["sends"]) == s.sends
    data, p = ask("sends_page", "routing_get", dict(req, limit=1))
    assert p["peers"] == s.sends + min(1, s.sends)
    assert p["routes"] == min(1, s.sends) and data["total"] == s.sends
    if s.sends == 513:
        first, p = ask("sends_head", "routing_get", dict(req, limit=512))
        last, q = ask("sends_tail", "routing_get", dict(req, limit=512, cursor=first["next_cursor"]))
        assert p["routes"] == 512 and q["routes"] == 1
        assert p["peers"] == 1025 and q["peers"] == 514
        assert p["identity_reads"] == q["identity_reads"] == 0
        assert last["tracks"][0]["sends"][0]["index"] == 512 and "next_cursor" not in last
    if s.sends == 1:
        bypass = dict(op="fx.set_bypass", fx_ref=fx, bypassed=True)
        match = dict(op="routing.add_send", source_ref=ids[voice], destination_ref=ids[bus],
                     source_channels=[1, 2], destination_channels=[1, 2])
        if s.fault:
            # The list and its page still showed exactly one send. A mixed
            # preview must verify both endpoints before skipping that send.
            assert s.fault in ("wrong_source", "wrong_receive")
            data, p = ask(s.fault, "changes_preview", dict(operations=[match, bypass]))
            assert data["error"] == "STALE_SEND" and p["routes"] == 1
            assert p["nodes"] == p["fx_counts"] == 0
            assert p["identity_reads"] == int(s.fault == "wrong_receive")
            return
        for label, ops in (("match_first", [match, bypass]), ("fx_first", [bypass, match]),
                           ("new_send", [dict(match, destination_ref=ids[via]), bypass])):
            data, p = ask(label, "changes_preview", dict(operations=ops))
            assert p["peers"] >= 1 and p["fx_counts"] == 1
            # Only a complete existing route reaches both sendValues checks.
            assert p["identity_reads"] == 2*p["routes"]
            if s.n == 512 and label != "new_send":
                assert data["error"] == BIG
                assert p["nodes"] == (511 if label == "match_first" else 512)
                assert p["routes"] == int(label == "match_first")
            else:
                assert p["nodes"] == s.n and p["routes"] == int(label != "new_send")
                assert len(data["changes"]) == (2 if label == "new_send" else 1)
                assert data["skipped"] == {"match_first": [1], "fx_first": [2], "new_send": []}[label]


def matrix(api, layout, cap):
    base = Scene(layout, 1)
    if layout == "routes":
        sizes = (1, 64, 128, 256, 384, 511, 512)
    else:
        sizes = (1, 8, 64, 128, 256, 384, 511, 512, 513, 600, 768, 1023)
    for n in sizes:
        if n > cap:
            continue
        s = replace(base, n=n)
        if layout == "routes":
            for sends in ((0, 1, 32, 511, 512, 513) if n == 512 else (1,)):
                exercise(api, replace(s, sends=sends))
            if n == 1 and not api.host:
                for fault in ("wrong_source", "wrong_receive"):
                    exercise(api, replace(s, sends=1, fault=fault))
            continue
        exercise(api, s, minimal=n not in (511, 512, 513, 600, 1023))
        if layout == "single" and n == 512:
            for alias in ("plain", "escape"):
                exercise(api, replace(s, alias=alias))
        if api.host and layout in ("single", "nested") and n == 512 and cap > n:
            # More previews succeed now. Renew before crossing the query
            # limit so the new binding resolves its own FX identity at 512.
            api.bind()
            exercise(api, s, minimal=True)
        if layout == "remote":
            if n in (512, 600):
                for kind, sends in (("direct", 1), ("indirect", 2), ("sidechain", 3), ("parent", 0)):
                    exercise(api, replace(s, route=kind, sends=sends))
                if not api.host:
                    exercise(api, replace(s, fault="missing"))
                exercise(api, replace(s, fault="offline"))
            if n == 513:
                # The offline FX must now be detected in either track order.
                exercise(api, replace(s, fault="offline"))
                exercise(api, replace(s, reverse=True, fault="offline"))
            if n == 600:
                exercise(api, replace(s, reverse=True))
                exercise(api, replace(s, reverse=True, fault="offline"))
    if layout == "single" and not api.host and cap >= 512:
        for count in (4, 64, 65, 513, 4096):
            exercise(api, Scene("single", 512, params=count))
        for problem in ("8MiB", "8MiB+1"):
            exercise(api, Scene("single", 8, fault=problem))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--host", action="store_true")
    modes.add_argument("--timed-model", action="store_true", help="Also requires the shared lock")
    parser.add_argument("--layout", choices=LAYOUTS, action="append")
    parser.add_argument("--cap", type=int, choices=(1, 8, 64, 128, 256, 384, 511, 512, 513, 600, 1023), default=600)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    if args.timed_model:
        from fx_budget_host import owned
        owned()
    for layout in args.layout or LAYOUTS:
        if args.host:
            from fx_budget_host import isolated
            with isolated(layout, ACTION, PROBE, emit) as api:
                matrix(api, layout, args.cap)
        else:
            matrix(Model(args.timed_model), layout, args.cap)
        emit(event="done", layout=layout, cap=args.cap, host=args.host)


if __name__ == "__main__":
    main()
