"""
core/visual_explainer/walkthrough_engine.py — Guided interactive walkthrough engine.

Manages numbered steps, waits for user clicks/hover, detects whether the
expected UI control was clicked, supports previous/next/repeat/skip/cancel,
and recovers gracefully when the UI changes using `rematch_element`.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Sequence

from core.visual_explainer.schemas import WalkthroughStep
from core.visual_explainer.ui_element_detector import rematch_element


@dataclass
class WalkthroughState:
    status: str = "idle"                 # idle | active | completed | cancelled
    app_name: str = ""
    steps: list[WalkthroughStep] = field(default_factory=list)
    current_index: int = 0
    click_padding_px: int = 12

    @property
    def current_step(self) -> Optional[WalkthroughStep]:
        if self.status != "active" or not (0 <= self.current_index < len(self.steps)):
            return None
        return self.steps[self.current_index]

    @property
    def total_steps(self) -> int:
        return len(self.steps)


class WalkthroughEngine:
    """Thread-safe state machine for step-by-step guided UI walkthroughs."""

    def __init__(self, on_change: Optional[Callable[[WalkthroughState], None]] = None):
        self._lock = threading.Lock()
        self._state = WalkthroughState()
        self._on_change = on_change
        self.stop_event = threading.Event()

    def state(self) -> WalkthroughState:
        with self._lock:
            return WalkthroughState(
                status=self._state.status,
                app_name=self._state.app_name,
                steps=list(self._state.steps),
                current_index=self._state.current_index,
                click_padding_px=self._state.click_padding_px,
            )

    def _emit(self) -> WalkthroughState:
        snap = self.state()
        if callable(self._on_change):
            try:
                self._on_change(snap)
            except Exception:
                pass
        return snap

    def start(self, steps: Sequence[WalkthroughStep], *, app_name: str = "") -> WalkthroughState:
        with self._lock:
            self.stop_event.clear()
            if not steps:
                self._state = WalkthroughState(status="idle", app_name=app_name, steps=[])
            else:
                self._state = WalkthroughState(
                    status="active",
                    app_name=app_name,
                    steps=list(steps),
                    current_index=0,
                )
        return self._emit()

    def next_step(self) -> WalkthroughState:
        with self._lock:
            if self._state.status != "active":
                return self.state()
            if self._state.current_index + 1 >= len(self._state.steps):
                self._state.status = "completed"
            else:
                self._state.current_index += 1
        return self._emit()

    def prev_step(self) -> WalkthroughState:
        with self._lock:
            if self._state.status != "active":
                return self.state()
            self._state.current_index = max(0, self._state.current_index - 1)
        return self._emit()

    def repeat_step(self) -> WalkthroughState:
        return self._emit()

    def skip_step(self) -> WalkthroughState:
        return self.next_step()

    def cancel(self) -> WalkthroughState:
        with self._lock:
            self.stop_event.set()
            self._state.status = "cancelled"
        return self._emit()

    def on_user_click(self, x: int, y: int) -> bool:
        """Return True and advance if the click hit the current step's target rect."""
        with self._lock:
            step = self._state.current_step
            if step is None or step.wait_for != "click" or step.resolved_rect is None:
                return False
            rx, ry, rw, rh = step.resolved_rect
            pad = self._state.click_padding_px
            hit = (rx - pad <= x <= rx + rw + pad) and (ry - pad <= y <= ry + rh + pad)
            if not hit:
                return False
            if self._state.current_index + 1 >= len(self._state.steps):
                self._state.status = "completed"
            else:
                self._state.current_index += 1
        self._emit()
        return True

    def refresh_current_step(self, fresh_elements: Sequence[Any]) -> Optional[tuple[int, int, int, int]]:
        """Attempt to relocate the current step's control if the UI moved or re-rendered."""
        with self._lock:
            step = self._state.current_step
            if step is None:
                return None
            match = rematch_element(
                step.expected_role,
                step.expected_label or step.target_description,
                step.resolved_rect,
                fresh_elements,
            )
            if match is None:
                return step.resolved_rect
            new_rect = (int(match.left), int(match.top), int(match.width), int(match.height))
            updated = step.model_copy(
                update={
                    "resolved_rect": new_rect,
                    "center": (new_rect[0] + new_rect[2] // 2, new_rect[1] + new_rect[3] // 2),
                }
            )
            self._state.steps[self._state.current_index] = updated
            return new_rect
