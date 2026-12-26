"""Stage 4: real stock FX, a native container and 200 disposable tracks."""
import argparse
import asyncio
from pathlib import Path
import time

from check_mcp import Bridge, compile_host, host
from check_mcp_writes import decide, review, reviewed_client
from server import invoke
from build_lab import make_lab


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("fxSetup", timeout=15)
    qa("review")
    bridge = Bridge(profile)
    async with reviewed_client(profile) as call:
        project = await call("project_get", full=True)
        ref = project["project_ref"]
        assert project["limits"]["rename_operations"] == 80
        rows = (await call("tracks_list", project_ref=ref, limit=200, fields=["track_ref"]))["tracks"]
        ids = [t["track_ref"] for t in rows]
        assert len(ids) == 200

        async def tree(index):
            data = await call("fx_list", project_ref=ref, track_refs=[ids[index]])
            return data["tracks"][0]["fx"]

        async def params(fx, **kw):
            return await call("fx_list", project_ref=ref, fx_ref=fx, **kw)

        async def plan(ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=ops)

        async def submit(p, key, error=None, during=None):
            args = dict(plan_id=p["plan_id"], idempotency_key=key)
            assert (await call("changes_apply", **args))["state"] == "awaiting_confirmation"
            assert review(proc.pid)
            if during:
                qa(during)
            decide(proc)
            result = await call("changes_status", error, idempotency_key=key)
            assert await call("changes_apply", error, **args) == result and not review(proc.pid)
            if not error:
                assert result["state"] == "applied" and result["undo_label"].startswith("MARINE MCP")
            return result

        def bypass(fx, value=True):
            return dict(op="fx.set_bypass", fx_ref=fx, bypassed=value)

        before = qa("state")
        group, comp, eq = await tree(4)
        parent, fx, other = [n["fx_ref"] for n in (group,comp,eq)]
        assert comp["name"] == eq["name"] == "Lead" and fx != other
        assert comp["parent_fx_ref"] == eq["parent_fx_ref"] == parent and group["container"]
        assert "ReaComp" in comp["plugin_name"] and "ReaEQ" in eq["plugin_name"]
        page = await params(fx,limit=2)
        first = page["tracks"][0]["fx"][0]["parameters"][0]
        assert first["name"] == "Threshold" and "dB" in first["display"] and first["value_normalized"]==.5
        assert "Hz" in (await params(other,limit=1))["tracks"][0]["fx"][0]["parameters"][0]["display"]
        rest = await params(fx,cursor=page["next_cursor"])
        tail = rest["tracks"][0]["fx"][0]["parameters"]
        assert len(tail)==page["total"]-2 and tail[0]["index"]==2 and not rest.get("next_cursor")
        # Cross the native/Lua boundary in both directions on the same nested FX.
        # Fail if we accidentally time/test two copies of the fallback.
        action = profile / "Scripts/MarineMCP/Read.lua"
        source = action.read_bytes()
        entry = b"if r.MarineRead_ParamPage and"
        scanned = b"if total>=0 then"
        assert source.count(entry) == source.count(scanned) == 1
        try:
            action.write_bytes(source.replace(scanned, b'assert(total>=0,"native scan unavailable")\n    ' + scanned))
            native = await params(fx, limit=2)
            filtered = await params(fx, limit=1, search="E")
            assert native == page and filtered["total"] > 1
            action.write_bytes(source.replace(entry, b"if false and"))
            assert await params(fx, limit=2) == native
            assert await params(fx, cursor=native["next_cursor"]) == rest
            assert await params(fx, limit=1, search="E") == filtered
            more = await params(fx, search="E", cursor=filtered["next_cursor"])
        finally:
            action.write_bytes(source)
        assert await params(fx, search="E", cursor=filtered["next_cursor"]) == more
        print("Native and Lua FX pages, searches and continuation tokens agree")
        await call("fx_list","STALE_CURSOR",project_ref=ref,fx_ref=other,cursor=page["next_cursor"])
        assert "fx.param_search" in project["features"]
        hit = await params(fx, search="thResHold")
        assert hit["tracks"][0]["fx"][0]["parameters"] == [first] and hit["total"] == 1
        miss = await params(fx, search=".*")
        assert miss["total"] == 0 and not miss["tracks"][0]["fx"][0]["parameters"] and "next_cursor" not in miss
        await call("fx_list", "STALE_CURSOR", project_ref=ref, fx_ref=fx, cursor=page["next_cursor"], search="th")
        for invalid in (dict(track_refs=[ids[4]]), dict(installed={})):
            bad = await call("fx_list", "INVALID_ARGUMENTS", project_ref=ref, search="th", **invalid)
            assert "fx_ref" in bad["reason"]
        bad = await call("fx_list", "INVALID_ARGUMENTS", project_ref=ref, track_refs=[ids[4]], limit=65)
        assert "not track_refs" in bad["reason"] and "next_step" not in bad
        param = dict(op="fx.set_param",fx_ref=fx,param_ref=first["param_ref"],value_normalized=.4)
        stale = await plan([dict(param,fx_ref=other)],"STALE_PARAM")
        assert "param_ref" in stale["next_step"] and "marine_fx_list" in stale["next_step"]
        await plan([dict(param,value_normalized=2)],"invalid")
        await plan([dict(param,unit="dB")],"invalid")
        await plan([dict(param,param_ref=tail[-3]["param_ref"])],"USE_FX_BYPASS")
        for duplicate in (param, dict(param, value_normalized=.6)):
            rejected = await plan([param, duplicate], "DUPLICATE_OPERATION")
            assert rejected["state"] == "rejected" and rejected["writes_performed"] == 0
            assert all(k in rejected["next_step"] for k in ("conflicting", "same target", "preview"))
        assert (await plan([param]))["state"] == "previewed"
        print("Duplicate and conflicting FX writes rejected, single-parameter preview accepted")
        await plan([bypass(fx)]*33,"BAD_BATCH_SIZE")
        assert qa("state")==before and not review(proc.pid)
        print("Nested aliases, units, page identity, read-only state, parameter and batch limits OK")

        mixed = [dict(op="track.rename",track_ref=ids[4],name="Bus A"),param,bypass(other)]
        p = await plan(mixed)
        assert "dB" in p["confirmation_text"] and "ReaEQ" in p["confirmation_text"]
        result = await submit(p,"mixed")
        actual = result["verified"][1]["parameter"]
        assert abs(actual["value_normalized"]-.4)<1e-6 and "dB" in actual["display"]
        assert (await tree(4))[2]["bypassed"]
        assert (await plan(mixed))["state"]=="already_satisfied"
        qa("undoBatch")
        assert (await tree(4))==[group,comp,eq]
        assert (await params(fx,limit=1))["tracks"][0]["fx"][0]["parameters"][0]==first
        print("Mixed rename + nested parameter + bypass, retry, no-op and one undo OK",actual["display"])

        # Simulate a plug-in rejecting the second FX edit. Restore the actual
        # setting and the preceding rename, without calling global Undo.
        action = profile / "Scripts/MarineMCP/Read.lua"
        original = action.read_text("utf8")
        try:
            fault = original.replace("local ok=setFx(step,step.after)",
                                     'local ok=step.kind~="bypass" and setFx(step,step.after)')
            assert fault!=original
            action.write_text(fault,"utf8")
            failed = await submit(await plan(mixed),"fx_failure","FX_WRITE_FAILED")
            assert failed["state"]=="rolled_back" and len(failed["restored_steps"])==3
            assert (await params(fx,limit=1))["tracks"][0]["fx"][0]["parameters"][0]==first
            assert (await tree(4))==[group,comp,eq]
            assert qa("facts")=="200|Orchestra|1|2"
        finally:
            action.write_text(original,"utf8")
        print("FX failure: name, bypass and value restored OK")
        await submit(await plan([bypass(parent)]),"container")
        state = await tree(4)
        assert state[0]["bypassed"] and state[1]["enabled"] and not state[1]["effective_enabled"]
        qa("undoBatch")
        await submit(await plan(mixed),"manual","PLAN_CHANGED","fxManual")
        assert abs((await params(fx,limit=1))["tracks"][0]["fx"][0]["parameters"][0]["value_normalized"]-.3)<1e-6
        qa("fxRestore")
        await submit(await plan(mixed),"parent","PLAN_CHANGED","fxParent")
        qa("fxParent")
        print("Container bypass distinguished from child, manual edits during confirmation preserved")

        # Measure only local IPC + host work. Repeated previews never call apply.
        sample = ids[:80]
        start = time.perf_counter()
        single = [bridge.query("fx "+t)["tracks"][0] for t in sample]
        serial = (time.perf_counter()-start)*1000
        start = time.perf_counter()
        batch = bridge.query("fx "+",".join(sample))["tracks"]
        combined = (time.perf_counter()-start)*1000
        assert single==batch and len(batch)==80
        assert (await call("fx_list",project_ref=ref,track_refs=sample))["tracks"]==batch
        print(f"80 FX trees: 80 calls {serial:.2f} ms, one call {combined:.2f} ms")
        effect_ops = [bypass(t["fx"][0]["fx_ref"]) for t in batch[7:39]]
        assert len(effect_ops)==32
        renames = [dict(op="track.rename",track_ref=t["track_ref"],name=f"管弦乐组 / 弦乐编排 {i:03d}")
                   for i,t in enumerate(rows[:80])]
        await plan(renames+[renames[0]],"invalid")
        await call("fx_list","invalid",project_ref=ref,track_refs=ids[:81])
        assert bridge.query("batch "+" ".join(["b,"+fx+",1"]*33))["error"]=="BAD_BATCH_SIZE"
        await plan([dict(op,name="音"*100) for op in renames],"invalid")
        await plan([dict(op,name="音"*70) for op in renames],"BATCH_TOO_LARGE")
        for key,ops in (("rename80",renames),("bypass32",effect_ops)):
            times=[]
            for _ in range(10):
                start=time.perf_counter()
                trial=invoke(bridge,"marine_changes_preview",dict(project_ref=ref,operations=ops))
                times.append((time.perf_counter()-start)*1000)
                assert trial.get("state")=="previewed",trial.get("error")
            wire=33+len("batch")+sum(1+len("n,"+op["track_ref"]+","+op["name"].encode().hex())
                if "name" in op else 1+len("b,"+op["fx_ref"]+",1") for op in ops)
            print(key,"wire bytes",wire,"10 previews p50/max ms",round(sorted(times)[4],2),round(max(times),2))
            done=await submit(await plan(ops),key)
            assert len(done["verified"])==len(ops)
            if key=="rename80":
                updated=(await call("tracks_list",project_ref=ref,limit=80,fields=["track_ref"]))["tracks"]
                assert [t["name"] for t in updated]==[op["name"] for op in ops]
            else:
                handled=(await call("fx_list",project_ref=ref,track_refs=ids[7:39]))["tracks"]
                assert all(t["fx"][0]["bypassed"] for t in handled)
            qa("undoBatch")
            assert (await call("tracks_list",project_ref=ref,limit=200,fields=["track_ref"]))["tracks"]==rows
            assert (await tree(7))[0]["enabled"]

        original = (await tree(3))[1]["fx_ref"]
        qa("fxOffline")
        await plan([bypass(original)],"FX_OFFLINE")
        qa("fxOnline")
        pending=await plan([bypass(original)])
        qa("fxReplace")
        stale = await call("changes_apply","STALE_FX",plan_id=pending["plan_id"],idempotency_key="replace")
        assert "track_refs" in stale["next_step"] and "marine_fx_list" in stale["next_step"]
        assert not review(proc.pid)
        await submit(await plan(mixed),"move","PLAN_CHANGED","fxMove")
        new_tree=await tree(4)
        assert new_tree[2]["fx_ref"]==fx and new_tree[1]["fx_ref"]==other
        qa("fxMove")
        qa("fxEnvelope")
        await plan([param],"PARAM_CONTROLLED")
        print("Offline, same-name replacement, container reorder and automation refused OK")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8)==0


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--reaper",type=Path,required=True)
    parser.add_argument("--dll",type=Path)
    parser.add_argument("--scan-cache",type=Path)
    parser.add_argument("--demo",action="store_true",help="Build a separate seven-track stock FX demo")
    args=parser.parse_args()
    dll=args.dll or compile_host()
    if args.demo:
        with host(args.reaper,dll,args.scan_cache,size=7) as (profile,qa,proc):
            qa("fxSetup")
            qa("exit")
            assert proc.wait(timeout=8)==0
        print(make_lab(args.reaper,dll,fx_sample=profile.parent/"lab.rpp"))
    else:
        with host(args.reaper,dll,args.scan_cache,size=200) as values:
            asyncio.run(exercise(*values))
