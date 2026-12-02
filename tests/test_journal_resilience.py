"""
tests/test_journal_resilience.py
Unit tests verifying session journal crash resilience, WAL fail-closed semantics,
CRC32 verification, .bak recovery, and corruption quarantine.
"""
import os
import sys
import json
import time
import tempfile
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import session_journal


class TestJournalResilience(unittest.TestCase):
    def setUp(self):
        self._env_patcher = patch.dict(os.environ, {"SOKARA_TEST_DURABLE_IO": "1"})
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)
        # Guarantee isolated sandbox path
        self.test_dir = tempfile.mkdtemp(prefix="journal_test_")
        self.journal_path = os.path.join(self.test_dir, "session_journal.json")
        self.patcher = patch.object(session_journal, "get_journal_path", return_value=self.journal_path)
        self.patcher.start()
        session_journal.clear_journal()

    def tearDown(self):
        self.patcher.stop()

    def test_wal_write_intent_before_action(self):
        """Verify WAL prepare_pending_services sets pending_services and dirty=True before action."""
        success = session_journal.prepare_pending_services(["DiagTrack", "WSearch"])
        self.assertTrue(success)

        data = session_journal.read_journal()
        self.assertTrue(data["dirty"])
        self.assertIn("DiagTrack", data["pending_services"])
        self.assertIn("WSearch", data["pending_services"])
        self.assertEqual(data["services_stopped"], [])

        # Confirm move from pending to stopped
        session_journal.confirm_services_stopped(["DiagTrack"])
        data2 = session_journal.read_journal()
        self.assertIn("DiagTrack", data2["services_stopped"])
        self.assertNotIn("DiagTrack", data2["pending_services"])
        self.assertIn("WSearch", data2["pending_services"])

    def test_crc32_corruption_triggers_bak_recovery(self):
        """Verify that corrupted primary journal recovers seamlessly from valid .bak file."""
        session_journal.write_journal({
            "schema_version": 2,
            "dirty": True,
            "services_stopped": ["SysMain"],
            "pending_services": [],
            "service_metadata": {},
            "pending_gpu_lock": False,
            "gpu_floor_locked": False,
            "deprioritized_processes": [],
            "timer_locked": False,
        })
        # Write another update so .bak is created
        session_journal.write_journal({
            "schema_version": 2,
            "dirty": True,
            "services_stopped": ["SysMain", "WSearch"],
            "pending_services": [],
            "service_metadata": {},
            "pending_gpu_lock": False,
            "gpu_floor_locked": False,
            "deprioritized_processes": [],
            "timer_locked": False,
        })

        self.assertTrue(os.path.exists(self.journal_path + ".bak"))

        # Corrupt primary journal file
        with open(self.journal_path, "w", encoding="utf-8") as f:
            f.write("CORRUPTED_JSON_NOT_VALID")

        # Reading must fall back to .bak
        data = session_journal.read_journal()
        self.assertTrue(data["dirty"])
        self.assertIn("SysMain", data["services_stopped"])

    def test_total_corruption_enters_unknown_dirty_mode(self):
        """Verify that total corruption of both primary and .bak enters UNKNOWN_DIRTY fail-safe state."""
        # Write corrupted content to both
        with open(self.journal_path, "w", encoding="utf-8") as f:
            f.write("{invalid_json: null")
        with open(self.journal_path + ".bak", "w", encoding="utf-8") as f:
            f.write("{invalid_json_bak: null")

        data = session_journal.read_journal()
        self.assertTrue(data["dirty"])
        self.assertEqual(data.get("status"), "UNKNOWN_DIRTY")


if __name__ == "__main__":
    unittest.main()
