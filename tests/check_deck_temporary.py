"""Exercise the local Action's temporary-state contract through real assembled panel gestures."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from check_compare_apply import ITEM, MOCK, build_panel, gfx
from check_rack_gestures import HOST, RACK, TREE, GESTURES


READER = r"""
local r, data = reaper, {}
H.published = 0
local get, set, del = r.GetExtState, r.SetExtState, r.DeleteExtState
local function temp(ns,k)
  if not k:match("^tempV1:") then return end
  assert(ns=="MarinePocketStage",ns)
  return true
end
function r.GetExtState(ns,k)
  if temp(ns,k) then return data[k] or "" end
  if get then return get(ns,k) end
  return ""
end
function r.SetExtState(ns,k,v,save)
  if temp(ns,k) then
    assert(save==false and not v:find("[/:\\]"),v)
    assert(data[k]~=v,"redundant publication")
    data[k]=v
    H.published=H.published+1
  elseif set then return set(ns,k,v,save) end
end
function r.DeleteExtState(ns,k,save)
  if temp(ns,k) then
    assert(save==false and data[k],"spurious delete")
    data[k]=nil
    H.published=H.published+1
  elseif del then return del(ns,k,save) end
end
function r.GetMasterTrack(proj)
  return {master=true,ID="{MASTER-"..tostring(proj==0 and H.project or proj).."}"}
end
function H.read(proj)
  proj=proj or H.project
  local suffix=r.GetMasterTrack and ":"..r.GetTrackGUID(r.GetMasterTrack(proj)) or ""
  return r.GetExtState("MarinePocketStage","tempV1:"..tostring(proj)..suffix)
end
function H.expect(rack,loop,b,proj)
  local value=H.read(proj)
  if not (rack or loop or b) then assert(value=="",value);return end
  local fields={}
  for word in value:gmatch("[^|]+") do fields[#fields+1]=word end
  assert(#fields==12 and fields[1]==(b or "none") and fields[4]==(rack or "none")
    and fields[5]==(loop or "none") and fields[9]:match("^%d+$"),value)
  if not b then assert(fields[2]..fields[3]..fields[9]..fields[10]..fields[11]..fields[12]=="000none00",value) end
  if not loop then assert(fields[6]..fields[7]..fields[8]=="000",value) end
end
function r.atexit(f) H.exit=f end
function H.openMix()
  local w=H.work
  w:selectSample({path="C:/Lib/B.wav",name="B.wav"})
  w:startMix()
  assert(w.compare,w.msg)
end
function H.b()
  H.work:auditionMix(H.work.compare.candidate)
  assert(H.trial,H.work.msg)
end
function H.rack()
  H.reset(false)
  H.flags=7
  local R=H.work.fxRack
  local s=R.new(H.tracks[1])
  R.open(s,"Root");R.focus(s,"Pre")
  H.node("Main").wet=0
  H.node("Wet").wet=.82
  return R,s
end
"""


def exercise(root):
    script = root / build_panel.SCRIPT
    entry = "last_draw = reaper.time_precise()\nloop()"
    code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.canvas=work,canvas\n" + entry)
    code = code.replace("local activity={}", "local activity={};_G.H.activity=activity")
    script.write_text(code, encoding="utf8")

    def panel(rack=False):
        host = HOST + RACK + TREE + GESTURES if rack else MOCK
        with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + host + READER):
            p = gfx.PanelPreview(str(script), scale=1, dock_size=(1580, 880), auto_dock=False)
        p.H.root = str(root)
        for _ in range(2):
            p.step(.08)
            assert not p.H.err, p.H.err
        p.H.item = p.rt.table_from(ITEM)
        return p

    p, q = panel(), panel(True)
    p.rt.execute("H.openMix(); H.b()")
    q.rt.execute("""
      local R,s=H.rack()
      local set=reaper.TrackFX_SetParamNormalized
      local first=true
      function reaper.TrackFX_SetParamNormalized(...)
        local rv=set(...)
        if first then first=false;return false end
        return rv
      end
      assert(not R.monitor(s,"Main",true,3))
      assert(not first,s.message or "monitor failed before setter")
    """)
    state, wet = p.H.read(), q.H.node("Wet").wet
    print(f"IN MIX + MATCH signal={state!r}, actual trim={p.H.trim}, "
          f"RACK first false-after-write wet={wet} expected 0.82")
    assert state == "b|1|-1200|none|mix|10|12|1|1|raw|0|100000" and wet == .82
    p.rt.execute("H.work:cancelMix();H.expect()")
    q.rt.execute("H.expect()")
    print("[preflight] failed setter with an actual write restored by readback")

    p = panel()
    p.rt.execute("""
      local w=H.work
      H.openMix();H.expect(nil,"mix")
      H.b();H.expect(nil,"mix","b")
      local writes=H.published
      for i=1,60 do
        assert(w:checkMix())
        H.canvas.tempTick(i)
        w:compareLoopTick()
      end
      assert(H.published==writes and H.projectWrites==0)
      w:toggleMatch()
      assert(H.read()=="b|0|0|none|mix|10|12|1|1|raw|0|100000",H.read())
      H.enableTransAlign()
      w:setCompareMode("transient")
      for i=1,60 do if w.compare.transientJob then assert(w:checkMix()) end end
      assert(H.read():match("|trans|750000|100000$"),H.read())
      w:nudgeTransient(1)
      assert(H.deltaUs~=750000 and H.read():match("|trans|"..H.deltaUs.."|100000$"),H.read())
      w.metaCache={["C:/Lib/B.wav"]={bpm=120,bars=2,keyText="C",source={},confidence={},manual={}}}
      H.enableSyncAlign()
      w:setCompareMode("sync")
      assert(H.rateQ==125000 and H.read():find("|sync|"..H.deltaUs.."|125000",1,true),H.read())
      w.metaCache["C:/Lib/B.wav"].bpm=100
      assert(w:checkMix() and H.rateQ==150000 and H.read():match("|150000$"),H.read())
      w:setCompareMode("keep")
      w:toggleMatch()
      H.ranges.A={a=11,b=12,on=1}
      assert(w:checkMix())
      H.expect(nil,nil,"b")
      H.ranges.A={a=10,b=12,on=1}
      w:originalMix()
      H.expect()
      H.b()
      assert(H.read():match("|2|raw|0|100000$"),H.read())
      w:cancelMix()
      H.expect()
      assert(H.ranges.A.a==10 and H.ranges.A.on==1)
      H.openMix();H.expect()
      H.b();H.expect(nil,nil,"b")
      w:applyMix();H.expect()
      assert(H.item.file=="C:/Lib/B.wav")
    """)
    print("[B] MATCH, TRANS/1 ms, SYNC/remap with MATCH off, KEEP, A, new token, APPLY, idle and takeover")

    p = panel()
    p.rt.execute("""
      local w=H.work
      H.openMix();H.b()
      H.restoreFail=true
      assert(w:cancelMix()==false)
      H.expect(nil,nil,"check")
      local calls=0
      function reaper.MarineDeck_CompareState() calls=calls+1;return H.probe end
      H.probe="?"
      H.canvas.tempTick(200)
      H.probe="1|..."
      H.canvas.tempTick(400)
      H.expect(nil,nil,"check")
      H.project="B"
      H.probe=""
      H.canvas.tempTick(1000)
      H.expect()
      H.expect(nil,nil,"check","A")
      assert(calls==2)
      H.project="A"
      H.trial=nil
      H.canvas.tempTick(1200)
      H.expect()
      H.restoreFail=false
      H.openMix()
      H.restoreFail=true
      H.alignFail=true
      H.b()
      H.expect(nil,"mix","check")
      assert(H.read()=="check|0|0|none|mix|10|12|1|2|none|0|0",H.read())
      H.restoreFail=false
      H.alignFail=nil
      w:cancelMix()
      H.expect()
      H.openMix();H.b()
      H.ps=4
      assert(not w:checkMix())
      H.expect(nil,"pending")
      H.ps=0
      w:compareLoopTick()
      H.expect()
      assert(H.ranges.A.a==1 and H.ranges.A.on==0)
      H.openMix();H.b()
      H.project="B"
      w:sync(2000,true)
      H.expect(nil,nil,nil,"A")
      H.expect()
      assert(H.ranges.A.a==1 and H.ranges.B.a==20)
      H.openMix();H.b()
      H.exit()
      H.expect()
      assert(H.ranges.B.a==20 and H.ranges.B.on==1)
    """)
    print("[project] B check retains unknown, stale and parked token; recording, project switch and atexit")

    p = panel()
    p.rt.execute("""
      local w=H.work
      local seg={a=8.375,b=12.1,num=4}
      function w:liveRegion(v) return v end
      function w:findRegion(v) return v end
      w:loopSection(seg)
      H.expect(nil,"seg")
      assert(H.read():find("|8.375|12.1|1|",1,true),H.read())
      w:setRange(seg.a,seg.b,1,"manual")
      H.expect()
      w:loopSection(seg)
      H.expect()
      w:restoreSectionLoop()
      H.expect()
      H.ranges.A={a=4,b=6,on=0}
      w:loopSection(seg)
      H.ranges.A.on=0
      w:checkSectionLoop()
      H.expect()
      assert(not w.loopTemp and H.ranges.A.a==seg.a)
      H.ranges.A={a=1,b=3,on=0}
      w:loopSection(seg)
      local set=reaper.GetSet_LoopTimeRange2
      function reaper.GetSet_LoopTimeRange2(proj,write,...)
        if write then return end
        return set(proj,write,...)
      end
      w:restoreSectionLoop()
      H.expect(nil,"check")
      H.canvas.tempTick(1e6)
      H.expect(nil,"check")
      reaper.GetSet_LoopTimeRange2=set
      w:restoreSectionLoop()
      H.expect()
      w:loopSection(seg)
      H.ps=4
      H.canvas.cleanup()
      H.expect(nil,"pending")
      H.canvas.tempTick(1e6+1)
      H.expect(nil,"pending")
      H.ps=0
      H.canvas.tempTick(1e6+2)
      H.expect()
      assert(H.ranges.A.a==1 and H.ranges.A.on==0)
    """)
    print("[SEG] original range, identical manual set, repeat takeover, refused restore / ORIG and hidden recording")

    p = panel(True)
    p.rt.execute("""
      local R,s=H.rack()
      local a,b=H.node("Main"),H.node("Wet")
      assert(R.monitor(s,"Main",true,3));H.expect("listen")
      R.monitorTick(s,0,1,0,1)
      H.expect()
      assert(a.wet==0 and b.wet==.82)
      assert(R.monitor(s,"Main",false,3));H.expect("solo")
      b.wet=.43
      R.monitorTick(s,0,0,3,2)
      H.expect()
      assert(a.wet==0 and b.wet==.43)
      a.wet,b.wet=.6,0
      assert(R.monitor(s,"Main",false,3));H.expect()
      assert(R.unlisten(s))
      a.wet,b.wet=0,.82
      assert(R.monitor(s,"Main",false,3));H.expect("solo")
      H.ps=5
      assert(not R.unlisten(s));H.expect("pending")
      local params=H.params
      b.wet=.53
      assert(not R.resumeSolo(4));H.expect("pending")
      b.wet=0
      assert(not R.resumeSolo(5) and H.params==params)
      H.ps=0
      R.resumeSolo(6);H.expect()
      assert(a.wet==0 and b.wet==0 and H.params==params+1)
      b.wet=.82
      assert(R.monitor(s,"Main",true,3));H.expect("listen")
      H.reject="Wet"
      assert(not R.unlisten(s));H.expect("check")
      params=H.params
      H.canvas.tempTick(10)
      H.canvas.tempTick(1e6)
      H.expect("check")
      assert(a.wet==0 and b.wet==0 and H.params==params)
      H.reject=nil
      b.wet=.48
      H.canvas.tempTick(1e6+1)
      H.expect()
      assert(H.params==params and b.wet==.48)
      assert(R.monitor(s,"Main",false,3));H.expect("solo")
      H.auto=3
      assert(not R.unlisten(s));H.expect("pending")
      params=H.params
      a.wet,b.wet=.7,.37
      assert(R.resumeSolo(1e6+2) and not R.pendingSolo)
      H.expect()
      assert(H.params==params)
      H.auto=0
      a.wet,b.wet=0,.48
      local set=reaper.TrackFX_SetParamNormalized
      local n=0
      function reaper.TrackFX_SetParamNormalized(...)
        n=n+1
        local rv=set(...)
        if n==2 then error("setter threw after write") end
        return rv
      end
      assert(not R.monitor(s,"Main",true,3));H.expect()
      assert(a.wet==0 and b.wet==.48 and n==4)
      assert(R.monitor(s,"Main",false,3));H.expect("solo")
      H.ps=5
      H.exit()
      H.expect("check")
      assert(a.wet==.25 and b.wet==0)
    """)
    print("[RACK] press, latch, blur, takeover, no-op, deferred, refusal, throw after write and forced exit")

    p = panel()
    p.set_state(cap=1)
    p.rt.execute("""
      local w=H.work
      local tr=H.tr[1]
      local e={tr=tr,id=tr.ID,index=0}
      local set=reaper.SetMediaTrackInfo_Value
      local function press() H.activity.listen(w,{tracks={e}},e) end
      tr.I_SOLO=0
      press()
      H.expect("track")
      assert(tr.I_SOLO==2)
      tr.I_SOLO=1
      H.activity.checkListen(w)
      H.expect()
      assert(tr.I_SOLO==1 and not w.audition)
      press();H.expect()
      w:endTrackListen()
      assert(tr.I_SOLO==1)
      tr.I_SOLO=0
      press();H.expect("track")
      function reaper.SetMediaTrackInfo_Value() return false end
      w:endTrackListen()
      H.expect("check")
      H.canvas.tempTick(1e6)
      H.expect("check")
      tr.I_SOLO=0
      H.canvas.tempTick(1e6+1)
      H.expect()
      reaper.SetMediaTrackInfo_Value=set
      H.openMix();H.b()
      w:dry(tr);H.expect("dry","mix","b")
      assert(tr.I_FXEN==0)
      tr.I_FXEN=1
      w:dryTick(0,1);H.expect(nil,"mix","b")
      w:dry(tr);H.expect("dry","mix","b")
      function reaper.SetMediaTrackInfo_Value() return false end
      assert(w:wet()==false);H.expect("check","mix","b")
      w:cancelMix();H.expect("check")
      H.canvas.tempTick(1e6+2)
      H.expect("check")
      tr.I_FXEN=1
      H.canvas.tempTick(1e6+3)
      H.expect()
      reaper.SetMediaTrackInfo_Value=set
      reaper.GetMasterTrack=nil
      w:dry(tr)
      H.expect("dry")
      assert(w:wet())
      H.expect()
      tr.I_FXEN=0
      w:dry(tr);H.expect()
      assert(not w.dryState and tr.I_FXEN==0)
    """)
    print("[holds] track SOLO, DRY, manual and refused changes, overlapping B / mix, master GUID fallback")

    p = panel()
    p.rt.execute("""
      local w=H.work
      local set=reaper.GetSetRepeatEx
      function reaper.GetSetRepeatEx(proj,v)
        if v>0 then error("repeat refused") end
        return set(proj,v)
      end
      H.openMix()
      H.expect()
      assert(w.compare.loopBlocked and H.ranges.A.a==1 and H.ranges.A.on==0)
      w:cancelMix()
      reaper.GetSetRepeatEx=set
      H.openMix()
      H.expect(nil,"mix")
      local range=reaper.GetSet_LoopTimeRange2
      function reaper.GetSet_LoopTimeRange2(proj,write,...)
        if write then error("restore refused") end
        return range(proj,write,...)
      end
      w:cancelMix()
      H.expect(nil,"check")
      H.canvas.tempTick(1000)
      H.expect(nil,"check")
      function reaper.GetSetRepeatEx() return nil end
      H.canvas.tempTick(1000.5)
      H.expect(nil,"check")
      reaper.GetSetRepeatEx=set
      H.ranges.A={a=1,b=3,on=0}
      H.canvas.tempTick(1001)
      H.expect()
      reaper.GetSet_LoopTimeRange2=range
      H.openMix();H.b()
      H.canvas.cleanup=function() error("failed shutdown") end
      H.exit()
      H.expect(nil,"check","check")
    """)
    print("[interruption] repeat refusal / rollback, thrown restore, failed cleanup with B and loop")

    p = panel()
    p.rt.execute("""
      local key="tempV1:A:{MASTER-A}"
      local check="none|0|0|check|none|0|0|0|0|none|0|0"
      reaper.SetExtState("MarinePocketStage",key,check,false)
      H.openMix();H.b()
      H.expect("check","mix","b")
      H.work:cancelMix()
      assert(H.read()==check)
      H.openMix();H.b()
      H.ps=4
      H.canvas.cleanup()
      H.expect("check","pending")
      H.ps=0
      local writes=H.loopWrites
      function reaper.GetMasterTrack() return {ID="{REUSED}"} end
      H.canvas.tempTick(3)
      H.expect()
      assert(H.loopWrites==writes and not H.work.parkedLoops)
      assert(reaper.GetExtState("MarinePocketStage",key)==check)
    """)
    print("[identity] inherited check protected, replaced project master at same pointer never written")

    # A second temporary owner must not look like the user's takeover of
    # the first. The second gesture will restore the first unresolved value.
    p, q = panel(), panel(True)
    p.rt.execute("""
      local w=H.work
      H.openMix()
      local set=reaper.GetSet_LoopTimeRange2
      function reaper.GetSet_LoopTimeRange2(proj,write,...)
        if not write then return set(proj,write,...) end
      end
      w:cancelMix()
      H.expect(nil,"check")
      reaper.GetSet_LoopTimeRange2=set
      H.item.D_POSITION=20
      H.openMix()
      assert(H.ranges.A.a==20 and H.ranges.A.b==22)
      H.canvas.tempTick(1)
      H.during=H.read()
      w:cancelMix()
      H.canvas.tempTick(2)
      assert(H.ranges.A.a==10 and H.ranges.A.b==12 and H.ranges.A.on==1)
    """)
    q.rt.execute("""
      local R,s=H.rack()
      assert(R.monitor(s,"Main",false,3))
      H.reject="Wet"
      assert(not R.unlisten(s))
      H.expect("check")
      H.reject=nil
      R.focus(s,"Verb")
      assert(R.monitor(s,"Wet",true,3))
      assert(H.node("Wet").wet==.25)
      H.canvas.tempTick(1)
      H.during=H.read()
      assert(R.unlisten(s))
      H.canvas.tempTick(2)
      assert(H.node("Wet").wet==0)
    """)
    print(f"[second IN MIX] after refusal [10,12,1], during [20,22,1] {p.H.during!r}, "
          f"after [10,12,1] {p.H.read()!r}")
    print(f"[second RACK] after refusal Wet=0, during Wet=.25 {q.H.during!r}, "
          f"after Wet=0 {q.H.read()!r}")
    parked = panel()
    parked.rt.execute("""
      local w=H.work
      H.openMix()
      H.ps=4
      H.canvas.cleanup()
      H.canvas.tempTick(24)
      H.expect(nil,"pending")
      -- Stop and press IN MIX before the parked-loop poll is due.
      H.ps=0
      H.canvas.tempTick(24.01)
      H.item.D_POSITION=20
      H.openMix()
      H.canvas.tempTick(24.12)
      w:cancelMix()
      H.canvas.tempTick(24.25)
      H.after={H.ranges.A.a,H.ranges.A.b,H.ranges.A.on}
    """)
    print(f"[parked] initial [1,3,0], mix 10-12, stopped then mix 20-22, "
          f"released {list(parked.H.after.values())} {parked.H.read()!r}")
    assert list(parked.H.after.values()) == [1, 3, 0] and not parked.H.read()
    p.rt.execute("""
      H.expect(nil,"check")
      H.ranges.A={a=1,b=3,on=0}
      H.canvas.tempTick(3)
      H.expect()
    """)
    q.rt.execute("""
      H.expect("check")
      H.node("Wet").wet=.56
      H.canvas.tempTick(3)
      H.expect()
      assert(H.node("Wet").wet==.56)
    """)
    print("[second gesture] old check survives re-audition, real restoration and takeover still release")

    p = panel()
    p.rt.execute("""
      local w=H.work
      local set=reaper.GetSet_LoopTimeRange2
      function reaper.GetSet_LoopTimeRange2(proj,write,...)
        if not write or not H.refuse then return set(proj,write,...) end
      end
      for i=1,2 do
        H.item.D_POSITION=10*i
        H.openMix()
        H.refuse=true
        w:cancelMix()
        H.refuse=false
        H.canvas.tempTick(i)
        H.expect(nil,"check")
      end
      -- Resolving the most recent refusal must not clear its predecessor.
      H.ranges.A={a=10,b=12,on=1}
      H.canvas.tempTick(3)
      H.canvas.tempTick(4)
      H.expect(nil,"check")
      w.liveRegion=function(_,v) return v end
      w:loopSection({a=32,b=34,num=3})
      H.canvas.tempTick(5)
      H.exit()
      H.expect(nil,"check")
      assert(H.ranges.A.a==10 and H.ranges.A.b==12)
    """)
    print("[stacked refusals] earlier unresolved loop survives second failed restore, SEG and normal exit")

    for manual in (False, True):
        p = panel()
        p.H.manual = manual
        p.rt.execute("""
          local w=H.work
          local seg={a=32,b=34,num=3}
          w.liveRegion=function(_,v) return v end
          function reaper.GetPlayStateEx(proj) return proj=="A" and H.recordA or 0 end
          H.openMix()
          H.ps,H.recordA=4,4
          H.canvas.cleanup()
          H.canvas.tempTick(12)
          H.project,H.ps="B",0
          w:sync(12.01,true)
          w:loopSection(seg)
          H.expect(nil,"seg")
          H.expect(nil,"pending",nil,"A")
          assert(H.ranges.A.a==10)
          w:restoreSectionLoop()
          assert(H.ranges.B.a==20 and H.ranges.B.b==22 and H.ranges.B.on==1)
          H.project,H.recordA="A",0
          if H.manual then H.ranges.A={a=1,b=8,on=0} end
          w:sync(12.02,true)
          w:loopSection(seg)
          H.expect(nil,"seg")
          w:restoreSectionLoop()
          H.expect()
          assert(not w.parkedLoops)
          assert(H.ranges.A.a==1 and H.ranges.A.b==(H.manual and 8 or 3) and H.ranges.A.on==0)
        """)
    print("[tabs] SEG in another tab, immediate SEG after returning, original and manual ranges preserved")

    p = panel()
    p.set_state(cap=1)
    p.rt.execute("""
      local w=H.work
      local a,b=H.tr[1],{ID="b",IP_TRACKNUMBER=2,I_SOLO=0,I_AUTOMODE=0}
      a.I_SOLO,H.tr[2]=0,b
      local s={tracks={{tr=a,id=a.ID,index=0},{tr=b,id=b.ID,index=1}}}
      H.activity.listen(w,s,s.tracks[1])
      local set=reaper.SetMediaTrackInfo_Value
      function reaper.SetMediaTrackInfo_Value() return false end
      w:endTrackListen()
      H.expect("check")
      reaper.SetMediaTrackInfo_Value=set
      H.activity.listen(w,s,s.tracks[2])
      assert(a.I_SOLO==0 and b.I_SOLO==2)
      H.canvas.tempTick(1)
      w:endTrackListen()
      H.canvas.tempTick(2)
      H.expect("check")
      assert(a.I_SOLO==2 and b.I_SOLO==0)
      a.I_SOLO=1
      H.canvas.tempTick(3)
      H.expect()
      assert(a.I_SOLO==1)
    """)
    print("[track SOLO] failed release, switch listener, restore borrowed state and honor manual solo")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp))
    print("Temporary state checks passed")
