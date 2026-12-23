"""Package the optional Windows MCP extension and a clean Pocket Stage profile."""
import argparse
from pathlib import Path
import zipfile

from build_panel import ROOT, SCRIPT, assemble
from release_zip import BASE, archive, digest
from src.mcp.build_lab import HERE, assembled_actions, compile_host

BASE_SHA = "3a557c7879fa6b2fe9a46450313e99fa237577c8ab9dc05b3e4a6f7b79f3d719"
PREFIX = "MARINE_MCP_1.0.0_"
MCP = "Profile/Scripts/MarineMCP/"
EXTENSION = "Profile/UserPlugins/reaper_marine_read.dll"


def windows_text(data):
    return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def package(base, out):
    if digest(base.read_bytes()) != BASE_SHA:
        raise ValueError("Expected the published 4.9.2 Windows standalone ZIP")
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

    # The exact signed-off base archive supplies released theme files only.
    with zipfile.ZipFile(base) as z:
        for path in z.namelist():
            key = path.split("/", 1)[1]
            if key not in ("SHA256SUMS.txt", "Guide.html", BASE + SCRIPT):
                files[key] = z.read(path)
    for name in ("Setup_MCP.cmd", "Check_MCP.cmd"):
        files[name] = windows_text(('@echo off\n@"%~dp0Profile\\Scripts\\MarineMCP\\' + name + '"\n').encode("ascii"))
    files["README.txt"] = "MARINE MCP 1.0.0 · Windows x64\r\n首次连接请先阅读 MCP.txt，运行 Setup_MCP.cmd。\r\n\r\n".encode(
        "utf-8-sig") + files["README.txt"].decode("utf-8-sig").encode()
    archive(files, PREFIX + "Standalone_Win64", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path, help="MARINE_4.9.2_Preview_Standalone_Win64.zip")
    parser.add_argument("--out", type=Path, default=ROOT / "build/mcp-release")
    args = parser.parse_args()
    package(args.base, args.out)
