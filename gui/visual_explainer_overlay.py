"""
gui/visual_explainer_overlay.py — Transparent click-through Visual Pointer Overlay
and floating draggable/resizable Explanation Card widget (Qt main thread only).

Styled with `gui.theme.C` and `gui.style` fonts so live re-theming applies
cleanly. Visual highlight / beat marker concepts adapted from Roamies
(https://github.com/KenKaiii/Roamies, AGPL-3.0).
"""
from __future__ import annotations

import math
from typing import Any, Callable, Optional

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gui.style import hud_font, mono_font, scroll_css
from gui.theme import C, qcol


def _tone_color(tone: str) -> QColor:
    mapping = {
        "accent": C.PRI,
        "teal": C.PRI,
        "amber": C.ACC2,
        "coral": C.RED,
        "red": C.RED,
        "lime": C.GREEN,
        "sky": C.PRI_DIM,
        "white": C.TEXT,
    }
    return qcol(mapping.get(str(tone or "accent").lower(), C.PRI))


class VisualPointerOverlay(QWidget):
    """Frameless, always-on-top, click-through overlay for glowing highlights,
    numbered step markers, arrow connectors, and floating tooltips."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._markers: list[dict[str, Any]] = []
        self._active_index: int = 0
        self._pulse_phase: float = 0.0

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 fps smooth pulse animation
        self._timer.timeout.connect(self._tick)

    def _fit_virtual_screen(self) -> None:
        try:
            from core import screenview
            vr = screenview.virtual_rect()
            self.setGeometry(int(vr["left"]), int(vr["top"]),
                             int(vr["width"]), int(vr["height"]))
        except Exception:
            pass

    def show_markers(self, markers: list[dict[str, Any]], *, active_index: int = 0) -> None:
        self._markers = [m for m in (markers or []) if isinstance(m, dict) and m.get("rect")]
        self._active_index = max(0, min(active_index, max(0, len(self._markers) - 1)))
        if not self._markers:
            self.clear_markers()
            return
        self._fit_virtual_screen()
        self.show()
        self.raise_()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def set_active_index(self, index: int) -> None:
        if not self._markers:
            return
        self._active_index = max(0, min(int(index), len(self._markers) - 1))
        self.update()

    def clear_markers(self) -> None:
        self._markers = []
        self._timer.stop()
        self.hide()
        self.update()

    def _tick(self) -> None:
        self._pulse_phase = (self._pulse_phase + 0.14) % (2.0 * math.pi)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._markers:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ox, oy = self.x(), self.y()
        pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)

        # Draw arrow connectors between sequential markers.
        if len(self._markers) > 1:
            for i in range(len(self._markers) - 1):
                r1 = self._markers[i]["rect"]
                r2 = self._markers[i + 1]["rect"]
                p1 = QPointF(r1[0] - ox + r1[2] / 2.0, r1[1] - oy + r1[3] / 2.0)
                p2 = QPointF(r2[0] - ox + r2[2] / 2.0, r2[1] - oy + r2[3] / 2.0)
                conn_col = _tone_color(self._markers[i].get("tone", "accent"))
                conn_col.setAlpha(120 if i == self._active_index else 65)
                pen = QPen(conn_col, 2.0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawLine(p1, p2)
                self._draw_arrowhead(painter, p1, p2, conn_col)

        for idx, marker in enumerate(self._markers):
            rx, ry, rw, rh = marker["rect"]
            rect = QRectF(rx - ox, ry - oy, max(8, rw), max(8, rh))
            is_active = idx == self._active_index
            base = _tone_color(marker.get("tone", "accent"))

            # Outer glowing ring.
            glow_pad = (6.0 + 6.0 * pulse) if is_active else 3.0
            glow_col = QColor(base)
            glow_col.setAlpha(int(70 + 85 * pulse) if is_active else 45)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(glow_col, 6.0 if is_active else 3.0))
            painter.drawRoundedRect(rect.adjusted(-glow_pad, -glow_pad, glow_pad, glow_pad), 8, 8)

            # Crisp inner highlight border.
            inner_col = QColor(base)
            inner_col.setAlpha(245 if is_active else 155)
            painter.setPen(QPen(inner_col, 2.4 if is_active else 1.5))
            painter.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 6, 6)

            # Numbered badge marker at top-left corner.
            num = str(marker.get("number") or (idx + 1))
            badge_r = 12.0 if is_active else 10.0
            badge_c = QPointF(rect.left() - 2, rect.top() - 2)
            painter.setBrush(QBrush(inner_col))
            painter.setPen(QPen(qcol("#001018"), 1.5))
            painter.drawEllipse(badge_c, badge_r, badge_r)
            painter.setPen(qcol("#001018"))
            painter.setFont(hud_font(9 if is_active else 8, QFont.Weight.Bold))
            painter.drawText(
                QRectF(badge_c.x() - badge_r, badge_c.y() - badge_r, badge_r * 2, badge_r * 2),
                Qt.AlignmentFlag.AlignCenter,
                num,
            )

            # Floating tooltip beside the active marker (or when label is short).
            tip = str(marker.get("tooltip") or marker.get("label") or "").strip()
            if tip and (is_active or len(self._markers) <= 3):
                self._draw_tooltip(painter, rect, tip[:110], base, is_active)

        painter.end()

    def _draw_arrowhead(self, painter: QPainter, p1: QPointF, p2: QPointF, color: QColor) -> None:
        angle = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
        size = 10.0
        a1 = QPointF(p2.x() - size * math.cos(angle - 0.45), p2.y() - size * math.sin(angle - 0.45))
        a2 = QPointF(p2.x() - size * math.cos(angle + 0.45), p2.y() - size * math.sin(angle + 0.45))
        path = QPainterPath()
        path.moveTo(p2)
        path.lineTo(a1)
        path.lineTo(a2)
        path.closeSubpath()
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(path)

    def _draw_tooltip(self, painter: QPainter, target: QRectF, text: str,
                      accent: QColor, is_active: bool) -> None:
        painter.setFont(hud_font(9, QFont.Weight.DemiBold if is_active else QFont.Weight.Normal))
        fm = painter.fontMetrics()
        max_w = min(320, max(120, self.width() - 40))
        text_rect = fm.boundingRect(0, 0, max_w - 18, 120,
                                    Qt.TextFlag.TextWordWrap, text)
        tw = text_rect.width() + 18
        th = text_rect.height() + 12
        tx = min(max(8.0, target.left()), max(8.0, self.width() - tw - 8.0))
        ty = target.bottom() + 12.0
        if ty + th > self.height() - 10.0:
            ty = max(8.0, target.top() - th - 12.0)

        box = QRectF(tx, ty, tw, th)
        bg = QColor(0, 10, 18, 232 if is_active else 190)
        painter.setBrush(QBrush(bg))
        border = QColor(accent)
        border.setAlpha(220 if is_active else 130)
        painter.setPen(QPen(border, 1.5))
        painter.drawRoundedRect(box, 6, 6)
        painter.setPen(qcol(C.TEXT))
        painter.drawText(
            box.adjusted(9, 6, -9, -6),
            Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            text,
        )


class _DiagramWidget(QWidget):
    """Lightweight renderer for flowcharts, timelines, and bar charts inside cards."""

    def __init__(self, card_type: str, data: dict[str, Any], parent=None):
        super().__init__(parent)
        self._type = card_type
        self._data = data
        self.setMinimumHeight(140)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), qcol("#000c14"))
        accent = qcol(C.PRI)
        text_col = qcol(C.TEXT)
        dim_col = qcol(C.TEXT_DIM)

        if self._type == "bars":
            bars = [b for b in (self._data.get("bars") or []) if isinstance(b, dict)][:10]
            if bars:
                vals = [max(0.0, float(b.get("value") or 0.0)) for b in bars]
                vmax = max(vals) or 1.0
                pad_l, pad_r, pad_t, pad_b = 16, 16, 20, 28
                slot = max(18, (w - pad_l - pad_r) / len(bars))
                p.setFont(hud_font(8))
                for i, b in enumerate(bars):
                    bh = (vals[i] / vmax) * max(20, h - pad_t - pad_b)
                    bx = pad_l + i * slot + slot * 0.18
                    bw = max(10, slot * 0.64)
                    by = h - pad_b - bh
                    col = _tone_color(b.get("tone", "accent"))
                    p.fillRect(QRectF(bx, by, bw, bh), col)
                    p.setPen(text_col)
                    p.drawText(QRectF(bx - 6, by - 16, bw + 12, 14),
                               Qt.AlignmentFlag.AlignCenter, f"{vals[i]:g}")
                    p.setPen(dim_col)
                    p.drawText(QRectF(bx - 8, h - pad_b + 4, bw + 16, 20),
                               Qt.AlignmentFlag.AlignCenter, str(b.get("label") or "")[:10])
        elif self._type == "timeline":
            events = [e for e in (self._data.get("events") or []) if isinstance(e, dict)][:8]
            if events:
                y_line = h * 0.45
                p.setPen(QPen(accent, 2.0))
                p.drawLine(QPointF(24, y_line), QPointF(w - 24, y_line))
                step = (w - 48) / max(1, len(events) - 1) if len(events) > 1 else 0
                for i, ev in enumerate(events):
                    x = 24 + i * step if len(events) > 1 else w / 2.0
                    p.setBrush(QBrush(accent))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(QPointF(x, y_line), 5.5, 5.5)
                    p.setFont(hud_font(8, QFont.Weight.Bold))
                    p.setPen(qcol(C.ACC2))
                    p.drawText(QRectF(x - 44, y_line - 28, 88, 18),
                               Qt.AlignmentFlag.AlignCenter, str(ev.get("when") or "")[:12])
                    p.setFont(hud_font(8))
                    p.setPen(text_col)
                    p.drawText(QRectF(x - 48, y_line + 12, 96, 44),
                               Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
                               str(ev.get("text") or "")[:36])
        elif self._type == "flowchart":
            nodes = [n for n in (self._data.get("nodes") or []) if isinstance(n, dict)][:8]
            if nodes:
                gap = 18.0
                nw = max(72.0, (w - 24.0 - gap * (len(nodes) - 1)) / len(nodes))
                nh = 48.0
                ny = (h - nh) / 2.0
                p.setFont(hud_font(8, QFont.Weight.DemiBold))
                for i, node in enumerate(nodes):
                    nx = 12.0 + i * (nw + gap)
                    rect = QRectF(nx, ny, nw, nh)
                    col = _tone_color(node.get("tone", "accent"))
                    p.setBrush(QBrush(QColor(0, 18, 28)))
                    p.setPen(QPen(col, 1.8))
                    p.drawRoundedRect(rect, 8, 8)
                    p.setPen(text_col)
                    p.drawText(rect.adjusted(4, 4, -4, -4),
                               Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                               str(node.get("text") or node.get("id") or "")[:28])
                    if i + 1 < len(nodes):
                        p.setPen(QPen(accent, 1.8))
                        p.drawLine(QPointF(rect.right(), ny + nh / 2.0),
                                   QPointF(rect.right() + gap, ny + nh / 2.0))
        p.end()


class ExplanationCardWidget(QFrame):
    """Floating, draggable, resizable, pinnable explanation card with walkthrough
    controls, regenerate, follow-up input, and rich content rendering."""

    closed = pyqtSignal()
    regenerate_requested = pyqtSignal()
    followup_submitted = pyqtSignal(str)
    walkthrough_action = pyqtSignal(str)  # prev | next | repeat | skip | cancel

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumSize(320, 200)
        self.resize(400, 340)
        self._pinned = False
        self._minimized = False
        self._drag_offset: Optional[QPoint] = None
        self._normal_geo = None
        self._maximized = False

        self.setStyleSheet(f"""
            ExplanationCardWidget {{
                background: rgba(0, 10, 18, 242);
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # Header (drag handle + controls)
        hdr = QHBoxLayout()
        hdr.setSpacing(4)
        self._title_lbl = QLabel("VISUAL EXPLANATION")
        self._title_lbl.setFont(hud_font(10, QFont.Weight.Bold))
        self._title_lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(self._title_lbl, 1)

        def _hdr_btn(txt: str, tip: str, slot: Callable[[], None]) -> QPushButton:
            b = QPushButton(txt)
            b.setFixedSize(24, 22)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {C.TEXT_DIM}; "
                f"border: 1px solid {C.BORDER}; border-radius: 3px; }}"
                f"QPushButton:hover {{ color: {C.PRI}; border: 1px solid {C.PRI}; }}"
            )
            b.clicked.connect(slot)
            hdr.addWidget(b)
            return b

        self._pin_btn = _hdr_btn("📌", "Pin / Unpin", self._toggle_pin)
        _hdr_btn("⟳", "Regenerate", self.regenerate_requested.emit)
        _hdr_btn("—", "Minimize / Restore", self._toggle_minimize)
        _hdr_btn("□", "Maximize / Restore", self._toggle_maximize)
        _hdr_btn("✕", "Close", self._close_card)
        root.addLayout(hdr)

        # Scrollable body container
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(scroll_css())
        self._body = QWidget()
        self._body.setStyleSheet("background: transparent;")
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(2, 2, 2, 2)
        self._body_lay.setSpacing(6)
        self._scroll.setWidget(self._body)
        root.addWidget(self._scroll, 1)

        # Walkthrough navigation bar (hidden when not in walkthrough mode)
        self._wt_bar = QWidget()
        wt_lay = QHBoxLayout(self._wt_bar)
        wt_lay.setContentsMargins(0, 0, 0, 0)
        wt_lay.setSpacing(4)
        for label, act in (("◀ Prev", "prev"), ("Repeat", "repeat"),
                           ("Skip", "skip"), ("Next ▶", "next"), ("Cancel", "cancel")):
            btn = QPushButton(label)
            btn.setFont(hud_font(8, QFont.Weight.Bold))
            btn.setFixedHeight(24)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {C.PRI if act != 'cancel' else C.RED}; "
                f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 0 6px; }}"
                f"QPushButton:hover {{ border: 1px solid {C.PRI}; }}"
            )
            btn.clicked.connect(lambda _=False, a=act: self.walkthrough_action.emit(a))
            wt_lay.addWidget(btn)
        self._wt_bar.hide()
        root.addWidget(self._wt_bar)

        # Follow-up question row
        fu_row = QHBoxLayout()
        fu_row.setSpacing(4)
        self._fu_input = QLineEdit()
        self._fu_input.setPlaceholderText("Ask a follow-up…")
        self._fu_input.setFont(hud_font(9))
        self._fu_input.setFixedHeight(26)
        self._fu_input.setStyleSheet(
            f"QLineEdit {{ background: #000d14; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 2px 6px; }}"
            f"QLineEdit:focus {{ border: 1px solid {C.PRI}; }}"
        )
        self._fu_input.returnPressed.connect(self._send_followup)
        fu_row.addWidget(self._fu_input, 1)

        send_btn = QPushButton("Ask")
        send_btn.setFont(hud_font(8, QFont.Weight.Bold))
        send_btn.setFixedHeight(26)
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {C.PRI}; "
            f"border: 1px solid {C.PRI_DIM}; border-radius: 3px; padding: 0 10px; }}"
            f"QPushButton:hover {{ border: 1px solid {C.PRI}; }}"
        )
        send_btn.clicked.connect(self._send_followup)
        fu_row.addWidget(send_btn)
        fu_row.addWidget(QSizeGrip(self))
        root.addLayout(fu_row)

    def load_card(self, card: dict[str, Any], *, walkthrough: bool = False) -> None:
        self._title_lbl.setText(str(card.get("title") or "VISUAL EXPLANATION").upper()[:46])
        while self._body_lay.count():
            item = self._body_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        ctype = str(card.get("card_type") or "text").lower()
        summary = str(card.get("summary") or "").strip()
        if summary:
            lbl = QLabel(summary)
            lbl.setWordWrap(True)
            lbl.setFont(hud_font(9))
            lbl.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
            self._body_lay.addWidget(lbl)

        if ctype in ("bars", "timeline", "flowchart"):
            self._body_lay.addWidget(_DiagramWidget(ctype, card))

        if ctype == "code" and card.get("code"):
            ed = QTextEdit()
            ed.setReadOnly(True)
            ed.setPlainText(str(card["code"]))
            ed.setFont(mono_font(9))
            ed.setMinimumHeight(110)
            ed.setStyleSheet(
                f"QTextEdit {{ background: #000a10; color: {C.GREEN}; "
                f"border: 1px solid {C.BORDER}; border-radius: 4px; padding: 6px; }}"
            )
            self._body_lay.addWidget(ed)

        if ctype == "table" and card.get("columns"):
            cols = list(card["columns"])
            rows = list(card.get("rows") or [])
            tbl = QTableWidget(len(rows), len(cols))
            tbl.setHorizontalHeaderLabels([str(c) for c in cols])
            for r_i, row in enumerate(rows):
                for c_i, val in enumerate(row[: len(cols)]):
                    tbl.setItem(r_i, c_i, QTableWidgetItem(str(val)))
            tbl.setMinimumHeight(120)
            tbl.setStyleSheet(
                f"QTableWidget {{ background: #000a10; color: {C.TEXT}; "
                f"border: 1px solid {C.BORDER}; gridline-color: {C.BORDER}; }}"
            )
            self._body_lay.addWidget(tbl)

        for item in (card.get("items") or []):
            row_lbl = QLabel(f"• {item}")
            row_lbl.setWordWrap(True)
            row_lbl.setFont(hud_font(9))
            row_lbl.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
            self._body_lay.addWidget(row_lbl)

        if ctype == "quiz" and card.get("questions"):
            for idx, q in enumerate(card["questions"][:5], start=1):
                q_lbl = QLabel(f"Q{idx}: {q.get('question') or q.get('text') or ''}")
                q_lbl.setWordWrap(True)
                q_lbl.setFont(hud_font(9, QFont.Weight.DemiBold))
                q_lbl.setStyleSheet(f"color: {C.ACC2}; background: transparent;")
                self._body_lay.addWidget(q_lbl)
                opts = q.get("options") or []
                answer = str(q.get("answer") or "").strip().casefold()
                feedback = QLabel("")
                feedback.setFont(hud_font(8))
                feedback.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
                for opt in opts[:4]:
                    opt_s = str(opt)
                    btn = QPushButton(opt_s)
                    btn.setFont(hud_font(8))
                    btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn.setStyleSheet(
                        f"QPushButton {{ text-align: left; background: #000d14; color: {C.TEXT}; "
                        f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 3px 8px; }}"
                        f"QPushButton:hover {{ border: 1px solid {C.PRI}; }}"
                    )
                    btn.clicked.connect(
                        lambda _=False, chosen=opt_s, ans=answer, fb=feedback, note=str(q.get("explain") or ""):
                        self._grade_quiz_option(chosen, ans, fb, note)
                    )
                    self._body_lay.addWidget(btn)
                self._body_lay.addWidget(feedback)

        self._body_lay.addStretch(1)
        self._wt_bar.setVisible(bool(walkthrough))
        self.show()
        self.raise_()

    def _grade_quiz_option(self, chosen: str, answer: str,
                           feedback: QLabel, note: str) -> None:
        ok = bool(answer) and chosen.strip().casefold() == answer
        col = C.GREEN if ok else C.RED
        verdict = "✓ Correct" if ok else f"✗ Answer: {answer}"
        if note:
            verdict += f" — {note}"
        feedback.setStyleSheet(f"color: {col}; background: transparent;")
        feedback.setText(verdict[:160])

    def _toggle_pin(self) -> None:
        self._pinned = not self._pinned
        self._pin_btn.setStyleSheet(
            f"QPushButton {{ background: {C.PRI_GHO if self._pinned else 'transparent'}; "
            f"color: {C.PRI if self._pinned else C.TEXT_DIM}; "
            f"border: 1px solid {C.PRI if self._pinned else C.BORDER}; border-radius: 3px; }}"
        )

    def _toggle_minimize(self) -> None:
        self._minimized = not self._minimized
        self._scroll.setVisible(not self._minimized)
        self._fu_input.setVisible(not self._minimized)
        if self._minimized:
            self._normal_geo = self.geometry()
            self.setFixedHeight(44)
        else:
            self.setMinimumHeight(200)
            self.setMaximumHeight(16777215)
            if self._normal_geo is not None:
                self.setGeometry(self._normal_geo)

    def _toggle_maximize(self) -> None:
        self._maximized = not self._maximized
        if self._maximized:
            self._normal_geo = self.geometry()
            screen = self.screen()
            if screen is not None:
                self.setGeometry(screen.availableGeometry().adjusted(24, 24, -24, -24))
        elif self._normal_geo is not None:
            self.setGeometry(self._normal_geo)

    def _send_followup(self) -> None:
        text = self._fu_input.text().strip()
        if text:
            self._fu_input.clear()
            self.followup_submitted.emit(text)

    def _close_card(self) -> None:
        if self._pinned:
            return
        self.hide()
        self.closed.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)
