# Connect MARINE MCP on Windows

[Packages](README.en.md#choose-a-package) · [First connection](#first-connection) · [Recovery](#recovery)

Your client launches a local Python server over **stdio**. REAPER 7 x64 controls access through matching native and Lua components. MARINE MCP does not support remote HTTP connections or OAuth.

Other programs under your Windows account may access the session. Keep session files private. Clients may forward results to cloud models. Sharing WAV clips requires authorization and `recipient="mcp_client"` in `listen` or `scope.render`.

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

In READ mode, `marine_audio_measure` measures media before track effects and the fader. Each of up to four tracks has its own 300 ms read budget. Check `valid`, `state` and `reason` in `audio.stems` in request order. If `audio.partial` is true, `audio.failures` maps every failed track reference to its reason. Only the subset in `audio.retryable_track_refs` is eligible for retry. Empty windows and MIDI before the instrument are excluded from the error count. Only `silent` confirms all samples in this window were zero. To hear the instrument or effects, request an authorized [single listen](#listen-once) or a comparison with `scope.render`.

## Read the current selection, cursors and FX

Keep the DLL, Lua actions and Python service on the same build. If the host reports `project.context` but the client rejects `context`, check the server path and refresh the client’s tool list.

With `project.context` in the full project reply’s `features`, try `marine_project_get({"context":["selected_items","time_selection"]})` in READ. Choose any nonempty subset below without duplicates. Combine it with `definitions` or `full` as needed. Only requested fields appear under `context`. A missing feature or `PROJECT_CONTEXT_UNAVAILABLE` means the selection is unknown.

- `time_selection` and `loop_range` give independent `start_seconds` and `end_seconds`. An `active` range has positive length regardless of the repeat switch.
- `edit_cursor` and `play_cursor` give `position_seconds` and `position_qn` (quarter notes). Playback reports `state` as `playing`, `paused` or `stopped`. A stopped play cursor has no position. Check the project’s `recording` separately.
- `selected_tracks` and `selected_items` include `total`, `truncated` and `rows`. Zero selected gives an empty array. At most 256 tracks and 128 items are returned. Each row has `track_ref` plus a track `number` or an `item_ref`. Track numbers start at 1. The master uses `"master"` and 0 for read-only FX tree lookup. Match items by reference in `marine_timeline_get` for details and versions.
- `areas` separates [Razor Edit areas and the time selection across selected tracks](#work-inside-an-area).
- `focused_fx` and `last_touched_param` report separate observations. With `state="ok"`, read `track_ref`, `fx_ref` and, for nested FX, `parent_fx_ref`. The touched parameter includes zero-based `index`, current `value_normalized` and, for identifiable ordinary track parameters, `param_ref`. Check writability in `marine_fx_list`. The queried chains share its 512-node budget. Other states are `none` (no host result), `unfocused` (still open), `unavailable` and `unsupported` (kind `take`, `input` or `monitoring`).

Refresh when current UI state matters, even at the same `revision`. Selection, focus and parameter touches grant no permissions. Edits still require explicit targets.

## Work inside an area

> Add drums in these two places. Keep the gap. Let me hear them with the piano and leave the piano alone.

Draw across empty tracks or just the middle of a MIDI item. In the arrange view on Windows, hold **Alt** and drag with the right mouse button. Hold **Shift + Alt** and right-drag to add another area. If you use custom mouse modifiers, check **Arrange view → Right drag**. [REAPER 7.86 User Guide](https://dlx.reaper.fm/userguide/ReaperUserGuide786c.pdf#page=126)

**Borrow timing on the panel.** In **TRACKS → RAZOR**, choose **TIME** for the ruler selection, **ITEMS** for selected items or **CURSOR** for 1–128 bars from the edit cursor, following tempo and meter. ITEMS combines touching or overlapping spans and keeps gaps. Select the piano items and click **+ ADD** on the drum track. To draw on several selected tracks, use the button showing their count, for example **+ 3 TRACKS**. Only the native areas change. No MCP connection is needed.

Identical areas are skipped. If any other new area would touch or overlap an existing one, the batch stops. **UNDO** removes only the last batch added on the panel. It expires if you adjust the areas. Check the arrange view if you see **CHECK RAZOR / PARTIAL**. **STOP SAMPLE FIRST** asks you to stop the sample preview before opening RAZOR. Drawing is disabled during recording.

**AREAS** shows **RAZOR** and **TIME X TRACKS** separately. Click a row for exact seconds. With Windows MCP connected, middle-click or Alt-click an eligible row to [point out](#point-something-out) one area. A client can point back with `marine_deck_point` using `area_ref` as the target or reference.

**Read the current areas.** With `project.areas` in `features`, call `marine_project_get({"context":["areas"]})` in READ, even without the panel. No pointing is required. Check each source separately.

- `context.areas.razor` has one row per native area per track. It needs no ordinary track or time selection.
- `context.areas.selection` combines the time selection with each selected track. The master is reported separately in `master_selected`.

For `state="ok"`, check `rows` (up to 128 per source). `none` means no areas. For `limit`, `unsupported` or `unavailable` check `reason`. If the sources disagree, verify which one the user meant. Each row has `area_ref`, `track_ref` and bounds. For a track media area, `item_count` counts time overlaps across the track, including other lanes. `item_refs` lists up to four. When `item_refs_truncated` is true, check the track's items with `marine_timeline_get`.

Use only `editable=true` full-height media areas on ordinary tracks. Envelopes, the master, folder parents, fixed lanes, free item positioning, partial heights and active or uncertain media edit grouping are read-only here. Check `reason`. An area grants no edit or audio access. READ supports queries and previews. Rendering or writing still requires [authorization](#preview-and-review).

- **Empty space.** Use one `item.insert_midi` per empty area, with `area_ref` and item-relative `notes`. Omit `track_ref` and item timing. Each item fills its own area and defaults to the name `MIDI`. To hear drums, the track needs a suitable instrument or routing. For `item.insert_audio`, give `area_ref` and a WAV `file` relative to the project's `Media` folder. The whole file must fit from the start or the request fails with `AREA_TOO_SHORT`. Both operations reject overlapping items.
- **Existing MIDI.** Use `"within":{"area_ref":"<area>"}` on the note read and separately on `item.edit_notes` for the same track. [Protect crossing notes](#work-on-part-of-a-midi-item) and use `"allow":["insert"]` inside `within` to permit additions alone. One operation per item per batch. Re-read before editing another area of the same item.
- **Hear the mix.** With the current `project_ref`, try `"listen":{"position":"master","area_ref":"<area>"}`. For an audition of proposed MIDI edits, use the same fields in `scope.render`. The area supplies time. For `post_fx` and `post_fader` it also supplies the track unless you pass a different `track_ref`, such as the piano. The master takes no `track_ref`. The audition does not limit the edits.

**If an area changes**, an old reference anywhere in that source can expire even at the same `revision`. When a query returns areas, `area_ref_hint` explains this in the project reply. After `STALE_AREA`, `AREA_CHANGED` or `AREA_UNAVAILABLE`, read `areas` again. Recheck the source, track, bounds and content before another preview. If already submitted, [check the original key](#recovery) first.

**Check the planned notes.** Set `full:true` on `marine_changes_preview` for `item.insert_midi` or `item.replace_midi`. Each matching change includes `note_preview.rows` in onset order, with project start and end in seconds (`project_seconds`, `project_end_seconds`), pitch, velocity and channel. The view's `operation_index` and each row's `note_index` refer to the original input, starting at 1. New clips use the project tempo map (`timing="project"`). Replacements also report rounded source positions (`timing="source_ppq"`, `start_ppq`, `end_ppq`). The batch shares a 128-note display budget. Check `truncated`, `reason` if present and the change's `note_count`. Verify actual timing after a write.

## Point something out

On the paired Windows deck in READ, ASK or AUTO, middle-click or Alt-click a track, FX, pinned or recently touched parameter, stereo send or receive, or a MARK row. In TRACKS, use the same gesture on a frozen HOLD list. Ask about it in chat. Clients read the latest user target on demand with `marine_project_get({"context":["deck_point"]})`. Point back with `marine_deck_point` using existing project object references. An `offered` receipt means a cue is available to the deck. It conveys no approval or acknowledgement.

Right-click the MCP button to inspect, reveal, dismiss or withdraw. An incoming cue never takes focus or changes track selection. Each direction has one slot shared across clients on this binding. Hiding the deck clears both slots and the playback moments. Project permissions stay unchanged.

- **Mark a moment.** While playing, middle-click or Alt-click the time display or the MCP button. Request `context:["deck_moments"]` with `marine_project_get`. The last 16 presses stay in gesture order even on a loop. Check `dropped` for overflow and `revision_changed` before using an old position. Right-click MCP to undo the last press or clear the list. No audio or project markers are recorded.
- **Show two objects.** Point to the reference first, right-click MCP to keep it as your reference, then point to the target. To point back with `deck.pair`, add one `reference` object containing the same kinds of target fields. Both must resolve to distinct objects. Use matching builds for both ends.
- **Give feedback.** Stop transport, click MCP and use the playback preference menu during an authorized comparison. Only the originating client polling `marine_changes_status` with the original key sees `listen_feedback` while the comparison is live. It records the latest opinion, the last completed round at that time and a revision. Choosing the original, a round, neither, another try or withdrawing never selects a result, starts a trial or authorizes a write.

## Work on a sound together

On the matching Windows build, use any of these independently.

- **Show a change.** Point to a track, group, FX, parameter or stereo send. Click MCP → 给对方示范 and start from your target or the other side’s. Make the edit in REAPER, then use 结束示范 to review the difference. Only sharing makes this report available via `marine_project_get` with `context=["deck_changes"]` to clients connected to this project. Their existing READ access still applies. Withdrawal or closing the deck clears the report and leaves your edits intact. No audio is captured. Hearing both states requires separate approved listens at the same tap and window, one before the edit.
- **Pick up where someone left off.** With permission, use `observe={"item_ref":"…"}` or `observe="deck_point"` on `marine_project_get`. Compare later with `since` set to the returned `observation.ref`. Check `coverage` and the before/after values. These are two snapshots, with no attribution or monitoring in between. The binding keeps up to eight endpoints. Only the original client can use its refs. An unambiguous changed MIDI note may include `after.note_ref` to use with `observation.item`. Check `note_edit_blockers` and preview before writing. Use `definitions=["observe"]` for other targets.
- **Mark part of a version.** Middle-click or Alt-click time or MCP during deck replay. After replay stops, open 回听瞬间 to refine the estimated time, specify an interval or withdraw it. The original client sees up to 16 `listen_moments.items` via live `marine_changes_status`. Round 0 is the original. The offset starts at the beginning of the clip. A click includes device and reaction uncertainty.
- **Suggest an excerpt.** During a live comparison with `audio.listen_cue`, the originating client can send `project_ref` and `listen_cue` to `marine_deck_point`. Include the original `plan_id` and `idempotency_key`, a completed `round` (0 for the original) and integer `offset_ms` and `end_offset_ms` from the start of the rendered clip. Include the latest `listen_cue.revision` to make corrections. To withdraw, replace the round and offsets with `withdraw=true` and keep the revision. The deck must be open and transport stopped. Playing or paused transport blocks new suggestions. Only the local user can play the excerpt (MCP → 只听这段) or comment (反馈这段). A `clock="manual"` mark can use the suggested interval or a time the user specified. Neither `offered` nor feedback proves playback or listening. A cue cannot start playback, select a round, write changes or grant audio access.
- **Try your own variation.** With transport stopped and room left in an authorized adjustable comparison, click MCP → 接着调. Start from a completed trial, adjust its values and generate a new round. Only submitted values are shared. The originating client checks `local_trials` on status before selecting a local round. Values follow `scope.ranges` in order. Sharing audio and applying a selected version require their own permissions. Comments, preferences and trial edits do not grant them.

## Explore a plug-in or audition one change

With `project_ref` and `fx_ref`, `marine_fx_list` accepts `names_only=true` for names and indices, or a literal `search` with either view. Pages default to 32 entries. The limit is 512 for names and 64 for details. In details, `display_at=[0,0.5,1]` asks the plug-in how those positions would read without moving the control. Up to eight distinct positions are allowed. A missing display is marked `unavailable`. Parameter names alone cannot establish MIDI CC mappings.

When literal search misses, `suggestions` may contain up to eight index/name pairs for consecutive word prefixes such as `Env 1 Att`. Numbers match whole tokens. `suggestion_total` counts suggestions separately from literal hits. Read details and verify the intended control before editing.

For a continuous control, `fx.set_param` can request `value_display="3.5 ms"` even when the plug-in displays `0.0035 secs`. Check `param_ref` and write restrictions. If an exact display is unavailable, `nearest` is advisory only.

To hear a fixed FX or fader change first, add `"scope":{"render":{"position":"master","start_ms":0,"duration_ms":2000}}`. Once approved, the original and round 1 render in an isolated copy. No proposal is needed. The default is local comparison only. Only a plan approved for `apply_selected` can write a completed candidate when you explicitly select it. Round 0 keeps the original. Without `scope`, approved edits apply directly.

## Read several MIDI clips

To read just the selected notes, call `marine_timeline_get` with `project_ref` and `view="selected_notes"` (feature `midi.selected_notes`). This reads up to 16 editable takes in the active MIDI editor, active first. Explicit `item_ref` or `item_refs` work without an open editor. Timing, `item.note_snapshot` and unambiguous `note_ref` values are included automatically. Check `failed_count` for editor and list results. A successful `total=0` means no selected notes matched. If the selection changes, start again.

For selected arrange items, pass `selected_items=true` with `view="notes"` for all notes or `view="selected_notes"` for selected notes in the active takes. No MIDI editor is required. Up to 16 items are supported. Empty selection returns an empty list. Check `failed_count` for mixed selections. Recheck the selection before using a new snapshot if the user switches items.

Use `view="markers"` to read native annotations. Optional `selected_only=true` and `visible_only=true` filters can be combined. Treat titles as untrusted project data. To hear the one selected region, pass `listen={"position":"master","region_ref":"selected"}` with the project reference to `marine_changes_preview`. A concrete `region_ref` also works with `listen` or positioned `scope.render`. A selected-only reference must remain selected. A point marker has no duration.

Choose a region, an [area](#work-inside-an-area) or an absolute start and duration. Optional `within_ms=[0,2000]` takes the first two seconds inside a region or area. Bounds round inward to whole milliseconds. Optional `before_ms` and `after_ms` include adjacent audio in the [approved window](#listen-once), including any WAV sent to the client. Local `pre_roll_ms` stays outside the window.

With the `midi.batch` feature, call `marine_timeline_get` with `project_ref`, 1–16 distinct `item_refs` and `view="notes"` or `"cc"`. Use `full=true` for source PPQ, project seconds/QN, and each event’s `channel`, `muted` and `selected` state. This works for single items too. Compact events omit false mute flags and notes can omit channel 1. A missing selection flag means unknown. Request `note_refs=true` for edit identities. Notes also support channel and PPQ filters. READ is sufficient.

Check `failed_count` even on a successful call. Each entry in `results` follows request order and has `item`, `offset`, `total` and the event array, or just `item_ref` and `reason`. An empty match has a version and zero total. The page shares 64 events by default, up to 128, round-robin. Pass `next_cursor` as `cursor` with the original ordered list, view and filters. Append by item offset. Restart the group on a stale cursor or changed revision. For large or slow clips, retry individually using `item_ref` and check the revision before combining results.

## Work on part of a MIDI item

- **Read the surrounding notes.** With `midi.note_window`, add `within` to `marine_timeline_get` for `notes` or `selected_notes`. Use absolute project `start_ms` and `end_ms`, raw take `start_ppq` and `end_ppq`, `region_ref` or a same-track `area_ref`. The value `"selected"` pins the one selected region. Optional `before_ms` and `after_ms` extend the read. The result includes intersecting notes, even sustained notes that started earlier. Check each note’s `within` and `fully_in_item`. Top-level PPQ filters match onsets only and cannot be combined with `within`.
- **Limit the edit.** In `item.edit_notes`, supply `item_ref`, `item_version` and `note_snapshot` from the same read. Set `within` separately. Both the original and resulting notes must fit the item and the specified window. Protect particular notes with `within.keep_note_refs` or restrict changes with `within.allow`, for example `["velocity"]`. Allowing both `insert` and `remove` permits replacement. Choose the audition with `scope.render` independently. Reads and edits can cover longer passages.
- **Place notes.** An insertion or timing update accepts item-relative `tick` and `duration` at 960 ticks per quarter, item-relative `start_ms` and `duration_ms`, or exact raw `start_ppq` and `end_ppq`. Use one time base per note. Both millisecond endpoints round to the nearest source pulse, ties later.
- **Add a note from the start of the window.** For new notes in `edits` or `replace_within`, a time-bounded `within` also accepts `offset_tick` with `duration` or `offset_ms` with `duration_ms`. For example, `{"insert":true,"offset_ms":250,"duration_ms":80,"pitch":36,"velocity":90}` in `edits` adds a note 250 ms after the area starts.
- **Replace a passage.** With `midi.replace_within`, set a time window and supply `replace_within` instead of `edits`. Each new note needs `pitch`, `velocity` and one timing pair. Omit `insert`. **An empty array clears all unprotected notes fully inside both the item and window**, across all channels and pages, regardless of selection. Crossing notes stay intact. Ambiguous targets can block the request.

## Preview and review

READ permits previews without executable plans. For edits choose **ASK**. Without the panel, repeat the binding action to disconnect, then run `MARINE MCP: Bind current project for reviewed changes / disconnect`. When switching between READ and write access, reconnect and refresh references.

With `midi.relative_notes`, an `item.edit_notes` update can use `{"note_ref":"<ref>","shift_ms":-12.5,"velocity_delta":6}` to move a note earlier and increase its velocity. Use the same item's version and note snapshot. Choose one of `shift_ms` or `tick`, and one of `velocity_delta` or `velocity`, as needed. Project milliseconds follow tempo changes. The onset rounds to the nearest source pulse, ties later. Native PPQ length stays unchanged unless you supply `duration`. A nonzero shift that rounds back to the same pulse or a velocity outside 1–127 is rejected. For the first changed relative edit, `relative_example` reports the result, including `actual_shift_ms` when that edit requested a shift.

To audition an `item.edit_notes` plan first (feature `midi.audition_notes`), add `"scope":{"render":{"position":"master","start_ms":0,"duration_ms":2000}}` to the preview. For fixed edits, the default is one candidate in a temporary copy, local playback, `compare_only` and 120 seconds. Sending WAV requires `recipient="mcp_client"` and approval. To allow a write, request `delivery="apply_selected"` inside `scope` before approval and explicitly select a completed nonzero round. Round 0 keeps the original.

**Build on an earlier version.** With `midi.note_variants`, set `scope.note_variants=true` for a single time-bounded `item.edit_notes` with a positioned render and no numeric ranges. Choose 2–20 rounds (default 3). Submit the plan and key without a proposal to render the original and round 1 after approval. While the comparison is live, use `marine_changes_status` with the original key and `candidate={"round":1}` to read that version. Each completed round, including 0, has its own references. Page with `candidate.offset` using `next_offset`. Omit `wait_ms` for candidate pages. With the same client, plan and key, send `marine_changes_apply` a `proposal` with the next `round`, a completed parent `from_round` and fixed `edits`. Use the parent’s `note_ref` values for existing notes. The approved window, protected notes and allowed changes carry over. Only an explicit `select_round` under `apply_selected` can write the chosen version.

**Try numeric ranges.** Give each edit a `note_ref` or a list of `note_refs` from the same snapshot. Each named target counts as one edit, in list order. Use `shift_ms_range` for timing, `velocity_delta_range` for relative velocity or `velocity_range` for absolute velocity. Both endpoints of a relative range must keep each note in 1–127. Choose `scope.max_rounds` as needed. Each numeric proposal starts from the original.

The first `marine_changes_apply` can include `"proposal":{"round":1,"values":{"shift_ms":-21.6,"velocity_delta":-16}}` alongside the plan ID and key. Approval is still required. Alternatively, submit the plan first and propose after `authorized`. Keep the same client, plan and key throughout. Wait for `candidate` before selecting. Override a single note with `values.notes[note_ref]`. Use `values.slots` keyed by 1-based slot number for non-note ranges in mixed plans. An ordered numeric array also works. Request `definitions=["scope"]` for the full `$defs.proposal_values` schema.

One grouped edit can use many trial variables. Each range counts once per target by default. Set `shared_ranges=true` for two or more `note_refs` to use one variable per range across the row. Fixed values cost none. Check `limits.trial_variables` separately from `limits.preview_operations`. Preview reports the total and the counts in operation order in `trial_budget`. On overflow, `first_excess` points to the first excess variable. Later targets may still need validation.

Check each slot in `scope.ranges` for the proposed value and actual timing or velocity. For fixed shifts and velocities, `scope.fixed_note_results` covers up to 32 entries, with `fixed_note_results_omitted` for any remainder. Check `task_state` and `next_round` after a refusal. A normal client stop returns `state="cancelled"` and `cancel_reason="CLIENT_STOPPED"`. An unknown key cannot establish whether a previous request wrote anything.

A selection change invalidates the original note references. If available, `details.selection_only_changed` and `details.content_changed` distinguish a change to note selection alone from other item or event changes. `compared=two_reads` refers only to two known snapshots. `item_at_refusal` compares with the failing action. No flags means there is insufficient evidence. For selection-based edits read `view="selected_notes"` again and check the intended subset before deciding what to do.

For `item.insert_midi` without an [`area_ref`](#work-inside-an-area), specify the new item's absolute project `start_ms` and `duration_ms` or `start_tick` and `length_ticks`. In both `item.insert_midi` and `item.replace_midi`, each note accepts item-relative `start_ms` and `duration_ms` or `tick` and `duration`. MARINE maps both endpoints through tempo changes. Test a full replacement with the same positioned `scope.render`. Supply the complete list even if the original notes overlap. CC and bends stay in place. The replacement notes are unselected and unmuted, with channel 1 as the default. With `midi.audition_insert`, use the same positioned render to try an insertion in a free span. The copy uses the project's MIDI resolution. Selecting it for a write rechecks the created take, event timing and playback settings. On a mismatch, check `remaining_steps` and the actual track before deciding how to proceed.

With current references, preview mixed operations directly via `marine_changes_preview`. For details, pass one, several or all listed operation names to `marine_project_get`, optionally including `listen` or `scope`. The `catalog_mode` field in a full project reply shows the server’s current catalog. A full reply alone does not fetch definitions. Try `{"definitions":["track.rename","track.set_gain"]}`.

> Preview renaming Room to Ambience and lowering its fader by 2 dB. Ask if multiple tracks match.

For review in ASK, submit the preview’s `plan_id` and a unique `idempotency_key` once via `marine_changes_apply`. Stay connected. Check the project, bridge PID and changes in REAPER. **应用这批修改** approves edits, **授权此范围** authorizes a scope, **生成本地文件** creates files and **授权并允许发送音频** allows audio sharing. Decline with **拒绝** or close the pending prompt.

**AUTO** preapproves validated edits, renders and WAV requests for all clients on this project binding. An unapplied IN MIX source needs a separate local decision for each plan. Pending reviews remain open. Returning to ASK stops active automatic tasks.

When inserting or replacing all MIDI notes, set each note’s `channel` from 1 to 16. Omitting it writes channel 1, even when replacing a multichannel part. To change a single note, use a local note edit. For `item.insert_audio`, give a path relative to a saved project's `Media` folder, such as `鼓组/Kit A/Kick 01.wav`. Extra sampler folders remain sampler-only.

## Listen once

With an explicit `position` and local playback (default `recipient="local"`), `listen` and `scope.render` allow **20–16000 ms**. Comparisons allow up to 20 candidate rounds. Window duration in ms × `max_rounds` must be at most 80000. An eight-second window allows ten rounds plus the original. WAV delivery, `listen.recipient="metrics_only"` and `scope.render` without `position` stay at **20–4000 ms**. For a longer region or area, use `within_ms` in separate requests, for example `[0,4000]` and `[4000,8000]` for two halves of an eight-second area.

**Choose the source while B is active.** In the matching Windows preview, set `source` on `listen`, a positioned `scope.render` or `project.render` (once for all targets). Choose `project` for the original A or `in_mix` for the current temporary B with its alignment and actual MATCH trim. Omitting the choice while B is active gives `DECK_COMPARE_ACTIVE`. Otherwise existing calls work unchanged. Since B may come from outside the project, even AUTO requests local approval. The client cannot supply a path. Taking B never applies the replacement. For an overlapping pre-FX measurement only `source="project"` is available.

Temporary LISTEN, SOLO and held DRY block offline audio and project saves until restored. Manual settings and persistent MIX+ S remain valid. Temporary loops block project saves only. Both save operations check time selection, loop range and repeat separately. If the source changes during rendering, check the original key and any delivered files. Multi-file output can stop after a completed prefix. These checks do not intercept REAPER's own file commands.

For two seconds from the master, pass this to `marine_changes_preview` with your current project reference.

```json
{"project_ref":"<project_ref>","listen":{"position":"master","start_ms":0,"duration_ms":2000}}
```

Submit the plan in ASK or AUTO as above. By default the WAV stays in REAPER. Use **播放片段** to play locally and **结束试听** to close. The same client can close with `marine_changes_apply`, the original plan and key, and `"select_round":0`. Closing stops playback.

For levels alone, put `"recipient":"metrics_only"` inside `listen` before review. After approval REAPER measures and closes automatically without playback or WAV delivery. Read `audio.baseline` at `state="compared"`. If still pending, check `marine_changes_status` with the original key. The same key retrieves the completed measurement. If `cleanup_pending` is true, check locally whether the render process exited and its temporary directory was removed.

For a track, use `post_fx` or `post_fader` with its `track_ref`, or let `area_ref` supply the track. The first taps the full track FX chain before the fader, including any effects after the instrument. Starting mid-note may retrigger MIDI. For a note at 500 ms, `"start_ms":510,"duration_ms":64,"pre_roll_ms":40` renders from 470 ms and keeps only 510–574 ms. Choose warm-up for the material, up to `min(start_ms, 4000)` ms. Frame `i` maps to project seconds `audio.start_ms / 1000 + i / audio.sample_rate_hz`, starting at zero. Plugin PDC alone cannot locate the sound.

To receive a WAV in the apply reply, put `"recipient":"mcp_client"` inside `listen` before review. With permission, a normal apply delivers the clip once and closes the task. An explicit `select_round:0` closes it without delivering audio. Status and replays carry no audio. If approval or rendering is still pending, follow `next_step` with the same plan and key. If a reply is lost, check status first. For a multi-round comparison, send `operations` and `scope` together and omit `listen`.

For an authorized comparison WAV, `marine_audio_listen` accepts the same plan, key and round plus optional `wait_ms` (0–10000). It waits only for rendering. On `RENDER_PENDING`, respect `retry_after_ms` and fetch the same round again. Never resubmit a proposal to wait for its audio. Python users may also [keep the comparison in a local object](mcp-primitives.md#按轮试听) with `from probe import audition`. Review and selection stay explicit.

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

[Operation definitions](../src/mcp/marine_schema.py) · [Troubleshooting (中文)](mcp.md#排查与卸载)
