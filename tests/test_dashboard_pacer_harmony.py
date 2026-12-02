"""
tests/test_dashboard_pacer_harmony.py
Integration tests validating seamless harmony, bidirectional signal synchronization,
concurrency safety, and zero-conflict operation between Dashboard UI and Frame Pacer Engine.
"""
import os
import sys
import unittest
import threading

os.environ["QT_QPA_PLATFORM"] = "offscreen"
TEST_TIER = "slow"

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from PyQt6.QtWidgets import QApplication
from ui.main_window import MainWindow
from core import frame_pacer, precision_pacer_engine, affinity_arbiter, realtime_game_sentinel


def _stop_main_window_workers(win: MainWindow):
    """Deterministically stops background workers to avoid dangling QThreads during teardown."""
    for worker_attr in ("telemetry_worker", "probalance_worker", "islc_worker", "global_afk", "hotkey_worker"):
        worker = getattr(win, worker_attr, None)
        if worker and hasattr(worker, "stop"):
            try:
                worker.stop()
            except Exception:
                pass
        if worker and hasattr(worker, "wait"):
            try:
                worker.wait(100)
            except Exception:
                pass
    if hasattr(win, "frame_pacer_page") and win.frame_pacer_page:
        if hasattr(win.frame_pacer_page, "cleanup"):
            try:
                win.frame_pacer_page.cleanup()
            except Exception:
                pass


class TestDashboardPacerHarmony(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.win = MainWindow()

    def tearDown(self):
        _stop_main_window_workers(self.win)
        self.win.close()
        self.app.processEvents()

    def test_bidirectional_combo_and_status_sync(self):
        """Dashboard combo box correctly maps FPS targets to engine and handles custom targets."""
        targets = [60, 120, 144, 117, 0]
        for fps in targets:
            self.win._sync_dashboard_combo_fps(fps)
            txt = self.win.combo_fps_cap.currentText()
            if fps == 0:
                self.assertIn("0 FPS", txt)
            else:
                self.assertIn(str(fps), txt)

    def test_apply_fps_cap_cycles_deterministically(self):
        """Selecting different combo options updates the engine without recursion or deadlock."""
        for idx in range(min(5, self.win.combo_fps_cap.count())):
            self.win.combo_fps_cap.setCurrentIndex(idx)
            self.win._on_apply_fps_cap()
            st = frame_pacer.get_frame_pacer_status()
            self.assertIsInstance(st, dict)
            self.assertIn("target_fps", st)

    def test_mini_widget_toggle_and_signal_emission(self):
        """Toggling Mini Widget and emitting pacing_changed updates Dashboard combo."""
        self.win._toggle_frame_pacer_mini_widget()
        self.assertIsNotNone(self.win.frame_pacer_mini_widget)
        if hasattr(self.win.frame_pacer_mini_widget, "pacing_changed"):
            self.win.frame_pacer_mini_widget.pacing_changed.emit({"target_fps": 75, "status": "active"})
            self.app.processEvents()
            self.assertIn("75 FPS", self.win.combo_fps_cap.currentText())
        self.win._toggle_frame_pacer_mini_widget()

    def test_profile_boost_pacer_target_integration(self):
        """Boosting a profile with explicit target_fps sets the pacer and syncs UI."""
        from unittest.mock import patch
        with patch("ui.main_window.BoostWorker._do_boost"), \
             patch("ui.main_window.BoostProgressDialog.exec", return_value=0):
            self.win._on_boost_specific_profile("Console Mode (80 FPS Paced)")
            st = frame_pacer.get_frame_pacer_status()
            self.assertEqual(st["target_fps"], 80)
            self.assertIn("80 FPS", self.win.combo_fps_cap.currentText())

    def test_pacer_tab_quick_apply_syncs_dashboard(self):
        """Quick Apply inside FramePacerWidget tab updates engine and Dashboard combo."""
        if hasattr(self.win, "frame_pacer_page") and self.win.frame_pacer_page:
            self.win.frame_pacer_page.spin_quick_fps.setValue(144)
            self.win.frame_pacer_page._on_quick_apply_clicked()
            self.app.processEvents()
            st = frame_pacer.get_frame_pacer_status()
            self.assertEqual(st["target_fps"], 144)
            self.assertIn("144 FPS", self.win.combo_fps_cap.currentText())

    def test_tray_pacer_fps_application(self):
        """Applying FPS cap from System Tray context menu updates engine safely."""
        for fps in [60, 90, 120, 144, 0]:
            self.win._apply_tray_pacer_fps(fps)
            self.app.processEvents()
            st = frame_pacer.get_frame_pacer_status()
            self.assertEqual(st["target_fps"], fps)

    def test_sentinel_drift_healing_respects_frame_pacer_affinity_lock(self):
        """Sentinel heal_system_drift must not overwrite or steal affinity when requester is frame_pacer."""
        dummy_pid = os.getpid()
        affinity_arbiter.request_affinity(dummy_pid, [0, 1, 2, 3], requester="frame_pacer")
        sentinel = realtime_game_sentinel.RealtimeGameSentinel()
        sentinel.heal_system_drift()

        pacer_lock = affinity_arbiter.get_affinity_status(dummy_pid) or {}
        self.assertEqual(pacer_lock.get("requester"), "frame_pacer")
        affinity_arbiter.release_affinity(dummy_pid, requester="frame_pacer")

    def test_precision_pacer_rapid_thread_lifecycle_zero_leak(self):
        """Rapid start/stop cycles of PrecisionPacerEngine must not leak streaming monitor threads."""
        engine = precision_pacer_engine.PrecisionPacerEngine.get_instance()
        init_threads = threading.active_count()
        for _ in range(10):
            engine.start(144)
            engine.stop()
        final_threads = threading.active_count()
        self.assertLessEqual(final_threads, init_threads + 1)


if __name__ == "__main__":
    unittest.main()
