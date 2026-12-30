"""Opt-in real-host tests. No interaction with the daily profile or process."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/mcp"))
from build_lab import make_profile, compile_host, install_deck
from bridge import Bridge


def check_bound_tools(tools, *, reviewed=False, deck=True):
    """A visible deck cue is the only side effect available to a READ client."""
    catalog = {t.name: t.annotations for t in tools}
    expected = {"marine_project_get", "marine_tracks_list", "marine_timeline_get", "marine_routing_get",
                "marine_envelope_get", "marine_fx_list", "marine_audio_measure", "marine_changes_preview"}
    effects = set()
    if deck:
        expected.add("marine_deck_point")
        effects.add("marine_deck_point")
    if reviewed:
        expected.update(("marine_audio_listen", "marine_changes_apply", "marine_changes_status"))
        effects.add("marine_changes_apply")
    assert len(tools) == len(expected) and catalog.keys() == expected
    assert all(a.readOnlyHint is (name not in effects) for name, a in catalog.items())
    if deck:
        cue = catalog["marine_deck_point"]
        assert cue.destructiveHint is False and cue.idempotentHint is False and cue.openWorldHint is False


@contextmanager
def host(exe, dll, cache, deck=None, size=200, audio=False, vst_dir=None, unsaved=False, langpack=None):
    profile = make_profile(dll, exe, cache, qa=True, tracks=size, audio=audio)
    if langpack:
        (profile / "LangPack").mkdir()
        shutil.copyfile(langpack, profile / "LangPack" / langpack.name)
        ini = profile / "reaper.ini"
        ini.write_text(ini.read_text("utf8").replace("[reaper]", "[reaper]\nlangpack="+langpack.name), "utf8")
    if vst_dir:
        # Restrict external plug-in discovery to the fixture directory.
        ini = profile / "reaper.ini"
        paths = str(vst_dir.resolve(strict=True))
        ini.write_text(ini.read_text("utf8").replace("vstpath64=", "vstpath64="+paths+";"), "utf8")
    if deck:
        install_deck(profile, deck)
    if unsaved:
        (profile / "unsaved-fixture").touch()
    print(profile)
    shutil.copyfile(ROOT / "tests/mcp_fixture.lua", profile / "Scripts/__startup.lua")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    start = time.monotonic()
    proc = subprocess.Popen([exe, "-newinst", "-nosplash", "-cfgfile", profile / "reaper.ini",
                             *([] if unsaved else [profile.parent / "lab.rpp"])], cwd=profile, startupinfo=startup)
    serial = 0

    def qa(cmd=None, timeout=6):
        nonlocal serial
        serial += 1
        prefix = f"{serial} {cmd}" if cmd else "ready"
        if cmd:
            tmp = profile / "qa.tmp"
            tmp.write_text(prefix, "utf8")
            # Windows briefly locks the destination while the fixture reads it.
            for attempt in range(10):
                try:
                    tmp.replace(profile / "qa.cmd")
                    break
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(.01)
        end = time.monotonic() + timeout
        log = profile / "qa.log"
        while time.monotonic() < end and proc.poll() is None:
            if log.exists():
                for line in log.read_text("utf8").splitlines():
                    if line.startswith(prefix + " "):
                        assert " ERR " not in line, line
                        return line[len(prefix) + 1:]
            time.sleep(.01)
        import win32gui
        import win32process
        titles = []
        def find(hwnd, _):
            if win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid:
                titles.append(win32gui.GetWindowText(hwnd))
        win32gui.EnumWindows(find, None)
        raise RuntimeError(prefix, proc.poll(), [i for i in titles if i][:10])

    try:
        print(qa(timeout=35), "ready seconds", round(time.monotonic()-start, 3))
        yield profile, qa, proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


async def client(profile):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(ROOT / "src/mcp/server.py"), "--profile", str(profile)])
    start = time.perf_counter()
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        protocol = (await session.initialize()).protocolVersion
        tools = (await session.list_tools()).tools
        check_bound_tools(tools)

        async def call(name, error=None, **args):
            reply = await session.call_tool("marine_" + name, args)
            assert bool(reply.isError) == bool(error), (name, reply.content[0].text[:160])
            info = reply.structuredContent
            if error and error != "invalid":
                assert info["error"] == error, info
            return info

        route = dict(track_name="Kick", destination_name="Bass", destination_pair_first=3)
        one = await call("routing_get", **route)
        assert one["tracks"][0]["connection"] == "connected"
        print("MCP", protocol, "cold to route ms", round((time.perf_counter()-start)*1000, 2))
        item = one["tracks"][0]["sends"][0]
        assert item["panel_pair"] == "3/4" and not item["midi_enabled"] and item["source_first"] == 1
        assert "peer" not in item and "track_ref" not in one["tracks"][0]
        one = await call("routing_get", full=True, **route)
        item = one["tracks"][0]["sends"][0]
        project = await call("project_get", full=True)
        assert project["read_only"] and not project["writes"] and project["name"] == "lab.rpp"
        ref = project["project_ref"]
        assert project["capabilities"] == [t.name for t in tools]
        assert project["saved"] and isinstance(project["dirty"], bool)
        limits = project["limits"]
        pages = {
            "tracks_list": ("tracks_page", {}),
            "envelope_get": ("envelope_page", dict(lane="volume", track_ref=one["tracks"][0]["track_ref"],
                                                   start_ms=0, end_ms=1000)),
            "timeline_get": ("timeline_page", {}),
            "routing_get": ("routing_page", dict(track_refs=[one["tracks"][0]["track_ref"]], direction="sends")),
            "fx_list": ("fx_installed_page", dict(installed={})),
        }
        for name, (field, args) in pages.items():
            maximum = limits[field]
            schema = next(t.inputSchema for t in tools if t.name == "marine_" + name)
            assert maximum == schema["properties"]["limit"]["maximum"]
            await call(name, project_ref=ref, limit=maximum, **args)
            invalid = await call(name, "INVALID_ARGUMENTS", project_ref=ref, limit=maximum+1, **args)
            assert invalid["path"] == ["limit"] and str(maximum) in invalid["next_step"]
        print("READ paging limits: published schema, project limits, max accepted and max+1 rejected OK")
        await call("project_get", "invalid", confirmed=True)
        await call("changes_apply", "READ_ONLY", plan_id="plan_" + "0"*32, idempotency_key="no_write")
        await call("tracks_list", "PROJECT_CHANGED", project_ref="p_" + "0"*32)
        cursor = (await call("tracks_list", project_ref=ref, limit=2, fields=[]))["next_cursor"]
        page2 = await call("tracks_list", project_ref=ref, cursor=cursor, limit=2, fields=[])
        assert page2["tracks"][0]["number"] == 3 and set(page2["tracks"][0]) == {"name", "number"}
        default = await call("tracks_list", project_ref=ref, cursor=cursor, limit=2)
        assert default["tracks"] == page2["tracks"]
        detailed = await call("tracks_list", project_ref=ref, cursor=cursor, limit=2, fields=[], full=True)
        explicit = await call("tracks_list", project_ref=ref, cursor=cursor, limit=2, fields=["track_ref"])
        assert explicit["tracks"] == detailed["tracks"] and detailed["project_ref"] == ref
        assert "track_ref" in explicit["tracks"][0] and "project_ref" not in default
        await call("tracks_list", "STALE_CURSOR", project_ref=ref, cursor=cursor, name_contains="Drums")
        duplicates = await call("routing_get", "AMBIGUOUS_TRACK", track_name="Snare")
        choices = duplicates["candidates"]
        assert [c["parent_name"] for c in choices] == ["Drums", "Orchestra"]
        refs = [c["track_ref"] for c in choices]
        assert refs[0] != refs[1]
        selected = await call("routing_get", project_ref=ref, track_refs=refs)
        assert [t["number"] for t in selected["tracks"]] == [3, 6]
        tracks = await call("tracks_list", project_ref=ref, name_contains="木管")
        assert len(tracks["tracks"]) == 1 and tracks["tracks"][0]["number"] == 7
        none = await call("routing_get", full=True, track_name="Orchestra", destination_name="Bass",
                          destination_pair_first=3)
        assert none["tracks"][0]["connection"] == "not_connected"
        missing = await call("routing_get", "TRACK_NOT_FOUND", track_name="Missing",
                             destination_name="Bass", destination_pair_first=3)
        assert missing["connection"] == "unknown"
        bass = item["peer"]["track_ref"]
        receives = await call("routing_get", project_ref=ref, track_refs=[bass], direction="receives")
        assert receives["tracks"][0]["receives"][0]["peer"]["name"] == "Kick"
        fx = (await call("fx_list", project_ref=ref, track_refs=[bass]))["tracks"][0]["fx"]
        print("FX metadata", [(f["name"],f.get("plugin_name")) for f in fx])
        assert len(fx)==2 and not fx[0]["enabled"] and all(f.get("alias")=="Lead" for f in fx)
        assert "ReaEQ" in fx[0]["plugin_name"] and "ReaComp" in fx[1]["plugin_name"]
        params = await call("fx_list", project_ref=ref, fx_ref=fx[1]["fx_ref"], search="thresh")
        assert params["total"] == 1 and params["tracks"][0]["fx"][0]["parameters"][0]["name"] == "Threshold"

        kick = one["tracks"][0]["track_ref"]
        orchestra = none["tracks"][0]["track_ref"]
        drums = one["tracks"][0]["parent_ref"]
        page = await call("routing_get", project_ref=ref, track_refs=[kick], direction="sends", limit=1)
        assert page["total"] == 1 and page["tracks"][0]["sends"] == [item]
        woodwinds = [tracks["tracks"][0]["track_ref"]]
        query = dict(project_ref=ref, track_refs=woodwinds, direction="sends", limit=1)
        first = await call("routing_get", **query)
        second = await call("routing_get", **query, cursor=first["next_cursor"])
        assert second == await call("routing_get", project_ref=ref, track_refs=woodwinds, direction="sends",
                                    cursor=first["next_cursor"])
        assert first["total"] == second["total"] == 2 and "next_cursor" not in second
        sends = [p["tracks"][0]["sends"][0] for p in (first, second)]
        assert [s["index"] for s in sends] == [0, 1]
        assert {s["peer"]["track_ref"] for s in sends} == {kick, drums}
        await call("routing_get", "STALE_CURSOR", project_ref=ref, track_refs=woodwinds,
                   direction="receives", cursor=first["next_cursor"])
        await call("routing_get", "PAGE_REQUIRES_ONE_TRACK_AND_DIRECTION",
                   project_ref=ref, track_refs=woodwinds, limit=1)
        plan = dict(op="routing.add_send", source_ref=kick, destination_ref=bass,
                    source_channels=[1, 2], destination_channels=[3, 4],
                    allow_channel_expansion=True)

        async def preview(error=None, **updates):
            data = await call("changes_preview", error, project_ref=ref,
                              operations=[dict(plan, **updates)], observed_revision="r999999")
            if error != "invalid":
                assert data["preview_only"] and data["writes_performed"] == 0 and "plan_id" not in data
                if error:
                    assert data["state"] == "rejected" and not data.get("changes")
            return data

        same = await preview()
        assert same["state"] == "already_satisfied" and not same["changes"]
        diff = await preview(destination_ref=orchestra)
        assert diff["state"] == "previewed" and diff["revision_changed"]
        assert diff["changes"][0] == dict(target=orchestra, field="channel_count", before=2, after=4)
        assert diff["changes"][1]["to"] == [3,4] and "3/4" in diff["confirmation_text"]
        repeated = await preview(destination_ref=orchestra)
        assert repeated["changes"] == diff["changes"]
        assert repeated["warnings"] == ["DETECTOR_INPUT_NOT_VERIFIED"]
        stale = await call("changes_preview", "PROJECT_CHANGED", project_ref="p_" + "0"*32, operations=[plan])
        assert stale["state"] == "rejected" and stale["writes_performed"] == 0
        await preview("CHANNEL_EXPANSION_REQUIRED", destination_ref=orchestra, allow_channel_expansion=False)
        await preview("SAME_TRACK", destination_ref=kick)
        await preview("STALE_TARGET", destination_ref="t_"+"a"*12+"_"+"b"*32)
        await preview("SOURCE_CHANNELS_UNAVAILABLE", source_channels=[3,4])
        await preview("INVALID_CHANNEL_PAIR", destination_channels=[3,6])
        await preview("SEND_CONFLICT", send_midi=True)
        alt = await preview(destination_ref=orchestra, position="post_fx", send_midi=True)
        assert alt["changes"][-1]["send_midi"] and alt["changes"][-1]["position"]=="post_fx"
        await preview("invalid", confirmed=True)
        await call("changes_preview", "DUPLICATE_OPERATION", project_ref=ref, operations=[plan,plan])
        loop = await preview("FEEDBACK_BLOCKED", source_ref=bass, destination_ref=kick)
        assert [i["track_ref"] for i in loop["conflict_path"]] == [bass,kick,bass]
        folder = await preview("FEEDBACK_BLOCKED", source_ref=drums, destination_ref=kick)
        assert [i["track_ref"] for i in folder["conflict_path"]] == [drums,kick,drums]
        print("send preview: existing, 2->4, refusal, feedback via sends/parent, stale refs, invalid input OK")
        await call("fx_list", "STALE_TARGET", project_ref=ref, track_refs=["t_"+"a"*12+"_"+"b"*32])
        print("stdio discovery, bounds, duplicates, paging, reference, negative, FX checks OK")


def bench(bridge, cmd, n=30):
    samples = []
    for _ in range(n):
        before = time.perf_counter()
        result = bridge.query(cmd)
        samples.append((time.perf_counter()-before)*1000)
        assert "error" not in result, result
    print(cmd.split()[0], "n", n, "p50/p95/max ms",
          *(round(sorted(samples)[int(f*(n-1))], 2) for f in (.5, .95, 1)))
    return result


def check_popup(hwnd, required):
    """Check client-space bounds including the full captions, buttons and countdown."""
    import win32gui
    assert win32gui.IsWindowVisible(hwnd)
    _, _, width, height = win32gui.GetClientRect(hwnd)
    visible = {}

    def bounds(child, _):
        if not win32gui.IsWindowVisible(child):
            return
        control = win32gui.GetDlgCtrlID(child)
        rect = win32gui.GetWindowRect(child)
        x, y = win32gui.ScreenToClient(hwnd, rect[:2])
        r, b = win32gui.ScreenToClient(hwnd, rect[2:])
        assert 0 < x < r < width and 0 < y < b < height, (control, rect, width, height)
        for other, (left, top, right, bottom) in visible.items():
            assert x >= right or r <= left or y >= bottom or b <= top, (other, control)
        visible[control] = x, y, r, b

    win32gui.EnumChildWindows(hwnd, bounds, None)
    assert required <= visible.keys(), visible


def prompt(qa, proc, how):
    import win32gui
    import win32process
    def window():
        handles = []
        def find(hwnd, _):
            if (win32process.GetWindowThreadProcessId(hwnd)[1] == proc.pid and
                    win32gui.GetClassName(hwnd) == "MarineMCPReadOnlyDispatcher"):
                handles.append(hwnd)
        win32gui.EnumWindows(find, None)
        return handles[0] if handles else None
    before = win32gui.GetForegroundWindow()
    if how == "unbound":
        qa("status")
        info = window()
        check_popup(info, {2, 6, 10, 11, 13})
        assert "连接状态" in win32gui.GetWindowText(info)
    qa("example")
    hwnd = window()
    assert hwnd and win32gui.GetForegroundWindow() != hwnd
    check_popup(hwnd, {2, 3, 6, 10, 11, 13})
    owner = win32gui.GetWindow(hwnd, 4)
    assert win32process.GetWindowThreadProcessId(owner)[1] == proc.pid
    qa("example")
    assert window() == hwnd
    if how == "disconnect":
        qa("bind")
    elif how == "unbound":
        win32gui.PostMessage(win32gui.GetDlgItem(hwnd, 6), 0xF5, 0, 0)
    elif how == "expire":
        deadline = time.monotonic() + 30.5
        while time.monotonic() < deadline:
            assert win32gui.GetForegroundWindow() != hwnd
            time.sleep(.05)
    else:
        win32gui.PostMessage(hwnd, 16 if how == "close" else 273, 2 if how == "deny" else 3, 0)
    deadline = time.monotonic() + 2
    while window() and time.monotonic() < deadline:
        time.sleep(.02)
    assert not window(), how
    print("simulated confirmation", how, "same foreground", before == win32gui.GetForegroundWindow())


def check(profile, qa, proc):
    import asyncio
    b = Bridge(profile)
    assert b.query("project") == {"error": "NOT_BOUND"}
    before = qa("state")
    prompt(qa, proc, "unbound")
    assert not b.file.exists() and qa("state") == before
    qa("bind")
    assert b.file.read_text().startswith(str(proc.pid) + " ")
    qa("empty")
    result = b.query("project")
    assert result["track_count"] == 200 and result["host_ticks"] == 0
    address = b.file.read_text().split()[1]
    assert b"ACCESS_DENIED" in b._exchange(proc.pid, address, b"wrong project")
    assert b.query("run 40044") == {"error": "BAD_QUERY"}
    assert b.query("project;") == {"error": "BAD_QUERY"}
    path = b.file.parent / "Read.lua"
    saved = path.with_suffix(".missing")
    path.rename(saved)
    try:
        assert b.query("project") == {"error": "ACTION_UNAVAILABLE"}
    finally:
        saved.rename(path)
    # Exercise the real active-Action guard from a test-only copy. A second
    # claim must be empty, and a nested bind action cannot revoke this request.
    script = path.read_text("utf8")
    path.write_text(script.replace("local reader=(function()", """
assert(r.MarineRead_Claim()=="")
r.Main_OnCommand(r.NamedCommandLookup("_MARINE_MCP_READ"),0)
local reader=(function()"""), "utf8")
    try:
        assert b.query("project")["track_count"] == 200
    finally:
        path.write_text(script, "utf8")
    print("empty action, second claim, reentrant bind, missing script OK")
    assert qa("deckstate") == "running= hidden="
    prompt(qa, proc, "deny")
    prompt(qa, proc, "close")
    asyncio.run(client(profile))
    assert b.query("project")["host_ticks"] == 0
    print("event dispatch idle timer count 0")
    bench(b, "project", 60)
    rows = bench(b, "tracks 0 200 - -", 10)["tracks"]
    print("identity fields only")
    minimal = bench(b, "tracks 0 200 - - identity", 10)["tracks"]
    assert [t["track_ref"] for t in minimal] == [t["track_ref"] for t in rows]
    assert all(set(t) == {"track_ref", "name", "number"} for t in minimal)
    source = rows[1]["track_ref"]
    destination = rows[4]["track_ref"]
    assert rows[1]["name"] == "Kick" and rows[4]["name"] == "Orchestra"
    preview = bench(b, f"preview {source},{destination} 1 3 1")
    assert preview["state"] == "previewed" and preview["writes_performed"] == 0
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: Bridge(profile).query("project"), range(16)))
    print("concurrent readers", sum("error" not in v for v in results), "of 16")
    assert all(v.get("track_count") == 200 and v["project_ref"] == result["project_ref"]
               for v in results)
    after = qa("state")
    print("compare undo/redo, dirty, selection, zoom", before, after)
    assert before == after
    with ThreadPoolExecutor(1) as pool:
        stall = pool.submit(qa, "stall")
        time.sleep(.16)
        assert b.query("project").get("error") in ("NOT_BOUND", "HOST_UNAVAILABLE")
        stall.result()
    assert not b.file.exists() and not (b.file.parent / "binding.lock").exists()
    qa("timer")
    assert b.query("project") == {"error": "BINDING_CHANGED"}
    timer = Bridge(profile)
    first = timer.query("project")["host_ticks"]
    time.sleep(1.0)
    print("timer idle ticks over 1s", timer.query("project")["host_ticks"]-first)
    bench(timer, "project")
    prompt(qa, proc, "disconnect")
    assert not b.file.exists() and qa("state") == before
    qa("bind")
    b = Bridge(profile)
    qa("play")
    time.sleep(.3)
    playing = b.query("project")
    bench(b, "tracks 0 64 - -", 20)
    again = b.query("project")
    print("transport advancing", playing["position_seconds"], again["position_seconds"])
    assert playing["playing"] and again["playing"] and again["position_seconds"] > playing["position_seconds"]
    qa("stop")
    seed = b.query("tracks 0 2 - -")
    kick = seed["tracks"][1]["track_ref"]
    for cmd in ["select", "zoom", "level", "channels", "send"]:
        qa(cmd)
        before = qa("state")
        got = b.query(f"routes {kick} sends")
        assert got["tracks"][0]["track_ref"] == kick and qa("state") == before
        print(cmd, got["revision"], "selected, cursor, zoom", before.split("|")[-3:],
              got["tracks"][0]["sends"][0]["panel_pair"])
    assert got["tracks"][0]["sends"][0]["destination_first"] == 5
    bass = got["tracks"][0]["sends"][0]["peer"]["track_ref"]
    assert b.query(f"preview {kick},{bass} 1 3 1")["state"] == "previewed"
    assert b.query(f"preview {kick},{bass} 1 5 1")["state"] == "already_satisfied"
    assert b.query("tracks 2 2 - " + seed["page_version"])["tracks"][0]["number"] == 3
    qa("mark")
    print("after explicit undo mark", b.query("project")["revision"])
    assert b.query("tracks 2 2 - " + seed["page_version"])["tracks"][0]["number"] == 3
    page = b.query("tracks 0 2 - -")
    qa("reorder")
    assert b.query("tracks 2 2 - " + page["page_version"]) == {"error": "STALE_CURSOR"}
    track = b.query(f"routes {kick} sends")["tracks"][0]
    assert track["name"] == "Kick" and track["number"] == 3
    qa("save")
    qa("tab")
    assert b.query("project") == {"error": "PROJECT_CHANGED"}
    qa("back")
    assert b.query("project") == {"error": "PROJECT_CHANGED"}
    qa("bind")
    qa("bind")
    assert b.query("project") == {"error": "BINDING_CHANGED"}
    assert Bridge(profile).query(f"routes {kick} sends") == {"error": "STALE_TARGET"}
    with ThreadPoolExecutor(1) as pool:
        pending_exit = pool.submit(qa, "stallExit")
        log = profile / "qa.log"
        start = time.monotonic()
        while "stalling stallExit" not in log.read_text("utf8"):
            assert time.monotonic() - start < 3
            time.sleep(.01)
        final = Bridge(profile).query("project")
        assert "error" in final or final.get("track_count") == 200
        print("exit while queued", final.get("error", "read completed before unload"))
        assert proc.wait(timeout=8) == 0 and not b.file.exists()
        if pending_exit.exception() is not None:
            # REAPER can unload synchronously before the final fixture ack.
            assert isinstance(pending_exit.exception(), RuntimeError)
        assert not (b.file.parent / "binding.lock").exists()
    print("revoke during pending request, stale page/track/tab, rebind, clean exit OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--deck", type=Path)
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    dll = args.dll or compile_host(bench=True)
    with host(args.reaper, dll, args.scan_cache) as values:
        check(*values)
    if args.extended:
        for n in (10, 80):
            with host(args.reaper, dll, args.scan_cache, args.deck if n == 80 else None, n) as values:
                profile, qa, proc = values
                qa("bind")
                bridge = Bridge(profile)
                assert bridge.query("project")["track_count"] == n
                assert len(bench(bridge, "tracks 0 64 - -", 10)["tracks"]) == min(64, n)
                if n == 80 and args.deck:
                    for hidden, how in ((0, "accept"), (1, "expire")):
                        qa("deck")
                        time.sleep(1.5)
                        status = qa("deckstate")
                        print("deck", status)
                        assert status == f"running=1 hidden={hidden}"
                        before = qa("state")
                        prompt(qa, proc, how)
                        assert bridge.query("project")["track_count"] == n
                        assert qa("deckstate") == status and qa("state") == before
                else:
                    qa("load")
                    assert bridge.query("project") == {"error": "PROJECT_CHANGED"}
                qa("exit")
                assert proc.wait(timeout=6) == 0 and not bridge.file.exists()
