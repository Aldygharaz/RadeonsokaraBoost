"""
tests/test_rtss_lifecycle_journal.py
Automated test suite verifying Round 7 Findings R7-03 and R7-13:
1. WAL session journal tracking of RTSS limits and touched profiles.
2. Startup recovery reconciliation (restoring profiles and orphaned owned RTSS).
3. Graceful shutdown: WM_CLOSE via PostMessageW before terminate/kill.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import session_journal
from core import rtss_pacer_engine


class TestRTSSLifecycleJournal(unittest.TestCase):
    """Verifies RTSS lifecycle management, graceful shutdown, and WAL journal recovery."""

    def setUp(self):
        # Reset journal in test temp dir
        p = session_journal.get_journal_path()
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass
        session_journal.write_journal(dict(session_journal.DEFAULT_JOURNAL))

    def test_record_rtss_limit_lifecycle(self):
        """Verifies real atomic disk I/O recording active limit and released limit in session journal (R8-06, R8-15)."""
        # 1. Update RTSS to active limit
        res1 = session_journal.update_rtss(
            lambda m: m.update({
                "limit_active": True,
                "launched_pid": 1234,
                "launched_create_time": 5678.0,
                "touched_profiles": ["cs2.exe.cfg", "Global"],
            }),
            intent="launch"
        )
        self.assertTrue(res1)

        # 2. Read back from real disk file
        saved = session_journal.read_journal()
        self.assertTrue(saved["rtss"]["limit_active"])
        self.assertEqual(saved["rtss"]["launched_pid"], 1234)
        self.assertEqual(saved["rtss"]["launched_create_time"], 5678.0)
        self.assertIn("cs2.exe.cfg", saved["rtss"]["touched_profiles"])
        self.assertEqual(saved["rtss"]["intent"], "launch")

        # 3. Update RTSS to released
        res2 = session_journal.update_rtss(
            lambda m: m.update({"limit_active": False, "touched_profiles": []}),
            intent="released"
        )
        self.assertTrue(res2)

        # 4. Read back and verify released state on disk
        saved2 = session_journal.read_journal()
        self.assertFalse(saved2["rtss"]["limit_active"])
        self.assertEqual(saved2["rtss"]["intent"], "released")
        self.assertEqual(saved2["rtss"]["touched_profiles"], [])

    @patch("core.rtss_pacer_engine.restore_profile")
    @patch("core.rtss_pacer_engine.stop_rtss")
    def test_reconcile_startup_recovery_cleans_orphaned_rtss(
        self, mock_stop_rtss, mock_restore
    ):
        """Verifies real startup reconciliation restores profiles and stops orphaned RTSS (R8-06, R8-15)."""
        # Inject crash state directly into real journal on disk
        cur = session_journal.read_journal()
        cur["clean_shutdown"] = False
        cur["rtss"] = {
            "limit_active": True,
            "launched_pid": 9999,
            "launched_create_time": 12345.0,
            "touched_profiles": ["Global", "game.exe.cfg"],
            "intent": "patch:Global",
        }
        session_journal.write_journal(cur)

        res = session_journal.reconcile_startup_recovery()

        self.assertTrue(res.get("recovered", False) or res.get("needed_recovery", False))
        # Profiles must be restored via restore_profile
        self.assertEqual(mock_restore.call_count, 2)
        # Orphaned owned RTSS must be stopped
        mock_stop_rtss.assert_called_once_with(expected_pid=9999, expected_create_time=12345.0)

    @patch("core.rtss_pacer_engine.ctypes")
    @patch("core.rtss_pacer_engine.psutil.pid_exists")
    @patch("core.rtss_pacer_engine.psutil.Process")
    def test_stop_rtss_graceful_wm_close(self, mock_process_cls, mock_pid_exists, mock_ctypes):
        # Initial check returns True, then subsequent loop & post checks return False (clean exit)
        mock_pid_exists.side_effect = [True, False, False]
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 1000.0
        mock_process_cls.return_value = mock_proc

        # Mock EnumWindows to find a window and PostMessage WM_CLOSE
        mock_user32 = MagicMock()
        mock_ctypes.windll.user32 = mock_user32

        # Simulate process exiting after WM_CLOSE
        mock_proc.wait.return_value = None

        stopped = rtss_pacer_engine.stop_rtss(expected_pid=5555, expected_create_time=1000.0)

        self.assertTrue(stopped)
        # Force kill should NOT be called since graceful close succeeded
        mock_proc.kill.assert_not_called()

    def test_journal_concurrent_thread_updates(self):
        """Verifies no lost updates or corrupted writes under 10 concurrent threads (R8-06)."""
        import threading
        errors = []

        def worker(thread_idx):
            try:
                for i in range(10):
                    ok = session_journal.update_rtss(
                        lambda m: m.setdefault("touched_profiles", []).append(f"p_{thread_idx}_{i}"),
                        intent=f"t_{thread_idx}_{i}"
                    )
                    if not ok:
                        errors.append(f"Thread {thread_idx} update {i} failed")
            except Exception as e:
                errors.append(f"Thread {thread_idx} exception: {e}")

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        self.assertEqual(errors, [])
        final_data = session_journal.read_journal()
        self.assertIsInstance(final_data, dict)
        self.assertIn("rtss", final_data)
        profiles = final_data["rtss"].get("touched_profiles", [])
        self.assertEqual(len(profiles), 100)

    @patch("core.rtss_pacer_engine.restore_profile")
    @patch("core.rtss_pacer_engine.stop_rtss")
    def test_journal_and_rtss_deadlock_free(self, mock_stop, mock_restore):
        """Verifies zero AB-BA deadlock between _JOURNAL_LOCK and _RTSS_LOCK under concurrent calls (R8-06)."""
        import threading
        deadlock_detected = False

        def worker_recovery():
            for _ in range(15):
                session_journal.reconcile_startup_recovery()

        def worker_pacing():
            for _ in range(15):
                rtss_pacer_engine.set_rtss_pacing(60, game_exe="test_deadlock.exe")

        t1 = threading.Thread(target=worker_recovery)
        t2 = threading.Thread(target=worker_pacing)
        t1.start()
        t2.start()

        t1.join(timeout=5.0)
        t2.join(timeout=5.0)

        if t1.is_alive() or t2.is_alive():
            deadlock_detected = True

        self.assertFalse(deadlock_detected, "Deadlock occurred between reconcile_startup_recovery and set_rtss_pacing!")


if __name__ == "__main__":
    unittest.main()
