"""
core/visual_explainer/visual_explainer.py — High-level Visual Explainer coordinator.

Coordinates user-activated capture -> vision analysis -> coordinate validation &
UIA snapping -> overlay pointer highlights / explanation cards -> walkthrough.
Never captures or clicks automatically without explicit user action/permission.
"""
from __future__ import annotations

from typing import Optional

from core import screenview
from core.visual_explainer.schemas import ExplanationCardData, VisualExplanation
from core.visual_explainer.screen_capture import (
    CapturedFrame,
    capture_active_window,
    capture_full_screen,
    capture_lasso,
    capture_region,
)
from core.visual_explainer.ui_element_detector import resolve_bbox_to_screen
from core.visual_explainer.visual_ai_service import (
    DEFAULT_MIN_CONFIDENCE,
    VisualAIService,
)
from core.visual_explainer.walkthrough_engine import WalkthroughEngine


class VisualExplainer:
    """Orchestrates screen understanding, visual pointers, cards, and walkthroughs."""

    def __init__(self, *, ai_service: Optional[VisualAIService] = None,
                 min_confidence: float = DEFAULT_MIN_CONFIDENCE):
        self.min_confidence = float(min_confidence)
        self.ai = ai_service or VisualAIService(min_confidence=min_confidence)
        self.walkthrough = WalkthroughEngine()
        self.last_frame: Optional[CapturedFrame] = None
        self.last_result: Optional[VisualExplanation] = None

    def resolve_result(self, result: VisualExplanation,
                       frame: CapturedFrame) -> VisualExplanation:
        """Resolve normalized 0–1000 bboxes into validated logical desktop rects."""
        try:
            vrect = screenview.virtual_rect()
        except Exception:
            vrect = frame.monitor
        origin = frame.origin
        lsize = frame.logical_size

        for el in result.elements:
            if el.bbox is not None and el.confidence >= self.min_confidence:
                rect = resolve_bbox_to_screen(
                    el.bbox, origin, lsize, frame.elements, virtual_bounds=vrect
                )
                if rect is not None:
                    el.resolved_rect = rect
                    el.center_x = rect[0] + rect[2] // 2
                    el.center_y = rect[1] + rect[3] // 2

        for step in result.steps:
            if step.bbox is not None and step.confidence >= self.min_confidence:
                rect = resolve_bbox_to_screen(
                    step.bbox, origin, lsize, frame.elements, virtual_bounds=vrect
                )
                if rect is not None:
                    step.resolved_rect = rect
                    step.center = (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)

        return result

    def explain_frame(self, frame: CapturedFrame, question: str, *,
                      mode: str = "explain",
                      provider_hint: str = "") -> tuple[Optional[VisualExplanation], str]:
        self.last_frame = frame
        result, err = self.ai.analyze(frame, question, mode=mode, provider_hint=provider_hint)
        if result is None:
            return None, err
        resolved = self.resolve_result(result, frame)
        self.last_result = resolved
        if mode == "walkthrough" and resolved.steps:
            self.walkthrough.start(resolved.steps, app_name=resolved.app_name or frame.app_name)
        return resolved, ""

    def explain_screen(self, question: str, *, scope: str = "active_window",
                       mode: str = "explain",
                       provider_hint: str = "") -> tuple[Optional[VisualExplanation], str]:
        if scope == "full_screen":
            frame = capture_full_screen()
        else:
            frame = capture_active_window()
        return self.explain_frame(frame, question, mode=mode, provider_hint=provider_hint)

    def explain_region(self, rect: tuple[int, int, int, int], question: str, *,
                       mode: str = "explain",
                       provider_hint: str = "") -> tuple[Optional[VisualExplanation], str]:
        frame = capture_region(rect)
        if frame is None:
            return None, "Selected region is too small or outside the visible screen."
        return self.explain_frame(frame, question, mode=mode, provider_hint=provider_hint)

    def explain_lasso(self, selection_payload: dict, question: str, *,
                      mode: str = "explain",
                      provider_hint: str = "") -> tuple[Optional[VisualExplanation], str]:
        frame = capture_lasso(selection_payload)
        if frame is None:
            return None, "Could not capture the selected area. Try circling a slightly larger region."
        return self.explain_frame(frame, question, mode=mode, provider_hint=provider_hint)

    @staticmethod
    def build_pointer_markers(result: VisualExplanation) -> list[dict]:
        """Convert resolved elements or walkthrough steps into overlay marker dicts."""
        markers: list[dict] = []
        if result.steps:
            for step in result.steps:
                if step.resolved_rect is None:
                    continue
                markers.append({
                    "rect": step.resolved_rect,
                    "label": f"{step.step_number}. {step.title}",
                    "tooltip": step.instruction,
                    "number": step.step_number,
                    "tone": step.tone,
                })
        else:
            for idx, el in enumerate(result.elements, start=1):
                if el.resolved_rect is None:
                    continue
                markers.append({
                    "rect": el.resolved_rect,
                    "label": el.description,
                    "tooltip": el.explanation or el.suggested_action,
                    "number": idx,
                    "tone": "accent",
                })
        return markers

    @staticmethod
    def ensure_card(result: VisualExplanation) -> ExplanationCardData:
        if result.card is not None:
            return result.card
        return ExplanationCardData(
            card_type="text",
            title=result.app_name or "Visual Explanation",
            summary=result.summary or "See highlighted elements on screen.",
        )
