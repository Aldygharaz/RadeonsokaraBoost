"""
tests/test_rtss_profile_scope.py
Automated test suite verifying Round 7 Findings R7-04 and R7-05:
1. Target filename scoping: Profiles\<game>.cfg for per-game, Profiles\Global (no extension) for global.
2. Byte-exact pre-modification backup and restoration.
3. Non-clobbering external RTSS attachment (owned=False).
"""

import os
import sys
import unittest
import tempfile
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import rtss_pacer_engine


class TestRTSSProfileScope(unittest.TestCase):
    """Verifies profile filename targeting, byte-exact backup, and attach mode."""

    def test_profile_target_naming_convention(self):
        """Global profile must have NO extension; per-game profiles must have .cfg extension."""
        # Global
        filename, tag = rtss_pacer_engine.get_profile_target("")
        self.assertEqual(filename, "Global")
        self.assertEqual(tag, "Global")

        # Per-game
        filename_apex, tag_apex = rtss_pacer_engine.get_profile_target(r"D:\Games\Apex\r5apex.exe")
        self.assertEqual(filename_apex, "r5apex.exe.cfg")
        self.assertEqual(tag_apex, "r5apex.exe")

        filename_cs2, tag_cs2 = rtss_pacer_engine.get_profile_target("cs2.exe")
        self.assertEqual(filename_cs2, "cs2.exe.cfg")
        self.assertEqual(tag_cs2, "cs2.exe")

    def test_backup_and_restore_profile(self):
        """Byte-exact backup must preserve profile state and restore on demand."""
        with tempfile.TemporaryDirectory() as temp_dir:
            profile_path = os.path.join(temp_dir, "test_game.exe.cfg")
            initial_content = "[Framerate]\nLimit=60\nSyncLimiter=0\n[OSD]\nEnableOSD=1\n"
            with open(profile_path, "w", encoding="utf-8") as f:
                f.write(initial_content)

            # 1. Backup
            backup_path = rtss_pacer_engine.backup_profile(temp_dir, "test_game.exe.cfg")
            self.assertIsNotNone(backup_path)
            self.assertTrue(os.path.isfile(backup_path))

            # Verify backup content is identical
            with open(backup_path, "r", encoding="utf-8") as bf:
                self.assertEqual(bf.read(), initial_content)

            # 2. Modify profile
            rtss_pacer_engine.patch_profile_file(profile_path, limit_fps=144, sync_limiter=0, stealth_osd=True)
            with open(profile_path, "r", encoding="utf-8") as pf:
                modified = pf.read()
                self.assertIn("Limit=144", modified)
                self.assertIn("EnableOSD=0", modified)

            # 3. Restore
            restored = rtss_pacer_engine.restore_profile(temp_dir, "test_game.exe.cfg")
            self.assertTrue(restored)

            with open(profile_path, "r", encoding="utf-8") as pf:
                self.assertEqual(pf.read(), initial_content)

    @patch("core.rtss_pacer_engine.psutil.process_iter")
    def test_resolve_active_rtss_detects_external_instance(self, mock_process_iter):
        """Detects running external RTSS (MSI Afterburner) and marks owned=False."""
        mock_proc = MagicMock()
        mock_proc.info = {
            "name": "RTSS.exe",
            "exe": r"C:\Program Files (x86)\RivaTuner Statistics Server\RTSS.exe",
            "pid": 8844,
            "create_time": 1700000000.0,
        }
        mock_process_iter.return_value = [mock_proc]

        res = rtss_pacer_engine.resolve_active_rtss()

        self.assertTrue(res["running"])
        self.assertFalse(res["owned"])
        self.assertEqual(res["pid"], 8844)
        self.assertIn("RivaTuner Statistics Server", res["bin_dir"])


if __name__ == "__main__":
    unittest.main()
