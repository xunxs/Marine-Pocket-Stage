"""Fresh, isolated installation and real stdio handshakes. Setup may install wheels."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import tomllib

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from check_mcp import host, compile_host, ROOT


def command(folder, args):
    return subprocess.run(args, cwd=folder, env=dict(os.environ, MARINE_BATCH="1", PYTHONUTF8="1"),
                          capture_output=True, text=True, encoding="utf8", errors="replace", timeout=120,
                          creationflags=subprocess.CREATE_NO_WINDOW)


async def check(entry, expected=None):
    async with stdio_client(StdioServerParameters(**entry)) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name for t in (await client.list_tools()).tools}
        res = await client.call_tool("marine_project_get", {})
        info = res.structuredContent
        if expected:
            assert res.isError and info["error"] == expected and info["next_step"]
            return
        assert not res.isError and info["read_only"] and not info["writes"] and info["track_count"] == 0
        assert "marine_changes_apply" not in tools and "features" not in info
        details = (await client.call_tool("marine_project_get", {"full": True})).structuredContent
        assert "midi.cc" in details["features"] and info["project_ref"] == details["project_ref"]
        return info["project_ref"]


def exercise(profile, qa, proc):
    assert profile.parent.name.startswith("MCP-qa-")
    folder = profile / "Scripts/MarineMCP"
    for filename in ("server.py", "bridge.py", "setup_client.py", "probe.py", "requirements.txt",
                     "Setup_MCP.cmd", "Check_MCP.cmd"):
        shutil.copyfile(ROOT / "src/mcp" / filename, folder / filename)
    root = profile.parent
    shutil.copyfile(ROOT / "src/mcp/full/Setup_MCP.cmd", root / "Setup_MCP.cmd")
    result = command(root, ["cmd.exe", "/d", "/c", "Setup_MCP.cmd"])
    assert result.returncode == 0, result.stdout[-450:] + result.stderr[-450:]
    cfg = json.loads((folder / "client.json").read_text("utf8"))["mcpServers"]["marine"]
    toml = tomllib.loads((folder / "client.toml").read_text("utf8"))["mcp_servers"]["marine"]
    assert cfg == toml
    for name in ("client.json", "client.toml"):
        assert (root / name).read_bytes() == (folder / name).read_bytes()
    asyncio.run(check(cfg, "NOT_BOUND"))
    qa("bind")
    ref = asyncio.run(check(cfg))
    assert ref == asyncio.run(check(toml))
    assert ref == asyncio.run(check(dict(command=cfg["command"], args=cfg["args"][:-2])))
    result = command(folder, ["cmd.exe", "/d", "/c", "Check_MCP.cmd"])
    assert result.returncode == 0 and ref in result.stdout, result.stderr[-400:]
    snippet = """import asyncio, probe
async def main():
    async with probe.connect() as client:
        reply = await client.call_tool('marine_project_get', {})
        print(reply.structuredContent['project_ref'])
asyncio.run(main())"""
    result = command(folder, [cfg["command"], "-E", "-s", "-X", "utf8", "-c", snippet])
    assert result.returncode == 0 and ref in result.stdout, result.stderr[-400:]
    (folder / "client.json").write_text('{"mcpServers":{}}', "utf8")
    result = command(folder, ["cmd.exe", "/d", "/c", "Check_MCP.cmd"])
    assert result.returncode and "stale client.json" in result.stderr
    print("Clean setup, OFF hint, READ, JSON, TOML, inferred profile, SDK, stale settings OK")
    qa("bind")
    qa("exit")
    assert proc.wait(timeout=10) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reaper", type=Path, required=True)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--scan-cache", type=Path)
    args = parser.parse_args()
    with host(args.reaper, args.dll or compile_host(), args.scan_cache, size=0) as values:
        exercise(*values)
