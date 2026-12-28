"""D01 sample index integration: real panel logic driven with mock folders.

Covers the UI side of the incremental sample index:
  * small library: exact rows/order/fields against a Python reference, ignore
    rules (peaks dirs, dot entries, non-audio), deep chain past 16 levels,
    search while SAMPLES is closed, favourites, manual tags and playback keep.
  * 24k paths: cold metadata-filtered search, cached narrowing without disk
    enumeration or re-parsing, incremental add/remove/rename/move refresh.
  * corrupt / version-mismatched / deleted cache: visible rebuild, healed file,
    source tree and favourites untouched.
  * >150k paths with >16k directories: cold build, first visible results,
    per-frame budget, memory, warm repeat search, incremental narrowing,
    cache save/load/verify/refresh at scale and status visibility (scanning,
    partial, limited rows/depth, stale, rebuilt).
  * lifecycle: query supersede/stale generation, root switch cancels work,
    project switch keeps the index usable, no temp files left behind.

Run from the repository root:
    python tests/check_sample_index_ui.py
"""
import glob
import re
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_panel
import gfx_preview as gfx

MOCK = r"""
-- Real time clock so the index slices itself inside one mock frame.
H.tbase=os.clock()
function reaper.time_precise() return H.time + (os.clock()-H.tbase) end

H.project="A"
H.bpm=128
H.version,H.fxReads,H.fileReads,H.dirReads,H.starts,H.ps=0,0,0,0,0,0
H.clicks={};H.writes=0;H.listening=nil;H.cue=0;H.adds=0;H.response=0;H.cancel=false
H.prefs={}
H.ext={A={},B={}}
H.deepAdd=nil

-- Small library C:/Lib/ with specials; mutation happens through H.special.
local function put(path,dirs,files) H.special=H.special or {}; H.special[path]={dirs=dirs,files=files} end
put("C:/Lib/",{"Loops","Perc","Unknown","Pack_140BPM_F#m_2bars","中文素材","peaks",".hidden","Deep","Mutable"},
    {"Root_128BPM_F#m_2bars.wav","Kick_125.wav","peaks.wav","notes.txt",".secret.wav"})
put("C:/Lib/Loops/",{},{"Vox_128BPM_F#m_2bars.wav","Bass_140_bpm_Db_minor_4bars.wav","Drum_Loop_90.wav",
                        "Hat_128BPM_C_maj_8bars.wav","Pad_124BPM_Gm_2bars.wav"})
put("C:/Lib/Perc/",{},{"Snare_Loop_140.wav","Clap_128BPM_Am_2bars.wav","Tom_100BPM_Em_1bar.wav"})
put("C:/Lib/Unknown/",{},{"808.wav","Kick_125_only.wav","Vocal_Chop.wav"})
put("C:/Lib/Pack_140BPM_F#m_2bars/",{},{"Vox_Loop.wav"})
put("C:/Lib/中文素材/",{},{"深夜_Snare_Loop_150.wav","底鼓_Kick_120BPM.wav"})
put("C:/Lib/peaks/",{},{"Must_Not_Index.wav"})
put("C:/Lib/.hidden/",{},{"Hidden_Secret.wav"})
put("C:/Lib/Mutable/",{"MoveTarget"},{"Old_Kick_128BPM_2bars.wav","Keep_Snare_One_Shot.wav","Gone_Tom.wav"})
put("C:/Lib/Mutable/MoveTarget/",{},{"Moved_Bass_140BPM_4bars.wav"})
-- 18-level chain (depth 19) that the old fixed 16-level walk truncated.
put("C:/Lib/Deep/",{"L1"},{})
put("C:/Lib/Deep/",{"L1"},{})
local deepPath="C:/Lib/Deep/"
for i=1,18 do
  deepPath=deepPath.."L"..i.."/"
  put(deepPath,i<18 and {("L"..(i+1))} or {},{})
end
put(deepPath,{},{"Deepest_Lib_Kick.wav"})
put("C:/Lim/",{"Sub"},{"Kick_01.wav","Snare_02.wav"})
put("C:/Lim/Sub/",{},(function() local t={} for i=1,18 do t[i]=("Loop_%02d.wav"):format(i) end return t end)())
put("C:/LimDeep/",{"D1"},{})
put("C:/LimDeep/D1/",{"D2"},{"Kick_D1.wav"})
put("C:/LimDeep/D1/D2/",{"D3"},{"Kick_D2.wav"})
put("C:/LimDeep/D1/D2/D3/",{},{"Kick_Deep_Limit.wav"})

-- Deepest directory of the 20-level Deep150 chain (L1/L2/.../L20).
H.deep150Last="C:/Deep150/Deep/"
for i=1,20 do H.deep150Last=H.deep150Last.."L"..i.."/" end

function reaper.EnumerateSubdirectories(path,i)
  H.dirReads=H.dirReads+1
  if i<0 then return nil end
  local e=H.special[path]
  if e then return e.dirs[i+1] end
  if path=="C:/Big24/" then
    if i<40 then return string.format("Pack_%02d",i) end
    if i==40 then return "peaks" end
    if i==41 then return ".hidden" end
    return nil
  end
  if path=="C:/Deep150/" then
    if i<40 then return string.format("Grp_%02d",i) end
    local ex={"Deep","中文素材","peaks",".hidden","PEAKS"}
    return ex[i-39]
  end
  local g=path:match("^C:/Deep150/Grp_(%d%d)/$")
  if g then
    if i<400 then return string.format("Set_%s_%03d",g,i) end
    return nil
  end
  if path=="C:/Deep150/Deep/" then return i==0 and "L1" or nil end
  local rest=path:match("^C:/Deep150/Deep/(.+)$")
  if rest and rest:match("^L%d+/") then
    local _,depth=rest:gsub("/","")
    if i==0 and depth<20 then return "L"..(depth+1) end
    return nil
  end
  return nil
end
function reaper.EnumerateFiles(path,i)
  H.fileReads=H.fileReads+1
  if i<0 then return nil end
  local e=H.special[path]
  if e then return e.files[i+1] end
  if path=="C:/Big24/" then return nil end
  local pack=path:match("^C:/Big24/Pack_(%d%d)/$")
  if pack then
    if i>=600 then return nil end
    local n=tonumber(pack)*600+i+1
    if i<400 then
      local bpm=120+(i%20)
      local key=({"Am","Cm","Dm","Em"})[(i%4)+1]
      local bars=({2,4,8})[(i%3)+1]
      return string.format("Loop_%05d_%dBPM_%s_%dbars.wav",n,bpm,key,bars)
    end
    return string.format("Kick_%05d.wav",n)
  end
  if path=="C:/Deep150/" then
    if i==0 then return "Kick_Root_128BPM_Am_2bars.wav" end
    if i==1 then return "peaks.wav" end
    return nil
  end
  local g,s=path:match("^C:/Deep150/Grp_(%d+)/Set_%d+_(%d+)/$")
  if g then
    if path==H.deepAdd and i==10 then return "Added_Late_140BPM.wav" end
    if i>=10 then return nil end
    local n=tonumber(g)*400+tonumber(s)
    local tag=string.format("%05d",n)
    if i==0 then return "Kick_"..tag.."_128BPM_Loop.wav"
    elseif i==1 then return "Bass_"..tag.."_140BPM_F#m_4bars.wav"
    elseif i==2 then return "Snare_"..tag.."_One_Shot.wav"
    elseif i==3 then return "Clap_"..tag.."_128BPM_Am_2bars.wav"
    elseif i==4 then return "Hat_"..tag.."_Loop.wav"
    elseif i==5 then return "深夜_808_"..tag..".wav"
    elseif i==6 then return "Perc_"..tag..".wav"
    elseif i==7 then return "Vocal_"..tag.."_128BPM_C_8bars.wav"
    elseif i==8 then return "FX_Riser_"..tag..".wav"
    else return "peaks.wav" end
  end
  if path==H.deep150Last then return i==0 and "Deepest_Kick_150BPM_Loop.wav" or nil end
  if path=="C:/Deep150/中文素材/" then return i==0 and "中文_Only.wav" or nil end
  if path=="C:/Deep150/peaks/" then return i==0 and "Ignored_Peaks_Dir.wav" or nil end
  if path=="C:/Deep150/.hidden/" then return i==0 and "Hidden_Ignored.wav" or nil end
  return nil
end

function reaper.EnumProjects() return H.project end
function reaper.CountTracks() return 0 end
function reaper.GetTrack() return nil end
function reaper.GetTrackGUID() return "tr" end
function reaper.ValidatePtr2() return false end
function reaper.GetMediaTrackInfo_Value() return 0 end
function reaper.SetMediaTrackInfo_Value() H.writes=H.writes+1 end
function reaper.GetSetMediaTrackInfo_String(t,k) return true,t and t.name or "" end
function reaper.GetTrackColor() return 0 end
function reaper.SetOnlyTrackSelected() end
function reaper.IsTrackSelected() return false end
function reaper.SetTrackSelected() end
function reaper.GetSelectedTrack() return nil end
function reaper.SetMixerScroll() end
function reaper.GetProjectStateChangeCount() return H.version end
function reaper.GetExtState(s,k) return H.prefs[k] or "" end
function reaper.SetExtState(s,k,v) H.prefs[k]=v end
function reaper.DeleteExtState(s,k) H.prefs[k]=nil end
function reaper.SetProjExtState(p,s,k,v) H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
function reaper.GetProjExtState(p,s,k) return H.ext[H.project][k] and 1 or 0,H.ext[H.project][k] or "" end
function reaper.GetResourcePath() return H.root or "." end
function reaper.EnumInstalledFX() return false end
function reaper.TrackFX_GetCount() return 0 end
function reaper.TrackFX_GetFXName() return true,"FX" end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.TrackFX_GetFloatingWindow() return nil end
function reaper.GetTrackNumSends() return 0 end
function reaper.GetTrackSendInfo_Value() return 0 end
function reaper.GetTrackSendName() return true,"" end
function reaper.GetCursorPosition() return 0 end
function reaper.GetToggleCommandState() return 0 end
function reaper.GetPlayPosition() return 0 end
function reaper.GetProjectLength() return 20 end
function reaper.SetEditCurPos(t) H.pos=t end
function reaper.GetSet_LoopTimeRange2() return 0,0,0 end
function reaper.GetSetRepeatEx() return 0 end
function reaper.TimeMap2_timeToBeats(p,t) return 0,0,4,0,4 end
function reaper.TimeMap_GetMeasureInfo() return 0 end
function reaper.TimeMap_GetTimeSigAtTime() return 4,4,H.bpm end
function reaper.CountTempoTimeSigMarkers() return 0 end
function reaper.GetMediaSourceLength() return 0.5,false end
function reaper.GetMediaSourceNumChannels() return 2 end
function reaper.new_array(n) return {} end
function reaper.PCM_Source_CreateFromFile(path) return path end
function reaper.PCM_Source_Destroy() end
function reaper.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  for i=1,n*ch do buf[i]=.1 end
  return n | 0x100000
end
function reaper.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-2 then H.listening=nil;return -1 end
  if ms==-1 then return H.listening and H.cue or -1 end
  if path~="" then H.listening=path;H.starts=H.starts+1 end
  if ms>=0 then H.cue=ms end
  return H.cue or 0
end
function reaper.CF_GetClipboard(clear) return H.clip or "" end
function gfx.showmenu(s) H.menu=s;return H.response or 0 end
function reaper.GetUserInputs(title,n,caption,val)
  H.dialog={title=title,n=n,caption=caption,val=val}
  if H.cancel then H.cancel=false;return false,"" end
  return true,H.text~=nil and H.text or ""
end
function reaper.MB() return 7 end
function reaper.kbd_getTextFromCmd(id) return "Main "..id end
function reaper.NamedCommandLookup() return 0 end
function reaper.ReverseNamedCommandLookup() return "" end
function reaper.OpenMediaExplorer() return true end
function reaper.ValidatePtr() return true end
function reaper.TrackFX_CopyToTrack() end
function reaper.CountSelectedMediaItems() return 0 end
function reaper.EnumProjectMarkers3() return 0 end
function reaper.GetLastColorThemeFile() return "" end
function reaper.file_exists() return true end
function reaper.GetMousePosition() return 0,0 end
function reaper.UpdateArrange() end
function reaper.atexit(f) H.exit=f end

-- Pump the exact tick the main loop calls without paying for a PIL draw on
-- every slice. Each iteration is one frame's index/query budget, timed in Lua.
-- Capture the work in flight outside the timed interval. A tick may finish
-- one phase and begin another. Heap deltas are context, not GC timings.
local function position(w)
  local st=w.sampleIdx
  local ix=st and st.idx
  if not ix then return "idle",0 end
  local b,v,res=ix.build,ix.verifyOp,st.result
  if ix.loadOp then return "load",ix.loadOp.parsed end
  if b then
    if b.phase=="prep" then return "refresh-prep",b.prepPos end
    if b.phase=="scan" then return b.refresh and "refresh" or "scan",b.rawN end
    if b.phase=="diff" then return "diff",b.movePos or 0 end
    return b.phase,b.outN
  end
  if v then
    if v.phase=="prep" then return "verify-prep",v.p end
    if v.job then return v.job.sub and "verify-dirs" or "verify-files",v.job.pos end
    return "verify",v.qhead
  end
  if res and not res.complete then
    if not res.qdone then return ix.saveOp and "save+query" or "query",res.q.scanned end
    return ix.saveOp and "save+emit" or "emit",#res.rows
  end
  if ix.saveOp then return "save",ix.saveOp.row end
  return "idle",0
end

function H.pump(w,mode,limit)
  limit=limit or 400000
  local clock=os.clock
  local n,maxms,total=0,0,0
  local startStage,first,endStage,last,delta
  local function cond()
    local st=w.sampleIdx
    local ix=st and st.idx
    if mode=="busy" then return w.searchBusy
    elseif mode=="partial" then
      local res=st and st.result
      if w.searchBusy and #w.fileRows>0 and res~=nil and not res.complete then return false end
      return w.searchBusy or (ix and (ix.build or ix.loadOp)) or
        (st and (st.phase=="scanning" or st.phase=="refreshing" or st.phase=="loading"))
    elseif mode=="index" then
      return (ix and (ix.build or ix.loadOp)) or (st and (st.phase=="scanning" or st.phase=="refreshing" or st.phase=="loading"))
    elseif mode=="save" then return ix and ix.saveOp~=nil
    elseif mode=="verify" then return ix and ix.verifyOp~=nil
    elseif mode=="all" then
      return w.searchBusy or (ix and (ix.build or ix.loadOp or ix.verifyOp or ix.saveOp)) or
        (st and (st.phase=="loading" or st.phase=="scanning" or st.phase=="refreshing"))
    end
    return false
  end
  while n<limit do
    if not cond() then break end
    local stage,at=position(w)
    local heap=collectgarbage("count")
    local a=clock()
    w:sampleIndexTick(reaper.time_precise())
    local d=(clock()-a)*1000
    if n==0 or d>maxms then
      maxms,startStage,first=d,stage,at
      endStage,last=position(w)
      delta=collectgarbage("count")-heap
    end
    total=total+d
    n=n+1
  end
  local peak=n==0 and "idle" or ("%s@%d -> %s@%d, heap %+.0f KiB"):format(
      startStage,first,endStage,last,delta)
  return n,maxms,total,cond() and 1 or 0,peak
end
"""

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


def cache_name(root):
    h = 2166136261
    for b in root.encode("utf-8"):
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return "sample_index_v1_%08x.tsv" % h


LIB_TREE_INITIAL = {
    "C:/Lib/": (["Loops", "Perc", "Unknown", "Pack_140BPM_F#m_2bars", "中文素材", "peaks", ".hidden", "Deep", "Mutable"],
                ["Root_128BPM_F#m_2bars.wav", "Kick_125.wav", "peaks.wav", "notes.txt", ".secret.wav"]),
    "C:/Lib/Loops/": ([], ["Vox_128BPM_F#m_2bars.wav", "Bass_140_bpm_Db_minor_4bars.wav", "Drum_Loop_90.wav",
                           "Hat_128BPM_C_maj_8bars.wav", "Pad_124BPM_Gm_2bars.wav"]),
    "C:/Lib/Perc/": ([], ["Snare_Loop_140.wav", "Clap_128BPM_Am_2bars.wav", "Tom_100BPM_Em_1bar.wav"]),
    "C:/Lib/Unknown/": ([], ["808.wav", "Kick_125_only.wav", "Vocal_Chop.wav"]),
    "C:/Lib/Pack_140BPM_F#m_2bars/": ([], ["Vox_Loop.wav"]),
    "C:/Lib/中文素材/": ([], ["深夜_Snare_Loop_150.wav", "底鼓_Kick_120BPM.wav"]),
    "C:/Lib/peaks/": ([], ["Must_Not_Index.wav"]),
    "C:/Lib/.hidden/": ([], ["Hidden_Secret.wav"]),
    "C:/Lib/Mutable/": (["MoveTarget"], ["Old_Kick_128BPM_2bars.wav", "Keep_Snare_One_Shot.wav", "Gone_Tom.wav"]),
    "C:/Lib/Mutable/MoveTarget/": ([], ["Moved_Bass_140BPM_4bars.wav"]),
}


def lib_tree():
    tree = dict(LIB_TREE_INITIAL)
    p = "C:/Lib/Deep/"
    for i in range(1, 19):
        d = "L" + str(i)
        tree[p] = ([d], [])
        p += d + "/"
    tree[p] = ([], ["Deepest_Lib_Kick.wav"])
    return tree


def reference_lib(tokens=(), ftype=None, category=None, kind_=None, tree=None):
    tree = tree or lib_tree()
    rows = []
    queue = [("C:/Lib/", "", None, None)]
    while queue:
        path, rel, dcat, dkind = queue.pop(0)
        dirs, files = tree.get(path, ([], []))
        for name in dirs:
            if name.startswith(".") or name.lower() == "peaks":
                continue
            g = words(name)
            queue.append((path + name + "/", rel + name + "/", classify(g) or dcat, kind(g) or dkind))
        for name in files:
            if name.startswith(".") or "." not in name:
                continue
            ext = name.rsplit(".", 1)[1].lower()
            if ext not in AUDIO:
                continue
            s = words(name)
            rows.append({
                "name": name, "rel": rel, "path": path + name, "type": ext.upper(),
                "category": classify(s) or dcat or "OTHER", "kind": kind(s) or dkind,
                "search": words(rel) + s,
            })
    toks = [words(t) for t in tokens]
    out = []
    for r in rows:
        if ftype and r["type"] != ftype:
            continue
        if category and r["category"] != category:
            continue
        if kind_ and r["kind"] != kind_:
            continue
        if any(t not in r["search"] for t in toks):
            continue
        out.append(r)
    out.sort(key=lambda r: (natural(r["name"]), r["name"], r["rel"]))
    return out


def rows_snapshot(work):
    out = []
    for i in range(1, len(work.fileRows) + 1):
        r = work.fileRows[i]
        out.append((str(r.name), str(r.path), str(r.rel), str(r.type), str(r.category or ""), str(r.kind or "")))
    return out


def ref_snapshot(rows):
    return [(r["name"], r["path"], r["rel"], r["type"], r["category"], r["kind"] or "") for r in rows]


def big24_expected(tokens=(), bpm_min=None, bpm_max=None, key=None, unknown_allowed=True):
    rows = []
    for p in range(40):
        rel = "Pack_%02d/" % p
        for i in range(600):
            n = p * 600 + i + 1
            if i < 400:
                bpm = 120 + (i % 20)
                k = ["Am", "Cm", "Dm", "Em"][i % 4]
                bars = [2, 4, 8][i % 3]
                name = "Loop_%05d_%dBPM_%s_%dbars.wav" % (n, bpm, k, bars)
                s = words(name)
                rows.append({"name": name, "rel": rel, "path": "C:/Big24/" + rel + name, "type": "WAV",
                             "category": classify(s) or "OTHER", "kind": kind(s),
                             "search": words(rel) + s, "bpm": bpm, "key": k, "bars": bars})
            else:
                name = "Kick_%05d.wav" % n
                s = words(name)
                rows.append({"name": name, "rel": rel, "path": "C:/Big24/" + rel + name, "type": "WAV",
                             "category": classify(s) or "OTHER", "kind": kind(s),
                             "search": words(rel) + s, "bpm": None, "key": None, "bars": None})
    toks = [words(t) for t in tokens]
    out = []
    for r in rows:
        if any(t not in r["search"] for t in toks):
            continue
        if bpm_min is not None or bpm_max is not None:
            b = r["bpm"]
            if b is None:
                if not unknown_allowed:
                    continue
            elif (bpm_min is not None and b < bpm_min) or (bpm_max is not None and b > bpm_max):
                continue
        if key is not None:
            if r["key"] is None:
                if not unknown_allowed:
                    continue
            elif r["key"].lower() != key.lower():
                continue
        out.append(r)
    out.sort(key=lambda r: (natural(r["name"]), r["name"], r["rel"]))
    return out


def start(code, tmp):
    with TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        entry = "last_draw = reaper.time_precise()\nloop()"
        script = Path(scratch) / build_panel.SCRIPT
        script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry), encoding="utf-8")
        with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
            p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    h.root = str(tmp)
    return p, h


def main():
    code = build_panel.assemble()
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        cache_root = Path(tmpdir)
        cache_dir = cache_root / "Scripts" / "MarineVSTAGE"
        cache_dir.mkdir(parents=True, exist_ok=True)
        p, h = start(code, cache_root)
        print(f"[bench] {p.rt.lua_implementation} / os.clock / sampleIndexTick")
        work, fit = h.work, h.fit

        def step(x=-200, y=-200, cap=0, ch=0, dt=.06):
            p.set_state(mx=x, my=y, cap=cap, ch=ch)
            p.step(dt)
            assert not h.err, h.err

        def lua(body, *args):
            return p.rt.eval("function(w, ...) " + body + " end")(work, *args)

        def pref(key):
            v = h.prefs[key]
            return None if v is None else str(v)

        def wait(cond, frames=80):
            for _ in range(frames):
                if cond():
                    return True
                step()
            return cond()

        def pump(mode, limit=400000):
            t = time.perf_counter()
            n, mx, tot, left, peak = lua("return H.pump(w, ...)", mode, limit)
            wall = time.perf_counter() - t
            if mx >= 40.0:
                print(f"[slow tick] {work.libraryRoot} {mode} {mx:.1f}ms {peak}")
            return {"ticks": int(n), "max_ms": float(mx), "total_ms": float(tot),
                    "wall": wall, "left": int(left), "peak": peak}

        def rack_texts():
            out = []
            rt = work.rackText
            if rt is not None:
                for a in rt.values():
                    out.append(str(a[1]))
            return out

        def status():
            return str(work.sampleIndexStatus(work))

        step()
        step()
        work.showSamples(work, True)
        work.fileFolder(work, "C:/Lib/")
        assert wait(lambda: work.scan is None and len(work.files) > 0)
        work.sampleWide = True
        work.rackNext = None
        step()
        assert p.rt.eval("function() return type(_G.H.work.sampleIndex) end")() == "table"
        assert p.rt.eval("function() return rawget(_G, 'sampleIndex') == nil end")()
        assert work.sampleIdx and work.sampleIdx.root == "C:/Lib/"

        # ---- Small library: exact rows, order, fields vs reference ----
        def search(q, frames=80):
            work.fileFilter(work, q)
            assert wait(lambda: not work.searchBusy, frames), ("search timeout", q, status())

        def set_filters(q="", category=None, kind_=None, ftype=None):
            lua("local c,k,t,d=...; w.fileCategory,w.fileKind,w.fileType=c,k,t; w:fileFilter(d)",
                category, kind_, ftype, q)
            assert wait(lambda: not work.searchBusy, 80), ("filter timeout", q, status())

        lua("w.fileCategory=nil; w.fileKind=nil; w.fileType=nil")
        for q in ("vox", "snare", "kick", "深夜", "peaks", "secret", "notes", "deepest", "perc"):
            search(q)
            got = rows_snapshot(work)
            exp = ref_snapshot(reference_lib([q]))
            assert got == exp, (q, got, exp)
        assert reference_lib(["secret"]) == [] and reference_lib(["notes"]) == []
        search("peaks")
        assert len(work.fileRows) == 1 and work.fileRows[1].path == "C:/Lib/peaks.wav"
        search("deepest")
        deepest = "C:/Lib/Deep/" + "/".join("L%d" % i for i in range(1, 19)) + "/Deepest_Lib_Kick.wav"
        assert len(work.fileRows) == 1 and work.fileRows[1].path == deepest
        assert work.fileRows[1].type == "WAV" and work.fileRows[1].category == "KICK"

        # Type / category / kind go through the same index query.
        set_filters("", category="SNARE")
        assert rows_snapshot(work) == ref_snapshot(reference_lib(category="SNARE"))
        set_filters("", kind_="LOOP", ftype="WAV")
        exp = ref_snapshot(reference_lib(kind_="LOOP", ftype="WAV"))
        assert rows_snapshot(work) == exp and len(exp) >= 6
        set_filters("wav", kind_="SHOT", ftype="WAV")
        assert rows_snapshot(work) == ref_snapshot(reference_lib(["wav"], kind_="SHOT", ftype="WAV"))
        set_filters("wav", category="KICK", ftype="WAV")
        assert rows_snapshot(work) == ref_snapshot(reference_lib(["wav"], category="KICK", ftype="WAV"))
        lua("w.fileCategory=nil; w.fileKind=nil; w.fileType=nil")

        # ---- Favourites, playback keep and manual tags stay consistent ----
        vox = "C:/Lib/Loops/Vox_128BPM_F#m_2bars.wav"
        search("vox")
        assert [r.name for r in work.fileRows.values()] == ["Vox_128BPM_F#m_2bars.wav", "Vox_Loop.wav"]
        lua("w:listen(w.fileRows[1],0)")
        assert work.playingFile == vox
        work.fileFilter(work, "vox")
        assert wait(lambda: not work.searchBusy)
        assert work.playingFile == vox
        step()
        assert "128 F#m 2b" in rack_texts()
        work.fileFilter(work, "kick")
        assert wait(lambda: not work.searchBusy)
        assert not work.playingFile

        search("vox")
        work.starSample(work, work.fileRows[1])
        fav_path = work.fileRows[1].path
        stars_before = pref("sampleStars1")
        assert fav_path == vox and stars_before and fav_path in stars_before
        work.fileFilter(work, "")
        assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)
        step()
        work.favoriteSamples(work)
        step()
        assert work.starSamples and len(work.fileRows) == 1 and work.fileRows[1].path == fav_path
        assert "128 F#m 2b" in rack_texts()
        work.favoriteSamples(work)
        assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)
        step()
        assert len(work.fileRows) == len(work.files) and pref("sampleStars1") == stars_before

        # Manual ExtState override wins over indexed automatic tags everywhere.
        lua("w:metaSetFix(...,{bpm=130,bars=4},nil)", vox)
        work.setMetaUnknown(work, False)
        work.setMetaBarsFilter(work, "4")
        assert wait(lambda: not work.searchBusy), status()
        got = sorted(r.name for r in work.fileRows.values())
        assert got == ["Bass_140_bpm_Db_minor_4bars.wav", "Moved_Bass_140BPM_4bars.wav", "Vox_128BPM_F#m_2bars.wav"], got
        step()
        assert "130 F#m 4b" in rack_texts()
        assert tuple(lua("local m=w:metaFor(...,w.fileRows[3]); return tostring(m.bpm),tostring(m.keyText),tostring(m.bars),m.manual.bpm==true", vox)) == ("130", "F#m", "4", True)
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)
        lua("w:metaSetFix(...,nil,nil)", vox)
        lua("w.metaUnknown=true")
        step()
        assert str(lua("local m=w:metaFor(...); return tostring(m.bpm)..' '..tostring(m.keyText)..' '..tostring(m.bars)", vox)) == "128 F#m 2"

        # ---- Search continues with SAMPLES closed, stale query cannot win ----
        work.showSamples(work, False)
        step()
        lua("w:fileFilter('vox'); w:fileFilter('kick')")
        assert wait(lambda: not work.searchBusy, 20)
        assert sorted(r.name for r in work.fileRows.values()) == sorted(r["name"] for r in reference_lib(["kick"]))
        work.showSamples(work, True)
        step()
        assert len(work.fileRows) == len(reference_lib(["kick"]))

        # ---- Refresh: add / remove / rename / move with visible diff ----
        search("wav")
        assert len(work.fileRows) == len(reference_lib(["wav"]))
        p.rt.execute(r'''
H.special["C:/Lib/Mutable/"]={dirs={"MovedHere"},files={"Renamed_Kick_128BPM_2bars.wav","Keep_Snare_One_Shot.wav"}}
H.special["C:/Lib/Mutable/MoveTarget/"]=nil
H.special["C:/Lib/Mutable/MovedHere/"]={dirs={},files={"Moved_Bass_140BPM_4bars.wav"}}
H.special["C:/Lib/AddedDir/"]={dirs={},files={"New_Added_140BPM_Loop.wav"}}
H.special["C:/Lib/"]["dirs"][#H.special["C:/Lib/"]["dirs"]+1]="AddedDir"
''')
        work.fileFolder(work, "C:/Lib/", True)
        assert wait(lambda: work.scan is None, 20)
        pump("busy")
        step()
        st = work.sampleIdx
        d = st.lastDiff
        assert st.event == "refresh" and d is not None, (st.event, d)
        assert (d.added, d.removed, d.renamed, d.moved, d.dirsAdded, d.dirsRemoved) == (1, 1, 1, 1, 2, 1), d
        names = sorted(x.name for x in work.fileRows.values())
        assert "Renamed_Kick_128BPM_2bars.wav" in names and "New_Added_140BPM_Loop.wav" in names
        assert "Moved_Bass_140BPM_4bars.wav" in names and "Keep_Snare_One_Shot.wav" in names
        assert "Gone_Tom.wav" not in names and "Old_Kick_128BPM_2bars.wav" not in names
        paths = [x.path for x in work.fileRows.values()]
        assert "C:/Lib/Mutable/MovedHere/Moved_Bass_140BPM_4bars.wav" in paths
        assert "C:/Lib/AddedDir/New_Added_140BPM_Loop.wav" in paths
        assert not any("MoveTarget" in x for x in paths)
        assert str(work.msg or "").startswith("INDEX +1 -1 R1 M1"), work.msg
        search("renamed")
        assert len(work.fileRows) == 1 and work.fileRows[1].rel == "Mutable/"
        pump("save")
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)
        lib_cache = cache_dir / cache_name("C:/Lib/")
        assert lib_cache.exists()

        # ---- 24k: cold metadata search, cached narrowing, no re-listing ----
        work.fileFolder(work, "C:/Big24/")
        assert wait(lambda: work.scan is None)
        work.sampleWide = True
        work.rackNext = None
        step()
        assert work.sampleIdx.root == "C:/Big24/" and status() in ("idle", "loading", "scanning")
        reads0, dirs0 = int(h.fileReads), int(h.dirReads)
        # Ask Lua for the visible prefix. Python's len/values on a Lupa
        # proxy only see raw slots, bypassing the result view's metamethods.
        def row_count():
            return int(lua("return #w.fileRows"))

        builds0 = int(work.metaBuilds or 0)
        t0 = time.perf_counter()
        work.setMetaBpmRange(work, "126-130")
        step()
        assert status() == "scanning", status()
        assert any(("INDEX" in s) or ("LOAD" in s) for s in rack_texts()), rack_texts()
        r_cold = pump("busy")
        cold = time.perf_counter() - t0
        assert wait(lambda: not work.searchBusy)
        assert row_count() == 12000, row_count()
        assert lua("return rawget(w.fileRows,1)==nil and #w.sampleIdx.result.filtered==12000")
        exp = big24_expected(bpm_min=126, bpm_max=130)
        assert len(exp) == 12000
        got = [(x.name, x.rel) for x in (work.fileRows[i] for i in range(1, row_count() + 1))]
        assert got == [(x["name"], x["rel"]) for x in exp], got[:3]
        assert int(h.fileReads) > reads0 and int(h.dirReads) > dirs0
        assert int(work.metaBuilds) - builds0 == 24000, (work.metaBuilds, builds0)
        pump("save")
        assert work.sampleIdx.cacheState == "saved"
        c24 = cache_dir / cache_name("C:/Big24/")
        assert c24.exists() and c24.stat().st_size > 200000, c24
        reads1, dirs1 = int(h.fileReads), int(h.dirReads)
        builds1 = int(work.metaBuilds)

        # Cached narrowing must not enumerate or parse again.
        work.setMetaUnknown(work, False)
        assert wait(lambda: not work.searchBusy)
        assert row_count() == 4000, row_count()
        work.setMetaBpmRange(work, "124-132")
        work.setMetaUnknown(work, True)
        assert wait(lambda: not work.searchBusy)
        assert row_count() == len(big24_expected(bpm_min=124, bpm_max=132))
        assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1
        assert int(work.metaBuilds) == builds1
        work.setMetaKeyFilter(work, "Am")
        assert wait(lambda: not work.searchBusy)
        assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)

        def timed_search(q, expect, check_no_io=True):
            t = time.perf_counter()
            work.fileFilter(work, q)
            pump("busy")
            assert wait(lambda: not work.searchBusy)
            el = time.perf_counter() - t
            assert row_count() == expect, (q, row_count(), expect)
            if check_no_io:
                assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1, (q, h.fileReads, reads1)
                assert int(work.metaBuilds) == builds1, (q, work.metaBuilds, builds1)
            return el

        el_loop = timed_search("loop", 16000)
        loop_rows = work.fileRows
        assert [(loop_rows[i].name, loop_rows[i].rel) for i in range(1, row_count() + 1)] == \
               [(x["name"], x["rel"]) for x in big24_expected(["loop"])]
        del loop_rows
        el_kick = timed_search("kick", 8000)
        t = time.perf_counter()
        work.fileFilter(work, "loop 12")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        el_narrow = time.perf_counter() - t
        res = work.sampleIdx.result
        expect_narrow = len(big24_expected(["loop", "12"]))
        assert row_count() == expect_narrow and expect_narrow > 0, (row_count(), expect_narrow)
        assert res.q.reused and res.q.scanned == 16000, (res.q.reused, res.q.scanned)
        assert int(h.fileReads) == reads1 and int(h.dirReads) == dirs1 and int(work.metaBuilds) == builds1
        print(f"[bench] 24k: cold {cold*1000:.0f}ms (tick max {r_cold['max_ms']:.1f}ms, {r_cold['peak']}), "
              f"warm loop {el_loop*1000:.1f}ms, kick {el_kick*1000:.1f}ms, narrow {el_narrow*1000:.1f}ms "
              f"(scan {res.q.scanned} rows)")

        # ---- Favourites + versioned cache: reload, delete, corrupt, heal ----
        work.fileFilter(work, "kick")
        assert wait(lambda: not work.searchBusy)
        fav_row = work.fileRows[1]
        fav24 = str(fav_row.path)
        work.starSample(work, fav_row)
        stars24 = pref("sampleStars1")
        stars_pages24 = pref("sampleStarPages")
        assert fav24 in stars24 and fav_path in stars24

        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.searchBusy and not work.fileDeep)
        lua("w:sampleIndexReset(w.libraryRoot)")
        assert work.sampleIdx.phase == "loading"
        r_load = pump("index")
        assert work.sampleIdx.loadedFromCache and int(work.sampleIdx.idx.listed) == 0, (work.sampleIdx.loadedFromCache, work.sampleIdx.idx.listed)
        r_verify = pump("verify")
        assert work.sampleIdx.idx.isStale(work.sampleIdx.idx) == False
        assert status() == "cached", status()
        el_cache = timed_search("kick", 8000, check_no_io=False)
        assert work.sampleIdx.loadedFromCache and work.sampleIdx.idx.build is None
        print(f"[bench] 24k cache: load {r_load['wall']*1000:.0f}ms, verify {r_verify['wall']*1000:.0f}ms, "
              f"search {el_cache*1000:.1f}ms")
        assert pref("sampleStars1") == stars24 and pref("sampleStarPages") == stars_pages24
        assert work.starSet[fav24] and str(work.starPaths[len(work.starPaths)]) == fav24

        # Delete the cache: rebuild quietly, favourites and mock files untouched.
        c24.unlink()
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.fileDeep)
        lua("w:sampleIndexReset(w.libraryRoot)")
        assert work.sampleIdx.cacheState == "missing" and work.sampleIdx.phase == "cold"
        work.fileFilter(work, "kick")
        r_rebuild = pump("busy")
        assert wait(lambda: not work.searchBusy)
        assert row_count() == 8000 and not work.sampleIdx.loadedFromCache
        pump("save")
        assert c24.exists() and work.sampleIdx.cacheState == "saved"
        assert pref("sampleStars1") == stars24 and work.starSet[fav24]

        # Mid-file corruption (bad CRC / count) triggers a visible rebuild.
        raw = bytearray(c24.read_bytes())
        mid = len(raw) // 2
        raw[mid] = ord("X") if raw[mid] != ord("X") else ord("Y")
        c24.write_bytes(bytes(raw))
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.fileDeep)
        lua("w:sampleIndexReset(w.libraryRoot)")
        work.fileFilter(work, "kick")
        r_corrupt = pump("busy")
        step()
        assert wait(lambda: not work.searchBusy)
        st = work.sampleIdx
        assert st.rebuilt == True and str(st.cacheError) in ("corrupt", "count", "truncated", "format"), st.cacheError
        assert row_count() == 8000
        assert "CACHE REBUILT" in rack_texts(), rack_texts()
        assert "REBUILT" in str(work.msg or ""), work.msg
        pump("save")
        assert st.cacheState == "saved" and st.cacheError is None
        # Healed cache loads cleanly again.
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.fileDeep)
        lua("w:sampleIndexReset(w.libraryRoot)")
        pump("index")
        assert work.sampleIdx.loadedFromCache and int(work.sampleIdx.idx.listed) == 0
        pump("verify")
        assert not work.sampleIdx.idx.isStale(work.sampleIdx.idx)
        assert pref("sampleStars1") == stars24 and work.starSet[fav24]

        # Wrong format version is rejected at open and rebuilt visibly.
        raw = c24.read_bytes()
        first, rest = raw.split(b"\n", 1)
        c24.write_bytes(b"MARINESAMPLEINDEX\t999\n" + rest)
        lua("w:sampleIndexReset(w.libraryRoot)")
        step()
        st = work.sampleIdx
        assert st.rebuilt == True and st.cacheError == "version", st.cacheError
        joined = " ".join(rack_texts())
        assert "CACHE REBUILT" in joined or "INDEX" in joined, rack_texts()
        work.fileFilter(work, "kick")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        assert row_count() == 8000
        pump("save")
        assert st.cacheState == "saved"
        assert pref("sampleStars1") == stars24 and work.starSet[fav24]

        # Project switch keeps the index usable and schedules a clean check.
        work.fileFilter(work, "kick")
        assert wait(lambda: not work.searchBusy)
        h.project = "B"
        step()
        assert work.sampleIdx and work.sampleIdx.root == "C:/Big24/"
        # A project change folds the sample browser; the index and its rows stay.
        assert not work.fileOpen and row_count() == 8000
        work.showSamples(work, True)
        step()
        pump("verify")
        assert not work.sampleIdx.idx.isStale(work.sampleIdx.idx)
        assert row_count() == 8000
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.fileDeep)

        # ---- 150k+ paths / 16k+ directories: build, query, cache, memory ----
        work.fileFolder(work, "C:/Deep150/")
        assert wait(lambda: work.scan is None and len(work.files) > 0)
        work.sampleWide = True
        work.rackNext = None
        step()
        assert work.sampleIdx.root == "C:/Deep150/" and work.sampleIdx.cacheState == "missing"
        lua("collectgarbage('collect')")
        mem_before = float(lua("return collectgarbage('count')"))
        reads_d0, dirs_d0 = int(h.fileReads), int(h.dirReads)
        base = []
        for _ in range(4):
            t = time.perf_counter(); step(); base.append(time.perf_counter() - t)
        base_med = sorted(base)[len(base) // 2]

        t_cold = time.perf_counter()
        work.fileFilter(work, "snare")
        seen_status = set()
        seen_badge = False
        worst_ui = 0.0
        for _ in range(3):
            t = time.perf_counter(); step(); worst_ui = max(worst_ui, time.perf_counter() - t)
            seen_status.add(status())
            texts = rack_texts()
            if any(("INDEX" in s) or ("LOAD" in s) for s in texts):
                seen_badge = True
        assert "scanning" in seen_status, seen_status
        assert seen_badge, rack_texts()
        r_partial = pump("partial")
        assert r_partial["ticks"] > 5, r_partial
        st = work.sampleIdx
        partial_n = row_count()
        assert 0 < partial_n < 16000 and work.searchBusy, partial_n
        t_first = time.perf_counter() - t_cold
        for _ in range(2):
            t = time.perf_counter(); step(); worst_ui = max(worst_ui, time.perf_counter() - t)
        texts = rack_texts()
        assert any(s.startswith("SCAN") or s.startswith("FILTER") for s in texts), texts
        assert status() == "querying", status()
        r_finish = pump("busy")
        assert wait(lambda: not work.searchBusy)
        cold150 = time.perf_counter() - t_cold
        assert row_count() == 16000, row_count()
        first = work.fileRows[1]
        assert first.name == "Snare_00000_One_Shot.wav", first.name
        assert first.path == "C:/Deep150/Grp_00/Set_00_000/Snare_00000_One_Shot.wav", first.path
        assert (first.rel, first.type, first.category, first.kind) == ("Grp_00/Set_00_000/", "WAV", "SNARE", "SHOT")
        second = work.fileRows[2]
        assert second.name == "Snare_00001_One_Shot.wav" and second.rel == "Grp_00/Set_00_001/"
        assert second.category == "SNARE" and work.fileRows[2].index > work.fileRows[1].index
        assert int(h.fileReads) > reads_d0 and int(h.dirReads) > dirs_d0
        stats = st.idx.stats(st.idx)
        assert stats.rows == 176066 and stats.dirs == 16062 and stats.files == 160004, (stats.rows, stats.dirs, stats.files)
        assert stats.limited == False and stats.partial == False

        r_save150 = pump("save")
        assert st.cacheState == "saved"
        c150 = cache_dir / cache_name("C:/Deep150/")
        assert c150.exists() and c150.stat().st_size > 2000000, (c150, c150.exists())
        lua("collectgarbage('collect')")
        mem_after = float(lua("return collectgarbage('count')"))
        cache_keys = int(lua("local n=0 for _ in pairs(w.metaCache or {}) do n=n+1 end return n"))
        assert cache_keys < 500, cache_keys
        slowest = max((r_partial, r_finish, r_save150), key=lambda phase: phase["max_ms"])
        tick_max = slowest["max_ms"]
        print(f"[bench] 150k: rows={stats.rows} dirs={stats.dirs} files={stats.files} "
              f"cold {cold150*1000:.0f}ms (first slice {t_first*1000:.0f}ms, ui frame {worst_ui*1000:.1f}ms, "
              f"idle frame {base_med*1000:.1f}ms, tick max {tick_max:.1f}ms, {slowest['peak']}), "
              f"save {r_save150['wall']*1000:.0f}ms, "
              f"index~{stats.bytes/1048576:.1f}MB, lua_delta={(mem_after-mem_before)/1024:.1f}MB, "
              f"metaCache={cache_keys}, cache={c150.stat().st_size/1048576:.1f}MB")
        assert tick_max < 40.0, slowest
        assert worst_ui < 0.5, worst_ui
        assert 25 * 1048576 < stats.bytes < 90 * 1048576, stats.bytes

        reads_d1, dirs_d1 = int(h.fileReads), int(h.dirReads)

        def timed150(q, expect):
            t = time.perf_counter()
            work.fileFilter(work, q)
            pump("busy")
            assert wait(lambda: not work.searchBusy)
            el = time.perf_counter() - t
            assert row_count() == expect, (q, row_count(), expect)
            assert int(h.fileReads) == reads_d1 and int(h.dirReads) == dirs_d1, (q, h.fileReads, reads_d1)
            return el

        el_repeat = timed150("snare", 16000)
        res = work.sampleIdx.result
        assert res.q.exact and res.q.reused and res.q.scanned == 0, (res.q.exact, res.q.reused, res.q.scanned)
        el_kick150 = timed150("kick", 16002)
        kick_ends = (str(work.fileRows[1].name), str(work.fileRows[16002].name))
        assert kick_ends == ("Deepest_Kick_150BPM_Loop.wav", "Kick_Root_128BPM_Am_2bars.wav"), kick_ends

        t = time.perf_counter()
        work.fileFilter(work, "kick 00001")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        el_narrow150 = time.perf_counter() - t
        res = work.sampleIdx.result
        assert row_count() == 1 and work.fileRows[1].name == "Kick_00001_128BPM_Loop.wav"
        narrow_scanned = int(res.q.scanned)
        assert res.q.reused and narrow_scanned == 16002, (res.q.reused, res.q.scanned)
        assert int(h.fileReads) == reads_d1 and int(h.dirReads) == dirs_d1

        timed150("peaks", 16001)
        assert work.fileRows[1].path == "C:/Deep150/peaks.wav"
        assert work.fileRows[2].rel == "Grp_00/Set_00_000/" and work.fileRows[2].name == "peaks.wav"
        assert work.fileRows[2].category == "OTHER"
        timed150("深夜", 16000)
        timed150("中文", 1)
        assert work.fileRows[1].name == "中文_Only.wav" and work.fileRows[1].rel == "中文素材/"
        # Rows collide in a bounded view cache. Holding an earlier selection
        # across those collisions must never rebind its filename or path.
        assert first.name == "Snare_00000_One_Shot.wav"
        assert first.path == "C:/Deep150/Grp_00/Set_00_000/Snare_00000_One_Shot.wav"
        views = lua("local n=0 for k in pairs(w.sampleIdx.views) do if type(k)=='number' then n=n+1 end end return n")
        assert 0 < views <= 32768, views
        work.fileFilter(work, "ignored")
        pump("busy")
        assert wait(lambda: not work.searchBusy) and row_count() == 0

        # ---- Repeat-edit counters and playback while SAMPLES is closed ----
        work.fileFilter(work, "snare")
        work.showSamples(work, False)
        step()
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        assert row_count() == 16000
        assert int(h.fileReads) == reads_d1 and int(h.dirReads) == dirs_d1
        work.showSamples(work, True)
        work.sampleWide = True; work.rackNext = None
        step()
        assert row_count() == 16000
        print(f"[bench] 150k warm: repeat 'snare' {el_repeat*1000:.1f}ms (snapshot, 0 scanned), "
              f"'kick' {el_kick150*1000:.1f}ms, narrow {el_narrow150*1000:.1f}ms "
              f"(scan {narrow_scanned} of {stats.rows})")

        # ---- 150k cache reload, background verify, stale detection, refresh ----
        p.rt.execute('H.deepAdd="C:/Deep150/Grp_05/Set_05_007/"')
        work.fileAction(work, "clear")
        assert wait(lambda: work.scan is None and not work.fileDeep)
        pump("save")
        lua("w:sampleIndexReset(w.libraryRoot)")
        assert work.sampleIdx.phase == "loading"
        r_load150 = pump("index")
        assert work.sampleIdx.loadedFromCache and int(work.sampleIdx.idx.listed) == 0, work.sampleIdx.idx.listed
        r_verify150 = pump("verify")
        assert work.sampleIdx.idx.isStale(work.sampleIdx.idx) == True
        assert status() == "stale", status()
        work.rackNext = None
        step()
        assert "STALE +1 -0" in rack_texts(), rack_texts()
        assert "STALE" in str(work.msg or ""), work.msg

        t = time.perf_counter()
        work.fileFilter(work, "snare")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        el_cached_search = time.perf_counter() - t
        assert row_count() == 16000 and work.sampleIdx.idx.build is None
        assert work.fileRows[1].name == "Snare_00000_One_Shot.wav"

        # Refresh picks up the late file, reuses metadata and clears stale.
        work.fileFolder(work, "C:/Deep150/", True)
        assert wait(lambda: work.scan is None, 20)
        refreshed = pump("busy")
        print(f"[bench] 150k refresh: {refreshed['wall']*1000:.0f}ms in pump, "
              f"tick max {refreshed['max_ms']:.1f}ms, {refreshed['peak']}")
        assert wait(lambda: not work.searchBusy)
        st = work.sampleIdx
        assert st.event == "refresh" and st.idx.isStale(st.idx) == False
        d = st.lastDiff
        assert d and d.added == 1 and d.removed == 0 and d.renamed == 0 and d.moved == 0, d
        s2 = st.idx.stats(st.idx)
        assert s2.rows == 176067 and s2.files == 160005, (s2.rows, s2.files)
        pump("save")
        assert st.cacheState == "saved"
        work.fileFilter(work, "added late")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        assert len(work.fileRows) == 1 and work.fileRows[1].name == "Added_Late_140BPM.wav"
        print(f"[bench] 150k cache: load {r_load150['wall']*1000:.0f}ms (tick max {float(r_load150['max_ms']):.1f}ms), "
              f"verify {r_verify150['wall']*1000:.0f}ms (stale +1), cached search {el_cached_search*1000:.1f}ms")
        assert c150.stat().st_size > 2000000

        # ---- Limited scans stay visible (rows / depth) ----
        work.fileFolder(work, "C:/Lim/")
        assert wait(lambda: work.scan is None)
        lua("w.sampleIdx.idx.limits.maxRows=10")
        work.sampleWide = True; work.rackNext = None
        work.fileFilter(work, "wav")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        step()
        st = work.sampleIdx
        assert status() == "limited:rows", status()
        assert st.idx.limited and st.idx.limitReason == "rows"
        assert 0 < len(work.fileRows) < 18, len(work.fileRows)
        assert any(s.startswith("LIMIT ROWS") for s in rack_texts()), rack_texts()
        assert "INDEX LIMIT / ROWS" in str(work.msg or ""), work.msg

        work.fileFolder(work, "C:/LimDeep/")
        assert wait(lambda: work.scan is None)
        lua("w.sampleIdx.idx.limits.maxDepth=2")
        work.fileFilter(work, "kick")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        work.rackNext = None
        step()
        st = work.sampleIdx
        assert status() == "limited:depth", status()
        assert st.idx.limited and st.idx.limitReason == "depth"
        names = [r.name for r in work.fileRows.values()]
        assert "Kick_Deep_Limit.wav" not in names and "Kick_D2.wav" in names, names
        joined = " ".join(rack_texts())
        assert "LIMIT DEPTH" in joined, rack_texts()

        # ---- Cancel on root switch leaves no temp file and recovers ----
        old = work.sampleIdx
        work.sampleIndexRequestRefresh(work)
        step()
        work.fileFolder(work, "C:/Lib/")
        assert work.sampleIdx.root == "C:/Lib/" and work.sampleIdx is not old
        assert old.idx.build is None and old.idx.saveOp is None and old.idx.loadOp is None
        left = glob.glob(str(cache_dir / "*.tmp"))
        assert not left, left
        work.fileFilter(work, "vox")
        pump("busy")
        assert wait(lambda: not work.searchBusy)
        assert len(work.fileRows) == 2
        assert pref("sampleStars1") == stars24 and work.starSet[fav24]

        print("OK: D01 sample index UI, cache, refresh, limits, visibility and 24k/150k benchmarks complete")


if __name__ == "__main__":
    if "--lua54" in sys.argv:
        from lupa import lua54
        gfx.lupa = lua54
    main()
