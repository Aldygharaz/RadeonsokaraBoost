"""
tests/test_journal_pid_recycle.py
Unit tests verifying session journal PID recycling protection:
- Ensures processes are NOT reprioritized if system rebooted since crash (boot_id mismatch)
- Ensures processes are only reprioritized if process create_time matches recorded timestamp
- Ensures original priority (orig_nice) is restored rather than assuming NORMAL
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import psutil

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import session_journal


class TestJournalPidRecycle(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="pid_recycle_test_")
        self.journal_path = os.path.join(self.test_dir, "session_journal.json")
        self.patcher = patch.object(session_journal, "get_journal_path", return_value=self.journal_path)
        self.patcher.start()
        session_journal.clear_journal()

    def tearDown(self):
        self.patcher.stop()

    def test_reconcile_skips_pids_after_system_reboot(self):
        """Verify that reconcile_startup_recovery ignores recorded PIDs if boot_id indicates a reboot occurred."""
        old_boot_time = 1000000.0
        current_boot_time = 2000000.0

        session_journal.write_journal({
            "schema_version": 2,
            "dirty": True,
            "boot_id": old_boot_time,
            "services_stopped": [],
            "pending_services": [],
            "service_metadata": {},
            "pending_gpu_lock": False,
            "gpu_floor_locked": False,
            "deprioritized_processes": [
                {"pid": 9999, "create_time": 1000500.0, "name": "victim.exe", "orig_nice": psutil.HIGH_PRIORITY_CLASS, "orig_io_prio": 2}
            ],
            "timer_locked": False,
        })

        with patch.object(session_journal, "_get_current_boot_id", return_value=current_boot_time), \
             patch("psutil.pid_exists") as mock_exists:
            mock_exists.return_value = True
            report = session_journal.reconcile_startup_recovery()
            # Must NOT touch PID 9999 because system rebooted (PID recycling danger)
            self.assertEqual(report["pids_reprioritized"], [])

    def test_reconcile_verifies_create_time_and_restores_orig_nice(self):
        """Verify that reconcile verifies create_time and restores original priority class."""
        current_boot = session_journal._get_current_boot_id()
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 123456.0
        mock_proc.name.return_value = "obs64.exe"

        session_journal.write_journal({
            "schema_version": 2,
            "dirty": True,
            "boot_id": current_boot,
            "services_stopped": [],
            "pending_services": [],
            "service_metadata": {},
            "pending_gpu_lock": False,
            "gpu_floor_locked": False,
            "deprioritized_processes": [
                {"pid": 8888, "create_time": 123456.0, "name": "obs64.exe", "orig_nice": psutil.ABOVE_NORMAL_PRIORITY_CLASS, "orig_io_prio": 2}
            ],
            "timer_locked": False,
        })

        with patch.object(session_journal, "_get_current_boot_id", return_value=current_boot), \
             patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc):
            report = session_journal.reconcile_startup_recovery()
            self.assertIn(8888, report["pids_reprioritized"])
            mock_proc.nice.assert_called_with(psutil.ABOVE_NORMAL_PRIORITY_CLASS)


if __name__ == "__main__":
    unittest.main()
