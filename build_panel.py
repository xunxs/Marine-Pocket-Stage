"""Assemble the Lua inserts into the REAPER action used in the release."""
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src" / "panel"
DST = ROOT / "build" / "Scripts" / "MarineVSTAGE"
SCRIPT = "MARINE_VSTAGE_Panel.lua"


def assemble():
    src = (SRC / "panel_src.lua").read_text(encoding="utf-8")
    for tag, file in (
        ("TABLES", "tables_snippet.lua"),
        ("WORKFLOW", "workflow.lua"),
        ("NAVIGATOR", "navigator.lua"),
        ("SEARCH", "search_field.lua"),
        ("SAMPLE_METADATA", "sample_metadata.lua"),
        ("SAMPLE_SYNC", "sample_sync.lua"),
        ("SAMPLE_INDEX", "sample_index.lua"),
        ("SAMPLE_FILTER", "sample_filter.lua"),
        ("LIBRARY", "library.lua"),
        ("TRANSFER", "transfer.lua"),
        ("SAMPLES", "samples.lua"),
        ("COMPARE", "compare.lua"),
        ("PROJECT_MEDIA", "project_media.lua"),
        ("SCOPE", "scope.lua"),
        ("WHEEL", "wheel.lua"),
        ("PAGES", "pages.lua"),
        ("REGISTRY", "page_registry.lua"),
        ("STRIP", "sample_strip.lua"),
        ("FOCUS", "sample_focus.lua"),
        ("RACK", "rack.lua"),
        ("FX_GROUPS", "fx_groups.lua"),
        ("TRACK_ACTIVITY", "track_activity.lua"),
        ("GLOBAL_SEARCH", "global_search.lua"),
        ("TEMPO", "tempo.lua"),
    ):
        slot = "--@@" + tag + "@@"
        if src.count(slot) != 1:
            raise ValueError(f"Expected one insertion point for {tag}")
        body = (SRC / file).read_text(encoding="utf-8").rstrip()
        if tag in ("SAMPLE_METADATA", "SAMPLE_SYNC", "SAMPLE_INDEX"):
            # Keep the standalone parser, tempo model and index modules off the
            # main chunk's local limit and out of _G; browser modules use
            # work.sampleMetadata, work.sampleSync and work.sampleIndex.
            name={"SAMPLE_METADATA": "sampleMetadata", "SAMPLE_SYNC": "sampleSync",
                  "SAMPLE_INDEX": "sampleIndex"}[tag]
            body = "work." + name + " = (function()\n" + body + "\nend)()"
        src = src.replace(slot, body)
    rack = SRC / "fx_rack"
    parts = []
    for file in ("engine.lua", "controls.lua", "links.lua", "design.lua", "presets.lua", "view.lua"):
        code = (rack / file).read_text(encoding="utf-8").rstrip()
        parts.append(f"-- fx_rack/{file}\n;(function()\n{code}\nend)()")
    src = src.replace("--@@FX_RACK@@", "\n".join(parts))
    # Give each page its own Lua local scope. Only ship the assembled action.
    anchor = "--@@PAGE_MODULES@@"
    if src.count(anchor) != 1:
        raise ValueError("Expected one insertion point for page modules")
    modules = []
    for path in sorted((SRC / "pages").glob("*.lua")):
        code = path.read_text(encoding="utf-8").rstrip()
        modules.append(f"-- pages/{path.name}\n;(function()\n{code}\nend)()")
    if not modules:
        raise ValueError(f"No Lua pages found in {SRC / 'pages'}")
    src = src.replace(anchor, "\n".join(modules))
    if "--@@" in src:
        raise ValueError("Unresolved insertion point")
    return src


def build():
    src = assemble()
    DST.mkdir(parents=True, exist_ok=True)
    data = src.encode("utf-8")
    (DST / SCRIPT).write_bytes(data)
    print(sha256(data).hexdigest(), SCRIPT)
    return src


if __name__ == "__main__":
    build()
