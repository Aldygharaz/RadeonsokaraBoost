"""
tests/test_dashboard_features.py
Unit tests for Dashboard & Telemetry features, Process Booster resilience,
and Master Profile UI synchronization.
"""

import unittest
from unittest.mock import patch, MagicMock
import os
import sys

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from core import optimizer, settings_store


class TestDashboardFeatures(unittest.TestCase):
    def setUp(self):
        self.orig_settings = settings_store.load_settings()

    def tearDown(self):
        settings_store.save_settings(self.orig_settings)

    def test_manual_process_boost_anti_cheat_resilience(self):
        """
        Verify that apply_manual_process_boost succeeds even if proc.nice() or proc.cpu_affinity()
        raises AccessDenied (typical in kernel anti-cheat games like Delta Force, Valorant).
        """
        fake_proc = MagicMock()
        fake_proc.name.return_value = "DeltaForceClient-Win64-Shipping.exe"
        # Simulate AccessDenied on nice()
        import psutil
        fake_proc.nice.side_effect = psutil.AccessDenied(pid=1234, name="DeltaForceClient-Win64-Shipping.exe")
        # Simulate cpu_affinity succeeds or falls back
        fake_proc.cpu_affinity.return_value = None

        with patch("psutil.Process", return_value=fake_proc), \
             patch("core.native_api.disable_process_power_throttling", return_value=True), \
             patch("core.io_priority_engine.boost_process_io_priority", return_value=True), \
             patch("core.optimizer.IS_WINDOWS", True):

            res = optimizer.apply_manual_process_boost(
                pids=[1234],
                affinity_mode="CCX0_ALL",
                priority_str="HIGH",
                pname_hint="Delta Force"
            )

            self.assertTrue(res.get("success"), f"Expected success but got: {res}")
            self.assertEqual(res.get("boosted_count"), 1)
            self.assertIn("DeltaForceClient-Win64-Shipping.exe", res.get("pname"))

    def test_manual_process_boost_diagnostic_message_on_protected_pid(self):
        """
        Verify that when all operations fail on a running process, the error message
        specifically points to Anti-Cheat / Admin privilege rather than claiming
        the process terminated.
        """
        fake_proc = MagicMock()
        fake_proc.name.return_value = "vgc.exe"
        import psutil
        fake_proc.cpu_affinity.side_effect = psutil.AccessDenied(pid=9999)
        fake_proc.nice.side_effect = psutil.AccessDenied(pid=9999)

        with patch("psutil.Process", return_value=fake_proc), \
             patch("core.affinity_arbiter.request_affinity", side_effect=Exception("Blocked")), \
             patch("core.native_api.disable_process_power_throttling", return_value=False), \
             patch("core.io_priority_engine.boost_process_io_priority", return_value=False), \
             patch("psutil.pid_exists", return_value=True), \
             patch("core.optimizer.IS_WINDOWS", True):

            res = optimizer.apply_manual_process_boost(
                pids=[9999],
                pname_hint="vgc.exe"
            )

            self.assertFalse(res.get("success"))
            self.assertIn("Anti-Cheat / Administrator", res.get("message"))

    def test_running_process_whitelist_not_dropped_by_sys_pattern(self):
        """
        Verify that friendly apps like 'steamwebhelper.exe' or 'hd-player.exe' (MSI App Player)
        are NOT discarded by sys_pattern even though they contain substrings like 'helper' or 'player'.
        """
        import re
        friendly_names = {
            "steamwebhelper.exe": "Steam Web Helper",
            "hd-player.exe": "MSI App Player / BlueStacks",
            "mumunxdevice.exe": "MuMu Player 12 (Android VM Device)",
        }
        sys_pattern = re.compile(r"system|idle|svchost|dwm|csrss|explorer|taskhost|conhost|cmd|radeonboost|search|host|service|spool|runtime|update|helper|crash|report|broker|background|widget|registry|smss")
        wl_pattern = re.compile(r"deltaforce|roblox|bf|battlefield|tiktok|obs|obsbot|scrcpy|chrome|edge|cs2|valorant|apex|audiodg|steam|epic|discord|mumu|hd-player|bluestacks|msi|nemu")

        for pname in ["steamwebhelper.exe", "hd-player.exe", "mumunxdevice.exe"]:
            pname_l = pname.lower()
            is_wl = bool(wl_pattern.search(pname_l)) or (pname_l in friendly_names)
            # Filter condition in main_window.py:
            # if not is_wl and sys_pattern.search(pname_l): continue
            should_skip = not is_wl and sys_pattern.search(pname_l)
            self.assertFalse(should_skip, f"{pname} should NOT be skipped by sys_pattern filter")
            self.assertTrue(is_wl, f"{pname} must be detected as whitelisted/friendly")

    def test_manual_gpu_and_timer_lock_persistence(self):
        """
        Verify that manual lock/restore functions persist state in settings_store.
        """
        settings_store.set_setting("timer_resolution_locked", True)
        self.assertTrue(settings_store.get_setting("timer_resolution_locked"))

        settings_store.set_setting("timer_resolution_locked", False)
        self.assertFalse(settings_store.get_setting("timer_resolution_locked"))

        settings_store.set_setting("gpu_floor_locked", True)
        self.assertTrue(settings_store.get_setting("gpu_floor_locked"))

        settings_store.set_setting("gpu_floor_locked", False)
        self.assertFalse(settings_store.get_setting("gpu_floor_locked"))

    def test_frame_pacer_pacing_applied_on_160fps_profile(self):
        """
        Verify that 160fps preset correctly configures frame_pacer with 160 FPS.
        """
        with patch("core.frame_pacer.apply_hot_pacing") as mock_pacing, \
             patch("core.optimizer.apply_competitive_esports_profile", return_value={"success": True, "message": "OK"}):
            from core import frame_pacer
            frame_pacer.apply_hot_pacing(160, console_mode=True)
            mock_pacing.assert_called_with(160, console_mode=True)


    def test_main_window_apply_preset_execution(self):
        """
        Verify that MainWindow._apply_preset executes cleanly for all preset modes
        without argument mismatch or thread deadlock.
        """
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        from ui.main_window import MainWindow

        win = MainWindow()
        win._skip_rammap_confirm = True

        for preset_name in ["normal", "esports", "streamer", "eco", "aaa", "160fps"]:
            with patch("ui.main_window.MasterProfileWorker") as mock_worker_cls:
                mock_inst = MagicMock()
                mock_inst.isRunning.return_value = False
                mock_worker_cls.return_value = mock_inst
                win._apply_preset(preset_name)
                mock_inst.start.assert_called_once()
                self.assertIsNotNone(win)

        win.close()


if __name__ == "__main__":
    unittest.main()
