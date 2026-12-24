"""Exercise the assembled deck via its drawn controls without a live project."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_single import HOST, build_panel, gfx


RACK = r"""
H.tracks[1].fx=3
H.tracks[1].name="Mix Bus"
function reaper.PreventUIRefresh() end
function reaper.Undo_BeginBlock2() end
function reaper.Undo_EndBlock2() H.undos=(H.undos or 0)+1 end
function reaper.TrackFX_GetNamedConfigParm(t,i,k)
  local node=H.nodes and H.nodes[i]
  if node and node[k] then return true,node[k] end
  return false,""
end
function reaper.TrackFX_GetParamFromIdent() return 0 end
function reaper.TrackFX_GetParamNormalized() return 1 end
function reaper.TrackFX_GetNumParams() return 1 end
function reaper.TrackFX_GetParamIdent() return true,":wet" end
function reaper.TrackFX_GetParamName() return true,"Wet" end
function reaper.TrackFX_GetFormattedParamValue() return true,"100%" end
function reaper.TrackFX_GetFXName(t,i)
  if i==11 then return true,"VST: ReaEQ (Cockos)" end
  return true,({"VST: ReaEQ (Cockos)","VST: ReaComp (Cockos)","VST: ReaLimit (Cockos)"})[i+1] or "MPS Rack - FX Rack"
end
"""


def exercise(root, preview=None):
    script = root / build_panel.SCRIPT
    code = build_panel.assemble()
    entry = "last_draw = reaper.time_precise()\nloop()"
    # Substitute only container creation. Verification, R.open, readback,
    # undo boundaries, navigation and all hit tests run in the panel.
    fixture = r"""
local H=_G.H
H.work,H.fit=work,fit
local paint=px
px=function(text,...)
  if text=="REC" and fit.focused then H.recShown=true end
  return paint(text,...)
end
local drawstr=gfx.drawstr
gfx.drawstr=function(text,...)
  if work.hintDetail and text==work.hintDetail.s then H.detail=text end
  return drawstr(text,...)
end
function work.fxRack.group(s,pid,ids)
  assert(pid=="" and #ids==0 and not H.nodes)
  work.fxRack.beginWrite(s)
  H.nodes={
    [3]={renamed_name="MPS Rack - FX Rack",container_count="1",["container_item.0"]="10"},
    [10]={renamed_name="MPS Chain - Main",container_count="1",["container_item.0"]="11"},
    [11]={renamed_name="ReaEQ"}
  }
  s.tr.fx=4;H.version=H.version+1
  return "fx3"
end
"""
    assert entry in code
    script.write_text(code.replace(entry, fixture+entry), encoding="utf8")
    with patch.object(gfx,"MOCK_LUA",gfx.MOCK_LUA+HOST+RACK):
        p=gfx.PanelPreview(str(script),scale=1,dock_size=(1580,790),auto_dock=False)
    h,work,fit=p.H,p.H.work,p.H.fit
    h.root=str(root)

    def step(x=-5,y=-5,cap=0,key=0):
        p.set_state(mx=x,my=y,cap=cap,ch=key)
        p.step(.09)
        assert not h.err,h.err

    def shot(name):
        if preview:
            step()
            p.snap(str(preview/(name+".png")))

    def pos(name):
        for a in work.rackText.values():
            if a[1]==name:
                return fit.point(fit,a[2]+a[4]/2,a[3]+a[5]/2)
        raise AssertionError((name,[a[1] for a in work.rackText.values()][:28],work.msg))

    def click(x,y):
        step(x,y,1)
        step(x,y)
        step()

    def tap(name):
        click(*pos(name))

    def esc():
        step(key=27)
        step()

    step()
    step()
    shot("chain")
    tap("ADD FX >")
    back=pos("< CHAIN")
    shot("library")
    esc()
    assert not work.catalogOpen and not h.undos
    tap("+ NEW RACK")
    assert work.activeRack and h.undos==1,work.msg
    assert pos("< CHAIN")==back
    shot("rack")
    tap("+ FX")
    assert pos("< RACK")==back and work.activeRack.pick
    shot("pick")
    esc()
    assert work.activeRack.pick and not work.search
    tap("< RACK")
    assert not work.activeRack.pick
    tap("PARAMS")
    assert work.activeRack.pick.params and pos("< RACK")==back
    tap("< RACK")
    tap("SAMPLES")
    assert work.fileOpen and not work.activeRack
    latch=fit.point(fit,fit.bw//2,12)
    click(*latch)
    assert fit.focused and fit.point(fit,fit.bw//2,12)==latch
    tap("Kick0001.wav")
    assert work.playingFile
    shot("samples")
    up,down=30064,1685026670
    wave=fit.point(fit,76,work.waveY+16)
    header=fit.point(fit,50,12)
    row=fit.point(fit,work.sampleLeft+120,work.sampleTop+work.sampleH*2+10)
    for _ in range(3):
        step(*row)
    assert "DRAG" in work.hover and not work.hintDetail
    if preview:
        p.snap(str(preview/"hint.png"))
    click(*latch)
    assert not fit.focused and work.fileOpen
    for _ in range(3):
        step(*fit.point(fit,work.sampleLeft+120,work.sampleTop+work.sampleH*2+10))
    assert "INSERT" in work.hover and not work.hintDetail
    step(*fit.point(fit,80,60),key=down)
    assert h.sel==1 and h.listening.endswith("Kick0002.wav")
    step(*fit.point(fit,80,60),key=up)
    assert h.sel==1 and h.listening.endswith("Kick0001.wav")
    click(*latch)
    assert fit.focused
    step(*wave,key=down)
    assert h.sel==1 and h.listening.endswith("Kick0002.wav")
    step(*header,key=up)
    assert h.sel==1 and h.listening.endswith("Kick0001.wav")
    starts=h.starts
    step(*wave,key=up)  # folders above first file
    step(*row,cap=1)
    assert work.cargo
    step(row[0]+32,row[1],cap=1,key=down)
    esc()
    assert not work.cargo and h.starts==starts and h.sel==1
    for k in "rRmMsS":
        step(*wave,key=ord(k))
    assert not len(h.clicks) and not h.writes and "DECK" in work.msg
    # Search owns its text, even while the folded deck guards shortcuts.
    step(key=ord("/"))
    for k in "rms":
        step(key=ord(k))
    assert work.search.text=="rms"
    step(key=down)
    assert h.starts==starts and h.sel==1
    esc()
    esc()
    assert not work.pageStates.GLOBAL_SEARCH.open and not work.search
    assert not work.playingFile
    tap("Kick0001.wav")
    # The sample list grows with the window. A full-height dock must not
    # stretch the waveform vertically or change the clicked time fraction.
    for width,height in ((1908,1214),(1908,900),(750,820),(812,260),(1580,790)):
        p.resize(width,height)
        step()
        left,span=17,work.sampleLeft-30
        top,wh=work.waveY,work.waveHeight
        x0,y0=fit.point(fit,left,top)
        x1,y1=fit.point(fit,left+span,top+wh)
        assert 0 < y1-y0 <= (x1-x0)*.57+1, (width,height,x1-x0,y1-y0)
        assert work.syncY>top+wh
        if height==1214:
            tall=wh
            shot("samples-tall")
        if height==900:
            assert wh==tall
        for fraction in (.25,.75):
            click(*fit.point(fit,left+span*fraction,top+wh//2))
            assert abs(h.cue-500*fraction)<5, (width,height,h.cue)
    esc()
    assert fit.focused and not work.playingFile
    click(*fit.point(fit,22,13))
    click(*fit.point(fit,57,13))
    assert (h.clicks[1],h.clicks[2])==(1007,1016)
    step(key=32)
    assert h.clicks[3]==1007
    # Live recording (also paused) stays visible beside long hover help.
    find=fit.point(fit,work.globalEntryBox.x+22,13)
    h.ps=5
    step(*find)
    assert h.recShown
    h.ps,h.recShown=6,False
    step(*find)
    assert h.recShown and not h.detail
    for _ in range(6):
        step(*find)
    assert h.detail and "TRACKS / FX / SAMPLES" in h.detail
    if preview:
        p.snap(str(preview/"record.png"))
    h.ps,h.recShown,h.detail=0,False,None
    step(*wave)
    step(*wave)
    assert not h.recShown and not h.detail
    tap("FX RACK")
    assert work.activeRack.root=="fx3" and fit.focused
    tap("MAP")
    shot("map")
    click(*fit.point(fit,work.globalEntryBox.x+30,12))
    assert work.parkedRack and work.pageStates.GLOBAL_SEARCH.open
    if work.search:
        esc()
    esc()
    assert work.activeRack.mode=="map" and fit.focused
    tap("< CHAIN")
    assert not work.activeRack and work.pageStates.CHAIN.highlight=="fx3"
    assert not len(work.pageStates.CHAIN.selected)
    shot("return")
    tap("ADD FX >")
    esc()
    assert fit.focused and not work.catalogOpen
    esc()
    assert not fit.focused and h.prefs.deckHidden!="1"
    p.resize(926,425)
    step()
    tap(">")
    tap("[RACK] FX Rack")
    assert fit.navPart and work.activeRack
    short=pos("< CHAIN")
    shot("short")
    p.rt.globals().gfx.mouse_wheel=-120
    step(*fit.point(fit,410,320))
    step()
    assert work.activeRack.viewY==48 and pos("< CHAIN")==short
    click(*fit.point(fit,fit.rackW-6,410))
    assert work.activeRack.viewY>0 and pos("< CHAIN")==short
    shot("scroll")
    tap("< CHAIN")
    p.resize(812,260)
    step()
    assert not fit.rackH
    click(*fit.point(fit,fit.bw//2,12))
    assert fit.focused and fit.rackH>=105
    tap("SAMPLES")
    h.theme="MarinePocketStage.ReaperThemeZip"
    for _ in range(6):
        step()
    shot("small-day")
    click(*fit.point(fit,fit.rackW-127,277))
    for k in "rms":
        step(key=ord(k))
    assert work.search.text=="rms" and not h.writes and len(h.clicks)==3
    esc()
    assert not len(work.fileRows)
    step(key=down)
    assert h.sel==1 and not work.playingFile
    click(*fit.point(fit,fit.bw//2,12))
    assert not fit.focused and not fit.rackH
    step(key=down)
    assert h.sel==2
    step(key=up)
    assert h.sel==1
    # A regular undocked window has its own 660x462 design. The latch
    # should open and restore the deck from the same physical position.
    p.dockstate,p.force_dock=0,False
    p.resize(660,462)
    step()
    click(330,12)
    assert fit.focused and fit.rackH>=300
    tap("FX RACK")
    tap("[RACK] FX Rack")
    assert work.activeRack
    tap("SAMPLES")
    assert work.parkedRack
    h.sel=2
    step()
    tap("FX RACK")
    assert not work.activeRack and not work.parkedRack
    shot("float-chain")
    click(330,12)
    assert not fit.focused and not fit.dock and not fit.rackH
    assert h.undos==1 and not h.adds and not h.writes
    p.dockstate,p.force_dock=1,True
    p.resize(926,260)
    step()
    for k in "Rms":
        step(key=ord(k))
    assert h.clicks[4]==1013 and h.writes==2
    assert h.tracks[h.sel].B_MUTE==1 and h.tracks[h.sel].I_SOLO==2
    work.sampleIndexClose(work)
    print("OK: FX parents, Esc, focus, tabs, transport, resize, one Rack undo, recording, keyboard guards, audition and hover hints")


if __name__=="__main__":
    with TemporaryDirectory() as tmp:
        exercise(Path(tmp))
