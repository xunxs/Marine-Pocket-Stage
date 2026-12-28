"""Smoke-test the default single-page dock using real drawn hit areas."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx
from deck_mock import MOCK

HOST = MOCK + r"""
H.prefs.sampleRoot="C:/Test/"
H.pfiles=10
H.volumes={["E:/Samples/"]={"Kick_Neon.wav","Vocal_Dream.wav","Hat_Chrome.wav"},
           ["F:/Splice/packs/"]={"Kick_Neon.wav","Snare_Rose.wav"}}
local files=reaper.EnumerateFiles
function reaper.EnumerateFiles(dir,i)
  if H.volumes[dir] then return H.volumes[dir][i+1] end
  return files(dir,i)
end
function reaper.GetUserFileName() return H.path~=nil,H.path end
function reaper.TrackFX_GetFXGUID(t,i) return "fx"..i end
local function noRouteWrite() error("a preview must never write routing") end
reaper.SetTrackSendInfo_Value=noRouteWrite
reaper.CreateTrackSend=noRouteWrite
reaper.RemoveTrackSend=noRouteWrite
local add=reaper.TrackFX_AddByName
function reaper.TrackFX_AddByName(t,...) H.addTarget=t.IP_TRACKNUMBER;return add(t,...) end
function reaper.AddMediaItemToTrack(t) H.itemCount=(H.itemCount or 0)+1;H.item={track=t.IP_TRACKNUMBER};return H.item end
function reaper.AddTakeToMediaItem(i) return i end
function reaper.SetMediaItemTake_Source(t,src) t.source=src;return true end
function reaper.SetMediaItemInfo_Value(t,k,v) t[k]=v end
function reaper.SetMediaItemTakeInfo_Value(t,k,v) t[k]=v end
function reaper.GetSetMediaItemTakeInfo_String(t,k,v) t[k]=v end
function reaper.UpdateItemInProject() end
function reaper.Undo_OnStateChangeEx2() H.undoCount=(H.undoCount or 0)+1 end
function reaper.UpdateArrange() end
function reaper.GetLastColorThemeFile() return H.theme or "MarinePocketStage_Night.ReaperThemeZip" end
function reaper.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  for j=1,n*ch do
    local f=j/n/ch
    buf[j]=.75*math.exp(-5*f)*(.8+.16*math.cos(74*f)+.25*math.sin(567*f))+0.17*math.exp(-20*math.abs(f-.33))
    buf[n*ch+j]=-buf[j]*.82
  end
  return n | 0x100000
end
"""

def exercise(root, size, out=None):
    script = root / build_panel.SCRIPT
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble()
    assert entry in code
    script.write_text(code.replace(entry, "_G.H.work,_G.H.fit=work,fit\n"+entry), encoding="utf8")
    (root / "Scripts/MarineVSTAGE").mkdir(exist_ok=True, parents=True)
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + HOST):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=size, auto_dock=False)
    h, work, fit = p.H, p.H.work, p.H.fit
    h.root = str(root)

    def step(x=-20, y=-20, cap=0, ch=0, dt=.065):
        p.set_state(mx=x, my=y, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def wait(done):
        for _ in range(50):
            step()
            if done():
                step()
                return
        raise AssertionError((work.msg, work.searchBusy, work.fileQuery, work.directory))

    def text_key(name, role=None, row=None):
        for a in work.rackText.values():
            if a[1] == name and (role is None or a[10] == role) and (row is None or abs(a[3]-row)<3):
                return a[2]+a[4]/2, a[3]+a[5]/2
        raise AssertionError((name,[a[1] for a in work.rackText.values()][:36]))

    def click(x,y,right=False):
        xy=fit.point(fit,x,y)
        step(*xy,2 if right else 1)
        step(*xy)
        step()

    def tap(name,role=None,row=None):
        click(*text_key(name,role,row))

    def snap(name):
        if out:
            out.mkdir(parents=True,exist_ok=True)
            im=p.snap()
            im.crop((0,int(fit.point(fit,0,260)[1]),im.width,im.height)).save(out/(name+".png"))

    step()
    step()
    assert work.singlePage and not work.activeRack and not h.fxReads
    assert not any(a[1] in ("WIDE","COMPACT") for a in work.rackText.values())
    snap("02-chain")
    tap("ADD FX >")
    assert work.catalogOpen and not h.adds
    # Name first, format nearest the action. Columns must also leave room
    # for the group menu when the wider layout adds a category.
    first = work.pageStates.FX_BROWSER.results[1]
    boxes = list(work.rackText.values())
    name = next(b for b in boxes if b[1] == first.display)
    maker = next(b for b in boxes if b[1] == first.maker and b[3] == name[3])
    fmt = next(b for b in boxes if b[1] == first.format and b[3] == name[3])
    menu = next(b for b in boxes if b[1] == "..." and b[3] >= name[3])
    assert name[2]+name[4] <= maker[2] and maker[2]+maker[4] <= fmt[2]
    assert fmt[2]+fmt[4] <= menu[2]
    snap("03-fx")
    x=work.rackWidth
    sidebar=min(370,max(276 if fit.rectW<926 else 250,int(x*.265)))
    step(*fit.point(fit,sidebar+150,340),1)
    step(*fit.point(fit,50,308),1)
    assert work.cargo and work.dropRow and work.dropRow.IP_TRACKNUMBER==1
    step(*fit.point(fit,50,308),1)
    assert work.dropRow.IP_TRACKNUMBER==1
    snap("03-drag")
    step(*fit.point(fit,50,308),1,27)
    step()
    assert not h.adds and not work.cargo
    tap("< CHAIN")
    h.tracks[1].fx=3
    work.rackNext=None
    step()
    tap("01","range")
    tap("02","range")
    assert len(work.pageStates.CHAIN.selected)==2 and not work.activeRack
    text_key("GROUP 2")
    snap("02c-selected")
    tap("02","range")
    assert len(work.pageStates.CHAIN.selected)==0
    # Moving the grip vertically by one row must never target another track.
    step(*fit.point(fit,20,348),1)
    step(*fit.point(fit,20,421),1)
    step(*fit.point(fit,20,421),1)
    assert work.cargo.kind=="MOVE FX" and work.cargo.fxAt and work.dropRow.IP_TRACKNUMBER==1
    step(*fit.point(fit,20,421),1,27)
    step()
    step(*fit.point(fit,460,348),1)
    step(*fit.point(fit,54,343),1)
    step(*fit.point(fit,54,343),1)
    assert work.cargo.kind=="COPY FX" and not work.cargo.fxAt and work.dropRow.IP_TRACKNUMBER==2
    snap("02d-copy")
    step(*fit.point(fit,54,343),1,27)
    step()
    tap("ROUTING","tab",263)
    assert work.pageStates.ROUTING_WIDE.open
    snap("04-routing")
    tap("SIDECHAIN")
    assert work.pageStates.ROUTING_WIDE.plan
    assert text_key("CONFIRM")[1]+15<260+fit.rackH
    text_key("READY / CONFIRM TO WRITE ONCE")
    snap("04-preview")
    tap("TRACKS","tab",263)
    assert work.finderOpen and not work.pageStates.ROUTING_WIDE.plan
    assert len(work.pageStates.TRACK_FINDER.rows)==24
    snap("08-finder")
    step(*fit.point(fit,sidebar+26,337),1)
    step(*fit.point(fit,sidebar+110,379),1)
    assert work.cargo and work.cargo.kind=="SEND" and work.dropRow.IP_TRACKNUMBER==2
    step(*fit.point(fit,sidebar+110,379),1,27)
    step()
    assert not work.cargo
    tap("SAMPLES","tab",263)
    wait(lambda: not work.scan)
    assert work.directory=="C:/Test/" and len(work.libraries)==1
    tap("LIBRARIES")
    assert work.libraryHome and len(work.fileRows)==1
    for path in ("E:/Samples", "F:/Splice/packs","G:/Archive"):
        h.path=path
        tap("+","switch")
    assert len(work.libraries)==4
    for path in ("e:\\samples\\", "E:/Samples/Perc", "E://Samples/Perc", "F:/Splice"):
        h.path=path
        tap("+","switch")
        assert len(work.libraries)==4 and "OVERLAPS" in work.msg
    h.text="Splice"
    h.choice=1
    click(fit.rackW-35,work.sampleTop+work.sampleH*2+9)
    assert work.libraries[3].name=="Splice"
    wait(lambda: not work.libraryProbe)
    assert work.libraries[4].offline
    snap("10-libraries")
    def search(q):
        click(fit.rackW-147,277)
        assert work.search
        for c in q:
            step(*fit.point(fit,fit.rackW-147,277),ch=ord(c))
        step(*fit.point(fit,fit.rackW-147,277),ch=13)
        wait(lambda: not work.searchBusy)
    search("neon")
    paths=["E:/Samples/Kick_Neon.wav","F:/Splice/packs/Kick_Neon.wav"]
    assert [row.path for row in work.fileRows.values()]==paths
    def pad_positions():
        names="KICK SNARE CLAP HATS PERC 808 BASS VOCAL FX FOLEY SYNTH OTHER".split()
        # The latched face sits one pixel lower inside its stationary slot.
        pads=[]
        for name in names:
            px,py=text_key(name,"tab")
            pads.append((px,py-int(work.fileCategory==name)))
        assert len(set(pads))==12
        for i,(px,py) in enumerate(pads):
            assert px==pads[i%4][0] and py==pads[(i//4)*4][1]
            assert px<work.sampleLeft and 260<py<260+fit.rackH
        return pads

    pads=pad_positions()
    tap("KICK","tab")
    wait(lambda: not work.searchBusy)
    assert work.fileCategory=="KICK" and len(work.fileRows)==2
    assert pad_positions()==pads and not h.listening
    # A successful start at zero is not an audio block. The mock cursor
    # stays put until the device resumes, independently of the UI clock.
    p.rt.execute("""
    H.running,H.stopped=0,{}
    function reaper.Audio_IsRunning() return H.running end
    local audition=reaper.MarineDeck_Audition
    function reaper.MarineDeck_Audition(path,gain,ms,auto)
      if ms==-2 then H.stopped[#H.stopped+1]=H.listening or false end
      return audition(path,gain,ms,auto)
    end
    """)
    starts=h.starts
    xy=fit.point(fit,work.sampleLeft+90,work.sampleTop+10)
    step(*xy,1)
    assert work.cargo and h.starts==starts
    step(*xy)
    assert h.starts==starts+1 and h.listening==work.playingFile==paths[0]
    step(*xy)
    assert all(a[1]!="WAIT" for a in work.rackText.values())
    step(*xy,dt=1.05)
    assert h.listening==paths[0] and work.samplePos==0 and work.syncPlaying.audioWait is not None
    text_key("WAIT")
    h.running=1
    step(*xy)
    assert work.samplePos==0 and work.syncPlaying.audioWait is not None
    h.cue=37
    step(*xy)
    assert work.samplePos==37 and not work.syncPlaying.audioWait and h.starts==starts+1
    assert all(a[1]!="WAIT" for a in work.rackText.values())
    assert pad_positions()==pads
    step(*fit.point(fit,work.sampleLeft+90,work.sampleTop+10))
    assert all(t in work.hover for t in ("PLAY","DRAG","RIGHT")), work.hover
    snap("11-results")
    # Same displayed name, different library. Leaving during the second
    # start must release that stream too, even if audio comes back later.
    h.running=0
    click(work.sampleLeft+90,work.sampleTop+work.sampleH+10)
    assert list(h.stopped.values())==paths[:1] and h.listening==work.playingFile==paths[1]
    tap("ROUTING","tab",263)
    h.running,h.cue=1,139
    step(dt=.25)
    assert not work.playingFile and not work.syncPlaying and not h.listening
    assert list(h.stopped.values())==paths and h.starts==starts+2
    tap("SAMPLES","tab",263)
    assert work.libraryHome and work.fileQuery=="neon" and len(work.fileRows)==2
    click(work.sampleLeft+90,work.sampleTop+10,True)
    wait(lambda: not work.scan)
    assert work.directory=="E:/Samples/"
    tap("BACK")
    assert work.libraryHome and work.fileCategory=="KICK" and len(work.fileRows)==2
    tap("X")
    assert len(work.fileRows)==4 and not work.fileDeep
    h.choice=2
    click(fit.rackW-35,work.sampleTop+work.sampleH+9)
    assert work.libraries[2].disabled
    step(*fit.point(fit,work.sampleLeft+95,work.sampleTop+work.sampleH+9))
    assert "DISABLED" in work.hover and "OPEN LIBRARY" not in work.hover
    step(*fit.point(fit,fit.rackW-35,work.sampleTop+work.sampleH+9))
    assert "ENABLE" in work.hover
    assert not {"<", ">", "0 / 0"}.intersection(b[1] for b in work.rackText.values())
    search("zznotfound")
    assert not len(work.fileRows)
    labels={b[1] for b in work.rackText.values()}
    assert not {"0 / 0", "Click a file to listen"}.intersection(labels)
    assert {"X", "No matches", "Use X to clear search and filters"} <= labels
    tap("X")
    search("neon")
    assert [row.path for row in work.fileRows.values()]==paths[1:]
    tap("X")
    p.rt.execute('H.volumes["G:/Archive/"]={"Kick_Neon.wav"}')
    search("neon")
    assert len(work.fileRows)==2 and not work.libraries[4].offline
    tap("X")
    h.choice=4
    click(fit.rackW-35,work.sampleTop+work.sampleH+9)
    assert len(work.libraries)==3
    work.libraries=None
    work.libraryHomeView(work)
    step()
    assert len(work.libraries)==3 and work.libraries[2].name=="Splice"
    click(work.sampleLeft+95,work.sampleTop+work.sampleH+8)
    wait(lambda: not work.scan)
    assert work.directory=="F:/Splice/packs/"
    click(work.sampleLeft+78,work.sampleTop+10)
    assert h.listening and h.listening.startswith("F:/")
    step(*fit.point(fit,work.sampleLeft+86,work.sampleTop+8),1)
    step(*fit.point(fit,49,308),1)
    assert work.dropRow and work.cargo and work.cargo.moved
    snap("12-drop")
    step(*fit.point(fit,49,308),1,27)
    step()
    assert not work.cargo and not work.dropRow
    assert h.writes==0 and h.adds==0 and not h.itemCount
    # Now release two real gestures against the isolated host. Neither
    # operation may depend on first selecting the intended destination.
    step(*fit.point(fit,work.sampleLeft+86,work.sampleTop+8),1)
    step(*fit.point(fit,49,335),1)
    step(*fit.point(fit,49,335))
    step()
    assert h.itemCount==1 and h.item.track==2 and h.item.source==paths[1] and h.undoCount==1
    assert not work.cargo and work.sampleWide and h.sel==1
    tap("FX RACK","tab",263)
    tap("ADD FX >")
    step(*fit.point(fit,sidebar+150,340),1)
    step(*fit.point(fit,50,371),1)
    step(*fit.point(fit,50,371))
    step()
    assert h.adds==1 and h.addTarget==3 and h.sel==1 and not work.cargo
    assert h.undoCount==2 and work.catalogOpen
    work.sampleIndexClose(work)
    print("OK single page, read-only nav, group selection, previews, drop targets, undo, Esc, libraries, offline, filters, BACK",size)

if __name__=="__main__":
    for size in [(812,640),(1280,791),(1920,920)]:
        with TemporaryDirectory() as tmp:
            exercise(Path(tmp),size)
