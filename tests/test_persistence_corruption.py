"""
tests/test_persistence_corruption.py
Regression tests for T1: Persistence resilience against file corruption,
null bytes, truncation, quarantine renaming, backup restoration, and degraded mode safety.
"""

import os
import json
import tempfile
import unittest
from unittest.mock import patch

import core
import core.profiles as profiles
import core.settings_store as settings_store
import core.flight_recorder as flight_recorder


class TestPersistenceCorruption(unittest.TestCase):
    def setUp(self):
        self._env_patcher = patch.dict(os.environ, {"SOKARA_TEST_DURABLE_IO": "1"})
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.target_settings = os.path.join(self.temp_dir.name, "settings.json")
        self.target_profiles = os.path.join(self.temp_dir.name, "profiles.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_settings_null_bytes_quarantine_and_bak_recovery(self):
        # Setup: create a valid .bak with backup_registry keys
        bak_data = {
            "fps_target": 120,
            "backup_network_throttling": 10,
            "backup_system_responsiveness": 20,
        }
        with open(self.target_settings + ".bak", "w", encoding="utf-8") as f:
            json.dump(bak_data, f)

        # Write corrupt null bytes into target settings file
        with open(self.target_settings, "wb") as f:
            f.write(b"\x00" * 512)

        with patch.object(settings_store, "SETTINGS_FILE", self.target_settings):
            loaded = settings_store.load_settings()

        # Target settings should have been restored from .bak
        self.assertEqual(loaded.get("backup_network_throttling"), 10)
        self.assertEqual(loaded.get("backup_system_responsiveness"), 20)

        # A quarantine file should exist
        quarantined = [f for f in os.listdir(self.temp_dir.name) if ".corrupt-" in f]
        self.assertGreater(len(quarantined), 0)

        # Flight recorder should have recorded event
        events = flight_recorder.get_recent_events(limit=20)
        quarantine_events = [e for e in events if "QUARANTINED" in e.get("event_type", "")]
        self.assertGreater(len(quarantine_events), 0)

    def test_settings_empty_file_quarantined_degraded_mode(self):
        # Write 0-byte file without .bak
        with open(self.target_settings, "wb") as f:
            f.write(b"")

        with patch.object(settings_store, "SETTINGS_FILE", self.target_settings):
            loaded = settings_store.load_settings()

        # Should return default settings dict
        self.assertIsInstance(loaded, dict)
        self.assertTrue(settings_store.is_degraded())

        # Quarantined file must exist
        quarantined = [f for f in os.listdir(self.temp_dir.name) if ".corrupt-" in f]
        self.assertGreater(len(quarantined), 0)

    def test_settings_truncated_json_recovered_from_bak(self):
        bak_data = {"test_mode": True, "backup_mmcss_priority": 8}
        with open(self.target_settings + ".bak", "w", encoding="utf-8") as f:
            json.dump(bak_data, f)

        # Truncated JSON
        with open(self.target_settings, "w", encoding="utf-8") as f:
            f.write('{"test_mode": true, "backup_mmcss_')

        with patch.object(settings_store, "SETTINGS_FILE", self.target_settings):
            loaded = settings_store.load_settings()

        self.assertEqual(loaded.get("backup_mmcss_priority"), 8)
        self.assertFalse(settings_store.is_degraded())

    def test_degraded_mode_blocks_overwriting_backup_keys(self):
        # Create a valid settings file on disk with backup keys
        disk_data = {
            "fps_target": 60,
            "backup_mmcss_network_throttling": 0,
            "backup_gpu_priority": 8,
        }
        with open(self.target_settings, "w", encoding="utf-8") as f:
            json.dump(disk_data, f)

        with patch.object(settings_store, "SETTINGS_FILE", self.target_settings):
            settings_store.set_degraded(True)
            try:
                # Attempt to save stripped default settings without backup_* keys
                stripped_settings = {"fps_target": 60}
                saved = settings_store.save_settings(stripped_settings)
                # Must be blocked (fail-closed)
                self.assertFalse(saved)

                # Disk file must still have original backup keys
                with open(self.target_settings, "r", encoding="utf-8") as f:
                    re_read = json.load(f)
                self.assertEqual(re_read.get("backup_gpu_priority"), 8)
            finally:
                settings_store.set_degraded(False)

    def test_profiles_corrupt_null_bytes_quarantine_and_never_returns_none(self):
        # Corrupt profiles file with binary garbage / null bytes
        with open(self.target_profiles, "wb") as f:
            f.write(b"\x00\xff\xfe\x00" * 64)

        with patch.object(profiles, "_get_profiles_path", return_value=self.target_profiles):
            profs = profiles.load_profiles()

        self.assertIsInstance(profs, dict)
        self.assertIsNotNone(profs)

        # Quarantined file must exist
        quarantined = [f for f in os.listdir(self.temp_dir.name) if ".corrupt-" in f]
        self.assertGreater(len(quarantined), 0)


if __name__ == "__main__":
    unittest.main()
