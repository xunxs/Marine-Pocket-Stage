# Connect MARINE to this copy of Pocket Stage

Use this folder when the user requests a connection. Preserve other client settings. Never request an API key, read session secrets or enable AUTO. A client may forward results to a cloud model.

## Local setup

- Windows x64 and REAPER 7 x64. Use a fresh extraction after moving the bundle. If local configuration is missing or stale, run `Setup_MCP.cmd` here with `MARINE_BATCH=1`. First setup needs 64-bit Python 3.11+ (tested on 3.12) and pip access. Wait for exit 0.
- Launch `Start.cmd` if needed. Ask the user to choose the project and select **MCP OFF → READ**. Reconnect after a change of project, permission or binding. Get a fresh `project_ref`.
- Merge only `mcpServers.marine` from `client.json` or `[mcp_servers.marine]` from `client.toml`. Check that Python and `server.py` are under this copy of `Profile/Scripts/MarineMCP` and the profile path matches. Keep the stdio `command` and `args` exactly, including spaces and Unicode. Use a distinct name if another profile already uses this name.
- Reload the client. Verify the connection without writing. Use `marine_project_get` to report the requested project facts, such as tempo, meter and track count. Zero tracks is valid. `Check_MCP.cmd` with `MARINE_BATCH=1` tests the local bridge. Report which connection you verified.

## Operations

New configurations use `--on-demand`. Keep it before `--profile PATH`. Omitting the flag restores the full catalog. If needed, include `{"definitions":["track.rename","scope"]}` in a project query. Any mix of registered operations can be looked up together. Known formats go directly to `marine_changes_preview`. For one short clip use `listen` with a signal position and time window. Sharing requires explicit authorization.

For edits, let the user choose ASK and reconnect. Preview the requested changes together. Apply only the approved scope with the original `plan_id` and one stable `idempotency_key`. For a pending or uncertain apply, check `marine_changes_status` with that key. Honor `retry_after_ms`. Never submit a new write to obtain a reply. `"full":true` gives more readback detail. Curves over 256 points return a summary even in full mode. Page through the envelope for individual points. See `MCP.txt` for controls, permissions and recovery.

## Python SDK

For your own analysis or a client without local tool registration, run this from `Profile/Scripts/MarineMCP` with `.venv/Scripts/python.exe -E -s -X utf8`. Keep related calls inside one session.

```python
import asyncio
from probe import connect, read

async def main():
    async with connect() as client:
        project = await read(client, "marine_project_get")
        print(project["tempo_bpm"], project["time_signature"], project["track_count"])

asyncio.run(main())
```

For related reads, pass the whole `project` result as the third argument to `read` or `pages`. For example, use `await read(client, "marine_timeline_get", project, view="items", full=True)` inside the session. Both helpers send `project_ref` and check the reply against the original `revision`. Omit both keywords.

For paged reads, import `pages` from `probe` and use `async for page in pages(client, "marine_tracks_list", project, fields=["track_ref"]):` inside the session. Stop with `break`. Both helpers return unmodified structured data. Discard incomplete aggregates on error. For `marine_audio_measure`, inspect each `audio.stems` entry by `track_ref` even on success. A failed stem can coexist with valid measurements.

用户可说“请连接这个目录的 MARINE，保留已有设置，只读查询当前工程的速度、拍号和轨道数。”
