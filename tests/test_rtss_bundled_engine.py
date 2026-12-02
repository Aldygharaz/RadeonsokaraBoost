"""
tests/test_rtss_bundled_engine.py
Automated test suite verifying the Bundled Portable RTSS Engine,
dual-backend FramePacer architecture, configuration persistence,
stealth OSD toggling, and UI engine synchronization.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import core
import ui
from core import rtss_pacer_engine
from core import settings_store
from core import frame_pacer


class TestRTSSBundledEngine(unittest.TestCase):
    """Verifies the integrity and operation of the bundled portable RTSS engine."""

    def test_bundled_rtss_directory_structure(self):
        """Verifies that bin/rtss contains essential binaries and profile folders."""
        bin_dir = rtss_pacer_engine.get_rtss_bin_dir()
        self.assertTrue(os.path.isdir(bin_dir), f"RTSS bin dir does not exist: {bin_dir}")
        self.assertTrue(rtss_pacer_engine.is_rtss_installed(), "RTSS reported as not installed")

        exe_path = os.path.join(bin_dir, "RTSS.exe")
        dll_path = os.path.join(bin_dir, "RTSSHooks64.dll")
        rtfc_path = os.path.join(bin_dir, "RTFC.dll")
        profiles_dir = os.path.join(bin_dir, "Profiles")

        self.assertTrue(os.path.exists(exe_path), f"RTSS.exe missing at {exe_path}")
        self.assertTrue(os.path.exists(dll_path), f"RTSSHooks64.dll missing at {dll_path}")
        self.assertTrue(os.path.exists(rtfc_path), f"RTFC.dll missing at {rtfc_path}")
        self.assertTrue(os.path.isdir(profiles_dir), f"Profiles directory missing at {profiles_dir}")

        # Assert skin and configuration assets to prevent "Failed to load default.usf skin!" popup
        skin_path = os.path.join(bin_dir, "Skins", "default.usf")
        self.assertTrue(os.path.exists(skin_path), f"default.usf skin missing at {skin_path}")
        config_path = os.path.join(bin_dir, "Profiles", "Config")
        self.assertTrue(os.path.exists(config_path), f"Profiles/Config missing at {config_path}")
        self.assertTrue(os.path.isdir(os.path.join(bin_dir, "Fonts")), "Fonts directory missing")
        self.assertTrue(os.path.isdir(os.path.join(bin_dir, "Localization")), "Localization directory missing")
        self.assertTrue(os.path.isdir(os.path.join(bin_dir, "Vulkan")), "Vulkan directory missing")

    def test_set_rtss_pacing_and_profiles(self):
        """Verifies setting pacing updates profiles and internal state cache."""
        # 1. Set 120 FPS Async Stealth
        ok = rtss_pacer_engine.set_rtss_pacing(target_fps=120, sync_mode=0, stealth_osd=True)
        self.assertTrue(ok, "Failed to apply 120 FPS RTSS pacing")
        self.assertEqual(rtss_pacer_engine._LAST_SET_FPS, 120)
        self.assertEqual(rtss_pacer_engine._LAST_SET_SYNC_MODE, 0)
        self.assertTrue(rtss_pacer_engine._LAST_SET_STEALTH)

        # Check Global profile written in runtime directory
        global_cfg = os.path.join(rtss_pacer_engine.get_rtss_runtime_dir(), "Profiles", "Global")
        self.assertTrue(os.path.exists(global_cfg), f"Global profile file missing: {global_cfg}")
        with open(global_cfg, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
            self.assertIn("Limit=120", content)
            self.assertIn("SyncLimiter=0", content)

        # 2. Reset / Disable RTSS limit (0 FPS)
        ok_reset = rtss_pacer_engine.set_rtss_pacing(target_fps=0, sync_mode=0)
        self.assertTrue(ok_reset, "Failed to reset RTSS pacing to 0")
        self.assertEqual(rtss_pacer_engine._LAST_SET_FPS, 0)

        with open(global_cfg, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
            self.assertIn("Limit=0", content)

    def test_rtss_process_status(self):
        """Verifies process status check returns a valid boolean."""
        status = rtss_pacer_engine.is_rtss_running()
        self.assertIsInstance(status, bool)

    def test_read_rtss_shared_memory_safe(self):
        """Verifies reading RTSS shared memory executes safely without crashing."""
        shm = rtss_pacer_engine.read_rtss_shared_memory()
        self.assertIsInstance(shm, dict)
        self.assertIn("connected", shm)
        self.assertIn("fps", shm)
        self.assertIn("frametime_ms", shm)
        self.assertIn("active_pid", shm)

    def test_core_dual_backend_pacing(self):
        """Verifies apply_hot_pacing delegates between RTSS and AMD backends cleanly."""
        orig_setting = settings_store.get_setting("frame_pacer_engine", "rtss")
        try:
            # Mode A: RTSS Backend
            settings_store.set_setting("frame_pacer_engine", "rtss")
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(144)
            self.assertEqual(rtss_pacer_engine._LAST_SET_FPS, 144)

            # Mode B: AMD Native Driver Backend
            settings_store.set_setting("frame_pacer_engine", "amd")
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(144)
            # In AMD mode, RTSS limit must be zeroed to prevent dual-limiter conflict
            self.assertEqual(rtss_pacer_engine._LAST_SET_FPS, 0)

            # Mode C: Disable Pacing (0 FPS)
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(0)
            self.assertEqual(rtss_pacer_engine._LAST_SET_FPS, 0)
        finally:
            settings_store.set_setting("frame_pacer_engine", orig_setting)
            rtss_pacer_engine.set_rtss_pacing(0)

    def test_ui_frame_pacer_engine_selector(self):
        """Verifies that FramePacerWidget has the RTSS/AMD engine selector properly mounted."""
        from PyQt6.QtWidgets import QApplication
        from ui.frame_pacer_widget import FramePacerWidget

        app = QApplication.instance()
        if not app:
            app = QApplication([])

        widget = FramePacerWidget()
        self.assertTrue(hasattr(widget, "combo_pacer_engine"), "combo_pacer_engine missing from FramePacerWidget")
        self.assertTrue(hasattr(widget, "chk_stealth_osd"), "chk_stealth_osd missing from FramePacerWidget")

        self.assertEqual(widget.combo_pacer_engine.count(), 2)
        self.assertEqual(widget.combo_pacer_engine.itemData(0), "rtss")
        self.assertEqual(widget.combo_pacer_engine.itemData(1), "amd")

        # Verify switching combo updates settings
        orig_engine = settings_store.get_setting("frame_pacer_engine", "rtss")
        try:
            widget.combo_pacer_engine.setCurrentIndex(1)
            self.assertEqual(settings_store.get_setting("frame_pacer_engine"), "amd")

            widget.combo_pacer_engine.setCurrentIndex(0)
            self.assertEqual(settings_store.get_setting("frame_pacer_engine"), "rtss")
        finally:
            settings_store.set_setting("frame_pacer_engine", orig_engine)


if __name__ == "__main__":
    unittest.main()
