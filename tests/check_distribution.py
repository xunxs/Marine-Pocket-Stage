"""Check the release archives without starting REAPER or reading user preferences."""
import argparse
from pathlib import Path, PurePosixPath
from struct import pack
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from release_zip import BASE, DECK_API, MAC_CANVAS, SCRIPT, VERSION, WIN_DECK, archive, compare, mac_canvas, read_package, windows_modules
from build_panel import DST
from build_guide import guide_html
from build_release import verify


def checked_archives(default=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, nargs="?" if default else None, default=default)
    parser.add_argument("--platform", choices=("Win64",), help="Explicit Windows-only check")
    args = parser.parse_args()
    return verify(args.folder, args.platform)


def universal(slices):
    header = bytes.fromhex("cafebabe00000002")
    payload = b""
    for cpu, data in zip((0x01000007, 0x0100000c), slices):
        part = data + b"API_MarineCanvas_Drop"
        header += pack(">5I", cpu, 0, 48 + len(payload), len(part), 0)
        payload += part
    return header + payload


def check_guards():
    with TemporaryDirectory() as folder:
        out = Path(folder)
        for key, data in (
            ("Profile/LangPack/custom.txt", b"sample"),
            ("Main/Test.ReaperLangPack", b"sample"),
            ("Demo/Test.txt", b"sample"),
            ("project.rpp", b"sample"),
            ("draft.wav", b"sample"),
            ("client.json", b"credentials"),
            ("Profile.ini", b"[reaper]\r\n LangPack =test\r\n"),
            ("REAPER/reaper-kb.ini", b"KEY"),
            ("Profile/user.ReaperKeyMap", b"KEY"),
        ):
            try:
                archive({key: data}, "blocked", out)
            except ValueError as error:
                assert key in str(error)
            else:
                raise AssertionError(key)
        assert not list(out.iterdir())

        # Pre-sync builds and the earlier double-rate ABI must never ship.
        canvas = out / "src/canvas"
        canvas.mkdir(parents=True)
        (out / "build").mkdir()
        current = b"".join(DECK_API)
        dylib = out / "build/reaper_marine_canvas.dylib"
        with patch("release_zip.ROOT", out):
            dylib.write_bytes(universal([current, current]))
            assert mac_canvas() == dylib.read_bytes()
            for stale in (current.replace(b"AuditionEx", b"Old"), current.replace(b"rateX100000", b"rate"),
                          current.replace(b"ScopeView", b"OldScope")):
                (canvas / "reaper_marine_deck.dll").write_bytes(b"MZ MARINEPOCKETSTAGE API_MarineDeck_Wheel\0" + stale)
                for load, slices in ((windows_modules, None), (mac_canvas, [stale, current]), (mac_canvas, [current, stale])):
                    if slices:
                        dylib.write_bytes(universal(slices))
                    try:
                        load()
                    except ValueError as error:
                        assert "synchronized audition" in str(error)
                    else:
                        raise AssertionError("accepted stale Pocket Stage API")


def check_files(paths):
    # The same exact originals must reach all entries, including AddOn.
    for key, path in paths.items():
        files = read_package(path)
        for notice in ("LICENSE", "NOTICE.md"):
            data = (ROOT / notice).read_bytes()
            assert data and files[notice] == data
            for reason in ("missing", "changed"):
                altered = files.copy()
                if reason == "missing":
                    del altered[notice]
                else:
                    altered[notice] += b"x"
                try:
                    compare(key, files, altered)
                except ValueError as error:
                    assert reason + " " + notice in str(error)
                else:
                    raise AssertionError((key, reason, notice))
        if key in ("Theme_Win64", "Full_Win64"):
            assert files["Source/preview_source_api.h"] == (ROOT / "src/canvas/preview_source_api.h").read_bytes()
        print("PASS", key, "notice contents, missing and replaced files")
    guide = guide_html()
    assert b'src="data:image/png;base64,' in guide and b'<!--guide-->' not in guide
    for platform in (("Win64", "macOS") if "Theme_macOS" in paths else ("Win64",)):
        path = paths["Theme_" + platform]
        assert path.name.startswith(VERSION) and path.name.endswith(f"_Theme_{platform}.zip")
        with ZipFile(path) as z:
            assert z.read(path.stem + "/Guide.html") == guide
            assert path.stem + "/Install.lua" in z.namelist()
            assert not any("/Demo/" in k or "MarineMCP/" in k or "reaper_marine_read" in k for k in z.namelist())
            launcher = "Start.cmd" if platform == "Win64" else "Start.command"
            assert b"demo" not in z.read(path.stem+"/"+launcher).lower()
            for filename in ("Guide.txt", "使用说明.txt"):
                member = path.stem + "/" + filename
                if member in z.namelist():
                    assert b"](images/" not in z.read(member)
            for name in z.namelist():
                p = PurePosixPath(name.lower())
                assert "langpack" not in p.parts and p.name != "reaper-kb.ini", name
                assert p.suffix not in (".reaperlangpack", ".reaperkeymap"), name
                if p.suffix == ".ini":
                    assert b"langpack" not in z.read(name).lower(), name
            profile = z.read(path.stem + "/Profile.ini")
            assert b"MarinePocketStage_Night" in profile
            assert b"dockermode14=1" in profile.splitlines()
            assert b"dockheight_l=520" in profile.splitlines()
            base = path.stem + "/Profile/"
            deck = base + BASE.removeprefix("Profile/") + SCRIPT
            assert z.read(deck) == (DST / SCRIPT).read_bytes()
            if platform == "macOS":
                assert z.read(base + MAC_CANVAS) == mac_canvas()
            else:
                assert z.read(base + WIN_DECK) == (ROOT / "src/canvas/reaper_marine_deck.dll").read_bytes()
            for theme in ("MarinePocketStage", "MarinePocketStage_Night", "MarinePocketStage_Blue"):
                filename = theme + ".ReaperThemeZip"
                assert z.read(base + "ColorThemes/" + filename) == (ROOT / "themes" / filename).read_bytes()
            for image in ("midnight.png", "midnight_full.png", "blue.png", "blue_full.png"):
                assert z.read(base + "Scripts/MarineVSTAGE/assets/ui/" + image) == (ROOT / "themes" / image).read_bytes()
            if platform == "Win64":
                dll = base + "Scripts/MarineVSTAGE/assets/arrange/MarineCanvas.dll"
                assert z.read(dll) == (ROOT / "src/canvas/MarineCanvas.dll").read_bytes()
                for name in ("arrange_canvas.cpp", "ruler_sky.h", "drop_overlay.h", "piano_cursor.h", "deck_preview.h",
                             "deck_compare.h", "preview_guard.h", "preview_source_api.h",
                             "deck_scope.h", "scope_surface.h", "scope_screen.h", "scope_signal.h", "scope_analysis.h", "scope_font.h",
                             "deck_wheel.h", "wheel_motion.h"):
                    assert z.read(path.stem + "/Source/" + name) == (ROOT / "src/canvas" / name).read_bytes()
        print("PASS", path.name)

if __name__ == "__main__":
    check_guards()
    check_files(checked_archives(ROOT / "build"))
