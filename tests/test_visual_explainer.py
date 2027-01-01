import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from core.visual_explainer import (
    BoundingBox,
    CapturedFrame,
    VisualAIService,
    VisualExplainer,
    WalkthroughEngine,
    WalkthroughStep,
    describe_marks,
    parse_explanation_json,
    rematch_element,
    resolve_bbox_to_screen,
    shape_of,
    shot_fits,
    shot_map,
    snap_rect,
    to_screen,
)
from gui.visual_explainer_overlay import ExplanationCardWidget, VisualPointerOverlay
from plugins import visual_explainer as ve_plugin


def _fake_el(eid, role, label, left, top, width, height):
    return SimpleNamespace(
        eid=eid, role=role, label=label, name=label,
        left=left, top=top, width=width, height=height,
        area=width * height, interactable=True,
    )


def _frame(origin=(0, 0), size=(1920, 1080), scale=1.0, app="Browser", elements=()):
    img = Image.new("RGB", (int(size[0] * scale), int(size[1] * scale)), (10, 20, 30))
    return CapturedFrame(
        image=img,
        monitor={"left": origin[0], "top": origin[1], "width": size[0], "height": size[1]},
        scale=scale,
        app_name=app,
        window_title=f"{app} Window",
        elements=list(elements),
    )


class VisualExplainerCoreTests(unittest.TestCase):
    def test_01_explain_browser_button_with_uia_snapping(self):
        # Vision predicts slightly off bbox; UIA snapping locks onto exact Download button.
        btn = _fake_el(1, "button", "Download", 900, 100, 120, 40)
        frame = _frame(app="Chrome", elements=[btn])
        ai_json = json.dumps({
            "summary": "The Download button saves the file to your PC.",
            "app_name": "Chrome",
            "confidence": 0.92,
            "elements": [{
                "description": "Download",
                "element_type": "button",
                "bbox": [90, 465, 132, 535],
                "explanation": "Downloads the selected report.",
                "suggested_action": "click",
                "confidence": 0.91,
            }],
        })
        fake_ai = MagicMock()
        fake_ai.analyze.return_value = (parse_explanation_json(ai_json, app_name="Chrome"), "")
        explainer = VisualExplainer(ai_service=fake_ai)

        with patch("core.screenview.virtual_rect", return_value={"left": 0, "top": 0, "width": 1920, "height": 1080}):
            res, err = explainer.explain_frame(frame, "Explain this button")

        self.assertEqual(err, "")
        self.assertIsNotNone(res)
        self.assertEqual(res.elements[0].resolved_rect, (900, 100, 120, 40))

    def test_02_explain_vscode_menu(self):
        ai_json = """```json
        {
          "summary": "The Terminal menu opens integrated shells and build tasks.",
          "app_name": "Visual Studio Code",
          "confidence": 0.88,
          "elements": [{
            "description": "Terminal",
            "element_type": "menu",
            "bbox": [5, 220, 28, 265],
            "explanation": "Opens New Terminal and Run Build Task.",
            "confidence": 0.88
          }]
        }
        ```"""
        parsed = parse_explanation_json(ai_json, app_name="Code")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.app_name, "Visual Studio Code")
        self.assertEqual(parsed.elements[0].element_type, "menu")

    def test_03_excel_export_walkthrough_advances_on_click(self):
        steps = [
            WalkthroughStep(
                step_number=1, title="Open File", instruction="Click File.",
                resolved_rect=(10, 10, 60, 30), wait_for="click",
            ),
            WalkthroughStep(
                step_number=2, title="Click Export", instruction="Choose Export -> PDF.",
                resolved_rect=(20, 220, 120, 36), wait_for="click",
            ),
        ]
        wt = WalkthroughEngine()
        st = wt.start(steps, app_name="Microsoft Excel")
        self.assertEqual(st.status, "active")
        self.assertEqual(st.current_index, 0)

        # Click outside target does not advance.
        self.assertFalse(wt.on_user_click(500, 500))
        self.assertEqual(wt.state().current_index, 0)

        # Click on File advances to Step 2.
        self.assertTrue(wt.on_user_click(35, 25))
        self.assertEqual(wt.state().current_index, 1)

        # Previous/repeat/skip/next controls.
        wt.prev_step()
        self.assertEqual(wt.state().current_index, 0)
        wt.skip_step()
        self.assertEqual(wt.state().current_index, 1)

        # Click on Export completes walkthrough.
        self.assertTrue(wt.on_user_click(60, 235))
        self.assertEqual(wt.state().status, "completed")

    def test_04_databricks_notebook_code_card_near_json(self):
        # Single-quoted Python-style near-JSON (Roamies loosen_json test).
        raw = (
            "{'summary': 'This Spark SQL cell aggregates daily events.', "
            "'app_name': 'Databricks', 'confidence': 0.9, "
            "'card': {'card_type': 'code', 'title': 'SQL Query', "
            "'summary': 'Groups by day.', 'code': 'SELECT day, COUNT(*) FROM events GROUP BY 1', 'language': 'sql'}}"
        )
        parsed = parse_explanation_json(raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.card.card_type, "code")
        self.assertEqual(parsed.card.language, "sql")
        self.assertIn("GROUP BY 1", parsed.card.code)

    def test_05_highlight_multiple_controls_sequentially(self):
        raw = json.dumps({
            "summary": "Two-step flow.",
            "steps": [
                {"title": "One", "instruction": "First", "bbox": [100, 100, 150, 200], "confidence": 0.9},
                {"title": "Two", "instruction": "Second", "bbox": [300, 300, 360, 420], "confidence": 0.9},
            ],
        })
        frame = _frame()
        fake_ai = MagicMock()
        fake_ai.analyze.return_value = (parse_explanation_json(raw), "")
        explainer = VisualExplainer(ai_service=fake_ai)
        with patch("core.screenview.virtual_rect", return_value={"left": 0, "top": 0, "width": 1920, "height": 1080}):
            res, _ = explainer.explain_frame(frame, "Walkthrough", mode="walkthrough")
        markers = explainer.build_pointer_markers(res)
        self.assertEqual(len(markers), 2)
        self.assertEqual(markers[0]["number"], 1)
        self.assertEqual(markers[1]["number"], 2)

    def test_06_rejects_invalid_and_low_confidence_coordinates(self):
        # Out-of-range bbox returns None.
        self.assertIsNone(BoundingBox.from_list([-100, 0, 50, 50]))
        self.assertIsNone(BoundingBox.from_list([100, 100, 100, 200]))  # zero height

        # Low-confidence element is not resolved to a screen rect.
        raw = json.dumps({
            "summary": "Uncertain.",
            "elements": [{"description": "Guess", "bbox": [100, 100, 200, 200], "confidence": 0.15}],
        })
        frame = _frame()
        fake_ai = MagicMock()
        fake_ai.analyze.return_value = (parse_explanation_json(raw), "")
        explainer = VisualExplainer(ai_service=fake_ai, min_confidence=0.35)
        res, _ = explainer.explain_frame(frame, "What is this?")
        self.assertIsNone(res.elements[0].resolved_rect)

    def test_07_multi_monitor_coordinate_mapping(self):
        # Second monitor at left=-1920, top=100, size=1920x1080.
        bbox = BoundingBox(ymin=500, xmin=500, ymax=600, xmax=600)
        rect = resolve_bbox_to_screen(
            bbox, (-1920, 100), (1920, 1080),
            virtual_bounds={"left": -1920, "top": 0, "width": 3840, "height": 1200},
        )
        self.assertEqual(rect, (-960, 640, 192, 108))

    def test_08_display_scaling_shot_map(self):
        smap = shot_map([0, 0, 1280, 720], 2560, 1440, scale_mode="norm1000")
        self.assertTrue(shot_fits([0, 0, 1280, 720], 2560, 1440))
        self.assertEqual(to_screen(smap, 500, 500), (640, 360))

    def test_09_ai_provider_failure_returns_error_gracefully(self):
        frame = _frame()
        svc = VisualAIService()
        with patch("core.gemini.call", side_effect=RuntimeError("network down")), \
                patch("memory.config_manager.get_sidecar_provider", return_value=""):
            res, err = svc.analyze(frame, "Explain this")
        self.assertIsNone(res)
        self.assertIn("RuntimeError", err)

    def test_10_cancel_walkthrough_immediately(self):
        wt = WalkthroughEngine()
        wt.start([WalkthroughStep(step_number=1, title="A", instruction="Click A")])
        st = wt.cancel()
        self.assertEqual(st.status, "cancelled")
        self.assertTrue(wt.stop_event.is_set())

        out = ve_plugin.run({"mode": "cancel", "question": "stop"})
        self.assertIn("cancelled", out.lower())

    def test_pen_marks_and_rematch_recovery(self):
        circle = [(100, 50), (130, 80), (100, 110), (70, 80), (100, 50)]
        self.assertEqual(shape_of(circle), "circle")
        note = describe_marks([circle], (0, 0, 300, 300))
        self.assertIn("circled", note)

        moved = _fake_el(99, "button", "Export", 520, 310, 90, 32)
        found = rematch_element("button", "Export", (500, 300, 90, 32), [moved])
        self.assertIs(found, moved)

        snapped = snap_rect((515, 305, 95, 35), [(520, 310, 90, 32)])
        self.assertEqual(snapped, (520, 310, 90, 32))


class VisualExplainerUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pointer_overlay_and_card_render_cleanly(self):
        overlay = VisualPointerOverlay()
        overlay.setGeometry(0, 0, 400, 300)
        overlay._markers = [{
            "rect": (80, 60, 100, 40),
            "label": "1. Export",
            "tooltip": "Click Export to save PDF",
            "number": 1,
            "tone": "accent",
        }]
        img = QImage(400, 300, QImage.Format.Format_ARGB32)
        img.fill(0)
        overlay.render(img)
        # Verify pixels were painted around the highlight box.
        self.assertGreater(img.pixelColor(80, 60).alpha(), 0)
        overlay.close()

        card = ExplanationCardWidget()
        followups = []
        card.followup_submitted.connect(followups.append)
        card.load_card({
            "card_type": "flowchart",
            "title": "Export Flow",
            "summary": "Follow these steps.",
            "nodes": [{"id": "1", "text": "File"}, {"id": "2", "text": "Export"}],
            "items": ["Step 1: File", "Step 2: Export"],
        }, walkthrough=True)
        self.assertTrue(card._wt_bar.isVisible())
        card._fu_input.setText("What format?")
        card._send_followup()
        self.assertEqual(followups, ["What format?"])
        card.close()

    def test_plugin_schema_is_valid(self):
        self.assertEqual(ve_plugin.PLUGIN["name"], "visual_explainer")
        self.assertIn("question", ve_plugin.PLUGIN["parameters"]["properties"])
        self.assertEqual(ve_plugin.PLUGIN["behavior"], "NON_BLOCKING")


if __name__ == "__main__":
    unittest.main()
