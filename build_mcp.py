"""Build the extension once and overlay it on the same verified Windows profile."""

from build_panel import ROOT, SCRIPT, assemble
from release_zip import BASE, VERSION, archive
from src.mcp.build_lab import HERE, assembled_actions, compile_host

PREFIX = "MARINE_MCP_1.1.0_"
FULL = ROOT / "src/mcp/full"
MCP = "Profile/Scripts/MarineMCP/"
EXTENSION = "Profile/UserPlugins/reaper_marine_read.dll"


def windows_text(data):
    return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def package(theme, out):
    files = {BASE + SCRIPT: assemble().encode(), EXTENSION: compile_host().read_bytes()}
    for name, lua in assembled_actions().items():
        assert "--@@" not in lua
        files[MCP + name] = lua.encode()
    for name in ("server.py", "bridge.py", "probe.py", "setup_client.py", "requirements.txt",
                 "Setup_MCP.cmd", "Check_MCP.cmd"):
        data = (HERE / name).read_bytes()
        files[MCP + name] = windows_text(data) if name.endswith(".cmd") else data
    files["MCP.txt"] = windows_text((ROOT / "docs/mcp.md").read_text("utf8").encode("utf-8-sig"))
    archive(files, PREFIX + "AddOn_Win64", out, include_guide=False)

    if files[BASE + SCRIPT] != theme[BASE + SCRIPT]:
        raise ValueError("MCP and theme panels differ")
    # Full has one entry point, always launching the isolated profile.
    files.update({k: v for k, v in theme.items() if k not in {"Install.lua", "README.txt"}})
    files["Setup_MCP.cmd"] = windows_text((FULL/"Setup_MCP.cmd").read_bytes())
    files["Check_MCP.cmd"] = windows_text(b'@echo off\n@"%~dp0Profile\\Scripts\\MarineMCP\\Check_MCP.cmd"\n')
    files["AGENTS.md"] = (FULL/"connect.md").read_bytes()
    intro = windows_text((FULL/"start.txt").read_text("utf8").encode("utf-8-sig"))
    files["从这里开始.txt"] = intro
    files["README.txt"] = intro
    archive(files, VERSION+"Full_Win64", out, include_guide=False)
