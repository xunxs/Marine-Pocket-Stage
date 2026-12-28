"""Check the standalone sample_metadata.lua parser without REAPER or audio files.

Run: python tests/check_sample_metadata.py
"""
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from lupa.lua54 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "panel" / "sample_metadata.lua"
CODE = SOURCE.read_text(encoding="utf-8")


def plain(value):
    """Convert a Lua table (or nested result) into plain Python data."""
    if not hasattr(value, "items") or isinstance(value, dict):
        return value
    items = {k: plain(v) for k, v in value.items()}
    if items and all(isinstance(k, int) for k in items):
        keys = sorted(items)
        if keys == list(range(1, len(keys) + 1)):
            return [items[k] for k in keys]
    return items


def load_runtime():
    lua = LuaRuntime(unpack_returned_tuples=True)
    loader = lua.eval(
        "function(code) local f, e = load(code, '@sample_metadata.lua'); assert(f, e); return f() end")
    return lua, loader(CODE)


lua, module = load_runtime()
# The parser must load with no REAPER, gfx or panel globals available.
assert lua.globals().reaper is None and lua.globals().gfx is None and lua.globals().work is None
raw_parse = module.parse


def parse(name, dirs=None):
    arg = lua.table_from(dirs) if isinstance(dirs, list) else dirs
    r = plain(raw_parse(name, arg))
    for field in ("bpm", "key", "bars", "keyRoot", "keyMode", "kind"):
        r.setdefault(field, None)
    for field in ("source", "confidence", "conflicts"):
        r.setdefault(field, {})
    r.setdefault("candidates", {})
    for field in ("bpm", "key", "bars"):
        r["candidates"].setdefault(field, {})
    return r


def assert_unknown(r, label):
    for field in ("bpm", "key", "bars", "keyRoot", "keyMode"):
        assert r[field] is None, (label, field, r[field])
    assert not r["source"] and not r["confidence"], (label, r["source"], r["confidence"])
    assert not r["conflicts"], (label, r["conflicts"])


def values(candidates):
    return [(c["value"], c["source"], c["kind"], c["confidence"]) for c in candidates]


# 1. Full filename tags preserve spelling and report source / confidence.
r = parse("Vox_128BPM_F#m_2bars.wav")
assert (r["bpm"], r["key"], r["bars"]) == (128, "F#m", 2), r
assert (r["keyRoot"], r["keyMode"]) == ("F#", "minor"), r
assert r["source"] == {"bpm": "filename", "key": "filename", "bars": "filename"}, r
assert r["confidence"] == {"bpm": "high", "key": "high", "bars": "high"}, r
assert not r["conflicts"]
assert values(r["candidates"]["bpm"]) == [(128, "filename", "explicit", "high")]
assert values(r["candidates"]["key"]) == [("F#m", "filename", "explicit", "high")]
assert values(r["candidates"]["bars"]) == [(2, "filename", "explicit", "high")]

# 2. Explicit BPM formats, including decimals and unit-first forms.
for name, expected in (
    ("140 bpm.wav", 140),
    ("140 bpm", 140),
    ("140_bpm.WAV", 140),
    ("140BPM.wav", 140),
    ("BPM140.wav", 140),
    ("bpm_140.wav", 140),
    ("[140 bpm].wav", 140),
    ("Loop (128.5 BPM).wav", 128.5),
    ("128.5BPM.wav", 128.5),
    ("BPM=140.wav", 140),
):
    r = parse(name)
    assert r["bpm"] == expected, (name, r)
    assert r["source"]["bpm"] == "filename" and r["confidence"]["bpm"] == "high", (name, r)
    assert r["key"] is None and r["bars"] is None, (name, r)

# 3. Keys keep original sharps, flats and mode spelling.
for name, key, root, mode in (
    ("Db minor.wav", "Db minor", "Db", "minor"),
    ("Db_minor.wav", "Db minor", "Db", "minor"),
    ("Dbminor.wav", "Dbminor", "Db", "minor"),
    ("db minor.wav", "db minor", "Db", "minor"),
    ("C# minor.wav", "C# minor", "C#", "minor"),
    ("C#m.wav", "C#m", "C#", "minor"),
    ("Ebm.wav", "Ebm", "Eb", "minor"),
    ("F#m.wav", "F#m", "F#", "minor"),
    ("f#m.wav", "f#m", "F#", "minor"),
    ("Bb major.wav", "Bb major", "Bb", "major"),
    ("Bbmaj.wav", "Bbmaj", "Bb", "major"),
    ("Ab minor.wav", "Ab minor", "Ab", "minor"),
    ("D minor.wav", "D minor", "D", "minor"),
    ("G major.wav", "G major", "G", "major"),
    ("F#小调.wav", "F#小调", "F#", "minor"),
    ("D大调.wav", "D大调", "D", "major"),
):
    r = parse(name)
    assert (r["key"], r["keyRoot"], r["keyMode"]) == (key, root, mode), (name, r)
    assert r["source"]["key"] == "filename" and r["confidence"]["key"] == "high", (name, r)
    assert r["bpm"] is None and r["bars"] is None, (name, r)

# Same key spelled twice is not a conflict; different roots or modes are.
r = parse("F#m_F# minor.wav")
assert r["key"] == "F#m" and not r["conflicts"], r
r = parse("F#m_Gbm.wav")
assert r["key"] is None and r["conflicts"] == {"key": ["F#m", "Gbm"]}, r
assert r["candidates"]["key"][0]["canonical"] == "F#minor"

# 4. Ordinary words and uppercase abbreviations are not keys.
for name in ("FM_Synth_128BPM.wav", "AM_Radio.wav", "I_am_Vocal.wav", "Drum_Loop.wav",
             "Pad_in_C.wav", "808_Kick.wav", "Kick_125.wav", "Vox_128BPM.wav"):
    r = parse(name)
    assert r["key"] is None, (name, r)
    assert r["bars"] is None, (name, r)

# 5. 808 is never BPM; an explicit but implausible value is only a low candidate.
for name in ("808.wav", "808_Kick.wav"):
    r = parse(name)
    assert_unknown(r, name)
    assert not r["candidates"]["bpm"], (name, r["candidates"])
r = parse("808_Kick_140BPM.wav")
assert r["bpm"] == 140 and r["source"]["bpm"] == "filename", r
assert values(r["candidates"]["bpm"]) == [(140, "filename", "explicit", "high")], r
r = parse("808BPM.wav")
assert_unknown(r, "808BPM.wav")
c = r["candidates"]["bpm"]
assert len(c) == 1 and c[0]["value"] == 808 and c[0]["confidence"] == "low", r

# 6. Bare numbers are candidates only; explicit tags outrank them.
r = parse("Kick_125.wav")
assert_unknown(r, "Kick_125.wav")
assert values(r["candidates"]["bpm"]) == [(125, "filename", "bare", "low")], r
r = parse("Kick_125_140.wav")
assert r["bpm"] is None and not r["source"] and not r["conflicts"], r
assert values(r["candidates"]["bpm"]) == [(125, "filename", "bare", "low"),
                                          (140, "filename", "bare", "low")], r
r = parse("Kick_125_140BPM.wav")
assert r["bpm"] == 140 and r["source"]["bpm"] == "filename" and r["confidence"]["bpm"] == "high", r
assert values(r["candidates"]["bpm"]) == [(125, "filename", "bare", "low"),
                                          (140, "filename", "explicit", "high")], r

# 7. Track numbers, dates and zero-padded indices never become tags.
for name in ("01_Kick.wav", "Kick_07.wav", "Kick_001.wav", "Track_2024_01_02.wav",
             "07_Loop.wav", "编号_03_人声.wav"):
    r = parse(name)
    assert r["bpm"] is None and not r["candidates"]["bpm"] and r["bars"] is None, (name, r)
r = parse("Kick_125_02.wav")
assert r["bpm"] is None and values(r["candidates"]["bpm"]) == [(125, "filename", "bare", "low")], r
r = parse("编号_12_128BPM.wav")
assert r["bpm"] == 128 and values(r["candidates"]["bpm"]) == [(128, "filename", "explicit", "high")], r

# 8. Bars need a unit; conflicting values in the same scope stay unknown.
for name, expected in (
    ("Loop_4bars.wav", 4),
    ("Loop_4_bar.wav", 4),
    ("Loop_bar_4.wav", 4),
    ("4BAR.wav", 4),
    ("2bars_2bar.wav", 2),
    ("鼓组_4小节.wav", 4),
    ("鼓组_4_小节.wav", 4),
    ("鼓组_小节_4.wav", 4),
):
    r = parse(name)
    assert r["bars"] == expected, (name, r)
    assert r["source"]["bars"] == "filename" and r["confidence"]["bars"] == "high", (name, r)
r = parse("0bars.wav")
assert r["bars"] is None and not r["source"], r
assert r["candidates"]["bars"][0]["confidence"] == "low", r
r = parse("2bars_4bars.wav")
assert r["bars"] is None and r["source"] == {} and r["confidence"] == {}, r
assert r["conflicts"] == {"bars": [2, 4]}, r
r = parse("2.5 bars.wav")
assert r["bars"] is None and r["bpm"] is None, r

# 9. Conflicting BPM and key tags: nil plus the distinct values, never a guess.
r = parse("Loop_128BPM_140BPM.wav")
assert r["bpm"] is None and r["source"] == {} and r["confidence"] == {}, r
assert r["conflicts"] == {"bpm": [128, 140]}, r
assert values(r["candidates"]["bpm"]) == [(128, "filename", "explicit", "high"),
                                          (140, "filename", "explicit", "high")], r
r = parse("Loop_128BPM_128bpm.wav")
assert r["bpm"] == 128 and not r["conflicts"], r
r = parse("128BPM_140.wav")
assert r["bpm"] == 128 and not r["conflicts"], r
assert values(r["candidates"]["bpm"]) == [(128, "filename", "explicit", "high"),
                                          (140, "filename", "bare", "low")], r
r = parse("F#m_Am_2bars.wav")
assert r["key"] is None and r["conflicts"] == {"key": ["F#m", "Am"]}, r
assert r["bars"] == 2 and r["bpm"] is None, r
r = parse("128BPM_F#m_140BPM.wav")
assert r["bpm"] is None and r["conflicts"] == {"bpm": [128, 140]} and r["key"] == "F#m", r

# 10. Directory tags: fallback, nearest-folder precedence, conflict and overrides.
r = parse("Arp.wav", "D:/Samples/Loops/140 bpm/Synth")
assert r["bpm"] == 140 and r["source"] == {"bpm": "directory"} and r["confidence"] == {"bpm": "medium"}, r
assert r["key"] is None and r["bars"] is None, r
r = parse("Kick.wav", ["D:/Lib/128BPM", "140 bpm"])
assert r["bpm"] == 140 and r["source"]["bpm"] == "directory" and r["confidence"]["bpm"] == "medium", r
r = parse("Kick.wav", "D:/Lib/140 bpm/128BPM")
assert r["bpm"] == 128 and r["source"]["bpm"] == "directory", r
r = parse("Kick.wav", "D:/Lib/128BPM_140BPM")
assert r["bpm"] is None and r["conflicts"] == {"bpm": [128, 140]} and not r["source"], r
r = parse("Kick.wav", "D:/Lib/Db minor/2bars")
assert (r["key"], r["bars"]) == ("Db minor", 2), r
assert r["source"] == {"key": "directory", "bars": "directory"}, r
assert r["confidence"] == {"key": "medium", "bars": "medium"}, r
r = parse("Kick_128BPM.wav", "D:/Lib/140 bpm")
assert r["bpm"] == 128 and r["source"]["bpm"] == "filename" and r["confidence"]["bpm"] == "high", r
assert not r["conflicts"], r
assert values(r["candidates"]["bpm"]) == [(128, "filename", "explicit", "high"),
                                          (140, "directory", "explicit", "medium")], r
r = parse("Kick.wav", "D:/Lib/808BPM")
assert r["bpm"] is None and not r["source"] and not r["conflicts"], r
r = parse("Kick.wav", "D:/Lib/Loops")
assert r["kind"] == "LOOP" and r["bpm"] is None, r

# 11. Chinese paths and filenames (inline path, dir argument and backslashes).
r = parse("Vox_128BPM_F#m_2bars.wav", "D:/采样库/循环/140 bpm/人声")
assert (r["bpm"], r["key"], r["bars"]) == (128, "F#m", 2), r
assert r["source"] == {"bpm": "filename", "key": "filename", "bars": "filename"}, r
assert r["confidence"] == {"bpm": "high", "key": "high", "bars": "high"}, r
assert (140, "directory", "explicit", "medium") in values(r["candidates"]["bpm"]), r
for name in ("D:/采样库/循环/140 bpm/鼓组/Kick.wav", "D:\\采样库\\循环\\140 bpm\\鼓组\\Kick.wav"):
    r = parse(name)
    assert r["bpm"] == 140 and r["source"]["bpm"] == "directory" and r["confidence"]["bpm"] == "medium", (name, r)
r = parse("鼓组_140BPM_Db_minor_2bars.wav", "D:/采样库/中文路径")
assert (r["bpm"], r["key"], r["bars"]) == (140, "Db minor", 2), r
assert r["source"] == {"bpm": "filename", "key": "filename", "bars": "filename"}, r
r = parse("人声_128BPM_F#小调_4小节.wav")
assert (r["bpm"], r["key"], r["keyMode"], r["bars"]) == (128, "F#小调", "minor", 4), r
r = parse("Kick.wav", "D:\\采样库\\循环_140BPM")
assert r["bpm"] == 140 and r["source"]["bpm"] == "directory", r

# 12. Punctuation, parentheses, multiple dots and no-extension inputs.
r = parse("Vox (128 BPM) [F#m] 2 bars.wav")
assert (r["bpm"], r["key"], r["bars"]) == (128, "F#m", 2), r
r = parse("Vox_128BPM.F#m.2bars.wav")
assert (r["bpm"], r["key"], r["bars"]) == (128, "F#m", 2), r
r = parse("Vox.128BPM.Db.minor.wav")
assert (r["bpm"], r["key"]) == (128, "Db minor"), r
r = parse("Vox_128BPM_F#m_2bars")
assert (r["bpm"], r["key"], r["bars"]) == (128, "F#m", 2), r
r = parse("Db.minor")
assert r["key"] == "Db minor", r

# 13. Unknown / empty input is allowed and never throws.
for args in ((None,), ("",), (".wav",), ("___.wav",), ("   ",), ("...",), (123,),
             ("Kick.wav", ""), ("Kick.wav", {}), ("Kick.wav", 42)):
    r = parse(*args)
    assert_unknown(r, repr(args))
    assert not r["candidates"]["bpm"] and not r["candidates"]["key"] and not r["candidates"]["bars"], (args, r)
    assert r["kind"] is None, (args, r)
r = parse(None, "140 bpm")
assert r["bpm"] == 140 and r["source"]["bpm"] == "directory", r
r = parse("", "D:/Lib/Db minor/2bars")
assert (r["key"], r["bars"]) == ("Db minor", 2), r
r = parse("Kick.wav", "D:/Lib/")
assert_unknown(r, "trailing slash")

# 14. kind mirrors library.lua (one shot before loop); filename before folder.
r = parse("Kick_Loop_140BPM.wav")
assert r["kind"] == "LOOP" and r["bpm"] == 140, r
r = parse("Vox_One_Shot_128BPM.wav")
assert r["kind"] == "SHOT" and r["bpm"] == 128, r
r = parse("Loop_One_Shot.wav")
assert r["kind"] == "SHOT", r
r = parse("Kick.wav", "D:/Lib/Loops/One Shots")
assert r["kind"] == "SHOT", r
r = parse("Loop_Kick.wav", "D:/Lib/One Shots")
assert r["kind"] == "LOOP", r
assert plain(module.words("One_Shot  Loop")) == "one shot loop"
assert plain(module.kind("One_Shot")) == "SHOT" and plain(module.kind("Loops")) == "LOOP"
assert plain(module.kind("Kick")) is None

# 15. Repeated calls are independent and the module also loads via require().
a, b = parse("Vox_128BPM_F#m_2bars.wav"), parse("Vox_128BPM_F#m_2bars.wav")
assert a == b and a is not b
lua2 = LuaRuntime(unpack_returned_tuples=True)
require_mod = lua2.eval(
    "function(dir) package.path = dir .. '/?.lua;' .. package.path; "
    "local m = require('sample_metadata'); return m end")
with TemporaryDirectory() as tmp:
    shutil.copyfile(SOURCE, Path(tmp) / "sample_metadata.lua")
    mod2 = require_mod(Path(tmp).as_posix())
    r = plain(mod2.parse("Kick_125.wav"))
    assert r.get("bpm") is None and r["candidates"]["bpm"][0]["value"] == 125, r
assert lua.globals().reaper is None and lua.globals().gfx is None and lua.globals().work is None

# 16. The index resolves exactly the same tags as the detailed inspector.
# Repeat directories and switch back to catch stale tokens, conflicts and roots.
compact = module.indexParser()
scratch = lua.table()
folders = [
    "", "Kit_135BPM_Am_4bars/", "140bpm/123bpm_128bpm/Drums/",
    "140bpm/100bpm_Am_2bars/124bpm/F#min_Gm/", "中文素材\\F♯小调\\",
    "135bpm_8bars/Fm/4000bpm_0bars/", "Cmaj/Bb_minor/4bars_2bars/",
    "Kit_135BPM_Am_4bars/", "",
]
names = [
    "Snare_120BPM_Loop.wav", "Kick_125.wav", "808.wav", "C.wav",
    "Vox_Bpm123.5_F#m_4小节.flac", "120 bpm_120Bpm_2bars_2bars.wav",
    "A♭ minor_Abmin_16bars.AIF", "Am_Em_2bars_8bars.wav", "Kick.wav",
    "F#m_F♯minor.wav", "F#m_Gbm.wav", "Key_Db_minor_120.25_bpm.wav",
    "199bpm_132bpm_Am_1bar.wav", "D大调_1小节.wav", "140bpm_16bars.wav",
    "2bpm_999bpm_2048bars_Kick_123.wav", "am_62.wav", "E♭maj_BPM_125.wav",
    "BPM_124.5", "123.45bpm.Fm.2bars.WAV", "键盘.104.5bpm.Mp3",
    "Hat..Am.124bpm.", ".wav", "Drum.110bpm.4bars.unknown",
]
for rel in folders:
    for name in names:
        full = parse(name, rel)
        root = (full["keyRoot"] or "").replace("♯", "#").replace("♭", "b")
        key = root + ("m" if full["keyMode"] == "minor" else "") if root else None
        field = next((k for k in ("bpm", "key", "bars") if full[k] is not None), None)
        actual = plain(compact(name, rel))
        assert plain(compact(name, rel, scratch)) == actual, (rel, name, actual)
        if field is None:
            assert actual is None, (rel, name, actual)
            continue
        expected = (full["bpm"], key, full["bars"],
                    {"high": 1, "medium": 2}[full["confidence"][field]],
                    {"filename": 1, "directory": 2}[full["source"][field]])
        got = tuple(actual.get(k) for k in ("bpm", "key", "bars", "conf", "src"))
        assert got == expected, (rel, name, expected, got)

print("OK: sample metadata BPM/key/bars tags, bare numbers, conflicts, Chinese paths, compact index parity")
