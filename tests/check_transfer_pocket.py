"""Drive track-number and FX-name transfers through the assembled pocket deck."""
from contextlib import ExitStack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check_global_search as host
from check_sidechain import MOCK


# The routing mock logs every channel and send write. Add one copyable FX
# and record any keyboard action reaching the transport or selected track.
TRANSFER = """
function reaper.GetResourcePath() return H.root or "." end
H.tr[1].fx=1
function reaper.TrackFX_GetCount(t) return t.fx or 0 end
function reaper.TrackFX_GetFXName(t,i) return true,"VST: Echo (Maker)" end
function reaper.TrackFX_GetFXGUID(t,i) return t.id.."-echo-"..i end
function reaper.TrackFX_GetEnabled() return true end
function reaper.TrackFX_GetOffline() return false end
function reaper.TrackFX_CopyToTrack(src,i,dst,j,move)
  assert(src==H.tr[1] and i==0 and j==(dst.fx or 0) and not move)
  dst.fx=j+1
  H.log[#H.log+1]={op="copy",dest=dst.id}
  H.version=H.version+1
end
function reaper.Main_OnCommand(id) H.log[#H.log+1]={op="command",id=id} end
local set=reaper.SetMediaTrackInfo_Value
function reaper.SetMediaTrackInfo_Value(t,k,v)
  if k~="B_MUTE" then return set(t,k,v) end
  H.log[#H.log+1]={op=k,id=t.id}
  t[k]=v
  return true
end
H.selected={T1=true}
function reaper.SetOnlyTrackSelected(t) H.sel=t;H.selected={[t.id]=true} end
function reaper.SetTrackSelected(t,v) H.selected[t.id]=v or nil end
function reaper.IsTrackSelected(t) return H.selected[t.id] or false end
"""

LEFT, CTRL, SHIFT = 1, 4, 8
ESC, DOWN = 27, 1685026670


class Transfers(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        # Close the preview's script handle before the fixture directory is removed.
        with ExitStack() as stack:
            def open_script(*args, **kw):
                return stack.enter_context(open(*args, **kw))

            stack.enter_context(patch.object(host.gfx, "open", open_script, create=True))
            stack.enter_context(patch.object(host, "MOCK", MOCK + TRANSFER))
            self.p, self.h, self.step, self.point, *_ = host.make_preview(
                tmp.name, (380, 720), single_page=True
            )
        self.work = self.h.work
        self.step()
        self.step()

    def center(self, text):
        for b in self.work.rackText.values():
            if b[1] == text:
                return self.point(b[2] + b[4]/2, b[3] + b[5]/2)
        self.fail((text, [b[1] for b in self.work.rackText.values()]))

    def release(self, xy):
        self.step(*xy)
        self.step()
        self.assertIsNone(self.work.cargo)

    def unchanged(self):
        self.assertEqual([v.op for v in self.h.log.values()], [])
        self.assertEqual(self.h.undo, 0)
        self.assertEqual(self.h.sel.id, "T1")
        self.assertEqual(set(self.h.selected), {"T1"})

    def carry_fx(self):
        self.step(*self.center("Echo"), LEFT)
        self.step(*self.point(60, 300), LEFT)
        xy = self.center("02   BASS")
        self.step(*xy, LEFT)
        self.assertEqual(self.work.dropRow.id, "T2")
        return xy

    def tracks(self):
        xy = self.center("TRACKS")
        self.step(*xy, LEFT)
        self.release(xy)
        return self.center("02"), self.center("BUS A")

    def test_copy_once(self):
        xy = self.carry_fx()
        self.assertTrue(self.center("FX 01   Echo"))  # the chain is covered by the target list
        self.unchanged()
        self.release(xy)
        self.assertEqual([(e.op, e.dest) for e in self.h.log.values()], [("copy", "T2")])
        self.assertEqual(self.h.undo, 1)
        self.assertEqual(self.h.sel.id, "T1")
        self.assertEqual(self.work.resultLeft, 10)
        self.assertEqual(self.work.dropResult.title, "COPIED 01 > 02")
        self.step(*self.point(150, 274))
        self.assertFalse(self.work.resultLeft or self.work.dropResult)

    def test_copy_reordered_under_pointer(self):
        xy = self.carry_fx()
        self.p.rt.execute("""
            H.tr[2],H.tr[3]=H.tr[3],H.tr[2]
            H.tr[2].IP_TRACKNUMBER,H.tr[3].IP_TRACKNUMBER=2,3
            H.version=H.version+1
        """)
        self.release(xy)
        self.unchanged()
        self.assertEqual(self.work.msg, "TARGET CHANGED")

    def test_copy_unseen_destination(self):
        xy = self.carry_fx()
        self.release(self.center("03   BUS A"))
        self.unchanged()
        # A press and a distant release without any destination frame.
        self.step(*self.center("Echo"), LEFT)
        self.release(xy)
        self.unchanged()

    def test_copy_lost_focus(self):
        xy = self.carry_fx()
        self.h.flags = 1
        self.release(xy)
        self.unchanged()

    def test_cancel_over_strip(self):
        self.h.tr[1].D_VOL = .5
        self.carry_fx()
        xy = self.point(720, 233)
        self.p.rt.globals().gfx.mouse_wheel = 120
        self.step(*xy, LEFT)
        self.step(*xy, LEFT | 2)
        self.release(xy)
        self.assertEqual(self.work.msg, "DROP CANCELLED")
        self.assertEqual(self.h.tr[1].D_VOL, .5)
        self.unchanged()

    def test_drag_owns_shortcuts_and_escape(self):
        xy = self.carry_fx()
        for ch in (ord("m"), ord("r"), DOWN):
            self.step(*xy, LEFT, ch=ch)
            self.assertIsNotNone(self.work.cargo)
            self.unchanged()
        self.step(*xy, LEFT, ch=ESC)
        self.assertIsNone(self.work.cargo)
        self.release(xy)
        self.unchanged()

    def test_sidechain_preview(self):
        src, dst = self.tracks()
        self.step(*src, LEFT | CTRL)
        self.step(*dst, LEFT | CTRL)
        self.step(*dst, LEFT)  # Releasing Ctrl/Cmd cannot turn this into a send.
        self.unchanged()
        self.release(dst)
        self.unchanged()
        route = self.work.pageStates.ROUTING_WIDE
        self.assertTrue(route.open and route.plan and not self.work.finderOpen)
        plan = route.plan
        self.assertEqual((plan.kind, plan.srcId, plan.dstId), ("sidechain", "T2", "T3"))
        self.assertEqual((plan.srcChan, plan.dstChan), (0, 2))
        self.assertEqual(self.work.routePlanInfo(self.work, plan).dstPair, "3/4")
        self.assertEqual(self.h.tr[3].I_NCHAN, 2)
        self.step(ch=ESC)
        self.assertIsNone(route.plan)
        self.assertTrue(self.work.finderOpen)
        self.unchanged()

    def test_sidechain_after_plain_send(self):
        src, dst = self.tracks()
        self.h.addSend(2, 3)
        self.step(*src, LEFT | CTRL)
        self.step(*dst, LEFT)
        self.assertFalse(self.work.cargo.shownBlock)
        self.release(dst)
        self.unchanged()
        self.step(dt=.45)
        confirm = self.center("CONFIRM")
        self.step(*confirm, LEFT)
        self.release(confirm)
        self.assertTrue(self.work.finderOpen and self.work.resultLeft)
        self.assertEqual(self.work.dropResult.title, "SENT 02 > 03")
        self.assertIn("CH 3/4", self.work.dropResult.detail)
        self.assertEqual((self.h.undo, self.h.sel.id), (1, "T1"))
        self.step(dt=2)
        self.assertFalse(self.work.dropResult or self.work.resultLeft)

    def test_duplicate_and_cycle_before_release(self):
        src, dst = self.tracks()
        self.h.addSend(2, 3)
        for a, b, reason in ((src, dst, "SEND EXISTS"),
                             (self.center("03"), self.center("02"), "FEEDBACK BLOCKED")):
            self.step(*a, LEFT)
            self.step(*b, LEFT)
            self.assertEqual(self.work.cargo.shownBlock, reason)
            self.release(b)
            self.assertEqual(self.work.dropResult.title, reason)
            self.unchanged()
        self.step(*self.center("03"), LEFT | CTRL)
        self.step(*src, LEFT)
        self.assertEqual(self.work.cargo.shownBlock, "FEEDBACK BLOCKED")
        self.release(src)
        self.assertTrue(self.work.pageStates.ROUTING_WIDE.plan)
        self.step(ch=ESC)
        self.unchanged()

    def test_automation_interlock(self):
        src, dst = self.tracks()
        for target, field, reset in ((self.h, "globalAuto", -1),
                                     (self.h.tr[2], "I_AUTOMODE", 0),
                                     (self.h.tr[3], "I_AUTOMODE", 0)):
            for before in (True, False):
                self.step(*src, LEFT)
                self.step(*dst, LEFT)
                self.assertFalse(self.work.cargo.shownBlock)
                target[field] = 3
                if before:
                    self.step(*dst, LEFT)
                    self.assertEqual(self.work.cargo.shownBlock, "AUTOMATION WRITE")
                    target[field] = reset  # The last displayed target was still blocked.
                self.release(dst)
                self.assertEqual(self.work.dropResult.title, "AUTOMATION WRITE")
                target[field] = reset
                self.unchanged()

    def test_send_requires_previewed_track(self):
        src, dst = self.tracks()
        for modifier in (0, CTRL):
            self.step(*src, LEFT | modifier)
            self.step(*dst, LEFT | modifier)
            self.release(self.center("VOCAL"))
            self.unchanged()
            self.assertTrue(self.work.finderOpen)
            route = self.work.pageStates.ROUTING_WIDE
            self.assertFalse(route and route.plan)

    def test_plain_send(self):
        src, dst = self.tracks()
        self.step(*src, LEFT)
        self.step(*dst, LEFT)
        self.step(*dst, LEFT | CTRL)  # A late modifier must not change the original action.
        self.unchanged()
        self.release(dst)
        self.assertEqual([(e.op, e.src, e.dest) for e in self.h.log.values()],
                         [("createSend", "T2", "T3")])
        self.assertEqual(self.h.undo, 1)
        self.assertEqual(self.h.sel.id, "T1")
        self.assertTrue(self.work.finderOpen)

    def test_no_send_cannot_show_success_or_push_undo(self):
        src, dst = self.tracks()
        self.h.fail.createSend = "noop"
        self.step(*src, LEFT)
        self.step(*dst, LEFT)
        self.release(dst)
        self.unchanged()
        self.assertEqual(len(self.h.tr[2].sends), 0)
        self.assertEqual(self.work.dropResult.title, "SEND FAILED")

    def test_shift_click_number_selects_range(self):
        self.tracks()
        xy = self.center("03")
        self.step(*xy, LEFT | SHIFT)
        self.release(xy)
        self.assertEqual(set(self.h.selected), {"T1", "T2", "T3"})
        self.assertEqual((len(self.h.log), self.h.undo), (0, 0))


if __name__ == "__main__":
    unittest.main()
