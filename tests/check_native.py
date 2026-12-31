"""Exercise packaged Install.lua on disposable profiles, without launching REAPER."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import hashlib
import json
from lupa.lua54 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
NIGHT = "ColorThemes/MarinePocketStage_Night.ReaperThemeZip"
STARTUP = "Scripts/__startup.lua"
PANEL = "Scripts/MarineVSTAGE/MARINE_VSTAGE_Panel.lua"


def install(folder, profile, osname, answer=6, register=42, play=0, theme=""):
    lua = LuaRuntime(unpack_returned_tuples=True)
    g = lua.globals()
    g.mkdir = lambda path, _: Path(path).mkdir(parents=True, exist_ok=True)
    g.exists = lambda path: Path(path).is_file()
    g.profile = profile.as_posix()
    g.theme = theme
    g.osname, g.answer, g.register, g.play = osname, answer, register, play
    lua.execute("""
        started=false; init=false; first=''; messages={}; pending={}; tick=0
        reaper={
          GetResourcePath=function() return profile end,
          GetOS=function() return osname end,
          GetPlayState=function() return play end,
          GetExtState=function(_,k) if k=='deckRunning' and started then return '1' end if k=='firstSessionKey' then return first end return '' end,
          SetExtState=function(_,key,v,save) if key=='firstSessionKey' then assert(not save);first=v end end, RecursiveCreateDirectory=mkdir, file_exists=exists,
          AddRemoveReaScript=function(_,_,p)
            assert(exists(p))
            if p:match('MARINE_Toggle%.lua$') then return 43 end
            init=true;return register
          end,
          ReverseNamedCommandLookup=function(id) assert(id==43);return "RS2e825edbb413618c46bd0558c524ef427eb99411" end,
          ThemeLayout_GetParameter=function() return 'marineDeckVisible' end,
          ThemeLayout_SetParameter=function(i,v,persist) assert(i==0 and v==2 and not persist);light=v end,
          ThemeLayout_RefreshAll=function() assert(light==2);refreshed=true end,
          Main_OnCommand=function(id) assert(id==42 and init);started=true end,
          GetLastColorThemeFile=function() return theme end,
          OpenColorThemeFile=function(f) assert(exists(f));theme=f end,
          MB=function(s,_,kind) table.insert(messages,s);if kind==3 then return answer end end,
          defer=function(cb) table.insert(pending,cb) end,
          time_precise=function() tick=tick+1;return tick end
        }
    """)
    lua.execute("dofile(...); for _, cb in ipairs(pending) do cb() end", (folder/"Install.lua").as_posix())
    if g.started:
        assert g.refreshed and g.first == "1"
        assert g.theme == (profile / (theme or NIGHT)).as_posix(), g.theme
    return g.started, lua.eval("table.concat(messages,'\\n')")


def snapshot(p):
    return {f.relative_to(p).as_posix(): f.read_bytes() for f in p.rglob("*")
            if f.is_file() and "MARINE_Backups" not in f.parts}


def test(pack, osname):
    with TemporaryDirectory(dir=".") as tmp:
        folder = Path(tmp).resolve().relative_to(Path.cwd())
        with ZipFile(pack) as z:
            assert not z.testzip()
            z.extractall(folder)
        source = folder / pack.stem
        files = snapshot(source/"Profile")
        assert files.pop("reaper-extstate.ini")
        stock = files.pop(STARTUP)
        assert stock.count(b"marinepocketstage_blue.reaperthemezip") == 1
        manifest = json.loads((pack.parent / "BUILD.json").read_bytes())
        stamp = json.loads(files["Scripts/MarineVSTAGE/MARINE_BUILD.json"])
        platform = "Win64" if osname == "Win64" else "macOS"
        version = manifest["packages"]["Theme_" + platform]["versions"]["Pocket Stage"]
        assert stamp == dict(component="Pocket Stage", version=version, platform=platform,
                             source=manifest["source"], revision=manifest["revision"])
        assert f'_{stamp["revision"]}_' in pack.stem
        palettes = [NIGHT.replace("_Night", suffix) for suffix in ("", "_Night", "_Blue")]
        for name in palettes:
            assert files[name] == (ROOT/"themes"/Path(name).name).read_bytes()
        assert PANEL in files and len([k for k in files if "/marine_loop/" in k]) == 24
        assert not any(k.startswith("LangPack/") or k.endswith((".ini", ".exe", "__startup.lua")) for k in files)
        assert any(k.endswith("MarineCanvas.dll") for k in files) == (osname == "Win64")
        assert ("UserPlugins/reaper_marine_deck.dll" in files) == (osname == "Win64")
        assert ("UserPlugins/reaper_marine_canvas.dylib" in files) == (osname != "Win64")
        for wallpaper in ("wings.jpg", "stage.jpg", "sing.jpg", "wink.png", "MidnightStage.png"):
            assert len(files["Scripts/MarineVSTAGE/assets/arrange/"+wallpaper]) > 10000
        manifest = (source/"SHA256SUMS.txt").read_text().splitlines()
        for line in manifest:
            digest, key = line.split("  ", 1)
            assert hashlib.sha256((source/key).read_bytes()).hexdigest() == digest
        p = folder/"daily"
        original = b"\xef\xbb\xbf-- unrelated hook\r\nreturn\r\n"
        before = {STARTUP:original, NIGHT:b"old", "reaper.ini":b"[reaper]\nlangpack=Custom.ReaperLangPack\n",
                  "LangPack/Custom.ReaperLangPack":b"user translation", "reaper-kb.ini":b"user keys",
                  "reaper-menu.ini":b"toolbar", "Scripts/Other.lua":b"untouched"}
        modules = [k for k in files if k.endswith(".dll")]
        for k in modules:
            before[k] = b"previous version"
        for key, data in before.items():
            (p/key).parent.mkdir(parents=True, exist_ok=True)
            (p/key).write_bytes(data)
        for params in (dict(answer=2), dict(play=5), dict(register=0)):
            assert not install(source,p,osname,**params)[0] and snapshot(p)==before
        # Rollback after action registration failure leaves a backup in this second.
        backups = p/"MARINE_Backups"
        assert any(k.read_bytes()==original for k in backups.rglob("__startup.lua"))
        for k in modules:
            assert any((d/k).read_bytes()==before[k] for d in backups.iterdir())
        backups.rename(folder/"saved")
        broken = source/"Profile"/PANEL
        broken.write_bytes(b" " * len(files[PANEL]))
        ok,msg = install(source,p,osname)
        assert not ok and PANEL in msg and snapshot(p)==before
        broken.write_bytes(files[PANEL])
        ok,msg = install(source,p,osname)
        assert ok,msg
        merged = (p/STARTUP).read_bytes()
        assert merged.startswith(original[:3]) and merged.endswith(original[3:])
        assert merged.count(b"-- BEGIN MARINE POCKET STAGE")==1
        assert snapshot(p)=={**before,**files,STARTUP:merged}
        for k in modules:
            assert any((d/k).read_bytes()==before[k] for d in backups.iterdir())
        assert install(source,p,osname)[0] and (p/STARTUP).read_bytes()==merged
        # An unmarked, stock pre-5.3 startup must be replaced, not run twice.
        legacy = stock.replace(b' and theme~="marinepocketstage_blue.reaperthemezip"\n        and', b' and')
        assert legacy != stock
        upgraded = folder/"upgrade"
        (upgraded/"Scripts").mkdir(parents=True)
        (upgraded/STARTUP).write_bytes(b"\xef\xbb\xbf" + legacy.replace(b"\n", b"\r\n"))
        for active in palettes:
            assert install(source, upgraded, osname, theme=active)[0]
            assert (upgraded/STARTUP).read_bytes() == b"\xef\xbb\xbf" + stock
        clean=folder/"manual"
        assert install(source,clean,osname,answer=7)[0] and snapshot(clean)==files
        print("PASS",osname, len(files), "installed files, consent, preflight, backup, rollback and reinstall")


if __name__ == "__main__":
    from check_distribution import checked_archives
    paths = checked_archives(ROOT / "build")
    test(paths["Theme_Win64"], "Win64")
    if "Theme_macOS" in paths:
        for osname in ("macOS-arm64", "OSX64"):
            test(paths["Theme_macOS"], osname)
