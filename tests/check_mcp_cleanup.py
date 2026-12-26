"""Real-host round trips for buses, removal, stale plans and one-step undo."""
import argparse
import asyncio
from pathlib import Path
from check_mcp import host, compile_host
from check_mcp_writes import reviewed_client, decide


async def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    qa("review")
    async with reviewed_client(profile) as call:
        baseline = await call("project_get")
        assert baseline["saved"] and baseline["track_count"] == 0
        ref = baseline["project_ref"]
        source = profile.parent / "lab.rpp"
        saved_bytes = source.read_bytes()

        async def plan(*ops, error=None):
            return await call("changes_preview", error, project_ref=ref, operations=ops)

        async def apply(key, *ops, deny=False):
            preview = await plan(*ops)
            assert preview["expires_in_seconds"] == 600
            req = dict(full=True, plan_id=preview["plan_id"], idempotency_key=key)
            data = await call("changes_apply", **req)
            assert data["state"] == "awaiting_confirmation"
            decide(proc, not deny)
            if deny:
                return await call("changes_status", "USER_DECLINED", idempotency_key=key)
            for _ in range(300):
                data = await call("changes_status", idempotency_key=key, full=True)
                if data["state"] == "applied":
                    break
                await asyncio.sleep(.05)
            assert data["state"] == "applied" and data["undo_label"]
            assert data["writes_performed"] == len(ops), data
            assert data == await call("changes_apply", **req)
            print(key, len(ops), "ops", data["write_steps"], "steps")
            return data

        async def routes():
            return (await call("routing_get", project_ref=ref, track_refs=[src], direction="sends"))["tracks"][0]

        async def timeline(view):
            return (await call("timeline_get", project_ref=ref, view=view))[view]

        async def chain():
            return (await call("fx_list", project_ref=ref, track_refs=[src]))["tracks"][0]["fx"]

        tree = await apply("tree", dict(op="track.create", name="Bus", local_ref="local_bus"),
                           dict(op="track.create", name="Child", local_ref="local_child",
                                parent_local_ref="local_bus"))
        src, parent = tree["local_refs"]["local_child"], tree["local_refs"]["local_bus"]
        disable = dict(op="routing.set_main_send", track_ref=src, enabled=False)
        down = dict(op="routing.add_send", source_ref=parent, destination_ref=src,
                    source_channels=[1, 2], destination_channels=[1, 2])
        await plan(down, disable, error="FEEDBACK_BLOCKED")
        await apply("parent_to_child", disable, down)
        assert not (await routes())["main_send"]
        await plan(dict(disable, enabled=True), error="FEEDBACK_BLOCKED")
        qa("undoBatch")
        assert (await routes())["main_send"]
        qa("undoBatch")
        assert (await call("project_get"))["track_count"] == 0

        make = [dict(op="track.create", name=f"Part {i}", local_ref=f"local_{i}") for i in range(20)]
        ids = (await apply("create", *make))["local_refs"]
        src, bus = ids["local_0"], ids["local_1"]
        err = await call("fx_list","INVALID_ARGUMENTS",project_ref=ref,track_refs=[src],limit=1)
        assert "Pagination" in err["reason"]
        err = await call("envelope_get","INVALID_ARGUMENTS",project_ref=ref,track_ref=src,
                         lane="fx",start_ms=0,end_ms=1)
        assert "fx_ref" in err["reason"]
        send = dict(op="routing.add_send",source_ref=src,destination_ref=bus,source_channels=[1,2],
                    destination_channels=[1,2])
        bad = await plan(dict(send,position="invalid"),error="INVALID_ARGUMENTS")
        assert bad["path"]==["operations",0,"position"] and bad["writes_performed"]==0, bad
        main = dict(op="routing.set_main_send",track_ref=src,enabled=False)
        for pos,code in [("pre_fx",1),("post_fx",3),("post_fader_post_pan",0)]:
            spec = dict(send,position=pos,send_midi=True)
            await apply("bus_"+pos,spec,main)
            live = await routes()
            assert not live["main_send"] and len(live["sends"]) == 1
            assert live["sends"][0]["mode_id"]==code and live["sends"][0]["midi_enabled"]
            assert live["sends"][0]["position"]==pos
            assert (await plan(spec,main))["state"]=="already_satisfied"
            await plan(send,error="SEND_CONFLICT")
            qa("undoBatch")
            assert (await routes())["main_send"] and not (await routes())["sends"]
        # Repeated identity checks must not spend the route reply budget.
        fanout = [dict(send,destination_ref=ids[f"local_{i}"]) for i in range(1,20)]
        await apply("fanout",*fanout)
        await apply("prune",*(dict(x,op="routing.remove_send") for x in fanout))
        assert not (await routes())["sends"]
        qa("undoBatch")
        assert len((await routes())["sends"])==19
        qa("undoBatch")
        assert not (await routes())["sends"]
        await apply("make_route",send,main)
        await apply("remove",dict(send,op="routing.remove_send"))
        assert not (await routes())["sends"]
        qa("undoBatch")
        assert len((await routes())["sends"])==1
        await apply("reopen",dict(main,enabled=True))
        assert (await routes())["main_send"]
        await apply("init",dict(op="region.add",name="Intro",start_ms=0,end_ms=800),
                    dict(op="fx.add",plugin="ReaEQ",track_ref=src),
                    dict(op="fx.add",plugin="ReaComp",track_ref=src),
                    dict(op="item.insert_midi",track_ref=src,name="Keys",start_tick=0,length_ticks=960,
                         notes=[dict(tick=0,pitch=60,duration=90,velocity=64)]))
        item = (await timeline("items"))[0]
        cleanup = dict(op="item.delete",item_ref=item["item_ref"],item_version=item["item_version"])
        await plan(dict(cleanup,item_version="0"*16),error="ITEM_CHANGED")
        await apply("item",cleanup)
        assert not await timeline("items")
        qa("undoBatch")
        assert len(await timeline("items"))==1
        region = (await timeline("markers"))[0]
        await apply("region",dict(op="region.delete",number=region["number"],start_ms=region["start_ms"]))
        assert not await timeline("markers")
        qa("undoBatch")
        effects = await chain()
        assert len(effects)==2
        await apply("effects",*(dict(op="fx.delete",fx_ref=f["fx_ref"]) for f in effects))
        assert not await chain()
        qa("undoBatch")
        assert len(await chain())==2
        deletes = [dict(op="track.delete",track_ref=ids[f"local_{i}"]) for i in range(20)]
        repeated = await plan(*deletes, deletes[0], error="DUPLICATE_OPERATION")
        assert repeated["writes_performed"] == 0 and "same target" in repeated["next_step"]
        stale = await plan(*deletes)
        await apply("after_preview",dict(op="track.set_gain",track_ref=src,delta_db=-2))
        rejected = await call("changes_apply","PLAN_CHANGED",plan_id=stale["plan_id"],idempotency_key="stale")
        assert "Do not resubmit" in rejected["next_step"]
        assert (await call("project_get"))["track_count"]==20
        qa("undoBatch")
        await apply("reject",*deletes,deny=True)
        assert (await call("project_get"))["track_count"]==20
        await apply("tracks",*deletes)
        empty = await call("project_get")
        assert empty["track_count"] == 0 and not await timeline("items")
        assert empty["saved"] is True and empty["dirty"] is True
        assert source.read_bytes() == saved_bytes
        print("All 20 tracks deleted, zero items, saved=true, dirty=true, original RPP unchanged")
        qa("undoBatch")
        assert (await call("project_get"))["track_count"]==20
        assert len(await chain())==2 and len(await timeline("items"))==1 and len((await routes())["sends"])==1
        print("20 tracks restored, FX, item and send intact")
    qa("save")
    qa("exit")
    assert proc.wait(timeout=8)==0


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--reaper",type=Path,required=True)
    parser.add_argument("--dll",type=Path)
    parser.add_argument("--scan-cache",type=Path)
    args=parser.parse_args()
    with host(args.reaper,args.dll or compile_host(),args.scan_cache,size=0) as values:
        asyncio.run(exercise(*values))
