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


def check_splitter(p, step, tap, shot):
    h, work, fit = p.H, p.H.work, p.H.fit
    p.rt.execute("""
        local save=reaper.SetExtState
        H.saves=0
        function reaper.SetExtState(ns,key,v,persist)
          if key:match("^samplePane") then
            assert(persist and ns=="MarinePocketStage4")
            H.saves=H.saves+1
          end
          save(ns,key,v,persist)
        end
        function gfx.setcursor(id) H.cursor=id end
    """)

    def grip():
        vp=fit.parts[len(fit.parts)]
        if work.sampleStack:
            return fit.point(fit,vp[3]//2,260+vp[4]-work.sampleStack-3)
        return fit.point(fit,work.sampleLeft-3,260+(vp[4]-8)//2)

    def drag(dx,dy,cancel=False):
        x,y=grip()
        saves=h.saves
        step(x,y,1)
        assert work.sampleSplit and not work.cargo
        assert h.cursor==(32645 if work.sampleStack else 32644)
        step(x+dx,y+dy,1)
        assert h.saves==saves
        if cancel:
            step(x+dx,y+dy,1,27)
        step(x+dx,y+dy)
        step()
        assert not work.sampleSplit and not work.cargo

    def reset():
        x,y=grip()
        step(x,y,2)
        step(x,y)

    def check_header():
        search=next(a for a in work.rackText.values() if a[1]=="Find samples...")
        assert search[4]>120
        more=next(a for a in work.rackText.values() if a[1]=="...")
        keep=next(a for a in work.rackText.values() if a[1]=="+ KEEP")
        assert more[3]!=keep[3] or more[2]+more[4]<keep[2]

    before=work.sampleLeft
    starts,sample=h.starts,work.sample.path
    drag(0,0)
    assert h.saves==0 and work.sampleLeft==before
    drag(-60,0,True)
    assert h.saves==0 and work.sampleLeft==before and fit.focused
    drag(190,0)
    wide=work.sampleLeft
    assert wide>before and h.saves==1 and int(h.prefs.samplePaneWidth)==wide
    check_header()
    shot("split-wide")
    p.resize(812,510)
    step()
    assert fit.rackW-work.sampleLeft-10>=550 and work.sampleWrap
    assert work.sampleTop==356 and work.sampleLeft<wide
    check_header()
    shot("split-medium")
    p.resize(380,800)
    step()
    initial=work.sampleStack
    assert initial and work.sampleLeft==10 and work.waveY>work.sampleTop
    check_header()
    shot("split-side")
    drag(0,-112)
    side=work.sampleStack
    assert side>initial and h.saves==2 and int(h.prefs.samplePaneHeight)==side
    assert h.starts==starts and work.sample.path==sample and not h.itemCount
    assert work.waveY>work.sampleTop+work.sampleH*work.sampleRows
    shot("split-tall")
    # Drag past the limit, then cancel without changing either saved size.
    drag(0,-900,True)
    assert work.sampleStack==side and h.saves==2
    # Both pages and temporary overlays must get the correct coordinate map.
    step(key=ord("/"))
    assert work.pageStates.GLOBAL_SEARCH.open and not work.sampleStack
    # Search uses its own portrait map, not the previous sampler splitter.
    viewport=fit.parts[len(fit.parts)]
    assert viewport[3]==work.pageStates.GLOBAL_SEARCH.view.width==410
    assert viewport[7]==380 and viewport[4]==work.pageStates.GLOBAL_SEARCH.view.height
    step(key=27)
    step(key=27)
    step()
    assert work.sampleStack==side
    tap("TRACKS")
    viewport=fit.parts[len(fit.parts)]
    assert work.finderOpen and viewport[3]==440 and viewport[7]==380
    assert not work.sampleStack and not work.sampleSplit
    tap("SAMPLES")
    assert work.sampleStack==side
    tap("Find samples...")
    assert work.search
    step(key=27)
    assert not work.search
    tap("Kick0001.wav")
    vp=fit.parts[len(fit.parts)]
    x,y=fit.point(fit,vp[3]//2,work.waveY+work.waveHeight//2)
    step(x,y,1)
    step(x,y)
    assert abs(h.cue-250)<5
    tap("BASKET 0")
    tap("...")
    assert work.pageStates.BASKET.open and work.sampleTools
    assert work.sampleTop+work.sampleH*work.sampleRows<work.waveY
    shot("split-tools")
    tap("...")
    tap("BASKET 0")
    # The grip cannot intercept a file being dragged onto the track list.
    step(*fit.point(fit,work.sampleLeft+100,work.sampleTop+work.sampleH*2+8),1)
    step(*grip(),1)
    assert work.cargo and not work.sampleSplit
    target=fit.point(fit,55,260+vp[4]-side+12)
    step(*target,1)
    assert work.dropRow and work.dropRow.IP_TRACKNUMBER==1
    step(*target,1,27)
    step()
    assert not work.cargo and not h.itemCount
    reset()
    assert work.sampleStack==initial and not h.prefs.samplePaneHeight
    p.resize(1580,790)
    step()
    assert work.sampleLeft==wide and not work.sampleStack
    reset()
    assert work.sampleLeft==before and not h.prefs.samplePaneWidth
    assert not h.writes and not h.itemCount
    tap("Kick0002.wav")
    assert work.playingFile and fit.focused
    print("OK: Samples splitter, side dock, persistence, reset, cancel, waveform and drop targets")


def check_dock(p, step, click, shot):
    h, work, fit = p.H, p.H.work, p.H.fit
    # Exercise actual hit regions, including a fresh 59 px REAPER side dock.
    p.rt.execute("""
        function reaper.DockGetPosition(i) return i==2 and 1 or 0 end
        function reaper.my_getViewport() return -1600,0,0,900 end
        function reaper.GetMousePosition() return -1500,300 end
        function gfx.showmenu(s) H.menu=s;return H.choice end
    """)
    p.auto_dock,p.force_dock,p.dockstate=True,False,513
    p.dock_size=(59,830)
    selected=work.sample.path
    p.resize(*p.dock_size)
    step()
    assert fit.rackH==0 and not work.playingFile
    shot("side-rail")
    click(25,414)
    assert p.dockstate==0 and fit.returnDock==513 and work.sampleStack
    assert p.win_w==560 and p.win_h==804 and fit.floatBox[3]==-1584
    assert work.sample.path==selected
    shot("side-window")

    def key(menu=False):
        x,y=fit.point(fit,fit.bw//2-(60 if menu else 84),12)
        assert 0<x<p.win_w and 0<y<32
        return x,y

    click(*key())
    assert p.dockstate==513 and fit.returnDock is None
    p.resize(580,1050)
    step()
    assert work.sampleStack and work.fileOpen
    click(*fit.point(fit,fit.bw//2,12))
    assert not fit.focused and work.sampleStack
    shot("side-attached")
    h.choice=0
    click(*key(True))
    assert "停靠到底部" in h.menu and "停靠到右侧" not in h.menu
    assert p.dockstate==513 and not fit.returnDock
    h.choice=4
    # On Windows the dock ID can change one paint before the client resizes.
    p.dock_size=(580,1050)
    x,y=key(True)
    step(x,y,1)
    step(x,y)
    assert not fit.focused
    p.resize(1352,348)
    step()
    step()
    assert fit.focused and fit.rackH>=105
    assert p.dockstate&1 and p.dockstate!=513 and not work.sampleStack
    assert work.fileOpen and work.sample.path==selected
    for width in (926,994,1000,1580):
        p.resize(width,790)
        step()
        b=work.globalEntryBox
        assert b.x+b.w<=fit.bw//2-101
    # Measured REAPER 7.86 client sizes, mixer next to the deck at startup.
    p.rt.execute("""
        function reaper.DockGetPosition(i) return i==14 and 1 or i==15 and 4 or 0 end
    """)
    for bottom,left in (((956,360),(515,986)),((1276,360),(493,1368))):
        p.dockstate=513
        p.resize(*bottom)
        step()
        p.dock_size=left
        click(*key(True))
        assert h.menu.endswith("|停靠到左侧") and p.dockstate==1+(14<<8)
        assert work.sampleStack and fit.sideTabs and work.sample.path==selected
        p.dock_size=bottom
        click(*key(True))
        assert h.menu.endswith("|停靠到底部") and p.dockstate==513
        assert work.fileOpen and work.sample.path==selected

    # Legacy profiles have no left slot. Cancel, busy slot, a closed tab and
    # a saved custom splitter must not be mistaken for a fresh install.
    cfg=Path(h.root)/"dock-test.ini"
    cfg.write_text("[REAPER]\n",encoding="utf8")
    h.ini=str(cfg)
    p.rt.execute("""
        H.oldMB,H.oldGet,H.oldSet=reaper.MB,reaper.GetExtState,reaper.SetExtState
        function reaper.DockGetPosition(i) return i==15 and 4 or 0 end
        function reaper.MB(msg,title,kind) H.dialog=kind;return H.answer end
        function reaper.get_ini_file() return H.ini end
        H.settings={}
        function reaper.get_config_var_string(k) return H.settings[k]~=nil,H.settings[k] end
        function reaper.set_config_var_string(k,v,persist)
          assert(persist==3 and not H.settings[k])
          H.settings[k]=v;return 3
        end
        function reaper.SetExtState(ns,k,v,persist)
          if k=="openLeftOnce" then assert(persist);H.once=v else H.oldSet(ns,k,v,persist) end
        end
        function reaper.GetExtState(ns,k)
          if k=="openLeftOnce" then return H.once or "" end
          return H.oldGet(ns,k)
        end
    """)
    h.answer=7
    click(*key(True))
    assert h.menu.endswith("|停靠到左侧…") and h.dialog==4 and p.dockstate==513
    assert not h.once and not list(h.settings.items())
    h.answer=6
    h.settings.dockersel14="explorer"
    click(*key(True))
    assert h.dialog==0 and not h.once and not h.settings.dockermode14
    h.settings.dockersel14=None
    cfg.write_text("[REAPERdockpref]\nexplorer=0.6 14\n",encoding="utf8")
    click(*key(True))
    assert h.dialog==0 and not h.once and not h.settings.dockermode14
    cfg.write_text("[REAPERdockpref]\nexplorer=0.6 0\n",encoding="utf8")
    h.settings.dockheight_l="606"
    click(*key(True))
    assert h.dialog==4 and h.once=="1" and p.dockstate==0 and fit.returnDock==513
    assert dict(h.settings.items())=={"dockermode14":"1","dockheight_l":"606"}
    click(*key(True))
    assert "下次启动时停靠到左侧" in h.menu and p.dockstate==0
    p.dock_size=(1580,790)
    click(*key())
    assert p.dockstate==513 and work.sample.path==selected
    p.rt.execute("""
        reaper.MB,reaper.GetExtState,reaper.SetExtState=H.oldMB,H.oldGet,H.oldSet
        reaper.get_config_var_string,reaper.set_config_var_string,reaper.get_ini_file=nil,nil,nil
    """)
    print("OK: 1080p/1440p left dock, return, legacy setup and protected preferences")
    p.dock_size=(1580,790)
    p.dockstate,p.force_dock,p.auto_dock=1,True,False
    assert not h.writes and not h.itemCount
    print("OK: 59px rail, portrait, original dock, menu cancel, move, selection and title spacing")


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
    # Minimum mixer row with either an even split or mixer-first sizing.
    # Exercise the normal deck, the wrapped tempo controls and the rack edge.
    for width,height in ((1913,390),(1389,390),(1276,390),(956,360),(1913,499)):
        p.resize(width,height)
        step()
        top=fit.parts[1]
        assert fit.rackH==0 and (top[5],top[6],top[7])==(0,0,width)
        assert abs(max(a[6]+a[8] for a in fit.parts.values())-height)<=1
        for x,y in ((fit.bw//2,12),(280,140),(600+fit.middle,135),(300,230)):
            a,b=fit.point(fit,x,y)
            p.set_state(mx=a,my=b)
            u,v=fit.mouse(fit)
            assert abs(x-u)<1.1 and abs(y-v)<1.1,(width,height,x,y,u,v)
    for width,height in ((956,390),(1913,502)):
        p.resize(width,height)
        step()
        top,rack=fit.parts[1],fit.parts[2]
        assert fit.rackH>=105 and top[6]==0 and top[8]==rack[6]
        assert rack[6]+rack[8]==height
    p.resize(1580,790)
    step()
    shot("chain")
    # The four side-dock page keys occupy one physical row independent
    # of the logical width used by the page, including a trackless chain.
    p.resize(576,2015)
    h.sel=None
    step()
    shot("portrait-empty")
    assert pos("SELECT TRACK") and fit.sideTabs
    h.sel=1
    step()
    def check_tabs():
        labels=("TRACKS","FX RACK","ROUTING","SAMPLES")
        centers=[pos(k) for k in labels]
        assert len({y for _,y in centers})==1
        assert centers[-1][0]-centers[0][0]>p.win_w*.68
        assert all(a[5]>=38 for a in work.rackText.values() if a[1] in labels and a[10]=="tab")
        return centers

    # On a 1366 x 768 desktop, opening the portrait window before or after
    # Samples must produce the same layout. The dock has its own fold state.
    p.rt.execute("""
        function reaper.DockGetPosition(i) return i==2 and 1 or 0 end
        function reaper.my_getViewport() return 0,0,1366,728 end
        function reaper.GetMousePosition() return 125,300 end
    """)
    p.auto_dock,p.force_dock,p.dockstate=True,False,513
    p.dock_size=(1580,790)
    p.resize(*p.dock_size)
    step()

    def portrait():
        click(*fit.point(fit,fit.bw//2-84,12))

    def wing():
        click(*fit.point(fit,fit.bw//2,12))

    portrait()
    assert (p.win_w,p.win_h)==(560,632) and fit.focused
    keys=check_tabs()
    for name in ("TRACKS","ROUTING","FX RACK","SAMPLES"):
        tap(name)
        assert fit.focused and check_tabs()==keys
    assert work.sampleStack
    shot("short-samples")
    portrait()
    assert not fit.focused and not fit.sideTabs and work.fileOpen
    portrait()
    assert fit.focused and work.sampleStack and check_tabs()==keys
    wing()
    tap("FX RACK")
    p.resize(560,635)
    step()
    assert not fit.focused
    portrait()
    assert not fit.focused
    wing()
    portrait()
    esc()
    assert not fit.focused
    portrait()
    assert fit.focused
    wing()
    for height,focused in ((804,False),(632,True),(510,True),(480,True),(1050,False)):
        p.resize(560,height)
        step()
        assert bool(fit.focused)==focused
        tap("SAMPLES")
        assert work.sampleStack and fit.sideTabs
        tap("FX RACK")
    p.dockstate,p.force_dock,p.auto_dock=1,True,False
    print("OK: four portrait pages, both opening orders, manual override, resize and dock restore")

    for width,height in ((576,2015),(380,830),(580,1050)):
        p.resize(width,height)
        step()
        centers=check_tabs()
        assert pos("ADD FX >")[1]==pos("+ NEW RACK")[1]<pos("RACK PRESETS")[1]
        assert pos("RACK PRESETS")[1]<pos("01")[1]
        assert pos("01")[0]<pos("ON")[0]<pos("ReaEQ")[0]
        if width==580: shot("portrait-chain")
        tap("ADD FX >")
        assert work.catalogOpen and check_tabs()==centers
        side_back=pos("< CHAIN")
        if width==580: shot("portrait-library")
        tap("< CHAIN")
        assert not work.catalogOpen
        for name in ("TRACKS","ROUTING","SAMPLES","FX RACK"):
            tap(name)
            assert check_tabs()==centers
            if width==580 and name!="FX RACK": shot("portrait-"+name.lower())
            if name=="SAMPLES":
                assert work.sampleStack and pos("Find samples...")[1]>centers[-1][1]
        assert not h.writes and not h.adds and not h.undos
    p.resize(1580,790)
    step()
    assert not fit.sideTabs
    tap("ADD FX >")
    back=pos("< CHAIN")
    shot("library")
    esc()
    assert not work.catalogOpen and not h.undos
    tap("+ NEW RACK")
    assert work.activeRack and h.undos==1,work.msg
    assert pos("< CHAIN")==back
    shot("rack")
    p.resize(580,1050)
    step()
    assert pos("< CHAIN")==side_back and check_tabs()==centers
    shot("portrait-rack")
    for width, height in ((380,720), (580,1050)):
        p.resize(width,height)
        step()
        assert pos("+ FX")[1] < pos("INSPECT")[1]
        tap("MAP")
        assert work.activeRack.mode=="map" and pos("TRACE")[1]<pos("OUTLINE")[1]
        tap("MACRO")
        assert work.activeRack.mode=="macro" and pos("TARGETS")[1]<pos("MACRO BANK")[1]
        tap("MIX")
        assert work.activeRack.mode=="mix" and h.undos==1
        origin=pos("< CHAIN")
        tap("+ FX")
        assert work.activeRack.pick and pos("< RACK")==origin
        esc()
        tap("< RACK")
        assert not work.activeRack.pick and h.undos==1

    # Select a late insert, then shrink a tall mixer to three visible rows.
    # A visible neighbour must not jump to the middle on every click.
    p.rt.execute("""
    H.nodes[10].container_count="7"
    for i=2,7 do
      H.nodes[10]["container_item."..(i-1)]=tostring(10+i)
      H.nodes[10+i]={renamed_name="Insert "..i}
    end
    H.version=H.version+1
    """)
    step()
    tap("6")
    p.resize(380,720)
    step()
    assert work.activeRack.sel=="fx16" and pos("06")
    offset=work.activeRack.scroll.mix
    tap("5")
    assert work.activeRack.sel=="fx15" and work.activeRack.scroll.mix==offset
    tap("MAP")
    # The portrait map puts the range and lane on either side of the strip.
    def map_range(span):
        x,y=pos(span)
        assert any(a[1]=="Main" and fit.point(fit,a[2]+a[4]/2,a[3]+a[5]/2)[1]==y
                   and fit.point(fit,a[2],a[3])[0]>x for a in work.rackText.values())
    map_range("4-5 of 7")
    tap("3")
    map_range("3-4 of 7")
    assert sum(a[1]=="Insert 3" for a in work.rackText.values())==2
    tap("1")
    tap("MIX")
    assert pos("01") and pos("Cockos  /  VST") and h.undos==1
    h.nodes[10].container_count="1"
    h.version+=1
    p.resize(1580,790)
    step()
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
    check_dock(p,step,click,shot)
    tap("Kick0001.wav")
    check_splitter(p,step,tap,shot)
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
    # A single long multibyte filename must wrap at codepoint boundaries.
    label="试奏音色"*30+".wav"
    work.notice(work,label)
    for _ in range(7):
        step(*find)
    detail=work.hintDetail
    assert detail and detail.s==label and len(detail.lines)>1
    assert "".join(detail.lines.values())==label and detail.w<fit.ww
    work.msg=None
    step()
    assert not work.hintDetail
    tap("FX RACK")
    assert work.activeRack.root=="fx3" and fit.focused
    step(*pos("LISTEN"))
    assert "PARALLEL" in work.hover and not work.activeRack.monitor
    step(*pos("WET"))
    assert "DRAG" in work.hover and "RIGHT" in work.hover
    tap("MAP")
    step(*pos("ReaEQ"))
    assert "DOUBLE" in work.hover and "RIGHT" in work.hover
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
    pos("RACK")
    tap("FX Rack")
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
    pos("RACK")
    tap("FX Rack")
    assert work.activeRack
    work.pin(work,work.target(work))
    h.sel=2
    step()
    assert work.activeRack and work.lock
    work.pin(work,None)
    step()
    step()
    assert not work.activeRack and not work.parkedRack and not work.lock
    h.sel=1
    step()
    tap("FX Rack")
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
