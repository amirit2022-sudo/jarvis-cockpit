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
            "glide", "hover", "scroll", "stop_glide",
        )
        for expected in expected_actions:
            self.assertIn(expected, actions)
        self.assertTrue({"x1", "y1", "x2", "y2", "button", "clicks"}.issubset(properties))
        self.assertIn("clear_first", properties)
        self.assertIn("duration", properties)
        self.assertIn("speed", properties)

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

    def test_click_forwards_click_ripple_to_player(self):
        class Player:
            def __init__(self):
                self.buttons = []

            def cursor_clicked(self, button):
                self.buttons.append(button)

        player = Player()
        with patch.object(computer_control, "_require_pyautogui"), \
                patch("core.screenact.click",
                      return_value=Act(ok=True, action="click")) as mock_click:
            result = computer_control._click(100, 200, player=player)

        self.assertIn("click", result)
        mock_click.call_args.kwargs["on_click"]("left")
        self.assertEqual(player.buttons, ["left"])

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
