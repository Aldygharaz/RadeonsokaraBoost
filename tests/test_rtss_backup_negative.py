"""
tests/test_rtss_backup_negative.py
Negative test suite for RTSS single-backup and tamper-proof restore (R8-03, R8-15).
Verifies:
1. Profile backup only captures the original pre-modification file once; subsequent modifications NEVER overwrite it.
2. SHA-256 hash verification prevents restore from corrupted or tampered backups.
3. Profile is restored to exact initial byte-identical content upon restore.
"""

import os
import sys
import unittest
import tempfile
import hashlib

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import rtss_pacer_engine
from core import settings_store


class TestRTSSBackupNegative(unittest.TestCase):
    """Verifies single-backup invariant and SHA-256 verified restore."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="sokara_rtss_bak_test_")
        self.profiles_dir = os.path.join(self.test_dir, "Profiles")
        os.makedirs(self.profiles_dir, exist_ok=True)

        # Clear any prior settings
        settings_store.set_setting("backup_rtss_profile_Global", None)
        settings_store.set_setting("backup_rtss_profile_hash_Global", None)
        settings_store.set_setting("backup_rtss_profile_created_by_sokara_Global", None)

        # Create original Global profile
        self.global_path = os.path.join(self.profiles_dir, "Global")
        self.initial_content = "[Framerate]\nLimit=0\nSyncLimiter=0\n[OSD]\nEnableOSD=1\n"
        with open(self.global_path, "w", encoding="utf-8") as f:
            f.write(self.initial_content)
        self.initial_hash = hashlib.sha256(self.initial_content.encode("utf-8")).hexdigest()

    def tearDown(self):
        # Clear settings
        settings_store.set_setting("backup_rtss_profile_Global", None)
        settings_store.set_setting("backup_rtss_profile_hash_Global", None)
        settings_store.set_setting("backup_rtss_profile_created_by_sokara_Global", None)

    def test_original_backup_preserved_across_multiple_modifications(self):
        """Applying multiple consecutive FPS limits must NEVER overwrite the initial backup (R8-03)."""
        # 1. First modification: create backup
        bak1 = rtss_pacer_engine.backup_profile(self.profiles_dir, "Global")
        self.assertIsNotNone(bak1)
        self.assertTrue(os.path.isfile(bak1))
        with open(bak1, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), self.initial_content)

        # Modify profile to 60 FPS
        rtss_pacer_engine.patch_profile_file(self.global_path, limit_fps=60)

        # 2. Second modification: backup_profile must return existing backup without modifying it
        bak2 = rtss_pacer_engine.backup_profile(self.profiles_dir, "Global")
        self.assertEqual(bak1, bak2)
        with open(bak2, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), self.initial_content, "Backup was overwritten with modified 60 FPS content!")

        # Modify profile to 144 FPS
        rtss_pacer_engine.patch_profile_file(self.global_path, limit_fps=144)

        # 3. Third modification
        bak3 = rtss_pacer_engine.backup_profile(self.profiles_dir, "Global")
        self.assertEqual(bak1, bak3)
        with open(bak3, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), self.initial_content, "Backup was overwritten with modified 144 FPS content!")

        # 4. Restore: must return exact initial state
        restored = rtss_pacer_engine.restore_profile(self.profiles_dir, "Global")
        self.assertTrue(restored)
        with open(self.global_path, "r", encoding="utf-8") as f:
            restored_content = f.read()
            self.assertEqual(restored_content, self.initial_content)
            restored_hash = hashlib.sha256(restored_content.encode("utf-8")).hexdigest()
            self.assertEqual(restored_hash, self.initial_hash)

    def test_tampered_backup_aborts_restore(self):
        """If backup file is corrupted or tampered (SHA-256 mismatch), restore must abort to prevent damage (R8-03)."""
        bak_path = rtss_pacer_engine.backup_profile(self.profiles_dir, "Global")
        self.assertIsNotNone(bak_path)

        # Tamper with backup file
        with open(bak_path, "w", encoding="utf-8") as f:
            f.write("[CORRUPTED] MALFORMED DATA")

        # Attempt restore: must return False and not write corrupted data
        success = rtss_pacer_engine.restore_profile(self.profiles_dir, "Global")
        self.assertFalse(success, "restore_profile should abort when SHA256 checksum fails!")


if __name__ == "__main__":
    unittest.main()
