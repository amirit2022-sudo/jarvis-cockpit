import unittest
from unittest.mock import patch

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from gui.overlays import CursorPipOverlay


class FakePointer:
    easeInOutQuad = object()
    FAILSAFE_POINTS = []

    def __init__(self, *, miss=False):
        self.current = (20, 30)
        self.miss = miss
        self.moves = []
        self.clicks = []

    def position(self):
        return self.current

    def moveTo(self, x, y, duration=0, tween=None):
        self.moves.append((x, y, duration, tween))
        if not self.miss:
            self.current = (x, y)

    def click(self, **kwargs):
        self.clicks.append((self.current, kwargs))


class CursorFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_blue_glow_tracks_native_cursor_without_duplicate_pointer(self):
        overlay = CursorPipOverlay()
        overlay.setGeometry(0, 0, 120, 100)
        overlay._glow_until = 10.0 + overlay.GLOW_S
        image = QImage(120, 100, QImage.Format.Format_ARGB32)
        image.fill(0)

        with patch("gui.overlays.QCursor.pos", return_value=QPoint(30, 30)), \
                patch("gui.overlays.time.monotonic", return_value=10.0):
            overlay.render(image)

        blue_glow = image.pixelColor(38, 42)
        pointer_area = image.pixelColor(34, 42)
        self.assertGreater(blue_glow.blue(), blue_glow.red())
        self.assertGreater(pointer_area.blue(), pointer_area.red())
        overlay.close()

    def test_movement_restarts_glow_fade(self):
        overlay = CursorPipOverlay()
        with patch("gui.overlays.QCursor.pos", return_value=QPoint(100, 120)), \
                patch("gui.overlays.time.monotonic", return_value=10.0):
            overlay._follow()

        self.assertEqual(overlay._last_pos, QPoint(100, 120))
        self.assertAlmostEqual(overlay._glow_until, 10.0 + overlay.GLOW_S)
        overlay.close()

    def test_click_glides_to_and_presses_only_at_verified_target(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(400, 300, origin="vision", label="test target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_lands_on_self", return_value=False), \
                patch.object(screenact.time, "sleep"):
            result = screenact.click(target)

        self.assertTrue(result.ok, result.error)
        self.assertEqual(len(pointer.moves), 1)
        self.assertEqual(pointer.moves[0][:2], (400, 300))
        self.assertGreater(pointer.moves[0][2], 0)
        self.assertLessEqual(pointer.moves[0][2], 0.14)
        self.assertIs(pointer.moves[0][3], pointer.easeInOutQuad)
        self.assertEqual(pointer.clicks[0][0], (400, 300))

    def test_glide_uses_fast_skydive_easing_when_available(self):
        from core import screenact

        class SkydivePointer(FakePointer):
            easeOutQuart = object()

        pointer = SkydivePointer()
        target = screenact.Point(900, 700, origin="vision", label="skydive target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact.glide(target)

        self.assertTrue(result.ok, result.error)
        self.assertEqual(pointer.moves[0][:2], (900, 700))
        self.assertLessEqual(pointer.moves[0][2], 0.14)
        self.assertIs(pointer.moves[0][3], pointer.easeOutQuart)

    def test_glide_refuses_to_click_when_cursor_misses_destination(self):
        from core import screenact

        pointer = FakePointer(miss=True)
        target = screenact.Point(400, 300, origin="vision", label="test target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact.glide(target)

        self.assertFalse(result.ok)
        self.assertIn("landed at", result.error)

    def test_click_is_not_sent_when_direct_placement_misses(self):
        from core import screenact

        pointer = FakePointer(miss=True)
        target = screenact.Point(400, 300, origin="vision", label="test target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact.click(target)

        self.assertFalse(result.ok)
        self.assertIn("landed at", result.error)
        self.assertEqual(pointer.clicks, [])

    def test_click_is_cancelled_if_cursor_drifts_before_press(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(400, 300, origin="vision", label="test target")

        def move_cursor_after_settle(seconds):
            if seconds == screenact.HOVER_S:
                pointer.current = (420, 300)

        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_lands_on_self", return_value=False), \
                patch.object(screenact.time, "sleep", side_effect=move_cursor_after_settle):
            result = screenact.click(target)

        self.assertFalse(result.ok)
        self.assertIn("landed at 420,300", result.error)
        self.assertEqual(pointer.clicks, [])

    def test_glide_snaps_exact_when_tween_lands_slightly_off(self):
        from core import screenact

        class SlightlyOffPointer(FakePointer):
            def moveTo(self, x, y, duration=0, tween=None):
                self.moves.append((x, y, duration, tween))
                if duration:
                    # Simulate OS mouse acceleration / DPI rounding drift.
                    self.current = (x - 2, y + 1)
                else:
                    self.current = (x, y)

        pointer = SlightlyOffPointer()
        target = screenact.Point(400, 300, origin="vision", label="snap target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact.glide(target)

        self.assertTrue(result.ok, result.error)
        self.assertEqual(pointer.current, (400, 300))
        self.assertEqual(len(pointer.moves), 2)
        self.assertGreater(pointer.moves[0][2], 0)
        self.assertEqual(pointer.moves[1][2], 0)

    def test_click_supports_right_and_middle_and_rejects_invalid_button(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(400, 300, origin="vision", label="btn target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_lands_on_self", return_value=False), \
                patch.object(screenact.time, "sleep"):
            r_right = screenact.right_click(target)
            r_mid = screenact.click(target, button="middle")
            r_bad = screenact.click(target, button="banana")

        self.assertTrue(r_right.ok, r_right.error)
        self.assertEqual(r_right.action, "right_click")
        self.assertEqual(pointer.clicks[0][1]["button"], "right")
        self.assertTrue(r_mid.ok, r_mid.error)
        self.assertEqual(r_mid.action, "middle_click")
        self.assertEqual(pointer.clicks[1][1]["button"], "middle")
        self.assertFalse(r_bad.ok)
        self.assertIn("unsupported mouse button", r_bad.error)

    def test_scroll_validates_direction(self):
        from core import screenact

        with patch.object(screenact, "available", return_value=(True, "")):
            result = screenact.scroll("diagonal", amount=3)

        self.assertFalse(result.ok)
        self.assertIn("unsupported scroll direction", result.error)


if __name__ == "__main__":
    unittest.main()
