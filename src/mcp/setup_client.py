"""Prepare a local stdio client in the installed REAPER resource directory."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import venv

HERE = Path(__file__).resolve().parent
PROFILE = HERE.parents[1]
PYTHON = HERE / ".venv/Scripts/python.exe"
# The release, clean setup and isolated connection test use the same install set.
CLIENT_FILES = (
    "server.py", "bridge.py", "marine_schema.py", "marine_preview.py", "marine_errors.py", "marine_waveform.py", "marine_recheck.py", "marine_point.py", "marine_collab.py", "marine_phrase.py", "marine_areas.py",
    "probe.py", "setup_client.py", "requirements.txt", "Setup_MCP.cmd", "Check_MCP.cmd",
)


def launch(profile, python, server, *, on_demand=True):
    args = ["-E", "-s", "-X", "utf8", str(server)]
    if on_demand:
        args.append("--on-demand")
    return {"command": str(python), "args": [*args, "--profile", str(profile)]}


def write_configs(folder, name, entry):
    # Fragments only. Never locate or modify any agent's own settings.
    data = json.dumps({"mcpServers": {name: entry}}, indent=2, ensure_ascii=False)
    (folder / "client.json").write_text(data + "\n", encoding="utf8")
    lines = [f"[mcp_servers.{name}]"] + [
        f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in entry.items()]
    (folder / "client.toml").write_text("\n".join(lines) + "\n", encoding="utf8")


def main():
    if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.version_info[:2] < (3, 11):
        sys.exit("Install 64-bit Python (tested with 3.12) and retry.")
    if (HERE.name != "MarineMCP" or HERE.parent.name != "Scripts"
            or not (PROFILE / "UserPlugins/reaper_marine_read.dll").is_file()
            or not all((HERE / name).is_file() for name in (*CLIENT_FILES, "Read.lua", "Render.lua"))):
        sys.exit("Install the complete MarineMCP folder and DLL in the same REAPER profile first.")
    if len(sys.argv) != 1:
        sys.exit("Run Setup_MCP.cmd without arguments.")
    if not PYTHON.is_file():
        venv.create(HERE / ".venv", with_pip=True)
    subprocess.run([PYTHON, "-I", "-m", "pip", "install", "--disable-pip-version-check",
                    "--only-binary=:all:", "-r", HERE / "requirements.txt"], check=True)
    subprocess.run([PYTHON, "-I", "-m", "pip", "check"], check=True)
    entry = launch(PROFILE, PYTHON, HERE / "server.py")
    subprocess.run([PYTHON, *entry["args"], "--help"], check=True, stdout=subprocess.DEVNULL)
    write_configs(HERE, "marine", entry)
    print(f"\nReady. Use the marine entry from client.json or client.toml in {HERE}")
    print("No client settings were changed. Select READ or ASK in REAPER before connecting.")


if __name__ == "__main__":
    main()
