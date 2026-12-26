"""Unit tests for visual explainer coordinate validation."""
import unittest

from plugins.visual_explainer import _map_to_desktop, _normalise_box


class VisualExplainerGeometryTests(unittest.TestCase):
    def test_normalised_box_maps_to_original_image_pixels(self):
        self.assertEqual(
            _normalise_box([100, 200, 300, 400], (1600, 900)),
            [160, 180, 480, 360],
        )

    def test_out_of_bounds_box_is_clamped(self):
        self.assertEqual(
            _normalise_box([900, 900, 300, 300], (1000, 1000)),
            [900, 900, 100, 100],
        )

    def test_tiny_or_invalid_box_is_rejected(self):
        self.assertIsNone(_normalise_box([20, 20, 2, 2], (1920, 1080)))
        self.assertIsNone(_normalise_box(["x", 20, 200, 200], (1920, 1080)))

    def test_screenshot_pixels_map_to_desktop_units(self):
        rect, pointer = _map_to_desktop(
            [200, 100, 400, 200], (400, 200),
            {"left": 120, "top": 40}, 2.0
        )
        self.assertEqual(rect, [220, 90, 200, 100])
        self.assertEqual(pointer, [320, 140])

    def test_windows_dpi_scale_applies_after_pixel_to_mouse_conversion(self):
        rect, pointer = _map_to_desktop(
            [200, 100, 400, 200], (400, 200),
            {"left": 120, "top": 40}, 2.0, logical_scale=0.8
        )
        self.assertEqual(rect, [176, 72, 160, 80])
        self.assertEqual(pointer, [256, 112])


if __name__ == "__main__":
    unittest.main()
