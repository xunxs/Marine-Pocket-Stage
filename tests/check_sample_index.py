"""Drive src/panel/sample_index.lua directly through lupa (Lua 5.4).

Covers the D01 core engine in isolation: scan state machine, ignore rules and
visible limits, exact row order and fields against an independent Python
reference, metadata filters, incremental query narrowing, snapshots,
generations, cancellation, refresh diffs, stale verification, the versioned
cache file and 24k / 150k performance and memory figures.

Run from the repository root:
    python tests/check_sample_index.py
Requires lupa with Lua 5.4 (pip install lupa, or put it on PYTHONPATH).
"""
import os
import re
import sys
import tempfile
import time
import zlib
from pathlib import Path

from lupa import lua54

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODULE = ROOT / "src" / "panel" / "sample_index.lua"
ROOT_PATH = "C:/MockLib/"


# ---------------------------------------------------------------------------
# Independent reference implementation (mirrors src/panel/library.lua rules)
# ---------------------------------------------------------------------------
AUDIO = {"wav", "wave", "flac", "aif", "aiff", "mp3", "ogg", "opus", "m4a", "wv", "caf", "mp2", "w64"}
CATEGORIES = [
    ("KICK", "kick kicks kickdrum bassdrum bd"),
    ("SNARE", "snare snares clapsnare snareclap rim rimshot sd"),
    ("CLAP", "clap clapshot claps handclap handclaps"),
    ("HATS", "hat hats hh hihats hihat chh ohh cymbal cymbals crash crashes ride rides shaker shakers"),
    ("PERC", "perc percussion percs tom toms drum drums fill fills drumloop drumloops"),
    ("808", "808 808s"),
    ("BASS", "bass basses sub subs reese growl growls wobble"),
    ("VOCAL", "vocal vocals vox voice voices chant chants adlib adlibs acapella"),
    ("FX", "fx sfx impact impacts riser risers sweep sweeps downlifter uplifter transition transitions whoosh noise atmosphere ambience reverse"),
    ("FOLEY", "foley field texture textures glitch glitches"),
    ("SYNTH", "synth synths arp arps pluck plucks pad pads lead leads chord chords melody melodic keys piano brass strings guitar flute"),
    ("OTHER", ""),
]
TAGS = {}
for _cat, _words in CATEGORIES:
    for _w in _words.split():
        TAGS[_w] = _cat


def words(s):
    s = s.replace("\u3000", " ").replace("\u00a0", " ").lower()
    return re.sub(r"[_\s\-./\\()\[\],]+", " ", s)


def classify(s):
    fallback = None
    for word in s.split():
        tag = TAGS.get(word) or TAGS.get(re.sub(r"\d+$", "", word))
        if tag == "PERC" and word in ("drum", "drums"):
            fallback = tag
        elif tag:
            return tag
    return fallback


def kind(s):
    if "one shot" in s or "oneshot" in s:
        return "SHOT"
    if "loop" in s:
        return "LOOP"
    return None


def natural(s):
    return re.sub(r"\d+", lambda m: "0" * max(0, 8 - len(m.group(0))) + m.group(0), s.lower())


def reference_rows(tree):
    """tree: {full dir path with trailing '/': (files, dirs)} -> ordered rows."""
    rows = []
    queue = [(ROOT_PATH, "", None, None)]
    while queue:
        path, rel, dir_cat, dir_kind = queue.pop(0)
        files, dirs = tree.get(path, ([], []))
        for name in dirs:
            if name.startswith(".") or name.lower() == "peaks":
                continue
            rows.append({
                "dir": True, "name": name, "rel": rel, "type": "DIR", "cat": None, "kind": None,
                "search": None, "path": path + name + "/",
            })
            group = words(name)
            queue.append((path + name + "/", rel + name + "/", classify(group) or dir_cat, kind(group) or dir_kind))
        for name in files:
            if name.startswith("."):
                continue
            m = re.search(r"\.([^.]+)$", name)
            if not m:
                continue
            ext = m.group(1).lower()
            if ext not in AUDIO:
                continue
            s = words(name)
            rows.append({
                "dir": False, "name": name, "rel": rel, "type": ext.upper(),
                "cat": classify(s) or dir_cat or "OTHER", "kind": kind(s) or dir_kind,
                "search": words(rel) + s, "path": path + name,
            })
    rows.sort(key=lambda r: (0 if r["dir"] else 1, natural(r["name"]), r["name"], r["rel"]))
    return rows


def reference_matches(row, tokens, ftype=None, category=None, kind_=None):
    constrained = bool(tokens or ftype or category or kind_)
    if row["dir"]:
        return not constrained
    if any(t not in row["search"] for t in tokens):
        return False
    if ftype and row["type"] != ftype:
        return False
    if category and row["cat"] != category:
        return False
    if kind_ and row["kind"] != kind_:
        return False
    return True


# ---------------------------------------------------------------------------
# Lua harness
# ---------------------------------------------------------------------------
HARNESS = r"""
local M = MOD
H = H or {}
H.ROOT = "C:/MockLib/"
H.tree = nil
H.listCalls = 0
H.listed = {}
H.metaCalls = 0
H.spin = 0
H.metaSpin = 0
H.pyclock = os.clock
H.clock = function() return os.clock() end
function H.now() return H.clock() end

local function rev(a)
  local i, j = 1, #a
  while i < j do a[i], a[j] = a[j], a[i]; i = i + 1; j = j - 1 end
  return a
end

local function put(tree, path, files, dirs)
  tree[path] = {files = rev(files), dirs = rev(dirs)}
end

local DIRP = {
  function(i) return "Kick Kit " .. i end,
  function(i) return "Snare_Pack_" .. i end,
  function(i) return "Hats " .. i end,
  function(i) return "Bass_808_" .. i end,
  function(i) return "鼓组 素材 " .. i end,
  function(i) return "FX Library " .. i end,
}
local FILEP = {
  function(d, k) return "Kick_" .. k .. "_" .. d .. ".wav" end,
  function(d, k) return "Bass_" .. k .. "_128BPM_Loop.wav" end,
  function(d, k) return "Snare_" .. k .. "_One_Shot.wav" end,
  function(d, k) return "Clap " .. k .. ".flac" end,
  function(d, k) return "808_" .. k .. ".wav" end,
  function(d, k) return "深夜_Snare_" .. k .. ".aiff" end,
  function(d, k) return "Perc_" .. k .. ".wav" end,
  function(d, k) return "drum_" .. k .. ".ogg" end,
  function(d, k) return "Hat_" .. k .. "_Loop.mp3" end,
  function(d, k) return "Vocal_" .. k .. ".wav" end,
}

function H.buildTree(nDirs, perDir, specials)
  local R = H.ROOT
  local tree = {}
  local rootFiles, rootDirs = {}, {}
  if specials then
    rootFiles = {"Kick_One_Shot.wav", "KickLoop.wav", "peaks.wav", "Peaks_2.WAV", "readme.txt",
                 ".DS_Store", "cover.jpg", "Weird\tName #1.wav", "Snare_2.wav", "Snare_10.wav"}
    rootDirs = {"Perc", "peaks", "PEAKS", "Peaks", ".hidden", ".Trash", "Peaks Other", "Loops",
                "Bass", "Empty Dir", "alpha", "Zeta"}
    put(tree, R .. "Perc/",
        {"Clap_House_2.wav", "Clap_House_10.wav", "深夜_Snare_Loop_150.wav", "one_shot_808.wav", "notes.txt"},
        {"peaks", "sub", "deep"})
    put(tree, R .. "Perc/peaks/", {"Ignored_Must_Not_Scan.wav"}, {})
    put(tree, R .. "Perc/sub/", {"Sub_Snare.wav"}, {})
    put(tree, R .. "Perc/deep/", {}, {"L1"})
    local p = R .. "Perc/deep/"
    for i = 1, 18 do
      local name = "L" .. i
      if i == 18 then
        put(tree, p .. name .. "/", {"Deep_Kick_1.wav"}, {})
      else
        put(tree, p .. name .. "/", {}, {("L" .. (i + 1))})
      end
      p = p .. name .. "/"
    end
    put(tree, R .. "peaks/", {"Nope1.wav"}, {})
    put(tree, R .. "PEAKS/", {"Nope2.wav"}, {})
    put(tree, R .. "Peaks/", {"Nope3.wav"}, {})
    put(tree, R .. "Peaks Other/", {"Perc_x.wav"}, {})
    put(tree, R .. ".hidden/", {"Secret_Kick.wav"}, {})
    put(tree, R .. ".Trash/", {"Secret2_Kick.wav"}, {})
    put(tree, R .. "Loops/", {"Drum_Fill_01.wav", "Snare_Loop_2.wav", "Kick.wav"}, {})
    put(tree, R .. "Bass/", {"Loop_01.wav", "Sub_Growl.wav", "808_Bass.wav"}, {})
    put(tree, R .. "Empty Dir/", {}, {})
    put(tree, R .. "alpha/", {"Kick_Alpha.wav"}, {})
    put(tree, R .. "Zeta/", {"Kick_Zeta.WAV"}, {})
  end
  for d = 1, nDirs do
    local dn = DIRP[((d - 1) % 6) + 1](d)
    local files = {}
    for k = 1, perDir do
      files[#files + 1] = FILEP[((k + d) % 10) + 1](d, k)
    end
    put(tree, R .. dn .. "/", files, {})
    rootDirs[#rootDirs + 1] = dn
  end
  put(tree, R, rootFiles, rootDirs)
  H.install(tree)
  return tree
end

function H.install(tree)
  H.tree = tree
  H.listCalls = 0
  H.listed = {}
  H.metaCalls = 0
  H.spin = 0
end

function H.lister(dirPath)
  H.listCalls = H.listCalls + 1
  H.listed[dirPath] = (H.listed[dirPath] or 0) + 1
  local e = H.tree[dirPath]
  if e then return e.files, e.dirs end
  return {}, {}
end

function H.metaFn(name, dirPath, rel)
  H.metaCalls = H.metaCalls + 1
  if H.metaSpin > 0 then
    local s = H.spin
    for i = 1, H.metaSpin do s = s + i end
    H.spin = s
  end
  local bpm = tonumber(name:match("_(%d+)BPM"))
  local key, bars, conf, src
  if name:find("One_Shot", 1, true) then
    bpm, key, bars, conf, src = 120, "C", 1, 1, 1
  elseif name:find("808", 1, true) then
    bpm, key, bars, conf, src = 140, "F#m", 4, 1, 2
  elseif bpm then
    key, bars, conf, src = "F#m", 2, 2, 2
  elseif name:find("Loop", 1, true) then
    bpm, key, bars, conf, src = 150, "Db", 4, 1, 1
  end
  if not bpm then return nil end
  return {bpm = bpm, key = key, bars = bars, conf = conf, src = src}
end

function H.newIndex(meta, maxDepth, maxDirs, maxRows)
  H.listCalls, H.listed, H.metaCalls, H.spin = 0, {}, 0, 0
  local opts = {list = H.lister, clock = H.clock}
  if meta then opts.metadata = H.metaFn end
  opts.maxDepth, opts.maxDirs, opts.maxRows = maxDepth, maxDirs, maxRows
  return M.new(H.ROOT, opts)
end

function H.newIndexAt(root, tree, meta)
  local opts = {list = function(dirPath)
    H.listCalls = H.listCalls + 1
    local e = tree[dirPath]
    if e then return e.files, e.dirs end
    return {}, {}
  end, clock = H.clock}
  if meta then opts.metadata = H.metaFn end
  return M.new(root, opts)
end

function H.drive(idx, budget)
  if idx:stats().state == "idle" then idx:start() end
  local steps, maxFrame, t0 = 0, 0, H.pyclock()
  local status, prog
  while true do
    local a = H.pyclock()
    status, prog = idx:step(H.clock(), budget)
    local dt = H.pyclock() - a
    if dt > maxFrame then maxFrame = dt end
    steps = steps + 1
    if status ~= "scanning" then break end
    if steps >= 500000 then error("scan did not finish") end
  end
  return {status = status, steps = steps, maxFrame = maxFrame, total = H.pyclock() - t0, progress = prog or 0}
end

function H.step(idx, now, budget) local s = idx:step(now, budget); return s end
function H.start(idx) idx:start(); return idx end
function H.refresh(idx) idx:refresh(); return idx end
function H.cancel(idx) idx:cancel() end
function H.query(idx, f) return idx:query(f) end
function H.stepQuery(idx, q, now, budget) return idx:stepQuery(q, now, budget) end
function H.cancelQuery(idx, q) idx:cancelQuery(q) end
function H.clearSnapshots(idx) idx:clearSnapshots() end
function H.snapshotCount(idx) return idx:snapshotCount() end
function H.saveStart(idx, path) return idx:saveStart(path) end
function H.saveProgress(idx, now, budget) return idx:saveProgress(now, budget) end
function H.save(idx, path) return idx:save(path) end
function H.loadStart(idx, path) return idx:loadStart(path) end
function H.loadProgress(idx, now, budget) return idx:loadProgress(now, budget) end
function H.load(idx, path) return idx:load(path) end
function H.qpage(q, off, lim) return q:page(off, lim) end
function H.qids(q, off, lim) return q:ids(off, lim) end
function H.qat(q, k) return q:at(k) end
function H.qfield(q, k) return q[k] end
function H.rowAt(idx, i) return idx:row(i) end
function H.field(t, k) return t[k] end
function H.useRealClock() H.clock = function() return os.clock() end end

function H.qdrive(idx, q, budget)
  local steps, maxFrame, t0 = 0, 0, H.pyclock()
  local status, firstHits, firstFrame = nil, 0, 0
  while true do
    local a = H.pyclock()
    local st = idx:stepQuery(q, H.clock(), budget)
    local dt = H.pyclock() - a
    if dt > maxFrame then maxFrame = dt end
    steps = steps + 1
    if steps == 1 then firstHits, firstFrame = q.hits, dt end
    status = st
    if st ~= "scanning" then break end
    if steps >= 50000 then error("query did not finish") end
  end
  return {status = status, steps = steps, maxFrame = maxFrame, total = H.pyclock() - t0,
          hits = q.hits, scanned = q.scanned, reused = q.reused and true or false,
          exact = q.exact and true or false, firstHits = firstHits, firstFrame = firstFrame,
          complete = q.complete and true or false}
end

local function dumpEsc(s)
  s = tostring(s or "")
  s = s:gsub("\\", "\\\\"):gsub("\t", "\\t"):gsub("\r", "\\r"):gsub("\n", "\\n")
  return s
end

function H.qDump(q, off, lim)
  local rows = q:page(off, lim)
  local out = {}
  for i = 1, #rows do
    local r = rows[i]
    out[i] = table.concat({
      r.dir and "D" or "F", dumpEsc(r.name), dumpEsc(r.rel), dumpEsc(r.path),
      dumpEsc(r.type), dumpEsc(r.category), dumpEsc(r.kind), dumpEsc(r.search),
      r.bpm ~= nil and tostring(r.bpm) or "", dumpEsc(r.key),
      r.bars ~= nil and tostring(r.bars) or "", r.conf ~= nil and tostring(r.conf) or "",
      r.src ~= nil and tostring(r.src) or "",
    }, "\t")
  end
  return table.concat(out, "\n")
end

function H.stats(idx)
  local s = idx:stats()
  local out = {}
  for k, v in pairs(s) do
    if type(v) ~= "table" then out[k] = v end
  end
  out.limitReason = s.limitReason or ""
  out.cacheError = s.cacheError or ""
  out.scanMs = s.scanMs or 0
  out.listed = s.listed or 0
  if s.diff then
    for k, v in pairs(s.diff) do out["diff_" .. k] = v end
  else
    for _, k in ipairs({"reused", "added", "removed", "renamed", "moved", "dirsAdded", "dirsRemoved"}) do
      out["diff_" .. k] = 0
    end
  end
  if s.limits then
    out.limit_maxDepth = s.limits.maxDepth == nil and "nil" or s.limits.maxDepth
    out.limit_maxDirs = s.limits.maxDirs == nil and "nil" or s.limits.maxDirs
    out.limit_maxRows = s.limits.maxRows == nil and "nil" or s.limits.maxRows
  end
  return out
end

function H.dumpTree()
  local out = {}
  local R = H.ROOT
  for path, e in pairs(H.tree) do
    if path ~= R then
      local parent, name = path:match("^(.*/)([^/]+)/$")
      out[#out + 1] = "D\t" .. parent .. "\t" .. name
    end
    for _, f in ipairs(e.files) do
      out[#out + 1] = "F\t" .. path .. "\t" .. f
    end
  end
  return table.concat(out, "\n")
end

function H.diskAddFile(dirPath, name)
  local e = H.tree[dirPath]
  if not e then e = {files = {}, dirs = {}}; H.tree[dirPath] = e end
  e.files[#e.files + 1] = name
end

function H.diskRemoveFile(dirPath, name)
  local f = H.tree[dirPath].files
  for i = #f, 1, -1 do if f[i] == name then table.remove(f, i) end end
end

function H.diskRenameFile(dirPath, old, new)
  local f = H.tree[dirPath].files
  for i = 1, #f do if f[i] == old then f[i] = new end end
end

function H.diskAddDir(parentPath, name, files)
  local e = H.tree[parentPath]
  e.dirs[#e.dirs + 1] = name
  H.tree[parentPath .. name .. "/"] = {files = files or {}, dirs = {}}
end

function H.diskRemoveDir(parentPath, name)
  local d = H.tree[parentPath].dirs
  for i = #d, 1, -1 do if d[i] == name then table.remove(d, i) end end
  H.tree[parentPath .. name .. "/"] = nil
end

function H.memKB()
  collectgarbage("collect"); collectgarbage("collect")
  return collectgarbage("count")
end

function H.checkNoGlobals(code)
  local before = {}
  for k in pairs(_G) do before[k] = true end
  local f = assert(load(code, "=sample_index.lua"))
  local mod = f()
  local added = {}
  for k in pairs(_G) do if not before[k] then added[#added + 1] = k end end
  return added, mod
end

function H.qcount(q) return q:count() end

function H.verifyDrive(idx, budget)
  idx:verify()
  local steps, t0 = 0, H.pyclock()
  local status
  while true do
    status = idx:stepVerify(H.clock(), budget or 1000)
    steps = steps + 1
    if status ~= "verifying" then break end
    if steps > 100000 then error("verify did not finish") end
  end
  return {status = status, steps = steps, time = H.pyclock() - t0}
end
"""


def lua_escape(s):
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")


def lua_unescape(s):
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append({"t": "\t", "r": "\r", "n": "\n", "\\": "\\"}.get(n, n))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def parse_dump(text):
    rows = []
    if not text:
        return rows
    for line in text.split("\n"):
        f = line.split("\t")
        assert len(f) == 13, f
        rows.append({
            "dir": f[0] == "D", "name": lua_unescape(f[1]), "rel": lua_unescape(f[2]),
            "path": lua_unescape(f[3]), "type": lua_unescape(f[4]), "category": lua_unescape(f[5]),
            "kind": lua_unescape(f[6]), "search": lua_unescape(f[7]), "bpm": f[8],
            "key": lua_unescape(f[9]), "bars": f[10], "conf": f[11], "src": f[12],
        })
    return rows


def ref_dump(rows):
    out = []
    for r in rows:
        out.append([
            "D" if r["dir"] else "F", lua_escape(r["name"]), lua_escape(r["rel"]), lua_escape(r["path"]),
            r["type"] or "", r["cat"] or "", r["kind"] or "", lua_escape(r["search"] or ""),
            "", "", "", "", "",
        ])
    return out


def tree_from_dump(text):
    tree = {ROOT_PATH: {"files": [], "dirs": []}}
    for line in text.split("\n"):
        if not line:
            continue
        if line.startswith("D\t"):
            _, parent, name = line.split("\t")
            tree.setdefault(parent, {"files": [], "dirs": []})["dirs"].append(name)
            tree.setdefault(parent + name + "/", {"files": [], "dirs": []})
        else:
            _, path, name = line.split("\t", 2)
            tree.setdefault(path, {"files": [], "dirs": []})["files"].append(name)
    return {k: (v["files"], v["dirs"]) for k, v in tree.items()}


def lua_to_py(value):
    if hasattr(value, "items"):
        return {k: lua_to_py(v) for k, v in value.items()}
    return value


def check_streaming(rt):
    # A single directory can contain more files than the entire fixture used
    # by a small test. Charge time per entry, even for rejected extensions.
    rt.execute(r"""
    local t,calls,added=0,0,false
    local function read(path,sub,i)
      t=t+.0001
      calls=calls+1
      if path=="X:/Drums/" then
        if not sub and i==0 then return "Rim.wav" end
      else
        assert(path=="X:/")
        if sub then
          if i<300 then return ".hidden"..i end
          if i==300 then return "PEAKS" end
          if i==301 then return "Drums" end
        else
          if i<500 then return "notes"..i..".txt" end
          if i<1800 then return "Kick_"..(1800-i)..".wav" end
          if added and i==1800 then return "Snare.wav" end
        end
      end
    end
    local idx=MOD.new("X:/",{read=read,clock=function() return t end})
    local function pump(method)
      for n=1,5000 do
        local before=calls
        local status=method(idx,t,1)
        assert(calls-before<=64,"unbounded directory read")
        if status~="scanning" and status~="verifying" then return status end
      end
      error("cursor did not finish")
    end
    idx:start()
    assert(pump(idx.step)=="done" and idx.n==1302 and idx.listed==2)
    assert(idx:row(1).path=="X:/Drums/" and idx:row(2).name=="Kick_1.wav")
    assert(idx:row(1301).name=="Kick_1300.wav" and idx:row(1302).category=="SNARE")
    local snapshot=idx.rows
    assert(idx:verify())
    assert(pump(idx.stepVerify)=="clean")
    added=true
    assert(idx:verify() and idx:stepVerify(t,1)=="verifying")
    idx:cancel()
    assert(idx:stepVerify(t,1)=="idle" and idx.rows==snapshot)
    assert(idx:verify() and pump(idx.stepVerify)=="stale")
    assert(idx.staleInfo.added==1 and idx.staleInfo.removed==0)
    idx:refresh()
    assert(idx:step(t,1)=="scanning")
    idx:cancel()
    assert(idx.rows==snapshot and idx:row(2).name=="Kick_1.wav")
    idx:refresh()
    assert(pump(idx.step)=="done" and idx.n==1303 and idx.lastDiff.reused==1301)
    idx:start({maxRows=8})
    assert(pump(idx.step)=="limited" and idx.n==8 and idx.limitReason=="rows")

    -- A directory can change between two host calls. An offset shift may
    -- repeat a name. It cannot stand in for an entry we never saw.
    local mode="files"
    idx=MOD.new("X:/",{clock=function() return t end,read=function(path,sub,i)
      t=t+.002
      if path~="X:/" then return end
      if (mode=="dir" or mode=="both") and sub and i==0 then return "A.wav" end
      if not sub then
        if i==0 then return mode=="dir" and "B.wav" or "A.wav" end
        if i==1 and mode~="dir" then return mode=="repeat" and "A.wav" or "B.wav" end
      end
    end})
    idx:start()
    assert(pump(idx.step)=="done" and idx.n==2)
    for _,case in ipairs({"repeat","dir"}) do
      mode=case
      assert(idx:verify() and pump(idx.stepVerify)=="stale",case)
      assert(idx.staleInfo.added==1 and idx.staleInfo.removed==1)
      mode="files"
      assert(idx:verify() and pump(idx.stepVerify)=="clean")
    end
    snapshot=idx.rows
    mode="repeat"
    idx:refresh()
    assert(pump(idx.step)=="done" and idx.stale and idx.rows==snapshot)
    assert(idx:row(2).name=="B.wav" and not idx.lastDiff)
    idx.rows=nil
    idx:start()
    assert(pump(idx.step)=="done" and idx.stale and idx.n==1)
    local ok,why=idx:saveStart("discarded-index.tsv")
    assert(not ok and why=="stale")
    mode="files"
    idx:refresh()
    assert(pump(idx.step)=="done" and not idx.stale and idx.n==2)

    -- Reading a directory, then a file of the same name before the next
    -- page finishes, also invalidates the refresh. Never publish both.
    mode="dir"
    idx:start()
    assert(pump(idx.step)=="done" and idx.n==2 and idx:row(1).dir)
    mode="both"
    snapshot=idx.rows
    idx:refresh()
    assert(pump(idx.step)=="done" and idx.stale and idx.rows==snapshot)

    -- Copying a common kit name is an addition. Only a vanished source
    -- can consume one newly discovered destination as a move.
    local kit={["Drums/"]=true,["Kicks/"]=true}
    idx=MOD.new("X:/",{clock=function() return t end,read=function(path,sub,i)
      t=t+.002
      if path=="X:/" then
        if sub then return ({"Drums","FX","Kicks","Other"})[i+1] end
      elseif not sub and i==0 and kit[path:sub(4)] then return "01.wav" end
    end})
    idx:start()
    assert(pump(idx.step)=="done" and idx.files==2)
    kit["FX/"]=true
    idx:refresh()
    assert(pump(idx.step)=="done" and idx.lastDiff.added==1 and idx.lastDiff.moved==0)
    kit["Other/"],kit["Drums/"]=true,nil
    idx:refresh()
    assert(pump(idx.step)=="done" and idx.lastDiff.added==0 and idx.lastDiff.moved==1)
    assert(idx.files==3 and idx.lastDiff.reused==2 and idx.lastDiff.removed==0)

    -- A slow first call, a full page, and a different cursor visiting the
    -- same path must not cause a skipped file, duplicate reads or a stale EOF.
    local offset,opened=0,0
    local host={time_precise=function() return t end}
    function host.EnumerateFiles(path,i)
      assert(path=="X:/" and i==offset)
      offset=offset+1
      if i==0 then opened=opened+1;t=t+.055 end
      if i<131077 then return "Kick_"..i end
    end
    function host.EnumerateSubdirectories(path,i)
      assert(path=="Y:/")
      if i==0 then return "Samples" end
    end
    local listed
    local reader=MOD.reaperReader(host,function(path) listed=path end)
    local cursor,other={},{}
    local function one(c,path,sub,i)
      return reader(path,sub,i,c,t+.003)
    end
    local name,wait=one(cursor,"X:/",false,0)
    assert(not name and wait and offset==1)
    assert(one(other,"Y:/",true,0)=="Samples" and not one(other,"Y:/",true,1))
    local pos,pauses=0,0
    while true do
      local before=offset
      listed=nil
      name,wait=one(cursor,"X:/",false,pos)
      assert((listed=="X:/")==(offset>before),"cached page claimed the host reader")
      assert(offset-before<=4096)
      if wait then
        assert(not name)
        pauses=pauses+1
        assert(pauses<100)
      elseif name then
        assert(name=="Kick_"..pos)
        pos=pos+1
      else break end
    end
    assert(opened==1 and pos==131077 and pauses>=32 and not cursor.page)
    """)


def check_refresh_order(rt):
    # A small edit should merge into the old order exactly as a fresh scan
    # would, even with repeated names and ties in their natural sort keys.
    rt.execute(r"""
    local disk,calls={},0
    local function fixture(revision)
      disk={["Q:/"]={{"Root.wav"},{}}}
      for i=1,28 do
        local folder="Pack"..i
        local names={"01.wav","1.wav","HAT.wav","hat.wav","深夜_2.wav"}
        table.insert(disk["Q:/"][2],folder)
        for j=100,1,-1 do
          if (j+revision*i)%5~=0 then
            names[#names+1]=((j+i*revision)%3==0 and "Kick" or "Bass")..j..".wav"
          end
        end
        disk["Q:/"..folder.."/"]={names,{}}
      end
    end
    local function engine()
      return MOD.new("Q:/",{
        list=function(d) return table.unpack(disk[d]) end,
        metadata=function(name,dir,rel,cache)
          assert(dir=="Q:/"..rel and (cache.dir==nil or cache.dir==dir))
          cache.dir=dir
          calls=calls+1
          return {bpm=100+#name,key=rel,bars=#rel,conf=2,src=1}
        end})
    end
    local function drain(idx)
      for i=1,5000 do
        local status=idx:step(nil,0)
        if status=="done" or status=="limited" then return end
        assert(status=="scanning")
      end
      error("refresh never settled")
    end
    fixture(0)
    local target=engine():start()
    drain(target)
    -- New recordings can precede, split or follow the old run. Include
    -- equal names in other folders and ties on the natural sort key.
    local names=disk["Q:/"][1]
    local natural=MOD.natural
    for _,extra in ipairs({{"zzz.wav"},{"_First.wav","01.wav","HAT.wav","Hat.wav","Kick12.wav","深夜_3.wav"}}) do
      local sorts=0
      MOD.natural=function(name) sorts=sorts+1;return natural(name) end
      for _,name in ipairs(extra) do names[#names+1]=name end
      local count=target.files
      target:refresh()
      drain(target)
      MOD.natural=natural
      assert(target.lastDiff.reused==count and target.lastDiff.added==#extra)
      assert(sorts<200,"rebuilt natural keys for unchanged files: "..sorts)
      local expected=engine():start()
      drain(expected)
      assert(expected.n==target.n)
      for field,column in pairs(expected.rows) do
        for i=1,expected.n do assert(column[i]==target.rows[field][i],field.." "..i) end
      end
    end
    fixture(0)
    target=engine():start()
    drain(target)
    for _,revision in ipairs({0,1,2,3,3,7,8,4}) do
      fixture(revision)
      local limit=revision==7 and {maxRows=1070} or nil
      local rows=target.rows
      local generation=target.generation
      local before=calls
      target:refresh(limit)
      drain(target)
      assert(target.generation==generation+1 and target.stale==false)
      assert(calls-before==target.files-target.lastDiff.reused)
      if calls==before and not limit then assert(target.rows==rows) end
      local expected=engine():start(limit)
      drain(expected)
      assert(expected.n==target.n and expected.limited==target.limited)
      for field,column in pairs(expected.rows) do
        for i=1,expected.n do
          assert(column[i]==target.rows[field][i],revision.." "..field.." "..i)
        end
      end
    end
    """)


class Bench:
    def __init__(self):
        self.lines = []

    def log(self, text):
        print(text, flush=True)
        self.lines.append(text)


def main():
    assert MODULE.exists(), MODULE
    rt = lua54.LuaRuntime(encoding="utf-8", unpack_returned_tuples=True)
    src = MODULE.read_text(encoding="utf-8")
    load_chunk = rt.eval("function(code) local f, err = load(code, '=sample_index.lua'); if not f then error(err) end; return f() end")
    mod = load_chunk(src)
    g = rt.globals()
    g.MOD = mod
    rt.execute(HARNESS)
    H = g.H
    g.H.pyclock = time.perf_counter

    def _pair(fn):
        def call(*args):
            r = fn(*args)
            return r if isinstance(r, tuple) else (r, None)
        return call

    for _name in ("save", "load", "saveStart", "loadStart"):
        H[_name] = _pair(H[_name])
    bench = Bench()

    def lf(f):
        if f is None or isinstance(f, str):
            return f
        t = rt.table()
        for k, v in f.items():
            t[k] = v
        return t

    def new_index(meta=False, maxDepth=None, maxDirs=None, maxRows=None):
        return H.newIndex(bool(meta), maxDepth, maxDirs, maxRows)

    def drive(idx, budget=5.0):
        return lua_to_py(H.drive(idx, budget))

    def stats(idx):
        return lua_to_py(H.stats(idx))

    def query(idx, f=None, budget=1000.0):
        q = H.query(idx, lf(f))
        r = lua_to_py(H.qdrive(idx, q, budget))
        return q, r

    def rows_of(idx, f=None, budget=1000.0):
        q, r = query(idx, f, budget)
        assert r["status"] == "done", r
        return parse_dump(H.qDump(q, 0, r["hits"])), r

    def paths_of(idx, f=None, budget=1000.0):
        return [r["path"] for r in rows_of(idx, f, budget)[0]]

    def dump_all(idx):
        q, r = query(idx, "", 100000.0)
        assert r["status"] == "done" and r["hits"] == stats(idx)["rows"]
        return dump_rows(q, r["hits"])

    def dump_rows(q, total):
        out = []
        off = 0
        while off < total:
            text = H.qDump(q, off, 2000)
            if text:
                out.extend(text.split("\n"))
            off += 2000
        return [l.split("\t") for l in out]

    def q_step(idx, q, budget, now=None):
        return H.stepQuery(idx, q, H.now() if now is None else now, budget)[0]

    bench.log("[section] pure module and helpers")
    code_only = re.sub(r"--\[\[.*?\]\]", "", src, flags=re.S)
    code_only = re.sub(r"^\s*--.*$", "", code_only, flags=re.M)
    for forbidden in ("reaper.", "reaper_", "PCM_", "gfx.", "dofile", "loadfile", "require(", "MarineDeck"):
        assert forbidden not in code_only, forbidden
    added_globals, second_mod = H.checkNoGlobals(src)
    assert len(added_globals) == 0, list(added_globals.values())
    assert second_mod.words("Kick_808") == "kick 808"
    words_lua = rt.eval("function(s) return MOD.words(s) end")
    assert words_lua("Kick_808\u3000Loop") == "kick 808 loop"
    assert words_lua("A\u00a0B/C\\D(1)[2],3-4.5") == "a b c d 1 2 3 4 5"
    assert rt.eval("MOD.classify('drum 01')") == "PERC"
    assert rt.eval("MOD.classify('kick 01')") == "KICK"
    assert rt.eval("MOD.classify('loop 01')") is None
    assert rt.eval("MOD.kind(MOD.words('Snare_One_Shot'))") == "SHOT"
    assert rt.eval("MOD.kind(MOD.words('snare_oneshot'))") == "SHOT"
    assert rt.eval("MOD.kind(MOD.words('Bass_Loop'))") == "LOOP"
    assert rt.eval("MOD.natural('Kick2') < MOD.natural('Kick10')")
    assert rt.eval("MOD.natural('a 9') < MOD.natural('a 10')")
    check_streaming(rt)
    check_refresh_order(rt)

    bench.log("[section] small tree: scan state machine, ignore rules, limits")
    H.buildTree(3, 8, True)
    tree_small = tree_from_dump(H.dumpTree())
    dump_before = H.dumpTree()
    idx = new_index()
    assert stats(idx)["state"] == "idle"
    assert drive(idx, 100.0)["status"] == "done"
    st = stats(idx)
    assert st["state"] == "done" and not st["limited"] and st["limitReason"] == "", st
    assert st["limit_maxDepth"] == "nil" and st["limit_maxDirs"] == "nil" and st["limit_maxRows"] == "nil", st
    assert H.dumpTree() == dump_before, "engine must not mutate the fixture tree"
    listed = lua_to_py(H.listed)
    for skipped in ("C:/MockLib/peaks/", "C:/MockLib/PEAKS/", "C:/MockLib/Peaks/",
                    "C:/MockLib/.hidden/", "C:/MockLib/.Trash/", "C:/MockLib/Perc/peaks/"):
        assert skipped not in listed, skipped
    assert H.listCalls == st["listed"], (H.listCalls, st["listed"])
    all_paths = paths_of(idx, "")
    assert "C:/MockLib/Perc/deep/L1/L2/L3/L4/L5/L6/L7/L8/L9/L10/L11/L12/L13/L14/L15/L16/L17/L18/Deep_Kick_1.wav" in all_paths
    assert "C:/MockLib/peaks.wav" in all_paths, "peaks.wav audio must stay visible"
    assert "C:/MockLib/Perc/peaks/Ignored_Must_Not_Scan.wav" not in all_paths
    assert "C:/MockLib/PEAKS/Nope2.wav" not in all_paths

    ref = reference_rows(tree_small)
    lua_rows = dump_all(idx)
    assert lua_rows == ref_dump(ref), "row order/fields mismatch on small tree"
    assert len(lua_rows) == st["rows"] and st["dirs"] + st["files"] == st["rows"]
    assert H.step(idx, H.now(), 5.0) == "idle"
    root_names = [r["name"] for r in rows_of(idx, "snare")[0] if r["rel"] == ""]
    assert root_names == ["Snare_2.wav", "Snare_10.wav"], root_names
    p1 = paths_of(idx, {"text": "perc\u3000deep"})
    p2 = paths_of(idx, {"text": "deep\u00a0perc"})
    assert p1 and p1 == p2
    assert paths_of(idx, {"text": "PERC Deep"}) == p1
    dir_rows = [r for r in rows_of(idx, "")[0] if r["dir"]]
    assert dir_rows and all(r["type"] == "DIR" and r["path"].endswith("/") for r in dir_rows)
    assert all(not r["dir"] for r in rows_of(idx, {"text": "kick"})[0])
    assert all(not r["dir"] for r in rows_of(idx, {"category": "KICK"})[0])
    weird = rows_of(idx, {"text": "weird"})[0]
    assert len(weird) == 1 and weird[0]["name"] == "Weird\tName #1.wav"

    # Limits are explicit, visible and configurable.
    idx_d = new_index(maxDepth=2)
    rd = drive(idx_d, 100.0)
    assert rd["status"] == "limited", rd
    sd = stats(idx_d)
    assert sd["limited"] and sd["limitReason"] == "depth" and sd["partial"], sd
    assert not any("/L2/" in p for p in paths_of(idx_d, ""))
    assert H.step(idx_d, H.now(), 5.0) == "idle"

    idx_m = new_index(maxDirs=5)
    rm = drive(idx_m, 100.0)
    sm = stats(idx_m)
    assert rm["status"] == "limited" and sm["limitReason"] == "dirs" and sm["listed"] == 5, sm
    assert H.listCalls == 5, H.listCalls

    idx_r = new_index(maxRows=10)
    rr = drive(idx_r, 100.0)
    sr = stats(idx_r)
    assert rr["status"] == "limited" and sr["limitReason"] == "rows" and sr["rows"] == 10, sr
    assert len(rows_of(idx_r, "")[0]) == 10

    bench.log("[section] 24k tree: reference comparison, filters")
    H.buildTree(1200, 20, True)
    tree24 = tree_from_dump(H.dumpTree())
    ref24 = reference_rows(tree24)
    bench.log(f"[info] 24k reference rows={len(ref24)}")
    idx24 = new_index()
    rb = drive(idx24, 5.0)
    st24 = stats(idx24)
    assert rb["status"] == "done" and st24["state"] == "done", st24
    assert st24["rows"] == len(ref24), (st24["rows"], len(ref24))
    bench.log(f"[bench] build24k: rows={st24['rows']} dirs={st24['dirs']} files={st24['files']} "
              f"frames={rb['steps']} maxFrame={rb['maxFrame']*1000:.2f}ms total={rb['total']*1000:.1f}ms "
              f"bytes={st24['bytes']/1048576:.2f}MB")
    assert rb["maxFrame"] * 1000 < 40, rb
    lua24 = dump_all(idx24)
    assert lua24 == ref_dump(ref24), "24k full row order/fields mismatch"

    filter_cases = [
        ("kick", ["kick"], None, None, None),
        ("loop bass", ["loop", "bass"], None, None, None),
        ("bass loop", ["bass", "loop"], None, None, None),
        ("深夜 snare", ["深夜", "snare"], None, None, None),
        ("one shot", ["one", "shot"], None, None, None),
        ("鼓组", ["鼓组"], None, None, None),
        ("perc", ["perc"], None, None, None),
        ("808", ["808"], "WAV", None, None),
        (None, [], "FLAC", None, None),
        (None, [], None, "KICK", None),
        (None, [], None, None, "LOOP"),
        ("snare", ["snare"], "AIFF", "SNARE", None),
        ("kick", ["kick"], "WAV", "KICK", "SHOT"),
        ("not-there-token", ["not-there-token"], None, None, None),
        ("", [], None, None, None),
    ]
    for text, toks, ftype, cat, knd in filter_cases:
        f = {}
        if text is not None:
            f["text"] = text
        if ftype:
            f["type"] = ftype
        if cat:
            f["category"] = cat
        if knd:
            f["kind"] = knd
        got = paths_of(idx24, f if f else None)
        exp = [r["path"] for r in ref24 if reference_matches(r, toks, ftype, cat, knd)]
        assert got == exp, (f, len(got), len(exp), got[:3], exp[:3])
    assert paths_of(idx24, {"text": "LOOP BASS"}) == paths_of(idx24, {"text": "bass loop"})
    assert len(paths_of(idx24, {"text": "kick"})) > 1000
    bench.log(f"[info] 24k filter cases verified: {len(filter_cases)}; kick hits={len(paths_of(idx24, {'text': 'kick'}))}")

    bench.log("[section] metadata slots and filters (small tree)")
    H.buildTree(3, 8, True)
    idxm = new_index(True)
    rbm = drive(idxm, 100.0)
    assert rbm["status"] == "done"
    meta_calls_first = H.metaCalls
    files_total = stats(idxm)["files"]
    assert meta_calls_first == files_total, (meta_calls_first, files_total)
    q, r = query(idxm, {"text": "bass", "bpmMin": 125, "bpmMax": 130})
    got = parse_dump(H.qDump(q, 0, r["hits"]))
    assert got and all(x["bpm"] == "128" and x["key"] == "F#m" and x["bars"] == "2" and x["src"] == "2" for x in got), got[:2]
    assert any("Bass_" in x["name"] for x in got)
    assert paths_of(idxm, {"key": "f#m"}) == paths_of(idxm, {"key": "F#m"})
    assert all(x["key"] == "F#m" for x in rows_of(idxm, {"key": "f#m"})[0])
    unk = [x for x in rows_of(idxm, {"bpmMin": 100, "bpmMax": 200})[0] if x["bpm"] == ""]
    assert not unk, "unknown bpm must be excluded by default"
    inc = rows_of(idxm, {"bpmMin": 100, "bpmMax": 200, "includeUnknown": True})[0]
    assert any(x["bpm"] == "" for x in inc), "includeUnknown keeps unknown rows"
    assert all(x["bpm"] == "" or 100 <= float(x["bpm"]) <= 200 for x in inc)
    bars4 = rows_of(idxm, {"barsMin": 4, "barsMax": 4})[0]
    assert bars4 and all(x["bars"] == "4" for x in bars4)
    shot = rows_of(idxm, {"kind": "SHOT", "bpmMin": 120, "bpmMax": 120})[0]
    assert shot and all(x["kind"] == "SHOT" and x["bpm"] == "120" and x["src"] == "1" for x in shot)
    assert all(x["bpm"] == "128" for x in rows_of(idxm, {"text": "bass", "key": "f#m", "barsMin": 2, "barsMax": 2})[0])
    # Row accessors: q:at is 1-based, ids are row indexes usable through idx:row.
    q, r = query(idxm, {"text": "perc"})
    first = H.qat(q, 1)
    ids = H.qids(q, 0, 1)
    assert first is not None and H.field(first, "index") == ids[1]
    assert H.field(H.rowAt(idxm, ids[1]), "path") == H.field(first, "path")
    assert H.qcount(q) == r["hits"] and H.field(H.qpage(q, 0, 1)[1], "path") == H.field(first, "path")

    bench.log("[section] incremental narrowing and snapshots (24k)")
    H.buildTree(1200, 20, True)
    idx24 = new_index()
    drive(idx24, 5.0)
    nrows = stats(idx24)["rows"]

    def expect_paths(tokens, ftype=None, cat=None, knd=None):
        return [r["path"] for r in ref24 if reference_matches(r, tokens, ftype, cat, knd)]

    typed = []
    prev_hits = None
    for i in range(4):
        prefix = "kick"[: i + 1]
        q, r = query(idx24, {"text": prefix}, 100.0)
        exp = expect_paths([prefix])
        assert paths_of(idx24, {"text": prefix}) == exp
        if i == 0:
            assert r["scanned"] == nrows and r["reused"] is False, (prefix, r)
        else:
            assert r["scanned"] < nrows and r["reused"] is True, (prefix, r)
            assert r["scanned"] == prev_hits, (prefix, r["scanned"], prev_hits)
        prev_hits = r["hits"]
        typed.append((prefix, r["hits"], r["scanned"], r["reused"], r["exact"], r["steps"]))
    bench.log("[bench] 24k typing 'k'->'kick': " + ", ".join(
        f"{p}:{h}hits/scan{s}{'*' if ru else ''}" for p, h, s, ru, ex, st in typed))
    q, r = query(idx24, {"text": "kick"}, 100.0)
    assert r["exact"] is True and r["scanned"] == 0, r
    assert paths_of(idx24, {"text": "kick"}) == expect_paths(["kick"])
    q, r = query(idx24, {"text": "kick one"}, 100.0)
    assert r["reused"] is True and r["scanned"] == len(expect_paths(["kick"])), r
    assert paths_of(idx24, {"text": "kick one"}) == expect_paths(["kick", "one"])
    q, r = query(idx24, {"text": "one kick"}, 100.0)
    assert r["exact"] is True and r["hits"] == len(expect_paths(["kick", "one"]))
    q, r = query(idx24, {"text": "kick", "type": "WAV", "kind": "SHOT"}, 100.0)
    assert r["reused"] is True and r["scanned"] == len(expect_paths(["kick"])), r
    assert paths_of(idx24, {"text": "kick", "type": "WAV", "kind": "SHOT"}) == expect_paths(["kick"], "WAV", None, "SHOT")
    q, r = query(idx24, {"text": "loop"}, 100.0)
    assert r["reused"] is False and r["scanned"] == nrows, r
    q, r = query(idx24, {"text": "kick", "category": "SNARE"}, 100.0)
    assert r["reused"] is False and r["scanned"] == nrows, r
    assert paths_of(idx24, {"text": "kick", "category": "SNARE"}) == expect_paths(["kick"], None, "SNARE")
    # Fresh kick snapshot, then add category and type as narrowings.
    q, r = query(idx24, {"text": "kick"}, 100.0)
    assert r["exact"] is False and r["reused"] is False and r["scanned"] == nrows, r
    q, r = query(idx24, {"text": "kick", "category": "KICK"}, 100.0)
    assert r["reused"] is True and r["scanned"] == len(expect_paths(["kick"])), r
    assert paths_of(idx24, {"text": "kick", "category": "KICK"}) == expect_paths(["kick"], None, "KICK")
    q, r = query(idx24, {"text": "kick", "category": "KICK", "type": "WAV"}, 100.0)
    assert r["reused"] is True and r["scanned"] == len(expect_paths(["kick"], None, "KICK")), r
    q, r = query(idx24, {"category": "SNARE"}, 100.0)
    assert r["scanned"] == nrows and r["reused"] is False
    base = r["hits"]
    q, r = query(idx24, {"category": "SNARE", "text": "loop"}, 100.0)
    assert r["reused"] is True and r["scanned"] == base, r
    assert paths_of(idx24, {"category": "SNARE", "text": "loop"}) == expect_paths(["loop"], None, "SNARE")
    # Narrowing from an unconstrained snapshot that includes directories skips them.
    H.clearSnapshots(idx24)
    q, r = query(idx24, "", 100.0)
    assert r["hits"] == nrows and r["reused"] is False
    q, r = query(idx24, {"text": "kick"}, 100.0)
    assert r["reused"] is True and r["exact"] is False and r["scanned"] == nrows, r
    assert paths_of(idx24, {"text": "kick"}) == expect_paths(["kick"])
    q, r = query(idx24, {"text": "kick", "category": "KICK"}, 100.0)
    assert r["reused"] is True and r["scanned"] == len(expect_paths(["kick"])), r
    # Snapshot ring keeps at most three; narrowing from an evicted snapshot falls back to full scan.
    assert H.snapshotCount(idx24) <= 3
    for token in ("clap", "hat", "vocal", "perc"):
        query(idx24, {"text": token}, 100.0)
    assert H.snapshotCount(idx24) == 3
    q, r = query(idx24, {"text": "snare"}, 100.0)
    assert r["exact"] is False and r["reused"] is False and r["scanned"] == nrows, r

    bench.log("[section] 24k single-frame query timing")
    for query_text in ("kick", "loop"):
        times = []
        hits_seen = None
        for _ in range(7):
            H.clearSnapshots(idx24)
            q = H.query(idx24, lf({"text": query_text}))
            a = time.perf_counter()
            stq, hits = H.stepQuery(idx24, q, H.now(), 6.0)
            times.append((time.perf_counter() - a) * 1000)
            assert stq == "done" and H.field(q, "complete"), (stq, hits)
            hits_seen = hits
        bench.log(f"[bench] 24k query '{query_text}': best={min(times):.2f}ms median={sorted(times)[3]:.2f}ms "
                  f"hits={hits_seen} steps=1")
        assert min(times) < 20.0, times
    q2 = H.query(idx24, lf({"category": "HATS", "text": "loop"}))
    st2, h2 = H.stepQuery(idx24, q2, H.now(), 6.0)
    assert H.field(q2, "complete") and h2 > 0 and len(H.qpage(q2, 0, 60)) > 0

    bench.log("[section] refresh diff, metadata reuse, stale verification, cancel")
    H.buildTree(3, 8, True)
    idx = new_index(True)
    assert drive(idx, 100.0)["status"] == "done"
    rv = lua_to_py(H.verifyDrive(idx, 100.0))
    assert rv["status"] == "clean" and stats(idx)["stale"] is False, rv

    def refresh_and_stats(idx, budget=100.0):
        before = H.metaCalls
        H.refresh(idx)
        rd = drive(idx, budget)
        d = stats(idx)
        d["metaDelta"] = H.metaCalls - before
        return rd, d

    old_dump = dump_all(idx)
    rd, st = refresh_and_stats(idx)
    assert rd["status"] == "done" and st["metaDelta"] == 0, st
    assert st["diff_added"] == 0 and st["diff_removed"] == 0 and st["diff_renamed"] == 0 and st["diff_moved"] == 0, st
    assert st["diff_reused"] == stats(idx)["files"], st
    assert dump_all(idx) == old_dump

    # Ignored entries on the mock disk never mark the index stale.
    H.diskAddFile(ROOT_PATH, "new_notes.txt")
    H.diskAddDir(ROOT_PATH, "peaks")
    H.diskAddFile(ROOT_PATH + "peaks/", "Ignored.wav")
    H.diskAddDir(ROOT_PATH, ".cache")
    H.diskAddFile(ROOT_PATH + ".cache/", "Ignored2.wav")
    assert lua_to_py(H.verifyDrive(idx))["status"] == "clean"

    H.diskAddFile(ROOT_PATH, "Kick_New.wav")
    rv = lua_to_py(H.verifyDrive(idx, 100.0))
    assert rv["status"] == "stale" and stats(idx)["stale"] is True, rv
    assert "C:/MockLib/Kick_New.wav" not in paths_of(idx, "")
    rd, st = refresh_and_stats(idx)
    assert rd["status"] == "done", rd
    assert st["diff_added"] == 1 and st["diff_removed"] == 0 and st["diff_renamed"] == 0 and st["diff_moved"] == 0, st
    assert st["metaDelta"] == 1, st
    assert st["stale"] is False and lua_to_py(H.verifyDrive(idx))["status"] == "clean"
    assert "C:/MockLib/Kick_New.wav" in paths_of(idx, {"text": "new"})

    H.diskRemoveFile(ROOT_PATH, "KickLoop.wav")
    rd, st = refresh_and_stats(idx)
    assert st["diff_removed"] == 1 and st["diff_added"] == 0 and st["diff_renamed"] == 0 and st["diff_moved"] == 0, st
    assert "C:/MockLib/KickLoop.wav" not in paths_of(idx, "")

    H.diskRenameFile(ROOT_PATH, "Snare_2.wav", "Snare_2_Renamed.wav")
    rd, st = refresh_and_stats(idx)
    assert st["diff_renamed"] == 1 and st["diff_added"] == 0 and st["diff_removed"] == 0 and st["diff_moved"] == 0, st
    assert st["metaDelta"] == 1, st
    assert "C:/MockLib/Snare_2_Renamed.wav" in paths_of(idx, "")
    assert "C:/MockLib/Snare_2.wav" not in paths_of(idx, "")

    H.diskRemoveFile(ROOT_PATH + "alpha/", "Kick_Alpha.wav")
    H.diskAddFile(ROOT_PATH + "Zeta/", "Kick_Alpha.wav")
    rd, st = refresh_and_stats(idx)
    assert st["diff_moved"] == 1 and st["diff_added"] == 0 and st["diff_removed"] == 0 and st["diff_renamed"] == 0, st
    assert "C:/MockLib/Zeta/Kick_Alpha.wav" in paths_of(idx, {"text": "alpha"})
    assert "C:/MockLib/alpha/Kick_Alpha.wav" not in paths_of(idx, "")

    H.diskAddDir(ROOT_PATH, "NewPack")
    H.diskAddFile(ROOT_PATH + "NewPack/", "Kick_Pack.wav")
    H.diskRemoveDir(ROOT_PATH, "Empty Dir")
    rd, st = refresh_and_stats(idx)
    assert st["diff_added"] == 1 and st["diff_dirsAdded"] == 1 and st["diff_dirsRemoved"] == 1, st
    assert st["diff_removed"] == 0 and st["diff_renamed"] == 0 and st["diff_moved"] == 0, st
    assert st["metaDelta"] == 1, st
    assert "C:/MockLib/NewPack/Kick_Pack.wav" in paths_of(idx, "")
    assert "C:/MockLib/NewPack/" in paths_of(idx, "")
    assert "C:/MockLib/Empty Dir/" not in paths_of(idx, "")
    # Refreshed index equals a from-scratch build of the same mock disk.
    idx_fresh = new_index(True)
    drive(idx_fresh, 100.0)
    assert dump_all(idx) == dump_all(idx_fresh), "refresh result differs from a fresh build"

    # Cancel a refresh: old committed rows stay intact.
    idx_c = new_index(False)
    drive(idx_c, 5.0)
    before_paths = paths_of(idx_c, "")
    H.diskAddFile(ROOT_PATH, "Kick_Cancel.wav")
    H.refresh(idx_c)
    H.step(idx_c, H.now() - 1, 0.0001)
    H.cancel(idx_c)
    assert stats(idx_c)["state"] == "cancelled"
    assert H.step(idx_c, H.now(), 5.0) == "cancelled"
    assert H.step(idx_c, H.now(), 5.0) == "idle"
    assert paths_of(idx_c, "") == before_paths
    assert "C:/MockLib/Kick_Cancel.wav" not in paths_of(idx_c, "")
    assert drive(idx_c, 5.0)["status"] == "done"
    assert "C:/MockLib/Kick_Cancel.wav" in paths_of(idx_c, {"text": "cancel"})

    bench.log("[section] slow metadata framing, generations, stale queries, cancel query")
    H.buildTree(3, 8, True)
    H.metaSpin = 400000
    idx_s = new_index(True)
    rd = lua_to_py(H.drive(idx_s, 4.0))
    bench.log(f"[bench] slow-metadata scan: frames={rd['steps']} maxFrame={rd['maxFrame']*1000:.2f}ms "
              f"total={rd['total']*1000:.1f}ms")
    assert rd["status"] == "done" and rd["steps"] > 1 and rd["maxFrame"] * 1000 < 30, rd
    H.metaSpin = 0
    before = H.metaCalls
    H.refresh(idx_s)
    rd = lua_to_py(H.drive(idx_s, 4.0))
    assert rd["status"] == "done" and H.metaCalls == before, (H.metaCalls, before)

    idx_g = new_index(False)
    drive(idx_g, 5.0)
    qa = H.query(idx_g, lf({"text": "kick"}))
    q_step(idx_g, qa, 0.0001)
    qb = H.query(idx_g, lf({"text": "snare"}))
    assert q_step(idx_g, qa, 5.0) == "stale"
    assert H.field(qa, "stale") is True and len(H.qpage(qa, 0, 10)) == 0
    assert len(H.qids(qa, 0, 10)) == 0
    q_step(idx_g, qb, 5.0)
    assert H.field(qb, "stale") is False
    # Commit new index data: live queries become stale, snapshots are dropped.
    q_live = H.query(idx_g, lf({"text": "snare"}))
    q_step(idx_g, q_live, 0.0001)
    assert H.field(q_live, "stale") is False
    H.diskAddFile(ROOT_PATH, "Kick_Gen.wav")
    H.refresh(idx_g)
    drive(idx_g, 100.0)
    assert q_step(idx_g, q_live, 5.0) == "stale"
    assert len(H.qpage(q_live, 0, 10)) == 0
    assert H.snapshotCount(idx_g) == 0
    q, r = query(idx_g, {"text": "kick"}, 100.0)
    assert r["reused"] is False and r["scanned"] == stats(idx_g)["rows"]
    qx = H.query(idx_g, lf({"text": "loop"}))
    q_step(idx_g, qx, 0.0001)
    H.cancelQuery(idx_g, qx)
    assert H.field(qx, "stale") is True and q_step(idx_g, qx, 5.0) == "stale"
    # Cancel on a fresh initial scan: rows stay empty and a new scan succeeds.
    H.buildTree(600, 20, True)
    idx_new = new_index(False)
    H.start(idx_new)
    H.step(idx_new, H.now() - 1, 0.0001)
    assert stats(idx_new)["rows"] == 0 and stats(idx_new)["state"] == "scanning"
    H.cancel(idx_new)
    assert stats(idx_new)["rows"] == 0 and stats(idx_new)["state"] == "cancelled"
    assert H.step(idx_new, H.now(), 5.0) == "cancelled"
    assert H.step(idx_new, H.now(), 5.0) == "idle"
    assert drive(idx_new, 5.0)["status"] == "done"
    assert stats(idx_new)["rows"] > 10000
    # Partial query results are usable prefixes; supersede and commit discard them.
    qp = H.query(idx_new, lf({"text": "kick"}))
    stp = "scanning"
    for _ in range(80):
        stp = q_step(idx_new, qp, 0.0001, H.now() - 1)
        if stp != "scanning" or H.field(qp, "hits") > 0:
            break
    assert stp == "scanning" and H.field(qp, "complete") is False
    part_hits = H.field(qp, "hits")
    assert part_hits >= 1
    part_page = H.qpage(qp, 0, 20)
    assert len(part_page) == min(20, part_hits)
    assert H.field(H.qat(qp, 1), "path") == H.field(H.qat(qp, 1), "path")
    qp2 = H.query(idx_new, lf({"text": "kick loop"}))
    assert H.field(qp2, "reused") is False  # incomplete queries leave no snapshot
    assert q_step(idx_new, qp, 5.0) == "stale"
    assert len(H.qpage(qp, 0, 20)) == 0
    q_step(idx_new, qp2, 5.0)
    assert H.field(qp2, "stale") is False and H.field(qp2, "complete") is True
    qp3 = H.query(idx_new, lf({"text": "snare"}))
    assert q_step(idx_new, qp3, 0.0001, H.now() - 1) == "scanning"
    gen_before = stats(idx_new)["generation"]
    H.diskAddFile(ROOT_PATH, "Kick_Late.wav")
    H.refresh(idx_new)
    rd = drive(idx_new, 5.0)
    assert rd["status"] == "done" and stats(idx_new)["generation"] == gen_before + 1
    assert q_step(idx_new, qp3, 5.0) == "stale" and len(H.qpage(qp3, 0, 10)) == 0
    assert H.snapshotCount(idx_new) == 0
    # Cancelling a refresh keeps old rows and leaves a scanning query usable.
    H.diskAddFile(ROOT_PATH, "Kick_Late2.wav")
    qp4 = H.query(idx_new, lf({"text": "kick"}))
    assert q_step(idx_new, qp4, 0.0001, H.now() - 1) == "scanning"
    H.refresh(idx_new)
    H.step(idx_new, H.now() - 1, 0.0001)
    H.cancel(idx_new)
    assert H.step(idx_new, H.now(), 5.0) == "cancelled"
    assert H.field(qp4, "stale") is False
    assert q_step(idx_new, qp4, 5.0) == "done" and H.field(qp4, "complete") is True
    assert "C:/MockLib/Kick_Late2.wav" not in [r["path"] for r in rows_of(idx_new, {"text": "late2"})[0]]
    H.refresh(idx_new)
    rd = drive(idx_new, 5.0)
    assert rd["status"] == "done" and stats(idx_new)["generation"] == gen_before + 2
    assert "C:/MockLib/Kick_Late2.wav" in [r["path"] for r in rows_of(idx_new, {"text": "late2"})[0]]

    bench.log("[section] cache round trip, chunked IO, corruption, version mismatch")
    H.buildTree(3, 8, True)
    src_idx = new_index(True)
    drive(src_idx, 100.0)
    src_dump = dump_all(src_idx)
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td) / "sample_index_v1_test.tsv"
        ok, err = H.save(src_idx, cache.as_posix())
        assert ok, err
        assert not Path(str(cache) + ".tmp").exists()
        assert os.listdir(td) == [cache.name]
        loaded = new_index(False)
        ok, err = H.load(loaded, cache.as_posix())
        assert ok, err
        assert dump_all(loaded) == src_dump
        stl = stats(loaded)
        assert stl["rows"] == stats(src_idx)["rows"] and stl["generation"] >= 1
        lq = paths_of(loaded, {"text": "bass", "bpmMin": 128, "bpmMax": 128})
        assert lq == paths_of(src_idx, {"text": "bass", "bpmMin": 128, "bpmMax": 128}) and lq
        # Overwrite an existing cache file (Windows-safe replacement path).
        ok, err = H.save(src_idx, cache.as_posix())
        assert ok, err
        assert os.listdir(td) == [cache.name]
        weird = rows_of(loaded, {"text": "weird"})[0]
        assert len(weird) == 1 and weird[0]["name"] == "Weird\tName #1.wav"
        assert any("深夜" in r["name"] for r in rows_of(loaded, {"text": "深夜"})[0])
        # Cancelling a save removes its temporary file and creates no cache.
        cancel_path = Path(td) / "cancelled.tsv"
        cancel_tmp = Path(str(cancel_path) + ".tmp")
        ok, err = H.saveStart(src_idx, cancel_path.as_posix())
        assert ok, err
        assert cancel_tmp.exists() and not cancel_path.exists()
        H.cancel(src_idx)
        assert not cancel_tmp.exists() and not cancel_path.exists()
        # Deleting the cache never touches the source tree; live and rebuilt data remain.
        os.remove(cache)
        assert H.dumpTree() != ""
        assert dump_all(loaded) == src_dump
        rebuilt = new_index(True)
        drive(rebuilt, 100.0)
        assert dump_all(rebuilt) == src_dump

        ok, err = H.save(src_idx, cache.as_posix())
        assert ok
        raw = cache.read_bytes()

        # The writer includes the newline, the reader appends it to the CRC.
        # Verify v1 with an independent implementation and every byte tail.
        payload, trailer = raw.split(b"\nrows\n", 1)[1].rsplit(b"end\t", 1)
        assert int(trailer.split(b"\t")[1], 16) == zlib.crc32(payload)
        assert {len(line) % 4 for line in payload.splitlines()} == set(range(4))

        # The one-directory cache must switch correctly at both ends of a
        # run, including repeated relative names and Windows separators.
        win = "D:\\采样\\"
        tree = rt.table_from({
            win: {"files": ["0.wav", "zz.wav"], "dirs": ["A", "深夜"]},
            win + "A\\": {"files": ["a.wav", "b.wav", "z.wav"], "dirs": []},
            win + "深夜\\": {"files": ["a.wav", "c.wav", "d.wav"], "dirs": []},
        }, recursive=True)
        windows = H.newIndexAt(win, tree, False)
        drive(windows)
        wpath = (Path(td) / "windows.tsv").as_posix()
        assert H.save(windows, wpath)[0]
        reread = H.newIndexAt(win, tree, False)
        assert H.load(reread, wpath)[0]
        assert dump_all(reread) == dump_all(windows)
        assert stats(reread)["files"] == 8

        def try_load(name, data):
            p = Path(td) / name
            p.write_bytes(data)
            target = new_index(False)
            ok, err = H.load(target, p.as_posix())
            assert not ok, (name, "unexpected success")
            return err, target

        lines = raw.split(b"\n")
        # The row checksum does not cover the directory prefix in the header.
        # A wrong count here silently skips files in constrained searches.
        header = next(l for l in lines if l.startswith(b"counts\t"))
        n, d, f = (int(k.split(b"=")[1]) for k in header.split(b"\t")[1:])
        for dc, fc in ((d+1, f), (d+1, f-1), (d-1, f+1)):
            updated = b"counts\trows=%d\tdirs=%d\tfiles=%d" % (n, dc, fc)
            err, _ = try_load("count.tsv", raw.replace(header, updated, 1))
            assert err == "count", err
        row_i = next(i for i, l in enumerate(lines) if l.startswith(b"F\t"))
        bad = bytearray(raw)
        idx_byte = raw.index(lines[row_i]) + len(lines[row_i]) // 2
        bad[idx_byte] = ord("Z") if bad[idx_byte] != ord("Z") else ord("Y")
        err, _ = try_load("corrupt.tsv", bytes(bad))
        assert err in ("corrupt", "count"), err
        err, _ = try_load("trunc.tsv", raw[: len(raw) // 2])
        assert err in ("truncated", "corrupt"), err
        err, _ = try_load("extra.tsv", raw + b"F\tjunk\n")
        assert err in ("corrupt", "format", "count"), err
        err, _ = try_load("magic.tsv", b"NOTANINDEX\t1\n" + raw.split(b"\n", 1)[1])
        assert err == "format", err
        err, _ = try_load("version.tsv", raw.replace(b"MARINESAMPLEINDEX\t1\n", b"MARINESAMPLEINDEX\t9\n", 1))
        assert err == "version", err
        err, _ = try_load("schema.tsv", raw.replace(b"schema\t1\n", b"schema\t2\n", 1))
        assert err == "schema", err
        # Root mismatch: same cache opened by an index for another library root.
        idx_other = H.newIndexAt("D:/Other/", rt.eval("{}"), False)
        ok, err = H.load(idx_other, cache.as_posix())
        assert not ok and err == "root", err
        other_idx = new_index(False)
        ok, err = H.load(other_idx, (Path(td) / "nope.tsv").as_posix())
        assert not ok and err == "missing", err

        # A failed load keeps previous committed rows and a rebuild recovers.
        survivor = new_index(True)
        drive(survivor, 100.0)
        surv_dump = dump_all(survivor)
        ok, err = H.load(survivor, (Path(td) / "corrupt.tsv").as_posix())
        assert not ok and err in ("corrupt", "count")
        assert dump_all(survivor) == surv_dump, "failed cache load must not damage live rows"
        H.start(survivor)
        assert drive(survivor, 100.0)["status"] == "done"
        ok, err = H.load(survivor, (Path(td) / "version.tsv").as_posix())
        assert not ok and err == "version"
    bench.log("[info] cache corruption/version/root/truncation fallbacks verified")

    # --- chunked save/load of the 24k index ---
    H.buildTree(1200, 20, True)
    idx24b = new_index(False)
    drive(idx24b, 5.0)
    with tempfile.TemporaryDirectory() as td2:
        cache2 = Path(td2) / "idx24.tsv"
        a = time.perf_counter()
        ok, err = H.saveStart(idx24b, cache2.as_posix())
        assert ok, err
        save_frames, save_max = 0, 0.0
        while True:
            t = time.perf_counter()
            status, prog, serr = H.saveProgress(idx24b, H.now(), 3.0)
            dt = time.perf_counter() - t
            save_max = max(save_max, dt)
            save_frames += 1
            assert status != "error", serr
            if status == "done":
                break
        save_total = (time.perf_counter() - a) * 1000
        assert os.listdir(td2) == [cache2.name], os.listdir(td2)
        size = cache2.stat().st_size
        bench.log(f"[bench] cache24k save: frames={save_frames} maxFrame={save_max*1000:.2f}ms "
                  f"total={save_total:.1f}ms size={size/1048576:.2f}MB")
        assert save_frames > 1 and save_max * 1000 < 40

        idx_load = new_index(False)
        a = time.perf_counter()
        ok, err = H.loadStart(idx_load, cache2.as_posix())
        assert ok, err
        load_frames, load_max = 0, 0.0
        while True:
            t = time.perf_counter()
            status, prog = H.loadProgress(idx_load, H.now(), 3.0)
            dt = time.perf_counter() - t
            load_max = max(load_max, dt)
            load_frames += 1
            if status == "error":
                raise AssertionError(prog)
            if status == "done":
                break
        load_total = (time.perf_counter() - a) * 1000
        bench.log(f"[bench] cache24k load: frames={load_frames} maxFrame={load_max*1000:.2f}ms "
                  f"total={load_total:.1f}ms")
        assert load_frames > 1 and load_max * 1000 < 40, (load_frames, load_max)
        stl2 = stats(idx_load)
        assert stl2["rows"] == stats(idx24b)["rows"] and stl2["state"] == "done" and not stl2["limited"]
        assert dump_all(idx_load) == dump_all(idx24b)
        assert paths_of(idx_load, {"text": "kick loop"}) == paths_of(idx24b, {"text": "kick loop"})
        q, r = query(idx_load, {"text": "bass loop"}, 6.0)
        assert r["status"] == "done" and r["hits"] > 0

    limited = new_index(False, 1)
    drive(limited, 100.0)
    assert stats(limited)["limited"]
    with tempfile.TemporaryDirectory() as td3:
        cache3 = Path(td3) / "limited.tsv"
        ok, err = H.save(limited, cache3.as_posix())
        assert ok, err
        lim2 = new_index(False)
        ok, err = H.load(lim2, cache3.as_posix())
        assert ok, err
        sl = stats(lim2)
        assert sl["limited"] is True and sl["limitReason"] == "depth" and sl["partial"] is True, sl
        assert dump_all(lim2) == dump_all(limited)

    bench.log("[section] 150k benchmark: build, query slices, narrowing, memory")
    H.buildTree(7500, 20, False)
    assert sum(1 for l in H.dumpTree().split("\n") if l.startswith("F\t")) == 150000
    base_mem = H.memKB()
    idx150 = new_index(False)
    rb = drive(idx150, 5.0)
    st150 = stats(idx150)
    after_mem = H.memKB()
    assert rb["status"] == "done" and st150["rows"] == 157500, (st150["rows"], rb["status"])
    assert st150["files"] == 150000 and st150["dirs"] == 7500, (st150["files"], st150["dirs"])
    bench.log(f"[bench] build150k: rows={st150['rows']} dirs={st150['dirs']} files={st150['files']} "
              f"frames={rb['steps']} maxFrame={rb['maxFrame']*1000:.2f}ms total={rb['total']*1000:.0f}ms")
    bench.log(f"[bench] memory150k: stats.bytes={st150['bytes']/1048576:.2f}MB "
              f"index_lua_delta={(after_mem-base_mem)/1024:.2f}MB")
    assert rb["maxFrame"] * 1000 < 30, rb
    assert st150["bytes"] < 80 * 1048576, st150["bytes"]

    q = H.query(idx150, lf({"text": "bass loop"}))
    frame_times = []
    first_hits = 0
    first_page_len = 0
    while True:
        t = time.perf_counter()
        stq, hits = H.stepQuery(idx150, q, H.now(), 6.0)
        dt = (time.perf_counter() - t) * 1000
        frame_times.append(dt)
        if len(frame_times) == 1:
            first_hits = hits
            page = H.qpage(q, 0, 60)
            first_page_len = len(page)
            assert first_page_len > 0 and first_hits > 0, "first slice must produce visible rows"
        if stq != "scanning":
            assert stq == "done"
            break
        if len(frame_times) > 20:
            raise AssertionError("too many query slices")
    total_ms = sum(frame_times)
    hits150 = H.field(q, "hits")
    assert H.field(q, "complete") and hits150 > 0
    bench.log(f"[bench] 150k full query 'bass loop': hits={hits150} slices={len(frame_times)} "
              f"maxFrame={max(frame_times):.2f}ms total={total_ms:.2f}ms firstHits={first_hits}")
    assert len(frame_times) <= 5, frame_times
    assert max(frame_times) < 30, frame_times
    first_row = H.qat(q, 1)
    assert H.field(H.rowAt(idx150, H.field(first_row, "index")), "path") == H.field(first_row, "path")

    qb = H.query(idx150, lf({"text": "bass"}))
    tb = time.perf_counter()
    stb = q_step(idx150, qb, 6.0)
    while stb == "scanning":
        stb = q_step(idx150, qb, 6.0)
    base_ms = (time.perf_counter() - tb) * 1000
    base_hits = H.field(qb, "hits")

    qn = H.query(idx150, lf({"text": "bass 128"}))
    tn = time.perf_counter()
    stn = q_step(idx150, qn, 6.0)
    while stn == "scanning":
        stn = q_step(idx150, qn, 6.0)
    narrow_ms = (time.perf_counter() - tn) * 1000
    assert H.field(qn, "complete") and H.field(qn, "reused") is True and H.field(qn, "exact") is False
    assert H.field(qn, "scanned") == base_hits, (H.field(qn, "scanned"), base_hits)
    narrow_hits = H.field(qn, "hits")
    narrow_dump = H.qDump(qn, 0, 200)
    assert 0 < narrow_hits < hits150
    bench.log(f"[bench] 150k narrow 'bass'->'bass 128': baseHits={base_hits} baseScanned={H.field(qb, 'scanned')} "
              f"narrowScanned={H.field(qn, 'scanned')} narrowHits={narrow_hits} baseFull={base_ms:.2f}ms narrow={narrow_ms:.2f}ms")

    # Force a full scan of the same result to prove the narrowed answer matches.
    H.clearSnapshots(idx150)
    qf = H.query(idx150, lf({"text": "bass 128"}))
    stf = q_step(idx150, qf, 6.0)
    while stf == "scanning":
        stf = q_step(idx150, qf, 6.0)
    assert H.field(qf, "reused") is False and H.field(qf, "hits") == narrow_hits and H.field(qf, "scanned") == 157500
    assert H.qDump(qf, 0, 200) == narrow_dump

    # Appending one character inside a token narrows from the previous candidates.
    qa1 = H.query(idx150, lf({"text": "bass loo"}))
    sta = q_step(idx150, qa1, 6.0)
    while sta == "scanning":
        sta = q_step(idx150, qa1, 6.0)
    a1_hits = H.field(qa1, "hits")
    qa2 = H.query(idx150, lf({"text": "bass loop"}))
    ta = time.perf_counter()
    sta = q_step(idx150, qa2, 6.0)
    while sta == "scanning":
        sta = q_step(idx150, qa2, 6.0)
    append_ms = (time.perf_counter() - ta) * 1000
    assert H.field(qa2, "reused") is True and H.field(qa2, "exact") is False
    assert H.field(qa2, "scanned") == a1_hits and H.field(qa2, "hits") == hits150
    bench.log(f"[bench] 150k append char 'bass loo'->'bass loop': scanned={H.field(qa2, 'scanned')} of 157500, {append_ms:.2f}ms")

    qs = H.query(idx150, lf({"text": "k"}))
    t = time.perf_counter()
    sts, hs = H.stepQuery(idx150, qs, H.now(), 6.0)
    first_slice_ms = (time.perf_counter() - t) * 1000
    assert sts == "done" or hs > 0
    bench.log(f"[bench] 150k query 'k' first slice: hits={hs} status={sts} time={first_slice_ms:.2f}ms")

    qz = H.query(idx150, lf({"text": "qqqzzz"}))
    sz = q_step(idx150, qz, 6.0)
    while sz == "scanning":
        sz = q_step(idx150, qz, 6.0)
    assert H.field(qz, "hits") == 0
    qz2 = H.query(idx150, lf({"text": "qqqzzz more"}))
    assert H.field(qz2, "complete") is True and H.field(qz2, "hits") == 0 and H.field(qz2, "reused") is True
    assert len(H.qpage(qz2, 0, 10)) == 0

    bench.log("[section] multi-word paste, typing and reordered queries")
    # Omitting any word admits at least one wrong file. A cold paste must
    # agree with a query narrowed from a prior search or typed one word at a time.
    clean, wet = "Bass_Loop_128_Clean.wav", "Bass_Loop_128_Wet.wav"
    names = [wet, "Bass_Shot_128_Clean.wav", "Bass_Loop_112_Clean.wav",
             "Snare_Loop_128_Clean.wav", clean]
    tree = rt.table_from({
        ROOT_PATH: {"files": names, "dirs": ["Vocal_Loop", "Kick_One_Shot"]},
        ROOT_PATH + "Vocal_Loop/": {"files": ["Take.wav"], "dirs": []},
        ROOT_PATH + "Kick_One_Shot/": {"files": ["Take.wav"], "dirs": []},
    }, recursive=True)
    idx_words = H.newIndexAt(ROOT_PATH, tree, False)
    assert drive(idx_words, 5.0)["status"] == "done"
    # Identical names share text processing, but never inherit each
    # other's folder classification or searchable path.
    takes, _ = rows_of(idx_words, "take")
    assert [(r["rel"], r["category"], r["kind"]) for r in takes] == [
        ("Kick_One_Shot/", "KICK", "SHOT"), ("Vocal_Loop/", "VOCAL", "LOOP")]
    assert paths_of(idx_words, "vocal loop take") == [ROOT_PATH + "Vocal_Loop/Take.wav"]
    for text, expected in (("bass loop 128", [clean, wet]), ("bass loop 128 clean", [clean])):
        tokens = text.split()
        H.clearSnapshots(idx_words)
        cold, info = rows_of(idx_words, text)
        assert not info["reused"] and [row["name"] for row in cold] == expected
        reverse = " ".join(reversed(tokens)).upper()
        same, info = rows_of(idx_words, reverse + " BASS")
        assert info["exact"] and not info["scanned"] and same == cold
        H.clearSnapshots(idx_words)
        _, base = query(idx_words, "bass")
        narrowed, info = rows_of(idx_words, reverse)
        assert info["reused"] and info["scanned"] == base["hits"] and narrowed == cold
        H.clearSnapshots(idx_words)
        for length in range(1, len(tokens)+1):
            typed, info = rows_of(idx_words, " ".join(tokens[:length]))
            assert info["reused"] == (length > 1)
        assert typed == cold

    bench.log("[section] all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
