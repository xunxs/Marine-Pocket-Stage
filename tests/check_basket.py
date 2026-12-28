"""B01 basket: fixed 1-6 keys, slot swapping, full-basket replace choice,
offline status, return-to-folder and shared candidate identity with IN MIX."""
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
local r=reaper
H.project,H.version,H.ext,H.global="A",0,{A={},B={},C={}},{}
H.sel=1 H.exists=true H.ps=0 H.pos=0 H.projlen=20
H.seq=0 H.trial=nil H.restored=0 H.trim=nil H.trimCalls={}
H.offline={} H.nowave={} H.starts=0 H.listening=nil H.cue=0
H.menu=nil H.response=0 H.drops=0 H.dropped={} H.freed=0 H.writes=0
H.text=nil H.ch=0
H.tr={{ID="a",name="KICK",IP_TRACKNUMBER=1,I_FXEN=1,D_VOL=1}}
local function wshape(kind)
  if kind=="square" then return function(col) return col<=40 and .9 or .05 end end
  if kind=="ramp" then return function(col) return math.max(.05,.85*(1-col/260)) end end
  if kind=="pulse" then return function(col) return (col%40<12) and .75 or .1 end end
  if kind=="spike" then return function(col) return col>196 and .95 or .02 end end
  return function(col) return .5 end
end
H.files={
  ["C:/Lib/Original_A.wav"]={dur=2.0,level=-6.0206,wave=wshape("square")},
  ["C:/Lib/Slot1_B.wav"]={dur=2.0,level=-18.0206,wave=wshape("ramp")},
  ["C:/Lib/Slot2_C.wav"]={dur=1.5,level=-12.0206,wave=wshape("pulse")},
  ["C:/Lib/Slot3_D.wav"]={dur=2.5,level=0.0,wave=wshape("ramp")},
  ["C:/Lib/Slot4_E.wav"]={dur=1.0,level=-9.0206,wave=wshape("square")},
  ["C:/Lib/Slot5_F.wav"]={dur=0.5,level=-15.0206,wave=wshape("pulse")},
  ["C:/Lib/Slot6_G.wav"]={dur=2.2,level=-4.0,wave=wshape("ramp")},
  ["C:/Lib/Added_H.wav"]={dur=1.2,level=-6.0206,wave=wshape("spike")},
  ["C:/Lib/Legacy_I.wav"]={dur=0.8,level=-3.0,wave=wshape("ramp")},
  ["C:/Lib/NoWave_K.wav"]={dur=1.1,level=-14.0},
  ["C:/Lib/Sub/InFolder_J.wav"]={dur=1.4,level=-8.0,wave=wshape("pulse")},
}
H.rowNames={"Original_A.wav","Slot1_B.wav","Slot2_C.wav","Slot3_D.wav","Slot4_E.wav",
  "Slot5_F.wav","Slot6_G.wav","Added_H.wav","Legacy_I.wav","NoWave_K.wav"}
H.folderFiles={
  ["C:/Lib/"]=H.rowNames,
  ["C:/Lib/Sub/"]={"InFolder_J.wav"},
}
H.folderDirs={["C:/Lib/"]={"Sub"}}
function r.GetOS() return "Win64" end
function r.GetSelectedTrack() return H.tr[H.sel] end
function r.GetTrack(p,i) return H.tr[i+1] end
function r.GetTrackGUID(t) return t and t.ID or "tr" end
function r.ValidatePtr(p,kind) return p==H.project and kind=="ReaProject*" end
function r.ValidatePtr2(p,t,kind)
  if kind=="MediaTrack*" then return type(t)=="table" and t.ID~=nil end
  return t~=nil
end
function r.GetSetMediaTrackInfo_String(t) return true,t.name or "TRACK" end
function r.SetOnlyTrackSelected(t) H.sel=t==H.tr[1] and 1 or 2 end
function r.CountTracks() return #H.tr end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.SetMediaTrackInfo_Value(t,k,v) H.writes=H.writes+1;t[k]=v end
function r.GetTrackColor() return 0 end
function r.GetExtState(s,k) return H.global[k] or "" end
function r.SetExtState(s,k,v) H.global[k]=v end
function r.DeleteExtState(s,k) H.global[k]=nil end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.SetProjExtState(p,s,k,v)
  if k==H.refuse then return 0 end
  H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1
end
function r.GetProjExtState(p,s,k) return 1,H.ext[H.project][k] or "" end
function r.EnumProjExtState(p,s,i) for k,v in pairs(H.ext[H.project]) do if i==0 then return true,k,v end;i=i-1 end;return false end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b) if set then H.a=a;H.b=b end;return H.a or 0,H.b or 0 end
function r.GetSetRepeatEx(p,v) if v>=0 then H.repeatOn=v end;return H.repeatOn or 0 end
function r.TimeMap2_timeToBeats(p,t) local i=t<4 and math.floor(t/2) or 2+math.floor((t-4)/3);return 0,i,4,0,4 end
function r.TimeMap_GetMeasureInfo(p,i) return i<2 and i*2 or 4+3*(i-2) end
function r.GetCursorPosition() return H.pos end
function r.SetEditCurPos(t) H.jump=t;H.pos=t;H.version=H.version+1 end
function r.SetCurrentBPM(p,v) H.setTempo=v end
function r.SetTempoTimeSigMarker() return true end
function r.TimeMap2_beatsToTime(p,beat,bar) return r.TimeMap_GetMeasureInfo(p,bar)+beat*.5 end
function r.Undo_OnStateChangeEx2() H.undos=(H.undos or 0)+1 end
function r.Undo_BeginBlock2() assert(not H.trial);H.block=true end
function r.Undo_EndBlock2() H.block=false;H.applied=true end
function r.CountSelectedMediaItems() return H.item and (H.selCount or 1) or 0 end
function r.GetSelectedMediaItem(p,i) return H.item end
function r.EnumProjectMarkers3() return 0 end
function r.CountProjectMarkers() return 0,0 end
function r.CountTempoTimeSigMarkers() return 0 end
function r.GetMediaItemInfo_Value(it,k) return it[k] or 0 end
function r.GetMediaItemTakeInfo_Value(it,k) return it[k] or 0 end
function r.SetMediaItemInfo_Value(it,k,v) it[k]=v end
function r.GetSetMediaItemTakeInfo_String(it,k,v)
  if v~="" then it.takeName=v end
  return true,it.takeName or ""
end
function r.GetTakeName(t) return t.takeName or "Take label" end
function r.GetActiveTake(it) return it end
function r.TakeIsMIDI() return false end
function r.GetMediaItemTake_Source(it) return it.file end
function r.SetMediaItemTake_Source(it,s) it.file=s;return true end
function r.UpdateItemInProject() end
function r.UpdateArrange() end
function r.GetTakeNumStretchMarkers(it) return it.stretch or 0 end
function r.file_exists(path) return H.files[path]~=nil and not H.offline[path] end
function r.GetMediaSourceFileName(src) return src end
function r.GetMediaSourceParent() end
function r.GetMediaSourceNumChannels(src) return 2 end
function r.GetMediaSourceSampleRate(src) return 1000 end
function r.GetMediaSourceLength(src)
  local f=H.files[src]
  if not f or f.unsupported then return 0,false end
  return f.dur,false
end
function r.PCM_Source_CreateFromFile(path)
  if H.offline[path] or not H.files[path] then return nil end
  return path
end
function r.PCM_Source_Destroy(src) H.freed=H.freed+1 end
function r.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  assert(ch==2 and at==0)
  if n==256 then return 0 end
  local f=H.files[src]
  if not f or not f.wave or H.nowave[src] then return 0 end
  for i=0,n-1 do
    local v=f.wave(math.floor((i+1)*256/n))
    buf[i*2+1]=v;buf[i*2+2]=v;buf[n*2+i*2+1]=v;buf[n*2+i*2+2]=v
  end
  return n
end
function r.PCM_Source_BuildPeaks() return 0 end
function r.EnumerateSubdirectories(path,i)
  if i<0 then return nil end
  local t=H.folderDirs[path]
  return t and t[i+1] or nil
end
function r.EnumerateFiles(path,i)
  if i<0 then return nil end
  local t=H.folderFiles[path]
  return t and t[i+1] or nil
end
function r.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-2 then H.listening=nil;return -1 end
  if ms==-1 then return H.listening and H.cue or -1 end
  if path~="" then
    if H.offline[path] or not H.files[path] then return -1 end
    H.listening=path;H.starts=(H.starts or 0)+1;H.gain=gain;H.auto=auto
  end
  if ms>=0 then H.cue=ms end
  return H.cue or 0
end
function r.MarineDeck_Compare(file,token,op)
  if op==0 then
    if token~=H.seq then return -1 end
    if not H.trial then return 0 end
    if H.restoreFail then return -1 end
    H.trial=nil;H.trim=nil;H.restored=H.restored+1;return 0
  end
  if op==2 then return H.trial and token==H.seq and token or -1 end
  if op==1 then
    if H.compareFail then return -1 end
    if token~=0 and (not H.trial or token~=H.seq) then return -1 end
    if H.offline[file] or not H.files[file] then return -1 end
    H.seq=H.seq+1;H.trial=file;H.trim=nil;return H.seq
  end
  return -1
end
function r.MarineDeck_CompareLevel(path,startMs,windowMs)
  local f=H.files[path]
  if not f or f.level==nil or H.offline[path] then return -32768 end
  if startMs<0 or windowMs<=0 or startMs/1000>=(f.dur or 1) then return -32768 end
  if f.level=="silent" then return -32767 end
  return math.floor(f.level*100+.5)
end
function r.MarineDeck_CompareTrim(token,centi)
  H.trimCalls[#H.trimCalls+1]={token=token,centi=centi}
  if not H.trial or token~=H.seq then return -32768 end
  if centi<-4800 then centi=-4800 elseif centi>1200 then centi=1200 end
  H.trim=centi;return centi
end
function r.GetMediaItem_Track(it) return H.tr[1] end
function r.Track_GetPeakInfo() return 0.2 end
function r.AddMediaItemToTrack(t)
  H.drops=(H.drops or 0)+1
  local it={track=t}
  H.dropped[#H.dropped+1]=it
  return it
end
function r.AddTakeToMediaItem(it) return it end
function r.DeleteTrackMediaItem() end
function r.GetUserInputs() return true,H.text or "" end
function r.MB() end
function gfx.showmenu(items)
  H.menu=items
  if H.duringMenu then H.ext[H.project]["basket.4"]=H.duringMenu end
  return H.response or 0
end
function r.atexit(f) H.exit=f end
function r.GetResourcePath() return "MARINE" end
H.theme="MarinePocketStage.ReaperThemeZip"
function r.GetLastColorThemeFile() return H.theme end
function r.OpenColorThemeFile(path) H.theme=path end
function r.TrackFX_GetCount() return 0 end
function r.TrackFX_GetEnabled() return true end
function r.TrackFX_GetFXName() return true,"" end
function r.TrackFX_GetOffline() return false end
function r.GetTrackNumSends() return 0 end
function r.TrackList_AdjustWindows() end
function r.GetToggleCommandState() return 0 end
function r.ReverseNamedCommandLookup() end
function r.NamedCommandLookup() return 0 end
function r.kbd_getTextFromCmd(id) return "Main "..id end
function r.GetToggleCommandStateEx() return 0 end
function r.CF_GetClipboard() return "" end
function r.GetMousePosition() return 0,0 end
function r.TrackCtl_SetToolTip() end
"""


def L(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def exercise(script):
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(1280, 791), auto_dock=False)
    h = p.H
    step_ = p.step

    def lua(code):
        p.rt.execute(code)

    def ev(code):
        return p.rt.eval("function() return " + code + " end")()

    def call(args, code):
        return p.rt.eval("function(" + args + ") " + code + " end")

    def step(mx=-200, my=-200, cap=0, dt=.08, ch=None):
        p.set_state(mx=mx, my=my, cap=cap)
        if ch is not None:
            h.ch = ch
        step_(dt)
        if ch is not None:
            h.ch = 0
        assert not h.err, h.err

    def refresh(dt=.08):
        lua("if H.work then H.work.rackNext=nil end")
        step(dt=dt)

    def point(x, y):
        sx, sy = p.rt.eval("function(x,y) return H.fit:point(x,y) end")(x, y)
        assert sx > 0 and sy > 0, (x, y, sx, sy)
        return sx, sy

    def click(x, y, right=False, cap=None):
        sx, sy = point(x, y)
        c = (2 if right else 1) if cap is None else cap
        step(sx, sy, c)
        step(sx, sy, 0)

    def drag(x0, y0, x1, y1, cancel=None, right_cancel=False, hold=1):
        a, b = point(x0, y0)
        step(a, b, 1)
        a, b = point(x1, y1)
        for _ in range(hold):
            step(a, b, 1)
        if cancel == "esc":
            step(a, b, 1, ch=27)
        if right_cancel:
            step(a, b, 2)
        step(a, b, 0)
        step(a, b, 0)

    def texts():
        rt = h.work.rackText
        if rt is None:
            return []
        return [(str(a[1]), float(a[2]), float(a[3]), float(a[4]), float(a[5]), float(a[6]))
                for a in rt.values()]

    def all_text():
        return [row[0] for row in texts()]

    def find_text(name, y0=295, y1=353, sz=None, refresh_first=True):
        if refresh_first:
            refresh()
        for s, x, y, w, hh, siz in texts():
            if s == name and (name not in ("A", "B") or y >= 325) and y0 <= y <= y1 and (sz is None or siz == sz):
                return x, y, w, hh
        raise AssertionError((name, y0, y1, sz, texts()))

    def click_text(name, y0=295, y1=353, sz=None, right=False):
        x, y, w, hh = find_text(name, y0, y1, sz)
        click(x + w / 2, y + hh / 2, right=right)
        refresh()

    def sample_view():
        lua("""
          local w=H.work
          w:cancelMix()
          w:stopSample(true)
          w:sampleHistory()
          w.fileOpen=true;w.sampleWide=true
          w.directory="C:/Lib/"
          w.fileDeep=false;w.scan=nil;w.searchBusy=nil;w.starSamples=false;w.rootClosed=false
          w.fileQuery="";w.fileCategory=nil;w.fileKind=nil;w.fileType=nil
          w.branchQueue={};w.returnSearch=nil;w.search=nil
          w.offsets={0,0,0}
          w.files={}
          w.fileRows={}
          for _,n in ipairs(H.rowNames) do
            w.fileRows[#w.fileRows+1]={path="C:/Lib/"..n,name=n,category="OTHER",kind="ONE SHOT",type="WAV",depth=0}
          end
          w.sample=nil;w.sampleRow=nil
          H.ps=0;H.offline={};H.nowave={};H.compareFail=nil;H.restoreFail=nil
          H.item={file="C:/Lib/Original_A.wav",C_LOCK=0,D_POSITION=10,D_LENGTH=2.0,B_LOOPSRC=0,
                  D_PLAYRATE=1,D_STARTOFFS=0.03,takeName="Take label"}
          H.seq=0;H.trial=nil;H.restored=0;H.trim=nil;H.trimCalls={}
          H.starts=0;H.listening=nil;H.cue=0;H.drops=0;H.dropped={}
        """)
        refresh()

    def reset_basket():
        lua("""
          local p=H.project
          H.ext[p]=H.ext[p] or {}
          for i=1,6 do
            H.ext[p]["basket."..i]=nil
            H.ext[p]["basket.wave."..i]=nil
          end
          H.work:resetPages()
          H.version=H.version+1
        """)

    def select_path(path):
        name = path.split("/")[-1]
        lua(f"H.work:selectSample({{path={L(path)},name={L(name)}}})")

    def keep_path(path, slot=None):
        select_path(path)
        if slot is None:
            lua("H.work:keepSampleInBasket()")
        else:
            lua(f"H.work:keepSampleInBasket({slot})")
        refresh()

    def basket_paths():
        return ev("(function() local st=H.work:pageState('BASKET'); local t={};"
                  "for i=1,6 do t[i]=st.slots[i] and st.slots[i].path or '' end;"
                  "return table.concat(t,'|') end)()").split("|")

    def slot_sigs():
        return p.rt.eval("function() local st=H.work:pageState('BASKET'); local out={};"
                         "for i=1,6 do local w=st.slots[i] and st.slots[i].wave;"
                         "if not w then out[i]='nil' else local s=0;"
                         "for k=1,#w do s=s+(tonumber(w[k]) or 0)*k end;"
                         "out[i]=#w..':'..string.format('%.5f',s) end end;"
                         "return table.concat(out,'|') end")().split("|")

    def count():
        return int(ev("H.work:pageState('BASKET').count"))

    def opened():
        return bool(ev("H.work:pageState('BASKET').open"))

    def msg():
        return str(ev("H.work.msg or ''"))

    def ext(proj="A", key=None):
        if key is None:
            return p.rt.eval("function(p) return H.ext[p] end")(proj)
        return str(p.rt.eval("function(p,k) return H.ext[p][k] or '' end")(proj, key))

    def geom():
        vals = ev("(function() local g=H.work:pageState('BASKET').geom; if not g then return '' end;"
                  "return g.x..' '..g.w..' '..g.h end)()")
        assert vals, "basket shelf was not drawn"
        return [int(x) for x in vals.split()]

    def slot_rect(i):
        x, w, hh = geom()
        width = w - 9
        a = width * (i - 1) // 6
        bx = x + 6 + a
        bw = width * i // 6 - a - 3
        return bx, ev("H.work:pageState('BASKET').geom.y"), bw, hh - 5

    def slot_xy(i):
        bx, y, bw, bh = slot_rect(i)
        return bx + max(28, bw // 2 - 6), y + min(30, bh // 2)

    def dir_xy(i):
        bx, y, bw, bh = slot_rect(i)
        return bx + bw - 11, y + 11

    def key_digit(n, dt=.08):
        sx, sy = point(60, 370)
        step(sx, sy, 0, dt=dt, ch=48 + n)
        # Drop the held key and let any preview state settle.
        step(sx, sy, 0, dt=.02)

    def click_slot(i, right=False):
        x, y = slot_xy(i)
        click(x, y, right=right)
        refresh()

    def click_dir(i):
        x, y = dir_xy(i)
        click(x, y)
        # Keep the immediate notice for offline assertions before extra frames.

    def wait_refresh(cond, frames=12):
        for _ in range(frames):
            if cond():
                return True
            refresh()
        return cond()

    step()
    step()
    reset_basket()
    sample_view()

    # ------------------------------------------------------------------ 1
    # Fixed 1-6 keys: each slot keeps its own key, waveform and drag source.
    select_path("C:/Lib/Slot1_B.wav")
    click_text("+ KEEP")
    assert count() == 1 and basket_paths()[0] == "C:/Lib/Slot1_B.wav" and opened()
    keep_path("C:/Lib/Slot2_C.wav")
    keep_path("C:/Lib/Slot3_D.wav")
    assert count() == 3
    sigs0 = slot_sigs()
    assert ext("A", "basket.1") == "C:/Lib/Slot1_B.wav"
    assert ext("A", "basket.2") == "C:/Lib/Slot2_C.wav"
    assert ext("A", "basket.3") == "C:/Lib/Slot3_D.wav"
    thumb3 = ext("A", "basket.wave.3")
    assert len(thumb3) == 64 and re.fullmatch(r"[0-9a-f]{64}", thumb3), thumb3
    assert len(ev("H.work:pageState('BASKET').slots[3].wave")) >= 64

    lua("H.work:stopSample(true)")
    key_digit(1)
    assert h.listening == "C:/Lib/Slot1_B.wav" and ev("H.work.sample.path") == "C:/Lib/Slot1_B.wav"
    pid = ev("H.work.playingFile")
    assert pid == "C:/Lib/Slot1_B.wav"
    key_digit(2)
    assert h.listening == "C:/Lib/Slot2_C.wav" and ev("H.work.sample.path") == "C:/Lib/Slot2_C.wav"
    key_digit(3)
    assert h.listening == "C:/Lib/Slot3_D.wav" and ev("H.work.sample.path") == "C:/Lib/Slot3_D.wav"
    starts = h.starts
    key_digit(4)
    assert h.starts == starts and msg() == "EMPTY SLOT" and ev("H.work.sample.path") == "C:/Lib/Slot3_D.wav"
    key_digit(7)
    assert h.starts == starts
    assert slot_sigs() == sigs0 and basket_paths()[:3] == [
        "C:/Lib/Slot1_B.wav", "C:/Lib/Slot2_C.wav", "C:/Lib/Slot3_D.wav"]
    # A plain click on a slot still listens through the shared candidate path.
    click_slot(2)
    assert h.listening == "C:/Lib/Slot2_C.wav" and ev("H.work.sample.path") == "C:/Lib/Slot2_C.wav"
    assert h.starts == starts + 1

    # Inline search owns the keyboard: digits go to the query, never to slots.
    lua('H.work:searchStart("samples","",{apply=function(v) H.work:fileFilter(v) end})')
    assert ev("H.work.search ~= nil")
    starts = h.starts
    sx, sy = point(60, 370)
    step(sx, sy, 0, ch=ord("1"))
    step(sx, sy, 0, ch=ord("2"))
    assert ev("H.work.search.text") == "12"
    assert h.starts == starts
    assert not ev("H.work.cargo ~= nil")
    assert not ev("H.work:pageKey(49,60,370)")
    assert h.starts == starts
    step(sx, sy, 0, ch=27)
    assert not ev("H.work.search ~= nil")
    key_digit(1)
    assert h.listening == "C:/Lib/Slot1_B.wav" and h.starts == starts + 1
    print("[keys]          1-6 fixed slots, empty/offline guards and inline-search digit protection")

    # Another writer changes the slot just as the project poll becomes due.
    # Right-click refers to what was drawn, not the newly loaded occupant.
    refresh(dt=.3)
    a, b = point(*slot_xy(1))
    assert basket_paths()[0] == "C:/Lib/Slot1_B.wav"
    ext()["basket.1"] = "C:/Lib/Added_H.wav"
    ext()["basket.wave.1"] = "a" * 64
    h.version += 1
    version = h.version
    step(a, b, 2, dt=.3)
    assert msg() == "BASKET CHANGED" and h.version == version, msg()
    assert ext("A", "basket.1") == "C:/Lib/Added_H.wav" and ext("A", "basket.wave.1") == "a" * 64
    step(a, b, 0)
    assert basket_paths()[0] == "C:/Lib/Added_H.wav"
    click_slot(1, right=True)
    assert count() == 2 and not ext("A", "basket.1") and not ext("A", "basket.wave.1")

    # ------------------------------------------------------------------ 2
    # Drag slot 1 onto slot 3: highlight first, exchange on release only.
    reset_basket()
    sample_view()
    keep_path("C:/Lib/Slot1_B.wav")
    keep_path("C:/Lib/Slot2_C.wav")
    keep_path("C:/Lib/Slot3_D.wav")
    paths0 = basket_paths()
    sigs0 = slot_sigs()
    ext0 = {k: ext("A", k) for k in ("basket.1", "basket.2", "basket.3",
                                     "basket.wave.1", "basket.wave.2", "basket.wave.3")}
    x1, y1 = slot_xy(1)
    x3, y3 = slot_xy(3)
    lua("""
      local banner=H.work.dropBanner
      function H.work:dropBanner(line,...)
        H.banner=line
        return banner(self,line,...)
      end
    """)
    # A file from the list cannot replace an occupied slot by drag.
    step(*point(h.work.sampleLeft+68, h.work.sampleTop+10), 1)
    for _ in range(2):
        step(*point(x1, y1), 1)
    assert "IN USE" in all_text() and h.banner == "SLOT IN USE"
    step(*point(x1, y1), 0)
    assert msg() == "SLOT IN USE" and basket_paths() == paths0 and slot_sigs() == sigs0
    assert h.drops == 0 and not h.work.cargo
    a, b = point(x1, y1)
    step(a, b, 1)
    assert ev("H.work.cargo ~= nil and H.work.cargo.basketSlot == 1")
    assert ev("H.work.cargo.data.path") == "C:/Lib/Slot1_B.wav"
    a, b = point(x3, y3)
    step(a, b, 1)
    step(a, b, 1)
    assert ev("H.work.cargo.moved and H.work.cargo.basketTarget == 3 and H.work.cargo.basketOver")
    assert any(t == "SWAP" for t in all_text()), all_text()
    assert "SWAP SLOT 1 <> 3" in h.banner
    assert basket_paths() == paths0  # not written yet
    # Esc cancels the drag without touching either candidate.
    step(a, b, 1, ch=27)
    assert ev("H.work.cargo == nil")
    step(a, b, 0)
    refresh()
    assert basket_paths() == paths0 and slot_sigs() == sigs0
    assert [ext("A", k) for k in ext0] == list(ext0.values())

    # Right click also cancels a held exchange.
    a, b = point(x1, y1)
    step(a, b, 1)
    a, b = point(x3, y3)
    step(a, b, 1)
    step(a, b, 1)
    assert ev("H.work.cargo and H.work.cargo.basketTarget == 3")
    step(a, b, 2)
    step(a, b, 0)
    refresh()
    assert basket_paths() == paths0 and slot_sigs() == sigs0
    assert [ext("A", k) for k in ext0] == list(ext0.values())

    # Crossing onto a third slot on the release frame does not swap it.
    step(*point(x1, y1), 1)
    step(*point(x3, y3), 1)
    assert ev("H.work.cargo and H.work.cargo.basketTarget == 3")
    step(*point(*slot_xy(2)), 0)
    refresh()
    assert not h.work.cargo and basket_paths() == paths0 and slot_sigs() == sigs0
    assert [ext("A", k) for k in ext0] == list(ext0.values())

    # A slot can change before the throttled project poll. Compare against
    # the actual drag origin and the destination shown on the last held frame.
    for changed in (1, 3):
        step(*point(x1, y1), 1)
        step(*point(x3, y3), 1)
        k = f"basket.{changed}"
        ext()[k] = "C:/Lib/Added_H.wav"
        step(*point(x3, y3))
        assert msg() == "BASKET CHANGED" and not h.work.cargo
        assert ext("A", k) == "C:/Lib/Added_H.wav"
        assert all(ext("A", key) == value for key, value in ext0.items() if key != k)
        # Recreate the original full resolution, in-memory candidate.
        ext()[k] = None
        keep_path(ext0[k], slot=changed)
        assert slot_sigs() == sigs0
    # A refused second write cannot overwrite the destination of a swap.
    h.refuse = "basket.1"
    drag(x1, y1, x3, y3, hold=2)
    h.refuse = None
    assert msg() == "BASKET WRITE FAILED" and basket_paths() == paths0
    assert slot_sigs() == sigs0 and {k: ext("A", k) for k in ext0} == ext0

    # Real exchange.
    drag(x1, y1, x3, y3, hold=2)
    refresh()
    assert basket_paths()[:3] == ["C:/Lib/Slot3_D.wav", "C:/Lib/Slot2_C.wav", "C:/Lib/Slot1_B.wav"]
    assert slot_sigs()[0] == sigs0[2] and slot_sigs()[2] == sigs0[0]
    assert slot_sigs()[1] == sigs0[1]
    assert ext("A", "basket.1") == "C:/Lib/Slot3_D.wav"
    assert ext("A", "basket.3") == "C:/Lib/Slot1_B.wav"
    assert ext("A", "basket.wave.1") == ext0["basket.wave.3"]
    assert ext("A", "basket.wave.3") == ext0["basket.wave.1"]
    assert "SWAPPED" in msg(), msg()
    # Labels and keys follow the moved candidates.
    labels = p.rt.eval("function() local l=H.work:pageState('BASKET').labels; return l[1]..'|'..l[3] end")()
    assert labels is not None
    lua("H.work:stopSample(true)")
    key_digit(1)
    assert h.listening == "C:/Lib/Slot3_D.wav" and ev("H.work.sample.path") == "C:/Lib/Slot3_D.wav"
    key_digit(3)
    assert h.listening == "C:/Lib/Slot1_B.wav" and ev("H.work.sample.path") == "C:/Lib/Slot1_B.wav"
    # Drag now carries the new slot-3 content (old slot 1).
    a, b = point(*slot_xy(3))
    step(a, b, 1)
    assert ev("H.work.cargo.data.path") == "C:/Lib/Slot1_B.wav" and ev("H.work.cargo.basketSlot") == 3
    step(a, b, 0)
    refresh()

    # Move to an empty slot via drag: slot 3 -> empty slot 5.
    drag(*slot_xy(3), *slot_xy(5), hold=2)
    assert "MOVE SLOT 3 > 5" in h.banner
    refresh()
    assert basket_paths()[2] == "" and basket_paths()[4] == "C:/Lib/Slot1_B.wav"
    assert "MOVED" in msg(), msg()
    # Dragging any slot onto a track destination inserts the same candidate.
    x5, y5 = slot_xy(5)
    a, b = point(x5, y5)
    step(a, b, 1)
    a, b = point(100, 307)
    step(a, b, 1)
    step(a, b, 1)
    step(a, b, 0)
    refresh()
    assert h.drops == 1, h.drops
    dropped = p.rt.eval("function() local it=H.dropped[1]; return it.file end")()
    assert dropped == "C:/Lib/Slot1_B.wav", dropped
    assert not ev("H.work.cargo ~= nil")
    # One frame over the slot is enough, but changing the target on the
    # release frame must still cancel without auditioning or overwriting.
    source = h.work.sampleLeft + 68, h.work.sampleTop + 10
    before, starts = basket_paths(), h.starts
    step(*point(*source), 1)
    step(*point(*slot_xy(6)), 1)
    assert h.banner == "KEEP IN SLOT 6"
    step(*point(*slot_xy(4)), 0)
    assert msg() == "DROP CANCELLED" and basket_paths() == before
    drag(*source, *slot_xy(6), hold=1)
    assert basket_paths()[5] == "C:/Lib/Original_A.wav"
    assert h.starts == starts and not h.work.cargo and h.drops == 1
    print("[swap]          drag exchange/move, highlight, Esc/right cancel, keys and track drag follow slots")

    # ------------------------------------------------------------------ 3
    # Full tray: +KEEP must ask which slot to replace; cancel keeps every old slot.
    reset_basket()
    sample_view()
    names = ["Slot1_B.wav", "Slot2_C.wav", "Slot3_D.wav", "Slot4_E.wav", "Slot5_F.wav", "Slot6_G.wav"]
    for i, n in enumerate(names, 1):
        keep_path("C:/Lib/" + n, slot=i)
    assert count() == 6
    paths0 = basket_paths()
    sigs0 = slot_sigs()
    ext0 = {k: ext("A", k) for k in list(ext("A").keys())}
    assert paths0 == ["C:/Lib/" + n for n in names]
    select_path("C:/Lib/Added_H.wav")
    refresh()
    h.menu = None
    h.response = 0
    click_text("+ KEEP")
    assert h.menu and "CANCEL" in h.menu and "Slot4_E.wav" in h.menu, h.menu
    assert count() == 6 and basket_paths() == paths0 and slot_sigs() == sigs0
    assert {k: ext("A", k) for k in ext0} == ext0
    assert ev("H.work.sample.path") == "C:/Lib/Added_H.wav"
    assert "BASKET UNCHANGED" in msg(), msg()
    # Explicit CANCEL item (index 7) also leaves everything intact.
    h.response = 7
    click_text("+ KEEP")
    assert basket_paths() == paths0 and slot_sigs() == sigs0
    assert {k: ext("A", k) for k in ext0} == ext0
    # The project slot changed while the native menu was up. An explicit
    # choice for Slot4_E does not authorize replacing the new occupant.
    h.response = 4
    h.duringMenu = "C:/Lib/Original_A.wav"
    click_text("+ KEEP")
    h.duringMenu = None
    assert msg() == "BASKET CHANGED" and ext("A", "basket.4") == "C:/Lib/Original_A.wav"
    ext()["basket.4"] = paths0[3]
    lua("H.version=H.version+1;H.work.index=nil")
    refresh()
    h.refuse = "basket.wave.4"
    click_text("+ KEEP")
    h.refuse = None
    assert msg() == "BASKET WRITE FAILED" and {k: ext("A", k) for k in ext0} == ext0
    # Choose slot 4 explicitly.
    h.response = 4
    refresh()
    select_path("C:/Lib/Added_H.wav")
    click_text("+ KEEP")
    p4 = basket_paths()
    assert p4[3] == "C:/Lib/Added_H.wav" and count() == 6
    assert p4[:3] == paths0[:3] and p4[4:] == paths0[4:]
    assert ext("A", "basket.4") == "C:/Lib/Added_H.wav" and len(ext("A", "basket.wave.4")) == 64
    assert slot_sigs()[3] != sigs0[3]
    for i in (0, 1, 2, 4, 5):
        assert slot_sigs()[i] == sigs0[i]
        assert ext("A", "basket." + str(i + 1)) == ext0["basket." + str(i + 1)]
    assert "REPLACED SLOT 4" in msg(), msg()

    # Recording protects removal, addition, replacement and swap.
    h.ps = 4
    before = basket_paths()
    before_sigs = slot_sigs()
    before_ext = {k: ext("A", k) for k in ext("A").keys()}
    click_slot(4, right=True)
    assert basket_paths() == before and "CANNOT EDIT BASKET" in msg()
    keep_path("C:/Lib/Slot1_B.wav", slot=5)
    assert basket_paths() == before and slot_sigs() == before_sigs
    h.response = 2
    click_text("+ KEEP")
    assert basket_paths() == before and slot_sigs() == before_sigs
    assert {k: ext("A", k) for k in before_ext} == before_ext
    drag(*slot_xy(1), *slot_xy(2), hold=2)
    refresh()
    assert basket_paths() == before and slot_sigs() == before_sigs
    assert {k: ext("A", k) for k in before_ext} == before_ext
    assert "CANNOT EDIT BASKET" in msg()
    # Digits only report RECORDING; they never start a preview or move selection.
    starts = h.starts
    sample = ev("H.work.sample.path")
    key_digit(1)
    assert h.starts == starts and msg() == "RECORDING"
    assert ev("H.work.sample.path") == sample
    h.ps = 0
    print("[full]          explicit replace menu, cancel/no-loss, recording write guard")

    # ------------------------------------------------------------------ 4
    # Offline slot is shown, never cleared, and keys/clicks/compare leave the
    # previous candidate alone. Restoring the file makes it usable again.
    reset_basket()
    sample_view()
    for i, n in enumerate(names[:3], 1):
        keep_path("C:/Lib/" + n, slot=i)
    select_path("C:/Lib/Slot1_B.wav")
    lua("H.work:stopSample()")
    key_digit(1)
    assert ev("H.work.playingFile") == "C:/Lib/Slot1_B.wav"
    h.offline["C:/Lib/Slot2_C.wav"] = True
    assert wait_refresh(lambda: bool(ev("H.work:pageState('BASKET').offline[2]")), 12)
    assert "OFFLINE" in all_text(), all_text()
    assert basket_paths()[:3] == ["C:/Lib/Slot1_B.wav", "C:/Lib/Slot2_C.wav", "C:/Lib/Slot3_D.wav"]
    assert len(ev("H.work:pageState('BASKET').slots[2].wave")) >= 64
    starts, listening, sample = h.starts, h.listening, ev("H.work.sample.path")
    key_digit(2)
    assert h.starts == starts and h.listening == listening
    assert ev("H.work.sample.path") == sample
    assert msg() == "SLOT 2 OFFLINE", msg()
    # Clicking and trying to drag an offline slot does nothing.
    click_slot(2)
    assert not ev("H.work.cargo ~= nil") and h.starts == starts
    assert ev("H.work.sample.path") == sample and basket_paths()[1] == "C:/Lib/Slot2_C.wav"
    drag(*slot_xy(2), *slot_xy(3), hold=2)
    refresh()
    assert basket_paths()[:3] == ["C:/Lib/Slot1_B.wav", "C:/Lib/Slot2_C.wav", "C:/Lib/Slot3_D.wav"]
    # Back online: the same slot and thumbnail work again.
    h.offline["C:/Lib/Slot2_C.wav"] = None
    key_digit(2)
    assert h.listening == "C:/Lib/Slot2_C.wav" and ev("H.work.sample.path") == "C:/Lib/Slot2_C.wav"
    assert wait_refresh(lambda: not ev("H.work:pageState('BASKET').offline[2]"), 12)
    assert "OFFLINE" not in all_text(), all_text()

    # A retained waveform is still useful for identification. When its
    # file disappears the title owns the warning and seeking is disabled.
    wave_y = h.work.waveY + h.work.waveHeight / 2
    click(60, wave_y, right=True)
    assert not h.listening
    h.offline["C:/Lib/Slot2_C.wav"] = True
    refresh()
    assert "OFFLINE" in all_text() and "SAMPLE OFFLINE" not in all_text()
    starts = h.starts
    click(60, wave_y)
    assert msg() == "SAMPLE OFFLINE" and h.starts == starts
    h.offline["C:/Lib/Slot2_C.wav"] = None
    refresh()
    click(60, wave_y)
    assert h.starts == starts + 1 and h.listening == "C:/Lib/Slot2_C.wav"

    # IN MIX shares the same candidate. When its file goes offline the badge
    # and slot say so, digits/B stay safe, A remains and the candidate is kept.
    select_path("C:/Lib/Slot1_B.wav")
    refresh()
    click_text("IN MIX")
    assert ev("H.work.compare.candidate == H.work.sample")
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot1_B.wav"
    h.offline["C:/Lib/Slot1_B.wav"] = True
    assert wait_refresh(lambda: bool(ev("H.work:pageState('BASKET').offline[1]")), 12)
    texts_now = all_text()
    assert "OFFLINE" in texts_now and "B CANDIDATE OFFLINE" in texts_now, texts_now
    starts = h.starts
    sample = ev("H.work.sample.path")
    key_digit(1)
    assert msg() == "SLOT 1 OFFLINE" and h.starts == starts
    assert ev("H.work.sample.path") == sample
    assert ev("H.work.compare ~= nil and H.work.compare.token == nil")
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot1_B.wav"
    click_text("B")
    assert h.trial is None and not ev("H.work.compare.token")
    assert ev("H.work.compare ~= nil")
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot1_B.wav"
    assert msg() == "CANNOT COMPARE FILE", msg()
    refresh()
    assert "Original_A.wav" in all_text(), all_text()
    # Restoring the file makes B work again with the same candidate identity.
    h.offline["C:/Lib/Slot1_B.wav"] = None
    refresh()
    click_text("B")
    assert h.trial == "C:/Lib/Slot1_B.wav" and ev("H.work.compare.token")
    assert ev("H.work.compare.candidate == H.work.sample")
    lua("H.work:cancelMix()")
    refresh()
    assert not ev("H.work.compare ~= nil") and h.trial is None
    print("[offline]       offline marker, safe key/click/drag, no clearing, IN MIX badge and recovery")

    # ------------------------------------------------------------------ 5
    # Return to candidate folder from the basket icon, the monitor DIR key
    # and right-click on B; BACK restores the old search and scroll position.
    reset_basket()
    sample_view()
    keep_path("C:/Lib/Sub/InFolder_J.wav", slot=1)
    keep_path("C:/Lib/Slot1_B.wav", slot=2)
    # Build a prior filtered/search browse state worth restoring.
    lua("""
      local w=H.work
      w:stopSample(true)
      w.directory="C:/Lib/";w.fileDeep=true;w.fileQuery="prior";w.fileWords={}
      w.fileRows={}
      for i=1,40 do
        local n=string.format("Prior_%02d.wav",i)
        w.fileRows[i]={path="C:/Lib/"..n,name=n,category="OTHER",kind="ONE SHOT",type="WAV",depth=0}
      end
      w.files=w.fileRows
      w.offsets={0,0,20};w.browseAt=20;w.searchBusy=nil;w.returnSearch=nil
    """)
    refresh()
    click_dir(1)
    assert ev("H.work.directory") == "C:/Lib/Sub/", ev("H.work.directory")
    assert ev("H.work.returnSearch ~= nil")
    assert wait_refresh(lambda: ev("H.work.sample ~= nil and H.work.sample.path") == "C:/Lib/Sub/InFolder_J.wav", 12)
    assert ev("H.work.sample.path") == "C:/Lib/Sub/InFolder_J.wav"
    assert ev("H.work.returnSearch ~= nil")
    click_text("BACK", y0=258, y1=300)
    assert ev("H.work.directory") == "C:/Lib/" and ev("H.work.fileQuery") == "prior"
    assert ev("H.work.fileDeep") == True and ev("H.work.offsets[3]") == 20
    assert not ev("H.work.returnSearch ~= nil")

    # Monitor DIR / right-click B from an active comparison both navigate and
    # cleanly end the comparison first.
    reset_basket()
    sample_view()
    keep_path("C:/Lib/Sub/InFolder_J.wav", slot=1)
    keep_path("C:/Lib/Slot1_B.wav", slot=2)
    select_path("C:/Lib/Slot1_B.wav")
    refresh()
    click_text("IN MIX")
    assert ev("H.work.compare ~= nil")
    click_text("B")
    assert h.trial == "C:/Lib/Slot1_B.wav" and ev("H.work.compare.token")
    # Right-click B: restore original, cancel comparison, reveal candidate folder.
    x, y, w, hh = find_text("B")
    click(x + w / 2, y + hh / 2, right=True)
    refresh()
    assert not ev("H.work.compare ~= nil") and h.trial is None
    assert ev("H.work.directory") == "C:/Lib/"
    assert wait_refresh(lambda: ev("H.work.sample.path") == "C:/Lib/Slot1_B.wav", 12)
    # Monitor DIR button while comparing another candidate.
    select_path("C:/Lib/Sub/InFolder_J.wav")
    refresh()
    click_text("IN MIX")
    assert ev("H.work.compare ~= nil")
    x, y, w, hh = find_text("DIR", y0=285, y1=320)
    click(x + w / 2, y + hh / 2)
    refresh()
    assert not ev("H.work.compare ~= nil")
    assert ev("H.work.directory") == "C:/Lib/Sub/"
    assert wait_refresh(lambda: ev("H.work.sample.path") == "C:/Lib/Sub/InFolder_J.wav", 12)
    # Offline candidate still returns to its folder and says so.
    reset_basket()
    sample_view()
    keep_path("C:/Lib/Sub/InFolder_J.wav", slot=1)
    h.offline["C:/Lib/Sub/InFolder_J.wav"] = True
    refresh()
    click_dir(1)
    assert msg() == "SAMPLE OFFLINE", msg()
    assert ev("H.work.directory") == "C:/Lib/Sub/"
    print("[folder]        basket icon, monitor DIR, B right-click, BACK restores search/scroll")

    # ------------------------------------------------------------------ 6
    # Ordinary audition and IN MIX share one candidate identity. Switching
    # basket slots during a comparison updates B, MATCH and waveform without
    # leaving the previous candidate behind.
    reset_basket()
    sample_view()
    for i, n in enumerate(["Slot1_B.wav", "Slot2_C.wav", "Slot3_D.wav"], 1):
        keep_path("C:/Lib/" + n, slot=i)
    keep_path("C:/Lib/Original_A.wav", slot=5)
    keep_path("C:/Lib/NoWave_K.wav", slot=4)
    select_path("C:/Lib/Slot1_B.wav")
    refresh()
    click_text("IN MIX")
    cm = ev("H.work.compare")
    assert cm and ev("H.work.compare.candidate == H.work.sample")
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot1_B.wav"
    assert ev("H.work.compare.match.state") == "MATCHED"
    assert abs(float(ev("H.work.compare.match.gainDb")) - 12.0) < .05
    assert abs(float(ev("H.work.compare.match.appliedDb")) - 0.0) < .05
    # Digit 1 switches to slot 1's candidate (KEY 1) while A is sounding.
    key_digit(1)
    assert ev("H.work.compare.token") and h.trial == "C:/Lib/Slot1_B.wav"
    assert ev("H.work.compare.candidate == H.work.sample")
    assert abs(float(ev("H.work.compare.match.gainDb")) - 12.0) < .05
    assert abs(float(ev("H.work.compare.match.appliedDb")) - 12.0) < .05 and h.trim == 1200
    refresh()
    assert "Slot1_B.wav" in all_text() or "Slot1 B" in all_text(), all_text()
    # Switch to slot 2: new trial, new gain, new waveform, no old residue.
    seq1 = h.seq
    key_digit(2)
    assert h.seq > seq1 and h.trial == "C:/Lib/Slot2_C.wav"
    assert ev("H.work.compare.token") and ev("H.work.compare.candidate == H.work.sample")
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot2_C.wav"
    assert abs(float(ev("H.work.compare.match.gainDb")) - 6.0) < .05
    assert h.trim == 600
    assert abs(float(ev("H.work.compare.match.originalDb")) + 6.0206) < .05
    assert abs(float(ev("H.work.compare.match.candidateDb")) + 12.0206) < .05
    refresh()
    assert "Slot2_C.wav" in all_text() or "Slot2 C" in all_text(), all_text()
    # A keeps B as the last candidate, then B restores it exactly.
    click_text("A")
    assert not ev("H.work.compare.token") and h.trial is None
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot2_C.wav"
    refresh()
    assert ev("H.work:mixTime(H.work.compare.original)") is None
    click_text("B")
    assert ev("H.work.compare.token") and h.trial == "C:/Lib/Slot2_C.wav" and h.trim == 600
    # Switch back to slot 1 from B.
    key_digit(1)
    assert h.trial == "C:/Lib/Slot1_B.wav" and h.trim == 1200
    assert ev("H.work.compare.candidate == H.work.sample")
    # A slot that points at the original sample returns to A without losing B.
    key_digit(5)
    assert not ev("H.work.compare.token") and h.trial is None
    assert msg() == "ORIGINAL SAMPLE"
    assert ev("H.work.compare.candidate.path") == "C:/Lib/Slot1_B.wav"
    assert ev("H.work.sample.path") == "C:/Lib/Slot1_B.wav"
    # A candidate without peaks never inherits the previous waveform.
    click_text("B")
    assert h.trial == "C:/Lib/Slot1_B.wav"
    key_digit(4)
    cw = ev("(function() local c=H.work.compare; return (c and c.candidate and c.candidate.path or '')..'|'..tostring(c and c.candidate and c.candidate.wave) end)()")
    assert cw == "C:/Lib/NoWave_K.wav|nil", cw
    assert h.trial == "C:/Lib/NoWave_K.wav"
    refresh()
    assert "No waveform" in all_text(), all_text()
    # MATCH toggle applies to whichever candidate is now selected.
    click_text("MATCH")
    assert ev("H.work.compare.match.on") == False and h.trim == 0
    key_digit(2)
    assert ev("H.work.compare.match.state") == "OFF" and h.trim == 0 and ev("H.work.compare.token")
    click_text("MATCH")
    assert abs(float(ev("H.work.compare.match.gainDb")) - 6.0) < .05 and h.trim == 600
    # Recording ends the comparison and leaves basket intact.
    h.ps = 4
    refresh()
    assert not ev("H.work.compare ~= nil") and h.trial is None
    h.ps = 0
    assert basket_paths()[:5] == ["C:/Lib/Slot1_B.wav", "C:/Lib/Slot2_C.wav",
                                  "C:/Lib/Slot3_D.wav", "C:/Lib/NoWave_K.wav", "C:/Lib/Original_A.wav"]
    print("[identity]      shared candidate object, slot switching updates A/B/MATCH/wave, MATCH off/on")

    # ------------------------------------------------------------------ 7
    # Save/reopen and project switches reload every slot path and thumbnail;
    # legacy path/thumbnail keys load unchanged and survive swaps.
    reset_basket()
    sample_view()
    for i, n in enumerate(["Slot1_B.wav", "Slot2_C.wav", "Slot3_D.wav", "Slot4_E.wav"], 1):
        keep_path("C:/Lib/" + n, slot=i)
    saved_paths = basket_paths()
    saved_ext = {k: ext("A", k) for k in ext("A").keys()}
    # Compare active across a project switch restores the original.
    select_path("C:/Lib/Slot2_C.wav")
    refresh()
    click_text("IN MIX")
    click_text("B")
    assert h.trial == "C:/Lib/Slot2_C.wav"
    restored = h.restored
    h.project = "B"
    step(dt=.3)
    refresh()
    assert not ev("H.work.compare ~= nil") and h.trial is None and h.restored == restored + 1
    # Project B has its own basket.
    bstate = count()
    assert bstate == 0 and basket_paths() == [""] * 6, (bstate, basket_paths())
    # Populate B differently; A must not change.
    sample_view()
    keep_path("C:/Lib/Added_H.wav", slot=2)
    assert ext("B", "basket.2") == "C:/Lib/Added_H.wav" and basket_paths()[1] == "C:/Lib/Added_H.wav"
    assert {k: ext("A", k) for k in saved_ext} == saved_ext
    # Back to A: every slot path/thumbnail/thum wave is restored without mixing.
    h.project = "A"
    step(dt=.3)
    sample_view()
    assert count() == 4
    got = basket_paths()
    assert got == saved_paths, (got, saved_paths)
    for i in range(1, 5):
        thumb = ext("A", "basket.wave." + str(i))
        assert len(thumb) == 64 and re.fullmatch(r"[0-9a-f]{64}", thumb)
        vals = p.rt.eval("function(i) local w=H.work:pageState('BASKET').slots[i].wave; local t={};"
                         "for k=1,#w do t[k]=w[k] end; return t end")(i)
        assert len(vals) == 64
        for k in range(1, 65):
            expected = (int(thumb[k - 1], 16) / 15) ** 2
            assert abs(float(vals[k]) - expected) < 1e-9
    assert len(ext("A", "basket.wave.4")) == 64
    # Simulate closing and reopening the same project: discard page state.
    lua("H.work:resetPages()")
    refresh()
    assert not opened()
    assert basket_paths() == saved_paths and count() == 4
    assert slot_sigs()[:4] != ["nil"] * 4

    # Legacy saved data: path without wave, plus a valid 64-char thumbnail
    # and an invalid thumbnail. None may borrow a neighbour's waveform.
    legacy_thumb = "0123456789abcdef" * 4
    lua("""
      H.ext.C={}
      H.ext.C["basket.1"]="C:/Lib/Legacy_I.wav"
      H.ext.C["basket.2"]="C:/Lib/Slot1_B.wav"
      H.ext.C["basket.wave.2"]=%s
      H.ext.C["basket.3"]="C:/Lib/Slot2_C.wav"
      H.ext.C["basket.wave.3"]="bad"
      H.project="C"
    """ % L(legacy_thumb))
    step(dt=.3)
    sample_view()
    lua("H.work:pageState('BASKET').open=true")
    refresh()
    assert count() == 3
    assert basket_paths()[:3] == ["C:/Lib/Legacy_I.wav", "C:/Lib/Slot1_B.wav", "C:/Lib/Slot2_C.wav"]
    assert not ev("H.work:pageState('BASKET').slots[1].wave ~= nil")
    assert not ev("H.work:pageState('BASKET').slots[3].wave ~= nil")
    w2 = p.rt.eval("function() local w=H.work:pageState('BASKET').slots[2].wave; local t={};"
                   "for k=1,#w do t[k]=w[k] end; return t end")()
    assert len(w2) == 64
    for k in range(1, 65):
        expected = (int(legacy_thumb[k - 1], 16) / 15) ** 2
        assert abs(float(w2[k]) - expected) < 1e-9
    # Swap legacy slot 1 and 2 through drag; valid thumbnail bytes ride along.
    h.offline["C:/Lib/Legacy_I.wav"] = True
    wait_refresh(lambda: bool(ev("H.work:pageState('BASKET').offline[1]")), 12)
    assert "OFFLINE" in all_text(), all_text()
    # Offline slot keeps its path and thumbnail; restoring lets it swap.
    h.offline["C:/Lib/Legacy_I.wav"] = None
    refresh()
    drag(*slot_xy(1), *slot_xy(2), hold=2)
    refresh()
    assert basket_paths()[:3] == ["C:/Lib/Slot1_B.wav", "C:/Lib/Legacy_I.wav", "C:/Lib/Slot2_C.wav"]
    assert ext("C", "basket.1") == "C:/Lib/Slot1_B.wav"
    assert ext("C", "basket.wave.1") == legacy_thumb
    assert ext("C", "basket.2") == "C:/Lib/Legacy_I.wav"
    assert ext("C", "basket.wave.2") == ""
    # The first narrow slot should describe the sound, even without siblings.
    # Keep the take number and the exact filename for hover, playback and drag.
    lua('H.ext.D={["basket.1"]="C:/Lib/Snare_Cloud_02.wav"}')
    h.project = "D"
    step(dt=.3)
    sample_view()
    assert ev("H.work:projectBasket().labels[1]") == "Cloud 02"
    assert ev("H.work:projectBasket().slots[1].name") == "Snare_Cloud_02.wav"
    h.project = "A"
    step(dt=.3)
    sample_view()
    assert basket_paths() == saved_paths
    print("[persist]       six slots per project, save/reopen, switch restore, legacy path/thumbnail")

    h.exit()


with TemporaryDirectory() as tmp:
    entry = "last_draw = reaper.time_precise()\nloop()"
    script = Path(tmp) / build_panel.SCRIPT
    script.write_text(build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry),
                      encoding="utf-8")
    exercise(script)
    print("OK B01 basket: fixed 1-6 keys, input guard, drag swap/cancel, replace menu, "
          "offline safety, return to folder, shared IN MIX identity, persistence and legacy data")
