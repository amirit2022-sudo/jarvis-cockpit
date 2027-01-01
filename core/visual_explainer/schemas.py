"""
core/visual_explainer/schemas.py — Pydantic schemas & defensive JSON parsing.

Defensive near-JSON parsing (`loosen_json` / `unjson`) and reading-time
estimation (`estimate_read_secs`) are adapted from Roamies `draw.mjs`
(https://github.com/KenKaiii/Roamies, AGPL-3.0).
"""
from __future__ import annotations

import json
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class BoundingBox(BaseModel):
    """Normalized 0–1000 bounding box [ymin, xmin, ymax, xmax]."""

    ymin: float = Field(ge=0.0, le=1000.0)
    xmin: float = Field(ge=0.0, le=1000.0)
    ymax: float = Field(ge=0.0, le=1000.0)
    xmax: float = Field(ge=0.0, le=1000.0)

    @field_validator("ymax")
    @classmethod
    def _check_y_order(cls, v: float, info) -> float:
        ymin = info.data.get("ymin")
        if ymin is not None and v < ymin:
            raise ValueError("ymax must be >= ymin")
        return v

    @field_validator("xmax")
    @classmethod
    def _check_x_order(cls, v: float, info) -> float:
        xmin = info.data.get("xmin")
        if xmin is not None and v < xmin:
            raise ValueError("xmax must be >= xmin")
        return v

    @classmethod
    def from_list(cls, vals: Any) -> Optional["BoundingBox"]:
        if not isinstance(vals, (list, tuple)) or len(vals) != 4:
            return None
        try:
            y0, x0, y1, x1 = (float(v) for v in vals)
            # Clamp slightly out-of-range guesses only within small slop.
            if min(y0, x0, y1, x1) < -5 or max(y0, x0, y1, x1) > 1005:
                return None
            y0, y1 = max(0.0, min(1000.0, y0)), max(0.0, min(1000.0, y1))
            x0, x1 = max(0.0, min(1000.0, x0)), max(0.0, min(1000.0, x1))
            if y1 < y0:
                y0, y1 = y1, y0
            if x1 < x0:
                x0, x1 = x1, x0
            if (x1 - x0) < 1.0 or (y1 - y0) < 1.0:
                return None
            return cls(ymin=y0, xmin=x0, ymax=y1, xmax=x1)
        except Exception:
            return None

    def to_screen_rect(self, origin_x: int, origin_y: int,
                       width: int, height: int) -> tuple[int, int, int, int]:
        """Return (left, top, w, h) in logical desktop coordinates."""
        left = round(origin_x + (self.xmin / 1000.0) * width)
        top = round(origin_y + (self.ymin / 1000.0) * height)
        right = round(origin_x + (self.xmax / 1000.0) * width)
        bottom = round(origin_y + (self.ymax / 1000.0) * height)
        return (left, top, max(2, right - left), max(2, bottom - top))

    def center(self, origin_x: int, origin_y: int,
               width: int, height: int) -> tuple[int, int]:
        left, top, w, h = self.to_screen_rect(origin_x, origin_y, width, height)
        return (left + w // 2, top + h // 2)


class UIElementResult(BaseModel):
    description: str
    element_type: str = "control"
    bbox: Optional[BoundingBox] = None
    center_x: Optional[int] = None
    center_y: Optional[int] = None
    explanation: str = ""
    suggested_action: str = ""
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    origin: str = "vision"
    resolved_rect: Optional[tuple[int, int, int, int]] = None


class WalkthroughStep(BaseModel):
    step_number: int = Field(ge=1)
    title: str
    instruction: str
    target_description: str = ""
    element_type: str = "control"
    bbox: Optional[BoundingBox] = None
    center: Optional[tuple[int, int]] = None
    suggested_action: str = "click"
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    wait_for: Literal["click", "hover", "none"] = "click"
    tone: str = "accent"
    resolved_rect: Optional[tuple[int, int, int, int]] = None
    expected_label: str = ""
    expected_role: str = ""


class ExplanationCardData(BaseModel):
    card_type: Literal[
        "text", "steps", "code", "flowchart", "timeline", "table", "quiz", "bars"
    ] = "text"
    title: str = "Visual Explanation"
    summary: str = ""
    items: list[str] = Field(default_factory=list)
    code: str = ""
    language: str = ""
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    links: list[dict[str, Any]] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    bars: list[dict[str, Any]] = Field(default_factory=list)
    questions: list[dict[str, Any]] = Field(default_factory=list)
    unit: str = ""
    read_secs: int = 8


class VisualExplanation(BaseModel):
    summary: str = ""
    app_name: str = ""
    elements: list[UIElementResult] = Field(default_factory=list)
    steps: list[WalkthroughStep] = Field(default_factory=list)
    card: Optional[ExplanationCardData] = None
    provider_used: str = ""
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


def estimate_read_secs(text: str) -> int:
    """~200 wpm reading time, clamped to 3–30s (adapted from Roamies readSecs)."""
    words = len(str(text or "").split())
    if words == 0:
        return 4
    return max(3, min(30, round(words / 3.3)))


def loosen_json(s: str) -> Optional[str]:
    """Repair Python-style near-JSON (single quotes, True/False/None, trailing commas)."""
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in ('"', "'"):
            j = i + 1
            buf: list[str] = []
            while j < n and s[j] != c:
                if s[j] == "\\" and j + 1 < n:
                    j += 1
                    buf.append("'" if s[j] == "'" else f"\\{s[j]}")
                else:
                    ch = s[j]
                    if ch == '"':
                        buf.append('\\"')
                    elif ord(ch) < 32:
                        buf.append(json.dumps(ch)[1:-1])
                    else:
                        buf.append(ch)
                j += 1
            if j >= n:
                return None
            out.append(f'"{"".join(buf)}"')
            i = j + 1
        elif c.isalpha() or c in "_$":
            m = re.match(r"[\w$]+", s[i:])
            if not m:
                return None
            word = m.group(0)
            after = s[i + len(word) :].lstrip()[:1]
            lit = {
                "True": "true",
                "False": "false",
                "None": "null",
                "true": "true",
                "false": "false",
                "null": "null",
            }.get(word)
            if after == ":":
                out.append(json.dumps(word))
            elif lit is not None:
                out.append(lit)
            else:
                return None
            i += len(word)
        elif c == "," and re.match(r"^\s*[\]}]", s[i + 1 :]):
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def parse_json_object(raw: str) -> Optional[dict[str, Any]]:
    """Extract and parse a JSON object from raw model output."""
    text = str(raw or "").strip()
    if not text:
        return None
    # Strip markdown code fences if present.
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    # Narrow to outer braces.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass
    repaired = loosen_json(text)
    if repaired:
        try:
            parsed = json.loads(repaired)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def parse_explanation_json(raw: str, *, app_name: str = "",
                           provider_used: str = "") -> Optional[VisualExplanation]:
    """Parse a model's JSON response into a validated VisualExplanation."""
    data = parse_json_object(raw)
    if data is None:
        return None

    elements: list[UIElementResult] = []
    for item in data.get("elements") or []:
        if not isinstance(item, dict):
            continue
        bbox = BoundingBox.from_list(item.get("bbox") or item.get("box_2d"))
        try:
            conf = float(item.get("confidence", 0.7))
        except (TypeError, ValueError):
            conf = 0.5
        elements.append(
            UIElementResult(
                description=str(item.get("description") or item.get("label") or "UI control")[:120],
                element_type=str(item.get("element_type") or item.get("type") or "control")[:40],
                bbox=bbox,
                explanation=str(item.get("explanation") or "")[:400],
                suggested_action=str(item.get("suggested_action") or "")[:120],
                confidence=max(0.0, min(1.0, conf)),
                origin="vision",
            )
        )

    steps: list[WalkthroughStep] = []
    for idx, item in enumerate(data.get("steps") or data.get("walkthrough_steps") or [], start=1):
        if not isinstance(item, dict):
            continue
        bbox = BoundingBox.from_list(item.get("bbox") or item.get("box_2d"))
        wait_for = str(item.get("wait_for") or "click").lower()
        if wait_for not in ("click", "hover", "none"):
            wait_for = "click"
        try:
            conf = float(item.get("confidence", 0.75))
        except (TypeError, ValueError):
            conf = 0.5
        steps.append(
            WalkthroughStep(
                step_number=idx,
                title=str(item.get("title") or f"Step {idx}")[:80],
                instruction=str(item.get("instruction") or item.get("text") or "")[:300],
                target_description=str(item.get("target_description") or item.get("target") or "")[:120],
                element_type=str(item.get("element_type") or item.get("type") or "control")[:40],
                bbox=bbox,
                suggested_action=str(item.get("suggested_action") or "click")[:80],
                confidence=max(0.0, min(1.0, conf)),
                wait_for=wait_for,
                tone=str(item.get("tone") or "accent")[:20],
                expected_label=str(item.get("expected_label") or item.get("target") or "")[:120],
                expected_role=str(item.get("expected_role") or "")[:40],
            )
        )

    summary = str(data.get("summary") or data.get("explanation") or "").strip()[:1200]
    card: Optional[ExplanationCardData] = None
    raw_card = data.get("card")
    if isinstance(raw_card, dict):
        ctype = str(raw_card.get("card_type") or raw_card.get("type") or "text").lower()
        if ctype not in ("text", "steps", "code", "flowchart", "timeline", "table", "quiz", "bars"):
            ctype = "text"
        card_text = str(raw_card.get("summary") or raw_card.get("text") or summary)[:1600]
        card = ExplanationCardData(
            card_type=ctype,
            title=str(raw_card.get("title") or "Visual Explanation")[:80],
            summary=card_text,
            items=[str(x)[:180] for x in (raw_card.get("items") or [])][:12],
            code=str(raw_card.get("code") or "")[:4000],
            language=str(raw_card.get("language") or "")[:24],
            nodes=[x for x in (raw_card.get("nodes") or []) if isinstance(x, dict)][:16],
            links=[x for x in (raw_card.get("links") or []) if isinstance(x, dict)][:24],
            events=[x for x in (raw_card.get("events") or []) if isinstance(x, dict)][:12],
            columns=[str(c)[:40] for c in (raw_card.get("columns") or [])][:8],
            rows=[
                [str(cell)[:100] for cell in r][:8]
                for r in (raw_card.get("rows") or [])
                if isinstance(r, list)
            ][:16],
            bars=[x for x in (raw_card.get("bars") or []) if isinstance(x, dict)][:12],
            questions=[x for x in (raw_card.get("questions") or []) if isinstance(x, dict)][:20],
            unit=str(raw_card.get("unit") or "")[:16],
            read_secs=estimate_read_secs(card_text),
        )
    elif summary or steps:
        card = ExplanationCardData(
            card_type="steps" if steps else "text",
            title=f"{app_name} Guide" if (steps and app_name) else ("Walkthrough" if steps else "Visual Explanation"),
            summary=summary,
            items=[f"{s.step_number}. {s.instruction}" for s in steps] if steps else [],
            read_secs=estimate_read_secs(summary),
        )

    try:
        overall_conf = float(data.get("confidence", 0.75))
    except (TypeError, ValueError):
        overall_conf = 0.6

    return VisualExplanation(
        summary=summary,
        app_name=str(data.get("app_name") or app_name)[:80],
        elements=elements,
        steps=steps,
        card=card,
        provider_used=provider_used,
        confidence=max(0.0, min(1.0, overall_conf)),
    )
