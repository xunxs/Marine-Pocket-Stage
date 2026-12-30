"""One pair of local product versions. Check by default. --sync updates only the live labels."""
import argparse
import ast
from pathlib import Path
import re

STAGE_VERSION = "5.2.0-preview.13"
MCP_VERSION = "1.3.0-preview.12"
ROOT = Path(__file__).resolve().parent


# The panel fits six glyphs. Keep both titles and the width measurement in step.
def badge(version):
    base, _, preview = version.partition("-preview.")
    if preview and base.endswith(".0"):
        base = base[:-2]
    return "V" + base + ("P" + preview if preview else "")


# Only explicitly marked locations are updated. Historical examples remain literal.
# Each entry names a file, text immediately before / after a version, and its count.
STAGE = (
    ("README.md", "**Pocket Stage ", " · MARINE MCP", 1),
    ("src/mcp/full/start.txt", "主题 ", "    +", 1),
    ("src/native/Install.lua", "-- MARINE ", " • install", 1),
    ("src/native/Install.lua", '"MARINE // POCKET STAGE ', '"', 1),
    ("src/panel/panel_src.lua", "Deck for REAPER (v", ")", 1),
    ("docs/guide.md", "# MARINE // POCKET STAGE ", "\n", 1),
    ("docs/windows.md", "MARINE // POCKET STAGE ", "     MIDNIGHT", 1),
    ("docs/native.md", "# MARINE ", " · 安装", 1),
)
SERVICE = (
    ("README.md", " · MARINE MCP ", "**　｜", 1),
    ("src/mcp/full/start.txt", "    MARINE MCP ", "    ·", 1),
    ("src/mcp/server.py", 'Server("marine", version="', '"', 1),
    ("docs/mcp.md", "# MARINE MCP ", " · Windows", 1),
    ("docs/mcp-primitives.md", "# MARINE MCP ", " · 操作", 1),
    ("docs/guide.md", "**Windows 可选扩展 MARINE MCP ", "**", 1),
)
BADGE = (
    ("src/panel/global_search.lua", 'px_w("', '",1)', 1),
    ("src/panel/panel_src.lua", 'px("', '", ', 2),
)
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"{NUMBER}\.{NUMBER}\.{NUMBER}(?:-preview\.[1-9][0-9]*)?"


def changes(root):
    """Collect and validate every edit before writing any file."""
    before, after = {}, {}
    for version, labels in ((STAGE_VERSION, STAGE), (MCP_VERSION, SERVICE),
                            (badge(STAGE_VERSION), BADGE)):
        token = r"V[0-9]+\.[0-9]+(?:\.[0-9]+)?(?:P[1-9][0-9]*)?" if labels is BADGE else VERSION
        if not re.fullmatch(token, version):
            raise ValueError(f"Invalid product version {version!r}")
        for name, left, right, count in labels:
            path = root / name
            if path not in before:
                if path.resolve(strict=True) != path:
                    raise ValueError(f"Expected a source file in this checkout: {name}")
                before[path] = after[path] = path.read_bytes().decode("utf-8")
            pattern = re.escape(left) + token + re.escape(right)
            after[path], hits = re.subn(pattern, lambda _: left + version + right, after[path])
            if hits != count:
                raise ValueError(f"Expected {count} version field(s) in {name}, found {hits}")
    # A commented-out example must never stand in for the actual initialization.
    server = root / "src/mcp/server.py"
    calls = [n for n in ast.walk(ast.parse(after[server])) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "Server"]
    if len(calls) != 1 or not any(k.arg == "version" and isinstance(k.value, ast.Constant)
                                  and k.value.value == MCP_VERSION for k in calls[0].keywords):
        raise ValueError("Check the actual Server version in src/mcp/server.py")
    return {p: text for p, text in after.items() if before[p] != text}


def check(root=ROOT):
    drift = changes(root)
    if drift:
        raise ValueError("Run release_versions.py --sync and inspect the diff: " +
                         ", ".join(p.relative_to(root).as_posix() for p in drift))
    for file in ("README.md", "docs/mcp.md", "docs/guide.md", "docs/native.md", "docs/upgrade.md"):
        text = (root / file).read_text(encoding="utf-8")
        for url in re.findall(r"/(?:releases/download|raw/refs/heads)/[^)\s]+", text):
            if "-preview." in STAGE_VERSION or not url.startswith("/releases/download/v" + STAGE_VERSION + "/"):
                raise ValueError(f"Download points to a different release in {file}: {url}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true", help="Align source labels with the two constants")
    if parser.parse_args().sync:
        edits = changes(ROOT)
        for path in edits:
            if path.stat().st_nlink != 1:
                raise ValueError(f"Refusing to edit multiple hard links: {path}")
        for path, text in edits.items():
            path.write_bytes(text.encode("utf-8"))
            print("Updated", path.relative_to(ROOT))
    check()
    print("Pocket Stage", STAGE_VERSION, badge(STAGE_VERSION), "MARINE MCP", MCP_VERSION)
