"""
tests/test_godtier_validation.py
Comprehensive end-to-end verification for all critical subsystems:
1. AMD FRTC hardware FPS capping (120 FPS) and driver status sync.
2. Livestreaming split optimization (Dual-CCX split) and restoration.
3. Zen 2 CCX affinity partitioning (CCX0 gaming, CCX1 streaming/OBS/OBSBOT, Cores 14-15 Audio Sanctuary).
4. MSI App Player / BlueStacks 5 (HD-Player.exe) profile configuration and invariants.
5. PyQt6 MainWindow offscreen initialization across all 9 pages and 17 profiles.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock
import psutil

# Ensure offscreen platform for Qt tests
os.environ["QT_QPA_PLATFORM"] = "offscreen"

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)

from core import optimizer, frtc_engine, frtc_verifier, streamer_optimizer, streaming_zone_verifier, mumu_scrcpy_optimizer
from PyQt6.QtWidgets import QApplication
from ui.main_window import MainWindow


class TestGodTierValidation(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["", "-platform", "offscreen"])

    def test_01_amd_frtc_hardware_fps_capping(self):
        """Test AMD FRTC hardware FPS capping via optimizer.set_amd_hardware_fps_cap(120)."""
        import ctypes
        if not (hasattr(ctypes, 'windll') and hasattr(ctypes.windll, 'shell32') and hasattr(ctypes.windll.shell32, 'IsUserAnAdmin') and ctypes.windll.shell32.IsUserAnAdmin()):
            self.skipTest("Requires Administrator elevation to modify HKLM AMD driver registry")

        res = optimizer.set_amd_hardware_fps_cap(120)
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success", False))

        # Check driver status via frtc_engine
        drv_status = frtc_engine.query_amd_hardware_fps_cap()
        self.assertIsInstance(drv_status, dict)
        self.assertTrue(drv_status.get("frtc_enabled"))
        self.assertEqual(drv_status.get("target_fps"), 120)

        # Check verifier status
        sync_res = frtc_verifier.verify_frtc_sync()
        self.assertIsInstance(sync_res, dict)
        self.assertTrue(sync_res.get("in_sync"))
        self.assertEqual(sync_res.get("sokara_target"), 120)

    def test_02_livestreaming_split_optimization_and_restoration(self):
        """Test livestreaming split optimization and restoration."""
        with patch.object(psutil.Process, "nice"), patch.object(psutil.Process, "cpu_affinity"):
            res_opt = streamer_optimizer.optimize_streamer_dual_ccx_split()
            self.assertIsInstance(res_opt, dict)
            self.assertTrue(res_opt.get("success", False))
            self.assertIn("Streamer Multitasking 5-Zone Aktif", res_opt.get("message", ""))

            res_rest = streamer_optimizer.restore_streamer_dual_ccx_split()
            self.assertIsInstance(res_rest, dict)
            self.assertTrue(res_rest.get("success", False))

    def test_03_zen2_ccx_affinity_partitioning(self):
        """Test Zen 2 CCX affinity partitioning (CCX0 for Gaming, CCX1 for Streaming/OBS/OBSBOT, Cores 14-15 Audio Sanctuary)."""
        zones = streaming_zone_verifier._get_system_zones()
        self.assertEqual(zones["game_zone"], set(range(8)), "CCX0 must be Cores 0-7 for gaming")
        # R11-03: Elimination of 2-thread micro-zoning (OBS and encoders get full CCX1 non-sanctuary)
        self.assertGreater(len(zones["encoder_zone"]), 2, "CCX1 encoder zone must not be starved to 2 threads")
        self.assertTrue(set([8, 9]).issubset(set(zones["encoder_zone"])))
        self.assertEqual(zones["sanctuary_cores"], {14, 15}, "Audio Sanctuary must be Cores 14-15")

        # Invariant: Disjointness between CCX0 (gaming) and CCX1 zones
        self.assertTrue(zones["game_zone"].isdisjoint(zones["encoder_zone"]))
        self.assertTrue(zones["game_zone"].isdisjoint(zones["sanctuary_cores"]))

    def test_04_msi_app_player_profile_configuration(self):
        """Test MSI App Player / BlueStacks 5 (HD-Player.exe) profile configuration."""
        window = MainWindow()
        profiles = window.current_profiles
        self.assertIn("MSI App Player (Android Emulator)", profiles)
        msi_prof = profiles["MSI App Player (Android Emulator)"]
        self.assertEqual(msi_prof["process_name"], "HD-Player.exe")
        self.assertEqual(msi_prof["affinity_mode"], "CCX0_ALL")
        self.assertEqual(msi_prof["target_fps"], 60)
        self.assertTrue(msi_prof["auto_boost"])
        self.assertIn("bstksvc.exe", msi_prof["extra_kill_targets"])
        self.assertIn("bstkvmmgr.exe", msi_prof["extra_kill_targets"])

    def test_05_pyqt6_mainwindow_offscreen_pages_and_profiles(self):
        """Test PyQt6 MainWindow offscreen initialization across all pages and profiles."""
        window = MainWindow()
        self.assertIsNotNone(window)
        stack = window.pages
        self.assertEqual(stack.count(), 9, "Expected 9 pages in stacked widget")

        # Test switching to all pages
        for btn, page_idx, icon in window.nav_buttons:
            window._switch_page(page_idx)
            self.assertEqual(stack.currentIndex(), page_idx, f"Failed switching to page {page_idx} ({icon})")
            widget = stack.currentWidget()
            self.assertIsNotNone(widget)

        # Test all profiles exist in current_profiles
        self.assertEqual(len(window.current_profiles), 17)
        expected_profiles = [
            "Generic / Global Boost",
            "Delta Force: Hawk Ops",
            "Roblox",
            "Valorant",
            "Counter-Strike 2",
            "Apex Legends",
            "PUBG: Battlegrounds",
            "Call of Duty: Warzone",
            "Battlefield 6 / 2042",
            "Crimson Desert",
            "Dota 2",
            "GTA V / FiveM",
            "MSI App Player (Android Emulator)",
            "MuMu Player 12 (Android Emulator)",
            "Scrcpy Mobile Mirroring",
            "Console Mode (80 FPS Paced)",
            "Console Mode (90 FPS Paced)",
        ]
        for ep in expected_profiles:
            self.assertIn(ep, window.current_profiles)


if __name__ == "__main__":
    unittest.main()
