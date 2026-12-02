"""
ui/frametime_graph.py
Real-time frametime & jitter oscilloscope with cached drawing primitives (Zero GC Allocation loop).
"""
from collections import deque
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtGui import (
    QPainter, QColor, QFont, QPen, QBrush, QPainterPath, QLinearGradient
)
from PyQt6.QtCore import Qt, QPointF, QRectF
from ui import theme


class FrametimeOscilloscope(QWidget):
    """
    Real-time frametime and jitter oscilloscope widget.
    Fully optimized with pre-allocated and cached pens, brushes, colors, fonts,
    paths, and gradients to eliminate garbage collection spikes and event loop
    rendering lag during gaming.
    """

    def __init__(self, max_points: int = 60, parent=None):
        super().__init__(parent)
        self.max_points = max(2, int(max_points))
        self.samples = deque([0.5] * self.max_points, maxlen=self.max_points)
        self.stutter_count = 0
        self.one_percent_low_ms = 0.5
        self.avg_ms = 0.5
        self._sum_samples = 0.5 * self.max_points
        self.setFixedHeight(125)

        # Pre-allocated and cached graphics objects (Zero-allocation paint path)
        self._color_bg = QColor("#F8FAFC")
        self._pen_border = QPen(QColor(theme.BORDER), 1)
        self._pen_target_144 = QPen(QColor("#CBD5E1"), 1, Qt.PenStyle.DashLine)
        self._pen_target_dot = QPen(QColor(5, 150, 105, 120), 1, Qt.PenStyle.DotLine)
        self._pen_danger = QPen(QColor(theme.DANGER), 2)
        self._pen_success = QPen(QColor(theme.SUCCESS), 2)
        self._pen_spike_dot = QPen(QColor("#FFFFFF"), 1)
        self._brush_danger = QBrush(QColor(theme.DANGER))

        self._color_text_sec = QColor(theme.TEXT_SECONDARY)
        self._color_text_primary = QColor(theme.TEXT_PRIMARY)
        self._font_small = QFont("JetBrains Mono", 7)
        self._font_status = QFont("JetBrains Mono", 9, QFont.Weight.Bold)

        self._col_grad_0 = QColor(5, 150, 105, 50)
        self._col_grad_1 = QColor(5, 150, 105, 15)
        self._col_grad_2 = QColor(248, 250, 252)
        self._fill_grad = QLinearGradient(0, 0, 0, 125)
        self._fill_grad.setColorAt(0.0, self._col_grad_0)
        self._fill_grad.setColorAt(0.7, self._col_grad_1)
        self._fill_grad.setColorAt(1.0, self._col_grad_2)

        self._curve_path = QPainterPath()
        self._pt1 = QPointF()
        self._pt2 = QPointF()
        self._status_rect = QRectF()
        self._stats_dirty = False

    def push_sample(self, val_ms):
        try:
            val_float = float(val_ms)
            if val_float != val_float:  # NaN guard
                val_float = 0.5
        except (ValueError, TypeError):
            val_float = 0.5

        v = max(0.01, min(20.0, val_float))

        oldest = self.samples[0] if len(self.samples) == self.max_points else 0.5
        self.samples.append(v)
        self._sum_samples = self._sum_samples - oldest + v

        if v > 2.0:
            self.stutter_count += 1

        n = len(self.samples)
        if n > 0:
            self.avg_ms = self._sum_samples / max(1, n)
            if self.isVisible():
                sorted_samples = sorted(self.samples)
                p99_idx = min(n - 1, int(0.99 * (n - 1)))
                self.one_percent_low_ms = sorted_samples[p99_idx]
                self._stats_dirty = False
            else:
                self._stats_dirty = True

        # Only trigger repaint if widget is actually visible to save GPU/CPU cycles
        if self.isVisible():
            self.update()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return
        painter = QPainter(self)
        if not painter.isActive():
            return
        try:
            if self._stats_dirty and len(self.samples) > 0:
                sorted_samples = sorted(self.samples)
                p99_idx = min(len(sorted_samples) - 1, int(0.99 * (len(sorted_samples) - 1)))
                self.one_percent_low_ms = sorted_samples[p99_idx]
                self._stats_dirty = False
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            # Background and border
            painter.fillRect(0, 0, w, h, self._color_bg)
            painter.setPen(self._pen_border)
            painter.drawRect(0, 0, w - 1, h - 1)

            max_scale_ms = 10.0

            def y_from_ms(ms: float) -> int:
                return int(h - 12 - (ms / max_scale_ms) * (h - 24))

            # Target Reference Lines
            y_144 = y_from_ms(6.94)
            painter.setPen(self._pen_target_144)
            painter.drawLine(0, y_144, w, y_144)
            painter.setFont(self._font_small)
            painter.setPen(self._color_text_sec)
            painter.drawText(6, y_144 - 2, "144Hz Target (6.94ms)")

            y_240 = y_from_ms(4.17)
            painter.drawLine(0, y_240, w, y_240)
            painter.drawText(6, y_240 - 2, "240Hz Target (4.17ms)")

            y_target = y_from_ms(0.5)
            painter.setPen(self._pen_target_dot)
            painter.drawLine(0, y_target, w, y_target)

            # Plot frametime curve (Zero-GC path: reuse pre-allocated path and points)
            n_samples = len(self.samples)
            if n_samples > 1:
                step_x = w / (self.max_points - 1)
                self._curve_path.clear()
                self._curve_path.moveTo(0, h)

                prev_x = 0.0
                prev_y = float(y_from_ms(self.samples[0]))
                self._curve_path.lineTo(prev_x, prev_y)

                for i in range(1, n_samples):
                    px = i * step_x
                    ms = self.samples[i]
                    py = float(y_from_ms(ms))
                    self._curve_path.lineTo(px, py)

                    self._pt1.setX(prev_x)
                    self._pt1.setY(prev_y)
                    self._pt2.setX(px)
                    self._pt2.setY(py)

                    if ms > 2.0:
                        painter.setPen(self._pen_danger)
                        painter.drawLine(self._pt1, self._pt2)
                        painter.setBrush(self._brush_danger)
                        painter.setPen(self._pen_spike_dot)
                        painter.drawEllipse(self._pt2, 4, 4)
                    else:
                        painter.setPen(self._pen_success)
                        painter.drawLine(self._pt1, self._pt2)

                    prev_x = px
                    prev_y = py

                self._curve_path.lineTo(w, h)
                self._curve_path.closeSubpath()
                painter.fillPath(self._curve_path, self._fill_grad)

            painter.setFont(self._font_status)
            painter.setPen(self._color_text_primary)
            status_text = (
                f"Avg: {self.avg_ms:.3f}ms | 99% Jitter: {self.one_percent_low_ms:.3f}ms | Spikes: {self.stutter_count}"
            )
            rect_w = min(390.0, float(max(10, w - 20)))
            rect_x = max(0.0, float(w - rect_w - 10))
            self._status_rect.setRect(rect_x, 6, rect_w, 16)
            painter.drawText(self._status_rect, Qt.AlignmentFlag.AlignRight, status_text)
        finally:
            painter.end()


class FrametimeWidget(QWidget):
    """Container widget embedding the oscilloscope with header labels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)

        header = QHBoxLayout()
        t = QLabel("REAL-TIME FRAMETIME & JITTER OSCILLOSCOPE")
        t.setObjectName("SectionLabel")
        header.addWidget(t)
        header.addStretch()

        sub = QLabel("144Hz / 240Hz Sub-Tick Monitoring")
        sub.setObjectName("CaptionLabel")
        header.addWidget(sub)
        layout.addLayout(header)

        self.scope = FrametimeOscilloscope(parent=self)
        layout.addWidget(self.scope)

    def push_latency_sample(self, val_ms):
        self.scope.push_sample(val_ms)
