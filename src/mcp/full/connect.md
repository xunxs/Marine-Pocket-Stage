# MARINE MCP · connect this copy of Pocket Stage

When the user asks to connect MARINE, use this directory as the bundle root. Use normal local file access. Never ask for a model API key, paste session data into chat, or copy the user's other client settings.

1. Windows x64, REAPER 7 x64. If `client.json` is absent, the bundle moved, or its executable or script no longer exists, run `Setup_MCP.cmd` in this directory with process environment `MARINE_BATCH=1`. The first setup needs 64-bit Python 3.11+ (tested on 3.12) and pip access. Wait for exit code 0. Setup creates an isolated Python environment and generates two identical files, `client.json` here and `Profile/Scripts/MarineMCP/client.json`. Do not use a stale copy on failure.
2. Start this profile with `Start.cmd` if needed. Have the user select the target project and click **MCP OFF → READ** in Pocket Stage. This is a local host decision. Do not edit session files or enable AUTO. A blank project with zero tracks is valid.
3. Read the generated UTF-8 JSON. Register only `mcpServers.marine` in the user's chosen MCP client, using its supported local stdio configuration. Copy `command` and all `args` exactly, preserving argument boundaries, absolute paths, Unicode and spaces. No URL, token or shell wrapping. Preserve all other settings. If the client uses a different schema, map those fields to its stdio entry. If an existing marine entry targets another profile, keep it and choose a distinct name. If setup also created `client.toml`, Codex can use its `[mcp_servers.marine]` entry. Merge only this entry, preserving all existing settings. Do not replace an entire client config.
4. After binding, reload the server and list tools. Call `marine_project_get` with an empty object. Report tempo, meter and track count. For local diagnostics run `Check_MCP.cmd` with `MARINE_BATCH=1` after READ. This checks the bridge, not the agent's connection. If missing, check profile paths, binding and client reload. Reconnect and fetch a fresh project_ref after changing binding or project.
5. If this session cannot register tools, a local agent with shell access can use the same stdio server via the installed SDK. From `Profile/Scripts/MarineMCP`, run the snippet below with `.venv/Scripts/python.exe -E -s -X utf8` if `probe.connect` exists. Keep one session for a whole batch. Report whether the host client or the SDK was tested.
6. Replies are compact by default. Applied responses keep refs, readback values, `verified_count` and `operation_counts`; large pure track-create previews use counts instead of a repeated text list. Add `"full":true` to the original status request for complete `verified`, `changes` and `local_refs`. Short writes return the settled final state directly, while long jobs remain asynchronous and should be polled with `retry_after_ms`. Track searches by name include refs, for bulk edits request `"fields":["track_ref"]`. Read created refs from `verified` or request full status with the original key. Use tool schemas. `track.set_gain.delta_db` is added to the current fader, so subtract current from an absolute target. For continuous controls only, if `value_display` cannot be resolved, read `marine_fx_list` and retry with `value_normalized`. For `writable_enum`, use a whole option name in `value_display`. Read options with `fx_ref` and `full:true`. For requested changes, have the user choose ASK in the panel, reconnect and preview one coherent batch with `marine_changes_preview`. Apply only the requested scope. Use the original plan_id and one stable idempotency_key. Poll `marine_changes_status` on a pending or ambiguous result, waiting at least `retry_after_ms` while rendering. If `OUTPUT_EXISTS` is returned, choose a new stem and preview again. Never retry blindly. Don't write to test connectivity.

7. To find plug-in parameters, call `marine_fx_list` with `project_ref`, `fx_ref` and a short `search` string. Check the returned names, units and write restrictions before choosing a `param_ref`. If the search is empty, shorten the term or omit it to browse the current preset.

```python
import asyncio
from probe import connect

async def main():
    async with connect() as client:
        result = await client.call_tool("marine_project_get", {})
        print(result.structuredContent)

asyncio.run(main())
```

用户可直接说“请连接这个目录的 MARINE。按 AGENTS.md 配置当前客户端，保留已有设置，然后只读查询当前工程的速度、拍号和轨道数。” 先确认工具实际可用。首次连接不用创建轨道。
