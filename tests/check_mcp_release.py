"""Check both MCP layouts against the current source, with no live profile."""
import argparse
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_zip import VERSION, digest
from build_mcp import FULL, BASE, EXTENSION, HERE, MCP, PREFIX, SCRIPT, assemble, assembled_actions, windows_text


def check(out, kind):
    name = (PREFIX if kind=="AddOn" else VERSION) + kind + "_Win64"
    path = out / (name + ".zip")
    assert path.with_suffix(".sha256").read_text().split() == [digest(path.read_bytes()), path.name]
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert all(k.startswith(name + "/") and ".." not in k.split("/") and "\\" not in k and ":" not in k
                   for k in z.namelist())
        files = {k.split("/", 1)[1]: z.read(k) for k in z.namelist()}
        assert len({k.lower() for k in files}) == len(z.namelist())
    sums = files.pop("SHA256SUMS.txt").decode().splitlines()
    assert sums == [digest(files[k]) + "  " + k for k in sorted(files)]
    assert files[EXTENSION].startswith(b"MZ") and b"MARINE_MCP_AUTO" in files[EXTENSION]
    assert b"Benchmark timer" not in files[EXTENSION]
    assert files[BASE + SCRIPT] == assemble().encode()
    for k, v in assembled_actions().items():
        assert files[MCP + k] == v.encode() and "--@@" not in v
    for k, v in files.items():
        assert not any(s in k.lower() for s in (".venv", "session.txt", "client.json", "client.toml", "binding.lock",
                                                 "qa.", ".log", ".env", "reaper.ini", ".exe", ".bak"))
        if k.startswith(MCP) and k.endswith((".cmd", ".py", ".txt")):
            data = (HERE / Path(k).name).read_bytes()
            assert v == (windows_text(data) if k.endswith(".cmd") else data)
        assert b"MCP-qa-" not in v and b"MCP-lab-" not in v
    if kind == "AddOn":
        names = {"Read.lua", "Render.lua", "server.py", "setup_client.py", "bridge.py", "probe.py",
                 "requirements.txt", "Setup_MCP.cmd", "Check_MCP.cmd"}
        assert set(files) == {EXTENSION, BASE + SCRIPT, "MCP.txt"} | {MCP + n for n in names}
    else:
        assert {"Profile.ini", "Start.cmd", "Setup_MCP.cmd", "Check_MCP.cmd", "Guide.html",
                "Profile/Scripts/__startup.lua", "Profile/UserPlugins/reaper_marine_deck.dll"} <= files.keys()
        assert kind == "Full" and "Studio.cmd" not in files and b"demo" not in files["Start.cmd"].lower()
        assert not any(k.startswith("Demo/") or Path(k).suffix.lower() in
                       {".rpp", ".mid", ".wav", ".mp3", ".reapeaks"} for k in files)
        assert files["AGENTS.md"] == (FULL / "connect.md").read_text("utf8").encode()
        assert files["Setup_MCP.cmd"] == windows_text((FULL / "Setup_MCP.cmd").read_bytes())
        assert files["从这里开始.txt"] == windows_text((FULL / "start.txt").read_text("utf8").encode("utf-8-sig"))
    print(name, len(files), "payloads and checksums verified")
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    addon = check(folder, "AddOn")
    full = check(folder, "Full")
    assert all(full[k] == data for k, data in addon.items())
    assert "Install.lua" not in full
    theme = VERSION + "Theme_Win64"
    with zipfile.ZipFile(folder / (theme + ".zip")) as z:
        for k in z.namelist():
            name = k.split("/", 1)[1]
            if name.startswith("Profile/") or name in {"Guide.html", "Start.cmd", "Profile.ini"}:
                assert full[name] == z.read(k), name
    names = [PREFIX+"AddOn_Win64", VERSION+"Full_Win64", theme, VERSION+"Theme_macOS"]
    assert (folder/"SHA256SUMS.txt").read_text().splitlines() == [
        digest((folder/(k+".zip")).read_bytes())+"  "+k+".zip" for k in sorted(names)]
    for doc in ("build.md", "mcp.md"):
        text = (HERE.parents[1] / "docs" / doc).read_text("utf8")
        for kind in ("AddOn", "Full"):
            assert kind in text, (doc, kind)
