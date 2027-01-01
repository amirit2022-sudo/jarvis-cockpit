from contextlib import nullcontext
import unittest
from unittest.mock import patch


class FakePointer:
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
    def test_click_glides_to_and_presses_only_at_verified_target(self):
        from core import screenact

        pointer = FakePointer()
        target = screenact.Point(400, 300, origin="vision", label="test target")
        clock = [0.0]

        def advance_clock():
            clock[0] += 0.1
            return clock[0]

        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.virtual_rect",
                      return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_lands_on_self", return_value=False), \
                patch.object(screenact, "_high_resolution_timer",
                             return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter",
                             side_effect=advance_clock), \
                patch.object(screenact.time, "sleep"):
            result = screenact.click(target)

        self.assertTrue(result.ok, result.error)
        self.assertGreater(len(pointer.moves), 1)
        self.assertTrue(all(move[2] == 0 for move in pointer.moves))
        self.assertEqual(pointer.clicks[0][0], (400, 300))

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
                patch.object(screenact.time, "sleep"):
            result = screenact.glide(target, duration=0.4)

        self.assertTrue(result.ok, result.error)
        self.assertGreater(len(pointer.moves), 1)
        self.assertTrue(all(move[2] == 0 for move in pointer.moves))
        self.assertEqual(pointer.current, (900, 700))

    def test_speed_profiles_change_default_glide_duration(self):
        from core import screenact

        self.assertEqual(screenact.GlideClickCursor().speed, "super_fast")
        move_counts = {}
        for speed in ("super_fast", "fast", "smooth"):
            pointer = FakePointer()
            clock = [0.0]

            def advance_clock():
                clock[0] += 0.01
                return clock[0]

            cursor = screenact.GlideClickCursor(speed=speed)
            with patch.object(screenact, "pyautogui", pointer), \
                    patch("core.screenview.ensure_per_monitor_dpi"), \
                    patch.object(screenact, "_high_resolution_timer",
                                 return_value=nullcontext()), \
                    patch.object(screenact.time, "perf_counter",
                                 side_effect=advance_clock), \
                    patch.object(screenact.time, "sleep"):
                self.assertTrue(cursor.move_to(900, 700))

            self.assertEqual(pointer.current, (900, 700))
            move_counts[speed] = len(pointer.moves)

        self.assertLess(move_counts["super_fast"], move_counts["fast"])
        self.assertLess(move_counts["fast"], move_counts["smooth"])
        self.assertEqual(screenact.GlideClickCursor._normalize_speed("insane"),
                         "super_fast")

    def test_explicit_glide_duration_is_capped_at_three_seconds(self):
        from core import screenact

        pointer = FakePointer()
        clock = [0.0]

        def advance_clock():
            clock[0] += 1.0
            return clock[0]

        cursor = screenact.GlideClickCursor()
        with patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_high_resolution_timer",
                             return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter",
                             side_effect=advance_clock), \
                patch.object(screenact.time, "sleep"):
            self.assertTrue(cursor.move_to(900, 700, duration=10))

        self.assertEqual(len(pointer.moves), 3)
        self.assertEqual(pointer.current, (900, 700))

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

    def test_foreground_window_point_resolves_pixel_and_percentage_offsets(self):
        from core import screenact

        with patch("core.screenview.ensure_per_monitor_dpi"), \
                patch("core.screenview._foreground",
                      return_value=("editor.exe", "Notes", 42, 99)), \
                patch("core.screenview.is_own_pid", return_value=False), \
                patch("core.screenview._foreground_rect",
                      return_value=(100, 50, 800, 600)):
            target = screenact.foreground_window_point("50%", "25%")
            pixel = screenact.foreground_window_point("200", "80")
            with self.assertRaisesRegex(ValueError, "outside the foreground window"):
                screenact.foreground_window_point("100%", "50%")

        self.assertEqual((target.x, target.y), (500, 200))
        self.assertEqual((target.window_pid, target.window_handle), (42, 99))
        self.assertEqual((pixel.x, pixel.y), (300, 130))

    def test_arc_glide_swoops_and_lands_exactly(self):
        from core import screenact

        pointer = FakePointer()
        clock = [0.0]

        def advance_clock():
            clock[0] += 0.05
            return clock[0]

        cursor = screenact.GlideClickCursor()
        with patch.object(screenact, "pyautogui", pointer), \
                patch("core.screenview.ensure_per_monitor_dpi"), \
                patch.object(screenact, "_high_resolution_timer",
                             return_value=nullcontext()), \
                patch.object(screenact.time, "perf_counter",
                             side_effect=advance_clock), \
                patch.object(screenact.time, "sleep"):
            self.assertTrue(cursor.move_to(900, 700, duration=0.3, arc=True))

        self.assertEqual(pointer.current, (900, 700))
        self.assertLess(min(y for _, y, _, _ in pointer.moves), 365)

    def test_window_click_refuses_if_foreground_or_target_window_changed(self):
        from core import screenact

        target = screenact.WindowPoint(
            400, 300, origin="user", label="window target",
            window_pid=42, window_handle=99, window_title="Notes")
        pointer = FakePointer()
        pointer.current = (400, 300)
        screenact._cursor.last_position = (400, 300)
        with patch.object(screenact, "available", return_value=(True, "")), \
                patch.object(screenact, "pyautogui", pointer), \
                patch.object(screenact.GlideClickCursor, "move_to", return_value=True), \
                patch.object(screenact, "_window_point_still_targets_foreground",
                             return_value=False), \
                patch.object(screenact, "_lands_on_self", return_value=False):
            result = screenact.click(target)

        self.assertFalse(result.ok)
        self.assertIn("another window is covering the target", result.error)
        self.assertEqual(pointer.clicks, [])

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
