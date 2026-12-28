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
      -- Or read(dir, isDirectory, zeroBasedIndex, cursor, deadline).
      -- Return a name, nil for end, or nil,true to resume next frame.
      clock    = function() return seconds end,          -- optional, default os.clock
      metadata = function(name, dir, rel, folderCache)   -- optional, cache is local to this build and folder
                   return {bpm=, key=, bars=, conf=, src=} or nil end,
      sep      = "/",                                    -- optional, detected from root
      maxDepth = nil, maxDirs = nil, maxRows = nil,      -- nil = unlimited (default)
    })
    mod.reaperLister(r) returns a list callback for 0-based EnumerateFiles /
    EnumerateSubdirectories. mod.reaperReader(r, onEnumerate) is its framed
    counterpart. The optional callback receives the path on a host read,
    never while consuming staged names.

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
    idx:cacheCurrent(path) -> bool  -- quick check after a no-change refresh
    idx:loadProgress(now, budgetMs) -> "loading"|"done"|"error", value
        "loading" value = parsed/expected; "done" value = row count;
        "error" value = err code ("format","version","schema","root",
        "truncated","corrupt","count","open","read","write","rename","missing").
    Writes go to <path>.tmp and are renamed over the target only after the
    file closes successfully. Windows stages an existing target at <path>.prev
    during replacement. Deleting the cache never affects the source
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
local FILE_CHUNK = 32
local DIR_CHUNK = 32
local EMIT_CHUNK = 256
local PREP_CHUNK = 512
local VERIFY_CHUNK = 512
local Q_CHUNK = 512
local SAVE_CHUNK = 64
local LOAD_CHUNK = 64
local END_BYTE = sbyte("e")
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

-- Filename wins, then the nearest recognised pack. The first category is
-- also returned so v1 caches which used the outermost pack can be repaired.
function M.folderTags(rel)
  local cat, kind, first
  for part in rel:gmatch("[^/\\]+") do
    local group = M.words(part)
    cat, kind = M.classify(group) or cat, M.kind(group) or kind
    first = first or cat
  end
  return cat, kind, first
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

-- Keep raw enumeration close together. On a large directory the host can
-- repeat an expensive listing if parsing each name stretches the read over
-- many frames. Stage just names, bounded by time, calls and page capacity.
-- The owning cursor is discarded on cancel, folder change or refresh.
local PAGE_NAMES, FRAME_NAMES = 65536, 4096
function M.reaperReader(host, onEnumerate)
  return function(path, sub, i, cursor, deadline)
    local page = cursor.page
    if not page or not page.ready then
      if onEnumerate then onEnumerate(path) end
      local read = sub and host.EnumerateSubdirectories or host.EnumerateFiles
      if not page then
        local first = read(path, i)
        if not first then return nil end
        page = {first, base = i}
        cursor.page = page
        if host.time_precise() >= deadline then return nil, true end
      end
      local at = #page
      while at < PAGE_NAMES do
        local name = read(path, page.base + at)
        if not name then break end
        at = at + 1
        page[at] = name
        if at % 32 == 0 and (at % FRAME_NAMES == 0 or host.time_precise() >= deadline) then
          -- A full page resumes with a cached name, no new host listing.
          if at == PAGE_NAMES then page.ready = true end
          return nil, true
        end
      end
      page.ready = true
    end
    local slot = i - page.base + 1
    local name = page[slot]
    page[slot] = nil
    if not name or slot == PAGE_NAMES then cursor.page = nil end
    return name
  end
end

-- ---------------------------------------------------------------------------
-- Cache encoding helpers
-- ---------------------------------------------------------------------------
local ESC_MAP = {["\\"] = "\\\\", ["\t"] = "\\t", ["\r"] = "\\r", ["\n"] = "\\n"}
local UNESC_MAP = {["\\"] = "\\", t = "\t", r = "\r", n = "\n"}

local function esc(s)
  s = tostring(s or "")
  if not sfind(s, "[\\\t\r\n]") then return s end
  return (sgsub(s, "[\\\t\r\n]", ESC_MAP))
end

local function unescByte(c) return UNESC_MAP[c] or c end

local function unesc(s)
  if not sfind(s, "\\", 1, true) then return s end
  return (sgsub(s, "\\(.)", unescByte))
end

-- Headers and records share a bounded binary reader. Keep the unfinished
-- tail across blocks, even when the boundary splits UTF-8 or an escape.
-- A malformed cache must not turn an unterminated line into a whole-file
-- synchronous read. The v1 format has five header fields plus "rows".
local READ_BYTES, MAX_RECORD = 16384, 262144
local function cacheRecord(l)
  local data, pos = l.data, l.pos
  local last = sfind(data, "\n", pos, true)
  while not last do
    local tail = ssub(data, pos)
    if #tail > MAX_RECORD then return nil, "corrupt" end
    local block, err = l.fh:read(READ_BYTES)
    if err then return nil, "read" end
    if not block then
      if #tail == 0 then return nil, "truncated" end
      -- v1 readers also accept a trailer without a final newline.
      block = "\n"
    else
      l.bytesRead = l.bytesRead + #block
    end
    data, pos = tail .. block, 1
    last = sfind(data, "\n", #tail+1, true)
  end
  if last - pos > MAX_RECORD then return nil, "corrupt" end
  l.data, l.pos = data, last + 1
  return data, pos, last
end

local function headerLine(l)
  local data, pos, last = cacheRecord(l)
  if not data then return nil, pos end
  return ssub(data, pos, last - 1)
end

-- Reuse the encoded metadata tail shared by neighbouring files. A new
-- tail is parsed in full, including empty columns; the relative directory
-- and any inherited category are evaluated separately for each record.
local function recordFields(l, data, pos, last)
  local flag = ssub(data, pos, pos)
  if (flag ~= "D" and flag ~= "F") or sbytef(data, pos+1) ~= 9 then return nil, "format" end
  local a = sfind(data, "\t", pos+2, true)
  if not a or a >= last then return nil, "corrupt" end
  local b = sfind(data, "\t", a+1, true)
  if flag == "D" then
    if b and b < last then return nil, "corrupt" end
    b = last
  else
    if not b or b >= last then return nil, "corrupt" end
    local suffix = ssub(data, b+1, last-1)
    if suffix ~= l.suffix then
      local ty, cat, kind, bpm, key, bars, conf, src =
        suffix:match("^([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)$")
      if not ty then return nil, "corrupt" end
      l.suffix, l.ty = suffix, ty
      l.cat, l.kind = cat ~= "" and cat or nil, kind ~= "" and kind or nil
      l.bpm, l.bars, l.conf, l.src = tonumber(bpm), tonumber(bars), tonumber(conf), tonumber(src)
      l.key = key ~= "" and unesc(key) or nil
    end
  end
  local encoded = ssub(data, pos+2, a-1)
  if encoded ~= l.encodedRel then
    -- Global filename order interleaves packs. Lua does not intern long
    -- strings, so keep one decoded copy of each deep path while loading.
    local rel = #encoded > 40 and l.longPaths[encoded]
    if not rel then
      rel = unesc(encoded)
      if #encoded > 40 then l.longPaths[encoded] = rel end
    end
    l.encodedRel, l.lastRel = encoded, rel
  end
  return flag, l.lastRel, unesc(ssub(data, a+1, b-1))
end

local crc1, crc2, crc3, crc4, crc5, crc6, crc7, crc8
local function initCRC()
  local t, sets = {}, {}
  for i = 0, 255 do
    local c = i
    for _ = 1, 8 do
      if (c & 1) == 1 then c = 0xEDB88320 ~ (c >> 1) else c = c >> 1 end
    end
    t[i] = c
  end
  -- Each table advances the byte's contribution by one more zero byte.
  sets[1] = t
  for k = 2, 8 do
    local prev, nextTable = sets[k-1], {}
    for i = 0, 255 do
      local c = prev[i]
      nextTable[i] = t[c & 255] ~ (c >> 8)
    end
    sets[k] = nextTable
  end
  crc1, crc2, crc3, crc4, crc5, crc6, crc7, crc8 = table.unpack(sets)
end

local function crcUpdate(crc, s, first, last)
  if not crc1 then initCRC() end
  local t = crc1
  crc = crc ~ 0xFFFFFFFF
  first, last = first or 1, last or #s
  -- Slicing by eight, including ranges within a shared input block.
  local rest = last + 1 - (last - first + 1) % 8
  for i = first, rest - 1, 8 do
    local a,b,c,d,e,f,g,h = sbytef(s, i, i + 7)
    crc = crc8[(crc ~ a) & 255] ~ crc7[((crc >> 8) ~ b) & 255] ~
          crc6[((crc >> 16) ~ c) & 255] ~ crc5[(crc >> 24) ~ d] ~
          crc4[e] ~ crc3[f] ~ crc2[g] ~ t[h]
  end
  if last - rest >= 3 then
    local a,b,c,d = sbytef(s, rest, rest + 3)
    crc = crc4[(crc ~ a) & 255] ~ crc3[((crc >> 8) ~ b) & 255] ~
          crc2[((crc >> 16) ~ c) & 255] ~ t[(crc >> 24) ~ d]
    rest = rest + 4
  end
  if rest <= last then
    local a,b,c = sbytef(s, rest, last)
    crc = t[(crc ~ a) & 255] ~ (crc >> 8)
    if b then crc = t[(crc ~ b) & 255] ~ (crc >> 8) end
    if c then crc = t[(crc ~ c) & 255] ~ (crc >> 8) end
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
  if type(opts.read) ~= "function" and type(opts.list) ~= "function" then
    error("sample_index: provide opts.read or opts.list")
  end
  local sep = opts.sep
  if not sep or sep == "" then
    sep = sfind(root, "\\", 1, true) and "\\" or "/"
  end
  local normRoot = (sgsub(root, "[/\\]+$", "")) .. sep
  return setmetatable({
    root = normRoot, sep = sep,
    list = opts.list, read = opts.read,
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
local function addFileRow(build, job, name)
  if ssub(name, 1, 1) == "." then return end
  local ext = name:match("%.([^.]+)$")
  if not ext then return end
  ext = slower(ext)
  if not AUDIO[ext] then return end
  if job.audioDirs and job.audioDirs[name] then
    build.unstable = true
    return
  end
  local limits = build.limits
  if limits.maxRows and build.rawN >= limits.maxRows then
    build.limited, build.reason, build.stop = true, "rows", true
    return
  end
  build.rawN = build.rawN + 1
  local rel, diff = job.rel, build.diff
  local oi = job.known and job.known[name]
  if oi and build.old.type[oi] ~= "DIR" then
    job.known[name] = nil
    diff.reused = diff.reused + 1
    build.reusedByRel[rel] = (build.reusedByRel[rel] or 0) + 1
    return
  end
  -- Only new files and directories need staging. The previous snapshot
  -- already contains unchanged files in natural order.
  local raw = build.raw
  local ri = build.rawN - (diff and diff.reused or 0)
  raw.name[ri], raw.rel[ri] = name, rel
  -- Single-format packs do not need an entire temporary type column.
  -- Directories and exceptions are explicit, final rows are always complete.
  local ty = EXT_UPPER[ext]
  if not build.commonType then build.commonType = ty end
  if ty ~= build.commonType then raw.type[ri] = ty end
  raw.sort[ri] = M.natural(name)
  build.folders[rel] = job
  if diff then
    local previous = build.addedByName[name]
    if previous then build.nextAdded[ri] = previous end
    build.addedByName[name] = ri
    diff.addedTotal = diff.addedTotal + 1
    build.addedByRel[rel] = (build.addedByRel[rel] or 0) + 1
  end
  local fb = build.fileBuf
  fb[#fb + 1] = ri
  if #fb >= RUN_CHUNK then
    tsort(fb, build.less)
    build.fileRuns[#build.fileRuns + 1] = fb
    build.fileBuf = {}
  end
end

-- The snapshot already owns both strings. Group by folder so neither
-- verification nor refresh has to allocate a full key for every lookup.
local function rememberName(map, rel, name, value)
  local group = map[rel]
  if not group then group = {}; map[rel] = group end
  group[name] = value
end

-- Ordinary columns keep small libraries cheap. Avoid doubling eleven
-- columns on the same frame at large powers of two. Sequential work uses
-- the underlying arrays; the UI still gets one immutable 1-based snapshot.
local INLINE_ROWS, TAIL_ROWS = 32768, 8192
local function newRows()
  return {name = {}, rel = {}, type = {}, cat = {}, kind = {}, search = {},
          bpm = {}, key = {}, bars = {}, conf = {}, src = {}}
end

local function extendRows(rows)
  local pages = {n = INLINE_ROWS}
  for key, col in pairs(rows) do
    local mt = {}
    function mt.__index(_, i)
      if type(i) ~= "number" or i <= INLINE_ROWS or i > pages.n then return nil end
      return pages[(i-1) // TAIL_ROWS][key][(i-1) % TAIL_ROWS + 1]
    end
    function mt.__len(t)
      for k = (pages.n-1) // TAIL_ROWS, INLINE_ROWS // TAIL_ROWS, -1 do
        local n = #pages[k][key]
        if n > 0 then return k * TAIL_ROWS + n end
      end
      return rawlen(t)
    end
    function mt.__pairs(t)
      local i = 0
      return function()
        while i < pages.n do
          i = i + 1
          local v = t[i]
          if v ~= nil then return i, v end
        end
      end
    end
    setmetatable(col, mt)
  end
  setmetatable(rows, pages)
  return pages
end

-- Call only for an existing row or the next row being appended.
local function rowPage(rows, i)
  if i <= INLINE_ROWS then return rows, i end
  local pages = getmetatable(rows) or extendRows(rows)
  local k = (i-1) // TAIL_ROWS
  local page = pages[k]
  if not page then page = newRows(); pages[k] = page end
  if i > pages.n then pages.n = i end
  return page, (i-1) % TAIL_ROWS + 1
end

-- Chunks may start partway through a page, for example just after the
-- directory rows. Keep candidate IDs absolute and page offsets local.
local function rowRange(rows, i, last)
  local page, slot = rowPage(rows, i)
  local offset = i - slot
  return page, offset, min(last, offset + (offset == 0 and INLINE_ROWS or TAIL_ROWS))
end

local function prepStep(self, build, deadline)
  local old, oldN = build.old, build.oldN
  local p = build.prepPos
  local oldMap, oldRelCount = build.oldMap, build.oldRelCount
  while p <= oldN do
    local page, offset, lim = rowRange(old, p, min(oldN, p + PREP_CHUNK - 1))
    local oldRel, oldName, oldType = page.rel, page.name, page.type
    while p <= lim do
      local i = p - offset
      local rel, name = oldRel[i], oldName[i]
      rememberName(oldMap, rel, name, p)
      if oldType[i] == "DIR" then
        build.oldDirCount = build.oldDirCount + 1
      else
        build.oldFileCount = build.oldFileCount + 1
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

-- Keep one cursor per in-flight directory. Callers with an in-memory listing
-- still supply the original two arrays and pay for just one list() per path.
local function openDirectory(self, job, map)
  job.sub, job.pos = true, 0
  if map then
    job.known = map[job.rel] or EMPTY
    map[job.rel] = nil
  end
  if not self.read then
    local files, dirs = self.list(job.path)
    job.files, job.dirs = files or EMPTY, dirs or EMPTY
  end
end

local function nextName(self, job, deadline)
  local name, waiting
  if self.read then
    name, waiting = self.read(job.path, job.sub, job.pos, job, deadline)
  else
    name = (job.sub and job.dirs or job.files)[job.pos + 1]
  end
  if name then job.pos = job.pos + 1 end
  return name, waiting
end

local function closeDirectory(build, job)
  -- Only unmatched source names can be moves. Drop the whole group for
  -- unchanged folders as soon as the cursor finishes.
  if job.known and next(job.known) then build.oldMap[job.rel] = job.known end
  job.page, job.files, job.dirs, job.known, job.audioDirs = nil, nil, nil, nil, nil
  build.job = nil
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
      job = build.queue[qhead]
      build.queue[qhead] = nil
      build.qhead = qhead + 1
      openDirectory(self, job, build.oldMap)
      build.dirsListed = build.dirsListed + 1
      if job.depth > build.maxDepthSeen then build.maxDepthSeen = job.depth end
      build.job = job
    end
    -- A host may populate its own directory cache on the first call. Check
    -- the deadline immediately afterwards, even for an empty/hidden batch.
    if job.sub then
      for _ = 1, (job.pos == 0 and self.read) and 1 or DIR_CHUNK do
        local name, waiting = nextName(self, job, deadline)
        if waiting then return "scanning" end
        if not name then job.sub, job.pos = false, 0; break end
        if ssub(name, 1, 1) ~= "." and slower(name) ~= "peaks" then
          local limits = build.limits
          if limits.maxRows and build.rawN >= limits.maxRows then
            build.limited, build.reason, build.stop = true, "rows", true
            break
          end
          build.rawN = build.rawN + 1
          local ri = build.rawN - (build.diff and build.diff.reused or 0)
          raw.name[ri] = name
          raw.rel[ri] = job.rel
          raw.type[ri] = "DIR"
          -- A directory may itself be called "01.wav". If it turns into a
          -- file between the two enumerations, the listing is inconsistent.
          if sfind(name, ".", 1, true) and M.isAudioName(name) then
            job.audioDirs = job.audioDirs or {}
            job.audioDirs[name] = true
          end
          raw.sort[ri] = M.natural(name)
          local db = build.dirBuf
          db[#db + 1] = ri
          if #db >= RUN_CHUNK then
            tsort(db, build.less)
            build.dirRuns[#build.dirRuns + 1] = db
            build.dirBuf = {}
          end
          if build.refresh then
            local oi = job.known[name]
            if oi and build.old.type[oi] == "DIR" then
              job.known[name] = nil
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
              cat = M.classify(group) or job.cat,
              kind = M.kind(group) or job.kind,
            }
          end
        end
      end
      if build.stop then return "done" end
      if clock() >= deadline then return "scanning" end
    else
      for _ = 1, (job.pos == 0 and self.read) and 1 or FILE_CHUNK do
        local name, waiting = nextName(self, job, deadline)
        if waiting then return "scanning" end
        if not name then
          closeDirectory(build, job)
          break
        end
        addFileRow(build, job, name)
        if build.stop then break end
      end
      if build.stop then return "done" end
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
  if build.job then closeDirectory(build, build.job) end
end

-- Surviving files form a single sorted run. Negative IDs address the
-- previous immutable columns. Positive IDs address this scan's scratch rows.
-- Pair a new destination with a move only if its source actually vanished.
local function refreshRun(self, build, deadline)
  local diff, old = build.diff, build.old
  if not diff then return true end
  if diff.reused == build.oldFileCount then
    -- Adding a file does not require a second list of every existing ID.
    -- The unchanged files occupy one contiguous run after the directories.
    local count, dirs = build.oldFileCount, build.oldDirCount
    if count > 0 then
      build.fileRuns[#build.fileRuns + 1] = setmetatable({}, {
        __len = function() return count end,
        __index = function(_, i) return -(dirs + i) end,
      })
    end
    return true
  end
  local run = build.survivors
  local p = build.movePos or build.oldDirCount + 1
  while p <= build.oldN do
    local page, offset, last = rowRange(old, p, min(build.oldN, p + PREP_CHUNK - 1))
    local rels, names = page.rel, page.name
    while p <= last do
      local i = p - offset
      local src, name = rels[i], names[i]
      local missing = build.oldMap[src]
      if not missing or not missing[name] then
        run[#run + 1] = -p
      else
        local ri = build.addedByName[name]
        if ri then
          build.addedByName[name] = build.nextAdded[ri]
          local dest = build.raw.rel[ri]
          build.addedByRel[dest] = build.addedByRel[dest] - 1
          build.movedOutByRel[src] = (build.movedOutByRel[src] or 0) + 1
          diff.moved, diff.addedTotal = diff.moved + 1, diff.addedTotal - 1
        end
      end
      p = p + 1
    end
    if self.clock() >= deadline then build.movePos = p; return false end
  end
  if #run > 0 then build.fileRuns[#build.fileRuns + 1] = run end
  build.survivors = nil
  return true
end

-- Only the head of the old run competes with newly sorted files. Compute
-- that key on demand instead of allocating a second copy for every name.
local function refreshOrder(build)
  local raw, old = build.raw, build.old
  local prev, key
  local function fields(i)
    if i > 0 then return raw.sort[i], raw.name[i], raw.rel[i] end
    local name = old.name[-i]
    if name ~= prev then prev, key = name, M.natural(name) end
    return key, name, old.rel[-i]
  end
  local function less(a, b)
    local sa, na, ra = fields(a)
    local sb, nb, rb = fields(b)
    if sa ~= sb then return sa < sb end
    if na ~= nb then return na < nb end
    return ra < rb
  end
  -- With a small batch of new files there are only two sorted runs.
  -- Find the next insertion boundary once, rather than formatting a key
  -- for every old file in front of it. File IDs stay absolute across holes.
  local added = build.diff.addedTotal + build.diff.moved
  if added == 0 or added > RUN_CHUNK or added * 64 > build.oldFileCount then return less end
  local first, last = build.oldDirCount, build.oldN
  local pivot, boundary
  return function(a, b)
    if (a > 0) == (b > 0) then return less(a, b) end
    local item = a > 0 and a or b
    if item ~= pivot then
      local lo, hi = first, last
      while lo < hi do
        local mid = (lo + hi + 1) // 2
        if less(-mid, item) then lo = mid else hi = mid - 1 end
      end
      pivot, boundary = item, lo
    end
    if a > 0 then return -b > boundary end
    return -a <= boundary
  end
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
  local rn, rr, rt = raw.name, raw.rel, raw.type
  local old, metadata = build.old, self.metadata
  local n = build.outN
  local dst, slot = rowPage(final, n)
  local folders = build.folders
  local lastName, words, cat, kind
  local classified, parsed = 0, 0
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
    -- The heap no longer references this sort key. Other snapshots never
    -- own the private build tables.
    local nm, rel, ty, oi, src
    if ri < 0 then
      src, oi = rowPage(old, -ri)
      nm, rel, ty = src.name[oi], src.rel[oi], src.type[oi]
    else
      raw.sort[ri] = nil
      nm, rel, ty = rn[ri], rr[ri], rt[ri] or build.commonType
    end
    -- Equal paths are adjacent even across sorted runs. If the directory
    -- shifted while enumerating it, do not persist a repeated offset.
    if dst.name[slot] == nm and dst.rel[slot] == rel and dst.type[slot] == ty then
      build.unstable = true
    else
      n = n + 1
      dst, slot = rowPage(final, n)
      dst.name[slot] = nm
      dst.rel[slot] = rel
      dst.type[slot] = ty
      if ty == "DIR" then
        dirs = dirs + 1
        byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm
      else
        files = files + 1
        local sr
        if oi then
          dst.cat[slot], dst.kind[slot], sr = src.cat[oi], src.kind[oi], src.search[oi]
          dst.bpm[slot], dst.key[slot], dst.bars[slot] = src.bpm[oi], src.key[oi], src.bars[oi]
          dst.conf[slot], dst.src[slot] = src.conf[oi], src.src[oi]
        else
          -- Allocate the searchable strings in display order, the order in
          -- which every text query visits them. Equal names are adjacent, but
          -- the inherited category, kind and path still belong to each folder.
          if nm ~= lastName then
            lastName, words = nm, M.words(nm)
            cat, kind = M.classify(words), M.kind(words)
            classified = classified + 1
          end
          local folder = folders[rel]
          dst.cat[slot], dst.kind[slot] = cat or folder.cat or "OTHER", kind or folder.kind
          sr = folder.prefix .. words
          if metadata then
            folder.tagCache = folder.tagCache or {}
            local md = metadata(nm, folder.path, rel, folder.tagCache)
            if type(md) == "table" then
              dst.bpm[slot], dst.bars[slot] = tonumber(md.bpm), tonumber(md.bars)
              dst.key[slot] = md.key ~= nil and tostring(md.key) or nil
              dst.conf[slot], dst.src[slot] = tonumber(md.conf), tonumber(md.src)
            end
            parsed = parsed + 1
          end
        end
        dst.search[slot] = sr
        byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm + STR_HEADER + #sr
        local ky = dst.key[slot]
        if ky then byteSum = byteSum + STR_HEADER + #ky end
      end
    end
    processed = processed + 1
    -- A custom metadata callback may be much slower than copying a row.
    if processed >= EMIT_CHUNK or classified >= FILE_CHUNK or parsed >= 8 then
      processed, classified, parsed = 0, 0, 0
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
  local raw = {name = {}, rel = {}, type = {}, sort = {}}
  local final = newRows()
  local doRefresh = refresh == true and self.rows ~= nil
  local build = {
    phase = doRefresh and "prep" or "scan",
    refresh = doRefresh,
    folders = {},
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
    build.survivors = {}
    build.oldMap = {}
    build.addedByName, build.nextAdded = {}, {}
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
      build.phase = "diff"
    elseif phase == "diff" then
      if build.refresh and not build.unstable and build.rawN == build.oldN and
         build.diff.reused == build.oldFileCount and build.matchedDirs == build.oldDirCount then
        -- Preserve the generation change and refresh report without copying
        -- a large unchanged snapshot into eleven new arrays.
        build.final, build.byteSum = build.old, self.bytes
        build.outN, build.outFiles, build.outDirs = self.n, self.files, self.dirs
        return self:_commitBuild(build), 1
      end
      if not refreshRun(self, build, deadline) then return "scanning", progressOf(self, build) end
      if build.refresh then build.less = refreshOrder(build) end
      build.oldMap, build.addedByName, build.nextAdded = nil, nil, nil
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
  if build.unstable and self.rows then
    -- A refresh must not replace a stable snapshot with a moving target.
    self.build, self.lastDiff = nil, nil
    self.stale, self.staleInfo = true, {changed = true}
    self.state = self.limited and "limited" or "done"
    return self.state
  end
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
  if self.rows ~= build.final then self.saved = nil end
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
  self.stale = build.unstable == true
  self.staleInfo = self.stale and {changed = true} or nil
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
  -- Further letters often leave all matches in the same order. In that
  -- case the narrowed snapshot can share the already sorted ID vector.
  if q.base and q.hits == q.baseN then q.cands = q.base end
  q.base = nil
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
    -- A completed snapshot guarantees its exact words. Keep the full
    -- canonical filter for future snapshots, but test only new or extended
    -- words against these candidates (e.g. "bass loo" -> "bass loop").
    local known = best.filter.toks
    if #known > 0 then
      local checks, j = {}, 1
      for _, token in ipairs(nf.toks) do
        while known[j] and known[j] < token do j = j + 1 end
        if known[j] ~= token then checks[#checks + 1] = token end
      end
      q.checks = checks
    end
  else
    q.sourceN = n
  end
  return q
end

-- A narrowed search visits sorted but possibly non-contiguous IDs. Split
-- its next chunk only if it spans a physical page. The first and last IDs
-- suffice for most chunks, even with sparse matches.
local function queryRange(rows, base, pos, last)
  if not base then return rowRange(rows, pos, last) end
  local page, offset, boundary = rowRange(rows, base[pos], base[last])
  if boundary < base[last] then
    local lo = pos
    while lo < last do
      local mid = (lo + last + 1) // 2
      if base[mid] <= boundary then lo = mid else last = mid - 1 end
    end
  end
  return page, offset, last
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
  local searches = rows.search
  local paged = self.n > INLINE_ROWS
  local toks = q.checks or f.toks
  local nt = #toks
  local ftype, fcat, fkind, fkey = f.type, f.category, f.kind, f.key
  local bmin, bmax, rmin, rmax = f.bpmMin, f.bpmMax, f.barsMin, f.barsMax
  local inc = f.includeUnknown
  local mdFilter = fkey ~= nil or bmin ~= nil or bmax ~= nil or rmin ~= nil or rmax ~= nil
  local simple = nt <= 2 and ftype == nil and fcat == nil and fkind == nil and not mdFilter
  local base, sourceN = q.base, q.sourceN
  local startPos = q.nextPos
  local pos = startPos
  local cands = q.cands
  local hits = q.hits
  local dirsCount = self.dirs or 0
  local chunk = Q_CHUNK
  if pos <= sourceN then
    if simple then
      -- An unconstrained snapshot contains all rows in display order.
      -- Its candidate IDs are identical to the row numbers.
      if q.baseHasDirs then base = nil end
      if nt > 0 and not base and pos <= dirsCount then pos = dirsCount + 1 end
      local t1, t2 = toks[1], toks[2]
      while pos <= sourceN do
        local chunkEnd = min(sourceN, pos + chunk - 1)
        local col, offset = searches, 0
        if paged and nt > 0 then
          local page
          page, offset, chunkEnd = queryRange(rows, base, pos, chunkEnd)
          col = page.search
        end
        local k = hits
        if nt == 0 then
          if base then
            for i = pos, chunkEnd do k = k + 1; cands[k] = base[i] end
          else
            for i = pos, chunkEnd do k = k + 1; cands[k] = i end
          end
        elseif nt == 1 then
          if base then
            for i = pos, chunkEnd do
              local ri = base[i]
              if sfind(col[ri - offset], t1, 1, true) then k = k + 1; cands[k] = ri end
            end
          else
            for i = pos, chunkEnd do
              if sfind(col[i - offset], t1, 1, true) then k = k + 1; cands[k] = i end
            end
          end
        else
          for i = pos, chunkEnd do
            local ri = base and base[i] or i
            local s = col[ri - offset]
            if sfind(s, t1, 1, true) and sfind(s, t2, 1, true) then k = k + 1; cands[k] = ri end
          end
        end
        pos, hits = chunkEnd + 1, k
        if clock() >= deadline then break end
      end
    else
      -- General path: type / category / kind / metadata filters or 3+ tokens.
      if not base and pos <= dirsCount then pos = dirsCount + 1 end
      local i, k = pos, hits
      while i <= sourceN do
        local chunkEnd = min(sourceN, i + chunk - 1)
        local page, offset = rows, 0
        if paged then page, offset, chunkEnd = queryRange(rows, base, i, chunkEnd) end
        local types, cats, kinds, col = page.type, page.cat, page.kind, page.search
        local bpms, keys, barss = page.bpm, page.key, page.bars
        while i <= chunkEnd do
          local ri = base and base[i] or i
          local slot = ri - offset
          local ok = ri > dirsCount and (not ftype or types[slot] == ftype)
            and (not fcat or cats[slot] == fcat) and (not fkind or kinds[slot] == fkind)
          if ok then
            if nt > 0 then
              local s = col[slot]
              for j = 1, nt do
                if not sfind(s, toks[j], 1, true) then ok = false; break end
              end
            end
            if ok and mdFilter then
              if bmin ~= nil or bmax ~= nil then
                local v = bpms[slot]
                if v == nil then
                  if not inc then ok = false end
                elseif (bmin ~= nil and v < bmin) or (bmax ~= nil and v > bmax) then
                  ok = false
                end
              end
              if ok and (rmin ~= nil or rmax ~= nil) then
                local v = barss[slot]
                if v == nil then
                  if not inc then ok = false end
                elseif (rmin ~= nil and v < rmin) or (rmax ~= nil and v > rmax) then
                  ok = false
                end
              end
              if ok and fkey ~= nil then
                local v = keys[slot]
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
      while p <= n do
        local page, offset, lim = rowRange(rows, p, min(n, p + VERIFY_CHUNK - 1))
        local rels, names, types = page.rel, page.name, page.type
        while p <= lim do
          local i = p - offset
          rememberName(v.map, rels[i], names[i], types[i] == "DIR")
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
      if not v.job and v.qhead > v.qtail then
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
      local e = v.job
      if not e then
        e = v.queue[v.qhead]
        v.queue[v.qhead] = nil
        v.qhead = v.qhead + 1
        openDirectory(self, e, v.map)
        v.job = e
      end
      local count = e.sub and DIR_CHUNK or FILE_CHUNK
      if self.read and e.pos == 0 then count = 1 end
      for _ = 1, count do
        local name, waiting = nextName(self, e, deadline)
        if waiting then return "verifying" end
        if not name then
          if e.sub then e.sub, e.pos = false, 0 else v.job = nil end
          break
        end
        if ssub(name, 1, 1) ~= "." and
           ((e.sub and slower(name) ~= "peaks") or (not e.sub and M.isAudioName(name))) then
          -- Require the same type and match only once. An insertion between
          -- reads can move a name to the following offset and repeat it.
          if e.known[name] == e.sub then
            e.known[name] = nil
            v.matched = v.matched + 1
            if e.sub then
              v.qtail = v.qtail + 1
              v.queue[v.qtail] = {path = e.path .. name .. sep, rel = e.rel .. name .. sep}
            end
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
local function cacheHeader(self)
  return tconcat({
    M.MAGIC .. "\t" .. tostring(M.VERSION),
    "schema\t" .. tostring(M.SCHEMA),
    "root\t" .. esc(self.root),
    "sep\t" .. esc(self.sep),
    "flags\tlimited=" .. (self.limited and "1" or "0") .. "\treason=" .. esc(self.limitReason or ""),
    "counts\trows=" .. tostring(self.n) .. "\tdirs=" .. tostring(self.dirs or 0) .. "\tfiles=" .. tostring(self.files or 0),
    "rows",
  }, "\n") .. "\n"
end

-- A successful write can outlive a no-change refresh. Compare the header,
-- length and trailer of that file in constant time. Reloads always perform
-- full format and CRC validation.
function Index:cacheCurrent(path)
  local mark = self.saved
  if not mark or path ~= mark.path or self.stale or self.saveOp or self.build or self.loadOp
      or self.limited ~= mark.limited or self.limitReason ~= mark.reason then return false end
  local f = io.open(path, "rb")
  if not f then return false end
  local header = cacheHeader(self)
  local ok = f:read(#header) == header and f:seek("end", -#mark.trailer) == mark.offset
      and f:read(#mark.trailer) == mark.trailer
  f:close()
  return ok
end

-- Windows cannot rename over an existing file. Keep the previous cache
-- until its replacement is installed, including on delayed write errors.
local function replaceCache(tmp, path)
  if os.rename(tmp, path) then return true end
  local prev = path .. ".prev"
  local old = io.open(path, "rb")
  if not old then return false end
  old:close()
  -- Both names can survive an interrupted cleanup. Reclaim only a cache
  -- backup, never an unrelated file that happened to have this suffix.
  local leftover = io.open(prev, "rb")
  if leftover then
    local magic = leftover:read(#M.MAGIC + 1)
    leftover:close()
    if magic ~= M.MAGIC .. "\t" or not os.remove(prev) then return false end
  end
  if not os.rename(path, prev) then return false end
  if not os.rename(tmp, path) then
    os.rename(prev, path)
    return false
  end
  os.remove(prev)
  return true
end

function Index:saveStart(path)
  if not path or path == "" then return nil, "path" end
  if not self.rows then return nil, "empty" end
  if self.stale then return nil, "stale" end
  if self.saveOp or self.loadOp or self.build or self.verifyOp then return nil, "busy" end
  self.saved = nil
  local tmp = path .. ".tmp"
  local fh = io.open(tmp, "wb")
  if not fh then return nil, "open" end
  local header = cacheHeader(self)
  if not fh:write(header) then
    fh:close()
    os.remove(tmp)
    return nil, "write"
  end
  self.saveOp = {path = path, tmp = tmp, fh = fh, row = 1, crc = 0, written = 0, parts = {}, offset = #header}
  return true
end

-- Equal float and integer values can have different v1 spellings (120.0
-- and 120). Rebuild the suffix for floats, including signed zero.
local function sameInteger(a, b)
  return a == b and (a == nil or math.type(a) == "integer" and math.type(b) == "integer")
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
  local fh = s.fh
  local crc, row = s.crc, s.row
  local parts = s.parts
  local function fail(code)
    if s.fh then pcall(fh.close, fh) end
    os.remove(s.tmp)
    self.saveOp = nil
    return "error", s.written, code
  end
  while row <= n do
    local count = 0
    local page, offset, last = rowRange(rows, row, min(row + SAVE_CHUNK - 1, n))
    local names, rels, types, cats, kinds = page.name, page.rel, page.type, page.cat, page.kind
    local bpms, keys, barss, confs, srcs = page.bpm, page.key, page.bars, page.conf, page.src
    for i = row - offset, last - offset do
      local rel, ty = rels[i] or "", types[i]
      local dir = ty == "DIR"
      if rel ~= s.lastRel or dir ~= s.lastDir then
        s.lastRel, s.lastDir = rel, dir
        s.prefix = (dir and "D\t" or "F\t") .. esc(rel) .. "\t"
      end
      -- Keep one suffix, never a dictionary of arbitrary file metadata.
      local prev = i - 1
      if dir then
        s.suffix = "\n"
      elseif ty ~= types[prev] or cats[i] ~= cats[prev] or kinds[i] ~= kinds[prev]
          or keys[i] ~= keys[prev] or not sameInteger(bpms[i], bpms[prev])
          or not sameInteger(barss[i], barss[prev]) or not sameInteger(confs[i], confs[prev])
          or not sameInteger(srcs[i], srcs[prev]) then
        s.suffix = "\t" .. ty .. "\t" .. (cats[i] or "") .. "\t" .. (kinds[i] or "") ..
          "\t" .. (bpms[i] ~= nil and tostring(bpms[i]) or "") .. "\t" .. esc(keys[i] or "") ..
          "\t" .. (barss[i] ~= nil and tostring(barss[i]) or "") ..
          "\t" .. (confs[i] ~= nil and tostring(confs[i]) or "") ..
          "\t" .. (srcs[i] ~= nil and tostring(srcs[i]) or "") .. "\n"
      end
      parts[count+1], parts[count+2], parts[count+3] = s.prefix, esc(names[i]), s.suffix
      count = count + 3
    end
    -- Pass the existing strings directly to the buffered file. Copying
    -- the entire cache again into transient lines can stall the next edit.
    if not fh:write(table.unpack(parts, 1, count)) then return fail("write") end
    local offset = s.offset
    for k = 1, count do
      local chunk = parts[k]
      crc = crcUpdate(crc, chunk)
      offset = offset + #chunk
    end
    s.offset = offset
    row = last + 1
    s.written = last
    if clock() >= deadline then
      s.row, s.crc = row, crc
      return "writing", last / n, nil
    end
  end
  local trailer = "end\t" .. tostring(n) .. "\t" .. sformat("%08x", crc & 0xFFFFFFFF) .. "\n"
  if not fh:write(trailer) then return fail("write") end
  local ok = fh:close()
  s.fh = nil
  if not ok then return fail("write") end
  if not replaceCache(s.tmp, s.path) then return fail("rename") end
  self.saved = {path = s.path, offset = s.offset, trailer = trailer,
                limited = self.limited, reason = self.limitReason}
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
  if self.saveOp or self.loadOp or self.build or self.verifyOp then return nil, "busy" end
  local fh = io.open(path, "rb")
  -- A failed rollback can leave the previous good file under its backup
  -- name. Read it through the same validation as a normal cache.
  if not fh then fh = io.open(path .. ".prev", "rb") end
  if not fh then return nil, "missing" end
  local l = {path = path, fh = fh, data = "", pos = 1, bytesRead = 0}
  local function bail(code)
    fh:close()
    return nil, code
  end
  local first = headerLine(l)
  if not first then return bail("format") end
  local magic, ver = first:match("^(%S+)\t(%d+)$")
  if not magic or magic ~= M.MAGIC then return bail("format") end
  if tonumber(ver) ~= M.VERSION then return bail("version") end
  local header = {}
  for i = 1, 16 do
    local line, err = headerLine(l)
    if not line then return bail(err) end
    if line == "rows" then break end
    if i == 16 then return bail("format") end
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
    if dirs + files ~= rowsN then return bail("count") end
  end
  local limited, reason = false, nil
  if header.flags then
    local lim, rsn = header.flags:match("^limited=([01])\treason=(.*)$")
    if lim then
      limited = lim == "1"
      reason = (rsn ~= "" and unesc(rsn)) or nil
    end
  end
  local final = newRows()
  l.expect, l.parsed, l.crc, l.byteSum = rowsN, 0, 0, 0
  l.limited, l.reason, l.dirs, l.files = limited, reason, dirs, files
  l.final, l.relWords, l.recategorize, l.longPaths = final, {}, {}, {}
  self.loadOp = l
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
    local data, pos, last = cacheRecord(l)
    if not data then return fail(pos) end
    if sbytef(data, pos) == END_BYTE then
      local line = ssub(data, pos, last-1)
      local cnt, hex = line:match("^end\t(%d+)\t(%x+)$")
      if not cnt then return fail("corrupt") end
      if tonumber(cnt) ~= parsed or parsed ~= l.expect then return fail("count") end
      if slower(hex) ~= sformat("%08x", crc & 0xFFFFFFFF) then return fail("corrupt") end
      if last < #data then return fail("corrupt") end
      local extra, err = fh:read(1)
      if extra or err then return fail("corrupt") end
      fh:close()
      self.loadOp = nil
      self.loadError = nil
      self.saved = nil
      if not l.changed then
        local trailer = line .. "\n"
        self.saved = {path = l.path, trailer = trailer, offset = l.bytesRead - #trailer,
                      limited = l.limited, reason = l.reason}
      end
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
    local flag, rel, nm = recordFields(l, data, pos, last)
    if not flag then return fail(rel) end
    local dst, slot = rowPage(final, parsed+1)
    if flag == "D" then
      if parsed >= l.dirs then return fail("count") end
      parsed = parsed + 1
      dst.name[slot], dst.rel[slot], dst.type[slot] = nm, rel, "DIR"
      byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm
    else
      if parsed < l.dirs then return fail("count") end
      parsed = parsed + 1
      if nm ~= l.lastName then l.lastName, l.words = nm, M.words(nm) end
      dst.name[slot], dst.rel[slot], dst.type[slot] = l.lastName, rel, l.ty
      dst.cat[slot], dst.kind[slot] = l.cat, l.kind
      local ky = l.key
      dst.bpm[slot], dst.key[slot], dst.bars[slot] = l.bpm, ky, l.bars
      dst.conf[slot], dst.src[slot] = l.conf, l.src
      local pref = relWords[rel]
      if pref == nil then
        pref = M.words(rel)
        relWords[rel] = pref
        local nearest, _, first = M.folderTags(rel)
        if first ~= nearest then l.recategorize[rel] = nearest end
        byteSum = byteSum + STR_HEADER + #rel
      end
      local words = l.words
      local nearest = l.recategorize[rel]
      if nearest then
        local cat = M.classify(words) or nearest
        if cat ~= dst.cat[slot] then dst.cat[slot], l.changed = cat, true end
      end
      local sr = pref .. words
      dst.search[slot] = sr
      byteSum = byteSum + ROW_ARRAY_BYTES + STR_HEADER + #nm + STR_HEADER + #sr
      if ky then byteSum = byteSum + STR_HEADER + #ky end
    end
    crc = crcUpdate(crc, data, pos, last)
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
