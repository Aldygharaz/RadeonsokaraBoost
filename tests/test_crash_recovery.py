"""
tests/test_crash_recovery.py
Unit tests verifying session journal crash resilience and startup reconcile.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

class TestCrashRecovery(unittest.TestCase):
    def setUp(self):
        self._env_patcher = patch.dict(os.environ, {"SOKARA_TEST_DURABLE_IO": "1"})
        self._env_patcher.start()
        self.addCleanup(self._env_patcher.stop)
        from core import session_journal
        session_journal.clear_journal()

    def tearDown(self):
        from core import session_journal
        session_journal.clear_journal()

    def test_journal_record_services_stopped_and_resumed(self):
        """Verify recording stopped services sets dirty flag and resuming clears it."""
        from core import session_journal
        self.assertFalse(session_journal.read_journal()["dirty"])

        # Stop services
        session_journal.record_services_stopped(["DiagTrack", "SysMain"])
        j1 = session_journal.read_journal()
        self.assertTrue(j1["dirty"])
        self.assertIn("DiagTrack", j1["services_stopped"])
        self.assertIn("SysMain", j1["services_stopped"])

        # Resume one
        session_journal.record_services_resumed(["DiagTrack"])
        j2 = session_journal.read_journal()
        self.assertTrue(j2["dirty"])
        self.assertEqual(j2["services_stopped"], ["SysMain"])

        # Resume remaining
        session_journal.record_services_resumed(["SysMain"])
        j3 = session_journal.read_journal()
        self.assertFalse(j3["dirty"])
        self.assertEqual(j3["services_stopped"], [])

    def test_startup_reconcile_with_dirty_journal(self):
        """Verify reconcile_startup_recovery restores stopped services and GPU floor."""
        from core import session_journal, settings_store

        # Simulate a dirty crash journal
        session_journal.record_services_stopped(["WSearch", "DiagTrack"])
        session_journal.record_gpu_floor_locked(True)
        settings_store.set_setting("gpu_floor_locked", True)
        settings_store.set_setting("timer_resolution_locked", True)

        with patch("core.safe_exec.run_silent") as mock_exec, \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor") as mock_gpu_restore:

            mock_res = MagicMock()
            mock_res.returncode = 0
            mock_res.stdout = "SUCCESS"
            mock_exec.return_value = mock_res

            report = session_journal.reconcile_startup_recovery()

            self.assertTrue(report["needed_recovery"])
            self.assertIn("WSearch", report["services_resumed"])
            self.assertIn("DiagTrack", report["services_resumed"])
            self.assertTrue(report["gpu_floor_restored"])
            self.assertIn("gpu_floor_locked", report["stale_flags_reset"])
            self.assertIn("timer_resolution_locked", report["stale_flags_reset"])

            mock_gpu_restore.assert_called_once_with(source="recovery")

            # Check journal is clean afterwards
            j_clean = session_journal.read_journal()
            self.assertFalse(j_clean["dirty"])
            self.assertEqual(j_clean["services_stopped"], [])
            self.assertFalse(j_clean["gpu_floor_locked"])

            # Check settings store flags reset
            self.assertFalse(settings_store.get_setting("gpu_floor_locked"))
            self.assertFalse(settings_store.get_setting("timer_resolution_locked"))

    def test_anti_stutter_pause_and_resume_integrates_with_journal(self):
        """Verify anti_stutter pauses and resumes properly update session_journal."""
        from core import anti_stutter, session_journal

        with patch("core.safe_exec.run_silent") as mock_exec:
            mock_res = MagicMock()
            mock_res.returncode = 0
            mock_res.stdout = "STATE              : 4  RUNNING\nSUCCESS"
            mock_exec.return_value = mock_res

            res_pause = anti_stutter.pause_background_services()
            self.assertTrue(res_pause["success"])
            j = session_journal.read_journal()
            self.assertTrue(j["dirty"])
            self.assertTrue(len(j["services_stopped"]) > 0)

            res_resume = anti_stutter.resume_background_services()
            self.assertTrue(res_resume["success"])
            j_after = session_journal.read_journal()
            self.assertFalse(j_after["dirty"])
            self.assertEqual(j_after["services_stopped"], [])


if __name__ == "__main__":
    unittest.main()
