"""Assemble the Lua inserts into the REAPER action used in the release."""
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src" / "panel"
DST = ROOT / "build" / "Scripts" / "MarineVSTAGE"
SCRIPT = "MARINE_VSTAGE_Panel.lua"


def build():
    src = (SRC / "panel_src.lua").read_text(encoding="utf-8")
    for tag, file in (
        ("TABLES", "tables_snippet.lua"),
        ("WORKFLOW", "workflow.lua"),
        ("NAVIGATOR", "navigator.lua"),
        ("LIBRARY", "library.lua"),
        ("TRANSFER", "transfer.lua"),
        ("SAMPLES", "samples.lua"),
        ("PAGES", "pages.lua"),
        ("FOCUS", "sample_focus.lua"),
        ("TEMPO", "tempo.lua"),
    ):
        slot = "--@@" + tag + "@@"
        if src.count(slot) != 1:
            raise ValueError(f"Expected one insertion point for {tag}")
        src = src.replace(slot, (SRC / file).read_text(encoding="utf-8").rstrip())
    if "--@@" in src:
        raise ValueError("Unresolved insertion point")
    DST.mkdir(parents=True, exist_ok=True)
    data = src.encode("utf-8")
    (DST / SCRIPT).write_bytes(data)
    print(sha256(data).hexdigest(), SCRIPT)
    return src


if __name__ == "__main__":
    build()
