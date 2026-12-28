"""Drive expanded ROUTING against a send-accurate REAPER mock.

The mock keeps separate index spaces for sends (category 0), receives
(category -1) and hardware outputs (category 1), mirrors REAPER's send
attributes and rejects writes to receives or hardware. Two sends share the
same source and destination so index identity and protection can be checked.
"""
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_panel
import gfx_preview as gfx

MOCK = r"""
local r=reaper
H={
  project="A", tr={}, prefs={}, version=0, undo=0, undolog={}, writes={}, log={},
  ps=0, globalAuto=-1, sel=nil, projlen=20, pos=0, bpm=120, pkL=0, pkR=0,
  ch=0, response=0, text="", theme="MarinePocketStage.ReaperThemeZip", time=0,
}
local function sendlist(tr,cat)
  if cat==0 then return tr.sends or {} end
  if cat==1 or cat>0 then return tr.hw or {} end
  if cat==-1 then
    local out={}
    for _,t in ipairs(H.tr) do
      if not t.removed and t.sends then
        for _,s in ipairs(t.sends) do
          if s.dest==tr then out[#out+1]={send=s,source=t} end
        end
      end
    end
    return out
  end
  return {}
end
-- Even a send with no visible automation has two readable envelopes in 7.86.
local serial=0
function H.envelopes(s)
  for _,kind in ipairs({"VOL","PAN"}) do
    serial=serial+1
    s[kind]={guid=string.format("{00000000-0000-0000-0000-%012d}",serial)}
  end
end
function r.GetSetEnvelopeInfo_String(env,key,value,write)
  assert(key=="GUID" and value=="" and write==false)
  return env.guid~=nil,env.guid or ""
end
function r.GetTrackNumSends(tr,cat)
  assert(tr and not tr.removed,"GetTrackNumSends on invalid track")
  return #sendlist(tr,cat)
end
function r.GetTrackSendInfo_Value(tr,cat,idx,key)
  assert(tr and not tr.removed,"send read on invalid track")
  local list=sendlist(tr,cat)
  local item=list[idx+1]
  assert(item,string.format("send read out of range cat=%s idx=%s",tostring(cat),tostring(idx)))
  local s=item.send or item
  if key=="P_DESTTRACK" then
    if cat==0 then return s.dest end
    if cat==-1 then return tr end
    return nil
  elseif key=="P_SRCTRACK" then
    if cat==0 then return tr end
    if cat==-1 then return item.source end
    return nil
  elseif key=="B_MUTE" then return s.mute or 0
  elseif key=="D_VOL" then return s.vol
  elseif key=="D_PAN" then return s.pan
  elseif key=="D_PANLAW" then return s.panlaw or 1
  elseif key=="I_SENDMODE" then return s.mode or 0
  elseif key=="I_AUTOMODE" then return s.automode==nil and -1 or s.automode
  elseif key=="I_SRCCHAN" then return s.srcchan or 0
  elseif key=="I_DSTCHAN" then return s.dstchan or 0
  elseif key=="I_MIDIFLAGS" then return s.midi or 0
  elseif key=="I_SLOT_HINT" then return s.slot==nil and -1 or s.slot
  elseif key=="P_ENV:<VOLENV" then return s.VOL
  elseif key=="P_ENV:<PANENV" then return s.PAN
  elseif key=="B_PHASE" then return s.phase or 0
  elseif key=="B_MONO" then return s.mono or 0
  end
  error("unexpected send attribute "..tostring(key).." cat "..tostring(cat))
end
function r.SetTrackSendInfo_Value(tr,cat,idx,key,value)
  assert(tr and not tr.removed,"send write on invalid track")
  assert(cat==0,"write only ordinary sends, got category "..tostring(cat))
  assert(key=="D_VOL" or key=="D_PAN" or key=="B_MUTE" or key=="I_SENDMODE",
    "unexpected send write "..tostring(key))
  local list=tr.sends or {}
  local s=list[idx+1]
  assert(s,string.format("send write out of range idx=%s",tostring(idx)))
  H.writes[#H.writes+1]={tr=tr.id,cat=cat,idx=idx,key=key,value=value,dest=s.dest and s.dest.id}
  if key=="D_VOL" then s.vol=value
  elseif key=="D_PAN" then s.pan=value
  elseif key=="B_MUTE" then s.mute=value
  elseif key=="I_SENDMODE" then s.mode=value end
  H.version=H.version+1
  return true
end
function r.GetTrackSendName(tr,idx)
  if idx>=0 and idx<#(tr.hw or {}) then return true,(tr.hw[idx+1].name or "") end
  return true,""
end
function r.GetTrack(_,i) local t=H.tr[i+1];if t and not t.removed then return t end end
function r.CountTracks() local n=0;for _,t in ipairs(H.tr) do if not t.removed then n=n+1 end end;return n end
function r.GetTrackGUID(t) return t and t.id end
function r.ValidatePtr(p,kind) return p==H.project end
function r.ValidatePtr2(p,t,kind) return t and not t.removed end
function r.GetSelectedTrack() return H.sel end
function r.SetOnlyTrackSelected(t) H.sel=t end
function r.IsTrackSelected(t) return t==H.sel end
function r.SetTrackSelected(t,v) if v then H.sel=t elseif H.sel==t then H.sel=nil end end
function r.SetMixerScroll() end
function r.UpdateArrange() end
function r.UpdateTimeline() end
function r.UpdateItemInProject() end
function r.GetSetMediaTrackInfo_String(t,k,s,set) assert(k=="P_NAME");return true,t.name end
function r.GetMediaTrackInfo_Value(t,k)
  assert(t and not t.removed,"track read on invalid track "..tostring(k))
  if k=="IP_TRACKNUMBER" then return t.IP_TRACKNUMBER or 0 end
  if k=="I_AUTOMODE" then return t.I_AUTOMODE or 0 end
  return t[k] or 0
end
function r.GetPlayState() return H.ps end
function r.GetGlobalAutomationOverride() return H.globalAuto end
function r.Undo_OnStateChangeEx2(p,desc,which,flags)
  H.undo=H.undo+1;H.undolog[#H.undolog+1]=desc
end
function r.EnumProjects() return H.project end
function r.GetProjectStateChangeCount() return H.version end
function r.GetExtState(_,k) if k=="rackLayout" then return H.prefs[k] or "columns" end;return H.prefs[k] or "" end
function r.SetExtState(_,k,v) H.prefs[k]=v end
function r.DeleteExtState(_,k) H.prefs[k]=nil end
function r.GetProjExtState() return 1,"" end
function r.SetProjExtState() H.version=H.version+1 end
function r.MarkProjectDirty() end
function r.GetSet_LoopTimeRange2() return 0,0 end
function r.GetSetRepeatEx() return 0 end
function r.GetCursorPosition() return H.pos end
function r.SetEditCurPos() end
function r.TrackFX_GetCount(t) return 0 end
function r.Track_GetPeakInfo(_,ch) return 0 end
function r.GetMasterTrack() return {master=true} end
function r.GetUserInputs() return true,H.text end
function r.atexit(f) H.exit=f end
function r.GetResourcePath() return "MARINE" end
function r.GetLastColorThemeFile() return H.theme end
function r.file_exists() return true end
function r.OpenColorThemeFile(p) H.theme=p end
function gfx.showmenu(items) H.menu=items;return H.response or 0 end
function H.select(i) H.sel=H.tr[i] end
function H.removeSend(ti,si) table.remove(H.tr[ti].sends,si+1);H.version=H.version+1 end
function H.addSend(ti,destIndex,vol,pan,mute,mode)
  local t=H.tr[ti];t.sends=t.sends or {}
  t.sends[#t.sends+1]={dest=H.tr[destIndex],vol=vol or 1,pan=pan or 0,mute=mute or 0,
    mode=mode or 0,automode=-1,srcchan=0,dstchan=0,midi=0,slot=#t.sends}
  H.envelopes(t.sends[#t.sends])
  H.version=H.version+1
end
local t1={id="T1",name="VOCAL",IP_TRACKNUMBER=1,I_AUTOMODE=0}
local t2={id="T2",name="REVERB A",IP_TRACKNUMBER=2,I_AUTOMODE=0}
local t3={id="T3",name="BUS B",IP_TRACKNUMBER=3,I_AUTOMODE=0}
H.tr={t1,t2,t3}
t1.sends={
  {dest=t2,vol=1.0,pan=0,mute=0,mode=0,automode=-1,srcchan=0,dstchan=0,midi=0,slot=0},
  {dest=t2,vol=0.5,pan=-0.5,mute=1,mode=3,automode=-1,srcchan=0,dstchan=0,midi=0,slot=1},
  {dest=t3,vol=0.25,pan=0.25,mute=0,mode=1,automode=-1,srcchan=0,dstchan=0,midi=0,slot=2},
}
t1.hw={
  {name="OUT 1/2",vol=0.8,pan=-0.25,mute=0,mode=0,automode=-1,srcchan=0,dstchan=0,midi=0,slot=0},
}
t3.sends={
  {dest=t1,vol=0.7,pan=0.1,mute=0,mode=0,automode=-1,srcchan=0,dstchan=0,midi=0,slot=0},
}
for _,t in ipairs(H.tr) do
  for _,s in ipairs(t.sends or {}) do H.envelopes(s) end
end
H.sel=t1
"""


def almost(a, b, tol=1e-5):
    return a is not None and abs(float(a) - float(b)) <= tol


def from_db(db):
    return 10 ** (db / 20.0)


def dbof(v):
    return 20 * math.log10(v)


def exercise(script, ratio, portrait=False):
    platform = "macOS-arm64" if ratio == 2 else "Other"
    mock = MOCK + f"""
function reaper.GetOS() return "{platform}" end
local init=gfx.init
function gfx.init(...) init(...);gfx.ext_retina={ratio} end
"""
    if portrait:
        mock += '\nH.prefs.rackLayout=""\n'
    w, height = (380, 720) if portrait else (1280, 791)
    with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + mock):
        p = gfx.PanelPreview(str(script), scale=1, dock_size=(w * ratio, height * ratio), auto_dock=False)
    h = p.H
    work, fit = h.work, h.fit
    t1, t2, t3 = h.tr[1], h.tr[2], h.tr[3]
    s0, s1, s2 = t1.sends[1], t1.sends[2], t1.sends[3]

    def step(x=0, y=0, cap=0, dt=.08, ch=0):
        a, b = fit.point(fit, x, y)
        p.set_state(mx=a, my=b, cap=cap, ch=ch)
        p.step(dt)
        assert not h.err, h.err

    def click(x, y, cap=1, choice=None):
        if choice is not None:
            h.response = choice
        step(x, y, cap)
        step(x, y, 0)

    def state(name):
        return work.pageState(work, name)

    def wheel(x, y, delta):
        p.rt.globals().gfx.mouse_wheel = delta
        step(x, y, 0)

    step()
    step()
    if portrait:
        def find(label, index=0):
            return [b for b in work.rackText.values() if b[1] == label][index]

        def tap(box):
            click(box[2] + box[4] / 2, box[3] + box[5] / 2)
            step()

        assert fit.sideTabs and work.singlePage
        tap(find("ROUTING"))
        assert fit.parts[len(fit.parts)][3] == 410
        first, mute = find("REVERB A"), find("MUTE")
        assert first[3] + first[5] <= mute[3]
        assert find("02")[2] < first[2] == find("BUS B")[2] and find("OUT 1/2")
        assert not {"<", ">", "RESET"}.intersection(b[1] for b in work.rackText.values())
        # An ordinary send should have an unambiguous meter at rest. It
        # should still reference the inspected send over the display.
        assert find("TO 02  /  TRACK PEAKS") and find("dB")
        step(first[2]+5, first[3]+10)
        assert find("TO 02  /  TRACK PEAKS") and find("SRC 1/2") and find("DST 1/2")
        step(first[2]+5, find("BUS B")[3]+10)
        meter = find("TO 03  /  TRACK PEAKS")
        step(meter[2]+5, meter[3]+8)
        assert find("TO 03  /  TRACK PEAKS") and work.hover == "TRACK TOTALS / NOT SEND LEVELS"
        # Two sidechains can share channel numbers. The peak readout
        # identifies the track under the pointer, including a 3-digit ID.
        t3.IP_TRACKNUMBER = 106
        s0.dstchan = s2.dstchan = 2
        h.version += 1
        work.rackNext = None
        step()
        assert find("106")[2] == find("02")[2] and find("BUS B")[2] == first[2]
        assert find("TO 02  /  TRACK PEAKS")
        step(first[2]+5, find("BUS B")[3]+10)
        assert find("TO 106  /  TRACK PEAKS")
        t3.IP_TRACKNUMBER = 3
        s2.dstchan = 0
        # Channel offsets alone cannot distinguish a stereo aux send from
        # mono, multichannel, reversed and audio-disabled mappings.
        for src, dst, text, hint, meter in (
            (0, 2, "SC 3/4", "SRC 1/2 > DST 3/4 / FX RACK / RIGHT-CLICK FX NAME", True),
            (0, 3, "1/2 > 4/5", "SRC 1/2 > DST 4/5 / CHECK PINS IN REAPER", False),
            (2, 0, "3/4 > 1/2", "SRC 3/4 > DST 1/2", False),
            (2, 4, "3/4 > 5/6", "SRC 3/4 > DST 5/6 / FX RACK / RIGHT-CLICK FX NAME", True),
            (1024, 1026, "1 > 3", "SRC 1 > DST 3", False),
            (0, 1026, "1/2 > 3", "SRC 1/2 > DST 3", False),
            (2048, 2, "1-4 > 3-6", "SRC 1-4 > DST 3-6", False),
            (-1, 2, "NO AUDIO", "NO AUDIO", False),
        ):
            s0.srcchan, s0.dstchan = float(src), float(dst)
            h.version += 1
            work.rackNext = None
            step(first[2]+5, first[3]+10)
            name, mapping = find("REVERB A"), find(text)
            assert mapping[3] == name[3] and name[2]+name[4] <= mapping[2]
            assert work.hover == "GO TO TARGET / " + hint, (work.hover, hint)
            labels = {b[1] for b in work.rackText.values()}
            assert ("TO 02  /  TRACK PEAKS" in labels) == meter
            if not meter:
                assert not any("TRACK PEAKS" in text for text in labels)
            assert ("SC 3/4" in labels) == (text == "SC 3/4")
        s0.srcchan = s0.dstchan = 0
        # A receive row names its source, but mapping order stays source > target.
        recv = t3.sends[1]
        recv.srcchan, recv.dstchan = 4, 0
        h.version += 1
        work.rackNext = None
        step()
        assert find("5/6 > 1/2")[3] == find("IN")[3]
        recv.srcchan, recv.dstchan = 0, 4
        h.version += 1
        work.rackNext = None
        step(first[2]+5, find("IN")[3]+10)
        assert find("SC 5/6")[3] == find("IN")[3]
        assert work.hover == "GO TO SOURCE / SRC 1/2 > DST 5/6 / THIS TRACK FX RACK / RIGHT-CLICK FX NAME"
        recv.dstchan = 0
        h.version += 1
        work.rackNext = None
        step()
        # Scrolling the name above a fader must not move the fader.
        level_x = mute[2] - 88
        wheel(level_x, first[3] + 12, 120)
        assert h.undo == 0 and len(h.writes) == 0
        wheel(level_x, mute[3] + 12, -120)
        assert h.undo == 1 and s0.vol < 1 and s1.vol == .5
        tap(find("MUTE", 1))
        assert s0.mute == s1.mute == 0 and h.undo == 2
        assert h.writes[2].idx == 1 and h.writes[2].key == "B_MUTE"
        tap(first)
        assert h.sel.id == "T2" and h.undo == 2
        assert find("01") and find("VOCAL")
        print("OK", ratio, "x portrait routing, distinct rows, name, level, mute and jump")
        return
    assert fit.rackH >= 105 and fit.rectW >= 926

    W = fit.rectW
    open_x, open_y = W - 40, 273
    # The compact header must keep its search and clear targets intact.
    click(open_x, open_y)
    wide = state("ROUTING_WIDE")
    assert wide.open
    click(W - 50, 276)
    assert not wide.open
    click(open_x, open_y)
    assert wide.open
    step()

    edge2 = min(370, max(250, math.floor(W * .265)))
    cx = edge2
    cw = W - 4 - edge2 - 6
    ch = fit.rackH
    available = ch - 76
    rows = max(1, min(60, available // 38))
    rowH = min(42, available // rows)
    assert 5 <= rows
    right = W - 10
    panX = right - 2 - (86 + 126 + 44 + 62 + 18)
    volX = panX + 86 + 6
    muteX = volX + 126 + 6
    modeX = muteX + 44 + 6
    nameX = cx + 42
    nameW = panX - 8 - nameX
    assert nameW > 40

    def rowy(i):
        return 326 + i * rowH + rowH // 2

    def volx(frac):
        return volX + int(round(frac * 78))

    def panx(frac):
        return panX + int(round(frac * 56))

    # Drag volume on row 0. One gesture, many frames, exactly one undo.
    u, w = h.undo, len(h.writes)
    step(volx(.5), rowy(0), 1)
    assert abs(dbof(s0.vol) - (-18)) < 1.0
    assert h.undo == u and len(h.writes) == w + 1
    step(volx(.5), rowy(0), 1)
    assert len(h.writes) == w + 1
    step(volx(.25), rowy(0), 1)
    assert abs(dbof(s0.vol) - (-33)) < 1.0
    step(volx(.25), rowy(0), 0)
    assert h.undo == u + 1
    assert h.tr[1].sends[2].vol == 0.5 and h.tr[1].sends[2].pan == -0.5
    assert h.tr[1].sends[2].mute == 1 and h.tr[1].sends[2].mode == 3
    assert h.sel.id == "T1"

    # Drag pan on row 1; the duplicate send to the same destination is untouched.
    u = h.undo
    step(panx(.75), rowy(1), 1)
    assert almost(h.tr[1].sends[2].pan, 0.5, 0.05)
    step(panx(.75), rowy(1), 1)
    step(panx(.5), rowy(1), 1)
    assert almost(h.tr[1].sends[2].pan, 0, 1e-6)
    step(panx(.5), rowy(1), 0)
    assert h.undo == u + 1
    assert h.tr[1].sends[1].pan == 0

    # Wheel changes are individual undo steps, and never scroll the list away.
    u = h.undo
    old = h.tr[1].sends[1].vol
    db = dbof(old)
    wheel(volx(.2), rowy(0), 120)
    assert almost(h.tr[1].sends[1].vol, from_db(db + 0.5), 1e-4)
    assert h.undo == u + 1
    wheel(volx(.2), rowy(0), -120)
    assert almost(h.tr[1].sends[1].vol, old, 1e-4)
    assert h.undo == u + 2
    wheel(panx(.5), rowy(1), -120)
    assert almost(h.tr[1].sends[2].pan, -0.05, 1e-6)
    assert h.undo == u + 3
    wheel(panx(.5), rowy(1), 120)
    assert almost(h.tr[1].sends[2].pan, 0, 1e-6)
    assert h.undo == u + 4
    wheel(panx(.5), rowy(1), 120)
    assert almost(h.tr[1].sends[2].pan, 0.05, 1e-6)
    assert h.undo == u + 5

    # Mute and pre/post-fader mode target only this send index.
    u = h.undo
    click(muteX + 22, rowy(0))
    assert h.tr[1].sends[1].mute == 1 and h.tr[1].sends[2].mute == 1
    assert h.undo == u + 1
    click(muteX + 22, rowy(0))
    assert h.tr[1].sends[1].mute == 0 and h.undo == u + 2

    u = h.undo
    click(modeX + 31, rowy(0))
    assert h.tr[1].sends[1].mode == 3 and h.tr[1].sends[2].mode == 3
    assert h.undo == u + 1
    click(modeX + 31, rowy(0))
    assert h.tr[1].sends[1].mode == 0 and h.undo == u + 2
    # Right-click menu keeps the full REAPER send mode available.
    click(modeX + 31, rowy(0), cap=2, choice=3)
    assert h.tr[1].sends[1].mode == 1 and h.undo == u + 3
    click(modeX + 31, rowy(0), cap=2, choice=1)
    assert h.tr[1].sends[1].mode == 0 and h.undo == u + 4
    h.response = 0

    # Right-click resets bars to 0 dB / center, one undo each.
    u = h.undo
    step(volX + 10, rowy(0), 2)
    step(volX + 10, rowy(0), 0)
    assert h.tr[1].sends[1].vol == 1 and h.undo == u + 1
    step(panX + 10, rowy(1), 2)
    step(panX + 10, rowy(1), 0)
    assert h.tr[1].sends[2].pan == 0 and h.undo == u + 2

    # Clicking the track name jumps independently from the parameter controls.
    u, w = h.undo, len(h.writes)
    click(nameX + nameW // 2, rowy(0))
    assert h.sel.id == "T2" and h.undo == u and len(h.writes) == w
    assert h.tr[1].sends[1].vol == 1 and h.tr[1].sends[2].vol == 0.5
    p.rt.execute("H.sel=H.tr[1]")
    step()
    assert h.sel.id == "T1"

    # Rows 3 and 4 are the receive and hardware output: view only.
    u, w = h.undo, len(h.writes)
    click(panX + 20, rowy(3))
    click(volX + 20, rowy(4))
    click(nameX + 20, rowy(4))
    assert h.sel.id == "T1" and h.undo == u and len(h.writes) == w
    click(nameX + 20, rowy(3))
    assert h.sel.id == "T3" and h.undo == u and len(h.writes) == w
    p.rt.execute("H.sel=H.tr[1]")
    step()
    # Expanded filters only change the list; they never touch a send.
    u, w = h.undo, len(h.writes)
    click(cx + 53, 307, choice=4)
    assert wide.kind == "HW" and h.undo == u and len(h.writes) == w
    click(cx + 413, 277)
    assert wide.kind is None and wide.query == ""
    h.response = 0
    step()

    # Esc restores the drag start value and never closes the deck.
    u = h.undo
    orig = h.tr[1].sends[1].vol
    step(volx(.75), rowy(0), 1)
    assert not almost(h.tr[1].sends[1].vol, orig)
    step(volx(.25), rowy(0), 1)
    assert not almost(h.tr[1].sends[1].vol, orig)
    step(volx(.25), rowy(0), 1, ch=27)
    assert almost(h.tr[1].sends[1].vol, orig) and h.undo == u and not h.quit
    step(volx(.25), rowy(0), 0)
    assert almost(h.tr[1].sends[1].vol, orig) and h.undo == u

    # A protected drag stops at the last authorized result. Only that real
    # change gets an undo point. Recovery and button-up must stay inert.
    def interrupted(recording, takeover=False):
        u, w, orig = h.undo, len(h.writes), s0.vol
        step(volx(.5), rowy(0), 1)
        step(volx(.25), rowy(0), 1)
        actual = s0.vol
        assert not almost(actual, orig) and len(h.writes) == w + 2 and h.undo == u
        if recording:
            h.ps = 4
        else:
            t1.I_AUTOMODE = 3
        step(volx(.25), rowy(0), 1)
        reason = "SEND KEPT / RECORDING" if recording else "SEND KEPT / AUTO WRITE"
        assert s0.vol == actual and len(h.writes) == w + 2 and work.msg == reason
        assert h.undo == u + 1 and h.undolog[h.undo] == "MARINE - Send volume"
        assert work.routingDrag is None
        step(volx(.75), rowy(0), 1)
        assert s0.vol == actual and len(h.writes) == w + 2 and h.undo == u + 1
        if takeover:
            # A second controller changes the same property while still protected.
            s0.vol, h.version = .3125, h.version + 1
            step(volx(.5), rowy(0), 1)
            assert s0.vol == .3125 and len(h.writes) == w + 2 and h.undo == u + 1
        h.ps, t1.I_AUTOMODE = 0, 0
        step(volx(.25), rowy(0), 0)
        assert s0.vol == (.3125 if takeover else actual)
        assert len(h.writes) == w + 2 and h.undo == u + 1
        # A new, explicitly authorized right-click starts the next test at unity.
        click(volx(.25), rowy(0), 2)
        assert s0.vol == 1 and len(h.writes) == w + 3 and h.undo == u + 2

    # Recording blocks every write.
    u, w = h.undo, len(h.writes)
    h.ps = 4
    step(volx(.5), rowy(0))
    assert work.hover == "RECORDING" and not work.routingDrag
    step(volx(.5), rowy(0), 1)
    step(volx(.25), rowy(0), 1)
    step(volx(.25), rowy(0), 0)
    assert h.tr[1].sends[1].vol == 1 and h.undo == u and len(h.writes) == w
    assert work.msg == "RECORDING"
    click(muteX + 22, rowy(0))
    click(modeX + 31, rowy(0))
    assert h.tr[1].sends[1].mute == 0 and h.tr[1].sends[1].mode == 0
    assert h.undo == u and len(h.writes) == w and work.msg == "RECORDING"
    h.ps = 0
    step()

    interrupted(recording=True)
    interrupted(recording=True, takeover=True)

    # Touch, write, latch and a global write override all block writes.
    for mode in (2, 3, 4):
        h.tr[1].I_AUTOMODE = mode
        step(muteX + 22, rowy(0))
        assert work.hover == "AUTOMATION WRITE"
        u, w = h.undo, len(h.writes)
        step(volx(.5), rowy(0), 1)
        step(volx(.25), rowy(0), 1)
        step(volx(.25), rowy(0), 0)
        click(muteX + 22, rowy(0))
        click(modeX + 31, rowy(0))
        assert h.tr[1].sends[1].vol == 1 and h.tr[1].sends[1].mute == 0 and h.tr[1].sends[1].mode == 0
        assert h.undo == u and len(h.writes) == w and work.msg == "AUTOMATION WRITE", mode
    h.tr[1].I_AUTOMODE = 0
    h.globalAuto = 3
    step()
    u, w = h.undo, len(h.writes)
    click(muteX + 22, rowy(0))
    step(volx(.5), rowy(0), 1)
    step(volx(.25), rowy(0), 0)
    assert h.tr[1].sends[1].vol == 1 and h.tr[1].sends[1].mute == 0
    assert h.undo == u and len(h.writes) == w and work.msg == "AUTOMATION WRITE"
    h.globalAuto = -1
    step()
    # A send-specific write mode also blocks.
    h.tr[1].sends[1].automode = 3
    step()
    u, w = h.undo, len(h.writes)
    click(muteX + 22, rowy(0))
    assert h.tr[1].sends[1].mute == 0 and h.undo == u and len(h.writes) == w
    assert work.msg == "AUTOMATION WRITE"
    h.tr[1].sends[1].automode = -1
    step()
    interrupted(recording=False)
    interrupted(recording=False, takeover=True)

    # Switching tracks mid-drag restores the source send and never touches the new track.
    u = h.undo
    orig = h.tr[1].sends[1].vol
    step(volx(.5), rowy(0), 1)
    step(volx(.75), rowy(0), 1)
    assert not almost(h.tr[1].sends[1].vol, orig)
    p.rt.execute("H.sel=H.tr[2];H.version=H.version+1")
    step(volx(.75), rowy(0), 1)
    assert almost(h.tr[1].sends[1].vol, orig) and h.undo == u and work.msg == "TRACK CHANGED"
    assert len(t2.sends or {}) == 0
    step(volx(.75), rowy(0), 0)
    assert almost(h.tr[1].sends[1].vol, orig) and h.undo == u
    p.rt.execute("H.sel=H.tr[1]")
    step()

    # Deleting the dragged send invalidates its index: never write to the next send.
    orig2 = h.tr[1].sends[3].vol
    u = h.undo
    step(volx(.75), rowy(1), 1)
    step(volx(.25), rowy(1), 1)
    assert not almost(h.tr[1].sends[2].vol, 0.5)
    p.rt.execute("H.removeSend(1,1)")
    assert len(h.tr[1].sends) == 2
    w = len(h.writes)
    step(volx(.25), rowy(1), 1)
    assert work.msg == "SEND CHANGED" and h.undo == u and len(h.writes) == w
    assert almost(h.tr[1].sends[2].vol, orig2)
    step(volx(.25), rowy(1), 0)
    assert almost(h.tr[1].sends[2].vol, orig2) and h.undo == u

    # Read-only values replace the rails during recording. Their former
    # hit boxes must then scroll the list just like the rest of the row.
    for _ in range(rows):
        h.addSend(1, 2)
    h.ps = 4
    step()
    assert wide.offsets[2] == 0
    wheel(volx(.25) - 16, rowy(0), -120)
    assert wide.offsets[2] == 1 and len(h.writes) == w and h.undo == u
    wheel(panx(.5) - 16, rowy(0), 120)
    assert wide.offsets[2] == 0 and len(h.writes) == w and h.undo == u
    # A protected send can scroll an editable send under the pointer.
    # Never let that second row consume the same wheel event as an edit.
    h.ps = 0
    h.tr[1].sends[1].automode = 3
    step()
    for x in (volx(.25), panx(.5)):
        wheel(x - 16, rowy(0), -120)
        assert wide.offsets[2] == 1 and len(h.writes) == w and h.undo == u
        wheel(nameX + 10, rowy(0), 120)
        assert wide.offsets[2] == 0 and len(h.writes) == w and h.undo == u

    print("OK", "Retina" if ratio == 2 else "1x",
          "expand, send vol/pan/mute/mode, duplicate sends, undo, Esc, recording, automation, track/send protection")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        entry = "last_draw = reaper.time_precise()\nloop()"
        script = Path(tmp) / build_panel.SCRIPT
        code = build_panel.assemble().replace(entry, "_G.H.work,_G.H.fit=work,fit\n" + entry)
        script.write_text(code, encoding="utf-8")
        for ratio in (1, 2):
            exercise(script, ratio, portrait=True)
            exercise(script, ratio)
