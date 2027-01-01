"""
core/visual_explainer/ui_element_detector.py — Coordinate mapping, IoU snapping,
control rematching, and pen-mark stroke descriptions.

Algorithms adapted from Roamies `pointing.mjs` and `marks.mjs`
(https://github.com/KenKaiii/Roamies, AGPL-3.0).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from core.visual_explainer.schemas import BoundingBox


@dataclass(frozen=True)
class ShotMap:
    """Maps model coordinates (pixels or 0–1000 norm grid) to logical desktop points."""

    origin_x: float
    origin_y: float
    sx: float
    sy: float
    grid_w: float
    grid_h: float
    scale_mode: str = "norm1000"


def shot_map(rect: Sequence[float], img_w: int, img_h: int,
             scale_mode: str = "norm1000") -> ShotMap:
    """Build a ShotMap for logical rect (x, y, w, h) and captured image size."""
    x, y, w, h = (float(v) for v in rect)
    gw, gh = (1000.0, 1000.0) if scale_mode == "norm1000" else (float(img_w), float(img_h))
    return ShotMap(
        origin_x=x,
        origin_y=y,
        sx=w / max(gw, 1.0),
        sy=h / max(gh, 1.0),
        grid_w=gw,
        grid_h=gh,
        scale_mode=scale_mode,
    )


def to_screen(smap: ShotMap, x: float, y: float) -> tuple[int, int]:
    return (round(smap.origin_x + x * smap.sx), round(smap.origin_y + y * smap.sy))


def shot_fits(rect: Sequence[float], img_w: int, img_h: int,
              tolerance: float = 0.02) -> bool:
    """Verify screenshot aspect ratio matches target logical rectangle."""
    _, _, w, h = (float(v) for v in rect)
    if w <= 0 or h <= 0 or img_w <= 0 or img_h <= 0:
        return False
    return abs((w / h) / (img_w / img_h) - 1.0) <= tolerance


def snap_rect(rect: tuple[int, int, int, int],
              controls: Sequence[tuple[int, int, int, int]],
              *, min_iou: float = 0.35) -> Optional[tuple[int, int, int, int]]:
    """Snap a vision-predicted rect onto the best overlapping real UI control."""
    x, y, w, h = rect
    area = w * h
    if area <= 0:
        return None
    best: Optional[tuple[int, int, int, int]] = None
    best_fit = min_iou
    for b in controls:
        if len(b) != 4 or b[2] <= 0 or b[3] <= 0:
            continue
        b_area = b[2] * b[3]
        ratio = b_area / area
        if ratio < 0.4 or ratio > 2.5:
            continue
        ix = max(0, min(x + w, b[0] + b[2]) - max(x, b[0]))
        iy = max(0, min(y + h, b[1] + b[3]) - max(y, b[1]))
        inter = ix * iy
        union = area + b_area - inter
        fit = inter / union if union > 0 else 0.0
        if fit > best_fit:
            best_fit = fit
            best = (int(b[0]), int(b[1]), int(b[2]), int(b[3]))
    return best


def resolve_bbox_to_screen(
    bbox: BoundingBox,
    origin: tuple[int, int],
    logical_size: tuple[int, int],
    elements: Sequence[Any] = (),
    *,
    virtual_bounds: Optional[dict[str, int]] = None,
) -> Optional[tuple[int, int, int, int]]:
    """Convert a normalized 0–1000 bbox to a validated logical rect, snapping to UIA if close."""
    ox, oy = origin
    lw, lh = logical_size
    if lw <= 0 or lh <= 0:
        return None
    rect = bbox.to_screen_rect(ox, oy, lw, lh)
    rx, ry, rw, rh = rect
    if virtual_bounds:
        vl = int(virtual_bounds["left"])
        vt = int(virtual_bounds["top"])
        vr = vl + int(virtual_bounds["width"])
        vb = vt + int(virtual_bounds["height"])
        # Reject coordinates completely outside the desktop virtual bounds.
        if rx + rw <= vl or rx >= vr or ry + rh <= vt or ry >= vb:
            return None
        rx = max(vl, rx)
        ry = max(vt, ry)
        rw = max(2, min(rw, vr - rx))
        rh = max(2, min(rh, vb - ry))
        rect = (rx, ry, rw, rh)

    if elements:
        ctrl_rects = [
            (int(el.left), int(el.top), int(el.width), int(el.height))
            for el in elements
            if getattr(el, "width", 0) >= 2 and getattr(el, "height", 0) >= 2
        ]
        snapped = snap_rect(rect, ctrl_rects)
        if snapped is not None:
            return snapped
    return rect


def rematch_element(expected_role: str, expected_label: str,
                    expected_rect: Optional[tuple[int, int, int, int]],
                    fresh_elements: Sequence[Any]) -> Optional[Any]:
    """Re-find a UI control after the window updates by (role, label) + nearest distance."""
    want_label = str(expected_label or "").casefold().strip()
    want_role = str(expected_role or "").casefold().strip()
    if not want_label:
        return None
    hits = [
        el for el in fresh_elements
        if str(getattr(el, "label", "") or "").casefold().strip() == want_label
        and (not want_role or str(getattr(el, "role", "") or "").casefold().strip() == want_role)
    ]
    if not hits:
        # Looser fallback: substring match on label.
        hits = [
            el for el in fresh_elements
            if want_label in str(getattr(el, "label", "") or "").casefold()
        ]
    if not hits:
        return None
    if expected_rect is None:
        return hits[0]
    ex, ey = expected_rect[0], expected_rect[1]
    hits.sort(key=lambda el: math.hypot(int(el.left) - ex, int(el.top) - ey))
    return hits[0]


# ── Pen-mark / lasso shape classification (adapted from Roamies marks.mjs) ───

def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def shape_of(pts: Sequence[tuple[float, float]]) -> Optional[str]:
    """Classify a stroke as 'dot' | 'circle' | 'scribble' | 'underline' | 'line' | 'curve'."""
    if not pts:
        return None
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    diag = math.hypot(w, h)
    if diag < 12.0:
        return "dot"
    length = 0.0
    turns = 0
    prev_dir: Optional[int] = None
    for i in range(1, len(pts)):
        length += _dist(pts[i - 1], pts[i])
        dx = float(pts[i][0]) - float(pts[i - 1][0])
        if abs(dx) < 2.0:
            continue
        cur_dir = 1 if dx > 0 else -1
        if prev_dir is not None and cur_dir != prev_dir:
            turns += 1
        prev_dir = cur_dir
    gap = _dist(pts[0], pts[-1])
    if turns >= 4 and length > 3.0 * diag:
        return "scribble"
    if gap < 0.35 * diag and length > 1.6 * diag:
        return "circle"
    if length < 1.2 * gap:
        return "underline" if h < 0.3 * w else "line"
    return "curve"


def place_of(pt: tuple[float, float], rect: tuple[float, float, float, float]) -> str:
    rx, ry, rw, rh = rect
    rw = max(rw, 1.0)
    rh = max(rh, 1.0)
    col_idx = min(2, max(0, int(((pt[0] - rx) / rw) * 3)))
    row_idx = min(2, max(0, int(((pt[1] - ry) / rh) * 3)))
    col = ("left", "", "right")[col_idx]
    row = ("top", "", "bottom")[row_idx]
    where = " ".join(part for part in (row, col) if part) or "middle"
    return f"the {where}"


def describe_marks(strokes: Sequence[Sequence[tuple[float, float]]],
                   rect: tuple[float, float, float, float]) -> str:
    parts: list[str] = []
    for pts in list(strokes)[:8]:
        if not pts:
            continue
        shape = shape_of(pts)
        cx = sum(float(p[0]) for p in pts) / len(pts)
        cy = sum(float(p[1]) for p in pts) / len(pts)
        where = place_of((cx, cy), rect)
        if shape == "dot":
            parts.append(f"tapped {where}")
        elif shape == "circle":
            parts.append(f"circled something at {where}")
        elif shape == "scribble":
            parts.append(f"scribbled over something at {where}")
        elif shape == "underline":
            parts.append(f"underlined something at {where}")
        elif shape == "line":
            parts.append(f"drew a line from {place_of(pts[0], rect)} to {place_of(pts[-1], rect)}")
        else:
            parts.append(f"drew around {where}")
    if not parts:
        return ""
    joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + f", then {parts[-1]}"
    return f"The user's mark: {joined}. That is the area they mean."
