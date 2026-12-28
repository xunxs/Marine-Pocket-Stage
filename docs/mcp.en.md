# Connect MARINE MCP on Windows

[Packages](README.en.md#choose-a-package) · [First connection](#first-connection) · [Recovery](#recovery)

Your client launches a local Python server over **stdio**. REAPER 7 x64 controls access through matching native and Lua components. MARINE MCP does not support remote HTTP connections or OAuth.

Other programs under your Windows account may access the session. Keep session files private. Clients may forward results to cloud models. Sharing WAV clips requires authorization and `scope.render.recipient` set to `mcp_client`.

## Full

[Open the separate workspace](README.en.md#try-the-panel), then [connect](#first-connection).

## AddOn

1. Under **Options**, find **Show REAPER resource path**. Save work, finish tasks and close that instance and its MCP service. Back up the resource folder and client settings.
2. Set aside old copies. From the extracted `Profile`, copy `UserPlugins/reaper_marine_read.dll` and the entire `Scripts/MarineMCP` folder to matching paths under the resource folder. Preserve everything else.
3. With Pocket Stage, match the Theme build. Check `Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua` against AddOn’s copy and keep Theme assets.

## First connection

Use the **Full root** or **AddOn’s installed `Scripts/MarineMCP`** for setup, checks and client files. Setup in the extracted AddOn can target the wrong profile.

1. Run `Setup_MCP.cmd` online with **64-bit Python 3.11+** (3.12 recommended). Wait for `Ready`. Restart REAPER after installing AddOn.
2. Select the project. Choose **MCP OFF → READ** or run `MARINE MCP: Bind current project read-only / disconnect` in the action list. `Check_MCP.cmd` tests only the local bridge.
3. Merge `mcpServers.marine` from `client.json` or `[mcp_servers.marine]` from `client.toml` into your client settings. Keep existing entries. Rename the new one if needed. Verify Python, `server.py` and profile paths. Preserve `command` and separate `args`.
4. Reload MCP in **your client**. Call `marine_project_get` with `{}`. Compare `name`, `tempo_bpm`, `time_signature` and `track_count` with REAPER. Zero tracks is valid. Expect `read_only` true and `permissions` equal to `["read"]`. Use `{"full":true}` for `features` and `limits`.

## Check an audio reading

In READ mode, `marine_audio_measure` measures media before track effects and the fader. Up to four tracks share a 300 ms read budget. Even when the call succeeds, check `valid`, `state` and `reason` for each entry in `audio.stems`. Retry only the affected tracks after a `READ_TIMEOUT`. A failed read tells you nothing about silence. `MIDI_BEFORE_INSTRUMENT` means the measurement point precedes the instrument. To hear the instrument or effects, request an authorized [single listen](#listen-once) or a comparison with `scope.render`.

## Preview and review

READ permits previews without executable plans. For edits choose **ASK**. Without the panel, repeat the binding action to disconnect, then run `MARINE MCP: Bind current project for reviewed changes / disconnect`. When switching between READ and write access, reconnect and refresh references.

With current references, preview mixed operations directly via `marine_changes_preview`. For details, pass one, several or all listed operation names to `marine_project_get`, optionally including `listen` or `scope`. The `catalog_mode` field in a full project reply shows the server’s current catalog. A full reply alone does not fetch definitions. Try `{"definitions":["track.rename","track.set_gain"]}`.

> Preview renaming Room to Ambience and lowering its fader by 2 dB. Ask if multiple tracks match.

For review in ASK, submit the preview’s `plan_id` and a unique `idempotency_key` once via `marine_changes_apply`. Stay connected. Check the project, bridge PID and changes in REAPER. **应用这批修改** approves edits, **授权此范围** authorizes a scope, **生成本地文件** creates files and **授权并允许发送音频** allows audio sharing. Decline with **拒绝** or close the pending prompt.

**AUTO** preapproves validated edits, renders and WAV requests for all clients on this project binding. Pending reviews remain open. Returning to ASK stops active automatic tasks.

When inserting or replacing all MIDI notes, set each note’s `channel` from 1 to 16. Omitting it writes channel 1, even when replacing a multichannel part. To change a single note, use a local note edit. For `item.insert_audio`, give a path relative to a saved project's `Media` folder, such as `鼓组/Kit A/Kick 01.wav`. Extra sampler folders remain sampler-only.

## Listen once

For two seconds from the master, pass this to `marine_changes_preview` with your current project reference.

```json
{"project_ref":"<project_ref>","listen":{"position":"master","start_ms":0,"duration_ms":2000}}
```

Submit the plan in ASK or AUTO as above. By default the WAV stays in REAPER. Use **播放片段** to play locally and **结束试听** to close. To receive a WAV in the apply reply, put `"recipient":"mcp_client"` inside `listen` before review. With permission, a normal apply delivers the clip once and closes the task. An explicit `select_round:0` closes it without delivering audio. Status and replays carry no audio. If approval or rendering is still pending, follow `next_step` with the same plan and key. If a reply is lost, check status first. For a track, use `post_fx` or `post_fader` and its `track_ref`. For a multi-round comparison, send `operations` and `scope` together and omit `listen`.

## Extra sampler folder

For a saved project, choose **MCP → 选择额外采样目录...** on the panel. Select one project subfolder outside `Media`, check **待允许** and click **允许所选目录**. All bound clients can check WAVs by relative name for sampler use only. Loading requires write access. Use the current `sample_root.root_ref` from `marine_project_get`. **停止共享额外采样目录** ends sharing without unloading samples.

## Stop or disconnect

Open **连接状态 / 查看当前任务** or `MARINE MCP: Show binding status / pending review`. Choose **终止任务** where available. The original client can use `marine_changes_apply` with the same plan ID and key plus `"stop":true`. Client cancellation does not guarantee rollback.

Save receipts before disconnecting or returning to READ. Choose **OFF** or repeat the binding action to revoke access and clear binding history. Stopping a task, hiding the panel or restarting the client leaves access intact.

## Recovery

- **Pending or lost apply reply** — In the same write binding, call `marine_changes_status` with the original `idempotency_key`. Match the returned `plan_id`. READ lacks this tool. Optional `wait_ms` (integer 0–10000, default 0) waits briefly for state, phase or round changes. Honor `retry_after_ms`. Never resubmit for a receipt.
- **`applied`** — Recheck `verified` against live values. Confirm REAPER’s latest undo entry before undoing. Receipts and output files survive project undo.
- **`partial` or `unknown`** — Inspect the project, files and any `restored_steps`, `remaining_steps` or `files_created`. Avoid global undo or replay. Preview only confirmed unfinished work.
- **Project switch or LOST** — Rebind the intended project, restart the client’s stdio server and refresh references. `not_found` means this binding has no record. Earlier writes may still exist.

[Operation definitions](../src/mcp/server.py) · [Troubleshooting (中文)](mcp.md#排查与卸载)
