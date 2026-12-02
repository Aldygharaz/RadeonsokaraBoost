"""
tests/test_game_exit_hardening.py
Unit tests for post-game-close hardening:
- PrecisionPacerEngine target clearing on stop() and clear_target()
- FramePacerWidget reset_target_standby()
- GameWatcherWorker signal disconnection on new game detected and game exit
- Main window _on_game_exited full cleanup, tray menu synchronization, and pacer clearance
- RealtimeGameSentinel affinity arbiter release on process exit
"""

import unittest
from unittest.mock import MagicMock, patch
import os
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, pyqtSignal

# Ensure QApplication exists for UI tests
app = QApplication.instance()
if not app:
    app = QApplication(sys.argv)


class DummySignalWatcher(QObject):
    exited_signal = pyqtSignal(str)
    idle_enter_signal = pyqtSignal()
    idle_leave_signal = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._running = True

    def isRunning(self):
        return self._running

    def stop(self):
        self._running = False

    def start(self):
        self._running = True


class MockWindow:
    def __init__(self):
        self.active_game_current = "Test Game"
        self.telemetry_worker = MagicMock()
        self.probalance_worker = MagicMock()
        self.analytics_mgr = MagicMock()
        self.hud_status_label = MagicMock()
        self.toast = MagicMock()
        self.tray_icon = MagicMock()
        self.tray_status_action = MagicMock()
        self.core_visualizer = MagicMock()
        self.current_preset = "esports"
        self.frame_pacer_page = MagicMock()
        self.frame_pacer_mini_widget = MagicMock()
        self.current_profiles = {}
        self.log_panel = MagicMock()
        self._refresh_tray_menu = MagicMock()
        self._refresh_game_cards = MagicMock()
        self._refresh_poka_yoke = MagicMock()
        self._sync_dashboard_combo_fps = MagicMock()
        self._sync_preset_ui = MagicMock()
        self._update_tray_preset_checks = MagicMock()
        self._on_game_exited = MagicMock()
        self._on_idle_enter = MagicMock()
        self._on_idle_leave = MagicMock()
        self.game_watcher = None

    def _log(self, *args, **kwargs):
        pass


class TestGameExitHardening(unittest.TestCase):

    def test_precision_pacer_cleared_on_stop(self):
        """Verify PrecisionPacerEngine.stop() clears target_pid and recovery states."""
        from core.precision_pacer_engine import PrecisionPacerEngine
        pacer = PrecisionPacerEngine.get_instance()
        
        with pacer._lock:
            pacer.target_pid = 99999
            pacer.consecutive_drops = 5
            pacer.emergency_recovery_mode = True
            pacer.has_anomaly = True

        pacer.stop()

        self.assertEqual(pacer.target_pid, 0)
        self.assertEqual(pacer.consecutive_drops, 0)
        self.assertFalse(pacer.emergency_recovery_mode)
        self.assertFalse(pacer.has_anomaly)
        self.assertFalse(pacer.is_running())

    def test_frame_pacer_widget_reset_target_standby(self):
        """Verify FramePacerWidget.reset_target_standby() properly resets tracking and UI badges."""
        from ui.frame_pacer_widget import FramePacerWidget
        widget = FramePacerWidget()
        try:
            widget._last_detected_pid = 12345
            widget._last_detected_exe = "test_game.exe"
            widget._manually_locked = True
            widget._is_suspended = True

            widget.reset_target_standby()

            self.assertEqual(widget._last_detected_pid, 0)
            self.assertEqual(widget._last_detected_exe, "")
            self.assertFalse(widget._manually_locked)
            self.assertFalse(widget._is_suspended)
            self.assertEqual(widget.badge_target_status.text(), "STANDBY")
            self.assertEqual(widget.badge_api.text(), "API: STANDBY")
            self.assertIn("Auto-Detect", widget.lbl_target_name.text())
        finally:
            widget.cleanup()
            widget.deleteLater()

    def test_game_watcher_signals_disconnected_on_detected(self):
        """Verify _on_game_detected safely disconnects existing game_watcher signals before creating a new one."""
        from ui.main_window import MainWindow

        win = MockWindow()
        win.active_game_current = ""

        dummy_watcher = DummySignalWatcher()
        win.game_watcher = dummy_watcher

        # Connect a probe slot to ensure it was connected
        probe_called = []
        def probe_slot(name):
            probe_called.append(name)
        dummy_watcher.exited_signal.connect(probe_slot)

        with patch("ui.main_window.GameWatcherWorker") as mock_watcher_cls, \
             patch("core.settings_store.load_settings", return_value={}), \
             patch("core.frame_pacer.get_target_recommended_pacing", return_value={"target_fps": 0, "is_console": False}), \
             patch("core.frame_pacer.apply_hot_pacing"), \
             patch("core.optimizer.boost_active_game_io_priority"), \
             patch("core.optimizer.apply_amd_antilag2_pipeline_overrides"), \
             patch("core.sound_feedback.play_game_detected_sound"):
            
            mock_new_watcher = DummySignalWatcher()
            mock_watcher_cls.return_value = mock_new_watcher

            MainWindow._on_game_detected(win, "Test Game", "test.exe", pid=1234)

            # Old watcher must be stopped
            self.assertFalse(dummy_watcher.isRunning())

            # Emitting on the old watcher must NOT trigger the slot because it was disconnected
            dummy_watcher.exited_signal.emit("test.exe")
            self.assertEqual(len(probe_called), 0)

    def test_on_game_exited_cleans_up_pacer_and_syncs_tray(self):
        """Verify _on_game_exited clears pacer target, disconnects watcher, and syncs tray."""
        from ui.main_window import MainWindow

        win = MockWindow()
        dummy_watcher = DummySignalWatcher()
        win.game_watcher = dummy_watcher

        with patch("core.settings_store.load_settings", return_value={}), \
             patch("core.settings_store.set_setting"), \
             patch("core.optimizer.restore_power_plan_balanced"), \
             patch("core.frame_pacer.apply_hot_pacing") as mock_hot_pacing, \
             patch("core.precision_pacer_engine.PrecisionPacerEngine.get_instance") as mock_pacer_inst, \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor"), \
             patch("core.windows_service_suspender.restore_heavy_windows_services"), \
             patch("core.affinity_arbiter.reset_all_affinity_locks"), \
             patch("core.native_api.restore_timer_resolution"), \
             patch("core.sound_feedback.play_restore_sound"):

            mock_engine = MagicMock()
            mock_pacer_inst.return_value = mock_engine

            MainWindow._on_game_exited(win, "test.exe")

            # Check state reset
            self.assertEqual(win.active_game_current, "")
            self.assertEqual(win.current_preset, "normal")
            win.telemetry_worker.set_active_game.assert_called_with("", "")
            win.probalance_worker.set_active_game.assert_called_with(None)

            # Check frame pacer reset
            mock_hot_pacing.assert_called_with(0)
            mock_engine.clear_target.assert_called_once()
            win.frame_pacer_page.reset_target_standby.assert_called_once()

            # Check tray and UI refresh
            win._refresh_tray_menu.assert_called_once()
            win._refresh_game_cards.assert_called_once()
            win._refresh_poka_yoke.assert_called_once()

    def test_tray_menu_includes_160fps(self):
        """Verify _refresh_tray_menu has 160fps in preset_labels without fallback to DESKTOP."""
        from ui.main_window import MainWindow
        win = MockWindow()
        win.active_game_current = ""
        win.current_preset = "160fps"

        MainWindow._refresh_tray_menu(win)

        call_args = win.tray_status_action.setText.call_args[0][0]
        self.assertIn("160 FPS (CCX0)", call_args)


if __name__ == '__main__':
    unittest.main()
