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


def main():
    if sys.platform != "win32" or struct.calcsize("P") != 8 or sys.version_info[:2] < (3, 11):
        sys.exit("Install 64-bit Python (tested with 3.12) and retry.")
    if HERE.name != "MarineMCP" or HERE.parent.name != "Scripts" or not all(p.is_file() for p in (
        PROFILE / "UserPlugins/reaper_marine_read.dll", HERE / "Read.lua", HERE / "Render.lua",
        HERE / "server.py", HERE / "bridge.py", HERE / "requirements.txt"
    )):
        sys.exit("Install the complete MarineMCP folder and DLL in the same REAPER profile first.")
    if len(sys.argv) != 1:
        sys.exit("Run Setup_MCP.cmd without arguments.")
    if not PYTHON.is_file():
        venv.create(HERE / ".venv", with_pip=True)
    subprocess.run([PYTHON, "-I", "-m", "pip", "install", "--disable-pip-version-check",
                    "--only-binary=:all:", "-r", HERE / "requirements.txt"], check=True)
    subprocess.run([PYTHON, "-I", "-m", "pip", "check"], check=True)
    args = ["-E", "-s", "-X", "utf8", str(HERE / "server.py"), "--profile", str(PROFILE)]
    subprocess.run([PYTHON, *args, "--help"], check=True, stdout=subprocess.DEVNULL)
    config = {"mcpServers": {"marine": {"command": str(PYTHON), "args": args}}}
    filename = HERE / "client.json"
    filename.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(f"\nReady. Merge the marine entry into your MCP client.\n{filename}")
    print("No client settings were changed. Select READ or ASK in REAPER before connecting.")


if __name__ == "__main__":
    main()
