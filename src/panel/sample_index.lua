--[[
Marine Pocket Stage · sample library index engine (standalone, pure Lua 5.4)

D01 core engine.  No host API, graphics or third-party search library is used:
the caller injects directory enumeration, an optional clock and optional
metadata extraction.  The engine never opens audio files and never decodes
samples; during scans it only calls the injected callbacks.  The only file I/O
is the explicit, versioned cache file at a caller-supplied path.

Loading
-------
    local mod = dofile("src/panel/sample_index.lua")   -- or require / load
    local idx = mod.new(root, {
      list     = function(dir) return files, dirs end,  -- name arrays; dir ends with sep
      clock    = function() return seconds end,          -- optional, default os.clock
      metadata = function(name, dir, rel)                -- optional L01 metadata
                   return {bpm=, key=, bars=, conf=, src=} or nil end,
      sep      = "/",                                    -- optional, detected from root
      maxDepth = nil, maxDirs = nil, maxRows = nil,      -- nil = unlimited (default)
    })
    mod.reaperLister(r) returns a list callback for 0-based EnumerateFiles /
    EnumerateSubdirectories so integration stays small.

    Row fields kept in SoA arrays (display order is computed once at build):
      name, rel, type ("DIR" or upper-case extension), category, kind,
      search = words(rel) .. words(name), optional metadata bpm / key / bars /
      conf / src.  Paths are reconstructed as root .. rel .. name (+ sep for
      directories).  Display order: directories first, then files; each group
      sorted by natural(name), then name, then rel (same comparator family as
      library.lua nextEntry, made total for a flattened tree).  Queries never
      sort.  Directory rows therefore occupy indices 1..stats().dirs and file
      rows follow, so a constrained scan can skip the directory block.

Scan / refresh state machine
----------------------------
    idx:start(opts)     -- full build (visible limits can be overridden per call)
    idx:refresh(opts)   -- rebuild against the committed rows: keeps metadata
                        -- for unchanged rel/name keys and reports a diff
    idx:step(now, budgetMs) -> status, progress   -- now from the same clock
        status: "scanning" while work remains, otherwise "done" or "limited"
        once; later calls return "idle" ("cancelled" once after cancel).
        state is exposed through idx:stats().
    idx:cancel()        -- aborts any scan / cache IO / verification.  The last
                        committed rows and queries stay valid.
    idx:verify()        -- start a framed re-listing check; drive with
    idx:stepVerify(now, budgetMs) -> "verifying" | "stale" | "clean" | "idle"
        Sets idx.stale / stats().staleInfo when the mock or real disk differs.
        refresh() / start() clear stale on commit.
    idx:isStale()
    idx:close()         -- alias of cancel for symmetry

  Ignore rules match library.lua: entries whose name starts with "." are
  skipped (files and directories), directories named "peaks" in any case are
  skipped, only audio extensions are indexed (peaks.wav and similar files stay
  visible).  Limits are explicit and visible (stats().limited, limitReason =
  "depth"|"dirs"|"rows", partial=true); default limits are unlimited, so the
  old implicit 16-level / 16000-directory / 150000-row caps are gone.
  maxDepth counts root as depth 0: a directory at depth N is descended when
  N <= maxDepth.  maxDirs caps listed directories (root included).  maxRows
  stops the scan once that many rows were added.

Query state machine
-------------------
    filter = nil | "text" | {
      text=, type=, category=, kind=,             -- text tokens AND, order free
      bpmMin=, bpmMax=, barsMin=, barsMax=,        -- inclusive numeric ranges
      key=,                                        -- case-insensitive match
      includeUnknown=false,                        -- keep rows lacking metadata
    }
    q = idx:query(filter)          -- starts a query and supersedes older active ones
    idx:stepQuery(q, now, budgetMs) -> "scanning"|"done"|"stale", hits
    q:count() / q:ids(offset, limit) / q:page(offset, limit) / q:at(k)
        offset is 0-based, q:at is 1-based.  q.hits is the live count,
        q.total the final count, q.complete / q.scanned / q.reused / q.exact.
        Row tables from page/at: {index, name, path, dir, type, category,
        kind, rel, search, bpm, key, bars, conf, src} (same fields library.lua
        uses).  Results are ordered by the index display order, so partial
        hits from a scanning query are always a prefix of the final result.
    idx:cancelQuery(q)

  Text is normalised through words(): case-insensitive, separators and runs
  of whitespace collapse (U+3000 and NBSP count as whitespace), multi-word is
  AND, order free, substring match against the precomputed search string.
  Directory rows are returned only when no text/type/category/kind/metadata
  constraint is active.  Metadata range/key filters exclude unknown rows
  unless includeUnknown is set.

  Incremental narrowing: when the new filter only narrows a completed
  snapshot (index generation unchanged, every old token is a substring of a
  new token, type/category/kind/key equal or newly added, ranges inside the
  old range, unknown handling not widened), the query scans only the previous
  candidate list.  An identical canonical filter returns the snapshot with
  zero scanned rows.  Anything else falls back to a full scan.  The engine
  keeps the three most recent snapshots (mod.MAX_SNAPSHOTS); the S03/L02 UI
  can rely on generation + stale flags to discard late results.

Cache file (versioned, TSV lines, escaped fields, CRC32 trailer)
---------------------------------------------------------------
    idx:save(path) / idx:load(path)              -- single shot
    idx:saveStart(path) -> true|nil, err
    idx:saveProgress(now, budgetMs) -> "writing"|"done"|"error", progress, err
    idx:loadStart(path) -> true|nil, err
    idx:loadProgress(now, budgetMs) -> "loading"|"done"|"error", value
        "loading" value = parsed/expected; "done" value = row count;
        "error" value = err code ("format","version","schema","root",
        "truncated","corrupt","count","open","write","rename","missing").
    Writes go to <path>.tmp and are renamed over the target only after the
    trailer is flushed; on Windows an existing target is removed first because
    os.rename does not overwrite.  Deleting the cache never affects the source
    tree or favourites.  A failed load leaves committed rows untouched so the
    caller can rebuild with idx:start().  Corrupt rows, truncation, trailing
    data, wrong magic/version/schema/root all fail cleanly.  Rows are stored in
    display order, so loading does not sort; parsing, CRC32 and commit are
    chunked by budgetMs.  `limited` and its reason are preserved.

Stats
-----
    idx:stats() -> {state, rows, dirs, files, listed, limited, limitReason,
      partial, bytes, generation, dataVersion, stale, staleInfo, scanning,
      saving, loading, verifying, progress, queued, scanMs, diff, limits,
      cacheError}.  `bytes` is a conservative estimate of the SoA storage;
      `diff` is the last refresh result {reused, added, removed, renamed,
      moved, dirsAdded, dirsRemoved} (best effort pairing for moves/renames).
]]

local M = {}

M.MAGIC = "MARINESAMPLEINDEX"
M.VERSION = 1
M.SCHEMA = 1
M.MAX_SNAPSHOTS = 3

local floor, min, max = math.floor, math.min, math.max
local type, tostring, tonumber, pairs, ipairs, error, pcall =
      type, tostring, tonumber, pairs, ipairs, error, pcall
local sfind, ssub, slower, sgsub, sformat, srep, sbyte = string.find, string.sub, string.lower, string.gsub, string.format, string.rep, string.byte
local tsort, tremove, tconcat = table.sort, table.remove, table.concat
local sbytef = sbyte

local EMPTY = {}

local RUN_CHUNK = 1024
local FILE_CHUNK = 128
local DIR_CHUNK = 64
local EMIT_CHUNK = 2048
local PREP_CHUNK = 4096
local VERIFY_CHUNK = 4096
local Q_CHUNK = 512
local SAVE_CHUNK = 256
local LOAD_CHUNK = 256
local ROW_ARRAY_BYTES = 11 * 16   -- 11 SoA slots per row
local STR_HEADER = 26             -- approximate Lua string overhead

-- ---------------------------------------------------------------------------
-- Pure helpers (same vocabulary as library.lua)
-- ---------------------------------------------------------------------------
local AUDIO = {wav = true, wave = true, flac = true, aif = true, aiff = true, mp3 = true, ogg = true,
               opus = true, m4a = true, wv = true, caf = true, mp2 = true, w64 = true}
local EXT_UPPER = {}
for ext in pairs(AUDIO) do EXT_UPPER[ext] = string.upper(ext) end
M.audio = AUDIO

local CATEGORIES = {
  {"KICK", "底鼓", "kick kicks kickdrum bassdrum bd"},
  {"SNARE", "军鼓", "snare snares clapsnare snareclap rim rimshot sd"},
  {"CLAP", "拍手", "clap clapshot claps handclap handclaps"},
  {"HATS", "踩镲 / 镲片", "hat hats hh hihats hihat chh ohh cymbal cymbals crash crashes ride rides shaker shakers"},
  {"PERC", "打击乐 / 鼓组", "perc percussion percs tom toms drum drums fill fills drumloop drumloops"},
  {"808", "808", "808 808s"},
  {"BASS", "贝斯", "bass basses sub subs reese growl growls wobble"},
  {"VOCAL", "人声", "vocal vocals vox voice voices chant chants adlib adlibs acapella"},
  {"FX", "效果 / 过渡", "fx sfx impact impacts riser risers sweep sweeps downlifter uplifter transition transitions whoosh noise atmosphere ambience reverse"},
  {"FOLEY", "拟音 / 环境", "foley field texture textures glitch glitches"},
  {"SYNTH", "合成器 / 旋律", "synth synths arp arps pluck plucks pad pads lead leads chord chords melody melodic keys piano brass strings guitar flute"},
  {"OTHER", "未识别", ""},
}
M.categories = CATEGORIES
local TAGS = {}
for _, cat in ipairs(CATEGORIES) do
  for word in cat[3]:gmatch("%S+") do TAGS[word] = cat[1] end
end

-- Lower-case, turn separators (including full-width space and NBSP) into
-- single spaces.  Kept byte-compatible with library.lua words().
function M.words(s)
  s = tostring(s or "")
  if sfind(s, "\227\128\128", 1, true) then s = sgsub(s, "\227\128\128", " ") end
  if sfind(s, "\194\160", 1, true) then s = sgsub(s, "\194\160", " ") end
  return (sgsub(slower(s), "[_%s%-%./\\%(%)%[%],]+", " "))
end

local function padDigits(n)
  return srep("0", max(0, 8 - #n)) .. n
end

function M.natural(s)
  return (sgsub(slower(s), "%d+", padDigits))
end

function M.classify(s)
  local fallback
  local pos, len = 1, #s
  while pos <= len do
    local a, b = sfind(s, "%S+", pos)
    if not a then break end
    local word = ssub(s, a, b)
    local tag = TAGS[word]
    if not tag then
      local stripped = sgsub(word, "%d+$", "")
      if stripped ~= word then tag = TAGS[stripped] end
    end
    if tag == "PERC" and (word == "drum" or word == "drums") then fallback = tag
    elseif tag then return tag end
    pos = b + 1
  end
  return fallback
end

function M.kind(s)
  if sfind(s, "one shot", 1, true) or sfind(s, "oneshot", 1, true) then return "SHOT" end
  if sfind(s, "loop", 1, true) then return "LOOP" end
end

function M.isAudioName(name)
  local ext = name and name:match("%.([^.]+)$")
  return ext ~= nil and AUDIO[slower(ext)] == true
end

-- Suggested cache file name (caller chooses the directory).
function M.cacheName(root)
  local h = 2166136261
  local s = tostring(root or "")
  for i = 1, #s do
    h = ((h ~ sbyte(s, i)) * 16777619) & 0xFFFFFFFF
  end
  return "sample_index_v" .. tostring(M.VERSION) .. "_" .. sformat("%08x", h) .. ".tsv"
end

-- Adapter for a 0-based EnumerateFiles / EnumerateSubdirectories host table
-- (for example the REAPER API table): returns files, dirs name arrays.
function M.reaperLister(host)
  return function(dir)
    local files, dirs = {}, {}
    local i = 0
    while true do
      local name = host.EnumerateFiles(dir, i)
      if not name then break end
      files[#files + 1] = name
      i = i + 1
    end
    i = 0
    while true do
      local name = host.EnumerateSubdirectories(dir, i)
      if not name then break end
      dirs[#dirs + 1] = name
      i = i + 1
    end
    return files, dirs
  end
end

-- ---------------------------------------------------------------------------
-- Cache encoding helpers
-- ---------------------------------------------------------------------------
local ESC_MAP = {["\\"] = "\\\\", ["\t"] = "\\t", ["\r"] = "\\r", ["\n"] = "\\n"}
local UNESC_MAP = {["\\"] = "\\", t = "\t", r = "\r", n = "\n"}

local function esc(s)
  return (sgsub(tostring(s or ""), "[\\\t\r\n]", ESC_MAP))
end

local function unesc(s)
  if not sfind(s, "\\", 1, true) then return s end
  return (sgsub(s, "\\(.)", function(c) return UNESC_MAP[c] or c end))
end

local function splitTabs(line)
  local out, pos, n = {}, 1, 0
  while true do
    local i = sfind(line, "\t", pos, true)
    if not i then out[n + 1] = ssub(line, pos); break end
    out[n + 1] = ssub(line, pos, i - 1)
    n = n + 1
    pos = i + 1
  end
  return out
end

local CRC_TABLE
local function crcUpdate(crc, s)
  local t = CRC_TABLE
  if not t then
    t = {}
    for i = 0, 255 do
      local c = i
      for _ = 1, 8 do
        if (c & 1) == 1 then c = 0xEDB88320 ~ (c >> 1) else c = c >> 1 end
      end
      t[i] = c
    end
    CRC_TABLE = t
  end
  crc = crc ~ 0xFFFFFFFF
  for i = 1, #s do
    crc = t[(crc ~ sbytef(s, i)) & 0xFF] ~ (crc >> 8)
  end
  return crc ~ 0xFFFFFFFF
end

-- ---------------------------------------------------------------------------
-- Filter handling
-- ---------------------------------------------------------------------------
local function normalizeFilter(f)
  if f == nil then f = {}
  elseif type(f) == "string" then f = {text = f}
  elseif type(f) ~= "table" then error("sample_index: filter must be a string or table") end
  local nf = {}
  local toks = {}
  local text = f.text or f.query or ""
  for w in M.words(text):gmatch("%S+") do toks[#toks + 1] = w end
  if #toks > 1 then
    -- Order-free AND and duplicate-free canonical token list so that
    -- "kick one" and "one kick" hit the same snapshot.
    tsort(toks)
    local k = 1
    for i = 2, #toks do
      if toks[i] ~= toks[k] then k = k + 1; toks[k] = toks[i] end
    end
    for i = k + 1, #toks do toks[i] = nil end
  end
  nf.toks = toks
  nf.type = f.type and f.type ~= "" and string.upper(tostring(f.type)) or nil
  nf.category = f.category and f.category ~= "" and string.upper(tostring(f.category)) or nil
  nf.kind = f.kind and f.kind ~= "" and string.upper(tostring(f.kind)) or nil
  nf.key = (f.key ~= nil and tostring(f.key) ~= "" and slower(tostring(f.key))) or nil
  nf.bpmMin = tonumber(f.bpmMin)
  nf.bpmMax = tonumber(f.bpmMax)
  nf.barsMin = tonumber(f.barsMin)
  nf.barsMax = tonumber(f.barsMax)
  nf.includeUnknown = f.includeUnknown == true
  return nf
end

-- True when the filter excludes directory rows and every constrained row is a file.
local function filterConstrained(f)
  return #f.toks > 0 or f.type ~= nil or f.category ~= nil or f.kind ~= nil or
         f.key ~= nil or f.bpmMin ~= nil or f.bpmMax ~= nil or f.barsMin ~= nil or f.barsMax ~= nil
end

local function filterEqual(a, b)
  if a.type ~= b.type or a.category ~= b.category or a.kind ~= b.kind or a.key ~= b.key then return false end
  if a.bpmMin ~= b.bpmMin or a.bpmMax ~= b.bpmMax or a.barsMin ~= b.barsMin or a.barsMax ~= b.barsMax then return false end
  if a.includeUnknown ~= b.includeUnknown then return false end
  local at, bt = a.toks, b.toks
  if #at ~= #bt then return false end
  for i = 1, #at do if at[i] ~= bt[i] then return false end end
  return true
end

-- True when every row that matches `nf` must also match `old` (candidate superset).
local function canNarrow(old, nf)
  if old.type and old.type ~= nf.type then return false end
  if old.category and old.category ~= nf.category then return false end
  if old.kind and old.kind ~= nf.kind then return false end
  if old.key and old.key ~= nf.key then return false end
  if old.bpmMin and (not nf.bpmMin or nf.bpmMin < old.bpmMin) then return false end
  if old.bpmMax and (not nf.bpmMax or nf.bpmMax > old.bpmMax) then return false end
  if old.barsMin and (not nf.barsMin or nf.barsMin < old.barsMin) then return false end
  if old.barsMax and (not nf.barsMax or nf.barsMax > old.barsMax) then return false end
  if old.includeUnknown == false and nf.includeUnknown and
     (old.bpmMin or old.bpmMax or old.barsMin or old.barsMax or old.key) then
    return false
  end
  local nt = nf.toks
  local nn = #nt
  for i = 1, #old.toks do
    local ot = old.toks[i]
    local covered = false
    for j = 1, nn do
      if sfind(nt[j], ot, 1, true) then covered = true; break end
    end
    if not covered then return false end
  end
  return true
end

-- ---------------------------------------------------------------------------
-- Query object
-- ---------------------------------------------------------------------------
local Query = {}
Query.__index = Query

function Query:count() return self.hits end

function Query:ids(offset, limit)
  if self.stale or self.hits == 0 then return {} end
  offset = offset or 0
  if offset < 0 then offset = 0 end
  limit = limit or 50
  if limit < 0 then limit = 0 end
  local last = min(self.hits, offset + limit)
  local out, k = {}, 0
  local cands = self.cands
  for i = offset + 1, last do
    k = k + 1
    out[k] = cands[i]
  end
  return out
end

function Query:page(offset, limit)
  local ids = self:ids(offset, limit)
  local out = {}
  local idx = self.idx
  for k = 1, #ids do out[k] = idx:row(ids[k]) end
  return out
end

function Query:at(k)
  if self.stale or not k or k < 1 or k > self.hits then return nil end
  return self.idx:row(self.cands[k])
end

-- ---------------------------------------------------------------------------
-- Index object
-- ---------------------------------------------------------------------------
local Index = {}
Index.__index = Index

local function progressOf(self, build)
  local phase = build.phase
  if phase == "mergeDir" or phase == "mergeFile" then
    return min(1, build.outN / max(1, build.rawN))
  elseif phase == "scan" then
    local pending = build.qtail - build.qhead + 1
    if build.job then pending = pending + 1 end
    local done = build.dirsListed
    return done / max(1, done + pending)
  end
  return 0
end

local function mergeLimits(defaults, opts)
  if not opts then
    return {maxDepth = defaults.maxDepth, maxDirs = defaults.maxDirs, maxRows = defaults.maxRows}
  end
  return {
    maxDepth = opts.maxDepth ~= nil and opts.maxDepth or defaults.maxDepth,
    maxDirs = opts.maxDirs ~= nil and opts.maxDirs or defaults.maxDirs,
    maxRows = opts.maxRows ~= nil and opts.maxRows or defaults.maxRows,
  }
end

function M.new(root, opts)
  if type(root) ~= "string" or root == "" then error("sample_index: root path required") end
  opts = opts or {}
  if type(opts.list) ~= "function" then error("sample_index: opts.list(dir) is required") end
  local sep = opts.sep
  if not sep or sep == "" then
    sep = sfind(root, "\\", 1, true) and "\\" or "/"
  end
  local normRoot = (sgsub(root, "[/\\]+$", "")) .. sep
  return setmetatable({
    root = normRoot, sep = sep,
    list = opts.list,
    metadata = opts.metadata,
    clock = opts.clock or os.clock,
    limits = {maxDepth = opts.maxDepth, maxDirs = opts.maxDirs, maxRows = opts.maxRows},
    rows = nil, n = 0, dirs = 0, files = 0, listed = 0, bytes = 0,
    limited = false, limitReason = nil,
    generation = 0, dataVersion = 0, buildGen = 0,
    state = "idle", stale = false, staleInfo = nil, lastDiff = nil, loadError = nil,
    snapshots = {}, queries = {}, queryGeneration = 0,
    build = nil, save = nil, load = nil, v = nil,
  }, Index)
end

function Index:row(i)
  local rows = self.rows
  if not rows or not i or i < 1 or i > self.n then return nil end
  local name = rows.name[i]
  local rel = rows.rel[i]
  local ty = rows.type[i]
  local dir = ty == "DIR"
  local path = self.root .. rel .. name
  if dir then path = path .. self.sep end
  return {
    index = i, name = name, path = path, dir = dir, type = ty,
    category = rows.cat[i], kind = rows.kind[i], rel = rel, search = rows.search[i],
    bpm = rows.bpm[i], key = rows.key[i], bars = rows.bars[i],
    conf = rows.conf[i], src = rows.src[i],
  }
end

function Index:isStale() return self.stale == true end
function Index:snapshotCount() return #self.snapshots end
function Index:clearSnapshots() self.snapshots = {} end

-- ---------------------------------------------------------------------------
-- Build: prep / scan / heap-merge phases
-- ---------------------------------------------------------------------------
local function addFileRow(self, build, job, name)
  if ssub(name, 1, 1) == "." then return end
  local ext = name:match("%.([^.]+)$")
  if not ext then return end
  ext = slower(ext)
  if not AUDIO[ext] then return end
  local limits = build.limits
  if limits.maxRows and build.rawN >= limits.maxRows then
    build.limited, build.reason, build.stop = true, "rows", true
    return
  end
  local raw = build.raw
  local ri = build.rawN + 1
  local rel = job.rel
  local reused = false
  if build.refresh then
    local oi = build.oldMap[rel .. "\0" .. name]
    if oi and build.oldType[oi] ~= "DIR" then
      reused = true
      raw.name[ri] = name
      raw.rel[ri] = rel
      raw.type[ri] = build.oldType[oi]
      raw.cat[ri] = build.oldCat[oi]
      raw.kind[ri] = build.oldKind[oi]
      raw.search[ri] = build.oldSearch[oi]
      raw.bpm[ri] = build.oldBpm[oi]
      raw.key[ri] = build.oldKey[oi]
      raw.bars[ri] = build.oldBars[oi]
      raw.conf[ri] = build.oldConf[oi]
      raw.src[ri] = build.oldSrc[oi]
      raw.sort[ri] = M.natural(name)
      build.diff.reused = build.diff.reused + 1
      build.reusedByRel[rel] = (build.reusedByRel[rel] or 0) + 1
    end
  end
  if not reused then
    local s = M.words(name)
    raw.name[ri] = name
    raw.rel[ri] = rel
    raw.type[ri] = EXT_UPPER[ext]
    raw.cat[ri] = M.classify(s) or job.cat or "OTHER"
    raw.kind[ri] = M.kind(s) or job.kind
    raw.search[ri] = job.prefix .. s
    raw.sort[ri] = M.natural(name)
    if self.metadata then
      local md = self.metadata(name, job.path, rel)
      if type(md) == "table" then
        raw.bpm[ri] = tonumber(md.bpm)
        raw.key[ri] = md.key ~= nil and tostring(md.key) or nil
        raw.bars[ri] = tonumber(md.bars)
        raw.conf[ri] = tonumber(md.conf)
        raw.src[ri] = tonumber(md.src)
      end
    end
    if build.refresh then
      local oldRel = build.oldByName[name]
      if oldRel then
        build.diff.moved = build.diff.moved + 1
        build.movedOutByRel[oldRel] = (build.movedOutByRel[oldRel] or 0) + 1
      else
        build.diff.addedTotal = build.diff.addedTotal + 1
        build.addedByRel[rel] = (build.addedByRel[rel] or 0) + 1
      end
    end
  end
  build.rawN = ri
  local fb = build.fileBuf
  fb[#fb + 1] = ri
  if #fb >= RUN_CHUNK then
    tsort(fb, build.less)
    build.fileRuns[#build.fileRuns + 1] = fb
    build.fileBuf = {}
  end
end

local function prepStep(self, build, deadline)
  local old, oldN = build.old, build.oldN
  local p = build.prepPos
  local oldRel, oldName, oldType = old.rel, old.name, old.type
  local oldMap, oldByName, oldRelCount = build.oldMap, build.oldByName, build.oldRelCount
  while p <= oldN do
    local lim = min(oldN, p + PREP_CHUNK - 1)
    while p <= lim do
      local rel, name = oldRel[p], oldName[p]
      oldMap[rel .. "\0" .. name] = p
      if oldType[p] == "DIR" then
        build.oldDirCount = build.oldDirCount + 1
      else
        build.oldFileCount = build.oldFileCount + 1
        if oldByName[name] == nil then oldByName[name] = rel end
        oldRelCount[rel] = (oldRelCount[rel] or 0) + 1
      end
      p = p + 1
    end
    if self.clock() >= deadline then
      build.prepPos = p
      return false
    end
  end
  build.prepPos = p
  return true
end

local function scanStep(self, build, deadline)
  local raw = build.raw
  local clock = self.clock
  local sep = build.sep
  while true do
    if build.stop then return "done" end
    local job = build.job
    if not job then
      local qhead = build.qhead
      if qhead > build.qtail then return "done" end
      local e = build.queue[qhead]
      build.queue[qhead] = nil
      build.qhead = qhead + 1
      local files, dirs = self.list(e.path)
      build.dirsListed = build.dirsListed + 1
      if e.depth > build.maxDepthSeen then build.maxDepthSeen = e.depth end
      files = files or EMPTY
      dirs = dirs or EMPTY
      job = {path = e.path, rel = e.rel, prefix = e.prefix, depth = e.depth, cat = e.cat, kind = e.kind,
             files = files, nfiles = #files, dirs = dirs, ndirs = #dirs, di = 1, fi = 1}
      build.job = job
    end
    if job.di <= job.ndirs then
      local lim = min(job.ndirs, job.di + DIR_CHUNK - 1)
      while job.di <= lim do
        local name = job.dirs[job.di]
        job.di = job.di + 1
        if ssub(name, 1, 1) ~= "." and slower(name) ~= "peaks" then
          local limits = build.limits
          if limits.maxRows and build.rawN >= limits.maxRows then
            build.limited, build.reason, build.stop = true, "rows", true
            break
          end
          local ri = build.rawN + 1
          build.rawN = ri
          raw.name[ri] = name
          raw.rel[ri] = job.rel
          raw.type[ri] = "DIR"
          raw.sort[ri] = M.natural(name)
          local db = build.dirBuf
          db[#db + 1] = ri
          if #db >= RUN_CHUNK then
            tsort(db, build.less)
            build.dirRuns[#build.dirRuns + 1] = db
            build.dirBuf = {}
          end
          if build.refresh then
            local oi = build.oldMap[job.rel .. "\0" .. name]
            if oi and build.oldType[oi] == "DIR" then
              build.matchedDirs = build.matchedDirs + 1
            else
              build.diff.dirsAdded = build.diff.dirsAdded + 1
            end
          end
          local childDepth = job.depth + 1
          local blocked = false
          if limits.maxDepth and childDepth > limits.maxDepth then
            build.limited = true
            build.reason = build.reason or "depth"
            blocked = true
          elseif limits.maxDirs and build.dirsListed + (build.qtail - build.qhead + 1) >= limits.maxDirs then
            build.limited = true
            build.reason = build.reason or "dirs"
            blocked = true
          end
          if not blocked then
            local childRel = job.rel .. name .. sep
            build.byteSum = build.byteSum + STR_HEADER + #childRel
            local group = M.words(name)
            build.qtail = build.qtail + 1
            build.queue[build.qtail] = {
              path = job.path .. name .. sep,
              rel = childRel,
              prefix = M.words(childRel),
              depth = childDepth,
              cat = job.cat or M.classify(group),
              kind = M.kind(group) or job.kind,
            }
          end
        end
      end
      if build.stop then return "done" end
      if clock() >= deadline then return "scanning" end
    elseif job.fi <= job.nfiles then
      local lim = min(job.nfiles, job.fi + FILE_CHUNK - 1)
      while job.fi <= lim do
        local name = job.files[job.fi]
        job.fi = job.fi + 1
        addFileRow(self, build, job, name)
        if build.stop then break end
      end
      if build.stop then return "done" end
      if clock() >= deadline then return "scanning" end
    else
      build.job = nil
      if clock() >= deadline then return "scanning" end
    end
  end
end

local function flushScan(self, build)
  local db, fb = build.dirBuf, build.fileBuf
  if #db > 0 then tsort(db, build.less); build.dirRuns[#build.dirRuns + 1] = db end
  build.dirBuf = {}
  if #fb > 0 then tsort(fb, build.less); build.fileRuns[#build.fileRuns + 1] = fb end
  build.fileBuf = {}
  build.queue = {}
  build.job = nil
end

local function heapInit(build, runs)
  local hr, hp, hk = {}, {}, {}
  local n = 0
  local less = build.less
  for r = 1, #runs do
    local run = runs[r]
    if #run > 0 then
      n = n + 1
      hr[n], hp[n], hk[n] = run, 1, run[1]
      local k = n
      while k > 1 do
        local p = k >> 1
        if less(hk[k], hk[p]) then
          hr[k], hr[p] = hr[p], hr[k]
          hp[k], hp[p] = hp[p], hp[k]
          hk[k], hk[p] = hk[p], hk[k]
          k = p
        else break end
      end
    end
  end
  build.hr, build.hp, build.hk, build.hn = hr, hp, hk, n
end

local function mergeStep(self, build, deadline)
  local hn = build.hn
  if hn == 0 then return true end
  local hr, hp, hk, less = build.hr, build.hp, build.hk, build.less
  local raw, final = build.raw, build.final
  local rn, rr, rt, rc, rk, rs = raw.name, raw.rel, raw.type, raw.cat, raw.kind, raw.search
  local rb, rky, rba, rcf, rsc = raw.bpm, raw.key, raw.bars, raw.conf, raw.src
  local fn, fr, ft, fc, fk, fs = final.name, final.rel, final.type, final.cat, final.kind, final.search
  local fb, fky, fba, fcf, fsc = final.bpm, final.key, final.bars, final.conf, final.src
  local n = build.outN
  local files, dirs = build.outFiles, build.outDirs
  local byteSum = build.byteSum
  local clock = self.clock
  local processed = 0
  while hn > 0 do
    local ri = hk[1]
    local run = hr[1]
    local pos = hp[1] + 1
    if pos <= #run then
      hp[1] = pos
      hk[1] = run[pos]
    else
      hr[1], hp[1], hk[1] = hr[hn], hp[hn], hk[hn]
      hr[hn], hp[hn], hk[hn] = nil, nil, nil
      hn = hn - 1
    end
    if hn > 0 then
      local k = 1
      while true do
        local l = k << 1
        if l > hn then break end
        local c = l
        local r = l + 1
        if r <= hn and less(hk[r], hk[l]) then c = r end
        if less(hk[c], hk[k]) then
          hr[k], hr[c] = hr[c], hr[k]
          hp[k], hp[c] = hp[c], hp[k]
          hk[k], hk[c] = hk[c], hk[k]
          k = c
        else break end
      end
    end
    n = n + 1
    local nm, ty = rn[ri], rt[ri]
    fn[n] = nm
    fr[n] = rr[ri]
    ft[n] = ty
    fc[n] = rc[ri]
    fk[n] = rk[ri]
    fs[n] = rs[ri]
    fb[n] = rb[ri]
    fky[n] = rky[ri]
    fba[n] = rba[ri]
    fcf[n] = rcf[ri]
    fsc[n] = rsc[ri]
    if ty == "DIR" then
      dirs = dirs + 1
      byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm
    else
      files = files + 1
      local sr = rs[ri]
      byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm + STR_HEADER + #sr
      local ky = rky[ri]
      if ky then byteSum = byteSum + STR_HEADER + #ky end
    end
    processed = processed + 1
    if processed >= EMIT_CHUNK then
      processed = 0
      if clock() >= deadline then
        build.outN, build.outFiles, build.outDirs, build.byteSum, build.hn = n, files, dirs, byteSum, hn
        return false
      end
    end
  end
  build.outN, build.outFiles, build.outDirs, build.byteSum, build.hn = n, files, dirs, byteSum, 0
  return true
end

function Index:_beginBuild(refresh, opts)
  if self.saveOp then
    local s = self.saveOp
    self.saveOp = nil
    if s.fh then pcall(s.fh.close, s.fh) end
    if s.tmp then os.remove(s.tmp) end
  end
  if self.loadOp then
    local l = self.loadOp
    self.loadOp = nil
    if l.fh then pcall(l.fh.close, l.fh) end
  end
  self.verifyOp = nil
  local raw = {name = {}, rel = {}, type = {}, cat = {}, kind = {}, search = {}, bpm = {}, key = {}, bars = {}, conf = {}, src = {}, sort = {}}
  local final = {name = {}, rel = {}, type = {}, cat = {}, kind = {}, search = {}, bpm = {}, key = {}, bars = {}, conf = {}, src = {}}
  local doRefresh = refresh == true and self.rows ~= nil
  local build = {
    phase = doRefresh and "prep" or "scan",
    refresh = doRefresh,
    old = doRefresh and self.rows or nil,
    oldN = doRefresh and self.n or 0,
    limits = mergeLimits(self.limits, opts),
    sep = self.sep,
    raw = raw, final = final, rawN = 0, outN = 0, outFiles = 0, outDirs = 0, byteSum = 0,
    queue = {}, qhead = 1, qtail = 1, job = nil,
    dirsListed = 0, maxDepthSeen = 0,
    dirRuns = {}, fileRuns = {}, dirBuf = {}, fileBuf = {},
    limited = false, reason = nil, stop = false,
    prepPos = 1,
  }
  build.queue[1] = {path = self.root, rel = "", prefix = "", depth = 0, cat = nil, kind = nil}
  build.less = function(a, b)
    local sa, sb = raw.sort[a], raw.sort[b]
    if sa ~= sb then return sa < sb end
    local na, nb = raw.name[a], raw.name[b]
    if na ~= nb then return na < nb end
    return raw.rel[a] < raw.rel[b]
  end
  if doRefresh then
    local old = self.rows
    build.oldType, build.oldCat, build.oldKind = old.type, old.cat, old.kind
    build.oldSearch, build.oldBpm, build.oldKey = old.search, old.bpm, old.key
    build.oldBars, build.oldConf, build.oldSrc = old.bars, old.conf, old.src
    build.oldMap = {}
    build.oldByName = {}
    build.oldRelCount = {}
    build.oldFileCount, build.oldDirCount, build.matchedDirs = 0, 0, 0
    build.reusedByRel, build.movedOutByRel, build.addedByRel = {}, {}, {}
    build.diff = {reused = 0, added = 0, removed = 0, renamed = 0, moved = 0, addedTotal = 0, dirsAdded = 0, dirsRemoved = 0}
  end
  self.buildGen = self.buildGen + 1
  build.id = self.buildGen
  build.startedAt = self.clock()
  self.build = build
  self.state = "scanning"
  return self
end

function Index:start(opts)
  return self:_beginBuild(false, opts)
end

function Index:refresh(opts)
  return self:_beginBuild(true, opts)
end

function Index:cancel()
  if self.build then
    self.build = nil
    self.state = "cancelled"
  end
  if self.saveOp then
    local s = self.saveOp
    self.saveOp = nil
    if s.fh then pcall(s.fh.close, s.fh) end
    if s.tmp then os.remove(s.tmp) end
  end
  if self.loadOp then
    local l = self.loadOp
    self.loadOp = nil
    if l.fh then pcall(l.fh.close, l.fh) end
  end
  self.verifyOp = nil
end

function Index:close() self:cancel() end

function Index:step(now, budgetMs)
  local build = self.build
  if not build then
    if self.state == "cancelled" then
      self.state = "idle"
      return "cancelled", 0
    end
    if self.state == "done" or self.state == "limited" then return "idle", 1 end
    return "idle", 0
  end
  local clock = self.clock
  now = now or clock()
  local budget = budgetMs or 5
  if budget < 0 then budget = 0 end
  local deadline = now + budget / 1000
  while true do
    local phase = build.phase
    if phase == "prep" then
      if not prepStep(self, build, deadline) then return "scanning", 0 end
      build.phase = "scan"
    elseif phase == "scan" then
      local res = scanStep(self, build, deadline)
      if res == "scanning" then return "scanning", progressOf(self, build) end
      flushScan(self, build)
      heapInit(build, build.dirRuns)
      build.dirRuns = nil
      build.phase = "mergeDir"
    elseif phase == "mergeDir" then
      if not mergeStep(self, build, deadline) then return "scanning", progressOf(self, build) end
      heapInit(build, build.fileRuns)
      build.fileRuns = nil
      build.phase = "mergeFile"
    elseif phase == "mergeFile" then
      if not mergeStep(self, build, deadline) then return "scanning", progressOf(self, build) end
      local status = self:_commitBuild(build)
      return status, 1
    end
  end
end

function Index:_commitBuild(build)
  local n = build.outN
  if build.refresh then
    local diff = build.diff
    local renamed = 0
    for rel, cnt in pairs(build.addedByRel) do
      local surplus = (build.oldRelCount[rel] or 0) - (build.reusedByRel[rel] or 0) - (build.movedOutByRel[rel] or 0)
      if surplus > 0 then renamed = renamed + min(cnt, surplus) end
    end
    diff.renamed = renamed
    diff.added = diff.addedTotal - renamed
    if diff.added < 0 then diff.added = 0 end
    local removed = build.oldFileCount - diff.reused - diff.moved - renamed
    if removed < 0 then removed = 0 end
    diff.removed = removed
    local dirsRemoved = build.oldDirCount - build.matchedDirs
    if dirsRemoved < 0 then dirsRemoved = 0 end
    diff.dirsRemoved = dirsRemoved
    diff.addedTotal = nil
    self.lastDiff = diff
  else
    self.lastDiff = nil
  end
  self.rows = build.final
  self.n = n
  self.dirs = build.outDirs
  self.files = build.outFiles
  self.bytes = build.byteSum
  self.listed = build.dirsListed
  self.limited = build.limited == true
  self.limitReason = build.reason
  self.generation = self.generation + 1
  self.dataVersion = self.dataVersion + 1
  self.stale = false
  self.staleInfo = nil
  self.scanMs = (self.clock() - build.startedAt) * 1000
  self.snapshots = {}
  for i = 1, #self.queries do
    local q = self.queries[i]
    q.stale, q.state, q.staleReason = true, "stale", "generation"
  end
  self.queries = {}
  self.build = nil
  self.state = self.limited and "limited" or "done"
  return self.state
end

-- ---------------------------------------------------------------------------
-- Query engine
-- ---------------------------------------------------------------------------
function Index:_pushSnapshot(q)
  if q.stale then return end
  local snaps = self.snapshots
  snaps[#snaps + 1] = {
    cands = q.cands, n = q.hits, filter = q.filter,
    hasDirs = not filterConstrained(q.filter),
    generation = q.generation, dataVersion = q.dataVersion,
  }
  if #snaps > M.MAX_SNAPSHOTS then tremove(snaps, 1) end
end

function Index:query(filter)
  local nf = normalizeFilter(filter)
  for i = 1, #self.queries do
    local q = self.queries[i]
    q.stale, q.state, q.staleReason = true, "stale", "superseded"
  end
  self.queries = {}
  self.queryGeneration = self.queryGeneration + 1
  local q = setmetatable({
    idx = self, filter = nf, generation = self.generation, dataVersion = self.dataVersion,
    queryGen = self.queryGeneration,
    hits = 0, total = 0, scanned = 0, complete = false, state = "scanning", stale = false,
    reused = false, exact = false, baseSize = 0,
    cands = {}, nextPos = 1, base = nil, baseN = 0, sourceN = 0,
  }, Query)
  self.queries[1] = q
  local n = self.rows and self.n or 0
  if n == 0 then
    q.complete, q.total, q.state = true, 0, "done"
    return q
  end
  local snaps = self.snapshots
  local best, bestN, exactSnap = nil, nil, nil
  for i = #snaps, 1, -1 do
    local s = snaps[i]
    if s.generation == self.generation and s.dataVersion == self.dataVersion then
      if filterEqual(s.filter, nf) then
        exactSnap = s
        break
      end
      if canNarrow(s.filter, nf) and (not best or s.n < bestN) then
        best, bestN = s, s.n
      end
    end
  end
  if exactSnap then
    q.cands = exactSnap.cands
    q.hits, q.total = exactSnap.n, exactSnap.n
    q.complete, q.state, q.exact, q.reused, q.baseSize = true, "done", true, true, exactSnap.n
    return q
  end
  if best then
    q.base = best.cands
    q.baseN, q.sourceN = best.n, best.n
    q.reused, q.baseSize = true, best.n
    q.baseHasDirs = best.hasDirs
    if best.n == 0 then
      q.complete, q.total, q.state = true, 0, "done"
      self:_pushSnapshot(q)
      return q
    end
  else
    q.sourceN = n
  end
  return q
end

function Index:stepQuery(q, now, budgetMs)
  if q.stale then return "stale", q.hits end
  if q.complete then return "done", q.hits end
  if q.generation ~= self.generation or q.dataVersion ~= self.dataVersion then
    q.stale, q.state, q.staleReason = true, "stale", "generation"
    return "stale", q.hits
  end
  local rows = self.rows
  if not rows or self.n == 0 then
    q.complete, q.total, q.state = true, q.hits, "done"
    return "done", q.hits
  end
  local clock = self.clock
  now = now or clock()
  local budget = budgetMs or 6
  if budget < 0 then budget = 0 end
  local deadline = now + budget / 1000
  local f = q.filter
  local types, cats, kinds, searches = rows.type, rows.cat, rows.kind, rows.search
  local bpms, keys, barss = rows.bpm, rows.key, rows.bars
  local toks = f.toks
  local nt = #toks
  local ftype, fcat, fkind, fkey = f.type, f.category, f.kind, f.key
  local bmin, bmax, rmin, rmax = f.bpmMin, f.bpmMax, f.barsMin, f.barsMax
  local inc = f.includeUnknown
  local mdFilter = fkey ~= nil or bmin ~= nil or bmax ~= nil or rmin ~= nil or rmax ~= nil
  local simple = ftype == nil and fcat == nil and fkind == nil and not mdFilter
  local base, sourceN = q.base, q.sourceN
  local startPos = q.nextPos
  local pos = startPos
  local cands = q.cands
  local hits = q.hits
  local dirsCount = self.dirs or 0
  local chunk = Q_CHUNK
  if pos <= sourceN then
    if simple and nt == 0 then
      -- Unconstrained: every row (directories included) in display order.
      while pos <= sourceN do
        local chunkEnd = min(sourceN, pos + chunk - 1)
        local k = hits
        if base then
          local b = base
          for i = pos, chunkEnd do k = k + 1; cands[k] = b[i] end
        else
          for i = pos, chunkEnd do k = k + 1; cands[k] = i end
        end
        hits = k
        pos = chunkEnd + 1
        if clock() >= deadline then break end
      end
    elseif simple and base then
      -- Incremental narrowing over the previous candidate list.
      local b, sr = base, searches
      local t1, t2 = toks[1], toks[2]
      local i, k = pos, hits
      if nt == 1 then
        if q.baseHasDirs then
          while i <= sourceN do
            local chunkEnd = min(sourceN, i + chunk - 1)
            while i <= chunkEnd do
              local ri = b[i]
              if ri > dirsCount and sfind(sr[ri], t1, 1, true) then k = k + 1; cands[k] = ri end
              i = i + 1
            end
            if clock() >= deadline then break end
          end
        else
          while i <= sourceN do
            local chunkEnd = min(sourceN, i + chunk - 1)
            while i <= chunkEnd do
              local ri = b[i]
              if sfind(sr[ri], t1, 1, true) then k = k + 1; cands[k] = ri end
              i = i + 1
            end
            if clock() >= deadline then break end
          end
        end
      else
        if q.baseHasDirs then
          while i <= sourceN do
            local chunkEnd = min(sourceN, i + chunk - 1)
            while i <= chunkEnd do
              local ri = b[i]
              if ri > dirsCount then
                local s = sr[ri]
                if sfind(s, t1, 1, true) and sfind(s, t2, 1, true) then k = k + 1; cands[k] = ri end
              end
              i = i + 1
            end
            if clock() >= deadline then break end
          end
        else
          while i <= sourceN do
            local chunkEnd = min(sourceN, i + chunk - 1)
            while i <= chunkEnd do
              local ri = b[i]
              local s = sr[ri]
              if sfind(s, t1, 1, true) and sfind(s, t2, 1, true) then k = k + 1; cands[k] = ri end
              i = i + 1
            end
            if clock() >= deadline then break end
          end
        end
      end
      pos, hits = i, k
    elseif simple then
      -- Full scan for one or two text tokens. Directories occupy indices
      -- 1..dirsCount and never match a constrained filter, so skip them.
      if pos <= dirsCount then pos = dirsCount + 1 end
      local sr = searches
      local i, k = pos, hits
      if nt == 1 then
        local t1 = toks[1]
        while i <= sourceN do
          local chunkEnd = min(sourceN, i + chunk - 1)
          while i <= chunkEnd do
            if sfind(sr[i], t1, 1, true) then k = k + 1; cands[k] = i end
            i = i + 1
          end
          if clock() >= deadline then break end
        end
      else
        local t1, t2 = toks[1], toks[2]
        while i <= sourceN do
          local chunkEnd = min(sourceN, i + chunk - 1)
          while i <= chunkEnd do
            local s = sr[i]
            if sfind(s, t1, 1, true) and sfind(s, t2, 1, true) then k = k + 1; cands[k] = i end
            i = i + 1
          end
          if clock() >= deadline then break end
        end
      end
      pos, hits = i, k
    else
      -- General path: type / category / kind / metadata filters or 3+ tokens.
      if not base and pos <= dirsCount then pos = dirsCount + 1 end
      local constrained = nt > 0 or not simple
      local i, k = pos, hits
      while i <= sourceN do
        local chunkEnd = min(sourceN, i + chunk - 1)
        while i <= chunkEnd do
          local ri = base and base[i] or i
          local ok = true
          if ri <= dirsCount then
            if constrained then ok = false end
          else
            local ty = types[ri]
            if nt > 0 then
              local s = searches[ri]
              for j = 1, nt do
                if not sfind(s, toks[j], 1, true) then ok = false; break end
              end
            end
            if ok and ftype ~= nil and ty ~= ftype then ok = false end
            if ok and fcat ~= nil and cats[ri] ~= fcat then ok = false end
            if ok and fkind ~= nil and kinds[ri] ~= fkind then ok = false end
            if ok and mdFilter then
              if bmin ~= nil or bmax ~= nil then
                local v = bpms[ri]
                if v == nil then
                  if not inc then ok = false end
                elseif (bmin ~= nil and v < bmin) or (bmax ~= nil and v > bmax) then
                  ok = false
                end
              end
              if ok and (rmin ~= nil or rmax ~= nil) then
                local v = barss[ri]
                if v == nil then
                  if not inc then ok = false end
                elseif (rmin ~= nil and v < rmin) or (rmax ~= nil and v > rmax) then
                  ok = false
                end
              end
              if ok and fkey ~= nil then
                local v = keys[ri]
                if v == nil then
                  if not inc then ok = false end
                elseif slower(v) ~= fkey then
                  ok = false
                end
              end
            end
          end
          if ok then k = k + 1; cands[k] = ri end
          i = i + 1
        end
        if clock() >= deadline then break end
      end
      pos, hits = i, k
    end
  end
  q.nextPos, q.hits, q.total = pos, hits, hits
  q.scanned = q.scanned + (pos - startPos)
  if pos > sourceN then
    q.complete, q.state = true, "done"
    self:_pushSnapshot(q)
    return "done", hits
  end
  return "scanning", hits
end
function Index:cancelQuery(q)
  if not q then return end
  q.stale, q.state, q.staleReason = true, "stale", "cancelled"
  local list = self.queries
  for i = #list, 1, -1 do
    if list[i] == q then tremove(list, i) end
  end
end

-- ---------------------------------------------------------------------------
-- Disk change verification (framed re-listing, never modifies rows)
-- ---------------------------------------------------------------------------
function Index:verify()
  if not self.rows then return nil, "empty" end
  if self.build or self.saveOp or self.loadOp then return nil, "busy" end
  local v = {phase = "prep", p = 1, map = {}, queue = {}, qhead = 1, qtail = 1, extra = 0, matched = 0}
  v.queue[1] = {path = self.root, rel = ""}
  self.verifyOp = v
  return true
end

function Index:stepVerify(now, budgetMs)
  local v = self.verifyOp
  if not v then return "idle" end
  local clock = self.clock
  now = now or clock()
  local budget = budgetMs or 5
  if budget < 0 then budget = 0 end
  local deadline = now + budget / 1000
  local sep = self.sep
  while true do
    if v.phase == "prep" then
      local rows, n = self.rows, self.n
      local p = v.p
      local rels, names = rows.rel, rows.name
      while p <= n do
        local lim = min(n, p + VERIFY_CHUNK - 1)
        while p <= lim do
          v.map[rels[p] .. "\0" .. names[p]] = true
          p = p + 1
        end
        if clock() >= deadline then
          v.p = p
          return "verifying"
        end
      end
      v.p = p
      v.phase = "scan"
    else
      if v.qhead > v.qtail then
        local removed = self.n - v.matched
        if removed < 0 then removed = 0 end
        self.verifyOp = nil
        if v.extra > 0 or removed > 0 then
          self.stale = true
          self.staleInfo = {added = v.extra, removed = removed}
          return "stale"
        end
        self.stale = false
        self.staleInfo = {added = 0, removed = 0}
        return "clean"
      end
      local e = v.queue[v.qhead]
      v.queue[v.qhead] = nil
      v.qhead = v.qhead + 1
      local files, dirs = self.list(e.path)
      files = files or EMPTY
      dirs = dirs or EMPTY
      for i = 1, #files do
        local name = files[i]
        if ssub(name, 1, 1) ~= "." then
          local ext = name:match("%.([^.]+)$")
          if ext and AUDIO[slower(ext)] then
            if v.map[e.rel .. "\0" .. name] then
              v.matched = v.matched + 1
            else
              v.extra = v.extra + 1
              v.stale = true
            end
          end
        end
      end
      for i = 1, #dirs do
        local name = dirs[i]
        if ssub(name, 1, 1) ~= "." and slower(name) ~= "peaks" then
          local key = e.rel .. "\0" .. name
          local childRel = e.rel .. name .. sep
          if v.map[key] then
            v.matched = v.matched + 1
            v.qtail = v.qtail + 1
            v.queue[v.qtail] = {path = e.path .. name .. sep, rel = childRel}
          else
            v.extra = v.extra + 1
            v.stale = true
          end
        end
      end
      if clock() >= deadline then return "verifying" end
    end
  end
end

-- ---------------------------------------------------------------------------
-- Versioned cache: framed save / load
-- ---------------------------------------------------------------------------
function Index:saveStart(path)
  if not path or path == "" then return nil, "path" end
  if not self.rows then return nil, "empty" end
  if self.saveOp or self.loadOp then return nil, "busy" end
  local tmp = path .. ".tmp"
  local fh = io.open(tmp, "wb")
  if not fh then return nil, "open" end
  local header = tconcat({
    M.MAGIC .. "\t" .. tostring(M.VERSION),
    "schema\t" .. tostring(M.SCHEMA),
    "root\t" .. esc(self.root),
    "sep\t" .. esc(self.sep),
    "flags\tlimited=" .. (self.limited and "1" or "0") .. "\treason=" .. esc(self.limitReason or ""),
    "counts\trows=" .. tostring(self.n) .. "\tdirs=" .. tostring(self.dirs or 0) .. "\tfiles=" .. tostring(self.files or 0),
    "rows",
  }, "\n") .. "\n"
  if not fh:write(header) then
    fh:close()
    os.remove(tmp)
    return nil, "write"
  end
  self.saveOp = {path = path, tmp = tmp, fh = fh, row = 1, crc = 0, written = 0}
  return true
end

function Index:saveProgress(now, budgetMs)
  local s = self.saveOp
  if not s then return "error", 0, "idle" end
  local clock = self.clock
  now = now or clock()
  local budget = budgetMs or 5
  if budget < 0 then budget = 0 end
  local deadline = now + budget / 1000
  local rows, n = self.rows, self.n
  local names, rels, types, cats, kinds = rows.name, rows.rel, rows.type, rows.cat, rows.kind
  local bpms, keys, barss, confs, srcs = rows.bpm, rows.key, rows.bars, rows.conf, rows.src
  local fh = s.fh
  local crc, row = s.crc, s.row
  local processed = 0
  local function fail(code)
    pcall(fh.close, fh)
    os.remove(s.tmp)
    self.saveOp = nil
    return "error", s.written, code
  end
  while row <= n do
    local ty = types[row]
    local line
    if ty == "DIR" then
      line = "D\t" .. esc(rels[row]) .. "\t" .. esc(names[row]) .. "\n"
    else
      line = "F\t" .. esc(rels[row]) .. "\t" .. esc(names[row]) .. "\t" .. ty .. "\t" .. (cats[row] or "") ..
        "\t" .. (kinds[row] or "") .. "\t" .. (bpms[row] ~= nil and tostring(bpms[row]) or "") ..
        "\t" .. esc(keys[row] or "") .. "\t" .. (barss[row] ~= nil and tostring(barss[row]) or "") ..
        "\t" .. (confs[row] ~= nil and tostring(confs[row]) or "") ..
        "\t" .. (srcs[row] ~= nil and tostring(srcs[row]) or "") .. "\n"
    end
    if not fh:write(line) then return fail("write") end
    crc = crcUpdate(crc, line)
    row = row + 1
    processed = processed + 1
    if processed >= SAVE_CHUNK then
      processed = 0
      if clock() >= deadline then
        s.row, s.crc, s.written = row, crc, row - 1
        return "writing", (row - 1) / max(1, n), nil
      end
    end
  end
  local trailer = "end\t" .. tostring(n) .. "\t" .. sformat("%08x", crc & 0xFFFFFFFF) .. "\n"
  if not fh:write(trailer) then return fail("write") end
  fh:close()
  s.fh = nil
  os.remove(s.path) -- Windows os.rename does not replace an existing target
  local ok = os.rename(s.tmp, s.path)
  if not ok then
    self.saveOp = nil
    return "error", n, "rename"
  end
  s.written = n
  self.saveOp = nil
  return "done", 1, nil
end

function Index:save(path)
  local ok, err = self:saveStart(path)
  if not ok then return nil, err end
  local clock = self.clock
  while true do
    local status, _, e = self:saveProgress(clock(), 1e9)
    if status == "done" then return true end
    if status == "error" then return nil, e or "write" end
  end
end

function Index:loadStart(path)
  if not path or path == "" then return nil, "path" end
  if self.saveOp or self.loadOp or self.build then return nil, "busy" end
  local fh = io.open(path, "rb")
  if not fh then return nil, "missing" end
  local function bail(code)
    fh:close()
    return nil, code
  end
  local first = fh:read("l")
  if not first then return bail("format") end
  local magic, ver = first:match("^(%S+)\t(%d+)$")
  if not magic or magic ~= M.MAGIC then return bail("format") end
  if tonumber(ver) ~= M.VERSION then return bail("version") end
  local header = {}
  while true do
    local line = fh:read("l")
    if not line then return bail("truncated") end
    if line == "rows" then break end
    local k, v = line:match("^(%S+)\t?(.*)$")
    if not k then return bail("format") end
    header[k] = v
  end
  if tonumber(header.schema) ~= M.SCHEMA then return bail("schema") end
  local root = header.root and unesc(header.root) or ""
  if root ~= self.root then return bail("root") end
  local rowsN, dirs, files = 0, 0, 0
  if header.counts then
    local r, d, f = header.counts:match("^rows=(%d+)\tdirs=(%d+)\tfiles=(%d+)$")
    if not r then return bail("format") end
    rowsN, dirs, files = tonumber(r), tonumber(d), tonumber(f)
  end
  local limited, reason = false, nil
  if header.flags then
    local lim, rsn = header.flags:match("^limited=([01])\treason=(.*)$")
    if lim then
      limited = lim == "1"
      reason = (rsn ~= "" and unesc(rsn)) or nil
    end
  end
  local final = {name = {}, rel = {}, type = {}, cat = {}, kind = {}, search = {}, bpm = {}, key = {}, bars = {}, conf = {}, src = {}}
  self.loadOp = {
    path = path, fh = fh, expect = rowsN, parsed = 0, crc = 0,
    limited = limited, reason = reason, dirs = dirs, files = files,
    final = final, relWords = {}, byteSum = 0,
  }
  return true
end

function Index:loadProgress(now, budgetMs)
  local l = self.loadOp
  if not l then return "error", "idle" end
  local clock = self.clock
  now = now or clock()
  local budget = budgetMs or 5
  if budget < 0 then budget = 0 end
  local deadline = now + budget / 1000
  local fh = l.fh
  local final = l.final
  local names, rels, types, cats, kinds, searches = final.name, final.rel, final.type, final.cat, final.kind, final.search
  local bpms, keys, barss, confs, srcs = final.bpm, final.key, final.bars, final.conf, final.src
  local parsed, crc, byteSum = l.parsed, l.crc, l.byteSum
  local relWords = l.relWords
  local processed = 0
  local function fail(code)
    pcall(fh.close, fh)
    self.loadOp = nil
    self.loadError = code
    return "error", code
  end
  while true do
    local line = fh:read("l")
    if not line then return fail("truncated") end
    if ssub(line, 1, 4) == "end\t" then
      local cnt, hex = line:match("^end\t(%d+)\t(%x+)$")
      if not cnt then return fail("corrupt") end
      if tonumber(cnt) ~= parsed or parsed ~= l.expect then return fail("count") end
      if slower(hex) ~= sformat("%08x", crc & 0xFFFFFFFF) then return fail("corrupt") end
      if fh:read("l") ~= nil then return fail("corrupt") end
      fh:close()
      self.loadOp = nil
      self.loadError = nil
      self.rows = final
      self.n = parsed
      self.dirs = l.dirs
      self.files = l.files
      self.bytes = byteSum
      self.limited = l.limited
      self.limitReason = l.reason
      self.generation = self.generation + 1
      self.dataVersion = self.dataVersion + 1
      self.snapshots = {}
      for i = 1, #self.queries do
        local q = self.queries[i]
        q.stale, q.state, q.staleReason = true, "stale", "generation"
      end
      self.queries = {}
      self.stale = false
      self.staleInfo = nil
      self.lastDiff = nil
      self.state = self.limited and "limited" or "done"
      return "done", parsed
    end
    local f = splitTabs(line)
    local flag = f[1]
    if flag == "D" then
      if #f ~= 3 then return fail("corrupt") end
      parsed = parsed + 1
      local rel, nm = unesc(f[2]), unesc(f[3])
      names[parsed] = nm
      rels[parsed] = rel
      types[parsed] = "DIR"
      byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm
    elseif flag == "F" then
      if #f ~= 11 then return fail("corrupt") end
      parsed = parsed + 1
      local rel, nm = unesc(f[2]), unesc(f[3])
      local ty = f[4]
      names[parsed] = nm
      rels[parsed] = rel
      types[parsed] = ty
      cats[parsed] = f[5] ~= "" and f[5] or nil
      kinds[parsed] = f[6] ~= "" and f[6] or nil
      bpms[parsed] = f[7] ~= "" and tonumber(f[7]) or nil
      local ky = f[8] ~= "" and unesc(f[8]) or nil
      keys[parsed] = ky
      barss[parsed] = f[9] ~= "" and tonumber(f[9]) or nil
      confs[parsed] = f[10] ~= "" and tonumber(f[10]) or nil
      srcs[parsed] = f[11] ~= "" and tonumber(f[11]) or nil
      local pref = relWords[rel]
      if pref == nil then
        pref = M.words(rel)
        relWords[rel] = pref
        byteSum = byteSum + STR_HEADER + #rel
      end
      local sr = pref .. M.words(nm)
      searches[parsed] = sr
      byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm + STR_HEADER + #sr
      if ky then byteSum = byteSum + STR_HEADER + #ky end
    else
      return fail("format")
    end
    crc = crcUpdate(crc, line .. "\n")
    processed = processed + 1
    if parsed > l.expect then return fail("count") end
    if processed >= LOAD_CHUNK then
      processed = 0
      if clock() >= deadline then
        l.parsed, l.crc, l.byteSum = parsed, crc, byteSum
        return "loading", parsed / max(1, l.expect)
      end
    end
  end
end

function Index:load(path)
  local ok, err = self:loadStart(path)
  if not ok then return nil, err end
  local clock = self.clock
  while true do
    local status, val = self:loadProgress(clock(), 1e9)
    if status == "done" then return true end
    if status == "error" then return nil, val end
  end
end

-- ---------------------------------------------------------------------------
-- Introspection
-- ---------------------------------------------------------------------------
function Index:stats()
  local b = self.build
  local progress = 0
  if b then
    progress = progressOf(self, b)
  elseif self.state == "done" or self.state == "limited" then
    progress = 1
  end
  return {
    state = self.state, rows = self.n, dirs = self.dirs or 0, files = self.files or 0,
    listed = self.listed or 0,
    limited = self.limited == true, limitReason = self.limitReason, partial = self.limited == true,
    bytes = self.bytes or 0, generation = self.generation, dataVersion = self.dataVersion,
    stale = self.stale == true, staleInfo = self.staleInfo,
    scanning = b ~= nil, saving = self.saveOp ~= nil, loading = self.loadOp ~= nil, verifying = self.verifyOp ~= nil,
    progress = progress, queued = b and (b.qtail - b.qhead + 1) or 0,
    scanMs = self.scanMs, diff = self.lastDiff, cacheError = self.loadError,
    limits = {maxDepth = self.limits.maxDepth, maxDirs = self.limits.maxDirs, maxRows = self.limits.maxRows},
  }
end

M.Query = Query
M.Index = Index

return M
