from contextlib import nullcontext
import atexit
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from gui.overlays import CursorPipOverlay, GlowBorderOverlay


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
        overlay.setGeometry(0, 0, 120, 120)
        overlay._glow_until = 10.0 + overlay.GLOW_S
        image = QImage(120, 120, QImage.Format.Format_ARGB32)
        image.fill(0)

        with patch("gui.overlays.QCursor.pos", return_value=QPoint(60, 60)), \
                patch("gui.overlays.time.monotonic", return_value=10.0):
            overlay.render(image)

        blue_glow = image.pixelColor(68, 72)
        pointer_area = image.pixelColor(64, 72)
        self.assertGreater(blue_glow.blue(), blue_glow.red())
        self.assertGreater(pointer_area.blue(), pointer_area.red())
        overlay.close()

        border_overlay = GlowBorderOverlay()
        border_overlay.setGeometry(0, 0, 120, 100)
        border_image = QImage(120, 100, QImage.Format.Format_ARGB32)
        border_image.fill(0)
        with patch("gui.overlays.time.monotonic", return_value=10.0):
            border_overlay.render(border_image)
        self.assertGreater(border_image.pixelColor(60, 1).alpha(), 0)
        border_overlay.close()
    def test_movement_restarts_glow_fade(self):
        overlay = CursorPipOverlay()
        with patch("gui.overlays.QCursor.pos", return_value=QPoint(100, 120)), \
                patch("gui.overlays.time.monotonic", return_value=10.0):
            overlay._follow()

        self.assertEqual(overlay._last_pos, QPoint(100, 120))
        self.assertAlmostEqual(overlay._glow_until, 10.0 + overlay.GLOW_S)
        overlay.close()

    def test_click_ripple_uses_the_requested_button_colour(self):
        overlay = CursorPipOverlay()
        overlay.show_click("right")
        self.assertEqual(overlay._ripple_colour, QColor(160, 110, 255))
        overlay.close()

    def test_windows_system_cursor_hide_restores_and_is_idempotent(self):
        from gui import overlays

        was_registered = overlays._SYSTEM_CURSOR_RESTORE_REGISTERED
        user32 = SimpleNamespace(
            CreateCursor=Mock(return_value=1),
            SetSystemCursor=Mock(return_value=True),
            DestroyCursor=Mock(return_value=True),
            SystemParametersInfoW=Mock(return_value=True),
        )
        try:
            with patch.object(overlays.sys, "platform", "win32"), \
                    patch.object(overlays, "_windows_user32", return_value=user32):
                self.assertTrue(overlays.hide_system_cursor())
                self.assertTrue(overlays.hide_system_cursor())
                self.assertEqual(user32.SetSystemCursor.call_count,
                                 len(overlays._SYSTEM_CURSOR_IDS))
                overlays.restore_system_cursor()
                user32.SystemParametersInfoW.assert_called_once()
                self.assertFalse(overlays._SYSTEM_CURSOR_HIDDEN)
        finally:
            if not was_registered:
                atexit.unregister(overlays.restore_system_cursor)
            overlays._SYSTEM_CURSOR_HIDDEN = False
            overlays._SYSTEM_CURSOR_RESTORE_REGISTERED = was_registered

    def test_windows_cursor_hide_reports_failure_without_winerror_zero(self):
        from gui import overlays

        was_registered = overlays._SYSTEM_CURSOR_RESTORE_REGISTERED
        user32 = SimpleNamespace(
            CreateCursor=Mock(return_value=1),
            SetSystemCursor=Mock(return_value=False),
            DestroyCursor=Mock(return_value=True),
            SystemParametersInfoW=Mock(return_value=True),
        )
        try:
            with patch.object(overlays.sys, "platform", "win32"), \
                    patch.object(overlays, "_windows_user32", return_value=user32), \
                    patch.object(overlays.ctypes, "get_last_error",
                                 return_value=0, create=True):
                with self.assertRaisesRegex(
                        OSError, "SetSystemCursor failed without a Windows error code"):
                    overlays.hide_system_cursor()
            self.assertFalse(overlays._SYSTEM_CURSOR_HIDDEN)
            user32.DestroyCursor.assert_called_once_with(1)
            user32.SystemParametersInfoW.assert_called_once()
        finally:
            if not was_registered:
                atexit.unregister(overlays.restore_system_cursor)
            overlays._SYSTEM_CURSOR_HIDDEN = False
            overlays._SYSTEM_CURSOR_RESTORE_REGISTERED = was_registered

    def test_click_glides_to_and_presses_only_at_verified_target(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(400, 300, origin="vision", label="test target")
        ripples = []
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_lands_on_self", return_value=False), \
                patch.object(screenact.time, "sleep"):
            result = screenact.click(target, on_click=ripples.append)

        self.assertTrue(result.ok, result.error)
        self.assertEqual(len(pointer.moves), 1)
        self.assertEqual(pointer.moves[0][:2], (400, 300))
        self.assertGreater(pointer.moves[0][2], 0)
        self.assertLessEqual(pointer.moves[0][2], 0.14)
        self.assertIs(pointer.moves[0][3], pointer.easeInOutQuad)
        self.assertEqual(pointer.clicks[0][0], (400, 300))
        self.assertEqual(ripples, ["left"])

    def test_glide_uses_curved_profile_and_finishes_at_target(self):
        from core import screenact

        pointer = FakePointer()
        clock = [0.0]

        def advance_clock():
            clock[0] += 0.1
            return clock[0]

        target = screenact.Point(900, 700, origin="vision", label="skydive target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_high_resolution_timer", return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter", side_effect=advance_clock), \
                patch.object(screenact.time, "sleep"), \
                patch.object(screenact.random, "choice", return_value=1):
            result = screenact.glide(target, duration=0.4)

        self.assertTrue(result.ok, result.error)
        self.assertGreater(len(pointer.moves), 1)
        self.assertTrue(all(move[2] == 0 for move in pointer.moves))
        self.assertEqual(pointer.current, (900, 700))

    def test_speed_profiles_change_default_glide_duration(self):
        from core import screenact

        move_counts = {}
        for speed in ("super_fast", "fast", "smooth"):
            pointer = FakePointer()
            clock = [0.0]

            def advance_clock():
                clock[0] += 0.01
                return clock[0]

            cursor = screenact.SkydiveCursor(speed=speed)
            with patch.object(screenact, "pyautogui", pointer), \
                    patch("core.screenview.ensure_per_monitor_dpi"), \
                    patch.object(screenact, "_high_resolution_timer",
                                 return_value=nullcontext()), \
                    patch.object(screenact.time, "perf_counter",
                                 side_effect=advance_clock), \
                    patch.object(screenact.time, "sleep"), \
                    patch.object(screenact.random, "choice", return_value=1):
                self.assertTrue(cursor.move_to(900, 700))

            self.assertEqual(pointer.current, (900, 700))
            move_counts[speed] = len(pointer.moves)

        self.assertLess(move_counts["super_fast"], move_counts["fast"])
        self.assertLess(move_counts["fast"], move_counts["smooth"])
        self.assertEqual(screenact.SkydiveCursor._normalize_speed("insane"),
                         "super_fast")

    def test_glide_reports_mouse_takeover_without_claiming_arrival(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(900, 700, origin="vision", label="skydive target")

        def take_over(_):
            pointer.current = (pointer.current[0] + 50, pointer.current[1])

        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_high_resolution_timer", return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter", return_value=0.0), \
                patch.object(screenact.time, "sleep", side_effect=take_over):
            result = screenact.glide(target)

        self.assertFalse(result.ok)
        self.assertIn("user took over", result.error)

    def test_glide_rejects_nonpositive_duration(self):
        from core import screenact

        target = screenact.Point(900, 700, origin="vision", label="skydive target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact.glide(target, duration=0)

        self.assertFalse(result.ok)
        self.assertIn("positive finite number", result.error)

    def test_glide_rejects_unknown_speed_profile(self):
        from core import screenact

        target = screenact.Point(900, 700, origin="vision", label="skydive target")
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact.glide(target, speed="warp")

        self.assertFalse(result.ok)
        self.assertIn("speed must be smooth, fast, or super_fast", result.error)

    def test_stop_glide_cancels_the_active_move(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(900, 700, origin="vision", label="skydive target")
        cancelled = []

        def stop(_):
            cancelled.append(screenact.stop_glide())

        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_high_resolution_timer", return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter", return_value=0.0), \
                patch.object(screenact.time, "sleep", side_effect=stop):
            result = screenact.glide(target)

        self.assertEqual(cancelled, [True])
        self.assertFalse(result.ok)
        self.assertIn("cursor motion was stopped", result.error)

    def test_scroll_sends_wheel_steps_over_the_requested_duration(self):
        from core import screenact

        pointer = FakePointer()
        clock = [0.0]
        wheel = []

        def advance_clock():
            clock[0] += 0.1
            return clock[0]

        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch.object(screenact, "_wheel",
                             side_effect=lambda direction, amount: wheel.append((direction, amount))), \
                patch.object(screenact, "_high_resolution_timer", return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter", side_effect=advance_clock), \
                patch.object(screenact.time, "sleep"):
            result = screenact.scroll("down", amount=3, duration=0.4)

        self.assertTrue(result.ok, result.error)
        self.assertEqual(sum(amount for _, amount in wheel), 3)
        self.assertTrue(all(direction == "down" for direction, _ in wheel))
        self.assertGreater(len(wheel), 1)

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

    def test_click_approach_snaps_exact_when_tween_lands_slightly_off(self):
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
        with patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.ensure_per_monitor_dpi"):
            result = screenact._glide_to(target.x, target.y)

        self.assertEqual(result, (400, 300))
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
