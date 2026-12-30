"""Explain validation and host errors without changing authorization or replaying actions."""
import re

from marine_schema import (
    AUDITION_OPS, BATCH_HELP, DENSE_POINTS, FX_NAMES_PAGE, FX_PAGE, MAX_DISPLAY_AT, MAX_MIDI_ITEMS, MAX_RENDER_TRACKS,
    MEASURE_HELP, MEASURE_SOURCE, MIDI_MS, MIDI_OPTIONS, NOTE_AUDITIONS, NOTE_TIMING_HELP, OPERATIONS, DECK_POINT, PREVIEW,
    REGION_HELP, REGION_WINDOW, SOURCE_HELP, TAP_HELP, TRIAL_COST,
)
from marine_preview import _render_targets_error, _step_error


_RECOVER_PLAN = ("Do not replay. Query marine_changes_status with the original key, compare plan_id, "
                 "then re-read affected objects and any output files.")
_AUDITION_TAP = "To audition, set scope.render with position and start_ms + duration_ms, region_ref or area_ref. " + TAP_HELP
_DISPLAY_REASON = {
    "BAD_DISPLAY_VALUE": "Use a number in a supported unit matching the control, e.g. 3 ms or 0.003 secs.",
    "DISPLAY_UNIT_UNAVAILABLE": "Cannot verify this unit. Check display_unit if present (dB and dBTP differ).",
    "DISPLAY_NOT_MONOTONIC": "The display did not vary consistently across the range.",
    "DISPLAY_NOT_REPRESENTABLE": "No exact display match. Treat nearest, if present, as a reading only.",
    "DISPLAY_OUT_OF_RANGE": "Check the reported unit, min and max. No nearest value was substituted.",
}
_DISPLAY_FALLBACK = (" For writable continuous fx.set_param, use only a verified value_normalized. "
                     "marine_fx_list with fx_ref and display_at can check positions. If unavailable, do not guess.")


ERROR_NEXT_STEPS = {
    "DECK_POINT_UNAVAILABLE": "Check that Pocket Stage is open on the bound project. No acknowledgement from the user.",
    "DECK_POINT_UNSUPPORTED": "Check deck.point and, for a reference, deck.pair in full project features. Use matching Windows host, deck and service builds.",
    "DECK_MOMENTS_UNSUPPORTED": "Check deck.moments in full project features. Use matching Windows host, deck and service builds.",
    "DECK_POINT_STALE": "Re-read the object in this project. Never substitute another row by name or position.",
    "DECK_POINT_AMBIGUOUS": "The target is not unique. Check both endpoints and stereo pairs for sends.",
    "WAVEFORM_REQUIRES_SHARED_LISTEN": "Use waveform on apply only for a single listen with recipient=mcp_client. "
                                      "For an approved comparison add waveform to marine_audio_listen instead.",
    "LOCAL_TRIAL_UNSEEN": "Read marine_changes_status with the original key. Check local_trials before selecting a human round.",
    "OBSERVATION_UNSUPPORTED": "Use a matching host and server with project.observe. See marine_project_get definitions=[\"observe\"].",
    "OBSERVATION_EXPIRED": "The previous endpoint is unavailable to this client or binding. Confirm the target and start a new observation.",
    "OBSERVATION_STALE": "The target changed or disappeared. Confirm its current references before observing it again.",
    "OBSERVATION_AMBIGUOUS": "Cannot identify the intended object uniquely. Check the references and choose a narrower target.",
    "OBSERVATION_LIMIT": "Use a smaller target such as one FX, parameter or MIDI item. No partial difference was returned.",
    "OBSERVATION_TIMEOUT": "The endpoint read took too long. Narrow the scope or wait for REAPER to become idle.",
    "OBSERVATION_UNAVAILABLE": "Check project, target and binding, then read again. Missing evidence does not imply no changes.",
    "OBSERVATION_NONE": "No shared deck target. Point on Pocket Stage or specify a reference.",
    "NO_ACTIVE_MIDI_EDITOR": "Focus the intended MIDI editor, use selected_items=true for an intended arrange selection, "
                             "or supply confirmed item_ref or item_refs.",
    "SELECTED_ITEMS_UNAVAILABLE": "Cannot verify the arrange selection. Check midi.selected_items in full=true project "
                                  "features and use matching host and service builds.",
    "SELECTED_ITEMS_LIMIT": f"More than {MAX_MIDI_ITEMS} arrange items selected. Narrow the selection or supply "
                            f"confirmed item_refs in groups of at most {MAX_MIDI_ITEMS}.",
    "STALE_ITEM_SELECTION": "Check which arrange items are selected. Read again with selected_items=true and confirm "
                            "the intended targets before preparing a new edit.",
    "MIDI_EDITOR_UNAVAILABLE": "Cannot verify this editor and its editable takes in the bound project. Check focus and active takes or give explicit item_refs.",
    "MIDI_EDITOR_LIMIT": f"More than {MAX_MIDI_ITEMS} editable takes. Use confirmed item_refs in groups of at most {MAX_MIDI_ITEMS}.",
    "ENVELOPE_RANGE_TOO_LARGE": f"Use dense=true on envelope.write or envelope.clear for up to {DENSE_POINTS} existing points.",
    "DENSE_RANGE_TOO_LARGE": f"Choose a window containing at most {DENSE_POINTS} existing points.",
    "ENVELOPE_TOO_LARGE": "Check total points after replacement. The entire base envelope must fit 65536 points.",
    "INVALID_POINT": "Use strictly increasing times inside [start_ms,end_ms), also distinct and in range after conversion to seconds. Use nonzero tension only with bezier.",
    "UNSUPPORTED_MIDI_SOURCE": "Check the active MIDI source. Direct note edits need an unlooped inline source "
                               "at normal speed with zero offset. Keep the source intact. Other event constraints may apply.",
    "STALE_NOTE": "Repeat marine_timeline_get with the same target source, including selected_items=true if used. "
                  "For selected notes use view=selected_notes. "
                  "Otherwise use view=notes and note_refs=true. Check the original subset and refresh item_version, "
                  "note_snapshot and note_ref only if the edit still applies.",
    "UNSUPPORTED_RENDER_OPERATION": f"Check this comparison. Supported changes include {AUDITION_OPS}. "
                                    "For insertion check midi.audition_insert in project features.",
    "EMPTY_SCOPE": "A fixed comparison needs an FX, fader or note change. A rename alone cannot be auditioned. " + _AUDITION_TAP,
    "RENDER_REQUIRES_GAINS": "Without position, render only sums dry gains for up to four tracks. " + _AUDITION_TAP,
    "SCOPE_REQUIRED": "Ranges need scope. " + _AUDITION_TAP,
    "MIDI_AUDITION_CHANGED": "MIDI creation no longer matches the audition. Check the take, MIDI resolution and "
                             "any remaining steps before previewing again.",
    "STALE_BEND": "Read marine_timeline_get for the same item_ref with view=pitch_bend. Check the target and use a fresh item_version, bend_snapshot and bend_ref.",
    "AMBIGUOUS_BEND": "The target or result would be indistinguishable from another point at this source position.",
    "INVALID_PPQ_WINDOW": "Supply both start_ppq and end_ppq, with start_ppq < end_ppq, in raw take PPQ.",
    "AMBIGUOUS_NOTE": "Check overlapping notes at this channel and pitch in REAPER. Do not guess an index.",
    "INVALID_NOTE_WINDOW": "Within needs increasing raw start_ppq/end_ppq, absolute start_ms/end_ms, one region_ref or one same-track area_ref. "
                           "Only ordinary patches may omit time and use keep_note_refs or allow alone.",
    "NOTE_PROTECTED": "Leave this note intact, including on removal. Use an unprotected target inside the agreed window.",
    "NOTE_OUTSIDE_WINDOW": "Keep both ends inside the item and window before and after the edit, including rounding. "
                           "within uses project ms. Inserted notes use item-relative ms.",
    "NOTE_FIELD_DENIED": "Keep the proposed changes inside within.allow. Insert and remove are independent permissions.",
    "SOURCE_BOUNDS_CHANGED": "Check the item and its source length in REAPER before preparing a fresh edit.",
    "STALE_CANDIDATE": "Read marine_changes_status with the original key and candidate={round}. "
                       "Use those refs only for edits from that round.",
    "ROUND_HISTORY_TOO_LARGE": "This branch exceeds the retained MIDI budget. Try a shorter path or select a completed round.",
    "UNKNOWN_ROUND": "Check the latest completed round with marine_changes_status using this comparison's key.",
    "ROUND_UNAVAILABLE": "Check that the round is complete and the same comparison is still active.",
    "NOT_AUTHORIZED": "Check marine_changes_status with the original key. This action needs an approved, active comparison.",
    "AUDIO_NOT_AUTHORIZED": "WAV access requires approved recipient=mcp_client for this task. Local playback and feedback grant no access.",
    "WRONG_CLIENT": "Only the original client can continue this task. Keep its plan and key.",
    "LISTEN_CUE_UNAVAILABLE": "Check audio.listen_cue in project features and use matching deck and service builds.",
    "LISTEN_CUE_TRANSPORT": "The project is playing or paused. An excerpt can be offered once the transport is stopped.",
    "LISTEN_CUE_STALE": "Check listen_cue.revision on marine_changes_status. The suggestion changed or the deck closed.",
    "NOTE_OVERLAP": "Check start times and lengths. Notes of the same pitch on one channel must not overlap.",
    "TOO_MANY_RANGES": TRIAL_COST,
    "INVALID_VELOCITY": "Check each snapshot velocity plus velocity_delta or both velocity_delta_range endpoints. "
                        "Every result must be 1–127.",
    "DECK_COMPARE_ACTIVE": "Temporary B is active. " + SOURCE_HELP + " Saves do not accept source.",
    "DECK_COMPARE_REQUIRED": "in_mix needs an active temporary B. Ask the user to check B in REAPER. Never substitute project.",
    "DECK_SOURCE_UNAVAILABLE": "Cannot verify the requested deck source. Ask the user to check it in REAPER. Do not switch sources.",
    "DECK_MONITOR_ACTIVE": "Wait for the user to finish temporary deck solo or release DRY. Ordinary manual settings are unaffected.",
    "DECK_LOOP_ACTIVE": "A temporary deck loop is active. Wait for the user to finish. Keep the project's manual ranges and repeat setting.",
    "DECK_RESTORE_PENDING": "Deck state is unresolved. Ask the user to check restoration in REAPER before continuing.",
    "SOURCE_CHANGED": "Check the chosen A/B source, media, routing and plug-in state in REAPER. Confirm the intended source before a fresh preview. If it keeps changing, stop and report it.",
    "STALE_CURSOR": "Read the first page again without cursor. Keep the same filters and use the new next_cursor.",
    "ITEM_CHANGED": "Read marine_timeline_get with view=items. Check changes to the same item_ref. Preview with its current item_version only if the edit still applies.",
    "INVALID_SOURCE_BOUNDS": "Check source_offset_ms + length_ms * play_rate against source_length_ms (marine_timeline_get, full=true). No automatic trimming or looping.",
    "INVALID_FADE_BOUNDS": "Check fade_in_ms and fade_out_ms, including retained values (marine_timeline_get, full=true). Their sum must fit length_ms.",
    "UNSUPPORTED_AUDIO_SOURCE": "Check marine_timeline_get view=items with full=true. Use one non-looping project Media WAV without stretch markers or automatic fades.",
    "ITEM_OVERLAP": "Read marine_timeline_get with view=items for existing clips. Include planned clips on the same track "
                    "in this batch. Preview again with a non-overlapping range in ms or ticks if it fits the edit.",
    "DUPLICATE_OPERATION": "Check this batch for repeated or conflicting operations on the same target. "
                           "Resolve conflicts and preview again. If intent is unclear, ask before choosing a value.",
    "STALE_ITEM": "Read marine_timeline_get with view=items. Verify the intended clip before using its item_ref and item_version. Stop if missing or ambiguous.",
    "TRACK_CHANGED": 'Read marine_tracks_list with fields=["track_ref","selected"]. Verify the intended track and selection before continuing.',
    "STALE_TARGET": 'Verify track_ref with marine_tracks_list and fields=["track_ref"]. For local_ref, put track.create earlier in the same batch. Never substitute by name alone.',
    "STALE_FX": "Read marine_fx_list with track_refs. Verify the same FX instance before using its fx_ref. Stop if it was replaced.",
    "STALE_PARAM": "Read marine_fx_list with fx_ref. Verify the parameter name and range before using a fresh param_ref in a new preview.",
    "STALE_SEND": "Read marine_routing_get again. Verify both tracks and a unique stereo mapping before a fresh preview.",
    "AMBIGUOUS_SEND": "Do not retry or choose by index. Read marine_routing_get for both tracks. "
                      "Stop until the requested channel mapping identifies exactly one send.",
    "SEND_IDENTITY_CHANGED": "Read marine_routing_get for both tracks. Check the mapping and any remaining changes before a new preview.",
    "SEND_CONTROLLED": "Inspect the send volume envelope and automation modes in REAPER. Leave existing automation intact.",
    "SEND_BELOW_RESOLUTION": "REAPER cannot preserve this send level change as a separate undo step.",
    "STALE_REGION": "Read marine_timeline_get with view=markers. Check the original region still exists before previewing again.",
    "AREA_UNAVAILABLE": "Read marine_project_get with context=['areas'] on matching builds. Unknown does not mean empty.",
    "STALE_AREA": "Re-read context=['areas']. Compare the track, source and time before previewing again.",
    "AREA_CHANGED": "The frame changed. Check the user's current frames with context=['areas'] before a new preview.",
    "AREA_TRACK_MISMATCH": "Use the item on the same track as the media area. Check its item_refs in context=['areas'].",
    "AREA_NOT_EDITABLE": "Check editable and reason in context=['areas']. Only full-height ordinary media areas are writable.",
    "AREA_TOO_SHORT": "The whole audio file must fit. Choose a longer area or a shorter file. No automatic trimming.",
    "BAD_AREA_WINDOW": "Use within_ms=[from,to] relative to the area start. Include before_ms and after_ms. Use 20–16000 ms locally, 20–4000 ms for metrics_only or mcp_client.",
    "REGION_CHANGED": "Read marine_timeline_get with view=markers. Check the region number, name and range before previewing again.",
    "MARKER_STATE_UNAVAILABLE": "Marker state is unknown. Check timeline.marker_state in full project features and matching builds.",
    "MARKER_UNAVAILABLE": "REAPER could not read the marker list reliably. Do not infer an empty selection.",
    "REGION_SELECTION_CHANGED": "The region selection changed. Check view=markers with selected_only=true before a fresh preview.",
    "NO_SELECTED_REGION": "Select a region in REAPER or use its region_ref from view=markers. A point marker has no duration.",
    "AMBIGUOUS_REGION": "Check view=markers with selected_only=true. Specify one region_ref if the intended region is clear.",
    "BAD_REGION_WINDOW": "Use the region or within_ms=[from,to] relative to its start. Include before_ms and after_ms. Use 20–16000 ms locally, 20–4000 ms for metrics_only or mcp_client. The audible start must be at or after zero.",
    "TEMPO_CHANGED": "Read marine_timeline_get with view=tempo. Review the tempo map and preview with the current tempo_version only if the edit still applies.",
    "PLAN_CHANGED": "Review the affected targets and preview remaining changes again. Do not resubmit the old plan.",
    "RACK_OUTPUT_UNAVAILABLE": "The MIX+ output JSFX is missing or differs from this build. Check the Pocket Stage and MCP versions and the installed Rack Output before rendering again.",
    "STALE_PLUGIN": "Refresh project_ref with marine_project_get. Call marine_fx_list with that project_ref and "
                    "installed={} (filter by name_contains) for a fresh plugin_ref. Verify the plug-in and track before previewing fx.add again.",
    "SESSION_LIMIT": "This REAPER binding has used all 256 idempotency keys. Save needed receipts, then ask the user "
                     "to switch MCP OFF and rebind the same project in ASK. Restart the MCP server, refresh project "
                     "and object refs with marine_project_get and the relevant lists, then preview only remaining work.",
    "ENUM_VALUE_UNKNOWN": "Retry fx.set_param with value_display set to one of options. Match the whole name, ignoring ASCII case.",
    "ENUM_DISPLAY_REQUIRED": "Replace value_normalized or range_normalized with value_display set to one of options.",
    "ENUM_UNAVAILABLE": "The plug-in did not expose a reliable list of distinct options. Set this parameter in REAPER.",
    "BUSY": "Check the active task with marine_changes_status using its original key. Wait, or stop your own task with marine_changes_apply using its original plan_id, idempotency_key and stop=true.",
    "PLAN_ALREADY_SUBMITTED": "This plan already has a key. Check marine_changes_status with the original key and match plan_id.",
    "NO_PROPOSAL_SLOTS": "Proposals need scope.ranges or an active scope.note_variants trial. Apply renders scope.fixed_candidate automatically. "
                         "Ordinary edits write on approved apply.",
    "RENDER_PENDING": "Check marine_changes_status with the original key and wait for the render to finish.",
    "RENDERER_DIALOG_BLOCKED": "Check details for the offline load dialog. Ask the user to check plug-in prompts and missing media in REAPER, then preview a new plan.",
    "DISCRETE_PARAM": "This stepped control is read-only for both value_display and value_normalized. Use a continuous control or ask the user to set the switch in REAPER.",
    "SAVE_PROJECT_FIRST": 'While stopped, preview and apply [{"op":"project.save_first","stem":"Session01"}] '
                          'alone for a new folder under REAPER’s recording directory. Verify marine_project_get.saved '
                          'and re-preview. To use an existing Media folder ask the user to save there in REAPER.',
    "PROJECT_ALREADY_SAVED": "Check marine_project_get.saved. Use project.save_copy with a fresh stem for a sibling copy, or continue with the saved project.",
    "SAVE_LOCATION_UNAVAILABLE": "Ask the user to save this tab to a writable local folder in REAPER. Verify marine_project_get.saved before retrying.",
    "FIRST_SAVE_UNVERIFIED": "Check the open tab and files in REAPER before doing anything else. Do not repeat the save.",
    "SOURCE_UNAVAILABLE": "Check the requested media in the saved project's Media folder. Do not replace or delete items automatically.",
    "MEDIA_SCAN_LIMIT": "Full WAV verification exceeded the time budget. Preview fewer distinct files per batch. A single large file can exceed this limit.",
    "POST_FX_EXCLUDES_FADER": "Use post_fader for this track, or master without track_ref.",
    "GAIN_UNAVAILABLE": "Check the actual fader. Both levels must survive Undo without becoming zero, up to linear 4.",
    "GAIN_BELOW_RESOLUTION": "REAPER cannot preserve this fader change as a separate undo step. Check the original and requested levels.",
    "INVALID_GAIN_CHANGE": "The requested target requires a change outside -12 to +6 dB. Check the current fader and the intended target.",
    "NEW_GAIN_RANGE": "Use a fixed change on the new track or read its created track_ref before requesting a trial range.",
    "OUTPUT_EXISTS": "Choose a new stem and preview again. MARINE never overwrites an existing file.",
    "FX_STATE_CHANGED": "Reread the selected instance with marine_fx_list, fx_ref and state=true. Check edits before another preview.",
    "FX_STATE_UNSUPPORTED": "Only verified stock ReaEQ and ReaSynth can be copied. Dropdown selection requires stock ReaEQ.",
    "PRESET_UNVERIFIED": "Selection did not demonstrate a public effect. Inspect the actual controls and EQ bands. Do not assume a reset.",
    "FX_PIN_MAPPING": "Copy requires stock stereo pin assignments. The source routing will not be rewritten.",
    "INVALID_PRESET": "Check the current preset.count. Use a zero-based index and no file or preset name.",
    "SAMPLE_EMPTY": "Existing empty slots may keep sounding after undo. Change keys only, or explicitly request a new fx.add with sample.",
    "SAMPLE_MULTIPLE": "Multiple slots are read-only. Inspect sampler.slots with marine_fx_list and fx_ref.",
    "SAMPLE_UNSUPPORTED": "Choose an installed stock ReaSamplOmatic5000 via plugin_ref, or inspect an existing sampler by fx_ref.",
    "SAMPLE_ROOT_UNAVAILABLE": "Check marine_project_get.sample_root. Only the user can select a folder in REAPER. Use a fresh preview after a change.",
    "SAMPLE_OUTSIDE_PROJECT": "Audio edits require a WAV in the saved project's Media folder. Only sampler slots may use the user's selected extra folder.",
    "SAMPLE_MISSING": "Check the relative name and last confirmed SHA-256. Use project Media for audio edits and default samples. Only samplers accept an explicit root_ref.",
    "SAMPLE_HASH_MISMATCH": "The chosen file differs from if_sha256. Check the full relative path and the previous receipt before retrying.",
    "SAMPLE_UNSAFE": "Check each folder and the WAV under the sample root. Links, redirects and unverifiable identities are blocked.",
    "SAMPLE_UNREADABLE": "Check that the WAV and its folders are readable and no writer holds the file open.",
    "SAMPLE_LIMIT": "Check the WAV size and total distinct media in this plan. Preview a smaller independent plan if needed.",
    "INVALID_KEY_RANGE": "Supply inclusive integer MIDI keys, 0 <= key_start <= key_end <= 127. Omitted endpoints keep their original values.",
    **{code: reason + _DISPLAY_FALLBACK for code, reason in _DISPLAY_REASON.items()},
}


def _error_next_step(data):
    if isinstance(data, dict):
        hint = ERROR_NEXT_STEPS.get(data.get("error"))
        details = data.get("details") or {}
        if isinstance(details, dict) and details.get("phase") == "render_preflight":
            if data.get("error") == "RESULT_TOO_LARGE":
                hint = ("Inspect the FX control targets. Their indexed chains still share the regular lookup budget."
                        if details.get("resource") == "routes_or_fx" else
                        "The complete shared note results must fit one reply. Reduce the number of trial targets."
                        if details.get("resource") == "shared_note_results" else
                        "The full project evidence and review must fit one reply. A shorter window cannot reduce this scan.")
            elif data.get("error") in ("FX_OFFLINE", "FX_UNAVAILABLE"):
                hint = "Check FX on details.track_number (0 = master), including containers. Restore availability before previewing again."
            elif data.get("error") == "SNAPSHOT_TOO_LARGE":
                hint = "The combined track states exceed the snapshot limit. A shorter window cannot reduce this scan."
            elif data.get("error") == "RENDER_SCAN_TIMEOUT":
                hint = "The dependency scan stopped before rendering. Check host load before making a fresh preview."
        if (data.get("error") == "RENDERER_DIALOG_BLOCKED" and
                (data.get("details") or {}).get("window_title") == "VST Plug-in Scan"):
            hint = ("Ask the user to check REAPER's VST scan for a slow plug-in or activation prompt. "
                    "details.suspected_plugin, if present, is a clue only. Resolve the prompt before previewing again.")
        if data.get("error") == "SOURCE_UNAVAILABLE" and data.get("track_ref"):
            hint = ("Read marine_timeline_get with view=items and this track_ref. Match the item_ref or start_ms, "
                    "then check the source in REAPER. Relink media before retrying. Do not delete the item.")
        if data.get("error") == "ITEM_CHANGED" and "selection_only_changed" in (data.get("details") or {}):
            hint = ERROR_NEXT_STEPS["STALE_NOTE"]
        # A stale reference may surface after earlier steps have already run.
        state = data.get("state")
        if state in ("partial", "unknown") and data.get("error") != "FIRST_SAVE_UNVERIFIED":
            hint = _RECOVER_PLAN
        elif state == "not_found":
            hint = ("No matching idempotency_key in this binding. Check the first apply. "
                    "Do not replay an unconfirmed write. Query marine_changes_status with the original key, "
                    "compare plan_id, then re-read affected objects and any output files.")
        elif data.get("error") == "IDEMPOTENCY_CONFLICT":
            hint = "Key belongs to a different plan. " + _RECOVER_PLAN
        elif not data.get("plan_id") and state in (
                "awaiting_confirmation", "running", "applied", "rendering", "authorized", "candidate", "compared", "exported"):
            hint = "Plan identity unconfirmed. " + _RECOVER_PLAN
        if (data.get("metrics_only") is True and data.get("cleanup_pending") is True
                and (data.get("error") or data.get("cancel_reason"))):
            hint = ((hint + " ") if hint else "") + "Check temporary render cleanup locally before continuing."
        if hint and not data.get("next_step"):
            return {**data, "next_step": hint}
    return data


def _exclusive_reason(err, path):
    """Name the conflicting fields in a oneOf error. Keep paths in user input order."""
    reason = err.validator
    value = err.instance
    if path in (["scope", "render"], ["listen"]):
        reason = TAP_HELP
    elif isinstance(value, dict) and value.get("op") == "project.render":
        if "targets" not in value:
            path.append("stem")
            reason = "Missing stem"
        else:
            reason = "Use a single stem or targets. With targets, put stem, position and any track_ref inside each target."
    elif path[-2:-1] == ["notes"] or isinstance(value, dict) and value.get("op") == "item.insert_midi":
        ticks = ("tick", "duration") if path[-2:-1] == ["notes"] else ("start_tick", "length_ticks")
        reason = f"Use exactly one complete pair: {ticks[0]} + {ticks[1]} or start_ms + duration_ms."
        ms = [k for k in MIDI_MS if k in value]
        present = [k for k in ticks if k in value]
        path.append(ms[0] if ms and present else next(k for k in (MIDI_MS if ms else ticks) if k not in value))
    elif path[-2:-1] == ["edits"]:
        if "shift_ms_range" in value and {"insert", "remove", "tick", "shift_ms"} & value.keys():
            reason = "Use shift_ms_range alone for onset trials on an existing note."
            path.append("shift_ms_range")
        elif ("velocity_delta_range" in value and
              {"insert", "remove", "velocity", "velocity_delta", "velocity_range"} & value.keys()):
            reason = "Use velocity_delta_range as the only velocity field on an existing note."
            path.append("velocity_delta_range")
        elif "velocity_range" in value and {"insert", "remove", "velocity", "velocity_delta"} & value.keys():
            reason = "Use velocity_range alone for velocity trials on an existing note."
            path.append("velocity_range")
        elif ("insert" in value or "remove" in value) and ("shift_ms" in value or "velocity_delta" in value):
            reason = "Use shift_ms and velocity_delta only to update existing notes by note_ref."
            path.append("shift_ms" if "shift_ms" in value else "velocity_delta")
        elif "tick" in value and "shift_ms" in value:
            reason = "Use either tick or shift_ms."
            path.append("shift_ms")
        elif "velocity" in value and "velocity_delta" in value:
            reason = "Use either velocity or velocity_delta."
            path.append("velocity_delta")
        elif "insert" in value:
            reason = NOTE_TIMING_HELP
        else:
            reason = "Use either note_ref or note_refs with changes or with remove alone."
    elif all(set(choice) == {"required"} for choice in err.validator_value):
        reason = "Use exactly one of " + ", ".join(choice["required"][0] for choice in err.validator_value)
    return reason


def _argument_error(name, args, err):
    """Select only the requested variant. Never serialize validator messages or input values."""
    path = list(err.absolute_path)
    item = err.instance
    if name == "marine_changes_apply" and path == ["proposal", "values"] and err.validator == "anyOf":
        choice = 1 if isinstance(item, dict) else 0
        err = next(e for e in err.context if e.schema_path[0] == choice)
        path = list(err.absolute_path)
        item = err.instance
    if (name == PREVIEW and err.validator == "anyOf" and path[:1] == ["operations"]
            and isinstance(item, dict)):
        tag = item.get("op")
        if not isinstance(tag, str) or tag not in OPERATIONS:
            return _step_error(path[1]+1, "INVALID_ARGUMENTS", "op",
                               reason="Use a listed marine_changes_preview op name. For its schema use marine_project_get definitions.")
        branch = tuple(OPERATIONS).index(tag)
        err = next(e for e in err.context if e.schema_path[0] == branch)
        path = list(err.absolute_path)
        if (tag == "project.render" and path[2:] == ["targets"] and
                err.validator in ("contains", "maxContains", "oneOf")):
            # Explain which of the cross-target conditions failed, in either catalog.
            error = _render_targets_error(path[1]+1, item)
            if error:
                return error
        if (tag == "item.edit_pitch_bend" and err.validator == "anyOf"
                and path[-2:-1] == ["edits"] and isinstance(err.instance, dict)):
            # Match a bend patch or insertion by the discriminator in this edit.
            insert = "insert" in err.instance or ("ppq" in err.instance and "bend_ref" not in err.instance)
            err = next(e for e in err.context
                       if ("insert" in err.validator_value[e.schema_path[0]]["properties"]) == insert)
            path = list(err.absolute_path)
    reason = str(err.validator)
    value = err.instance
    if (name == PREVIEW and path[2:3] == ["edits"] and
            (path[4:5] == ["shared_ranges"] or "shared_ranges" in err.schema_path)):
        path = [*path[:4], "shared_ranges"]
        reason = "Use shared_ranges=true with at least two note_refs and a range in this edit. Omit for independent notes."
    elif err.validator == "additionalProperties" and name == PREVIEW:
        reason = "Unexpected field"
        for key in value:
            if key not in err.schema["properties"] and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,23}", key):
                path.append(key)
                break
    elif err.validator == "required":
        missing = [k for k in err.validator_value if k not in value]
        reason = "Missing " + ", ".join(missing)
        if name == PREVIEW:
            path.append(missing[0])
    elif name == PREVIEW and path[2:3] == ["edits"] and path[4:5] == ["velocity_delta_range"]:
        reason = "Use two increasing integer deltas within -126 to 126. Both results must stay in 1–127."
    elif err.validator == "dependentRequired" and name == PREVIEW:
        for key, required in err.validator_value.items():
            if key in value and not all(k in value for k in required):
                reason = key + " requires " + ", ".join(required)
                path.append(key)
                break
    elif err.validator == "not" and isinstance(value, dict) and value.get("op") == "item.edit":
        reason = "Audio fields cannot be combined with cc or transpose_semitones on the same item."
        path.append(next(k for k in MIDI_OPTIONS if k in value))
    elif err.validator == "not" and isinstance(value, dict) and "lane" in value:
        reason = "FX requires fx_ref and param_ref only. Volume and pan require track_ref only."
        path.append("track_ref" if value["lane"] == "fx" else next(k for k in ("fx_ref", "param_ref") if k in value))
    elif path[2:] == ["targets"] and err.validator in ("minItems", "maxItems"):
        reason = f"Choose 1–{MAX_RENDER_TRACKS} tracks and optionally one master."
    elif path[2:3] == ["targets"] and err.validator == "enum":
        reason = "Use post_fx (before fader) or post_fader with track_ref, or master without track_ref."
    elif path[2:3] == ["targets"] and err.validator == "not":
        if isinstance(value, dict):
            path.append("track_ref")
            reason = "Master has no track_ref."
        else:
            reason = "Whitespace is not allowed."
    elif err.validator == "oneOf" and name == PREVIEW:
        reason = _exclusive_reason(err, path)
    if name == DECK_POINT and err.validator in ("oneOf", "dependentRequired", "additionalProperties"):
        reason = ("Use one track_ref, track_refs, fx_ref (optionally with param_ref), marker_ref, region_ref, area_ref, "
                  "or both source_ref and destination_ref with source_channels and destination_channels. "
                  "Optional reference takes a different target in the same project. No free text.")
    if name == PREVIEW and not path and err.validator in ("oneOf", "not"):
        path = ["listen"] if "listen" in args else ["operations"]
        reason = "Provide operations with optional scope, or listen alone."
    if name == PREVIEW and path in (["listen"], ["scope", "render"]) and isinstance(value, dict):
        refs = value.keys() & {"region_ref", "area_ref"}
        if refs and "position" not in value:
            path.append("position")
            reason = TAP_HELP
        elif ((not refs and REGION_WINDOW.keys() & value.keys()) or len(refs) > 1
              or refs and ("start_ms" in value or "duration_ms" in value)):
            path.append("area_ref" if "area_ref" in refs else "region_ref")
            reason = REGION_HELP
    if name == PREVIEW and path[-1:] == ["region_ref"] and "within" not in path:
        reason = REGION_HELP
    if name == PREVIEW and path[-1:] == ["area_ref"]:
        reason = "Use one current area_ref from marine_project_get context=['areas'] without other time fields."
    if (name == PREVIEW and isinstance(value, dict) and "area_ref" in value
            and value.get("op") in ("item.insert_midi", "item.insert_audio")):
        conflicts = ("track_ref", "start_tick", "length_ticks", "start_ms", "duration_ms")
        conflict = next((k for k in conflicts if k in value), None)
        if conflict:
            path.append(conflict)
            reason = "area_ref already sets the destination and placement. Omit track_ref and item timing."
    if name == PREVIEW and path == ["listen", "position"] and TAP_HELP not in reason:
        reason += ". " + TAP_HELP
    if name == PREVIEW and path == ["scope"] and err.validator == "anyOf":
        operations = args.get("operations")
        if isinstance(operations, list) and any(isinstance(op, dict) and op.get("op") in NOTE_AUDITIONS
                                                for op in operations):
            path += ["render", "position"]
            reason = _AUDITION_TAP
        else:
            reason = "Without a positioned audition, supply max_rounds, duration_seconds and delivery. " + _AUDITION_TAP
    if name == PREVIEW and path in (["listen", "recipient"], ["scope", "render", "recipient"]):
        reason = "Use local or mcp_client. Only a standalone listen also accepts metrics_only."
    if name == PREVIEW and path == ["scope", "render"] and isinstance(value, dict) and "source" in value and "position" not in value:
        path.append("position")
        reason = "source requires position. " + TAP_HELP
    if name == "marine_timeline_get":
        for flag in ("selected_only", "visible_only"):
            if flag in args and (args.get("view") != "markers" or args[flag] is not True):
                path = [flag]
                reason = "Use selected_only=true or visible_only=true with view=markers."
                break
    if name == "marine_audio_measure" and path == ["position"]:
        reason = MEASURE_HELP
    elif name == "marine_fx_list" and "names_only" in args and (
            args["names_only"] is not True or "fx_ref" not in args or "display_at" in args or args.get("state") is True):
        path = ["names_only"]
        reason = "names_only=true requires fx_ref and excludes display_at and state=true."
    elif name == "marine_fx_list" and "display_at" in args and "fx_ref" not in args:
        path = ["display_at"]
        reason = "display_at requires fx_ref for a single FX instance."
    elif name == "marine_fx_list" and path[:1] == ["display_at"]:
        reason = f"Use 1–{MAX_DISPLAY_AT} distinct normalized positions from 0 to 1."
    elif (name == "marine_fx_list" and "track_refs" not in args and "limit" in args
          and (path == ["limit"] or (isinstance(args["limit"], (int, float)) and args["limit"] > FX_PAGE))):
        path = ["limit"]
        reason = f"Use 1–{FX_PAGE} for parameters or installed plugins. names_only=true with fx_ref allows 1–{FX_NAMES_PAGE}."
    elif name == "marine_fx_list" and "search" in args and "fx_ref" not in args:
        reason = "Parameter search requires fx_ref. For plug-ins use installed.name_contains."
    elif name == "marine_fx_list" and "installed" in args and "latency" in args:
        reason = "Latency requires track_refs or fx_ref for project instances."
    elif name == "marine_fx_list" and "track_refs" in args and ("limit" in args or "cursor" in args):
        reason = "Pagination requires fx_ref or installed, not track_refs"
    if name == DECK_POINT and "listen_cue" in args:
        path = path or ["listen_cue"]
        reason = ("Use listen_cue alone with plan_id and idempotency_key. Choose a completed round and two offsets "
                  "in ms, or withdraw=true. Include the latest revision to change or withdraw a cue.")
    elif name == "marine_changes_status" and "candidate" in args:
        reason = "Use idempotency_key and candidate={round, offset?, limit?} alone. No wait_ms or batches."
    elif name == "marine_changes_apply" and "proposal" in args and isinstance(args["proposal"], dict) and (
            {"from_round", "edits"} & args["proposal"].keys()):
        reason = ("Use round, an earlier from_round and fixed edits with that candidate's note refs. "
                  "No values or new ranges. See the item.edit_notes definition.")
    elif name == PREVIEW and path[:2] == ["scope", "note_variants"]:
        reason = "For one bounded item.edit_notes set note_variants=true with a positioned render and 2–20 rounds."
    elif name == PREVIEW and path[:1] == ["operations"] and isinstance(item, dict) and item.get("op") == "item.edit_notes":
        if "within" in path and err.validator not in ("additionalProperties", "uniqueItems", "enum"):
            reason = ERROR_NEXT_STEPS["INVALID_NOTE_WINDOW"]
        elif "replace_within" in item and "within" not in item and "edits" not in item:
            path, reason = [*path[:2], "within"], ERROR_NEXT_STEPS["INVALID_NOTE_WINDOW"]
        elif ("replace_within" in path or "edits" in path) and err.validator in ("not", "oneOf") and (
                isinstance(value, dict) and ({"start_ms", "duration_ms", "start_ppq", "end_ppq"} & value.keys()
                                             or "replace_within" in path)):
            reason = NOTE_TIMING_HELP
    elif name == "marine_timeline_get" and "within" in args:
        reason = ("Use within alone on notes or selected_notes, optionally with before_ms and after_ms. "
                  "Give absolute start_ms/end_ms, raw start_ppq/end_ppq, one region_ref or one same-track area_ref. References are automatic.")
    error = {"error": "INVALID_ARGUMENTS", "path": path, "reason": reason}
    if path[-1:] == ["source"]:
        if name == "marine_audio_measure":
            error.update(reason="Only project is supported here.", next_step=MEASURE_SOURCE)
        elif name == PREVIEW:
            if path[2:3] == ["targets"]:
                error["reason"] = "Choose one source on project.render for the entire group."
            elif err.validator == "additionalProperties":
                error["reason"] = "Set source only on listen, scope.render with position or project.render."
            else:
                error.update(reason="Use project or in_mix.", next_step=SOURCE_HELP)
    if (reason == "maxItems" and path[-1:] == ["points"] and isinstance(item, dict)
            and item.get("op") == "envelope.write"):
        error.update(operation_index=path[1]+1, max_points=err.validator_value,
                     next_step=(f"Use dense=true for up to {DENSE_POINTS} points."
                                if not item.get("dense") else f"Use at most {DENSE_POINTS} points."))
    if path == ["limit"] and reason in ("minimum", "maximum", "type"):
        error["next_step"] = f"Use an integer limit from {err.schema['minimum']} to {err.schema['maximum']} for {name}."
    if path == ["item_refs"] and reason == "maxItems":
        error["next_step"] = f"Split item_refs into groups of at most {err.validator_value} for this view."
    if name == "marine_timeline_get" and "selected_items" in args and (
            "selected_items" in err.schema_path or path in (["selected_items"], ["view"], ["note_refs"])):
        error.update(path=path or ["selected_items"], reason="Use selected_items=true with view=notes or selected_notes "
                     "without item_ref, item_refs or track_ref. Only notes allows note_refs=false.")
    if name == PREVIEW and path == ["operations"] and reason == "maxItems":
        error["next_step"] = BATCH_HELP
    if name == "marine_changes_apply" and path[:2] == ["proposal", "values"] and reason in ("maxItems", "maxProperties"):
        error["next_step"] = TRIAL_COST + " Match the preview's scope.ranges."
    if name == PREVIEW:
        error.update(state="rejected", writes_performed=0)
    return error


def _preview_guidance(data, args):
    """Only give repair hints for a known refusal. A preview has no execution key."""
    path = data.get("path") or []
    code = data["error"]
    if code == "EMPTY_SCOPE" and data.get("next_step") == ERROR_NEXT_STEPS[code]:
        if "position" in args.get("scope", {}).get("render", {}):
            return {**data, "next_step": "No candidate was accepted. A rename alone has no audio. "
                    "If FX, fader or note changes were requested, check for matching MARINE host and service builds."}
    if code in _DISPLAY_REASON and data.get("next_step") == ERROR_NEXT_STEPS[code]:
        ops = args.get("operations", ())
        index = data.get("operation_index", 1 if len(ops) == 1 else None)
        if type(index) is int and 1 <= index <= len(ops) and ops[index-1].get("op") == "envelope.write":
            return {**data, "next_step": _DISPLAY_REASON[code] + " For FX envelopes, marine_envelope_get "
                    "reports raw units. Use fx_raw only with verified raw point values."}
    if data["error"] in ("MIDI_RESOLUTION", "INVALID_NOTE", "NOTE_OVERLAP"):
        index = data.get("operation_index", 1 if len(args.get("operations", ())) == 1 else None)
        if isinstance(index, int) and 1 <= index <= len(args.get("operations", ())):
            op = args["operations"][index-1]
            if data["error"] == "NOTE_OVERLAP":
                if (op.get("op") in ("item.insert_midi", "item.replace_midi")
                        and any("start_ms" in note for note in op["notes"])):
                    return {**data, "next_step": "Check item-relative start_ms and duration_ms. Notes of the same "
                            "pitch on one channel must not overlap. No notes were trimmed."}
                return data
            if op.get("op") in ("item.insert_midi", "item.replace_midi"):
                return {**data, "next_step": "Check item-relative start and end times. Both must fit the item "
                        "and round to distinct source pulses. Use a complete pair per note: tick + duration "
                        "or start_ms + duration_ms."}
            if op.get("op") == "item.edit_notes" and ("replace_within" in op or any(
                    {"start_ms", "start_ppq", "offset_ms", "offset_tick"} & e.keys() for e in op.get("edits", ()))):
                return {**data, "next_step": NOTE_TIMING_HELP + " Both endpoints must fit and round to distinct pulses."}
            if op.get("op") == "item.edit_notes" and any("shift_ms" in edit or "shift_ms_range" in edit for edit in op.get("edits", ())):
                hint = ("Check the source PPQ grid. A nonzero shift_ms must move at least one source pulse. "
                        "Explicit tick and duration must be exactly representable." if data["error"] == "MIDI_RESOLUTION"
                        else "Check both note endpoints against the item bounds. By default shift_ms keeps the source PPQ length.")
                return {**data, "next_step": hint}
    if data["error"] == "ITEM_CHANGED":
        index, ops = data.get("operation_index"), args.get("operations", ())
        if type(index) is int and 1 <= index <= len(ops):
            ops = [ops[index - 1]]
        tags = {op["op"] for op in ops if "item_version" in op}
        if tags == {"item.edit_notes"} or "selection_only_changed" in (data.get("details") or {}):
            return {**data, "next_step": ERROR_NEXT_STEPS["STALE_NOTE"]}
        if tags == {"item.edit_pitch_bend"}:
            return {**data, "next_step": ERROR_NEXT_STEPS["STALE_BEND"]}
        if tags & {"item.edit_notes", "item.edit_pitch_bend"}:
            return {**data, "next_step": "Refresh item_version for each affected item_ref with marine_timeline_get. "
                    "For selections use view=selected_notes. Otherwise use view=notes with note_refs=true or "
                    "view=pitch_bend. Check the original subset before using fresh snapshots and refs."}
    if path[:1] in (["scope"], ["listen"]):
        key = path[0]
    elif len(path) > 1 and path[0] == "operations" and isinstance(path[1], int):
        step = args["operations"][path[1]]
        key = step.get("op") if isinstance(step, dict) else None
        if not isinstance(key, str) or key not in OPERATIONS:
            return data
    else:
        return data
    lookup = f'See marine_project_get with definitions=["{key}"].'
    return {**data, "next_step": (data.get("next_step", "") + " " + lookup).strip()}
