"""
core/visual_explainer/screen_capture.py — Multi-monitor, DPI-aware screen capture.

Reuses `core.screenview` (MSS + Windows UI Automation + per-monitor DPI) so
there is zero duplicated capture logic.
"""
from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from core import screenview


@dataclass
class CapturedFrame:
    image: Any                                    # PIL.Image.Image
    monitor: dict[str, int]                       # logical {"left","top","width","height"}
    scale: float                                  # image_px / logical_coord
    app_name: str = ""
    window_title: str = ""
    source: str = ""
    elements: list[Any] = field(default_factory=list)
    captured_at: float = field(default_factory=time.monotonic)
    region: Optional[tuple[int, int, int, int]] = None   # logical (left, top, width, height)
    stroke_note: str = ""

    @property
    def origin(self) -> tuple[int, int]:
        if self.region is not None:
            return (self.region[0], self.region[1])
        return (int(self.monitor["left"]), int(self.monitor["top"]))

    @property
    def logical_size(self) -> tuple[int, int]:
        if self.region is not None:
            return (self.region[2], self.region[3])
        return (int(self.monitor["width"]), int(self.monitor["height"]))


def capture_full_screen(monitor_index: Optional[int] = None,
                        *, look_tree: bool = True) -> CapturedFrame:
    """Capture an entire monitor (default: the active window's monitor)."""
    screenview.ensure_per_monitor_dpi()
    view = screenview.look() if look_tree else None
    mons = screenview.monitors()
    if monitor_index is not None and 0 <= monitor_index < len(mons):
        mon = mons[monitor_index]
    else:
        mon = screenview.monitor_rect(view)
    img, mon, scale = screenview.capture(mon)
    return CapturedFrame(
        image=img,
        monitor=dict(mon),
        scale=float(scale),
        app_name=getattr(view, "app", "") if view else "",
        window_title=getattr(view, "title", "") if view else "",
        source=getattr(view, "source", "screen") if view else "screen",
        elements=list(getattr(view, "elements", []) or []) if view else [],
    )


def capture_active_window() -> CapturedFrame:
    """Capture the foreground application's window bounds on its monitor."""
    screenview.ensure_per_monitor_dpi()
    view = screenview.look()
    mon = screenview.monitor_rect(view)
    img, mon, scale = screenview.capture(mon)
    wrect = getattr(view, "window_rect", None)
    if isinstance(wrect, (tuple, list)) and len(wrect) == 4:
        wl, wt, ww, wh = (int(v) for v in wrect)
        if ww >= 40 and wh >= 40:
            # Clamp to the captured monitor image.
            ml, mt = int(mon["left"]), int(mon["top"])
            x0 = max(0, round((wl - ml) * scale))
            y0 = max(0, round((wt - mt) * scale))
            x1 = min(img.width, round((wl + ww - ml) * scale))
            y1 = min(img.height, round((wt + wh - mt) * scale))
            if x1 - x0 >= 40 and y1 - y0 >= 40:
                crop = img.crop((x0, y0, x1, y1))
                return CapturedFrame(
                    image=crop,
                    monitor=dict(mon),
                    scale=float(scale),
                    app_name=view.app,
                    window_title=view.title,
                    source=view.source,
                    elements=list(view.elements or []),
                    region=(
                        round(ml + x0 / scale),
                        round(mt + y0 / scale),
                        round((x1 - x0) / scale),
                        round((y1 - y0) / scale),
                    ),
                )
    return CapturedFrame(
        image=img,
        monitor=dict(mon),
        scale=float(scale),
        app_name=view.app,
        window_title=view.title,
        source=view.source,
        elements=list(view.elements or []),
    )


def capture_region(rect: tuple[int, int, int, int],
                   *, include_tree: bool = True) -> Optional[CapturedFrame]:
    """Capture a specific logical desktop rectangle (left, top, width, height)."""
    left, top, width, height = (int(v) for v in rect)
    if width < 16 or height < 16:
        return None
    screenview.ensure_per_monitor_dpi()
    cx, cy = left + width // 2, top + height // 2
    mons = screenview.monitors()[1:] or screenview.monitors()
    mon = next(
        (
            m for m in mons
            if m["left"] <= cx < m["left"] + m["width"]
            and m["top"] <= cy < m["top"] + m["height"]
        ),
        mons[0] if mons else {"left": left, "top": top, "width": width, "height": height},
    )
    img, mon, scale = screenview.capture(mon)
    ml, mt = int(mon["left"]), int(mon["top"])
    x0 = max(0, round((left - ml) * scale))
    y0 = max(0, round((top - mt) * scale))
    x1 = min(img.width, round((left + width - ml) * scale))
    y1 = min(img.height, round((top + height - mt) * scale))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    crop = img.crop((x0, y0, x1, y1))
    view = screenview.look() if include_tree else None
    return CapturedFrame(
        image=crop,
        monitor=dict(mon),
        scale=float(scale),
        app_name=getattr(view, "app", "") if view else "",
        window_title=getattr(view, "title", "") if view else "",
        source="region",
        elements=list(getattr(view, "elements", []) or []) if view else [],
        region=(
            round(ml + x0 / scale),
            round(mt + y0 / scale),
            round((x1 - x0) / scale),
            round((y1 - y0) / scale),
        ),
    )


def capture_lasso(selection: dict[str, Any]) -> Optional[CapturedFrame]:
    """Capture a user-lassoed area payload from `player.request_screen_selection`."""
    from core.visual_explainer.ui_element_detector import describe_marks

    points = selection.get("points") or []
    if len(points) < 2:
        return None
    screen_rect = selection.get("screen_rect") or []
    dpr = float(selection.get("device_pixel_ratio") or 1.0)
    if len(screen_rect) == 4:
        sl, st, sw, sh = map(float, screen_rect)
        expected_w, expected_h = sw * dpr, sh * dpr
    else:
        sl = st = expected_w = expected_h = 0.0

    mons = screenview.monitors()[1:] or screenview.monitors()
    if expected_w > 0 and expected_h > 0 and mons:
        mon = min(mons, key=lambda m: abs(m["width"] - expected_w) + abs(m["height"] - expected_h))
    else:
        factor = screenview.scale_factor() or 1.0
        cx = sum(float(p[0]) for p in points) / len(points) / factor
        cy = sum(float(p[1]) for p in points) / len(points) / factor
        mon = next(
            (m for m in mons if m["left"] <= cx < m["left"] + m["width"]
             and m["top"] <= cy < m["top"] + m["height"]),
            mons[0],
        )

    img, mon, scale = screenview.capture(mon)
    if expected_w > 0 and expected_h > 0:
        img_pts = [((float(x) - sl) * dpr * scale, (float(y) - st) * dpr * scale) for x, y in points]
    else:
        factor = screenview.scale_factor() or 1.0
        img_pts = [((float(x) / factor - mon["left"]) * scale,
                    (float(y) / factor - mon["top"]) * scale) for x, y in points]

    x0 = max(0, int(min(p[0] for p in img_pts)) - 8)
    y0 = max(0, int(min(p[1] for p in img_pts)) - 8)
    x1 = min(img.width, int(max(p[0] for p in img_pts)) + 8)
    y1 = min(img.height, int(max(p[1] for p in img_pts)) + 8)
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None

    crop = img.crop((x0, y0, x1, y1))
    ml, mt = int(mon["left"]), int(mon["top"])
    region = (
        round(ml + x0 / scale),
        round(mt + y0 / scale),
        round((x1 - x0) / scale),
        round((y1 - y0) / scale),
    )
    global_pts = [(round(ml + px / scale), round(mt + py / scale)) for px, py in img_pts]
    stroke_note = describe_marks([global_pts], region)
    view = screenview.look()
    return CapturedFrame(
        image=crop,
        monitor=dict(mon),
        scale=float(scale),
        app_name=view.app,
        window_title=view.title,
        source="lasso",
        elements=list(view.elements or []),
        region=region,
        stroke_note=stroke_note,
    )


def encode_jpeg_bytes(image: Any, *, max_w: int = 1280, max_h: int = 800,
                      quality: int = 80) -> bytes:
    """Resize down if larger than (max_w, max_h) and return JPEG bytes."""
    from PIL import Image

    img = image
    factor = min(1.0, max_w / max(1, img.width), max_h / max(1, img.height))
    if factor < 1.0:
        img = img.resize(
            (max(1, int(img.width * factor)), max(1, int(img.height * factor))),
            Image.Resampling.BILINEAR,
        )
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality, optimize=False)
    return buf.getvalue()
