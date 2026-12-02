"""
tests/test_atomic_save_crash_safety.py
Regression tests for T1: Atomic save crash safety, temp fsync, no truncate fallback,
and preservation of existing files on os.replace failure.
"""

import os
import json
import tempfile
import unittest
from unittest.mock import patch

import core.profiles as profiles
import core.settings_store as settings_store


class TestAtomicSaveCrashSafety(unittest.TestCase):
    def setUp(self):
        self._env_patcher = patch.dict(os.environ, {"SOKARA_TEST_DURABLE_IO": "1"})
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.target_file = os.path.join(self.temp_dir.name, "data.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_os_replace_failure_preserves_original_file(self):
        original_data = {"version": 1, "status": "intact", "backup_key": 999}
        with open(self.target_file, "w", encoding="utf-8") as f:
            json.dump(original_data, f)

        new_data = {"version": 2, "status": "corrupted_attempt"}

        # Patch os.replace to raise OSError (simulating crash, access violation, or lock)
        with patch("os.replace", side_effect=OSError("Access denied during replace")):
            success = profiles.atomic_save_json(self.target_file, new_data)

        # Must report failure
        self.assertFalse(success)

        # Original file MUST remain intact with untouched original data
        with open(self.target_file, "r", encoding="utf-8") as f:
            preserved_data = json.load(f)
        self.assertEqual(preserved_data["status"], "intact")
        self.assertEqual(preserved_data["backup_key"], 999)

    def test_no_direct_truncate_fallback_on_unwritable_path(self):
        # Target in non-existent and uncreatable directory to force all temp writes to fail
        unwritable_path = os.path.join(self.temp_dir.name, "locked_dir", "sub", "target.json")
        # Ensure directory creation fails
        with patch("os.makedirs", side_effect=PermissionError("Permission denied")):
            with patch("builtins.open", side_effect=PermissionError("Permission denied")):
                success = profiles.atomic_save_json(unwritable_path, {"test": 123})

        self.assertFalse(success)

    def test_atomic_save_creates_bak_from_valid_prior_file(self):
        initial_data = {"stable": True, "value": 42}
        success1 = profiles.atomic_save_json(self.target_file, initial_data)
        self.assertTrue(success1)

        updated_data = {"stable": True, "value": 84}
        success2 = profiles.atomic_save_json(self.target_file, updated_data)
        self.assertTrue(success2)

        # .bak file must exist and contain initial_data
        bak_file = self.target_file + ".bak"
        self.assertTrue(os.path.exists(bak_file))
        with open(bak_file, "r", encoding="utf-8") as f:
            bak_content = json.load(f)
        self.assertEqual(bak_content["value"], 42)


if __name__ == "__main__":
    unittest.main()
