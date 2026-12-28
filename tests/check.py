"""Exercise actual gfx hit maps, persistent state and safe fallbacks without live commands."""
import sys,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from build_panel import build, DST, SCRIPT
import gfx_preview as gfx
build()
gfx.MOCK_LUA+=r'''
local r=reaper
H.global={} H.project="A" H.version=0 H.ext={A={},B={}} H.sel=1 H.exists=true H.a=0 H.b=0 H.repeatOn=0
H.tr={{ID="a",name="KICK",I_FXEN=1,D_VOL=1},{ID="b",name="VOCALS",I_FXEN=1,D_VOL=1}}
function r.GetSelectedTrack() return H.tr[H.sel] end
function r.GetTrack(p,i) return H.tr[i+1] end
function r.GetTrackGUID(t) return t.ID end
function r.ValidatePtr2(p,t) return t.ID~="a" or H.exists end
function r.GetSetMediaTrackInfo_String(t) return true,t.name end
function r.SetOnlyTrackSelected(t) H.sel=t==H.tr[1] and 1 or 2 end
function r.CountTracks() return 2 end
function r.GetMediaTrackInfo_Value(t,k) return t[k] or 0 end
function r.SetMediaTrackInfo_Value(t,k,v) H.writes=(H.writes or 0)+1;t[k]=v end
function r.GetExtState(s,k) if k=="rackLayout" then return "columns" end;return H.global[k] or "" end
function r.SetExtState(s,k,v) H.global[k]=v end
function r.DeleteExtState(s,k) H.global[k]=nil end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.SetProjExtState(p,s,k,v) H.ext[H.project][k]=(v~="" and v or nil);H.version=H.version+1 end
function r.GetProjExtState(p,s,k) return 1,H.ext[H.project][k] or "" end
function r.EnumProjExtState(p,s,i) for k,v in pairs(H.ext[H.project]) do if i==0 then return true,k,v end;i=i-1 end;return false end
function r.GetSet_LoopTimeRange2(p,set,loop,a,b) assert(loop); if set then H.a=a;H.b=b end;return H.a,H.b end
function r.GetSetRepeatEx(p,v) if v>=0 then H.repeatOn=v end;return H.repeatOn end
function r.TimeMap2_timeToBeats(p,t) local i=t<4 and math.floor(t/2) or 2+math.floor((t-4)/3);return 0,i,4,0,4 end
function r.TimeMap_GetMeasureInfo(p,i) return i<2 and i*2 or 4+3*(i-2) end
function r.GetCursorPosition() return H.pos end
function r.SetEditCurPos(t) H.jump=t;H.pos=t;H.version=H.version+1 end
function r.SetCurrentBPM(p,v) H.setTempo=v end
function r.SetTempoTimeSigMarker(_,i,t,m,b,v,n,d,linear) H.num=n;H.den=d;H.meterAt=t;return true end
function r.TimeMap2_beatsToTime(p,beat,bar) return r.TimeMap_GetMeasureInfo(p,bar)+beat*.5 end
function r.Undo_OnStateChangeEx2() H.undos=(H.undos or 0)+1 end
function r.CountSelectedMediaItems() return 2 end
function r.GetSelectedMediaItem(p,i) return i end
function r.GetMediaItemInfo_Value(i,k) if k=="D_POSITION" then return i==0 and 5 or 1 end;return 1.5 end
function r.EnumProjectMarkers3(p,i)
 if i==0 then return 1,true,0,12,"INTRO",1,0 end
 if i==1 then return 1,true,12,20,"DROP",2,0 end
 local m=H.markers[H.project][i-1]
 if m then return 1,false,m.t,0,m.name,i,0 end
 return 0
end
function r.GetUserInputs() return true,H.text or "BIND" end
H.markers={A={},B={}}
function r.MB() return 6 end
function r.AddProjectMarker2(p,is,t,b,name)
 local list=H.markers[H.project];list[#list+1]={t=t,name=name};H.version=H.version+1;return #list
end
function r.SetProjectMarkerByIndex2(p,i,is,t,b,num,s,col,flag) H.markers[H.project][i-1].name=s;return true end
function r.DeleteProjectMarkerByIndex(p,i) table.remove(H.markers[H.project],i-1);return true end
function r.PromptForAction(m) if m==0 then return H.picked or 0 end;return 0 end
function r.ReverseNamedCommandLookup(n) if n==999 then return "MYACT" end end
function r.NamedCommandLookup(key) return key=="_MYACT" and 999 or 0 end
function r.kbd_getTextFromCmd(id) return "Main "..id end
function r.TrackFX_GetCount() return H.fxcount or 5 end
function r.GetTrackNumSends(_,kind) return kind==0 and 6 or 1 end
function r.GetTrackSendInfo_Value(_,kind,i,key)
  if key=="P_DESTTRACK" or key=="P_SRCTRACK" then return H.tr[2] end
  return key=="B_MUTE" and i%2 or .8
end
function r.TrackFX_GetFXName(t,i) return true,"FX"..i end
function r.TrackFX_GetEnabled() return not H.bypassed end
function r.TrackFX_SetEnabled(t,i,v) H.bypassed=not v end
function r.TrackFX_GetOffline(t,i) return i==1 end
function r.TrackFX_GetFloatingWindow() return nil end
function r.TrackFX_Show(t,i,mode) H.show=i end
function gfx.showmenu(items) H.menu=items;return H.response or 0 end
function r.atexit(f) H.exit=f end
H.theme="MarinePocketStage.ReaperThemeZip"
function r.GetResourcePath() return "MARINE" end
function r.GetLastColorThemeFile() return H.theme end
function r.file_exists(path) return true end
function r.OpenColorThemeFile(path) H.theme=path end
'''
BASE_MOCK=gfx.MOCK_LUA
def exercise(size,platform="Other",pixel_ratio=1,canvas=False):
    gfx.MOCK_LUA=BASE_MOCK+f'''
function reaper.GetOS() return "{platform}" end
local setup=gfx.init
function gfx.init(...)
  setup(...)
  if gfx.ext_retina==1 then gfx.ext_retina={pixel_ratio} end
end
'''
    if canvas:
        gfx.MOCK_LUA+="""
function reaper.MarineCanvas_Set(art,percent)
  H.art=art; H.pct=percent
  if art==0 then return 0 end
  return H.missing and -2 or 1
end
"""
    size=tuple(a*pixel_ratio for a in size)
    p=gfx.PanelPreview(str(DST/SCRIPT),scale=1,dock_size=size,auto_dock=False)
    h=p.H; h.projlen=20
    f=p.rt.eval('''function()
      local data={}
      for i=1,100 do local k,v=debug.getupvalue(_defer,i); if not k then break end;data[k]=v end
      return data
    end''')()
    work=f.work; fit=f.fit
    def page_state(name): return work.pageState(work,name)
    def step(x=-200,y=-200,b=0,dt=.04):
        p.set_state(mx=x,my=y,cap=b);p.step(dt)
        assert not h.err,(size,h.err)
    step();step()
    assert fit.ratio==pixel_ratio
    if size[1]>=size[0]*.4 and size[0]>=926*pixel_ratio:
        assert fit.rectW>=926 and fit.rackH>0 and len(fit.parts)==2
        top,bottom=fit.parts[1],fit.parts[2]
        assert top[6]==0 and top[7]==size[0] and top[8]==bottom[6]
        assert bottom[6]+bottom[8]==size[1]
        assert abs(top[7]/top[3]-top[8]/260)<.01
    assert h.version==0
    def point(x,y):
        a,b=fit.point(fit,x,y)
        assert 0<a<size[0] and 0<b<size[1],(size,x,y,a,b)
        return a,b
    def click(x,y,cap=1):
        a,b=point(x,y);step(a,b,cap);step(a,b)
    if platform in ("macOS-arm64","OSX64"):
        if canvas:
            assert (h.art,h.pct)==(1,28)
            h.response=4
            click(784+fit.extra,13)
            assert (h.art,h.pct)==(4,28)
            h.response=8
            click(784+fit.extra,13)
            assert (h.art,h.pct)==(0,0)
            h.response=6
            click(784+fit.extra,13)
            assert (h.art,h.pct)==(4,28)
            h.missing=True;step(dt=.3)
            assert f.canvas.macError
            h.missing=False;step(dt=1.1)
            assert not f.canvas.macError
        h.response=13 if canvas else 5
        click(784+fit.extra,13)
        assert h["global"].glassSweep=="0"
        click(784+fit.extra,13,33)
        assert h["global"].deckArt is not None
        assert fit.rectW==683 if size[0]==683*pixel_ratio else fit.rectW>=926
    for destination in [True,False,True]:
        click(711+fit.extra,12)
        step(dt=.25)
        assert f.night.on==destination and ("_Night." in h.theme)==destination,(h.theme,size)
        if canvas:
            step(dt=.1)
            assert (h.art,h.pct)==((5,10) if destination else (4,28))
            if destination:
                h.response=1
                click(784+fit.extra,13)
                assert h.art==0 and h.pct==0
                h.response=3
                click(784+fit.extra,13)
                assert h.art==5 and h.pct==10
        assert h.version==0 and not h.writes and not len(h.clicks)
    h.ps=5
    click(711+fit.extra,12)
    assert "_Night." in h.theme
    h.ps=0
    if fit.rackH:
        h.fxcount=70
        step()
        end_fx=math.floor(fit.rectW*(.68 if fit.rectW>=880 else .53))-6
        click(end_fx-((94 if fit.rectW>=1100 else 74) if work.rackWide else 18),272)
        assert work.offsets[2]>0
        click(end_fx-105,work.rackTop+9)
        assert h.show==work.offsets[2] and not h.writes
        h.show=None
        h.fxcount=5
        if fit.rectW>=880 and work.rackRows>=2:
            click(55,work.rackTop+32)
            assert h.sel==2
            click(55,work.rackTop+9)
            assert h.sel==1
    W=fit.meter-18
    def cell(i,n,y,b=1):click(229+int(W*(i-.5)/n),y,b)
    def page(j):
        cell(j,6,181)
        assert work.page==['VU','LOOP','FAV','FX','MARK','USER'][j-1]
    for j in range(1,7):page(j)
    assert h.version==0 and not h.writes and not len(h.clicks)
    page(2);cell(3,6,205);assert (h.a,h.b,h.repeatOn)==(0,10,1)
    cell(2,4,231);assert (h.a,h.b)==(10,22)
    cell(1,4,231);assert (h.a,h.b)==(0,10)
    cell(6,6,205);assert (h.a,h.b)==(1,6.5)
    cell(4,4,231);assert h.repeatOn==0
    cell(3,4,231);assert (h.a,h.b,h.repeatOn)==(1,6.5,1)
    step(dt=.3)
    for _ in range(2):click(678+fit.middle+int((232+fit.side)*.8),157)
    assert (h.jump,h.a,h.b)==(12,12,20),(size,h.jump,h.a,h.b)
    page(3);h.response=1;cell(1,5,205,2)
    pin=872+fit.extra
    click(pin,183);h.sel=2;step()
    mute=708+fit.middle+min(38,math.floor(fit.side*.14))
    click(mute,209);assert h.tr[1].B_MUTE==1 and not h.tr[2].B_MUTE
    h.exists=False;step();before=h.writes;click(mute,209);assert h.writes==before
    h.exists=True;click(pin,183);cell(1,5,205);assert h.sel==1
    h.sel=0;step();before=h.writes
    for x in (680,708,738,770,800):click(x+fit.middle,209)
    assert h.writes==before and not h.show
    h.sel=1;page(4);n=4 if W-3>=370 else 3
    cell(2,n,205);assert h.show is None
    cell(1,n,205);assert h.show==0
    cell(1,n,205,2);assert h.bypassed
    cell(1,n,205,9);assert h["global"].fx=="FX0"
    a,b=point(229+int(W*4.5/5),231)
    step(a,b,1);assert h.tr[1].I_FXEN==0
    step();assert h.tr[1].I_FXEN==1 and h.bypassed
    page(5);h.pos=5.5
    x=229+W-3
    width=91 if W-3<320 else 112
    h.response=1
    click(x-width+21,205);assert len(work.marks)==1
    h.text="LEAD  +2 DB";click(300,205,2);assert work.marks[1].label==h.text
    h.pos=16;click(300,205);assert h.jump==5.5
    h.pos=9;click(x-width+21,205);assert len(work.marks)==2
    h.response=2;click(x-16,205);assert h.jump==9
    h.text="lead";h.response=1;click(x-16,205,2);assert h.jump==5.5
    h.response=4;click(300,233,2);assert len(work.marks)==1
    h.text='MIX';page(6);cell(1,4,205)
    h.picked=999;step()
    assert not len(h.clicks) and h["global"]["user.1"]=="_MYACT"
    cell(1,4,205);assert len(h.clicks)==1 and h.clicks[1]==999
    h.project='B';step()
    assert len(work.marks)==0 and work.pins[1] is None and not work.lock and h["global"].fx=="FX0"
    h.project='A';step()
    assert len(work.marks)==1 and work.pins[1]=='a' and work.marks[1].label=="LEAD  +2 DB"
    for i in range(2):
        click(600+fit.middle,140);step(dt=.42)
    assert not h.setTempo and work.preview==120,(h.setTempo,work.preview)
    click(600+fit.middle,55);assert h.setTempo==120
    page(1)
    h.bpm=155.37
    def key(k):
        h.ch=k;step();h.ch=0
    def typein(x,y,text,enter=True):
        click(x,y)
        for c in text:
            h.ch=ord(c);step();h.ch=0
        if enter:
            h.ch=13;step();h.ch=0
    def edit():
        for _ in range(2):click(580+fit.middle,53)
        assert work.edit
    edit()
    for k in "128.06":key(ord(k))
    key(13);assert h.setTempo==128.06
    edit();key(27);assert not h.quit and h.setTempo==128.06
    for xx,dy,new in ((579,-12,158.37),(614,12,155.34),(614,-8,155.39)):
        dy*=pixel_ratio
        x,y=point(xx+fit.middle,55)
        u=h.undos
        step(x,y,1);step(x+35,y+int(dy/2),1);step(x-45,y+dy,1);step()
        assert h.setTempo==new and h.undos==u+1,(size,h.setTempo,new,h.undos,u)
    h.response=7
    click(722+fit.middle,41)
    assert (h.num,h.den)==(6,8)
    h.response=16;h.text="11/16";click(722+fit.middle,41)
    assert (h.num,h.den)==(11,16)
    h.pos=0
    click(688+fit.middle+2*(26+math.floor(fit.side/3)),60)
    assert h.jump==1
    h.ps=5
    x,y=point(580+fit.middle,53);step(x,y,1);step(x,y-16,1);step()
    assert h.setTempo==155.39
    assert bool(work.rackWide)==(fit.rectW>=926 and fit.rackH>=105)
    if size==(1280*pixel_ratio,791*pixel_ratio) or (pixel_ratio==2 and fit.rackH>=105):
        h.ps=0
        p.rt.execute('''
local r=reaper
for i=1,90 do
  H.tr[i]={ID="tr"..i,name=i%2==0 and "BASS "..i or "SNARE "..i,
           IP_TRACKNUMBER=i,D_VOL=1,I_FXEN=1}
end
H.sel=1;H.selection={[1]=true};H.version=H.version+1
function r.CountTracks() return #H.tr end
function r.SetOnlyTrackSelected(t) H.sel=t.IP_TRACKNUMBER;H.selection={[H.sel]=true} end
function r.IsTrackSelected(t) return H.selection[t.IP_TRACKNUMBER] or false end
function r.SetTrackSelected(t,b) H.selection[t.IP_TRACKNUMBER]=b end
function r.SetMixerScroll(t) H.scroll=t.IP_TRACKNUMBER end
function r.EnumInstalledFX(i)
  H.reads=(H.reads or 0)+1
  if i<40 then return true,(i==25 and "VSTi: Synth" or "JS: EQ "..i) end
  return false
end
function r.TrackFX_AddByName(t,s,rec,mode)
  assert(not rec and mode==-1)
  H.added=s;H.onTrack=t.IP_TRACKNUMBER;return 5
end
function r.OpenMediaExplorer(s,play) H.media=(s=="" and not play);return 1 end
''')
        h.fxcount=70
        step(dt=.3)
        t=math.floor(fit.rectW*.30)-6
        fx=math.floor(fit.rectW*.68)-6
        rows=work.rackRows
        assert rows>=8 and work.rackWide and not h.reads
        typein(t-173,272,"bAsS")
        assert len(page_state("TRACKS").matches)==45 and h.sel==1
        click(74,work.rackTop+9)
        assert h.sel==2 and h.scroll==2
        click(t-72,272)
        assert work.offsets[1]==rows
        click(74,work.rackTop+9,9)
        assert h.scroll==2*(rows+1) and work.navFocus.IP_TRACKNUMBER==h.scroll
        assert set(h.selection.keys())==set(range(2,h.scroll+1,2))
        h.text="1";click(t-42,295)
        assert work.offsets[1]==0
        h.text="63";click(t-121,272)
        assert h.sel==63 and h.scroll==63 and page_state("TRACKS").query=="" and work.offsets[1]==62//rows*rows
        typein(t-173,272,"#999")
        assert h.sel==63 and not h.reads
        click(t+120,272)
        assert work.catalogOpen and h.reads==41 and not h.added
        click(t+166,272)
        assert work.instruments and len(work.fxResults)==1
        click(t+166,272)
        assert not work.instruments and len(work.fxResults)==40
        typein(fx-145,272,"synth")
        assert len(work.fxResults)==1 and not h.added
        # Shrink with the library open. A click on the narrow chain opens
        # the existing effect rather than invoking an invisible Add button.
        p.resize(812*pixel_ratio,500*pixel_ratio)
        step(dt=.3)
        assert not work.rackWide and fit.rackH>0
        click(math.floor(.53*fit.rectW)-40,296)
        assert h.show==0 and not h.added
        p.resize(960*pixel_ratio,260*pixel_ratio)
        step(dt=.3)
        assert not fit.rackH and not work.rackWide
        p.resize(*size)
        step(dt=.3)
        assert work.rackWide and work.catalogOpen and len(work.fxResults)==1 and h.reads==41
        click(fx-98,work.rackTop+9)
        h.ps=5;click(fx-34,work.rackTop+9)
        assert not h.added
        h.ps=0;click(fx-34,work.rackTop+9)
        assert (h.added,h.onTrack,h.show)==("VSTi: Synth",63,5)
        click(fx+110,272)
        assert work.fileOpen and not h.media
        click(fit.rectW-42,295)
        click(fx+31,272)
        assert h.media and h.reads==41
        click(t+33,272)
        assert not work.catalogOpen
        # Stress the actual painted hit regions at 1x and Retina 2x.
        p.rt.execute('''
local r=reaper
H.tr[4].I_FOLDERDEPTH=1; H.tr[6].I_FOLDERDEPTH=1
H.tr[9].I_FOLDERDEPTH=-2; H.tr[4].name="Drums | > < # !"
function r.EnumInstalledFX(i)
  H.reads=H.reads+1
  if i<320 then return true,(i%2==1 and "VST3: EQ " or "JS: Delay ")..i.." (Maker "..(i%4)..")" end
  return false
end
function r.GetTrackNumSends(t,k) return k==0 and 28 or k==-1 and 7 or 2 end
function r.GetTrackSendName(t,i) return true,"OUT "..i end
function r.GetUserFileName(mode,title,start,ext)
  assert(mode==3 and ext==""); H.rootStart=start;return not H.cancelFolder,"C:/Test"
end
function r.EnumerateSubdirectories(path,i)
  if path=="C:/Test/" then return ({"peaks","Perc","PEAKS"})[i+1] end
  if path=="C:/Test/Perc/" and i==0 then return "Peaks" end
end
function r.EnumerateFiles(path,i)
  if i<0 then return end
  assert(not path:lower():match("/peaks/$"),"scanned a REAPER peaks cache")
  if path=="C:/Test/Perc/" then
    return ({"Clap_House_2.wav","Clap_House_10.wav","深夜_Snare_Loop_150.wav"})[i+1]
  end
  if i==0 then return "readme.txt" end
  if i<=320 then return "Kick"..i..".wav" end
end
function r.GetMousePosition() return 991,300 end
function r.GetThingFromPoint(x,y) return H.tr[33],H.place or "arrange" end
function r.GetTrackFromPoint(x,y) return H.tr[33],H.hitFlags or 0 end
function r.GetSet_ArrangeView2(_,set,x,x2)
  if x==0 and x2==0 then return 1,11 end
  assert(not set and x==991 and x2==992);return 3.44,3.46
end
function r.GetHZoomLevel() return 100 end
H.tr[33].I_TCPY=80;H.tr[33].I_TCPH=60
function r.MarineCanvas_Drop(x,y,b,bottom,dark,peaks)
  if b==0 then H.clip=nil;return end
  H.clip={x,y,b,bottom,peaks}
end
function r.TrackCtl_SetToolTip(s) H.dropTip=s end
function r.ValidatePtr(p,kind) return p==H.project and kind=="ReaProject*" end
function r.GetMediaItemTake_Source(it) return it.file end
function r.PCM_Source_BuildPeaks(src,mode)
  assert(src==H.item.file)
  if mode==0 then H.build=0;return 1 end
  if H.slowPeaks then return 80 end
  if mode==1 then H.build=H.build+1;return H.build<14 and 80 or 0 end
  assert(mode==2 and H.build==14);H.peakDone=(H.peakDone or 0)+1
end
function r.GetToggleCommandState(cmd) return cmd==1157 and 1 or 0 end
function r.SnapToGrid(_,pos) assert(pos==3.44);return 3.5 end
function r.PCM_Source_CreateFromFile(path) return path end
function r.GetMediaSourceLength() return 1.25,false end
function r.GetMediaSourceNumChannels() return 2 end
function r.PCM_Source_Destroy() H.freed=(H.freed or 0)+1 end
function r.PCM_Source_GetPeaks(src,rate,at,ch,n,other,buf)
  assert(ch==2 and at==0)
  if n==256 then return 0 end -- uncached stereo source
  for i=1,n*ch do buf[i]=.25;buf[n*ch+i]=i%2==0 and -.78 or -.06 end
  return n | 0x100000
end
function r.MarineDeck_Audition(path,gain,ms,auto)
  if ms==-2 then H.listening=nil;return -1 end
  if ms==-1 then return H.listening and H.cue or -1 end
  assert(gain>=-49 and gain<=-12)
  H.gain,H.auto=gain,auto
  if path~="" then H.listening=path;H.starts=(H.starts or 0)+1 end
  if ms>=0 then H.cue=ms end
  return H.cue
end
function r.AddMediaItemToTrack(t) H.drops=(H.drops or 0)+1;H.item={track=t.IP_TRACKNUMBER};return H.item end
function r.AddTakeToMediaItem(it) return it end
function r.SetMediaItemTake_Source(it,s) it.file=s;return true end
function r.SetMediaItemInfo_Value(it,k,v) it[k]=v end
function r.GetSetMediaItemTakeInfo_String(it,k,v,set)
  if set then it[k]=v end
  return true,it[k] or ""
end
function r.UpdateItemInProject() end
function r.UpdateArrange() end
function r.TrackFX_GetEnabled(t,i) return i~=3 end
function r.TrackFX_GetFXGUID(t,i) return "fx"..i end
function r.TrackFX_CopyToTrack(t,i,d,j,move)
  assert(not move);H.copied=i;H.copyTarget=d.IP_TRACKNUMBER;H.fxcount=H.fxcount+1
end
''')
        x=t+26; io=fx+30; end=fit.rectW-10
        y=work.rackTop+9
        def drag(x0,y0,x1,y1):
            a,b=point(x0,y0);step(a,b,1)
            a,b=point(x1,y1) if x1>0 else (-75,-75)
            step(a,b,1);step(a,b);step()
        h.response=2;click(120,295)
        assert len(page_state("TRACKS").matches)==6 and page_state("TRACKS").matches[6]==8 and h.menu.count("|")==2
        click(120,295,2)
        assert not page_state("TRACKS").folder
        h.response=3;click(x,295) # BYPASS row is really slot 3
        click(x+30,y)
        assert h.show==3
        drag(x+30,y,80,y)
        assert h.copied==3 and h.copyTarget==work.offsets[1]+1
        click(x,295,2)
        h.response=4;click(io,295)
        assert page_state("ROUTING").kind=="HW" and len(page_state("ROUTING").index)==2
        typein(end-147,272,"out 1")
        assert len(page_state("ROUTING").index)==1 and page_state("ROUTING").index[1]==36
        click(end-119,272)
        click(io,295,2)
        assert page_state("ROUTING").query=="" and not page_state("ROUTING").kind
        # Clear previous search and re-read the library just once.
        work.filterFX(work,"")
        click(t+120,272,2)
        assert len(work.fxResults)==320 and h.reads==362
        h.response=3;click(x,295)
        assert work.format=="VST3" and len(work.fxResults)==160
        h.response=2;click(x+87,295)
        assert len(work.fxResults)==80
        click(x,295,2);click(x+87,295,2)
        assert len(work.fxResults)==320
        saved=h.added
        dest=work.offsets[1]+1
        drag(x+44,y,78,y)
        assert h.onTrack==dest and h.sel==63 and h.added==work.fxResults[1]
        saved=h.added
        bottom=work.rackTop+rows*min(32,math.floor((fit.rackH-59)/rows))-4
        for k,edge,n in [(1,t,90),(2,fx,320),(3,end,37)]:
            before=list(work.offsets.values())
            drag(edge-10,y,edge-10,bottom)
            assert work.offsets[k]==n-rows,(k,rows,list(work.offsets.values()))
            drag(edge-10,bottom,t+50,y-8)
            assert work.offsets[k]==0
            assert all(before[j-1]==work.offsets[j] for j in (1,2,3) if j!=k)
        p.rt.globals().gfx.mouse_wheel=-120
        step(*point(x,y))
        assert work.offsets[2]==1 and h.reads==362 and h.added==saved
        click(fx+110,272)
        assert work.fileOpen
        h.text="Kick1";click(end-147,272)
        assert work.fileQuery=="" and not work.directory
        click(io,295)
        for _ in range(4):step()
        assert len(work.fileRows)==321 and work.fileRows[1].dir
        assert work.directory==work.libraryRoot=="C:/Test/" and not work.sample and not h.freed
        assert work.fileRows[3].name=="Kick2.wav" and work.fileRows[11].name=="Kick10.wav"
        h.cancelFolder=True;click(io,295);h.cancelFolder=False
        assert work.directory==h.rootStart=="C:/Test/" and len(work.fileRows)==321
        fy=work.sampleTop+work.sampleH+9
        click(io+90,fy)
        assert work.sample.name=="Kick1.wav" and len(work.sample.wave)==256 and work.sample.wave[1]==.78 and h.freed==1
        assert h.listening=="C:/Test/Kick1.wav" and not h.drops and h.starts==1
        # Opening a folder or a file never takes over the other two columns.
        assert not work.sampleWide
        before=list(work.offsets.values())
        click(end-30,272)
        assert work.sampleWide and work.sampleLeft<t and work.rackText
        assert h.starts==1 and h.listening==work.sample.path and not h.drops
        def rack_sizes():
            return {a[1]:a[6] for a in work.rackText.values()}
        sizes=rack_sizes()
        def sample_key(name):
            for a in work.rackText.values():
                if a[1]==name and a[10] and a[2]>=work.sampleLeft and a[3]<354:
                    click(a[2]+a[4]/2,a[3]+a[5]/2)
                    return
            raise AssertionError((name,rack_sizes()))
        assert all(sizes[s]>=12 for s in ("LIBRARIES","FAV","RECENT","SOUND","TYPE","AUTO"))
        sample_key("...")
        assert work.sampleTools and rack_sizes()["MEDIA"]>=12
        assert sizes["Find samples..."]==17 and sizes["Kick1.wav"]==18
        if fit.rackH>=298:
            # Look in the filter bank, not at metadata tags or the page tabs.
            keys={a[1] for a in work.rackText.values()
                  if a[10]=="tab" and a[2]<work.sampleLeft and a[3]>295}
            assert {cat[1] for cat in work.soundCategories.values()} <= keys
        origin=work.sampleLeft
        sample_key("A+")
        assert work.sampleSize==3 and h["global"].sampleSize=="3"
        assert rack_sizes()["Find samples..."]==19 and rack_sizes()["Kick1.wav"]==21
        # Exercise actual string drawing, including Lua versions where
        # utf8.offset returns a second value for the end of a character.
        if fit.rackH>=298:
            row=work.fileRows[2]
            original=row.name
            row.name="鼓组_Mix_"+("long_"*35)+"140_Bb.wav"
            p.rt.execute("""
                local draw=gfx.drawstr
                H.unhook=function() gfx.drawstr=draw end
                function gfx.drawstr(s,...)
                    if s:find("^鼓组") then H.shortened=s end
                    return draw(s,...)
                end
            """)
            sample_key("A+")
            assert work.sampleSize==4 and "..." in h.shortened and h.shortened.endswith(".wav")
            h.unhook()
            row.name=original
            sample_key("A-")
        sample_key("A-")
        assert work.sampleSize==2
        sample_key("...")
        click(end-42,275)
        assert work.fileOpen and not work.sampleWide and list(work.offsets.values())==before
        assert h.listening=="C:/Test/Kick1.wav" and h.starts==1 and not h.drops
        fy=work.sampleTop+work.sampleH+9
        click(io,fy)
        assert h.listening==h["global"].sampleStars1=="C:/Test/Kick1.wav" and h.starts==1 and not h.drops
        work.sampleFav=None
        work.sampleHistory(work)
        assert work.starSet[h.listening] and len(work.starPaths)==1
        assert h.gain==-18 and h.auto==1
        if work.waveHeight>=64:
            vy=work.waveY+work.waveHeight-11
            before=h.starts
            click(fx+23,work.waveY+8)
            assert not work.starSet[h.listening] and not h["global"].sampleStars1
            click(fx+23,work.waveY+8)
            assert work.starSet[h.listening] and h.starts==before
            click(fx+141,work.waveY+23)
            assert 0<h.cue<1250 and h.starts==before and not h.drops
            click(io+90,fy)
            assert h.cue==0 and h.starts==before and h.listening==work.sample.path
            p.rt.globals().gfx.mouse_wheel=-120
            step(*point(fx+91,vy))
            assert h.gain==-19 and work.offsets[3]==0
            drag(fx+84,vy,end-63,vy)
            assert h.gain==-12 and h.starts==before
            click(end-30,vy)
            assert h.auto==0 and h.gain==-12
            click(fx+88,vy,2)
            assert h.gain==-18
            click(end-30,vy)
            assert h.auto==1 and not h.drops
        click(fx+34,272)
        assert not h.listening and not work.fileOpen
        click(fx+110,272)
        click(io+90,fy+work.sampleH)
        assert h.listening==work.sample.path and work.sample.name=="Kick2.wav" and not h.drops
        click(io+90,fy)
        h.ps=5;step();assert not h.listening
        h.ps=0;click(io+90,fy)
        h.ch=27;step();h.ch=0
        assert not h.listening and h.freed==3
        unit=(min(end-fx-38,460)-238)//6
        favButton=fx+152+3*unit
        click(favButton,295)
        assert work.starSamples and len(work.fileRows)==1 and work.fileRows[1].name=="Kick1.wav"
        click(io+90,work.sampleTop+8)
        click(io,work.sampleTop+8)
        assert len(work.fileRows)==0 and h.listening=="C:/Test/Kick1.wav"
        if work.waveHeight>=64:
            click(fx+23,work.waveY+8)
            assert len(work.fileRows)==1 and h.listening==work.fileRows[1].path
            click(fx+141,work.waveY+23,2)
            assert not h.listening
        else:
            h.ch=27;step();h.ch=0
        click(favButton,295)
        assert not work.starSamples and len(work.fileRows)==321
        h.response=1;click(favButton,295,2)
        assert work.sampleFav[1]=="C:/Test/"
        typein(end-147,272,"Kick1")
        assert work.fileQuery=="Kick1"
        p.rt.globals().gfx.mouse_wheel=-120
        step(*point(io,fy))
        assert work.offsets[3]==1
        click(fx+34,272)
        assert work.offsets[3]==0 and not page_state("ROUTING").query
        click(fx+110,272)
        assert work.offsets[3]==1 and work.fileQuery=="Kick1"
        click(end-119,272)
        assert not work.fileQuery
        before=h.starts
        a,b=point(io+26,fy)
        step(a,b,1);step(-75,-75,1)
        assert h.clip and [h.clip[i] for i in range(1,5)]==[250,80,375,140]
        assert len(h.clip[5])==192 and "Kick1.wav" in h.dropTip and "3.500" in h.dropTip
        assert not h.build and not h.drops and not h.listening
        h.hitFlags=1;step(-75,-75,1)
        assert not h.clip and "NO TARGET" in h.dropTip
        h.tr[33].I_FREEMODE=2;h.tr[33].I_NUMFIXEDLANES=3;h.hitFlags=256
        step(-75,-75,1)
        assert h.clip and h.clip[2]==100 and h.clip[4]==120 and "LANE 2" in h.dropTip
        h.tr[33].I_FREEMODE=0;h.hitFlags=0
        h.ch=27;step(-75,-75,1);h.ch=0;step(-75,-75)
        assert not h.clip and not h.dropTip and not h.drops and not h.build
        drag(io+26,fy,-1,-1)
        assert not h.listening and h.starts==before
        assert h.peakDone==1 and not h.clip and not h.dropTip
        assert h.item.track==33 and h.item.D_POSITION==3.5 and h.item.D_LENGTH==1.25
        assert h.item.file=="C:/Test/Kick1.wav" and h.sel==63
        h.ps=5;drag(io+26,fy,80,y);h.ps=0
        h.place="ruler";drag(io+26,fy,-1,-1)
        drag(io+26,fy,x+30,y)
        assert h.drops==1
        drag(io+26,fy,80,y)
        assert h.drops==2 and h.item.track==1 and h.item.D_POSITION==h.pos and h.peakDone==2
        # The waveform has its own reserved footer. Scrolling must reach the
        # last audio row, never treat a thumb release as an audition or drop.
        last_y=work.sampleTop+work.sampleRows*work.sampleH-4
        drag(end-10,work.sampleTop+4,end-10,last_y)
        assert work.offsets[3]==321-work.sampleRows and h.drops==2 and not h.listening
        click(fx+115,last_y-4)
        assert work.sample.path==work.fileRows[321].path
        chosen=work.sample.path
        h.response=1
        click(fx+195+4*unit,295)
        for _ in range(4):step()
        assert work.sample.path==chosen and work.offsets[3]==321-work.sampleRows
        click(io+90,last_y-4)
        assert h.listening==chosen
        oldTrack=h.sel
        h.ch=30064;step(*point(io,last_y-4));h.ch=0
        assert h.listening==work.fileRows[320].path and h.sel==oldTrack
        h.ch=1685026670;step(*point(io,last_y-4));h.ch=0
        assert h.listening==chosen and h.sel==oldTrack and h.drops==2
        p.resize(960*pixel_ratio,260*pixel_ratio)
        step(dt=.3)
        assert not h.listening and not fit.rackH
        p.resize(*size);step(dt=.3)
        assert work.fileOpen and work.offsets[3]==321-work.sampleRows
        p.rt.execute('''
reaper.MarineDeck_Audition=nil
function reaper.OpenMediaExplorer(path,play) H.opened=path;H.audition=play;return 1 end
''')
        click(io+90,last_y-4)
        assert not h.opened and not h.audition and not work.playingFile
        click(end-28,295)
        assert h.opened==chosen and not h.audition
        click(end-30,272)
        assert work.sampleWide and work.sampleLeft<fx and work.sampleLeft>0
        origin=work.sampleLeft
        typein(end-110,272,"perc 深夜 150")
        for _ in range(4):step()
        assert len(work.fileRows)==1 and work.fileRows[1].kind=="LOOP"
        assert work.fileRows[1].category=="SNARE" and work.fileRows[1].rel=="Perc/"
        click(origin+90,work.sampleTop+8,2)
        assert work.directory=="C:/Test/Perc/" and work.returnSearch
        click(origin+(175 if work.returnSearch else 163),277)
        assert work.directory=="C:/Test/" and work.fileQuery=="perc 深夜 150"
        click(end-100,277)
        h.response=2;sample_key("SOUND")
        assert len(work.fileRows)==320 and work.fileCategory=="KICK"
        click(end-100,277)
        assert not work.fileDeep and len(work.fileRows)==321
        cached=p.rt.eval('function(w) return tostring(w.rootIndex) end')
        previous=cached(work)
        drag(end-10,work.sampleTop+work.sampleRows*work.sampleH-5,end-10,work.sampleTop+1)
        click(origin+76,work.sampleTop+8)
        assert work.directory=="C:/Test/" and len(work.fileRows)==324 and work.fileRows[1].open
        assert work.fileRows[2].depth==1 and work.fileRows[2].name=="Clap_House_2.wav"
        assert work.fileRows[3].name=="Clap_House_10.wav" and work.fileRows[5].depth==0
        assert work.fileRows[3].parentIndex==1 and not work.fileRows[5].parentIndex
        if work.waveHeight>=64:
            p.rt.globals().gfx.mouse_wheel=-120
            step(*point(origin+90,work.sampleTop+8))
            assert work.offsets[3]==1
            step()  # let the path header follow the new top visible row
            crumb = next(a for a in work.rackText.values() if a[3]==265 and a[1].endswith("Perc"))
            click(crumb[2]+crumb[4]/2,277)
            assert not work.fileRows[1].open and work.offsets[3]==0
            click(origin+76,work.sampleTop+8)
            assert len(work.branchQueue)==0 and len(work.fileRows)==324
        click(origin+76,work.sampleTop+8)
        assert not work.fileRows[1].open and len(work.fileRows)==321 and not work.fileRows[1].reading
        click(origin+76,work.sampleTop+8,2)
        assert work.directory=="C:/Test/Perc/" and len(work.fileRows)==3
        if work.waveHeight>=64:
            step()  # let the path header follow the new top visible row
            crumb = next(a for a in work.rackText.values() if a[3]==265 and a[1].endswith("Perc"))
            click(crumb[2]+crumb[4]/2,277)
            assert work.rootClosed and len(work.fileRows)==0
            step()  # let the path header follow the new top visible row
            crumb = next(a for a in work.rackText.values() if a[3]==265 and a[1].endswith("Perc"))
            click(crumb[2]+crumb[4]/2,277)
            assert not work.rootClosed and len(work.fileRows)==3
        click(origin+(175 if work.returnSearch else 163),277)
        assert work.directory=="C:/Test/" and len(work.fileRows)==321 and cached(work)==previous
        if work.sampleRows>1:
            a,b=point(origin+85,work.sampleTop+work.sampleH+8)
            step(a,b,1)
            sx,sy=point(80,306)
            step(sx,sy,1)
            assert work.dropRow and work.cargo.moved
            h.ch=27;step(sx,sy,1);h.ch=0;step()
            assert not work.cargo and h.drops==2
        click(end-42,275)
        assert not work.sampleWide
        click(fx+34,272)
        assert not work.fileOpen

        # Replacing a take mid-build must not finish peaks on the replacement.
        p.rt.execute("H.slowPeaks=true")
        click(fx+110,272)
        drag(io+55,work.sampleTop+work.sampleH+9,80,y)
        assert h.drops==3 and h.peakDone==2
        h.item.file="other.wav"
        h.slowPeaks=False;step()
        assert h.peakDone==2
        if fit.rackH>=188:
            # The expanded sampler owns the six numeric slots only while
            # the shelf is visible. Nothing in this path inserts a new item.
            click(end-30,272)
            origin=work.sampleLeft
            assert work.sampleWide and work.sampleTop==326
            click(origin+80,work.sampleTop+work.sampleH+7)
            picked=work.sample.path
            star=work.starSet[picked]
            sample_key("+ KEEP")
            assert page_state("BASKET").open and page_state("BASKET").count==1 and page_state("BASKET").slots[1].path==picked
            assert work.sampleTop>359 and work.starSet[picked]==star
            sample_key("+ KEEP")
            assert page_state("BASKET").count==1
            # Small docks fit fewer rows after opening the shelf.
            h.ch=1685026670;step(*point(origin+80,work.sampleTop+7));h.ch=0
            assert work.sample.path!=picked
            h.ch=49;step(*point(origin+80,370));h.ch=0
            assert work.sample.path==picked
            assert work.pageKey(work,49,64,370)  # waveform to the left of the shelf
            sample_key("BASKET 1")
            assert not page_state("BASKET").open and not work.pageKey(work,49,64,370)
            sample_key("BASKET 1")
            assert page_state("BASKET").open
            sample_key("IN MIX")
            assert not work.compare  # older extension
            p.rt.execute('''
local r=reaper
function r.CountSelectedMediaItems() return 1 end
function r.GetSelectedMediaItem() return H.item end
function r.GetActiveTake(it) return it end
function r.TakeIsMIDI() return false end
function r.GetMediaItemInfo_Value(it,key) return it[key] or 0 end
function r.GetMediaItemTakeInfo_Value(it,key) return it[key] or 0 end
function r.GetTakeName() return "Custom label" end
function r.GetMediaSourceFileName(src) return src end
function r.GetMediaSourceParent() end
function r.file_exists() return true end
function r.MarineDeck_Compare(file,token,op)
  if op==0 then H.trial=nil;return 0 end
  if op==2 then return H.trial and token or -1 end
  H.trial=file;return 9
end
function r.Undo_BeginBlock2() assert(not H.trial);H.block=true end
function r.Undo_EndBlock2() assert(H.block);H.block=false;H.applied=true end
''')
            h.item.C_LOCK=1;sample_key("IN MIX")
            assert not work.compare
            h.item.C_LOCK=0;sample_key("IN MIX")
            assert work.compare and not h.trial
            click(origin+38,378)
            assert h.trial==picked and h.item.file=="other.wav"
            sample_key("A")
            assert work.compare and not h.trial
            sample_key("B")
            assert h.trial==picked
            h.ch=27;step();h.ch=0
            assert not work.compare and not h.trial and h.item.file=="other.wav"
            sample_key("IN MIX")
            sample_key("B")
            sample_key("APPLY")
            assert h.applied and not work.compare and h.item.file==picked and h.drops==3
            click(origin+38,344,2)
            assert page_state("BASKET").count==0
            sample_key("+ KEEP")
            assert page_state("BASKET").count==1
            click(end-42,275)
        click(fx+34,272)
        h.project="B";step()
        assert not page_state("TRACKS").query and not work.navFocus and page_state("BASKET").count==0
        if fit.rackH>=188:
            h.project="A";step()
            assert page_state("BASKET").count==1 and page_state("BASKET").slots[1].path==picked and not page_state("BASKET").open
            assert len(page_state("BASKET").slots[1].wave)==64
            assert not work.pageKey(work,49,64,370)
    # Native close, keyboard focus and the custom close button all release
    # the gfx window. Hidden mode keeps only the renderer active.
    if canvas or size==(960,260):
        state=h["global"]
        h.theme="MarinePocketStage_Night.ReaperThemeZip"
        step(dt=.4)
        for how in ("host","key","toggle","close"):
            if how=="close":
                click(900+fit.extra,12)
            else:
                h.ch={"host":-1,"key":27,"toggle":0}[how]
                if how=="toggle":state.deckRequest="toggle"
                step(dt=.3)
                h.ch=0
            assert state.deckRunning=="1" and state.deckHidden=="1" and f.canvas.hidden,how
            if canvas:
                assert h.art==5 and h.pct>0
                h.theme="Other.ReaperThemeZip";step(dt=.35)
                assert h.art==0
                h.theme="MarinePocketStage_Night.ReaperThemeZip";step(dt=.35)
                assert h.art==5 and h.pct>0
            state.deckRequest="toggle"
            step(dt=.3);step()
            assert not f.canvas.hidden and state.deckHidden=="0" and state.deckRequest==""
            assert fit.ratio==pixel_ratio
        click(900+fit.extra,12,9)
        assert f.canvas.hidden
    h.exit()
    assert not h["global"].deckRunning and not h["global"].deckHidden
    if canvas: assert h.art==0 and h.pct==0
    print("Passed",platform,pixel_ratio,size)
for size in [(960,260),(683,260),(640,260),(800,260),(812,260),(926,260),(1280,260),(960,390),(1389,390),(1920,520)]:
    exercise(size)
for platform in ("macOS-arm64","OSX64"):
    exercise((960,260),platform,2,canvas=True)
    exercise((683,260),platform,2)
    exercise((960,260),platform,1)
    exercise((960,260),platform,2)
    exercise((1280,685),platform,2)
exercise((1280,791))
exercise((812,500))
