"""D02 collect project media, offline detection and batch relink preview.

Uses real temporary projects and audio files (Chinese paths and same-name
samples included) behind a small Python filesystem injected into the Lua
action, plus one default-backend run on an ASCII temporary folder. The
REAPER API is mocked strictly: take sources are distinct objects, a double
destroy or a write outside an undo block is flagged.
"""
import base64
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
local r=reaper
H.project,H.version,H.ext,H.global="A",0,{A={},B={},C={},D={},E={}},{}
H.sel=1 H.exists=true H.ps=0 H.pos=0 H.projlen=20 H.seq=0 H.trial=nil H.restored=0
H.offline={} H.nowave={}
H.tr={{ID="a",name="KICK",IP_TRACKNUMBER=1,I_FXEN=1,D_VOL=1}}
H.files={}
function r.GetSelectedTrack() return H.tracks and H.tracks[1] or nil end
function r.Track_GetPeakInfo() return 0.2 end
function r.TrackFX_GetCount() return 0 end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetFXName() return true,"" end
function r.TrackFX_GetOffline() return false end
function r.GetTrackNumSends() return 0 end
function r.TrackList_AdjustWindows() end
function r.GetToggleCommandState() return 0 end
function r.MarineDeck_Audition() return -1 end
function r.ReverseNamedCommandLookup() end
function r.NamedCommandLookup() return 0 end
function r.kbd_getTextFromCmd(id) return "Main "..id end
function r.GetToggleCommandStateEx() return 0 end
function r.CF_GetClipboard() return "" end
function r.GetMousePosition() return 0,0 end
function r.TrackCtl_SetToolTip() end
function r.MB() end
function r.atexit(f) H.exit=f end
function r.GetResourcePath() return "MARINE" end
H.theme="MarinePocketStage.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.OpenColorThemeFile(path) H.theme=path end
function r.GetOS() return "Win64" end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.GetExtState(s,k) if H.global==nil then H.global={} end return H.global[k] or "" end
function r.SetExtState(s,k,v) if H.global==nil then H.global={} end H.global[k]=v end
function r.DeleteExtState(s,k) if H.global==nil then H.global={} end H.global[k]=nil end
function r.GetProjExtState(p,s,k)
  local t=H.ext[H.project] or {}
  local v=t[k]
  if v==nil or v=="" then return 0,"" end
  return 1,v
end
function r.SetProjExtState(p,s,k,v)
  H.ext[H.project]=H.ext[H.project] or {}
  local old=H.ext[H.project][k]
  local new=(v~="" and v or nil)
  if old~=new then
    H.ext[H.project][k]=new
    H.version=H.version+1
    H.extWrites=H.extWrites+1
  end
end
function r.EnumProjExtState(p,s,i)
  local n=0
  for k,v in pairs(H.ext[H.project] or {}) do
    if n==i then return true,k,v end
    n=n+1
  end
  return false
end
function r.ValidatePtr(p,kind) return p~=nil end
function r.ValidatePtr2(p,t,kind) return t~=nil end
function r.Track_GetPeakInfo() return 0 end
function r.SetOnlyTrackSelected(t) H.sel=1 end
function r.GetSetMediaTrackInfo_String(t) return true,(t and t.name) or "TRACK" end
function r.GetMediaTrackInfo_Value(t,k) return (t and t[k]) or 0 end
function r.SetMediaTrackInfo_Value(t,k,v) H.writes=(H.writes or 0)+1 t[k]=v end
function r.GetTrackGUID(t) return (t and t.guid) or "tr" end
function r.CountTracks() return H.tracks and #H.tracks or 0 end
function r.GetTrack(p,i) return H.tracks and H.tracks[i+1] or nil end
function r.CountTrackMediaItems(tr) return (tr and tr.items and #tr.items) or 0 end
function r.GetTrackMediaItem(tr,i) return tr.items[i+1] end
function r.CountTakes(it) return #(it.takes or {}) end
function r.GetTake(it,i) return it.takes and it.takes[i+1] or nil end
function r.GetActiveTake(it) return it and it.takes and it.takes[1] or nil end
function r.TakeIsMIDI(take) return take~=nil and take.midi==true end
function r.GetMediaItemTake_Source(take) return take and take.src or nil end
function r.SetMediaItemTake_Source(take,src)
  if H.failSet and take.name and (H.failSet[take.name] or 0)>0 then
    H.failSet[take.name]=H.failSet[take.name]-1
    return false
  end
  if H.block then H.setInBlock=(H.setInBlock or 0)+1 else H.setOutBlock=(H.setOutBlock or 0)+1 end
  H.rewires[#H.rewires+1]={take=take,from=take.src,to=src}
  take.src=src
  H.setCalls=(H.setCalls or 0)+1
  return true
end
function r.GetMediaSourceFileName(src)
  if type(src)=="table" then return src.path end
  return src
end
function r.GetMediaSourceParent() return nil end
function r.GetMediaSourceNumChannels(src) return 2 end
function r.PCM_Source_CreateFromFile(path)
  if type(path)~="string" or path=="" then return nil end
  if H.failCreate and (H.failCreate[path] or 0)>0 then
    H.failCreate[path]=H.failCreate[path]-1
    return nil
  end
  if py_exists(path)~=1 then return nil end
  return {path=path}
end
function r.PCM_Source_Destroy(src)
  if type(src)~="table" then H.badDestroy=(H.badDestroy or 0)+1 return end
  if src.dead then H.doubleDestroy=(H.doubleDestroy or 0)+1 end
  src.dead=true
  H.destroyed[#H.destroyed+1]=src.path
end
function r.GetMediaSourceLength(src)
  local p=type(src)=="table" and src.path or src
  local d=py_dur(p)
  if not d or d<=0 then return 0,false end
  return d,false
end
function r.GetMediaSourceSampleRate() return 1000 end
function r.PCM_Source_GetPeaks() return 0 end
function r.PCM_Source_BuildPeaks() return 0 end
function r.file_exists(path) return py_exists(path)==1 end
function r.GetProjectPath(buf,proj) return H.projDir or "" end
function r.GetProjectPathEx(proj,buf) return H.projDir or "" end
function r.Main_SaveProject(proj,force)
  H.saveCalls=H.saveCalls+1
  H.projDir=H.saveTo or ""
  return true
end
function r.RecursiveCreateDirectory(path,n) return py_mkdir(path) end
function r.EnumerateFiles(dir,i) return py_ls(dir,i,0) end
function r.EnumerateSubdirectories(dir,i) return py_ls(dir,i,1) end
function r.GetUserInputs(title,n,fields,default)
  H.inputs={title=title,fields=fields,default=default}
  H.inputCalls=(H.inputCalls or 0)+1
  if H.inputCancel then return false,"" end
  local v=H.text
  if v==nil then v=default end
  return true,v
end
function r.CountSelectedMediaItems() return H.item and 1 or 0 end
function r.GetSelectedMediaItem(p,i) return H.item end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
function r.Undo_BeginBlock2()
  assert(not H.block,"nested undo block")
  H.block=true
  H.undoBegins=H.undoBegins+1
end
function r.Undo_EndBlock2(proj,desc,flags)
  assert(H.block,"undo end without begin")
  H.block=false
  H.undoEnds=H.undoEnds+1
  H.undoDescs[#H.undoDescs+1]=desc
end
function r.Undo_OnStateChangeEx2() H.undos=(H.undos or 0)+1 end
function r.UpdateArrange() H.arrange=(H.arrange or 0)+1 end
function r.UpdateItemInProject() H.itemUpdates=(H.itemUpdates or 0)+1 end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b) if set then H.a=a H.b=b end return H.a or 0,H.b or 0 end
function r.GetSetRepeatEx(p,v) return 0 end
function r.TimeMap2_timeToBeats(p,t) return 0,0,4,0,4 end
function r.TimeMap_GetMeasureInfo(p,i) return 0 end
function r.TimeMap2_beatsToTime(p,beat,bar) return 0 end
function r.GetCursorPosition() return H.pos end
function r.SetEditCurPos(t) H.pos=t end
function r.SetCurrentBPM() end
function r.SetTempoTimeSigMarker() return true end
function r.CountTempoTimeSigMarkers() return 0 end
function r.EnumProjectMarkers3() return 0 end
function r.CountProjectMarkers() return 0,0 end
function r.Marker_GetInfo() return 0,0,0,0,0 end
function r.GetMediaItemTakeInfo_Value(it,k) return it[k] or 0 end
function r.GetSetMediaItemTakeInfo_String(it,k,v) if v~="" then it.takeName=v end return true,it.takeName or "" end
function r.GetTakeName(t) return t.takeName or "Take label" end
function r.GetTakeNumStretchMarkers() return 0 end
function r.TakeNameFromTake() return "" end
function r.MarineDeck_Compare(file,token,op)
  if op==0 then H.trial=nil return 0 end
  if op==2 then return -1 end
  return -1
end
function gfx.showmenu(items)
  H.menu=items
  H.menuLog[#H.menuLog+1]=items
  local q=H.responses
  if q and #q>0 then return table.remove(q,1) end
  return H.response or 0
end
H.fs={}
H.projDir="" H.menuLog={} H.responses={} H.response=0 H.text=nil H.inputCancel=false
H.saveTo="" H.saveCalls=0 H.extWrites=0 H.undoBegins=0 H.undoEnds=0 H.undoDescs={}
H.block=false H.destroyed={} H.rewires={} H.tracks={}
function H.setItems(spec)
  H.tracks={}
  local tr={name="TR 1",guid="tr1",IP_TRACKNUMBER=1,I_NCHAN=2,items={}}
  H.tracks[1]=tr
  for _,sp in ipairs(spec or {}) do
    local item={takes={}}
    for _,t in ipairs(sp.takes or {}) do
      item.takes[#item.takes+1]={src={path=t[1]},midi=t[2] and true or false,name=t[3]}
    end
    tr.items[#tr.items+1]=item
  end
  return tr
end
function H.takeList()
  local out={}
  for _,tr in ipairs(H.tracks) do
    for _,it in ipairs(tr.items) do
      for _,tk in ipairs(it.takes) do
        out[#out+1]=(tk.midi and "MIDI:" or "")..(type(tk.src)=="table" and tk.src.path or tostring(tk.src))
      end
    end
  end
  return out
end
function H.takePaths() return table.concat(H.takeList(),"\n") end
function H.durations()
  local out={}
  for _,tr in ipairs(H.tracks) do
    for _,it in ipairs(tr.items) do
      for _,tk in ipairs(it.takes) do
        if not tk.midi then
          local src=r.PCM_Source_CreateFromFile(tk.src.path)
          if src then
            local d=r.GetMediaSourceLength(src)
            r.PCM_Source_Destroy(src)
            out[#out+1]=string.format("%.2f",d)
          else out[#out+1]="OFF" end
        end
      end
    end
  end
  return table.concat(out,"|")
end
function H.resetProject(opts)
  opts=opts or {}
  H.project=opts.name or "A"
  H.ext[H.project]={}
  H.version=0
  H.projDir=opts.projDir or ""
  H.ps=0 H.trial=nil H.seq=0 H.item=nil
  H.failSet=nil H.failCreate=nil
  H.setCalls=0 H.setInBlock=0 H.setOutBlock=0
  H.rewires={} H.destroyed={} H.doubleDestroy=0 H.badDestroy=0
  H.undoBegins=0 H.undoEnds=0 H.undoDescs={} H.block=false H.undos=0
  H.menuLog={} H.responses={} H.response=0 H.menu=nil
  H.saveTo="" H.saveCalls=0 H.extWrites=0
  H.text=nil H.inputCancel=false H.inputCalls=0 H.inputs=nil
  H.arrange=0 H.itemUpdates=0 H.last=nil H.plan=nil H.rep=nil
  H.tracks={}
  H.work.compare=nil H.work.relink=nil H.work.collectReportData=nil H.work.relinkReport=nil
  H.work.mediaScanResult=nil H.work.mediaFSBackend=nil H.work.mediaStageOverride=nil
end
function H.undoAll()
  for i=#H.rewires,1,-1 do H.rewires[i].take.src=H.rewires[i].from end
end
function H.redoAll()
  for i=1,#H.rewires do H.rewires[i].take.src=H.rewires[i].to end
end
"""

# ---------------------------------------------------------------------------
# Real temporary filesystem used from Lua through H.fs and the reaper mock.
# ---------------------------------------------------------------------------
FS = {"readonly": [], "fail_write": [], "fail_rename": [], "fail_mkdir": [],
      "fail_remove": [], "writes": [], "renames": [], "removes": [], "mkdirs": []}


def L(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def content(dur, tag=b"", pad=0):
    """ASCII-only fake audio header: valid UTF-8 keeps Lua <-> Python strings lossless."""
    return b"RIFF" + ("%016.6f" % float(dur)).encode("ascii") + tag + b"P" * pad


def wav(path, dur, tag=b"", pad=0):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content(dur, tag, pad))
    return path


def _blocked(p, op):
    for s in FS["fail_" + op]:
        if s in p:
            return True
    for pre in FS["readonly"]:
        if p == pre or p.startswith(pre.rstrip("/") + "/"):
            return True
    return False


def py_exists(path):
    return 1 if os.path.exists(str(path)) else 0


def py_dur(path):
    p = str(path)
    if not os.path.isfile(p):
        return None
    with open(p, "rb") as f:
        data = f.read(20)
    if len(data) < 20 or data[:4] != b"RIFF":
        return 0.0
    try:
        return float(data[4:20].decode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return 0.0


def py_mkdir(path):
    try:
        os.makedirs(str(path), exist_ok=True)
    except OSError:
        return 0
    return 1


def py_ls(dirpath, idx, dirs):
    d = str(dirpath)
    idx = int(idx)
    if not os.path.isdir(d):
        return None
    names = sorted(os.listdir(d))
    if dirs:
        names = [n for n in names if os.path.isdir(os.path.join(d, n))]
    else:
        names = [n for n in names if os.path.isfile(os.path.join(d, n))]
    return names[idx] if 0 <= idx < len(names) else None


def fs_isfile(path):
    return os.path.isfile(str(path))


def fs_isdir(path):
    return os.path.isdir(str(path))


def fs_size(path):
    p = str(path)
    try:
        return os.path.getsize(p) if os.path.isfile(p) else None
    except OSError:
        return None


def fs_read(path, off, ln):
    p = str(path)
    try:
        with open(p, "rb") as f:
            f.seek(int(off))
            return f.read(int(ln))
    except OSError:
        return (None, "CANNOT READ")


def fs_write(path, off, data):
    p = str(path)
    data = data if isinstance(data, (bytes, bytearray)) else str(data).encode("utf-8")
    if _blocked(p, "write"):
        return (None, "READ-ONLY")
    try:
        with open(p, "r+b" if int(off) > 0 else "wb") as f:
            if int(off) > 0:
                f.seek(int(off))
            f.write(data)
    except OSError:
        return (None, "WRITE FAILED")
    FS["writes"].append(p)
    return True


def fs_mkdir(path):
    p = str(path)
    if _blocked(p, "mkdir"):
        return (None, "READ-ONLY")
    try:
        os.makedirs(p, exist_ok=True)
    except OSError:
        return (None, "MKDIR FAILED")
    FS["mkdirs"].append(p)
    return True


def fs_rename(src, dst):
    a, b = str(src), str(dst)
    if _blocked(a, "rename") or _blocked(b, "rename"):
        return (None, "READ-ONLY")
    if os.path.exists(b):
        return (None, "EXISTS")
    try:
        os.rename(a, b)
    except OSError:
        return (None, "RENAME FAILED")
    FS["renames"].append((a, b))
    return True


def fs_remove(path):
    p = str(path)
    if _blocked(p, "remove"):
        return (None, "READ-ONLY")
    try:
        os.remove(p)
    except OSError:
        return (None, "REMOVE FAILED")
    FS["removes"].append(p)
    return True


def fs_digest(path):
    p = str(path)
    try:
        n = os.path.getsize(p)
        h = 0xcbf29ce484222325

        def feed(data):
            nonlocal h
            for b in data:
                h ^= b
                h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF

        with open(p, "rb") as f:
            if n <= 4194304:
                feed(f.read())
            else:
                part = 65536
                feed(f.read(part))
                f.seek((n - part) // 2)
                feed(f.read(part))
                f.seek(n - part)
                feed(f.read(part))
    except OSError:
        return None
    return "S%d:%016x" % (n, h)


def install(p):
    g = p.rt.globals()
    g.py_exists = py_exists
    g.py_dur = py_dur
    g.py_mkdir = py_mkdir
    g.py_ls = py_ls
    setfs = p.rt.eval("function(k,f) H.fs[k]=f end")
    for name, fn in (("isfile", fs_isfile), ("isdir", fs_isdir), ("size", fs_size),
                     ("read", fs_read), ("write", fs_write), ("mkdir", fs_mkdir),
                     ("rename", fs_rename), ("remove", fs_remove), ("digest", fs_digest)):
        setfs(name, fn)


def items_lua(items):
    parts = []
    for takes in items:
        tp = []
        for t in takes:
            if isinstance(t, str):
                t = (t,)
            path = t[0]
            midi = t[1] if len(t) > 1 else False
            name = t[2] if len(t) > 2 else None
            tp.append("{%s,%s,%s}" % (L(path), "true" if midi else "false",
                                      L(name) if name else "nil"))
        parts.append("{takes={%s}}" % ",".join(tp))
    return "{" + ",".join(parts) + "}"


def clean_fs():
    for k in ("readonly", "fail_write", "fail_rename", "fail_mkdir", "fail_remove",
              "writes", "renames", "removes", "mkdirs"):
        FS[k].clear()


def exercise(script, tmp):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    install(p)
    h = p.H
    step_ = p.step

    def lua(code):
        p.rt.execute(code)

    def ev(expr):
        return p.rt.eval("function() return " + expr + " end")()

    def run(code):
        return p.rt.eval("function() " + code + " end")()

    def step(mx=-200, my=-200, cap=0, dt=.08):
        p.set_state(mx=mx, my=my, cap=cap)
        step_(dt)
        assert not h.err, h.err

    def refresh(dt=.08):
        lua("if H.work then H.work.rackNext=nil end")
        step(dt=dt)

    def point(x, y):
        sx, sy = p.rt.eval("function(x,y) return H.fit:point(x,y) end")(x, y)
        assert sx > 0 and sy > 0, (x, y, sx, sy)
        return sx, sy

    def click(x, y, right=False):
        sx, sy = point(x, y)
        step(sx, sy, 2 if right else 1)
        step(sx, sy, 0)

    def texts():
        rt = h.work.rackText
        if rt is None:
            return []
        return [(str(a[1]), float(a[2]), float(a[3]), float(a[4]), float(a[5]), float(a[6]))
                for a in rt.values()]

    def all_text():
        return [row[0] for row in texts()]

    def msg():
        return ev("H.work.msg or ''")

    def reset(name="A", proj_dir="", items=None, backend=True):
        clean_fs()
        lua("H.resetProject({name=%s,projDir=%s})" % (L(name), L(proj_dir)))
        if items is not None:
            lua("H.setItems(" + items_lua(items) + ")")
        if backend:
            lua("H.work.mediaFSBackend=H.fs")
        refresh()

    def respond(*vals):
        lua("H.responses={" + ",".join(str(int(v)) for v in vals) + "}")

    def take_paths():
        return ev("H.takePaths()").split("\n")

    def undo_counts():
        return int(ev("H.undoBegins")), int(ev("H.undoEnds"))

    def menu_last():
        return ev("H.menuLog[#H.menuLog] or ''")

    def menus():
        return int(ev("#H.menuLog"))

    def fp(proj, path):
        return str(p.rt.eval("function(pr,p) return (H.ext[pr] or {})['fp|'..p] or '' end")(proj, path))

    def collect(opts=""):
        out = run("local r=H.work:collectMediaStart(" + (opts or "") + "); H.last=r;"
                  " if not r then return 'nil' end;"
                  " return table.concat({r.copied,r.replaced,r.renamed,r.reused,r.skipped,"
                  "r.offline,r.already,r.failed,r.relinked,tostring(r.target),tostring(r.staged)},'|')")
        if out in ("nil", ""):
            return None
        v = out.split("|")
        return {"copied": int(v[0]), "replaced": int(v[1]), "renamed": int(v[2]),
                "reused": int(v[3]), "skipped": int(v[4]), "offline": int(v[5]),
                "already": int(v[6]), "failed": int(v[7]), "relinked": int(v[8]),
                "target": None if v[9] == "nil" else v[9], "staged": v[10] == "true"}

    def scan():
        return run("local s=H.work:mediaScan(); return table.concat({s.paths,s.takes,#s.offline},'|')")

    def relink_start(root=None, old_root=None, manual=None, raw=None):
        if raw is not None:
            code = "local p=H.work:relinkStart(" + raw + ")"
        else:
            opts = []
            if root is not None:
                opts.append("root=" + L(root))
            if old_root is not None:
                opts.append("oldRoot=" + L(old_root))
            if manual:
                opts.append("manual={" + ",".join("[" + L(k) + "]=" + L(v) for k, v in manual.items()) + "}")
            code = "local p=H.work:relinkStart({" + ",".join(opts) + "})"
        return run(code + "; H.plan=p; if not p then return 'nil' end; return H.work:relinkSummary(p)")

    def plan_rows():
        def col(fn):
            return run("local t={} for i,e in ipairs(H.plan.rows) do t[i]=" + fn +
                       " end return table.concat(t,'\\n')").split("\n")
        return {"old": col("e.old"), "new": col("e.new or '-'"), "status": col("e.status"),
                "method": col("e.method or '-'"), "note": col("(e.note or '-'):gsub('[\\n\\t]',' ')"),
                "drive": col("e.driveChange and 'Y' or '-'")}

    def relink_apply(opts=""):
        out = run("local p=H.work:relinkApply(H.plan" + (("," + opts) if opts else "") + "); H.rep=p;"
                  " if not p then return 'nil' end;"
                  " return table.concat({p.applied,p.takes,p.skipped,p.conflicts,p.failed,p.offline},'|')")
        if out in ("nil", ""):
            return None
        a = [int(x) for x in out.split("|")]
        return {"applied": a[0], "takes": a[1], "skipped": a[2], "conflicts": a[3],
                "failed": a[4], "offline": a[5]}

    def only_marine_removes():
        for r in FS["removes"]:
            assert os.path.basename(r).startswith(".marine-"), r

    step()
    step()
    lua("H.resetProject({name='A',projDir=''})")

    # =====================================================================
    # 1. Scan: grouped unique sources, offline flagged, nothing written.
    # =====================================================================
    lib = tmp / "库 中文"
    f_drum_a = wav(lib / "鼓 同名.wav", 0.5, b"A")
    f_drum_b = wav(lib / "Sub" / "鼓 同名.wav", 0.9, b"B")
    f_kick = wav(lib / "Kick.wav", 1.0, b"K")
    f_loop = wav(lib / "Loop 循环.wav", 2.0, b"L")
    f_hat = wav(lib / "中文 路径" / "踩镲.wav", 0.25, b"H")
    f_gone = lib / "gone.wav"
    projA = tmp / "工程 中文"
    itemsA = [[f_drum_a.as_posix()], [f_drum_b.as_posix()], [f_kick.as_posix()],
              [f_loop.as_posix()], [f_hat.as_posix()], [f_gone.as_posix()],
              [("C:/ignored/song.mid", True, "M")]]
    reset("A", projA.as_posix() + "/", itemsA)
    original_takes = take_paths()
    assert scan() == "6|6|1", scan()
    assert ev("(function() local s=H.work.mediaScanResult local o=s.offline[1] return o.path end)()") == f_gone.as_posix()
    assert ev("(function() local s=H.work.mediaScanResult local r=s.rows[2] return r.name..'/'..r.count..'/'..tostring(r.online) end)()") == "鼓 同名.wav/1/true"
    assert take_paths() == original_takes
    assert int(ev("H.extWrites")) == 0 and int(ev("H.setCalls")) == 0
    assert undo_counts() == (0, 0)
    assert not os.path.exists(projA / "Media")
    print("[scan]          6 sources grouped, offline flagged, MIDI skipped, nothing written")

    # =====================================================================
    # 2. Explicit collect: copies into <project>/Media, keeps originals.
    # =====================================================================
    respond(1)  # two different sources share 鼓 同名.wav -> keep both
    rep = collect()
    assert rep == {"copied": 5, "replaced": 0, "renamed": 1, "reused": 0, "skipped": 1,
                   "offline": 1, "already": 0, "failed": 0, "relinked": 5,
                   "target": (projA / "Media").as_posix(), "staged": False}, rep
    assert menus() == 1 and "保留两者" in menu_last() and "鼓 同名 (2).wav" in menu_last(), menu_last()
    assert "替换 / REPLACE" not in menu_last()
    media = projA / "Media"
    assert sorted(os.listdir(media)) == sorted(
        ["鼓 同名.wav", "鼓 同名 (2).wav", "Kick.wav", "Loop 循环.wav", "踩镲.wav"])
    assert (media / "鼓 同名.wav").read_bytes() == f_drum_a.read_bytes()
    assert (media / "鼓 同名 (2).wav").read_bytes() == f_drum_b.read_bytes()
    assert (media / "Kick.wav").read_bytes() == f_kick.read_bytes()
    assert (media / "Loop 循环.wav").read_bytes() == f_loop.read_bytes()
    assert (media / "踩镲.wav").read_bytes() == f_hat.read_bytes()
    for f in (f_drum_a, f_drum_b, f_kick, f_loop, f_hat):
        assert f.exists(), f  # originals stay untouched
    assert take_paths() == [
        str(media / "鼓 同名.wav").replace("\\", "/"),
        str(media / "鼓 同名 (2).wav").replace("\\", "/"),
        str(media / "Kick.wav").replace("\\", "/"),
        str(media / "Loop 循环.wav").replace("\\", "/"),
        str(media / "踩镲.wav").replace("\\", "/"),
        f_gone.as_posix(), "MIDI:C:/ignored/song.mid"], take_paths()
    assert undo_counts() == (1, 1) and ev("H.undoDescs[1]") == "MARINE - Collect media to project"
    assert int(ev("H.setCalls")) == 5 and int(ev("H.setInBlock")) == 5 and int(ev("H.setOutBlock")) == 0
    assert int(ev("H.doubleDestroy")) == 0 and int(ev("H.badDestroy")) == 0
    assert sorted(ev("table.concat(H.destroyed,'\\n')").split("\n")) == sorted(
        [f_drum_a.as_posix(), f_drum_b.as_posix(), f_kick.as_posix(), f_loop.as_posix(), f_hat.as_posix()])
    only_marine_removes()
    for a, b in FS["renames"]:
        assert os.path.basename(a).startswith(".marine-tmp-") and os.path.dirname(b) == media.as_posix(), (a, b)
    for f, dur in ((f_drum_a, "0.50"), (f_kick, "1.00"), (f_loop, "2.00")):
        assert fp("A", f.as_posix()) != "", f
    for name in ("鼓 同名.wav", "Kick.wav", "踩镲.wav"):
        assert fp("A", (media / name).as_posix()) != "", name
    assert "COLLECT 5 NEW / RENAMED 1 / SKIP 1" == msg(), msg()
    print("[collect]       copied 5 into Media, kept both same-name samples, one undo block")

    # Second run: everything is already inside Media, nothing is copied again.
    before_u, before_s = undo_counts(), int(ev("H.setCalls"))
    respond()  # no menus expected
    n_menus = menus()
    rep2 = collect()
    assert rep2["copied"] == 0 and rep2["reused"] == 0 and rep2["already"] == 5 and rep2["offline"] == 1, rep2
    assert menus() == n_menus
    assert undo_counts() == before_u and int(ev("H.setCalls")) == before_s
    assert "OFFLINE 1 / NOTHING COPIED" == msg(), msg()
    print("[collect]      already-in-Media run is a read-only no-op")

    # Undo once restores the original paths and never removes any file.
    lua("H.undoAll()")
    assert take_paths()[:5] == [f.as_posix() for f in (f_drum_a, f_drum_b, f_kick, f_loop, f_hat)]
    assert sorted(os.listdir(media)) == sorted(
        ["鼓 同名.wav", "鼓 同名 (2).wav", "Kick.wav", "Loop 循环.wav", "踩镲.wav"])
    for f in (f_drum_a, f_drum_b, f_kick, f_loop, f_hat):
        assert f.exists()
    for pth in FS["removes"]:
        assert os.path.basename(pth).startswith(".marine-"), pth
        assert pth not in [f.as_posix() for f in (f_drum_a, f_drum_b, f_kick, f_loop, f_hat)]
    lua("H.redoAll()")
    assert take_paths()[0] == str(media / "鼓 同名.wav").replace("\\", "/")
    print("[undo]          one undo restores library paths; copies and originals stay on disk")

    # =====================================================================
    # 3. Move the library away, reopen: collected takes still play.
    # =====================================================================
    shutil.move(str(lib), str(tmp / "库 已移走"))
    lua("H.work.mediaScanResult=nil H.work.compare=nil H.work.relink=nil H.work.sample=nil H.work.sampleRow=nil")
    assert scan() == "6|6|1", scan()
    off = ev("(function() local s=H.work.mediaScanResult return s.offline[1] and s.offline[1].path or '' end)()")
    assert off == f_gone.as_posix(), off
    assert ev("H.durations()") == "0.50|0.90|1.00|2.00|0.25|OFF", ev("H.durations()")
    for pth in take_paths()[:5]:
        assert os.path.isfile(pth) and str(media.as_posix()) == os.path.dirname(pth), pth
    print("[reopen]        library moved away: only the never-collected file is offline, collected takes play")

    # =====================================================================
    # 4. Unsaved project: save first, stage in a temp folder, or cancel.
    # =====================================================================
    lib2 = tmp / "库2"
    k2 = wav(lib2 / "Kick.wav", 1.0, b"K2")
    l2 = wav(lib2 / "Loop.wav", 2.0, b"L2")
    projB = tmp / "工程 B"
    stage = (tmp / "暂存 位置" / "Media").as_posix()
    reset("B", "", [[k2.as_posix()]])
    # cancel
    respond(3)
    assert collect() is None and msg() == "COLLECT CANCELLED", (msg(), menus())
    assert "先保存工程再收集" in menu_last() and "暂存到临时目录" in menu_last()
    assert FS["writes"] == [] and FS["mkdirs"] == [] and take_paths() == [k2.as_posix()]
    assert undo_counts() == (0, 0) and int(ev("H.extWrites")) == 0
    # save first, then collect
    reset("B", "", [[k2.as_posix()]])
    lua("H.saveTo=" + L(projB.as_posix() + "/"))
    respond(1)
    rep = collect()
    assert int(ev("H.saveCalls")) == 1 and rep["copied"] == 1 and rep["target"] == (projB / "Media").as_posix(), rep
    assert (projB / "Media" / "Kick.wav").read_bytes() == k2.read_bytes()
    assert take_paths() == [(projB / "Media" / "Kick.wav").as_posix()]
    assert undo_counts() == (1, 1)
    # save dialog cancelled / still unsaved: clear notice, nothing written
    reset("B", "", [[k2.as_posix()]])
    lua("H.saveTo=''")
    respond(1)
    assert collect() is None and msg() == "PROJECT NOT SAVED", msg()
    assert take_paths() == [k2.as_posix()] and undo_counts() == (0, 0) and int(ev("H.extWrites")) == 0
    # stage into a temporary folder and keep linking to the copies
    reset("B", "", [[k2.as_posix(), l2.as_posix()]])
    lua("H.work.mediaStageOverride=" + L(stage))
    respond(2)
    rep = collect()
    assert rep["staged"] is True and rep["target"] == stage and rep["copied"] == 2, rep
    assert sorted(os.listdir(stage)) == ["Kick.wav", "Loop.wav"]
    assert take_paths() == [stage + "/Kick.wav", stage + "/Loop.wav"]
    assert msg().startswith("STAGED IN TEMP / "), msg()
    assert k2.exists() and l2.exists() and undo_counts() == (1, 1)
    print("[unsaved]       cancel, save-then-collect, unsaved guard and temp staging all handled")

    # =====================================================================
    # 5. Existing file with the same name but different content.
    # =====================================================================
    lib5 = tmp / "lib5"
    src5 = wav(lib5 / "Kick.wav", 1.5, b"NEW")
    OLD = wav(tmp / "dummy", 1.0, b"OLD")  # placeholder for bytes only, never linked
    old_bytes = OLD.read_bytes()
    OLD.unlink()

    def conflict_project(tag):
        proj = tmp / ("proj5" + tag)
        (proj / "Media").mkdir(parents=True, exist_ok=True)
        (proj / "Media" / "Kick.wav").write_bytes(old_bytes)
        reset("E", proj.as_posix() + "/", [[src5.as_posix()]])
        return proj

    # keep both -> renamed copy, existing file untouched
    proj = conflict_project("a")
    respond(1)
    rep = collect()
    assert rep["copied"] == 1 and rep["renamed"] == 1 and rep["replaced"] == 0 and rep["failed"] == 0, rep
    assert "保留两者" in menu_last() and "Kick (2).wav" in menu_last()
    assert (proj / "Media" / "Kick.wav").read_bytes() == old_bytes
    assert (proj / "Media" / "Kick (2).wav").read_bytes() == src5.read_bytes()
    assert take_paths() == [(proj / "Media" / "Kick (2).wav").as_posix()]
    # skip
    proj = conflict_project("b")
    respond(2)
    rep = collect()
    assert rep["copied"] == 0 and rep["skipped"] == 1 and rep["failed"] == 0, rep
    assert sorted(os.listdir(proj / "Media")) == ["Kick.wav"]
    assert (proj / "Media" / "Kick.wav").read_bytes() == old_bytes
    assert take_paths() == [src5.as_posix()] and undo_counts() == (0, 0)
    # replace needs a second confirmation; cancelling the confirmation skips
    proj = conflict_project("c")
    respond(3, 2)
    rep = collect()
    assert rep["copied"] == 0 and rep["skipped"] == 1 and rep["replaced"] == 0, rep
    assert (proj / "Media" / "Kick.wav").read_bytes() == old_bytes and take_paths() == [src5.as_posix()]
    assert undo_counts() == (0, 0)
    assert menus() == 2 and "确认替换" in menu_last()
    # confirmed replace swaps content through a backup, original library file stays
    respond(3, 1)
    rep = collect()
    assert rep["replaced"] == 1 and rep["copied"] == 0 and rep["failed"] == 0 and rep["relinked"] == 1, rep
    assert sorted(os.listdir(proj / "Media")) == ["Kick.wav"]
    assert (proj / "Media" / "Kick.wav").read_bytes() == src5.read_bytes()
    assert take_paths() == [(proj / "Media" / "Kick.wav").as_posix()]
    assert src5.exists() and undo_counts() == (1, 1)
    only_marine_removes()
    assert [os.path.basename(x) for x in FS["removes"] if not os.path.basename(x).startswith(".marine-write-probe")] == [
        ".marine-old-Kick.wav"], FS["removes"]
    assert "不可撤销" in menu_last() and "另存" not in menu_last()
    # A collision with another take cannot be resolved by overwriting it.
    # Reserve missing references too. Creating a file there would silently
    # bring an unrelated take back online with the wrong audio.
    for online in (True, False):
        proj = conflict_project("taken" + str(online))
        used = proj / "Media" / "Kick.wav"
        if not online:
            used.unlink()
        reset("E", proj.as_posix() + "/", [[src5.as_posix()], [used.as_posix(), used.as_posix()]])
        respond(1)
        rep = collect()
        assert rep["copied"] == rep["renamed"] == 1 and rep["replaced"] == 0, rep
        assert menus() == 1 and "REPLACE" not in menu_last()
        assert take_paths() == [(used.parent / "Kick (2).wav").as_posix(), used.as_posix(), used.as_posix()]
        assert (used.read_bytes() == old_bytes if online else not used.exists())
    proj = conflict_project("tray")
    used = proj / "Media" / "Kick.wav"
    lua("H.work:setProjectValue('basket.1'," + L(used.as_posix()) + ")")
    lua("H.work:setProjectValue('basket.2'," + L((used.parent / "Kick (2).wav").as_posix()) + ")")
    respond(1)
    assert collect()["renamed"] == 1 and "REPLACE" not in menu_last()
    assert used.read_bytes() == old_bytes and take_paths() == [(used.parent / "Kick (3).wav").as_posix()]
    assert not (used.parent / "Kick (2).wav").exists()
    # A stale confirmation (recording started while a menu was open) cannot write.
    proj = conflict_project("during")
    lua("H.oldMenu=gfx.showmenu; gfx.showmenu=function(...) H.ps=4;return H.oldMenu(...) end")
    respond(3, 1)
    assert collect() is None and msg() == "RECORDING"
    lua("gfx.showmenu=H.oldMenu;H.ps=0")
    assert undo_counts() == (0, 0) and not FS["writes"]
    assert (proj / "Media" / "Kick.wav").read_bytes() == old_bytes
    # Another program replaced the same file while the user was deciding.
    proj = conflict_project("file-changed")
    dst = proj / "Media" / "Kick.wav"
    p.rt.globals().swap_file = lambda: dst.write_bytes(b"external edit")
    lua("gfx.showmenu=function(...) swap_file(); return H.oldMenu(...) end")
    respond(3, 1)
    rep = collect()
    lua("gfx.showmenu=H.oldMenu")
    assert rep["failed"] == 1 and not rep["replaced"] and dst.read_bytes() == b"external edit"
    assert undo_counts() == (0, 0) and take_paths() == [src5.as_posix()]
    # The Windows fallback can use a different fingerprint format for a
    # non-ASCII source than the normal backend does for a temporary copy.
    reset("E", (tmp / "different-digests").as_posix() + "/", [[src5.as_posix()]])
    lua("H.digest=H.fs.digest;H.fs.digest=function(path) local d=H.digest(path);"
        " if path==" + L(src5.as_posix()) + " then return 'P'..d:sub(2) end;return d end")
    rep = collect()
    lua("H.fs.digest=H.digest")
    assert rep["copied"] == rep["relinked"] == 1 and rep["failed"] == 0, rep
    # cancel all leaves Media, project and undo history alone
    proj = conflict_project("d")
    respond(4)
    assert collect() is None and msg() == "COLLECT CANCELLED"
    assert sorted(os.listdir(proj / "Media")) == ["Kick.wav"] and take_paths() == [src5.as_posix()]
    assert undo_counts() == (0, 0) and int(ev("H.extWrites")) == 0
    # identical content already in Media: reused without a prompt or overwrite
    proj = conflict_project("e")
    (proj / "Media" / "Kick.wav").write_bytes(src5.read_bytes())
    reset("E", proj.as_posix() + "/", [[src5.as_posix()]])
    respond()
    rep = collect()
    assert rep["reused"] == 1 and rep["copied"] == 0 and rep["skipped"] == 0, rep
    assert menus() == 0
    assert (proj / "Media" / "Kick.wav").read_bytes() == src5.read_bytes()
    assert take_paths() == [(proj / "Media" / "Kick.wav").as_posix()] and undo_counts() == (1, 1)
    print("[conflict]      keep-both / skip / confirmed replace / cancel / identical reuse never overwrite silently")

    # =====================================================================
    # 6. Read-only folders and failures never create empty fragments.
    # =====================================================================
    libF = tmp / "libF"
    f_good = wav(libF / "good.wav", 0.8, b"G")
    f_bad = wav(libF / "bad.wav", 0.7, b"B")
    # (a) Media exists but is read-only
    projRO = tmp / "projRO"
    (projRO / "Media").mkdir(parents=True)
    reset("F", projRO.as_posix() + "/", [[f_good.as_posix()]])
    FS["readonly"].append((projRO / "Media").as_posix())
    rep = collect()
    assert msg() == "MEDIA FOLDER READ-ONLY", msg()
    assert rep["failed"] == 1 and rep["copied"] == 0 and rep["relinked"] == 0, rep
    assert take_paths() == [f_good.as_posix()] and undo_counts() == (0, 0) and int(ev("H.setCalls")) == 0
    assert ev("table.concat(H.destroyed,'\\n')") == ""
    assert os.listdir(projRO / "Media") == []
    # (b) project folder read-only: Media cannot be created
    projRO2 = tmp / "projRO2"
    projRO2.mkdir()
    reset("F", projRO2.as_posix() + "/", [[f_good.as_posix()]])
    FS["readonly"].append(projRO2.as_posix())
    rep = collect()
    assert msg() == "MEDIA FOLDER FAILED", msg()
    assert rep["failed"] == 1 and rep["copied"] == 0 and not (projRO2 / "Media").exists(), rep
    assert take_paths() == [f_good.as_posix()] and undo_counts() == (0, 0) and int(ev("H.setCalls")) == 0
    # (c) one copy fails: the other file still collects, the failed one keeps its source
    projFC = tmp / "projFC"
    reset("F", projFC.as_posix() + "/", [[f_good.as_posix()], [f_bad.as_posix()]])
    FS["fail_write"].append("bad.wav")
    rep = collect()
    assert rep["copied"] == 1 and rep["failed"] == 1 and rep["relinked"] == 1, rep
    assert sorted(os.listdir(projFC / "Media")) == ["good.wav"]
    assert take_paths() == [(projFC / "Media" / "good.wav").as_posix(), f_bad.as_posix()]
    assert f_bad.as_posix() not in ev("table.concat(H.destroyed,'\\n')").split("\n")
    only_marine_removes()
    assert "FAIL 1" in msg() and "bad.wav" in msg(), msg()
    assert ev("H.last.rows[2].status") == "FAILED"
    # (d) take rewrite fails on the second take of one file: whole entry rolls back
    libRF = tmp / "libRF"
    f_rf = wav(libRF / "shared.wav", 1.2, b"RF")
    projRF = tmp / "projRF"
    reset("F", projRF.as_posix() + "/", [[(f_rf.as_posix(), False, "T1"), (f_rf.as_posix(), False, "T2")]])
    lua("H.failSet={T2=1}")
    rep = collect()
    assert rep["copied"] == 1 and rep["relinked"] == 0 and rep["failed"] == 1, rep
    assert take_paths() == [f_rf.as_posix(), f_rf.as_posix()], take_paths()
    assert int(ev("H.doubleDestroy")) == 0
    destroyed = ev("table.concat(H.destroyed,'\\n')").split("\n")
    assert f_rf.as_posix() not in destroyed, destroyed
    assert destroyed.count((projRF / "Media" / "shared.wav").as_posix()) == 2, destroyed
    assert undo_counts() == (1, 1)
    assert ev("H.last.rows[2].status") == "LINK FAILED"
    assert (projRF / "Media" / "shared.wav").exists()  # orphan copy kept, never linked
    # (e) two takes, success: both switch and both old sources are released
    projMT = tmp / "projMT"
    reset("F", projMT.as_posix() + "/", [[(f_rf.as_posix(), False, "A"), (f_rf.as_posix(), False, "B")]])
    rep = collect()
    assert rep["copied"] == 1 and rep["relinked"] == 2 and rep["failed"] == 0, rep
    assert take_paths() == [(projMT / "Media" / "shared.wav").as_posix()] * 2
    assert int(ev("H.setCalls")) == 2 and int(ev("H.doubleDestroy")) == 0
    assert ev("table.concat(H.destroyed,'\\n')").split("\n").count(f_rf.as_posix()) == 2
    print("[failures]      read-only folder, failed copy and failed take rewrite keep original references")

    # =====================================================================
    # 7. Relink preview: root relocation, name, drive change, ambiguity,
    #    missing, manual locate. Preview and cancel never touch the project.
    # =====================================================================
    tmp_drive = os.path.splitdrive(str(tmp))[0].upper()
    virt = "Z:" if tmp_drive != "Z:" else "Y:"
    OLDROOT = virt + "/旧库1/"
    new1 = tmp / "新库1"
    wav(new1 / "子目录" / "拍子.wav", 1.2, b"P1")
    wav(new1 / "节奏" / "鼓.wav", 0.8, b"P2")
    wav(new1 / "平铺.wav", 0.6, b"P3")
    wav(new1 / "平铺2.wav", 0.4, b"P4")
    wav(new1 / "A" / "重名.wav", 0.3, b"P5a")
    wav(new1 / "B" / "重名.wav", 0.35, b"P5b")
    wav(new1 / "Manual file.wav", 0.45, b"P7")
    wav(new1 / "补回.wav", 0.5, b"P6")
    projR1 = tmp / "projR1"
    old_paths = [OLDROOT + "子目录/拍子.wav", OLDROOT + "节奏/鼓.wav", OLDROOT + "平铺.wav",
                 OLDROOT + "深层/不存在/平铺2.wav", OLDROOT + "重名.wav", OLDROOT + "丢失.wav",
                 OLDROOT + "手动.wav"]
    reset("R", projR1.as_posix() + "/", [[p] for p in old_paths])
    assert scan() == "7|7|7", scan()
    before = take_paths()
    summary = relink_start(root=new1.as_posix(), manual={old_paths[6]: (new1 / "Manual file.wav").as_posix()})
    assert summary == "RELINK PREVIEW  READY 5 / CONFLICT 0 / AMBIG 1 / MISSING 1", summary
    assert msg() == summary
    rows = plan_rows()
    assert rows["status"] == ["READY", "READY", "READY", "READY", "AMBIGUOUS", "MISSING", "READY"], rows
    assert rows["method"] == ["ROOT", "ROOT", "ROOT", "NAME", "-", "-", "MANUAL"], rows
    assert rows["drive"] == ["Y", "Y", "Y", "Y", "-", "-", "Y"], rows
    assert rows["new"][0] == (new1 / "子目录" / "拍子.wav").as_posix()
    assert rows["new"][1] == (new1 / "节奏" / "鼓.wav").as_posix()
    assert rows["new"][3] == (new1 / "平铺2.wav").as_posix()
    assert rows["new"][4] == "-" and rows["new"][5] == "-"
    assert "DRIVE " + virt + "->" + tmp_drive in rows["note"][0], rows["note"]
    assert "2 SAME NAME" in rows["note"][4], rows["note"][4]
    assert "NOT FOUND" in rows["note"][5], rows["note"][5]
    assert ev("H.plan.oldRoot") == OLDROOT and ev("H.plan.newRoot") == new1.as_posix() + "/"
    assert int(ev("(function() return #H.plan.rows[5].candidates end)()")) == 2
    # preview only: no writes, no undo, no ext state, links untouched
    assert take_paths() == before and undo_counts() == (0, 0) and int(ev("H.setCalls")) == 0
    assert int(ev("H.extWrites")) == 0 and int(ev("H.version")) == 0
    # preview menu cancel leaves everything alone
    respond(9)  # 7 rows + APPLY + CANCEL
    lua("H.work:relinkPreviewMenu(H.plan)")
    assert msg() == "RELINK CANCELLED", msg()
    assert take_paths() == before and undo_counts() == (0, 0) and int(ev("H.extWrites")) == 0
    menus_text = menu_last()
    assert "READY" in menus_text and "APPLY  5 READY" in menus_text and "CANCEL" in menus_text, menus_text
    assert "ROOT READY" in menus_text and "AMBIGUOUS" in menus_text and "MISSING" in menus_text
    assert ev("H.work.relink==nil") and relink_apply() is None and undo_counts() == (0, 0)
    assert relink_start(root=new1.as_posix(), manual={old_paths[6]: (new1 / "Manual file.wav").as_posix()}) == summary
    lua("H.version=H.version+1")
    assert relink_apply() is None and msg() == "PROJECT CHANGED"
    assert take_paths() == before and undo_counts() == (0, 0)
    assert relink_start(root=new1.as_posix(), manual={old_paths[6]: (new1 / "Manual file.wav").as_posix()}) == summary
    # manual override helpers: empty path, missing target, real file
    assert run("local e=H.work:relinkManual(" + L(old_paths[5]) + ",''); return H.work.msg") == "NO TARGET FILE"
    e = run("local e=H.work:relinkManual(" + L(old_paths[5]) + "," + L(tmp.as_posix() + "/nope.wav") + "); return e.status..'/'..tostring(e.new)")
    assert e == "MISSING/nil", e
    # UI: open preview, pick the missing row, locate a real file, preview reopens, APPLY
    respond(6, 8)
    lua("H.text=" + L((new1 / "补回.wav").as_posix()))
    lua("H.work:relinkPreviewMenu(H.plan)")
    rows = plan_rows()
    assert rows["method"][5] == "MANUAL" and rows["new"][5] == (new1 / "补回.wav").as_posix(), rows
    assert rows["status"] == ["RELINKED"] * 4 + ["AMBIGUOUS", "RELINKED", "RELINKED"], rows
    assert "MANUAL LOCATE" in rows["note"][5], rows["note"][5]
    assert int(ev("H.work.relinkReport.applied")) == 6 and int(ev("H.work.relinkReport.takes")) == 6
    assert int(ev("H.work.relinkReport.failed")) == 0 and int(ev("H.work.relinkReport.skipped")) == 1
    assert int(ev("H.work.relinkReport.offline")) == 1  # only 重名.wav stays offline
    assert take_paths() == [
        (new1 / "子目录" / "拍子.wav").as_posix(), (new1 / "节奏" / "鼓.wav").as_posix(),
        (new1 / "平铺.wav").as_posix(), (new1 / "平铺2.wav").as_posix(),
        OLDROOT + "重名.wav", (new1 / "补回.wav").as_posix(),
        (new1 / "Manual file.wav").as_posix()], take_paths()
    assert undo_counts() == (1, 1) and ev("H.undoDescs[1]") == "MARINE - Relink offline media"
    assert int(ev("H.setCalls")) == 6 and int(ev("H.doubleDestroy")) == 0
    assert "RELINK 6 / TAKES 6 / SKIP 1 / FAIL 0 / OFFLINE 1" == msg(), msg()
    assert ev("H.durations()") == "1.20|0.80|0.60|0.40|OFF|0.50|0.45", ev("H.durations()")
    # undo restores old references; new files remain
    lua("H.undoAll()")
    assert take_paths() == before
    for f in ("子目录/拍子.wav", "节奏/鼓.wav", "平铺.wav", "平铺2.wav", "补回.wav", "Manual file.wav"):
        assert (new1 / f).exists(), f
    lua("H.redoAll()")
    assert take_paths()[0] == (new1 / "子目录" / "拍子.wav").as_posix()
    print("[relink]        root relocation, drive change, name match, ambiguity, missing and manual locate")

    # =====================================================================
    # 7b. Basket-only offline candidates relocate with the project media.
    # =====================================================================
    libB = tmp / "新库托盘"
    wav(libB / "Song.wav", 0.55, b"S")
    wav(libB / "托盘.wav", 0.65, b"T")
    online_b = wav(tmp / "已在线.wav", 0.2, b"ON")
    reset("RB", (tmp / "projRB").as_posix() + "/", [[OLDROOT + "Song.wav"]])
    lua("H.work:setProjectValue('basket.1'," + L(OLDROOT + "托盘.wav") + ")")
    lua("H.work:setProjectValue('basket.2'," + L(online_b.as_posix()) + ")")
    lua("H.work:setProjectValue('basket.3'," + L(OLDROOT + "缺失托盘.wav") + ")")
    lua("H.work.mediaScanResult=nil H.work.relink=nil")
    assert scan() == "1|1|1", scan()  # project media scan does not count tray candidates
    before_ext = int(ev("H.extWrites"))
    summary = relink_start(root=libB.as_posix())
    assert summary == "RELINK PREVIEW  READY 2 / CONFLICT 0 / AMBIG 0 / MISSING 1", summary
    rows = plan_rows()
    assert rows["old"] == [OLDROOT + "Song.wav", OLDROOT + "托盘.wav", OLDROOT + "缺失托盘.wav"], rows
    assert rows["status"] == ["READY", "READY", "MISSING"] and rows["method"][:2] == ["ROOT", "ROOT"], rows
    assert int(ev("H.plan.rows[2].basketSlot")) == 1
    # preview never rewrites the tray
    assert int(ev("H.extWrites")) == before_ext
    assert ev("H.work:projectValue('basket.1')") == OLDROOT + "托盘.wav"
    rep = relink_apply()
    assert rep == {"applied": 2, "takes": 1, "skipped": 1, "conflicts": 0, "failed": 0, "offline": 0}, rep
    assert take_paths() == [(libB / "Song.wav").as_posix()]
    assert ev("H.work:projectValue('basket.1')") == (libB / "托盘.wav").as_posix()
    assert ev("H.work:projectValue('basket.2')") == online_b.as_posix()
    assert ev("H.work:projectValue('basket.3')") == OLDROOT + "缺失托盘.wav"
    assert scan() == "1|1|0", scan()
    print("[relink]        basket-only offline candidates relocate and update the tray slot")

    # =====================================================================
    # 8. Fingerprint-based content verification after collect + move.
    # =====================================================================
    libR2 = tmp / "libR2"
    r_kick = wav(libR2 / "Kick.wav", 1.0, b"K")
    r_loop = wav(libR2 / "Sub" / "Loop.wav", 2.0, b"L")
    r_conf = wav(libR2 / "Conflict.wav", 0.5, b"C-old")
    r_ren = wav(libR2 / "Renamed.wav", 1.5, b"R")
    r_dupe = wav(libR2 / "Dupe.wav", 0.7, b"DP")
    r_amb = wav(libR2 / "Ambig.wav", 0.6, b"AM")
    r_gone = wav(libR2 / "Gone.wav", 0.4, b"G")
    projR2 = tmp / "projR2"
    ritems = [[f.as_posix()] for f in (r_kick, r_loop, r_conf, r_ren, r_dupe, r_amb, r_gone)]
    reset("R2", projR2.as_posix() + "/", ritems)
    respond()
    rep = collect()
    assert rep["copied"] == 7 and rep["failed"] == 0, rep
    media2 = projR2 / "Media"
    assert fp("R2", r_conf.as_posix()) != "" and fp("R2", (media2 / "Conflict.wav").as_posix()) != ""
    # Build the new library from the collected copies, with deliberate changes.
    new2 = tmp / "新库2"
    (new2).mkdir()
    (new2 / "Kick.wav").write_bytes((media2 / "Kick.wav").read_bytes())
    (new2 / "Sub").mkdir()
    (new2 / "Sub" / "Loop.wav").write_bytes((media2 / "Loop.wav").read_bytes())
    wav(new2 / "Conflict.wav", 1.2, b"C-new")
    (new2 / "重命名后的采样.wav").write_bytes((media2 / "Renamed.wav").read_bytes())
    wav(new2 / "PackA" / "Dupe.wav", 0.9, b"not-it")
    (new2 / "PackB").mkdir()
    (new2 / "PackB" / "Dupe.wav").write_bytes((media2 / "Dupe.wav").read_bytes())
    wav(new2 / "X" / "Ambig.wav", 0.61, b"AM-x")
    wav(new2 / "Y" / "Ambig.wav", 0.62, b"AM-y")
    shutil.rmtree(media2)  # the collected copies and the library are gone
    lua("H.work.mediaScanResult=nil H.work.relink=nil H.work.compare=nil")
    assert scan() == "7|7|7", scan()
    before = take_paths()
    ext_before = int(ev("H.extWrites"))
    calls_before = int(ev("H.setCalls"))
    undo_before = undo_counts()
    summary = relink_start(root=new2.as_posix())
    assert summary == "RELINK PREVIEW  READY 4 / CONFLICT 1 / AMBIG 1 / MISSING 1", summary
    rows = plan_rows()
    assert rows["status"] == ["READY", "READY", "CONFLICT", "READY", "READY", "AMBIGUOUS", "MISSING"], rows
    assert rows["method"] == ["ROOT", "NAME", "ROOT", "CONTENT", "CONTENT", "-", "-"], rows
    assert rows["new"][0] == (new2 / "Kick.wav").as_posix()
    assert rows["new"][1] == (new2 / "Sub" / "Loop.wav").as_posix()
    assert rows["new"][2] == (new2 / "Conflict.wav").as_posix()
    assert rows["new"][3] == (new2 / "重命名后的采样.wav").as_posix()
    assert rows["new"][4] == (new2 / "PackB" / "Dupe.wav").as_posix()
    assert "CONTENT OK" in rows["note"][0] and "RENAMED / CONTENT MATCH" in rows["note"][3], rows["note"]
    assert "CONTENT DIFFERS" in rows["note"][2], rows["note"][2]
    assert "CONTENT NOT UNIQUE" in rows["note"][5], rows["note"][5]
    assert "LENGTH" not in rows["note"][2]
    assert int(ev("H.extWrites")) == ext_before and int(ev("H.setCalls")) == calls_before
    assert undo_counts() == undo_before == (1, 1)
    # default apply: conflicts, ambiguous and missing stay unlinked
    rep = relink_apply()
    assert rep == {"applied": 4, "takes": 4, "skipped": 3, "conflicts": 1, "failed": 0, "offline": 3}, rep
    take2 = take_paths()
    assert take2[0] == (new2 / "Kick.wav").as_posix() and take2[1] == (new2 / "Sub" / "Loop.wav").as_posix()
    assert take2[2] == before[2] and take2[3] == (new2 / "重命名后的采样.wav").as_posix()
    assert take2[4] == (new2 / "PackB" / "Dupe.wav").as_posix()
    assert take2[5] == before[5] and take2[6] == before[6]
    assert ev("H.durations()") == "1.00|2.00|OFF|1.50|0.70|OFF|OFF", ev("H.durations()")
    assert undo_counts() == (2, 2) and ev("H.undoDescs[2]") == "MARINE - Relink offline media"
    assert msg() == "RELINK 4 / TAKES 4 / SKIP 3 / FAIL 0 / OFFLINE 3", msg()
    assert ev("H.plan.rows[3].lastResult") == "SKIP CONFLICT"
    assert fp("R2", (new2 / "Kick.wav").as_posix()) != "" and fp("R2", (media2 / "Kick.wav").as_posix()) == ""
    # second preview sees only the three left; replace-conflict needs the option
    summary = relink_start(root=new2.as_posix())
    assert summary == "RELINK PREVIEW  READY 0 / CONFLICT 1 / AMBIG 1 / MISSING 1", summary
    rows = plan_rows()
    assert rows["status"] == ["CONFLICT", "AMBIGUOUS", "MISSING"] and rows["old"][0] == before[2], rows
    rep = relink_apply()
    assert rep["applied"] == 0 and rep["conflicts"] == 1 and rep["failed"] == 0, rep
    assert take_paths()[2] == before[2]
    assert msg().startswith("CONFIRM REPLACE CONFLICTS"), msg()
    rep = relink_apply("{replaceConflicts=true}")
    assert rep == {"applied": 1, "takes": 1, "skipped": 2, "conflicts": 0, "failed": 0, "offline": 2}, rep
    assert take_paths()[2] == (new2 / "Conflict.wav").as_posix()
    durs = ev("H.durations()").split("|")
    assert durs[2] == "1.20" and durs[5:] == ["OFF", "OFF"], durs
    # reopen: the resolved takes play, only the unresolved two remain offline
    lua("H.work.mediaScanResult=nil H.work.relink=nil")
    assert scan() == "7|7|2", scan()
    assert ev("H.durations()").split("|")[:3] == ["1.00", "2.00", "1.20"], ev("H.durations()")
    print("[relink]        content fingerprint: renamed match, duplicate disambiguation, conflict and ambiguity")

    # =====================================================================
    # 9. Conflict replacement only after explicit confirmation (UI path).
    # =====================================================================
    libR3 = tmp / "libR3"
    r3 = wav(libR3 / "Clash.wav", 0.8, b"R3-old")
    projR3 = tmp / "projR3"
    reset("R3", projR3.as_posix() + "/", [[r3.as_posix()]])
    respond()
    assert collect()["copied"] == 1
    new3 = tmp / "新库3"
    wav(new3 / "Clash.wav", 1.8, b"R3-new")
    shutil.rmtree(projR3 / "Media")
    lua("H.work.mediaScanResult=nil H.work.relink=nil")
    assert scan() == "1|1|1"
    respond(3, 3, 1)  # PROJ menu -> relink; preview menu (1 row, conflict) -> REPLACE; confirm -> yes
    lua("H.text=" + L(new3.as_posix()))
    lua("H.work:projectMediaMenu()")
    assert take_paths() == [(new3 / "Clash.wav").as_posix()], take_paths()
    assert ev("H.durations()") == "1.80"
    log = ev("H.menuLog[2]") or ""
    assert "CONFLICT" in log and "REPLACE  1  CONFLICT" in log, log
    assert "确认替换 1 个同名异内容项" in ev("H.menuLog[3]") or "", ev("H.menuLog[3]")
    assert (new3 / "Clash.wav").read_bytes() == content(1.8, b"R3-new")
    assert undo_counts() == (2, 2)  # one undo for collect, one for the relink
    print("[relink]        conflict replacement waits for REPLACE + second confirmation")
    # Confirming one conflict does not authorize another candidate that
    # changed after preview, even when that file had originally been READY.
    r3b = wav(libR3 / "Dry.wav", 0.8, b"dry")
    reset("R3B", projR3.as_posix() + "/", [[r3.as_posix()], [r3b.as_posix()]])
    assert collect()["copied"] == 2
    shutil.rmtree(projR3 / "Media")
    dry = new3 / "Dry.wav"
    dry.write_bytes(r3b.read_bytes())
    relink_start(root=new3.as_posix())
    assert plan_rows()["status"] == ["CONFLICT", "READY"]
    before = take_paths()
    dry.write_bytes(content(1.5, b"wrong"))
    respond(1)
    lua("H.work:relinkConfirmReplace(H.plan)")
    assert take_paths()[1] == before[1] and dry.read_bytes() == content(1.5, b"wrong")

    # =====================================================================
    # 10. Failed relink item reports and keeps its original reference.
    # =====================================================================
    new4 = tmp / "新库4"
    wav(new4 / "One.wav", 0.3, b"O1")
    wav(new4 / "Two.wav", 0.4, b"O2")
    projR4 = tmp / "projR4"
    reset("R4", projR4.as_posix() + "/", [[OLDROOT + "One.wav"], [OLDROOT + "Two.wav"]])
    lua("H.failCreate={[" + L((new4 / "Two.wav").as_posix()) + "]=1}")
    summary = relink_start(root=new4.as_posix())
    assert summary == "RELINK PREVIEW  READY 2 / CONFLICT 0 / AMBIG 0 / MISSING 0", summary
    assert plan_rows()["method"] == ["ROOT", "ROOT"]
    rep = relink_apply()
    assert rep == {"applied": 1, "takes": 1, "skipped": 0, "conflicts": 0, "failed": 1, "offline": 1}, rep
    assert take_paths() == [(new4 / "One.wav").as_posix(), OLDROOT + "Two.wav"]
    assert int(ev("H.doubleDestroy")) == 0 and int(ev("H.badDestroy")) == 0
    assert "CANNOT OPEN Two.wav" in msg(), msg()
    assert "CANNOT OPEN" in ev("H.plan.rows[2].lastResult")
    assert undo_counts() == (1, 1)
    print("[failures]      relink failure reports the item and keeps its original reference")

    # =====================================================================
    # 11. Recording blocks every write; linking still works after stopping.
    # =====================================================================
    libG = tmp / "libG"
    g1 = wav(libG / "Take.wav", 0.9, b"G1")
    projG = tmp / "projG"
    reset("G", projG.as_posix() + "/", [[g1.as_posix()]])
    lua("H.ps=4")
    assert collect() is None and msg() == "RECORDING", msg()
    assert menus() == 0 and FS["writes"] == [] and take_paths() == [g1.as_posix()] and undo_counts() == (0, 0)
    assert int(ev("H.extWrites")) == 0
    lua("H.ps=0")
    assert collect()["copied"] == 1
    assert undo_counts() == (1, 1)
    # relink guard: preview allowed while recording, apply refused
    newG = tmp / "新库G"
    wav(newG / "Take.wav", 0.9, b"G1")
    shutil.rmtree(projG / "Media")
    lua("H.work.mediaScanResult=nil H.work.relink=nil")
    lua("H.ps=4")
    summary = relink_start(root=newG.as_posix())
    assert summary == "RELINK PREVIEW  READY 1 / CONFLICT 0 / AMBIG 0 / MISSING 0", summary
    assert take_paths() == [(projG / "Media" / "Take.wav").as_posix()]
    assert relink_apply() is None and msg() == "RECORDING", msg()
    assert take_paths() == [(projG / "Media" / "Take.wav").as_posix()] and undo_counts() == (1, 1)
    assert ev("H.plan.done") is None
    lua("H.ps=0")
    rep = relink_apply()
    assert rep["applied"] == 1 and take_paths() == [(newG / "Take.wav").as_posix()]
    print("[recording]     collect and relink refuse to write while recording; preview stays read-only")

    # =====================================================================
    # 12. Entry button in the expanded sample browser drives the flow.
    # =====================================================================
    libU = tmp / "libU"
    u1 = wav(libU / "One.wav", 0.5, b"U1")
    u2 = wav(libU / "Two.wav", 0.6, b"U2")
    projU = tmp / "projU"
    reset("U", projU.as_posix() + "/", [[u1.as_posix()], [u2.as_posix()]])
    lua("""
      local w=H.work
      w:cancelMix(); w:stopSample(true); w:sampleHistory()
      w.fileOpen=true; w.sampleWide=true
      w.directory="C:/Lib/"
      w.fileDeep=false; w.scan=nil; w.searchBusy=nil; w.starSamples=false; w.rootClosed=false
      w.fileQuery=""; w.fileCategory=nil; w.fileKind=nil; w.fileType=nil
      w.branchQueue={}; w.returnSearch=nil; w.search=nil
      w.offsets={0,0,0}; w.files={}; w.fileRows={}
      w.sample=nil; w.sampleRow=nil
    """)
    refresh()

    def click_text(name, y0=320, y1=353, sz=14):
        hit = None
        for _ in range(6):
            for s, x, y, w, hh, szi in texts():
                if s == name and y0 <= y <= y1 and szi == sz:
                    hit = (x, y, w, hh)
                    break
            if hit:
                break
            refresh()
        assert hit, (name, all_text())
        click(hit[0] + hit[2] / 2, hit[1] + hit[3] / 2)
        refresh()

    # CHECK OFFLINE through the menu
    click_text("...", 295, 313, 18)
    respond(2)
    click_text("PROJ")
    assert msg() == "MEDIA ONLINE  2 FILES / 2 TAKES", msg()
    first = ev("H.menuLog[1]") or ""
    assert "收集到工程 Media" in first and "检测离线" in first and "批量重定位预览" in first, first
    assert "ALL ONLINE" in first, first
    # The project menu used to silently rewrite every take after picking COPY.
    respond(1, 2)
    click_text("PROJ")
    assert msg() == "COLLECT CANCELLED" and "2 TAKES" in menu_last() and not FS["writes"]
    assert undo_counts() == (0, 0) and take_paths() == [u1.as_posix(), u2.as_posix()]
    lua("gfx.showmenu=function(...) if #H.responses==1 then H.version=H.version+1 end;return H.oldMenu(...) end")
    respond(1, 1)
    click_text("PROJ")
    lua("gfx.showmenu=H.oldMenu")
    assert msg() == "PROJECT CHANGED" and undo_counts() == (0, 0) and not FS["writes"]
    respond(1, 1)
    click_text("PROJ")
    assert msg() == "COLLECT 2 NEW", msg()
    umedia = projU / "Media"
    assert sorted(os.listdir(umedia)) == ["One.wav", "Two.wav"]
    assert take_paths() == [(umedia / "One.wav").as_posix(), (umedia / "Two.wav").as_posix()]
    # move the collected files to a new library, then relink through the menu
    newU = tmp / "新库U"
    newU.mkdir()
    shutil.copyfile(str(umedia / "One.wav"), str(newU / "One.wav"))
    shutil.copyfile(str(umedia / "Two.wav"), str(newU / "Two.wav"))
    shutil.rmtree(umedia)
    respond(2)
    click_text("PROJ")
    assert msg() == "OFFLINE 2 / 2 FILES", msg()
    assert "2 OFFLINE" in (ev("H.menuLog[#H.menuLog]") or "")
    lua("H.text=" + L(newU.as_posix()))
    respond(3, 3)  # PROJ menu -> RELINK, preview menu -> APPLY 2 READY
    click_text("PROJ")
    assert take_paths() == [(newU / "One.wav").as_posix(), (newU / "Two.wav").as_posix()], take_paths()
    assert msg().startswith("RELINK 2 / TAKES 2"), msg()
    prev = ev("H.menuLog[#H.menuLog]") or ""
    assert "APPLY" in prev and "ROOT READY" in prev, prev
    def menu_at(i):
        return str(p.rt.eval("function(i) return H.menuLog[i] or '' end")(i))
    preview = [menu_at(i) for i in range(1, menus() + 1) if "APPLY  2 READY" in menu_at(i)]
    assert preview and "ROOT READY" in preview[-1], [menu_at(i) for i in range(1, menus() + 1)]
    assert ev("H.durations()") == "0.50|0.60"
    print("[ui]            PROJ button: check offline, collect and relink preview + apply")

    # =====================================================================
    # 13. Default Lua filesystem backend on an ASCII path.
    # =====================================================================
    if str(tmp).isascii():
        ascii_lib = tmp / "ascii_lib"
        a_src = wav(ascii_lib / "Plain.wav", 0.75, b"PLAIN", pad=1500000)
        ascii_proj = tmp / "ascii_proj"
        reset("V", ascii_proj.as_posix() + "/", [[a_src.as_posix()]], backend=False)
        rep = collect()
        assert rep["copied"] == 1 and rep["failed"] == 0 and rep["relinked"] == 1, rep
        dst = ascii_proj / "Media" / "Plain.wav"
        assert dst.read_bytes() == a_src.read_bytes()
        assert a_src.exists() and take_paths() == [dst.as_posix()]
        assert msg() == "COLLECT 1 NEW", msg()
        assert fp("V", dst.as_posix()) != ""
        print("[backend]       default io/os backend copied a 1.5 MB file on an ASCII path")
    else:
        print("[backend]       skipped default io backend: temp path is not ASCII")

    # 14. PowerShell command encoder round-trip (non-ASCII and quotes).
    sample = "Write-Output '中文 路径 ''quoted'''"
    enc = ev("H.work:mediaPSEncode(" + L(sample) + ")")
    assert base64.b64decode(enc).decode("utf-16-le") == sample
    print("[ps]            UTF-16LE base64 command encoder round-trips Chinese and quotes")

    # 15. Defensive API edges.
    reset("W", "")
    assert relink_start() == "nil" and msg() == "NO OFFLINE MEDIA", msg()
    assert run("return H.work:relinkApply(nil)") is None and msg() == "NO RELINK PREVIEW"
    lua("H.work.relink=nil")
    assert run("return H.work:relinkConfirmReplace(nil)") is None and msg() == "NO RELINK PREVIEW"
    assert run("return H.work:relinkManual('x','y')") is None and msg() == "NO RELINK PREVIEW"
    assert collect() is None and msg() == "NO PROJECT MEDIA", msg()
    h.exit()


def main():
    with TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        entry = "last_draw = reaper.time_precise()\nloop()"
        script = tmp / build_panel.SCRIPT
        script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry),
                          encoding="utf-8")
        exercise(script, tmp)
    print("OK D02 collect project media, offline detection and batch relink preview")


if __name__ == "__main__":
    main()
