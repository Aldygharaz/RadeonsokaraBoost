import ctypes
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import core  # noqa: E402,F401
import ui  # noqa: E402,F401


class TestRound38DeepAudit(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.prev_temp_root = os.environ.get("SOKARA_TEST_TEMP_ROOT")
        os.environ["SOKARA_TEST_TEMP_ROOT"] = self.tmp_dir.name

    def tearDown(self):
        if self.prev_temp_root is None:
            os.environ.pop("SOKARA_TEST_TEMP_ROOT", None)
        else:
            os.environ["SOKARA_TEST_TEMP_ROOT"] = self.prev_temp_root
        self.tmp_dir.cleanup()

    def test_r38_01_native_api_is_admin_and_diagnosis_wizard(self):
        """R38-01: native_api.is_admin exists and DiagnosisWizard shows ADMIN: OK when elevated."""
        from core import native_api
        self.assertTrue(callable(getattr(native_api, "is_admin", None)))
        with patch.object(ctypes.windll.shell32, "IsUserAnAdmin", return_value=1):
            self.assertTrue(native_api.is_admin())

        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from ui.diagnosis_wizard import DiagnosisWizardWidget
        with patch.object(native_api, "is_admin", return_value=True):
            w = DiagnosisWizardWidget()
            try:
                self.assertEqual(w.badge_admin.text(), "ADMIN: OK")
            finally:
                w.cleanup()
                w.deleteLater()

    def test_r38_02_safe_on_apply_hpet_logs_and_toasts_without_theme_info_error(self):
        """R38-02: _safe_on_apply_hpet no longer raises AttributeError on theme.INFO."""
        from ui.main_window import MainWindow
        dummy = MagicMock()
        dummy._log = MagicMock()
        dummy.toast = MagicMock()
        MainWindow._on_apply_hpet(dummy)
        dummy._log.assert_called_once()
        dummy.toast.show_message.assert_called_once()

    def test_r38_03_disable_throttling_blocks_ac_and_denied_pids(self):
        """R38-03: disable_process_power_throttling blocks PID<=4, AC PIDs, and AccessDenied PIDs with 0 OpenProcess."""
        from core import ac_policy, native_api
        ac_policy.mark_ac_pid(9001, "valorant.exe")
        ac_policy.record_access_denied_pid(9002)
        try:
            with patch.object(native_api.kernel32, "OpenProcess") as mock_open:
                self.assertFalse(native_api.disable_process_power_throttling(4))
                self.assertFalse(native_api.disable_process_power_throttling(9001))
                self.assertFalse(native_api.disable_process_power_throttling(9002))
                mock_open.assert_not_called()
        finally:
            ac_policy.clear_ac_pid(9001)
            ac_policy.clear_ac_pid(9002)

    def test_r38_03_compact_ram_and_probalance_skip_ac_pids(self):
        """R38-03: deep_ram_optimizer & ProBalanceWorker skip AC PIDs and AccessDenied PIDs."""
        from core import ac_policy, deep_ram_optimizer, probalance
        ac_policy.mark_ac_pid(9101, "bf6.exe")
        ac_policy.record_access_denied_pid(9102)
        try:
            mock_ac = MagicMock()
            mock_ac.info = {"pid": 9101, "name": "bf6.exe"}
            mock_bg = MagicMock()
            mock_bg.info = {"pid": 9103, "name": "OneDrive.exe"}

            with patch("psutil.process_iter", return_value=[mock_ac, mock_bg]), \
                 patch.object(deep_ram_optimizer.kernel32, "OpenProcess", return_value=0) as mock_open:
                res = deep_ram_optimizer.compact_all_background_processes_ram("other.exe")
                self.assertTrue(res.get("success"))
                called_pids = [c.args[2] for c in mock_open.call_args_list if len(c.args) >= 3]
                self.assertNotIn(9101, called_pids)

            worker = probalance.ProBalanceWorker()
            with patch("psutil.pids", return_value=[9101, 9102]), \
                 patch("psutil.Process") as mock_proc_cls:
                worker._check_and_restrain()
                self.assertIn(9101, worker.ignored_pids)
                self.assertIn(9102, worker.ignored_pids)
                mock_proc_cls.assert_not_called()

            # Direct restore_proc skips AC PID cleanly
            fake_proc = MagicMock(pid=9101)
            worker._restore_proc(fake_proc, 0x20, [0, 1], 1.0)
            fake_proc.nice.assert_not_called()
        finally:
            ac_policy.clear_ac_pid(9101)
            ac_policy.clear_ac_pid(9102)

    def test_r38_04_tiktok_stream_optimizer_mutation_gate_blocks_when_unauthorized(self):
        """R38-04: All tiktok_stream_optimizer mutation functions fail closed when mutation_gate refuses."""
        from core import ac_policy, mutation_gate, tiktok_stream_optimizer
        with patch.object(mutation_gate, "production_mutation_allowed", return_value=False):
            for fn, kw in [
                (tiktok_stream_optimizer.set_mpo_capture_fix, {"disable_mpo": False}),
                (tiktok_stream_optimizer.set_antilag_capture_safe_mode, {"enabled": True}),
                (tiktok_stream_optimizer.set_mumu_mmcss_games_priority, {}),
                (tiktok_stream_optimizer.set_tiktok_gpu_high_performance_preference, {}),
                (tiktok_stream_optimizer.pin_mumu_and_adb_threads, {}),
                (tiktok_stream_optimizer.apply_tiktok_stream_full_fix, {}),
            ]:
                res = fn(**kw)
                self.assertIsInstance(res, dict)
                self.assertFalse(res.get("success", True))
                self.assertTrue(res.get("blocked", False))

        # When allowed, pin_mumu_and_adb_threads still filters out AC PIDs
        ac_policy.mark_ac_pid(9301, "valorant.exe")
        try:
            ac_proc = MagicMock()
            ac_proc.info = {"pid": 9301, "name": "valorant.exe"}
            with patch.object(mutation_gate, "production_mutation_allowed", return_value=True), \
                 patch("psutil.process_iter", return_value=[ac_proc]):
                res_pin = tiktok_stream_optimizer.pin_mumu_and_adb_threads()
                self.assertIsInstance(res_pin, dict)
                ac_proc.cpu_affinity.assert_not_called()
        finally:
            ac_policy.clear_ac_pid(9301)

    def test_r38_05_dynamic_scheduler_and_sentinel_guard_pid_reuse(self):
        """R38-05: _restore_background_priorities and sentinel audio cache reject reused PIDs."""
        from core.dynamic_scheduler import ProActiveSchedulerWorker
        worker = ProActiveSchedulerWorker()
        worker._deprioritized_pids[8888] = {
            "pid": 8888,
            "create_time": 1000.0,
            "name": "spotify.exe",
            "orig_nice": 0x20,
            "orig_io_prio": 2,
        }
        reused_proc = MagicMock()
        reused_proc.create_time.return_value = 9999.0
        reused_proc.name.return_value = "other.exe"
        with patch("psutil.Process", return_value=reused_proc):
            worker._restore_background_priorities()
        reused_proc.nice.assert_not_called()

        from core import realtime_game_sentinel
        realtime_game_sentinel._HEAL_AUDIO_PIDS = [(7777, "audiodg.exe", 1000.0)]
        realtime_game_sentinel._HEAL_AUDIO_SCAN_TS = 9e18
        fake_reused = MagicMock()
        fake_reused.create_time.return_value = 5000.0
        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=fake_reused), \
             patch("psutil.process_iter", return_value=[]):
            with patch("core._env.is_test_environment", return_value=False):
                realtime_game_sentinel.heal_system_drift(target_pid=0)
        fake_reused.cpu_affinity.assert_not_called()

    def test_r38_06_streamer_widget_and_lucide_cache_bounds(self):
        """R38-06: StreamerWidget filters AC PIDs; lucide_icons caches are bounded and clearable."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from core import ac_policy, daemon
        from ui.streamer_widget import StreamerWidget
        from ui import lucide_icons

        ac_policy.mark_ac_pid(9201, "valorant.exe")
        w = StreamerWidget()
        try:
            with patch.object(daemon, "_get_running_pids", return_value=[9201, 4]), \
                 patch("core.tiktok_stream_optimizer.get_tiktok_stream_status", return_value={"mpo_disabled": False}), \
                 patch("psutil.Process") as mock_proc_cls:
                w.refresh_status()
                mock_proc_cls.assert_not_called()
        finally:
            w._timer.stop()
            w.deleteLater()
            ac_policy.clear_ac_pid(9201)

        lucide_icons.clear_icon_cache()
        for i in range(lucide_icons._MAX_ICON_CACHE_ENTRIES + 20):
            lucide_icons._put_bounded(lucide_icons._PIXMAP_CACHE, (i,), object())
        self.assertLessEqual(len(lucide_icons._PIXMAP_CACHE), lucide_icons._MAX_ICON_CACHE_ENTRIES)
        lucide_icons.clear_icon_cache()
        self.assertEqual(len(lucide_icons._PIXMAP_CACHE), 0)

    def test_r38_07_doctor_worker_stop_and_widget_cleanup(self):
        """R38-07: DoctorTaskWorker exposes cooperative stop() and widget cleanup() clears worker."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from ui.sokara_doctor_widget import DoctorTaskWorker, SokaraDoctorWidget

        dw = DoctorTaskWorker("diagnose")
        self.assertFalse(dw._cancelled)
        dw.stop()
        self.assertTrue(dw._cancelled)

        widget = SokaraDoctorWidget()
        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = True
        widget.worker = mock_worker
        widget.cleanup()
        mock_worker.stop.assert_called_once()
        mock_worker.wait.assert_called_once_with(1500)
        self.assertIsNone(widget.worker)
        widget.deleteLater()

    def test_r38_08_mainwindow_offscreen_e2e_hpet_admin_teardown(self):
        """R38-08 E2E: Real MainWindow offscreen switches pages, verifies ADMIN badge, HPET log, and clean teardown."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        from core import native_api
        from ui import lucide_icons
        from ui.main_window import MainWindow

        with patch.object(native_api, "is_admin", return_value=True):
            window = MainWindow()
            try:
                for _, page_idx, _ in window.nav_buttons:
                    window._switch_page(page_idx)
                diag = getattr(window, "diagnosis_page", None)
                if diag is not None and hasattr(diag, "badge_admin"):
                    self.assertEqual(diag.badge_admin.text(), "ADMIN: OK")

                window._on_apply_hpet()
                if hasattr(window, "log_panel") and window.log_panel is not None:
                    self.assertIn("BCD Edit", window.log_panel.toPlainText())

                window._execute_full_system_teardown()
                self.assertTrue(getattr(window, "_r36_teardown_done", False))
                self.assertEqual(len(lucide_icons._PIXMAP_CACHE), 0)
            finally:
                window.close()
                window.deleteLater()


if __name__ == "__main__":
    unittest.main()
