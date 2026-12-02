"""
tests/test_frame_pacer_hardening.py
Unit tests for Frame Pacer Hardening, Display Cadence, and VRR Synchronization.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)


class TestFramePacerHardening(unittest.TestCase):

    def setUp(self):
        from core import settings_store, frame_pacer, pacer_backend
        settings_store.save_settings({})
        try:
            pacer_backend.reset_decision()
        except Exception:
            pass
        frame_pacer.invalidate_pacer_status_cache()

    def tearDown(self):
        from core import settings_store, frame_pacer, pacer_backend
        settings_store.save_settings({})
        try:
            pacer_backend.reset_decision()
        except Exception:
            pass
        frame_pacer.invalidate_pacer_status_cache()

    def test_roblox_and_delta_force_in_known_games(self):
        """Verify Roblox and Delta Force variants exist in fps_meter.KNOWN_GAMES_MAP."""
        from core.fps_meter import KNOWN_GAMES_MAP
        self.assertIn("robloxplayerbeta.exe", KNOWN_GAMES_MAP)
        self.assertIn("roblox.exe", KNOWN_GAMES_MAP)
        self.assertIn("dfclient.exe", KNOWN_GAMES_MAP)
        self.assertIn("dfclient-win64-shipping.exe", KNOWN_GAMES_MAP)
        self.assertEqual(KNOWN_GAMES_MAP["roblox.exe"], "Roblox")
        self.assertEqual(KNOWN_GAMES_MAP["dfclient.exe"], "Delta Force")

    def test_monitor_refresh_rate_override(self):
        """Verify user can override display Hz (e.g. 320Hz) and precision engine synchronizes."""
        from core import frame_pacer
        from core.precision_pacer_engine import PrecisionPacerEngine
        from core.fps_meter import PrecisionGameFpsMeter
        from core.display_cadence_harmonizer import DisplayCadenceHarmonizer

        try:
            # Set 320 Hz override
            eff_hz = frame_pacer.set_monitor_refresh_rate_override(320)
            self.assertEqual(eff_hz, 320)
            self.assertEqual(frame_pacer.get_monitor_refresh_rate_override(), 320)
            self.assertEqual(frame_pacer.get_primary_monitor_refresh_rate(), 320)

            # Precision engine must have updated monitor_hz to 320
            pacer = PrecisionPacerEngine.get_instance()
            self.assertEqual(pacer.monitor_hz, 320)
            self.assertTrue(pacer._monitor_hz_manual)

            # Optimal VRR cap for 320Hz should be 315 FPS (320 - 5)
            self.assertEqual(frame_pacer.get_optimal_vrr_cap(320), 315)

            # PrecisionGameFpsMeter and DisplayCadenceHarmonizer must reflect 320Hz
            meter = PrecisionGameFpsMeter()
            self.assertEqual(meter._detect_monitor_refresh_rate(), 320)

            harmonizer = DisplayCadenceHarmonizer.get_instance()
            self.assertEqual(harmonizer.get_current_hz(), 320)

            # Primary display device name must resolve or be None on non-Windows
            primary_dev = frame_pacer.get_primary_display_device_name()
            if primary_dev is not None:
                self.assertTrue(primary_dev.startswith(r"\\.\DISPLAY"))
        finally:
            # Reset back to auto-detect
            frame_pacer.set_monitor_refresh_rate_override(0)
            self.assertEqual(frame_pacer.get_monitor_refresh_rate_override(), 0)
            pacer = PrecisionPacerEngine.get_instance()
            self.assertFalse(pacer._monitor_hz_manual)

    def test_uncapped_hot_pacing_settings_persistence(self):
        """Verify apply_hot_pacing(0) and disable_frame_pacing update all persistent settings."""
        from core import frame_pacer, settings_store

        # First simulate an active state
        settings_store.set_setting("frame_pacer_enabled", True)
        settings_store.set_setting("frame_pacer_preset", "console_60")
        settings_store.set_setting("frame_pacer_target_fps", 60)
        settings_store.set_setting("frame_pacer_target_frametime_ms", 16.667)
        settings_store.set_setting("frame_pacer_driver_ceiling", 60)
        settings_store.set_setting("frame_pacer_is_emulator", True)

        # Call apply_hot_pacing(0)
        with frame_pacer.pacer_caller("user"):
            res = frame_pacer.apply_hot_pacing(0)
        self.assertTrue(res.get("success"))
        self.assertFalse(res.get("enabled"))
        self.assertEqual(res.get("target_fps"), 0)

        s = settings_store.load_settings()
        self.assertFalse(s.get("frame_pacer_enabled"))
        self.assertEqual(s.get("frame_pacer_preset"), "uncapped")
        self.assertEqual(s.get("frame_pacer_target_fps"), 0)
        self.assertEqual(s.get("frame_pacer_target_frametime_ms"), 0.0)
        self.assertEqual(s.get("frame_pacer_driver_ceiling"), 0)
        self.assertFalse(s.get("frame_pacer_is_emulator"))

        # Re-arm and test disable_frame_pacing()
        settings_store.set_setting("frame_pacer_enabled", True)
        settings_store.set_setting("frame_pacer_preset", "144fps")
        settings_store.set_setting("frame_pacer_target_fps", 144)

        with frame_pacer.pacer_caller("user"):
            d_res = frame_pacer.disable_frame_pacing()
        self.assertTrue(d_res.get("success"))
        s2 = settings_store.load_settings()
        self.assertFalse(s2.get("frame_pacer_enabled"))
        self.assertEqual(s2.get("frame_pacer_preset"), "uncapped")
        self.assertEqual(s2.get("frame_pacer_target_fps"), 0)
        self.assertEqual(s2.get("frame_pacer_target_frametime_ms"), 0.0)

    def test_frame_pacer_status_dual_keys_compatibility(self):
        """Verify get_frame_pacer_status provides both enabled and pacing_enabled keys."""
        from core import frame_pacer
        st = frame_pacer.get_frame_pacer_status()
        self.assertIn("enabled", st)
        self.assertIn("pacing_enabled", st)
        self.assertEqual(st["enabled"], st["pacing_enabled"])

    def test_dashboard_combo_fps_sync_logic(self):
        """Verify _sync_dashboard_combo_fps correctly handles standard and custom fps targets."""
        from ui.main_window import MainWindow
        from PyQt6.QtWidgets import QApplication, QComboBox, QLabel
        app = QApplication.instance() or QApplication([])

        mock_win = MagicMock(spec=MainWindow)
        mock_win.combo_fps_cap = QComboBox()
        mock_win.combo_fps_cap.addItems(["Uncapped (0 FPS)", "60 FPS", "120 FPS", "160 FPS"])
        mock_win.fps_badge = QLabel()

        # Call the actual unbound method on the mock
        MainWindow._sync_dashboard_combo_fps(mock_win, 120)
        self.assertIn("120", mock_win.combo_fps_cap.currentText())
        self.assertIn("120 FPS", mock_win.fps_badge.text())

        MainWindow._sync_dashboard_combo_fps(mock_win, 0)
        self.assertIn("Uncapped", mock_win.combo_fps_cap.currentText())
        self.assertIn("UNCAPPED", mock_win.fps_badge.text())

        # Test custom target (e.g. 117 FPS)
        MainWindow._sync_dashboard_combo_fps(mock_win, 117)
        self.assertIn("117 FPS (Custom Target)", mock_win.combo_fps_cap.currentText())
        self.assertIn("117 FPS", mock_win.fps_badge.text())

    def test_emulator_pacing_driver_ceiling_and_frtc_decoupling(self):
        """
        Verify that emulator pacing explicitly handles driver ceiling = 0 (FRTC unhooked)
        and get_pacer_status prevents external driver FRTC from overwriting emulator target FPS.
        """
        from core import frame_pacer, settings_store
        res = frame_pacer.set_amd_hardware_pacing(120, driver_ceiling_fps=0, is_emulator=True)
        self.assertIsInstance(res, dict)

        settings_store.set_setting("frame_pacer_enabled", True)
        settings_store.set_setting("frame_pacer_target_fps", 120)
        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 120)
        settings_store.set_setting("frame_pacer_is_emulator", True)
        settings_store.set_setting("frame_pacer_driver_ceiling", 0)
        settings_store.set_setting("frame_pacer_vrr_mode", "off")
        settings_store.set_setting("pacer_vrr_mode", "off")
        frame_pacer.invalidate_pacer_status_cache()

        st = frame_pacer.get_frame_pacer_status()
        self.assertEqual(st["target_fps"], 120)


if __name__ == "__main__":
    unittest.main()
