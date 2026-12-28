"""Compact monitor and cueing gestures, with a live assembled panel and no user data."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from check_pocket_top import HOST, PROBE, build_panel, gfx

MOCK = HOST + r"""
local r=reaper
H.tracks[1].fx,H.tracks[2].fx=5,5
H.cursor,H.loopA,H.loopB,H.rep=5.55,32,40,1
H.off,H.auto,H.loops,H.undos={},-1,0,0
H.action="MARINE - Send volume"
function r.EnumProjects() return H.project,[[C:\Projects\Mix Final.rpp]] end
function r.GetCursorPosition() return H.cursor end
function r.SetEditCurPos(t) H.cursor=t;H.jumped=true end
function r.TimeMap2_timeToBeats(_,t) return t%2*2,math.floor(t/2),4,t*2,4 end
function r.TimeMap2_beatsToTime(_,b,i) return i*2+b*.5 end
function r.TimeMap_GetMeasureInfo(_,i) return i*2 end
function r.TimeMap_GetTimeSigAtTime() return 4,4,120 end
function r.GetSet_LoopTimeRange2(_,write,loop,a,b)
  assert(loop)
  if write then
    H.loops=H.loops+1
    if not H.refuseRange then H.loopA,H.loopB=a,b end
  end
  return H.loopA,H.loopB
end
function r.GetSetRepeatEx(_,on) if on>=0 and not H.refuseRep then H.rep=on end;return H.rep end
function r.GetToggleCommandState(cmd) return cmd==1068 and H.rep or 0 end
function r.GetGlobalAutomationOverride() return H.auto end
function r.EnumProjectMarkers3(_,idx)
  if idx==0 then return 1,true,4,10,H.name or "Chorus",1,0 end
  if idx==1 then return 1,true,12,20,"Bridge",2,0 end
  if idx==2 then return 1,true,24,28,"Vox",3,0 end
  if idx==3 then return 1,true,30,36,"Tail",4,0 end
  return 0
end
function r.Undo_CanUndo2() return H.action end
function r.Undo_OnStateChangeEx2() H.undos=H.undos+1 end
function r.TrackFX_GetEnabled(t,i) return not H.off[t.ID..i] end
function r.TrackFX_GetFXGUID(t,i) return t.ID..":"..(H.guid or i) end
function r.TrackFX_SetEnabled(t,i,v)
  if H.refuse then return false end
  H.writes=H.writes+1;H.off[t.ID..i]=not v
end
local write=r.SetMediaTrackInfo_Value
function r.SetMediaTrackInfo_Value(t,k,v)
  if H.refuse then return false end
  if k=="I_FXEN" and v==1 and H.retry then
    H.attempts=(H.attempts or 0)+1
    if H.attempts==1 then return false end
  end
  write(t,k,v);return true
end
function r.kbd_getTextFromCmd(n) if n==999 then return "View: FX" end return "" end
function gfx.showmenu(t) H.menu=t;return H.choice or 0 end
function r.GetUserInputs() return not H.cancel,"New label" end
function r.PromptForAction(mode) H.picker=mode;return H.pick or 0 end
"""
TAP = r"""
;(function()
  local key=work.key
  function work:key(x,y,w,h,s,style,tip,off,...)
    if y<260 and s~="" then _G.H.controls[s]={x=x,y=y,w=w,h=h,style=style,tip=tip,off=off} end
    return key(self,x,y,w,h,s,style,tip,off,...)
  end
  local emit=fit.printLegends
  function fit:printLegends() _G.H.letters=self.legends;return emit(self) end
end)()
"""


class Monitor(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        testfile = Path(tmp.name) / build_panel.SCRIPT
        start = "last_draw = reaper.time_precise()\nloop()"
        testfile.write_text(build_panel.assemble().replace(start, PROBE + TAP + start), encoding="utf8")
        with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
            self.p = gfx.PanelPreview(str(testfile), scale=1, dock_size=(380, 720), auto_dock=False)
        self.h = h = self.p.H
        h.root = tmp.name
        self.t, self.w, self.fit, self.k = h.tracks[1], h.work, h.fit, h.controls
        self.step()
        self.step()

    def step(self, xy=(-15, -15), cap=0, key=0, wheel=0, dt=.08):
        self.p.rt.globals().gfx.mouse_wheel = wheel
        self.p.set_state(mx=xy[0], my=xy[1], cap=cap, ch=key)
        self.p.step(dt)
        self.assertFalse(self.h.err or self.h.quit, self.h.err)

    def xy(self, x, y):
        return self.fit.point(self.fit, x, y)

    def center(self, key):
        b = self.k[key] if isinstance(key, str) else key
        return self.xy(b.x + b.w / 2, b.y + b.h / 2)

    def click(self, key, cap=1):
        xy = key if isinstance(key, tuple) else self.center(key)
        self.step(xy, cap)
        self.step(xy)
        self.step()

    def labels(self):
        return [b[1] for b in self.h.letters.values()]

    def test_recording_cancels_seek_until_release(self):
        for size, x, y in [((380, 720), 709, 144), ((660, 462), 315, 172)]:
            with self.subTest(size=size):
                self.p.dockstate = int(size[0] < 660)
                self.p.resize(*size)
                self.step()
                self.step()
                a, b = self.xy(x, y), self.xy(x + 107, y)
                self.h.ps, self.h.jumped = 5, False
                self.click(a)
                self.assertFalse(self.h.jumped)
                if self.fit.pocket:
                    self.step(a)
                    self.assertIn("REC LOCK", self.labels())
                self.h.ps = 0
                self.step(a, 1)
                self.assertTrue(self.h.jumped)
                at = self.h.cursor
                for state in (5, 6, 0):
                    self.h.ps = state
                    self.step(b, 1)
                    self.assertEqual(self.h.cursor, at)
                self.step(b)
                self.click(b)
                self.assertGreater(self.h.cursor, at)

    def test_folded_space_matches_play_key(self):
        self.fit.setFocus(self.fit, True)
        self.p.resize(340, 250)
        self.step()
        self.step()
        self.assertTrue(self.fit.focused)
        for state, action in [(0, 1007), (1, 1008), (2, 1007), (5, 1008), (6, 1007)]:
            self.h.ps = state
            self.click(self.xy(25, 12))
            self.step(key=32)
            self.assertEqual(list(self.h.clicks.values())[-2:], [action, action])
            if state & 4:
                badge = next(b for b in self.h.letters.values() if b[1] == "REC")
                self.assertGreaterEqual(badge[4], 17)

    def test_dry_release_capture(self):
        self.click("FX")
        xy = self.center("DRY")
        for ch in (ord("m"), ord("s"), ord("r"), 32, 27):
            self.step(xy, 1)
            self.assertEqual(self.t.I_FXEN, 0)
            self.step(xy, 1, ch)
            self.assertEqual(self.t.I_FXEN, 1)
            self.assertFalse(self.w.dryState)
            self.step(self.center(self.k.workflow[4]), 3)
            self.step()
            self.assertFalse(self.t.B_MUTE or self.t.I_SOLO or len(self.h.clicks))

    def test_dry_rejects_both_buttons_before_writing(self):
        self.click("FX")
        xy = self.center("DRY")
        self.step(xy, 3)
        self.assertFalse(self.w.dryState)
        self.step(xy, 1)
        self.step(xy)
        self.assertEqual((self.t.I_FXEN, self.h.writes), (1, 0))
        self.click(xy)
        self.assertEqual((self.t.I_FXEN, self.h.writes), (1, 2))

    def test_dry_blur_outside_timeout_and_change(self):
        self.click("FX")
        xy = self.center("DRY")
        for why in ("blur", "outside", "timeout", "selection", "right", "record"):
            self.step(xy, 1)
            self.assertTrue(self.w.dryState)
            if why == "blur":
                self.h.flags = 1
            if why == "selection":
                self.h.sel = 2
            if why == "record":
                self.h.ps = 5
            self.step((-1, -1) if why == "outside" else xy, 3 if why == "right" else 1,
                      dt=8.2 if why == "timeout" else .08)
            self.assertEqual(self.t.I_FXEN, 1, why)
            self.assertFalse(self.w.dryState)
            self.h.flags, self.h.sel, self.h.ps = 7, 1, 0
            self.step()

    def test_dry_failure_and_external_restore(self):
        self.click("FX")
        xy = self.center("DRY")
        self.h.refuse = True
        self.step(xy, 1)
        self.assertFalse(self.w.dryState)
        self.h.refuse = False
        self.step()
        self.t.I_FXEN = 0
        self.click(xy)
        self.assertEqual(self.h.writes, 0)
        self.t.I_FXEN = 1
        self.step()
        self.step(xy, 1)
        self.t.I_FXEN = 1
        self.step(xy, 1)
        self.assertFalse(self.w.dryState)
        self.step()
        self.assertEqual(self.h.writes, 1)

    def test_restore_dry_rechecks_after_single_refusal(self):
        self.click("FX")
        self.h.retry = True
        self.click("DRY")
        self.assertEqual((self.t.I_FXEN, self.h.attempts), (1, 2))
        self.assertFalse(self.w.dryState)

    def test_quick_fx_uses_previous_visible_identity(self):
        self.click("FX")
        xy = self.xy(270, 204)
        self.step(xy)
        self.assertIn("01  FX0", self.w.hover)
        self.h.guid = "other"
        self.click(xy, 2)
        self.assertEqual(self.w.msg, "FX CHANGED")
        self.assertFalse(self.h.writes)
        self.h.guid = None
        self.step()
        self.h.sel = 2
        self.click(xy, 2)
        self.assertEqual(self.w.msg, "TRACK CHANGED")
        self.assertFalse(self.h.writes)
        self.click(xy, 2)
        self.assertTrue(self.h.off.tr20)
        self.assertFalse(self.h.off.tr10)

    def test_quick_fx_rejects_click_when_last_page_disappears(self):
        self.click("FX")
        self.click(">")
        xy = self.xy(270, 204)
        self.step(xy)
        self.assertIn("04  FX3", self.w.hover)
        self.t.fx = 3  # Native undo removes both FX on the visible page.
        self.click(xy, 2)
        self.assertEqual(self.w.msg, "FX CHANGED")
        self.assertEqual((self.h.writes, self.h.undos), (0, 0))
        self.step(xy)
        self.assertIn("01  FX0", self.w.hover)
        self.click(xy, 2)
        self.assertTrue(self.h.off.tr10)
        self.assertEqual((self.h.writes, self.h.undos), (1, 1))

    def test_quick_fx_does_not_target_a_reflowed_or_new_slot(self):
        self.t.fx = 8
        self.p.resize(1150, 694)
        self.step()
        self.click("FX")
        self.click(">")
        state = self.w.pageStates.FX
        self.assertEqual((state.page, state.per), (1, 4))
        self.p.resize(380, 720)
        self.click((34, 150), 2)  # First press while redrawing four cells as three.
        self.assertEqual((state.page, state.per), (1, 3))
        self.assertEqual((self.h.writes, self.h.undos), (0, 0))
        self.p.resize(1150, 694)
        self.step()
        self.assertEqual((state.page, state.per), (1, 4))
        self.p.resize(380, 720)
        self.step()
        self.click(self.xy(270, 204), 2)
        self.assertTrue(self.h.off.tr13)
        self.click(">")
        self.assertEqual(state.page, 2)
        self.t.fx = 9
        self.click(self.xy(440, 204), 2)
        self.assertEqual(self.h.writes, 1)
        self.click(self.xy(440, 204), 2)
        self.assertTrue(self.h.off.tr18)
        self.p.resize(1150, 694)
        self.step()
        self.assertEqual((state.page, state.per), (1, 4))

    def test_bypass_confirmed_and_write_safe(self):
        self.h.refuse = True
        self.assertFalse(self.w.fx(self.w, self.t, 0, "bypass", "tr1:0"))
        self.assertEqual(self.h.undos, 0)
        self.h.refuse = False
        self.h.auto = 3
        self.assertFalse(self.w.fx(self.w, self.t, 0, "bypass", "tr1:0"))
        self.assertEqual(self.w.msg, "AUTOMATION WRITE")
        self.h.auto = -1
        self.assertTrue(self.w.fx(self.w, self.t, 0, "bypass", "tr1:0"))
        self.assertTrue(self.h.off.tr10)
        self.assertEqual(self.h.undos, 1)

    def test_section_audition_preserves_manual_back(self):
        self.click("LOOP")
        self.click("2")
        self.assertEqual((self.h.loopA, self.h.loopB), (4, 8))
        prev = self.h.ext.A["loop.prev"]
        self.click("SEG")
        self.assertEqual((self.h.loopA, self.h.loopB), (4, 10))
        self.h.cursor = 13
        self.click("SEG")
        self.assertEqual((self.h.loopA, self.h.loopB), (12, 20))
        self.click("ORIG")
        self.assertEqual((self.h.loopA, self.h.loopB), (4, 8))
        self.assertEqual(self.h.ext.A["loop.prev"], prev)
        self.click("BACK")
        self.assertEqual((self.h.loopA, self.h.loopB, self.h.rep), (32, 40, 1))

    def test_manual_range_takes_ownership_of_identical_section(self):
        self.click("LOOP")
        self.h.cursor = 12
        self.click("SEG")
        self.assertTrue(self.w.loopTemp)
        self.click("4")
        self.assertFalse(self.w.loopTemp)
        self.click("MARK")
        self.click("VU")
        self.assertEqual((self.h.loopA, self.h.loopB), (12, 20))
        self.click("LOOP")
        self.click("BACK")
        self.assertEqual((self.h.loopA, self.h.loopB), (32, 40))

    def test_range_restoration_failure_is_not_a_write_loop(self):
        self.click("LOOP")
        self.click("SEG")
        self.h.refuseRange = True
        self.click("VU")
        count = self.h.loops
        for _ in range(6):
            self.step()
        self.assertTrue(self.w.loopTemp.failed)
        self.assertEqual(self.h.loops, count)
        self.h.refuseRange = False
        self.click("LOOP")
        self.click("ORIG")
        self.assertEqual((self.h.loopA, self.h.loopB), (32, 40))

    def test_changed_region_does_not_move_the_cursor_or_loop(self):
        v = self.w.regions[1]
        self.h.name = "Bridge"
        self.w.gotoSection(self.w, v)
        self.assertEqual(self.w.msg, "SECTION CHANGED")
        self.w.loopSection(self.w, v)
        self.assertEqual(self.w.msg, "SECTION CHANGED")
        self.assertFalse(self.h.jumped or self.h.loops or self.w.loopTemp)

    def test_favorite_uses_focus_and_distinguishes_duplicates(self):
        self.click("FAV")
        h = self.h
        h.tracks[1].name = h.tracks[2].name = "Vox"
        h.selection[2] = True
        self.w.navFirst, self.w.navFocus = h.tracks[1], h.tracks[2]
        h.choice = 1
        self.w.favorite(self.w, 1, True)
        self.assertEqual(h.ext.A["fav.1"], "tr2")
        self.w.pin(self.w, h.tracks[2])
        self.w.favorite(self.w, 2, True)
        self.assertEqual(h.ext.A["fav.2"], "tr1")
        self.step(dt=.45)
        self.assertTrue({"#01", "#02"}.issubset(self.labels()), self.labels())
        self.step(self.xy(250, 205))
        self.assertIn("#02 Vox", self.w.hover)
        self.assertEqual(h.sel, 1)

    def test_slot_menu_never_runs_the_bound_action(self):
        self.click("USER")
        for choice, cancel, title in [(0, False, "FX"), (2, False, "New label"),
                                      (2, True, "FX"), (3, False, "")]:
            self.w.saveSlot(self.w, 1, "999", "FX")
            self.h.choice, self.h.cancel = choice, cancel
            self.step()
            self.click(self.xy(252, 205), 2)
            self.assertEqual(self.w.slots[1].label, title)
            self.assertFalse(self.h.clicks[1] or self.w.picker or self.w.pending)
        self.w.saveSlot(self.w, 1, "999", "FX")
        self.h.choice = 0  # Dismiss an ordinary secondary press.
        self.step()
        for cap in (3, 1, 0, 2, 3, 0):
            self.step(self.xy(252, 205), cap)
        self.assertFalse(self.h.clicks[1] or self.w.picker)
        self.click(self.xy(252, 205))
        self.assertEqual(list(self.h.clicks.values()), [999])
        self.h.choice = 1
        self.click(self.xy(252, 205), 2)
        self.assertEqual(self.w.picker, 1)
        self.assertEqual(list(self.h.clicks.values()), [999])

    def test_loop_rejection_keeps_back_and_repeat(self):
        self.click("LOOP")
        self.h.refuseRange = True
        self.h.rep = 0
        self.click("SEG")
        self.assertFalse(self.w.loopTemp)
        self.assertEqual((self.h.loopA, self.h.loopB, self.h.rep), (32, 40, 0))
        self.assertIsNone(self.h.ext.A["loop.prev"])
        self.assertIn("LOOP", self.w.msg)
        self.h.refuseRange, self.h.refuseRep = False, True
        self.click("4")
        self.assertEqual((self.h.loopA, self.h.loopB, self.h.rep), (32, 40, 0))
        self.assertIsNone(self.h.ext.A["loop.prev"])

    def test_next_region_follows_page_without_recording(self):
        self.click("MARK")
        self.click("RGN 4")
        self.h.cursor = 13
        self.click("NEXT")
        self.assertEqual(self.h.cursor, 24)
        self.assertEqual(self.w.pageStates.MARK.rpage, 1)
        self.click("PREV")
        self.assertEqual((self.h.cursor, self.w.pageStates.MARK.rpage), (12, 0))
        self.assertFalse(self.h.writes or self.h.loops or self.h.undos)

    def test_undo_preview_and_empty_history(self):
        undo = self.center(self.k.workflow[3])
        self.step(undo)
        self.assertIn("Send volume", self.labels())
        self.assertFalse(self.h.clicks[1])
        self.h.action = None
        self.click(undo)
        self.assertFalse(self.h.clicks[1])
        self.h.action = "Toggle track mute"
        self.click(undo)
        self.assertEqual(list(self.h.clicks.values()), [40029])

    def test_undo_cannot_hit_an_action_that_changed_under_the_pointer(self):
        undo = self.center(self.k.workflow[3])
        self.step(undo)
        self.h.action = "Delete track"
        self.click(undo)
        self.assertFalse(self.h.clicks[1])
        self.assertEqual(self.w.msg, "UNDO CHANGED")
        self.click(undo)
        self.assertEqual(list(self.h.clicks.values()), [40029])

    def test_beat_range_and_return_preview(self):
        h = self.h
        self.assertIn("B17-20", self.labels())
        wing = self.xy(874, 53)
        self.step(wing)
        self.assertIn("LOOP 00:32.00", self.labels())
        self.assertFalse(h.jumped)
        self.click(wing)
        self.assertEqual(h.cursor, 32)
        h.loopB = 36.25
        self.step()
        self.assertIn("4.25S", self.labels())
        h.loopB = h.loopA
        self.step()
        self.assertIn("EMPTY", self.labels())
        h.rep = 0
        self.step()
        self.assertNotIn("EMPTY", self.labels())
        self.assertFalse(h.loops or h.writes)

    def test_badge_scroll_does_not_change_signature(self):
        # A wheel bump over a passive loop readout must not insert a tempo event.
        self.p.rt.execute("function reaper.SetTempoTimeSigMarker(...) H.meterEdit=true;return true end")
        self.step(self.xy(816, 42), wheel=120)
        self.assertFalse(self.h.meterEdit)
        self.step(self.xy(740, 42), wheel=120)
        self.assertTrue(self.h.meterEdit)


if __name__ == "__main__":
    unittest.main()
