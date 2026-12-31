"""Build a disposable profile. Never populate an existing REAPER installation."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / "build"


def bake_review_art():
    """Embed the panel's 5x7 glyphs and sprites. No Pillow or runtime asset paths."""
    sys.path.insert(0, str(ROOT / "src/theme"))
    try:
        from pxfont import GLYPHS, SPRITES
        from stage_art import WING
    finally:
        sys.path.pop(0)
    rows = [GLYPHS.get(chr(i), GLYPHS["?"]) for i in range(128)]
    data = 'static constexpr const char *deckFont[] = {\n' + ',\n'.join(map(json.dumps, rows)) + '\n};\n'
    for name, mask in (("heart", SPRITES["heart"]), ("spark", SPRITES["spark"]), ("wing", "/".join(WING))):
        data += f'static constexpr char deck_{name}[] = "{mask}";\n'
    (BUILD / "mcp_art.h").write_text(data, "ascii")


def rack_output():
    """Take the JSFX and its relative name from the two sources used by Pocket Stage."""
    panel = ROOT / "src/panel"
    model = (panel / "read_model.lua").read_text("utf8")
    engine = (panel / "fx_rack/engine.lua").read_text("utf8")
    name = re.search(r'file="(MarinePocketStage/\w+\.jsfx)"', model)
    source = re.search(r"R\.source=\[=\[(.*?)\]=\]", engine, re.S)
    if not name or not source:
        raise ValueError("Missing Pocket Stage rack output")
    return name[1], source[1]


def compile_host(bench=False):
    BUILD.mkdir(exist_ok=True)
    bake_review_art()
    name, source = rack_output()
    (BUILD / "mcp_rack.h").write_text(
        f"static constexpr char rackPath[] = {json.dumps(name)};\n"
        f"static constexpr char rackSource[] = {json.dumps(source)};\n", "ascii")
    dll = BUILD / ("bench_read.dll" if bench else "reaper_marine_read.dll")
    subprocess.run(["g++", "-Ibuild", "-std=c++17", "-O2", "-Wall", "-Wextra", "-static", "-shared",
                    "-s", "-Wl,--no-insert-timestamp", "-DUNICODE", "-D_UNICODE", *(["-DMARINE_BENCH"] if bench else []),
                    "-o", str(dll.relative_to(ROOT)), "src/mcp/host_win.cpp", "-lgdi32", "-luser32",
                    "-lwinmm", "-ladvapi32", "-lole32", "-lbcrypt"], cwd=ROOT, check=True)
    return dll


def make_audio(folder):
    """Deterministic stereo sources, created only in a new disposable lab."""
    import array
    import math
    import wave
    for name, freq, amplitude in (("kick", 100, 8192), ("bass", 150, 4096), ("zero", 1, 0)):
        samples = array.array("h")
        for i in range(48000 * 4):
            value = round(amplitude * math.sin(math.tau * freq * i / 48000))
            samples.extend((value, value))
        with wave.open(str(folder / (name+".wav")), "wb") as wav:
            wav.setparams((2, 2, 48000, 0, "NONE", ""))
            wav.writeframes(samples.tobytes())


BLANK = '<REAPER_PROJECT 0.1 "7.86/x64" 0\n  MASTERMUTESOLO 0\n  SAMPLERATE 48000 1 0\n>\n'


def fixture(extra=0, audio=False):
    lines = ['<REAPER_PROJECT 0.1 "7.86/x64" 0', '  MASTERMUTESOLO 1']
    for i, name in enumerate(["Drums", "Kick", "Snare", "Bass", "Orchestra", "Snare", "木管"] +
                             [f"Pad {i+1}" for i in range(extra)]):
        lines.extend(['  <TRACK', '    NAME "' + name + '"'])
        if i in (0, 4):
            lines.append('    ISBUS 1 1')
        if i in (2, 6):
            lines.append('    ISBUS 2 -1')
        if i == 3:
            lines.extend(['    NCHAN 4', '    AUXRECV 1 0 1 0 0 0 0 0 2 -1 31 -1 ""'])
        if audio and i in (1, 2, 3):
            name = {1: "kick", 2: "zero", 3: "bass"}[i]
            lines.extend(["    <ITEM", "      POSITION 0", "      LENGTH 4", "      FADEIN 1 0",
                          "      FADEOUT 1 0", "      <SOURCE WAVE", f'        FILE "{name}.wav"',
                          "      >", "    >"])
        lines.append('  >')
    return "\n".join(lines + ['>', ''])


def _insert(source, tag, body):
    marker = "--@@" + tag + "@@"
    if source.count(marker) != 1:
        raise ValueError(f"Expected one insertion point for {tag}")
    return source.replace(marker, body)


def _actions(source, template):
    begin, end = "--@@PLANNER_BEGIN@@\n", "--@@PLANNER_END@@\n"
    before, _, rest = source.partition(begin)
    planner, _, after = rest.partition(end)
    if source.count(begin) != 1 or source.count(end) != 1 or not after or not planner.strip():
        raise ValueError("Expected one bounded shared planner")
    actions = {"Read.lua": before + planner + after, "Render.lua": _insert(template, "PLANNER", planner)}
    for name, body in actions.items():
        if "--@@" in body:
            raise ValueError(f"Unresolved insertion point in {name}")
    return actions


def assembled_actions():
    source = (HERE / "read.lua").read_text("utf8")
    for tag, path in (("READ_MODEL", "../panel/read_model.lua"),
                      ("AREA_READ", "../panel/area_read.lua"),
                      ("POINT_CHANGES", "../panel/point_changes.lua"), ("FX", "fx.lua"),
                      ("FX_STATE", "fx_state.lua"), ("SAMPLER", "sampler.lua"),
                      ("MARKERS", "markers.lua"), ("AREAS", "areas.lua"),
                      ("AUDIO", "audio.lua"), ("STATE_CLOCK", "state_clock.lua"), ("TEMPORARY", "temporary.lua"),
                      ("TEMPO", "tempo.lua"), ("TIMELINE", "timeline.lua"), ("NOTE_EDITS", "note_edits.lua"),
                      ("NOTE_BOUNDS", "note_bounds.lua"), ("CONTEXT", "context.lua"), ("POINT", "point.lua"),
                      ("OBSERVATION", "observation.lua"), ("OBSERVATION_WIRE", "../panel/observation_wire.lua"),
                      ("ENVELOPES", "envelopes.lua"), ("RECEIPTS", "receipts.lua"),
                      ("CHANGES", "changes.lua"), ("NOTE_VARIANTS", "note_variants.lua"), ("PROJECT", "project.lua"),
                      ("INSERT", "insert.lua"), ("REMOVE", "remove.lua"), ("EXECUTE", "execute.lua"), ("WRITE_MODEL", "../panel/write_model.lua")):
        source = _insert(source, tag, (HERE / path).read_text("utf8"))
    return _actions(source, (HERE / "render.lua").read_text("utf8"))


def assemble_action():
    return assembled_actions()["Read.lua"]


def make_profile(dll, exe, scan_cache=None, qa=False, tracks=7, audio=False):
    folder = Path(tempfile.mkdtemp(prefix="MCP-qa-" if qa else "MCP-lab-", dir=BUILD))
    profile = folder / "Profile"
    action = profile / "Scripts/MarineMCP/Read.lua"
    action.parent.mkdir(parents=True)
    (profile / "UserPlugins").mkdir()
    shutil.copyfile(dll, profile / "UserPlugins/reaper_marine_read.dll")
    for name, body in assembled_actions().items():
        (action.parent / name).write_text(body, "utf8")
    if scan_cache:
        for name in ("reaper-clap-win64.ini", "reaper-vstplugins64.ini", "reaper-vstshells64.ini", "reaper-fxtags.ini",
                     "reaper-jsfx.ini", "reaper-midihw.ini"):
            path = scan_cache / name
            if path.is_file():
                shutil.copyfile(path, profile / name)
    pos = "wnd_x=-5100\nwnd_y=-3300\n" if qa else ""
    if not qa:
        # Only seed new interactive labs, never a user's current REAPER profile.
        themes = profile / "ColorThemes"
        themes.mkdir()
        for suffix in ("", "_Night", "_Blue"):
            name = f"MarinePocketStage{suffix}.ReaperThemeZip"
            shutil.copyfile(ROOT / "themes" / name, themes / name)
        pos += "lastthemefn5=ColorThemes\\MarinePocketStage_Night.ReaperThemeZip\n"
    # The fixture needs ReaEQ and ReaComp only. Avoid launching third-party
    # VST scanners or their authorization dialogs in a fresh lab profile.
    # 49989 is the value written by REAPER 7.86 on first launch here.
    # Without it this host appends the system VST3 paths to vstpath64.
    stock_fx = exe.resolve(strict=True).parent / "Plugins" / "FX"
    # Interactive blank workspaces use WaveOut for playback. Offline QA
    # and render workers keep their original device settings.
    playback = not qa and not tracks
    (profile / "reaper.ini").write_text(
        f"[reaper]\nofflineinact=0\nvstpath64={stock_fx}\nvstfullstate=49989\n"
        "wnd_state=0\n" + pos + "wnd_w=1360\nwnd_h=768\n"
        f"[audioconfig]\nmode={2 if playback else 4}\nwaveout_srate={48000 if playback else 44100}\nwaveout_bps=32\n"
        f"waveout_bs=1024\nwaveout_numblocks=8\nwaveout_nch_in={0 if playback else 2}\nwaveout_nch_out=2\n", "utf8")
    if audio:
        make_audio(folder)
    if tracks == 0:
        (folder / "Media").mkdir()
    (folder / "lab.rpp").write_text(fixture(tracks-7, audio) if tracks else BLANK, "utf8")
    return profile


def install_deck(profile, deck):
    # Pull only the bundled assets and deck extension. Use this worktree for Lua.
    import runpy
    import zipfile
    with zipfile.ZipFile(deck) as z:
        for path in z.namelist():
            rel = path.partition("/Profile/")[2]
            if not rel.startswith("Scripts/MarineVSTAGE/assets/") and rel != "UserPlugins/reaper_marine_deck.dll":
                continue
            dest = (profile / rel).resolve()
            assert dest.is_relative_to(profile)
            if not path.endswith("/"):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(path))
    lua = "Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua"
    panel = runpy.run_path(str(ROOT / "build_panel.py"))["assemble"]()
    (profile / lua).write_bytes(panel.encode("utf8"))


def make_lab(exe, dll, scan_cache=None, fx_sample=None, audio=False, deck=None, empty=False):
    exe = exe.resolve(strict=True)
    if empty and (audio or fx_sample):
        raise ValueError("An empty lab cannot load a fixture")
    profile = make_profile(dll, exe, scan_cache, tracks=0 if empty else 7, audio=audio)
    if deck:
        install_deck(profile, deck)
        shutil.copyfile(ROOT / "src/launcher/Profile/Scripts/__startup.lua", profile / "Scripts/__startup.lua")
        ini = profile / "reaper.ini"
        prefs = ("mixwnd_vis=1\nmixwnd_dock=1\nmixwnd_h=320\ndockersel2=MARINE_VSTAGE_Panel.lua\n"
                 "[REAPERdockpref]\nMARINE_VSTAGE_Panel.lua=0.70138097 2\n")
        ini.write_text(ini.read_text("utf8").replace("[audioconfig]", prefs + "[audioconfig]"), "utf8")
    if fx_sample:
        shutil.copyfile(fx_sample, profile.parent / "lab.rpp")
    if __package__:
        from .setup_client import launch, write_configs
    else:
        from setup_client import launch, write_configs
    write_configs(profile.parent, "marine_lab", launch(profile, sys.executable, HERE / "server.py"))

    def ps_quote(value):
        return "'" + str(value).replace("'", "''") + "'"

    (profile.parent / "start.ps1").write_text(
        f"& {ps_quote(exe)} -newinst -cfgfile "
        '"$PSScriptRoot\\Profile\\reaper.ini" "$PSScriptRoot\\lab.rpp"\n', "utf-8-sig")
    scripts = [("probe.ps1", " --inspect")] if empty else [("probe.ps1", ""), ("review.ps1", " --review")]
    if audio:
        scripts.append(("mix.ps1", " --mix"))
    if fx_sample and audio:
        scripts.append(("listen.ps1", " --listen"))
    elif fx_sample:
        scripts.append(("fx.ps1", " --fx"))
    for script, option in scripts:
        (profile.parent / script).write_text(
            f"& {ps_quote(sys.executable)} {ps_quote(HERE / 'probe.py')} "
            '--profile "$PSScriptRoot\\Profile"' + option + "\n", "utf-8-sig")
    return profile.parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--audio-demo", action="store_true")
    source.add_argument("--empty", action="store_true", help="New blank project with a project-local Media folder")
    parser.add_argument("--deck", type=Path, help="Local standalone Win64 ZIP with Pocket Stage assets")
    parser.add_argument("--scan-cache", type=Path)
    parser.add_argument("--reaper", type=Path, required=True)
    args = parser.parse_args()
    exe = args.reaper.resolve(strict=True)
    print(make_lab(exe, compile_host(), args.scan_cache, audio=args.audio_demo, deck=args.deck, empty=args.empty))
