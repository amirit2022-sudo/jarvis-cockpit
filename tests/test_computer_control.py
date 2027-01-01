import unittest
from unittest.mock import patch

from actions import computer_control, computer_settings
from core.action_loader import _validate
from core.screenact import Act


class ComputerControlTests(unittest.TestCase):
    def test_visible_app_actions_are_available_in_the_tool_schema(self):
        record = _validate(computer_control, "computer_control.py")
        self.assertTrue(record.valid, record.error)

        properties = computer_control.TOOL["parameters"]["properties"]
        actions = properties["action"]["description"]
        expected_actions = (
            "screen_click", "drag", "left_click", "right_click", "double_click",
            "glide", "hover", "scroll", "stop_glide", "cursor_tour",
        )
        for expected in expected_actions:
            self.assertIn(expected, actions)
        self.assertTrue({"x1", "y1", "x2", "y2", "button", "clicks"}.issubset(properties))
        self.assertIn("clear_first", properties)
        self.assertIn("duration", properties)
        self.assertIn("speed", properties)
        self.assertIn("window_point", properties)
        self.assertIn("points", properties)
        self.assertIn("arc", properties)

    def test_system_control_routes_app_specific_ui_to_computer_control(self):
        record = _validate(computer_settings, "computer_settings.py")
        self.assertTrue(record.valid, record.error)
        self.assertIn("Use computer_control", record.description)

    def test_scroll_routes_through_screenact_with_optional_target(self):
        with patch.object(computer_control, "_require_pyautogui"), \
                patch("core.screenact.scroll", return_value=Act(ok=True, action="scroll", detail="right x4")) as mock_scroll:
            result = computer_control._scroll("right", 4, x=500, y=300, duration=0.4)

        self.assertIn("right x4", result)
        mock_scroll.assert_called_once()
        args, kwargs = mock_scroll.call_args
        self.assertEqual(args[0], "right")
        self.assertEqual(kwargs["amount"], 4)
        self.assertEqual((kwargs["target"].x, kwargs["target"].y), (500, 300))
        self.assertEqual(kwargs["duration"], 0.4)

    def test_scroll_rejects_partial_target_coordinates(self):
        with patch.object(computer_control, "_require_pyautogui"):
            result = computer_control._scroll("down", 3, x=500, y=None)
        self.assertIn("both x and y", result)

    def test_move_rejects_missing_coordinates(self):
        with patch.object(computer_control, "_require_pyautogui"):
            result = computer_control._move(None, 200)
        self.assertIn("both x and y", result)

    def test_move_forwards_speed_profile_to_screenact(self):
        with patch.object(computer_control, "_require_pyautogui"), \
                patch("core.screenact.glide",
                      return_value=Act(ok=True, action="move")) as mock_glide:
            result = computer_control._move(10, 20, duration=0.5, speed="smooth")

        self.assertIn("move", result)
        self.assertEqual(mock_glide.call_args.kwargs["speed"], "smooth")
        self.assertEqual(mock_glide.call_args.kwargs["duration"], 0.5)

    def test_window_point_click_uses_glide_and_arc_options(self):
        target = object()
        with patch.object(computer_control, "_require_pyautogui"), \
                patch.object(computer_control, "_window_point_from_spec",
                             return_value=target), \
                patch("core.screenact.click",
                      return_value=Act(ok=True, action="click")) as mock_click:
            result = computer_control._click(
                button="left", window_point="50%,50%",
                speed="super_fast", arc=True)

        self.assertIn("click", result)
        mock_click.assert_called_once_with(
            target, button="left", clicks=1, speed="super_fast", arc=True)

    def test_cursor_tour_glides_through_points_and_returns_without_clicking(self):
        from core.screenact import WindowPoint

        window = dict(window_pid=42, window_handle=99, window_title="Notes")
        targets = [
            WindowPoint(100, 100, **window),
            WindowPoint(200, 200, **window),
        ]
        pointer = type("Pointer", (), {"position": lambda self: (10, 20)})()
        with patch.object(computer_control, "_require_pyautogui"), \
                patch.object(computer_control, "pyautogui", pointer), \
                patch.object(computer_control, "_window_point_from_spec",
                             side_effect=targets), \
                patch("core.screenact.glide",
                      return_value=Act(ok=True, action="glide")) as mock_glide, \
                patch.object(computer_control.time, "sleep"):
            result = computer_control._cursor_tour(
                "50%,10%;75%,50%", speed="super_fast", arc=True,
                return_to_start=True)

        self.assertIn("2 points; no clicks", result)
        self.assertEqual(mock_glide.call_count, 3)
        self.assertEqual(mock_glide.call_args_list[0].args[0], targets[0])
        self.assertEqual(mock_glide.call_args_list[1].args[0], targets[1])
        self.assertEqual(mock_glide.call_args_list[2].args[0].x, 10)
        self.assertEqual(mock_glide.call_args_list[2].args[0].y, 20)
        self.assertTrue(all(call.kwargs["speed"] == "super_fast"
                            and call.kwargs["arc"] is True
                            for call in mock_glide.call_args_list))

    def test_drag_routes_through_screenact_and_checks_coordinates(self):
        with patch.object(computer_control, "_require_pyautogui"):
            missing = computer_control._drag(10, 20, None, 40)
        self.assertIn("x1, y1, x2, and y2", missing)

        with patch.object(computer_control, "_require_pyautogui"), \
                patch("core.screenact.drag", return_value=Act(ok=True, action="drag", detail="10,20 -> 30,40")) as mock_drag:
            result = computer_control._drag(10, 20, 30, 40)
        self.assertIn("10,20 -> 30,40", result)
        mock_drag.assert_called_once()

    def test_accessibility_matcher_finds_button_with_filler_words(self):
        from core.screenview import Element

        elements = [
            Element(eid=1, role="button", name="Save", value="", left=100, top=200, width=80, height=30),
            Element(eid=2, role="button", name="Save As New Template", value="", left=200, top=200, width=160, height=30),
            Element(eid=3, role="edit", name="Search", value="", left=300, top=50, width=250, height=30),
        ]
        self.assertEqual(computer_control._match_accessibility_element(elements, "the save button").eid, 1)
        self.assertEqual(computer_control._match_accessibility_element(elements, "search bar").eid, 3)

    def test_accessibility_matcher_returns_none_when_ambiguous(self):
        from core.screenview import Element

        elements = [
            Element(eid=1, role="button", name="Delete", value="", left=100, top=200, width=80, height=30),
            Element(eid=2, role="button", name="Delete", value="", left=200, top=200, width=80, height=30),
        ]
        self.assertIsNone(computer_control._match_accessibility_element(elements, "delete button"))

    def test_vision_parser_prefers_normalized_box_center(self):
        monitor = {"left": 0, "top": 0, "width": 1920, "height": 1080}
        # [ymin, xmin, ymax, xmax] in 0-1000 -> center is (500, 250) -> (960, 270)
        self.assertEqual(
            computer_control._parse_vision_box_or_point("[200, 400, 300, 600]", 1280, 720, monitor, 2 / 3),
            (960, 270),
        )
        # Fallback to pixel x,y
        self.assertEqual(
            computer_control._parse_vision_box_or_point("640,360", 1280, 720, monitor, 2 / 3),
            (960, 540),
        )
        self.assertIsNone(
            computer_control._parse_vision_box_or_point("NOT_FOUND", 1280, 720, monitor, 2 / 3)
        )


if __name__ == "__main__":
    unittest.main()
