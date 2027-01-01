"""
core/visual_explainer — Visual Explainer, Ask About an Area, Visual Pointer,
Interactive Walkthrough, and Explanation Cards for JARVIS/RYZEN.

Technical concepts for normalized 0–1000 coordinate mapping, IoU element
snapping, pen-mark shape description, rematch recovery, and defensive
beats-and-marks parsing are adapted from Roamies (https://github.com/KenKaiii/Roamies),
Copyright (c) KenKaiii contributors, licensed under the GNU Affero General
Public License v3.0 (AGPL-3.0).
"""
from core.visual_explainer.schemas import (
    BoundingBox,
    ExplanationCardData,
    UIElementResult,
    VisualExplanation,
    WalkthroughStep,
    parse_explanation_json,
)
from core.visual_explainer.screen_capture import (
    CapturedFrame,
    capture_active_window,
    capture_full_screen,
    capture_lasso,
    capture_region,
)
from core.visual_explainer.ui_element_detector import (
    ShotMap,
    describe_marks,
    place_of,
    rematch_element,
    resolve_bbox_to_screen,
    shape_of,
    shot_fits,
    shot_map,
    snap_rect,
    to_screen,
)
from core.visual_explainer.visual_ai_service import (
    DEFAULT_MIN_CONFIDENCE,
    VisualAIService,
)
from core.visual_explainer.visual_explainer import VisualExplainer
from core.visual_explainer.walkthrough_engine import (
    WalkthroughEngine,
    WalkthroughState,
)

__all__ = [
    "BoundingBox",
    "CapturedFrame",
    "DEFAULT_MIN_CONFIDENCE",
    "ExplanationCardData",
    "ShotMap",
    "UIElementResult",
    "VisualAIService",
    "VisualExplainer",
    "VisualExplanation",
    "WalkthroughEngine",
    "WalkthroughState",
    "WalkthroughStep",
    "capture_active_window",
    "capture_full_screen",
    "capture_lasso",
    "capture_region",
    "describe_marks",
    "parse_explanation_json",
    "place_of",
    "rematch_element",
    "resolve_bbox_to_screen",
    "shape_of",
    "shot_fits",
    "shot_map",
    "snap_rect",
    "to_screen",
]
