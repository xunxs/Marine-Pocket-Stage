"""Regression tests for the channel strip at real dock coordinates."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import math
import unittest

from check_pocket_top import PROBE, HOST, build_panel, gfx

MOCK = HOST + r"""
H.master={ID="master",IP_TRACKNUMBER=-1,B_MUTE=0}
H.auto=-1
H.changes,H.undoCount={},0
for _,t in ipairs(H.tracks) do t.D_PAN=0;t.I_PANMODE=3 end
function reaper.GetMasterTrack() return H.master end
function reaper.GetGlobalAutomationOverride() return H.auto end
function reaper.GetTrackUIPan(t) return true,t.D_PAN,0,H.effectivePan or t.I_PANMODE end
function reaper.SetMediaTrackInfo_Value(t,k,v)
  assert(t.ID)
  H.changes[#H.changes+1]={t.ID,k,v}
  if H.takeover then
    -- Another controller won. A second setter would overwrite that value.
    t[k],H.takeover=H.takeover,nil
    return false
  end
  if H.reject then return false end
  if H.noop then return true end
  t[k]=v
  H.version=H.version+1
  if H.failedAfter then H.failedAfter=nil;return false end
  return true
end
function reaper.Undo_OnStateChangeEx2(proj,s)
  assert(proj==0 or proj==H.project)
  H.undoCount=H.undoCount+1
  H.undoLabel=s
end
"""
STATE = """
;(function(H)
H.readVU=function() return vuL,vuR,pkL,pkR,clipL,clipR end
H.controls.mute,H.controls.solo,H.controls.arm=C_TR_MUTE,C_TR_SOLO,C_TR_ARM
function H.startListen()
  local t=H.tracks[2]
  t.I_SOLO=2
  work.audition={proj=work.proj,track={tr=t,id=t.ID},start=reaper.time_precise(),focus=2,
                 changes={{tr=t,id=t.ID,old=0,applied=2}}}
end
local hint=work.deckHint
function work:deckHint(s,...) H.hint=s;return hint(self,s,...) end
end)(_G.H)
"""
# Selecting a track can change the revision without creating an undo entry.
# Distinct entries can also have the same timestamp.
HISTORY = r"""
function reaper.Undo_GetCurEntry(p) return H.undoCount+1 end
function reaper.Undo_GetNumEntries(p) return H.undoCount+2 end
function reaper.Undo_GetEntryTime(p,i) return 12345 end
function reaper.Undo_IsEntryAltTree(p,i) return 0 end
"""

TABS = r"""
local r=reaper
local b={ID="other",IP_TRACKNUMBER=1,name="Other",D_VOL=.45,D_PAN=.2,I_PANMODE=3}
local tracks={A=H.tracks,B={b}}
local function project(p) return (not p or p==0) and H.project or p end
function H.switch(tab,closed)
  H.project,H.tracks,H.closed=tab,tracks[tab],closed
end
function r.EnumProjects(i)
  if i==-1 then return H.project end
  if i==0 then return "B" end
  if i==1 and not H.closed then return "A" end
end
function r.ValidatePtr(p,kind) return p=="B" or p=="A" and not H.closed end
function r.ValidatePtr2(p,t,kind)
  if kind=="ReaProject*" then return r.ValidatePtr(t,kind) end
  return t and t.ID and tracks[project(p)][t.IP_TRACKNUMBER]==t
end
function r.CountTracks(p) return #tracks[project(p)] end
function r.GetTrack(p,i) return tracks[project(p)][i+1] end
function r.GetProjectStateChangeCount(p) return project(p)=="A" and H.version or 0 end
function r.GetPlayStateEx(p) return H.project=="B" and project(p)=="A" and H.oldTransport or 0 end
function r.GetPlayState() return r.GetPlayStateEx(0) end
function r.Undo_OnStateChangeEx2(p,label)
  if project(p)~="A" or H.closed then H.badUndo=true;error("undo on wrong or closed project") end
  H.undoCount,H.undoLabel,H.undoProject=H.undoCount+1,label,project(p)
end
"""
LEFT, RIGHT, CTRL, SHIFT = 1, 2, 4, 8


class Strip(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        script = root / build_panel.SCRIPT
        start = "last_draw = reaper.time_precise()\nloop()"
        script.write_text(build_panel.assemble().replace(start, PROBE + STATE + start), encoding="utf8")
        with patch.object(gfx, "MOCK_LUA", gfx.MOCK_LUA + MOCK):
            self.p = gfx.PanelPreview(str(script), scale=1, auto_dock=False, dock_size=(380, 720))
        self.h = h = self.p.H
        h.root, h.pkL, h.pkR = str(root), 0, 0
        self.t, self.w, self.b = h.tracks[1], h.work, h.controls
        self.step()
        self.step()

    def step(self, xy=(-12, -12), cap=0, key=0, wh=0, dt=.06):
        self.p.rt.globals().gfx.mouse_wheel = wh
        self.p.set_state(mx=xy[0], my=xy[1], cap=cap, ch=key)
        self.p.step(dt)
        self.assertFalse(self.h.err or self.h.quit, self.h.err)

    def point(self, x, y):
        return self.h.fit.point(self.h.fit, x, y)

    def hit(self, b, f=.5):
        return self.point(b.x + b.w*f, b.y+b.h/2)

    def click(self, xy, cap=LEFT):
        self.step(xy, cap)
        self.step(xy)

    def thumb(self):
        b = self.b.vol
        v = self.t.D_VOL
        n = min(1, max(0, (20*math.log10(v)+48)/60)) if v else 0
        x = max(5, min(b.w-5, 3+math.floor((b.w-6)*n+.5)))
        return self.point(b.x+x, b.y+b.h/2)

    def test_shared_undo_tap_drag_and_wheel(self):
        # Call the same primitive as the live MCP Action between real deck
        # frames. A later tick must not write, restore or record undo again.
        for control, attr, label in [(self.b.vol, "D_VOL", "volume"), (self.b.pan, "D_PAN", "pan")]:
            pt = self.hit(control, .26)
            for kind in ("first-tap", "second-held", "drag", "wheel"):
                count = self.h.undoCount
                self.t[attr] = 1 if attr == "D_VOL" else 0
                if kind == "wheel":
                    self.step(pt, wh=-120)
                elif kind == "drag":
                    self.step(pt, LEFT)
                    self.step((pt[0]+6, pt[1]), LEFT)
                else:
                    self.click(pt)
                    if kind == "second-held":
                        self.step(pt, LEFT)
                value = self.t[attr]
                writes = len(self.h.changes)
                self.assertEqual(self.h.undoCount, count)
                self.assertTrue(self.h.prefs["stripUndo:A"])
                for _ in range(2):
                    self.w.writeModel.finishStripUndo(self.h.project)
                self.assertFalse(self.h.prefs["stripUndo:A"])
                self.assertEqual(self.h.undoLabel, "MARINE - Track " + label)
                self.assertEqual(self.h.undoCount, count+1)
                if kind in ("drag", "second-held"):
                    self.step((pt[0]+20, pt[1]), LEFT)
                self.step(pt)
                self.step(dt=.55)
                self.assertEqual((self.t[attr], len(self.h.changes), self.h.undoCount), (value, writes, count+1))
                self.assertFalse(self.w.mixDrag or self.w.mixWheel or self.w.mixTap)

    def test_double_reset_coalesces_jump_but_not_following_drag(self):
        for control, attr, default, start in ((self.b.vol, "D_VOL", 1, .55), (self.b.pan, "D_PAN", 0, .61)):
            pt = self.hit(control, .25)
            for first in (default, start):
                self.t[attr] = first
                count = self.h.undoCount
                self.click(pt)
                self.assertNotEqual(self.t[attr], first)
                self.click(pt)
                self.step(dt=.55)
                self.assertEqual(self.t[attr], default)
                self.assertEqual(self.h.undoCount, count + int(first != default))
                self.assertFalse(self.h.prefs["stripUndo:A"])
            count = self.h.undoCount
            self.click(pt)
            first = self.t[attr]
            self.step(pt, LEFT)
            self.step((pt[0]+12, pt[1]))
            self.assertNotEqual(first, self.t[attr])
            self.assertEqual(self.h.undoCount, count+2)
            self.assertFalse(self.h.prefs["stripUndo:A"])

    def test_failed_write_cannot_claim_a_different_readback(self):
        for b, attr, default in ((self.b.vol, "D_VOL", 1), (self.b.pan, "D_PAN", 0)):
            for after_jump in (False, True):
                with self.subTest(field=attr, after_jump=after_jump):
                    self.t[attr] = default
                    point = self.hit(b, .37)
                    count = self.h.undoCount
                    if after_jump:
                        self.step(point, LEFT)
                        self.assertTrue(self.w.mixDrag and self.h.prefs["stripUndo:A"])
                        point = (point[0]+9, point[1])
                    writes = len(self.h.changes)
                    self.h.takeover = .87
                    self.step(point, LEFT)
                    self.step(point)
                    self.step(dt=.55)
                    self.assertIsNone(self.h.takeover)
                    self.assertNotEqual(self.h.changes[writes+1][3], .87)
                    self.assertEqual((self.t[attr], len(self.h.changes), self.h.undoCount), (.87, writes+1, count))
                    self.assertFalse(self.w.mixDrag or self.h.prefs["stripUndo:A"])

    def test_failed_setter_with_exact_readback_needs_restore_or_undo(self):
        for b, attr, start, label in ((self.b.vol, "D_VOL", .72, "volume"), (self.b.pan, "D_PAN", .35, "pan")):
            for action in ("jump", "wheel", "reset"):
                with self.subTest(field=attr, action=action):
                    self.t[attr] = start
                    xy = self.hit(b, .37)
                    count, writes = self.h.undoCount, len(self.h.changes)
                    self.h.failedAfter = True
                    if action == "wheel":
                        self.step(xy, wh=120)
                    else:
                        self.click(xy, LEFT if action == "jump" else RIGHT)
                    self.step(dt=.55)
                    self.assertIsNone(self.h.failedAfter)
                    requested = self.h.changes[writes+1][3]
                    self.assertNotEqual(requested, start)
                    self.assertFalse(self.w.mixDrag or self.w.mixTap or self.w.mixWheel or self.h.prefs["stripUndo:A"])
                    if action == "jump" and self.t[attr] == start:
                        self.assertEqual((len(self.h.changes), self.h.undoCount), (writes+2, count))
                        self.assertEqual(self.h.changes[writes+2][3], start)
                    else:
                        self.assertEqual((self.t[attr], len(self.h.changes), self.h.undoCount),
                                         (requested, writes+1, count+1))
                        self.assertEqual(self.h.undoLabel, "MARINE - Track " + label)

    def test_batch_must_recheck_the_pending_strip_owner(self):
        self.p.rt.execute(HISTORY)
        for b, attr, default in ((self.b.vol, "D_VOL", 1), (self.b.pan, "D_PAN", 0)):
            for change in ("external", "tiny", "identity", "pointer", "history"):
                with self.subTest(field=attr, change=change):
                    self.t[attr], self.t.ID = default, "tr1"
                    xy = self.hit(b, .37)
                    self.step(xy, LEFT)
                    self.assertTrue(self.w.mixDrag and self.h.prefs["stripUndo:A"])
                    writes, revision = len(self.h.changes), self.h.version
                    if change == "identity":
                        self.t.ID = "reused"
                    elif change == "pointer":
                        self.p.rt.execute("""
                          local copy={}
                          for k,v in pairs(H.tracks[1]) do copy[k]=v end
                          H.tracks[1]=copy
                        """)
                    elif change == "history":
                        self.p.rt.globals().reaper.Undo_OnStateChangeEx2("A", "manual")
                    elif change == "tiny":
                        self.t[attr] = math.nextafter(self.t[attr], math.inf)
                    else:
                        self.t[attr] = .87
                    before, count = self.t[attr], self.h.undoCount
                    self.assertEqual(self.h.version, revision)
                    # The batch can see the marker before the next local tick.
                    self.w.writeModel.finishStripUndo("A")
                    self.w.writeModel.finishStripUndo("A")
                    taken = self.h.undoCount
                    self.step((xy[0]+12, xy[1]), LEFT)
                    self.step(xy)
                    self.step(dt=.55)
                    live = self.h.tracks[1][attr]
                    self.h.tracks[1] = self.t
                    self.assertEqual((taken, self.h.undoCount), (count, count))
                    self.assertEqual((len(self.h.changes), self.t[attr], live), (writes, before, before))
                    self.assertFalse(self.w.mixDrag or self.h.prefs["stripUndo:A"])

    def test_selection_revision_is_not_an_external_write(self):
        self.p.rt.execute(HISTORY)
        for b, attr, default, label in ((self.b.vol, "D_VOL", 1, "volume"), (self.b.pan, "D_PAN", 0, "pan")):
            for kind in ("first-tap", "second-held", "wheel", "drag", "batch"):
                with self.subTest(field=attr, kind=kind):
                    self.t[attr], self.h.sel = default, 1
                    self.step(dt=.55)
                    count = self.h.undoCount
                    xy = self.hit(b, .26)
                    if kind == "wheel":
                        self.step(xy, wh=-120)
                    elif kind == "drag":
                        self.step(xy, LEFT)
                    else:
                        self.click(xy)
                        if kind == "second-held":
                            self.step(xy, LEFT)
                            self.assertTrue(self.w.mixDrag.reset)
                    applied, writes = self.t[attr], len(self.h.changes)
                    self.assertTrue(self.h.prefs["stripUndo:A"])
                    self.assertNotEqual(applied, default)
                    self.h.sel, self.h.version = 2, self.h.version+1
                    if kind == "batch":
                        self.w.writeModel.finishStripUndo("A")
                        taken = self.h.undoCount
                    self.step(xy, LEFT if kind in ("second-held", "drag") else 0)
                    self.step(xy)
                    self.step(dt=.55)
                    if kind == "batch":
                        self.assertEqual(taken, count+1)
                    self.assertEqual(self.h.tracks[2][attr], default)
                    self.assertFalse(self.w.mixDrag or self.w.mixTap or self.w.mixWheel or self.h.prefs["stripUndo:A"])
                    if kind == "drag":
                        # A target change cancels an active drag on this tab.
                        self.assertEqual((self.t[attr], len(self.h.changes), self.h.undoCount),
                                         (default, writes+1, count))
                    else:
                        self.assertEqual((self.t[attr], len(self.h.changes), self.h.undoCount),
                                         (applied, writes, count+1))
                        self.assertEqual(self.h.undoLabel, "MARINE - Track " + label)

    def test_switch_tab_never_restores_into_an_inactive_project(self):
        self.p.rt.execute(HISTORY + TABS)
        for event, attr in (("tab", "D_VOL"), ("idle", "D_PAN"), ("escape", "D_PAN"),
                            ("taken", "D_VOL"), ("closed", "D_PAN"), ("exit", "D_VOL")):
            with self.subTest(event=event):
                self.h.switch("A", False)
                self.step(dt=.55)
                self.t.D_VOL, self.t.D_PAN = 1, 0
                xy = self.hit(self.b.vol if attr == "D_VOL" else self.b.pan, .37)
                self.step(xy, LEFT)
                self.assertTrue(self.w.mixDrag and self.h.prefs["stripUndo:A"])
                if event == "taken":
                    self.t[attr] = .87
                applied, writes, count = self.t[attr], len(self.h.changes), self.h.undoCount
                self.h.oldTransport = 0 if event == "idle" else 5
                self.h.switch("B", event == "closed")
                if event == "exit":
                    self.h.exit()
                else:
                    self.step(xy, LEFT, key=27 if event == "escape" else 0)
                    self.step(xy)
                    self.step(dt=.55)
                self.assertFalse(self.h.badUndo or self.w.mixDrag or self.h.prefs["stripUndo:A"] or self.h.prefs["stripUndo:B"])
                self.assertEqual((self.h.tracks[1].D_VOL, self.h.tracks[1].D_PAN), (.45, .2))
                self.assertEqual((self.t[attr], len(self.h.changes)), (applied, writes))
                changed = event not in ("taken", "closed")
                self.assertEqual(self.h.undoCount, count + int(changed))
                if changed:
                    label = "volume" if attr == "D_VOL" else "pan"
                    self.assertEqual((self.h.undoProject, self.h.undoLabel), ("A", "MARINE - Track " + label))

    def test_grab_and_hold_never_write(self):
        for v in (1, .3172, .0002, 0, 10**.6):
            self.t.D_VOL = v
            self.step(dt=.5)
            x, y = self.thumb()
            for dx in (0, 1, -1, 0, 0, 0):
                self.step((x+dx, y), LEFT)
            self.step((x, y))
            self.assertEqual(self.t.D_VOL, v)
        self.t.D_PAN = .87
        self.click(self.hit(self.b.pan))
        self.assertEqual(self.t.D_PAN, .87)
        self.assertEqual((len(self.h.changes), self.h.undoCount), (0, 0))

    def test_one_edit_no_wheel_or_key_bleed_and_fast_second_drag(self):
        start, middle = self.hit(self.b.vol, .3), self.hit(self.b.vol, .42)
        self.step(start, LEFT)
        for _ in range(6):
            self.step(start, LEFT, wh=120)
        self.assertEqual(len(self.h.changes), 1)
        for key in (ord("r"), ord("M"), 32, 1685026670):
            self.step(self.hit(self.b.pan), LEFT, key=key, wh=120)
        self.assertEqual((self.t.B_MUTE, self.t.D_PAN, len(self.h.clicks), self.h.sel), (0, 0, 0, 1))
        self.step(middle, LEFT)
        self.step(middle)
        self.assertEqual(self.h.undoCount, 1)
        self.step(self.hit(self.b.vol, .56), LEFT)
        self.assertGreater(self.t.D_VOL, .12)
        self.assertLess(self.t.D_VOL, .4)
        self.step(self.hit(self.b.vol, .7), LEFT)
        self.step(self.hit(self.b.vol, .7))
        self.assertEqual(self.h.undoCount, 2)

    def test_fine_toggle_does_not_jump(self):
        x, y = self.thumb()
        self.step((x, y), LEFT)
        self.step((x-10, y), LEFT)
        first = 20*math.log10(self.t.D_VOL)
        self.step((x-10, y), LEFT | SHIFT)
        self.assertAlmostEqual(20*math.log10(self.t.D_VOL), first)
        self.step((x-20, y), LEFT | SHIFT)
        self.assertAlmostEqual(20*math.log10(self.t.D_VOL), first*1.1, places=5)
        self.assertIn("FINE", self.h.hint)
        self.step((x-20, y), LEFT)
        self.assertAlmostEqual(20*math.log10(self.t.D_VOL), first*1.1, places=5)
        self.step((x-20, y))
        self.assertEqual(self.h.undoCount, 1)

    def test_release_motion_is_a_drag_even_after_a_tap(self):
        self.t.D_VOL = .1
        x, y = self.thumb()
        self.click((x, y))
        self.step((x, y), LEFT)
        width = self.w.mixDrag.width
        self.step((x+20, y))
        self.assertAlmostEqual(20*math.log10(self.t.D_VOL), -20+60*20/width)
        self.assertIsNone(self.w.mixTap)
        self.assertEqual(self.h.undoCount, 1)

        self.t.D_PAN = .65
        x, y = self.hit(self.b.pan)
        self.click((x, y))
        self.step((x, y), LEFT)
        width = self.w.mixDrag.width
        self.step((x-6, y))
        self.assertAlmostEqual(self.t.D_PAN, .65-2*6/width)
        self.assertEqual(self.h.undoCount, 2)

    def test_last_segment_uses_last_held_precision(self):
        for held, released, factor in ((SHIFT, 0, .1), (0, SHIFT, 1)):
            self.t.D_VOL = .1
            x, y = self.thumb()
            self.step((x, y), LEFT | held)
            width = self.w.mixDrag.width
            self.step((x+8, y), LEFT | held)
            self.step((x+20, y), released)
            self.assertAlmostEqual(20*math.log10(self.t.D_VOL), -20+60*20/width*factor)
        self.assertEqual(self.h.undoCount, 2)

    def test_release_motion_respects_cancellation_and_ownership(self):
        for why in ("escape", "outside", "blur", "target", "write", "external", "resize"):
            x, y = self.thumb()
            self.step((x, y), LEFT)
            if why == "blur":
                self.h.flags = 1
            elif why == "target":
                self.h.sel = 2
            elif why == "write":
                self.h.auto = 3
            elif why == "external":
                self.t.D_VOL = .87
            elif why == "resize":
                self.p.dock_size = (558, 410)
                self.p.resize(*self.p.dock_size)
            self.step((-1 if why == "outside" else x-20, y), key=27 if why == "escape" else 0)
            self.assertIsNone(self.w.mixDrag)
            self.assertEqual(self.t.D_VOL, .87 if why == "external" else 1, why)
            self.assertEqual((len(self.h.changes), self.h.undoCount), (0, 0), why)
            self.h.flags, self.h.sel, self.h.auto, self.t.D_VOL = 7, 1, -1, 1
            self.step()

    def test_cancel_and_interruption(self):
        xy = self.hit(self.b.vol, .37)
        for why in ("escape", "right", "blur", "target", "resize"):
            self.step(xy, LEFT)
            self.assertLess(self.t.D_VOL, 1)
            if why == "blur":
                self.h.flags = 1
            if why == "target":
                self.h.sel = 2
            if why == "resize":
                self.p.dock_size = (558, 410)
                self.p.resize(*self.p.dock_size)
            self.step(xy, RIGHT if why == "right" else LEFT, 27 if why == "escape" else 0)
            self.assertIsNone(self.w.mixDrag)
            self.assertEqual(self.t.D_VOL, 1, why)
            self.h.flags, self.h.sel = 7, 1
            self.step()
            self.assertEqual(self.h.undoCount, 0)
            self.assertEqual(self.h.tracks[2].D_VOL, 1)

    def test_external_edit_is_not_ours_and_failed_restore_is_reported(self):
        xy = self.hit(self.b.vol, .37)
        self.step(xy, LEFT)
        self.t.D_VOL = .87
        self.step(self.hit(self.b.vol, .9), LEFT)
        self.step()
        self.assertEqual(self.t.D_VOL, .87)
        self.assertEqual(self.h.undoCount, 0)
        self.step(xy, LEFT)
        self.h.noop = True
        self.step(xy, LEFT, 27)
        self.step()
        self.assertIn("CHECK", self.w.msg)
        self.assertEqual(self.h.undoCount, 1)

    def test_noop_and_unsafe_modes(self):
        xy = self.hit(self.b.vol, .27)
        self.h.noop = True
        self.click(xy)
        self.assertIn("FAILED", self.w.msg)
        self.h.noop = False
        count = len(self.h.changes)
        for local, global_, rec in ((3, -1, 0), (0, 2, 0), (4, -1, 0), (0, -1, 5)):
            self.t.I_AUTOMODE, self.h.auto, self.h.ps = local, global_, rec
            self.click(xy)
            self.step(self.hit(self.b.pan), wh=120)
            self.step(key=ord("M"))
            self.assertEqual(len(self.h.changes), count)
            self.assertEqual(self.h.undoCount, 0)
        self.h.ps, self.h.auto, self.t.I_AUTOMODE = 0, 0, 3
        self.click(xy)
        self.assertLess(self.t.D_VOL, .1)
        self.step(dt=.5)
        self.assertEqual(self.h.undoCount, 1)

    def test_mid_drag_write_guard_and_dual_pan(self):
        self.step(self.hit(self.b.vol, .5), LEFT)
        last = self.t.D_VOL
        self.h.auto = 3
        self.step(self.hit(self.b.vol, .7), LEFT)
        self.step()
        self.assertEqual((self.t.D_VOL, len(self.h.changes)), (last, 1))
        self.assertIsNone(self.w.mixDrag)
        self.assertEqual(self.h.undoCount, 1)
        self.h.auto, self.t.I_PANMODE = -1, 6
        for mode in (6, -1):
            self.t.I_PANMODE, self.h.effectivePan = mode, 6
            self.click(self.hit(self.b.pan, .1))
            self.step(self.hit(self.b.pan), wh=120)
            self.assertEqual(self.t.D_PAN, 0)
            self.assertIn("DUAL", self.w.msg)
        self.assertEqual(len(self.h.changes), 1)

    def test_wheel_resolution_low_levels_undo_and_reset(self):
        self.t.D_VOL = 10**(-72/20)
        for cap, delta in ((0,.5),(SHIFT,2),(CTRL,.1)):
            start = 20*math.log10(self.t.D_VOL)
            self.step(self.thumb(), cap, wh=120)
            self.assertAlmostEqual(20*math.log10(self.t.D_VOL), start+delta)
        self.step(dt=.5)
        self.assertEqual(self.h.undoCount, 1)
        self.step(self.hit(self.b.pan), CTRL, wh=120)
        self.assertAlmostEqual(self.t.D_PAN, .01)
        self.step(dt=.5)
        self.assertEqual(self.h.undoCount, 2)
        self.click(self.thumb(), RIGHT)
        self.assertEqual(self.t.D_VOL, 1)
        self.t.D_PAN = -.74
        self.click(self.hit(self.b.pan))
        self.click(self.hit(self.b.pan))
        self.assertEqual(self.t.D_PAN, 0)
        self.step(dt=.5)
        self.assertEqual(self.h.undoCount, 4)

    def test_wheel_leaving_strip_ends_undo_before_next_control(self):
        self.step(self.thumb(), CTRL, wh=-120)
        self.step(self.thumb(), CTRL, wh=-120)
        self.assertEqual(self.h.undoCount, 0)
        self.assertAlmostEqual(20*math.log10(self.t.D_VOL), -.2)
        self.step((105, 500), wh=-120)
        self.assertEqual(self.h.undoCount, 1)
        self.assertFalse(self.w.mixWheel)

    def test_wheel_round_trip_at_or_beyond_the_scale(self):
        for db, direction in ((-48.1, 1), (-48, 1), (13, -1), (12.2, -1)):
            with self.subTest(db=db):
                self.t.D_VOL = 10**(db/20)
                xy = self.thumb()
                self.step(xy, wh=120*direction)
                self.assertAlmostEqual(20*math.log10(self.t.D_VOL), db+.5*direction)
                self.step(xy, wh=-120*direction)
                self.step(dt=.5)
                self.assertAlmostEqual(self.t.D_VOL, 10**(db/20))
                self.assertEqual(self.h.undoCount, 0)
        self.t.D_VOL = 0
        self.step(self.thumb(), wh=120)
        self.assertAlmostEqual(20*math.log10(self.t.D_VOL), -47.5)
        self.step(self.thumb(), wh=-120)
        self.step(dt=.5)
        self.assertEqual((self.t.D_VOL, self.h.undoCount), (0, 0))

    def test_master_reset_and_meter_decay(self):
        self.h.pkL, self.h.pkR = 1.1, .9
        self.step()
        self.h.pkL = 10**(-.1/20)
        self.step(dt=.08)
        self.assertAlmostEqual(self.h.readVU()[0], -.1)
        self.h.pkL, self.h.pkR = 0, 0
        self.click(self.point(359, 198))
        self.assertEqual(self.h.master.B_MUTE, 0)
        self.assertEqual(self.h.readVU()[2:], (-99, -99, False, False))
        self.click(self.point(238, 198))
        self.assertEqual(self.h.master.B_MUTE, 1)
        self.assertEqual(self.h.undoCount, 1)
        self.click(self.point(238, 198))
        self.assertEqual(self.h.master.B_MUTE, 0)
        self.h.ps = 5
        self.click(self.point(238, 198))
        self.assertEqual(self.h.master.B_MUTE, 0)

    def test_held_listen_key_cannot_reach_deck(self):
        for code in (ord("m"), ord("S"), ord("R"), 32, 27):
            self.h.startListen()
            self.assertIsNotNone(self.w.audition)
            self.step(cap=LEFT, key=code)
            self.step()
            self.assertIsNone(self.w.audition)
            self.assertEqual((self.t.I_SOLO, self.t.B_MUTE, len(self.h.clicks)), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
