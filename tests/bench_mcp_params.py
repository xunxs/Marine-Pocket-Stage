"""Opt-in comparison of three FX readers on one isolated VST3 instance."""
import argparse
import asyncio
import itertools
import json
from pathlib import Path
import random
import statistics
import subprocess
import time

from check_mcp import ROOT, compile_host, host
from check_mcp_writes import reviewed_client


def readers(action):
    # Only the FX module changes. Keep the same host, other Lua modules and
    # stdio client. These two baselines share the current Action interface.
    source = action.read_text("utf8")
    module = (ROOT / "src/mcp/fx.lua").read_text("utf8")
    assert source.count(module) == 1
    variants = {}
    for revision in ("6bc02c0", "edd887f"):
        previous = subprocess.check_output(["git", "show", revision + ":src/mcp/fx.lua"],
                                           cwd=ROOT, encoding="utf8")
        variants[revision] = source.replace(module, previous)
    return dict(variants, current=source)


async def exercise(profile, qa, proc, name, searches):
    assert profile.parent.name.startswith("MCP-qa-")
    action = profile / "Scripts/MarineMCP/Read.lua"
    sources = readers(action)
    out = profile.parent / "fx-pages.json"
    runs = []
    qa("review")
    qa("auto")
    async with reviewed_client(profile) as call:
        ref = (await call("project_get"))["project_ref"]
        catalog = await call("fx_list", project_ref=ref, installed=dict(format="VST3", name_contains=name))
        if catalog["total"] != 1:
            raise ValueError("Choose one VST3 from " + repr([p["name"] for p in catalog["installed"]]))
        plugin, = catalog["installed"]
        plan = await call("changes_preview", project_ref=ref, operations=[
            dict(op="track.create", name="QA", local_ref="local_fx"),
            dict(op="fx.add", track_ref="local_fx", plugin_ref=plugin["plugin_ref"])])
        result = await call("changes_apply", plan_id=plan["plan_id"], idempotency_key="load")
        for _ in range(300):
            if result["state"] != "running":
                break
            await asyncio.sleep(.2)
            result = await call("changes_status", idempotency_key="load")
        assert result["state"] == "applied", result
        fx = result["verified"][1]["fx_ref"]
        print(plugin["name"], out)
        await asyncio.sleep(1)

        async def page(**kwargs):
            start = time.perf_counter_ns()
            reply = await call("fx_list", project_ref=ref, fx_ref=fx, **kwargs)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            return reply, reply["tracks"][0]["fx"][0]["parameters"], elapsed

        stamps = {}

        async def walk(version, limit, trial):
            action.write_text(sources[version], "utf8")
            times, items, tokens, kwargs = [], [], [], {}
            start = time.perf_counter_ns()
            while True:
                reply, rows, ms = await page(limit=limit, **kwargs)
                times.append(ms)
                items.extend(rows)
                if "next_cursor" not in reply:
                    break
                kwargs["cursor"] = reply["next_cursor"]
                tokens.append(reply["next_cursor"])
            elapsed = (time.perf_counter_ns() - start) / 1e6
            assert [p["index"] for p in items] == list(range(reply["total"]))
            if version != "6bc02c0":
                assert stamps.setdefault(limit, tokens) == tokens
            if trial >= 0:
                runs.append(dict(version=version, case=f"walk{limit}", trial=trial, ms=elapsed, pages=times))
                print(trial, version, len(items), "params", len(times), "pages", round(elapsed, 2), "ms")
            return items

        # Warm each variant, obtain its own cursors and compare the protected
        # cursor with its predecessor. The oldest reader has a different stamp.
        expected, cursors, jobs, hits = None, {}, {}, {}
        orders = list(itertools.permutations(sources))
        rng = random.Random(32)
        try:
            for version in sources:
                items = await walk(version, 64, -1)
                assert expected is None or items == expected
                expected = items
                queries = [("first32", {}), ("first64", dict(limit=64))]
                queries.extend(("search/" + q, dict(search=q)) for q in searches)
                jobs[version] = []
                for key, args in queries:
                    reply, rows, _ = await page(**args)
                    term = args.get("search", "").lower()
                    matches = [p for p in items if term in p["name"].lower()]
                    limit = args.get("limit", 32)
                    assert reply["total"] == len(matches) and rows == matches[:limit]
                    assert ("next_cursor" in reply) == (len(matches) > limit)
                    hits[key] = len(matches)
                    jobs[version].append((key, args, rows, len(matches)))
                    if "next_cursor" in reply:
                        cursor = reply["next_cursor"]
                        if version == "current":
                            assert cursor == cursors[key], key
                        cursors[key] = cursor
                        args = dict(args, cursor=cursor)
                        _, rows, _ = await page(**args)
                        assert rows == matches[limit:2*limit]
                        jobs[version].append((key + "/next", args, rows, len(matches)))
            print("Matching rows and protected cursors", hits)
            for i, order in enumerate(orders):
                for limit in (32, 64) if i % 2 == 0 else (64, 32):
                    for version in order:
                        actual = await walk(version, limit, i)
                        assert actual == expected
                for j, sequence in enumerate(orders):
                    indices = list(range(len(jobs["current"])))
                    rng.shuffle(indices)
                    for version in sequence:
                        action.write_text(sources[version], "utf8")
                        for index in indices:
                            key, args, wanted, count = jobs[version][index]
                            reply, rows, ms = await page(**args)
                            assert reply["total"] == count and rows == wanted
                            runs.append(dict(version=version, case=key, trial=i*len(orders)+j, ms=ms))
                out.write_text(json.dumps(dict(plugin=plugin["name"], hits=hits, runs=runs)), "utf8")
        finally:
            action.write_text(sources["current"], "utf8")
        qa("undoBatch")
        assert (await call("project_get"))["track_count"] == 0
    qa("save")
    qa("exit")
    assert proc.wait(timeout=60) == 0
    print("Medians (ms)", *sources)
    for case in sorted({r["case"] for r in runs}):
        print(case, *(round(statistics.median(r["ms"] for r in runs
                     if r["case"] == case and r["version"] == v), 3) for v in sources))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--vst-dir", type=Path, required=True)
    parser.add_argument("--plugin", required=True, help="Unique VST3 name in the isolated scan directory")
    parser.add_argument("--search", nargs="+", default=["filter", "gain", "a"])
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), None, size=0, vst_dir=args.vst_dir) as values:
        asyncio.run(exercise(*values, args.plugin, args.search))
