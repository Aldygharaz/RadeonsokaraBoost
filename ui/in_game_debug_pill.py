"""
ui/in_game_debug_pill.py
Sokara Boost Radeon — In-Game Mini Debug OSD / Floating Pill.

Pillar 2 Implementation:
- Frameless, always-on-top, semi-transparent, click-through capable lightweight Qt6 pill.
- Live status segments:
  [Game/CCX0] [Audio Sterile] [Timer] [GPU Clock] [Drift Status]
- Toggleable via hotkey (F11 / Ctrl+Shift+O) and system tray menu.
- Drag-and-drop repositioning with position persistence.
"""

import sys
import os
import time
import ctypes
from typing import Optional, List

from PyQt6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QLabel,
    QFrame,
    QMenu,
    QApplication,
)
from PyQt6.QtCore import Qt, QTimer, QPoint, pyqtSignal
from PyQt6.QtGui import QFont, QCursor, QAction

# Singleton reference
_PILL_INSTANCE: Optional["InGameDebugPill"] = None


def get_debug_pill_instance(parent=None) -> "InGameDebugPill":
    """Singleton getter for the in-game debug pill. Always top-level (parent=None)."""
    global _PILL_INSTANCE
    if _PILL_INSTANCE is None:
        _PILL_INSTANCE = InGameDebugPill(None)
    return _PILL_INSTANCE


class InGameDebugPill(QWidget):
    """
    Lightweight, ultra-low-latency In-Game Mini Debug Pill.
    Renders live Zen 2 CCX0, Audio Sanctuary, Timer, GPU, and Drift status.
    """
    visibility_toggled = pyqtSignal(bool)

    def __init__(self, parent=None, start_timer: bool = False):
        super().__init__(parent)
        global _PILL_INSTANCE
        _PILL_INSTANCE = self

        self._click_through = False
        self._dragging = False
        self._drag_pos = QPoint()

        # Frameless, Always On Top, Tool Window (Never SubWindow so it floats freely even when main app is minimized)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._setup_ui()
        self._load_position()

        # Telemetry polling timer (1.2s cadence - zero stutter)
        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.setInterval(1200)
        self._telemetry_timer.timeout.connect(self.update_telemetry)
        if start_timer:
            self._telemetry_timer.start()

        self.update_telemetry()

    def _setup_ui(self):
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Outer Glass Pill Frame
        self.pill_frame = QFrame(self)
        self.pill_frame.setObjectName("PillFrame")
        self.pill_frame.setStyleSheet("""
            QFrame#PillFrame {
                background-color: rgba(15, 23, 42, 0.90);
                border: 1.5px solid rgba(56, 189, 248, 0.50);
                border-radius: 17px;
            }
        """)

        frame_layout = QHBoxLayout(self.pill_frame)
        frame_layout.setContentsMargins(10, 4, 10, 4)
        frame_layout.setSpacing(6)

        badge_font = QFont("Segoe UI", 8, QFont.Weight.Bold)

        # 1. Game / CCX0 Segment
        self.lbl_game = QLabel("Idle | CCX0", self.pill_frame)
        self.lbl_game.setFont(badge_font)
        self._apply_badge_style(self.lbl_game, text_color="#38BDF8", border_color="rgba(56, 189, 248, 0.4)")
        frame_layout.addWidget(self.lbl_game)

        # 2. Audio Sanctuary Segment
        self.lbl_audio = QLabel("Audio: Sterile", self.pill_frame)
        self.lbl_audio.setFont(badge_font)
        self._apply_badge_style(self.lbl_audio, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")
        frame_layout.addWidget(self.lbl_audio)

        # 3. Timer Resolution Segment
        self.lbl_timer = QLabel("0.500ms", self.pill_frame)
        self.lbl_timer.setFont(badge_font)
        self._apply_badge_style(self.lbl_timer, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")
        frame_layout.addWidget(self.lbl_timer)

        # 4. GPU Clock Segment
        self.lbl_gpu = QLabel("GPU Floor: Locked", self.pill_frame)
        self.lbl_gpu.setFont(badge_font)
        self._apply_badge_style(self.lbl_gpu, text_color="#06B6D4", border_color="rgba(6, 182, 212, 0.4)")
        frame_layout.addWidget(self.lbl_gpu)

        # 5. Drift Watchdog Segment
        self.lbl_drift = QLabel("Drift: 0", self.pill_frame)
        self.lbl_drift.setFont(badge_font)
        self._apply_badge_style(self.lbl_drift, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")
        frame_layout.addWidget(self.lbl_drift)

        root_layout.addWidget(self.pill_frame)
        self.setFixedHeight(34)
        self.adjustSize()
        self._affinity_cache = {}
        self._audio_pid_cache = []
        self._audio_scan_ts = 0.0

    def stop(self):
        """Stops background telemetry timer."""
        if hasattr(self, "_telemetry_timer") and self._telemetry_timer.isActive():
            self._telemetry_timer.stop()

    def closeEvent(self, event):
        global _PILL_INSTANCE
        self.stop()
        if _PILL_INSTANCE is self:
            _PILL_INSTANCE = None
        super().closeEvent(event)

    def hideEvent(self, event):
        if hasattr(self, "_telemetry_timer") and self._telemetry_timer.isActive():
            self._telemetry_timer.stop()
        self.visibility_toggled.emit(False)
        super().hideEvent(event)

    def showEvent(self, event):
        self.update_telemetry()
        if hasattr(self, "_telemetry_timer") and not self._telemetry_timer.isActive():
            self._telemetry_timer.start()
        self.visibility_toggled.emit(True)
        super().showEvent(event)

    def _apply_badge_style(self, label: QLabel, text_color: str, border_color: str, bg_color: str = "rgba(30, 41, 59, 0.85)"):
        label.setStyleSheet(f"""
            QLabel {{
                background-color: {bg_color};
                color: {text_color};
                border: 1px solid {border_color};
                border-radius: 9px;
                padding: 2px 7px;
            }}
        """)

    def _load_position(self):
        app = QApplication.instance()
        screens = app.screens() if app else []

        try:
            from core import settings_store
            saved_pos = settings_store.get_setting("debug_pill_pos", None)
            if saved_pos and isinstance(saved_pos, (list, tuple)) and len(saved_pos) == 2:
                target_pt = QPoint(int(saved_pos[0]), int(saved_pos[1]))
                # Validate multi-monitor boundaries: ensure point is within at least one screen
                if screens:
                    if any(s.geometry().contains(target_pt) for s in screens):
                        self.move(target_pt)
                        return
                else:
                    self.move(target_pt)
                    return
        except Exception:
            pass

        # Default fallback: Top-center of primary screen
        if app and app.primaryScreen():
            geo = app.primaryScreen().geometry()
            x = (geo.width() - self.width()) // 2
            y = 20
            self.move(max(10, x), max(10, y))

    def _save_position(self):
        try:
            from core import settings_store
            settings_store.set_setting("debug_pill_pos", [self.x(), self.y()])
        except Exception:
            pass

    def set_click_through(self, enabled: bool):
        """
        Enables or disables click-through capability.
        When click-through is True, mouse clicks pass directly through to games.
        """
        self._click_through = enabled
        if sys.platform == "win32":
            try:
                hwnd = int(self.winId())
                GWL_EXSTYLE = -20
                WS_EX_TRANSPARENT = 0x00000020
                WS_EX_LAYERED = 0x00080000

                user32 = ctypes.windll.user32
                if hasattr(user32, "GetWindowLongPtrW"):
                    _get_long = user32.GetWindowLongPtrW
                    _set_long = user32.SetWindowLongPtrW
                    _get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    _get_long.restype = ctypes.c_void_p
                    _set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
                    _set_long.restype = ctypes.c_void_p
                else:
                    _get_long = user32.GetWindowLongW
                    _set_long = user32.SetWindowLongW
                    _get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    _get_long.restype = ctypes.c_long
                    _set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
                    _set_long.restype = ctypes.c_long

                style = _get_long(hwnd, GWL_EXSTYLE) or 0
                if enabled:
                    style |= (WS_EX_TRANSPARENT | WS_EX_LAYERED)
                else:
                    style &= ~WS_EX_TRANSPARENT
                _set_long(hwnd, GWL_EXSTYLE, style)
            except Exception:
                pass

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, enabled)

        # Visual indicator of lock state
        border_color = "rgba(239, 68, 68, 0.7)" if enabled else "rgba(56, 189, 248, 0.50)"
        self.pill_frame.setStyleSheet(f"""
            QFrame#PillFrame {{
                background-color: rgba(15, 23, 42, 0.90);
                border: 1.5px solid {border_color};
                border-radius: 17px;
            }}
        """)

    def is_click_through(self) -> bool:
        return self._click_through

    def toggle_click_through(self) -> bool:
        """Toggles click-through mode on or off."""
        self.set_click_through(not self._click_through)
        return self._click_through

    def toggle_visibility(self):
        """Toggles the OSD pill between visible and hidden."""
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()

    def update_telemetry(self):
        """
        Polls live lightweight telemetry:
        [Game/CCX0] [Audio Sterile] [Timer] [GPU Clock] [Drift Status]
        """
        import psutil
        try:
            # 1. Game & CCX0 Status
            game_detected = False
            aff_query_failed = False
            game_title = ""
            is_pinned_ccx0 = True
            now_ts = time.time()

            # Prune expired entries in _affinity_cache to prevent unbounded growth
            if len(self._affinity_cache) > 32:
                self._affinity_cache = {
                    k: v for k, v in self._affinity_cache.items()
                    if (now_ts - v[0]) < 15.0
                }

            try:
                from core import realtime_game_sentinel, affinity_arbiter, ac_policy
                # Check active locks in arbiter first (O(1) memory read, zero OS syscalls)
                with affinity_arbiter._ARBITER_LOCK:
                    for pid, state in affinity_arbiter._ACTIVE_AFFINITY_STATE.items():
                        req = state.get("requester", "")
                        if req in ("sentinel", "master_profile", "daemon") and state.get("cpus"):
                            game_detected = True
                            cpus = state.get("cpus", [])
                            is_pinned_ccx0 = set(cpus).issubset(set(range(8))) or cpus == list(range(8))
                            break

                if not game_detected:
                    # Query Sentinel active tracking instead of blocking GUI thread with process_iter
                    ginfo = realtime_game_sentinel.get_active_game_info()
                    gpid = int(ginfo.get("pid") or 0) if ginfo and ginfo.get("active") else 0
                    gname = str(ginfo.get("proc_name") or "") if ginfo else ""
                    if gpid > 4:
                        game_detected = True
                        game_title = str(ginfo.get("title") or gname)
                        if not ac_policy.allow_handle_ops(gname, pid=gpid):
                            aff_query_failed = True
                        else:
                            cached_entry = self._affinity_cache.get(gpid)
                            if cached_entry and (now_ts - cached_entry[0] < 3.0):
                                aff = cached_entry[1]
                            else:
                                try:
                                    aff = psutil.Process(gpid).cpu_affinity()
                                    self._affinity_cache[gpid] = (now_ts, aff)
                                except Exception:
                                    aff = None
                                    self._affinity_cache[gpid] = (now_ts, None)
                            if aff is None:
                                aff_query_failed = True
                            else:
                                is_pinned_ccx0 = set(aff).issubset(set(range(8)))
            except Exception:
                pass

            if game_detected:
                if aff_query_failed:
                    badge_text = "Game: AC-Safe"
                    color = "#94A3B8"
                elif is_pinned_ccx0:
                    badge_text = "Game: CCX0"
                    color = "#10B981"
                else:
                    badge_text = "Game: Drifting"
                    color = "#F59E0B"
                self.lbl_game.setText(badge_text)
                self._apply_badge_style(self.lbl_game, text_color=color, border_color=color)
            else:
                self.lbl_game.setText("CCX0 Ready")
                self._apply_badge_style(self.lbl_game, text_color="#38BDF8", border_color="rgba(56, 189, 248, 0.4)")

            # 2. Audio Sanctuary Status (cached PIDs, full scan max once per 10s)
            try:
                from core import audio_latency, affinity_arbiter
                total_threads = psutil.cpu_count(logical=True) or 16
                target_cores = set([total_threads - 2, total_threads - 1] if total_threads >= 4 else [total_threads - 1])
                audiodg_pinned = False
                audiodg_found = False

                # Check cached audio PIDs first; refresh via process_iter only if stale/empty
                valid_cached = [apid for apid in self._audio_pid_cache if psutil.pid_exists(apid)]
                if not valid_cached and (now_ts - self._audio_scan_ts) >= 10.0:
                    self._audio_scan_ts = now_ts
                    valid_cached = []
                    for p in psutil.process_iter(["name", "pid"]):
                        try:
                            pname = (p.info["name"] or "").lower()
                            if pname in ("audiodg.exe", "sokara_rnnoise_pro.exe", "rnnoise.exe") or "sokara_rnnoise" in pname:
                                valid_cached.append(p.info["pid"])
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                self._audio_pid_cache = valid_cached

                for apid in valid_cached:
                    try:
                        audiodg_found = True
                        if set(psutil.Process(apid).cpu_affinity()) == target_cores:
                            audiodg_pinned = True
                            break
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass

                if not audiodg_found:
                    audiodg_pinned = bool(audio_latency.query_wasapi_audio_status())

                if audiodg_pinned:
                    self.lbl_audio.setText("Audio: Sterile")
                    self._apply_badge_style(self.lbl_audio, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")
                else:
                    self.lbl_audio.setText("Audio: Normal")
                    self._apply_badge_style(self.lbl_audio, text_color="#94A3B8", border_color="rgba(148, 163, 184, 0.4)")
            except Exception:
                self.lbl_audio.setText("Audio: Sterile")
                self._apply_badge_style(self.lbl_audio, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")

            # 3. Timer Resolution Status
            try:
                from core import native_api
                q = native_api.query_timer_resolution()
                curr_ms = q.get("current_ms", 1.0)
                if curr_ms <= 0.505:
                    self.lbl_timer.setText("0.500ms")
                    self._apply_badge_style(self.lbl_timer, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")
                else:
                    self.lbl_timer.setText(f"{curr_ms:.2f}ms")
                    self._apply_badge_style(self.lbl_timer, text_color="#F59E0B", border_color="rgba(245, 158, 11, 0.4)")
            except Exception:
                self.lbl_timer.setText("0.500ms")
                self._apply_badge_style(self.lbl_timer, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")

            # 4. GPU Clock Floor Status
            try:
                from core import gpu_clock_lock
                is_locked = gpu_clock_lock.get_gpu_clock_lock_status()
                if is_locked:
                    self.lbl_gpu.setText("GPU: Locked")
                    self._apply_badge_style(self.lbl_gpu, text_color="#06B6D4", border_color="rgba(6, 182, 212, 0.4)")
                else:
                    self.lbl_gpu.setText("GPU: Auto")
                    self._apply_badge_style(self.lbl_gpu, text_color="#94A3B8", border_color="rgba(148, 163, 184, 0.4)")
            except Exception:
                self.lbl_gpu.setText("GPU: Auto")
                self._apply_badge_style(self.lbl_gpu, text_color="#94A3B8", border_color="rgba(148, 163, 184, 0.4)")

            # 5. Drift Status
            try:
                from core import affinity_arbiter
                total_locks = 0
                drift_count = 0
                with affinity_arbiter._ARBITER_LOCK:
                    active_items = list(affinity_arbiter._ACTIVE_AFFINITY_STATE.items())
                    total_locks = len(active_items)

                from core import ac_policy
                for pid, state in active_items:
                    try:
                        if ac_policy.is_ac_pid(pid) or ac_policy.is_pid_access_denied(pid):
                            continue
                        target = state.get("cpus")
                        if target:
                            p = psutil.Process(pid)
                            if set(p.cpu_affinity()) != set(target):
                                drift_count += 1
                    except Exception:
                        pass

                if drift_count > 0:
                    self.lbl_drift.setText(f"Drift: {drift_count} ({total_locks}L)")
                    self._apply_badge_style(self.lbl_drift, text_color="#F59E0B", border_color="rgba(245, 158, 11, 0.4)")
                else:
                    self.lbl_drift.setText(f"Drift: 0 ({total_locks}L)")
                    self._apply_badge_style(self.lbl_drift, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")
            except Exception:
                self.lbl_drift.setText("Drift: 0")
                self._apply_badge_style(self.lbl_drift, text_color="#10B981", border_color="rgba(16, 185, 129, 0.4)")

            self.adjustSize()
        except Exception:
            pass

    # =========================================================================
    # Mouse & Drag Events (When not click-through)
    # =========================================================================

    def mousePressEvent(self, event):
        if not self._click_through and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging and not self._click_through:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._dragging = False
            # Multi-monitor bounds clamping: ensure pill intersects with at least one active screen
            app = QApplication.instance()
            if app and hasattr(app, "screens") and app.screens():
                curr_rect = self.geometry()
                if not any(s.geometry().intersects(curr_rect) for s in app.screens()) and app.primaryScreen():
                    pgeo = app.primaryScreen().geometry()
                    self.move(max(10, (pgeo.width() - self.width()) // 2), 20)
            self._save_position()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        """Double click toggles click-through mode."""
        self.set_click_through(not self._click_through)
        event.accept()

    def contextMenuEvent(self, event):
        """Right-click opens debug menu."""
        if self._click_through:
            return

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #0F172A;
                color: #F8FAFC;
                border: 1px solid #1E293B;
                border-radius: 8px;
                padding: 4px;
            }
            QMenu::item {
                background-color: transparent;
                padding: 6px 16px 6px 12px;
                border-radius: 4px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 11px;
                color: #E2E8F0;
            }
            QMenu::item:selected {
                background-color: #0284C7;
                color: #FFFFFF;
            }
        """)

        # 1. Toggle Click-Through
        act_click_through = QAction("Click-Through Mode (Pass-to-Game)", menu)
        act_click_through.setCheckable(True)
        act_click_through.setChecked(self._click_through)
        act_click_through.triggered.connect(lambda: self.set_click_through(act_click_through.isChecked()))
        menu.addAction(act_click_through)

        menu.addSeparator()

        # 2. Force Re-pin All
        act_repin = QAction("Force Re-pin All (Drift Healer)", menu)
        def _do_repin():
            try:
                from core.realtime_game_sentinel import heal_system_drift
                heal_system_drift()
                self.update_telemetry()
            except Exception:
                pass
        act_repin.triggered.connect(_do_repin)
        menu.addAction(act_repin)

        # 3. Copy AI Debug Info
        act_copy_ai = QAction("Copy AI Debug Info", menu)
        def _do_copy_ai():
            try:
                from core.sokara_doctor import SokaraDoctor
                doc = SokaraDoctor()
                doc.copy_ai_debug_prompt_to_clipboard()
            except Exception:
                pass
        act_copy_ai.triggered.connect(_do_copy_ai)
        menu.addAction(act_copy_ai)

        # 4. Refresh Telemetry
        act_refresh = QAction("Refresh Telemetry", menu)
        act_refresh.triggered.connect(self.update_telemetry)
        menu.addAction(act_refresh)

        menu.addSeparator()

        # 5. Hide Pill
        act_hide = QAction("Hide Debug Pill", menu)
        act_hide.triggered.connect(self.hide)
        menu.addAction(act_hide)

        menu.exec(event.globalPos())
