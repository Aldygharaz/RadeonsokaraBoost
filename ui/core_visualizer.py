"""
ui/core_visualizer.py
Visualisasi real-time topologi 8 Core / 16 Thread AMD Ryzen 7 3700X (Zen 2) - Modern Light Mode.
Menampilkan animated load heatmap per thread dan batas arsitektur CCX0 (Threads 0-7) vs CCX1 (Threads 8-15).
"""

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtGui import QPainter, QColor, QFont, QBrush, QPen, QLinearGradient
from PyQt6.QtCore import Qt, QRectF, QVariantAnimation, QEasingCurve
from ui import theme


class ThreadBarWidget(QWidget):
    """Mini vertical bar displaying load percentage for a single CPU thread with dynamic gradient heatmap."""

    def __init__(self, thread_index: int, parent=None):
        super().__init__(parent)
        self.thread_index = thread_index
        self.target_load = 0.0
        self.animated_load = 0.0
        self.is_assigned = True
        self.setMinimumHeight(60)
        self.setMinimumWidth(28)

        self.anim = QVariantAnimation(self)
        self.anim.setDuration(200)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._on_anim_val)
        self.destroyed.connect(self._on_destroyed)

        self._pen_assigned = QPen(QColor(theme.BORDER), 1.5)
        self._pen_unassigned = QPen(QColor("#E2E8F0"), 1.5)
        self._brush_assigned = QBrush(QColor("#FFFFFF"))
        self._brush_unassigned = QBrush(QColor("#F8FAFC"))
        self._font_bold = QFont("JetBrains Mono", 8, QFont.Weight.Bold)
        self._font_norm = QFont("JetBrains Mono", 8, QFont.Weight.Normal)
        self._col_txt_active = QColor(theme.TEXT_PRIMARY)
        self._col_txt_muted = QColor(theme.TEXT_MUTED)
        self._col_label = f"T{self.thread_index}"

    def _on_destroyed(self):
        if hasattr(self, "anim") and self.anim:
            self.anim.stop()

    def hideEvent(self, event):
        if hasattr(self, "anim") and self.anim:
            self.anim.stop()
        super().hideEvent(event)

    def closeEvent(self, event):
        if hasattr(self, "anim") and self.anim:
            self.anim.stop()
        super().closeEvent(event)

    def _on_anim_val(self, val):
        self.animated_load = float(val)
        if self.isVisible():
            self.update()

    def set_load(self, percent: float, is_assigned: bool = True):
        val = max(0.0, min(100.0, percent))
        self.is_assigned = is_assigned
        phys_core = self.thread_index // 2
        smt_sibling = (self.thread_index + 1) if (self.thread_index % 2 == 0) else (self.thread_index - 1)
        die_tag = "[CCX0 Gaming Die]" if self.thread_index < 8 else "[CCX1 Streamer Die]"
        self.setToolTip(f"Thread T{self.thread_index} (Core Fisik {phys_core} • SMT T{smt_sibling}): {val:.1f}% Load {die_tag}")

        if not self.isVisible():
            if self.anim.state() == QVariantAnimation.State.Running:
                self.anim.stop()
            self.target_load = val
            self.animated_load = val
            return

        if abs(val - self.target_load) > 1.5:
            self.target_load = val
            self.anim.stop()
            self.anim.setStartValue(self.animated_load)
            self.anim.setEndValue(self.target_load)
            self.anim.start()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        if w <= 5 or h <= 20:
            return
        painter = QPainter(self)
        if not painter.isActive():
            return
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            bar_w = w - 4
            bar_h = h - 18
            radius = 4

            # 1. Background track
            painter.setPen(self._pen_assigned if self.is_assigned else self._pen_unassigned)
            painter.setBrush(self._brush_assigned if self.is_assigned else self._brush_unassigned)
            painter.drawRoundedRect(QRectF(2, 0, bar_w, bar_h), radius, radius)

            # 2. Fill height
            fill_h = int(bar_h * (self.animated_load / 100.0))
            y_start = bar_h - fill_h

            if fill_h > 1:
                grad = QLinearGradient(0, y_start, 0, bar_h)
                if not self.is_assigned:
                    grad.setColorAt(0, QColor("#94A3B8"))
                    grad.setColorAt(1, QColor("#CBD5E1"))
                elif self.animated_load > 80:
                    grad.setColorAt(0, QColor(theme.SEMANTIC_DANGER))
                    grad.setColorAt(1, QColor("#BE123C"))
                elif self.animated_load > 50:
                    grad.setColorAt(0, QColor(theme.SEMANTIC_WARN_BRIGHT))
                    grad.setColorAt(1, QColor(theme.SEMANTIC_WARN))
                else:
                    grad.setColorAt(0, QColor(theme.SEMANTIC_UP))
                    grad.setColorAt(1, QColor(theme.SEMANTIC_SAFE))

                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(grad))
                painter.drawRoundedRect(QRectF(2.5, y_start + 0.5, bar_w - 1, fill_h - 0.5), radius - 1, radius - 1)

            # 3. Thread label (T0, T1, ...)
            painter.setFont(self._font_bold if self.is_assigned else self._font_norm)
            painter.setPen(self._col_txt_active if self.is_assigned else self._col_txt_muted)
            painter.drawText(QRectF(0, bar_h + 2, w, 14), Qt.AlignmentFlag.AlignCenter, self._col_label)
        finally:
            painter.end()


class CoreVisualizerWidget(QWidget):
    """
    Widget grid untuk memantau load 16 thread AMD Ryzen 7 3700X
    dengan pembagian fisik CCX0 vs CCX1 berdefinisi tinggi.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.thread_bars: list[ThreadBarWidget] = []
        self._build_ui()

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(12)

        # Header
        header_layout = QHBoxLayout()
        import psutil
        tot_th = psutil.cpu_count(logical=True) or 16
        tot_co = psutil.cpu_count(logical=False) or max(1, tot_th // 2)
        title = QLabel(f"CPU HARDWARE TOPOLOGY ({tot_co}C / {tot_th}T)")
        title.setObjectName("SectionLabel")
        header_layout.addWidget(title)

        self.affinity_badge = QLabel("AFFINITY: UNLOCKED")
        self.affinity_badge.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
        self.affinity_badge.setStyleSheet(f"background-color: #F1F5F9; color: {theme.TEXT_SECONDARY}; border: 1px solid #CBD5E1; border-radius: 4px; padding: 3px 8px;")
        header_layout.addStretch()
        header_layout.addWidget(self.affinity_badge)
        main_layout.addLayout(header_layout)

        half = max(1, tot_th // 2)

        # CCX Containers
        ccx_layout = QHBoxLayout()
        ccx_layout.setSpacing(14)

        # CCX0 Box
        self.ccx0_box = QWidget()
        self.ccx0_box.setStyleSheet(f"""
            QWidget {{
                background-color: #F0FDF4;
                border: 1.5px solid {theme.SUCCESS};
                border-radius: 8px;
            }}
        """)
        ccx0_l = QVBoxLayout(self.ccx0_box)
        ccx0_l.setContentsMargins(12, 10, 12, 10)
        ccx0_l.setSpacing(8)

        lbl_ccx0 = QLabel(f"CCX0 — GAMING DIE (Core Fisik 0-{max(0, (half//2)-1)} • Threads T0-T{half-1} • Intra-CCX Unified Cache)")
        lbl_ccx0.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        lbl_ccx0.setStyleSheet(f"color: {theme.SUCCESS}; background: transparent; border: none;")
        ccx0_l.addWidget(lbl_ccx0)

        bars0_l = QHBoxLayout()
        bars0_l.setSpacing(4)
        for i in range(half):
            bar = ThreadBarWidget(i)
            self.thread_bars.append(bar)
            bars0_l.addWidget(bar)
        ccx0_l.addLayout(bars0_l)
        ccx_layout.addWidget(self.ccx0_box)

        # CCX1 Box
        self.ccx1_box = QWidget()
        self.ccx1_box.setStyleSheet(f"""
            QWidget {{
                background-color: #F8FAFC;
                border: 1.5px solid {theme.BORDER};
                border-radius: 8px;
            }}
        """)
        ccx1_l = QVBoxLayout(self.ccx1_box)
        ccx1_l.setContentsMargins(12, 10, 12, 10)
        ccx1_l.setSpacing(8)

        lbl_ccx1 = QLabel(f"CCX1 — STREAMER DIE (Core Fisik {half//2}-{max(1, tot_co-1)} • Threads T{half}-T{tot_th-1})")
        lbl_ccx1.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        lbl_ccx1.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; background: transparent; border: none;")
        ccx1_l.addWidget(lbl_ccx1)

        bars1_l = QHBoxLayout()
        bars1_l.setSpacing(4)
        for i in range(half, tot_th):
            bar = ThreadBarWidget(i)
            self.thread_bars.append(bar)
            bars1_l.addWidget(bar)
        ccx1_l.addLayout(bars1_l)
        ccx_layout.addWidget(self.ccx1_box)

        main_layout.addLayout(ccx_layout)

    def hideEvent(self, event):
        for bar in self.thread_bars:
            if hasattr(bar, "anim") and bar.anim:
                bar.anim.stop()
        super().hideEvent(event)

    def closeEvent(self, event):
        for bar in self.thread_bars:
            if hasattr(bar, "anim") and bar.anim:
                bar.anim.stop()
        super().closeEvent(event)

    def update_threads(self, per_core_loads: list[float]):
        if not self.isVisible():
            for idx, bar in enumerate(self.thread_bars):
                if idx < len(per_core_loads):
                    bar.target_load = per_core_loads[idx]
                    bar.animated_load = per_core_loads[idx]
            return
        for idx, bar in enumerate(self.thread_bars):
            if idx < len(per_core_loads):
                bar.set_load(per_core_loads[idx], is_assigned=bar.is_assigned)

    def set_affinity_badge(self, text: str, is_active: bool):
        if is_active:
            self.affinity_badge.setText(f"[LOCKED: {text.upper()}]")
            self.affinity_badge.setStyleSheet(f"background-color: #ECFDF5; color: {theme.SUCCESS}; border: 1.5px solid {theme.SUCCESS}; font-weight: 800; border-radius: 4px; padding: 3px 8px;")
            txt_upper = text.upper()
            tot_th = len(self.thread_bars) or 16
            half = max(1, tot_th // 2)
            if "CCX0" in txt_upper:
                self.ccx0_box.setStyleSheet(f"background-color: #F0FDF4; border: 2px solid {theme.SUCCESS}; border-radius: 8px;")
                self.ccx1_box.setStyleSheet(f"background-color: #F8FAFC; border: 1.5px solid {theme.BORDER}; border-radius: 8px;")
                for idx in range(0, half):
                    if idx < len(self.thread_bars):
                        self.thread_bars[idx].is_assigned = True
                for idx in range(half, tot_th):
                    if idx < len(self.thread_bars):
                        self.thread_bars[idx].is_assigned = False
            elif "DUAL-CCX" in txt_upper:
                self.ccx0_box.setStyleSheet(f"background-color: #F0FDF4; border: 2px solid {theme.SUCCESS}; border-radius: 8px;")
                self.ccx1_box.setStyleSheet(f"background-color: #F0F9FF; border: 2px solid {theme.CYAN}; border-radius: 8px;")
                for bar in self.thread_bars:
                    bar.is_assigned = True
            else:
                self.ccx0_box.setStyleSheet(f"background-color: #F0FDF4; border: 2px solid {theme.SUCCESS}; border-radius: 8px;")
                self.ccx1_box.setStyleSheet(f"background-color: #F0FDF4; border: 2px solid {theme.SUCCESS}; border-radius: 8px;")
                for bar in self.thread_bars:
                    bar.is_assigned = True
        else:
            self.affinity_badge.setText("[AFFINITY: UNLOCKED]")
            self.affinity_badge.setStyleSheet(f"background-color: #F1F5F9; color: {theme.TEXT_SECONDARY}; border: 1px solid #CBD5E1; border-radius: 4px; padding: 3px 8px;")
            self.ccx0_box.setStyleSheet(f"background-color: #F8FAFC; border: 1.5px solid {theme.BORDER}; border-radius: 8px;")
            self.ccx1_box.setStyleSheet(f"background-color: #F8FAFC; border: 1.5px solid {theme.BORDER}; border-radius: 8px;")
            for bar in self.thread_bars:
                bar.is_assigned = True
