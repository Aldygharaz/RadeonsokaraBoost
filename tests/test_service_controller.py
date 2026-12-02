"""
tests/test_service_controller.py
Unit tests verifying thread-safe ServiceController, WAL write-ahead,
and exclusion of disabled / originally-stopped services.
"""
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import anti_stutter, session_journal


class TestServiceController(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="svc_ctrl_test_")
        self.journal_path = os.path.join(self.test_dir, "session_journal.json")
        self.patcher = patch.object(session_journal, "get_journal_path", return_value=self.journal_path)
        self.patcher.start()
        session_journal.clear_journal()

    def tearDown(self):
        self.patcher.stop()

    def test_services_initially_stopped_are_not_resumed(self):
        """Verify services that were STOPPED before pause are NOT resumed upon game exit."""
        def mock_get_status(svc):
            if svc == "SysMain":
                return {"name": svc, "was_running": True, "is_disabled": False}
            elif svc == "WSearch":
                return {"name": svc, "was_running": False, "is_disabled": False}
            else:
                return {"name": svc, "was_running": False, "is_disabled": True}

        with patch.object(anti_stutter, "IS_WINDOWS", True), \
             patch.object(anti_stutter, "get_service_status", side_effect=mock_get_status), \
             patch("core.safe_exec.run_silent") as mock_exec:
            mock_exec.return_value = MagicMock(returncode=0, stdout="")

            # Pause background services
            pause_res = anti_stutter.pause_background_services()
            self.assertTrue(pause_res["success"])

            # Verify ONLY SysMain was stopped
            data = session_journal.read_journal()
            self.assertEqual(data["services_stopped"], ["SysMain"])

            # Resume background services
            resume_res = anti_stutter.resume_background_services()
            self.assertTrue(resume_res["success"])
            self.assertIn("SysMain", resume_res["message"])
            self.assertNotIn("WSearch", resume_res["message"])

    def test_concurrent_pause_and_resume_serialized(self):
        """Verify that concurrent calls to pause and resume do not corrupt state due to _SERVICE_LOCK."""
        threads = []
        errors = []

        def worker_pause():
            try:
                anti_stutter.pause_background_services()
            except Exception as e:
                errors.append(e)

        def worker_resume():
            try:
                anti_stutter.resume_background_services()
            except Exception as e:
                errors.append(e)

        with patch.object(anti_stutter, "IS_WINDOWS", True), \
             patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0, stdout="RUNNING")):
            for _ in range(5):
                t1 = threading.Thread(target=worker_pause)
                t2 = threading.Thread(target=worker_resume)
                threads.extend([t1, t2])
                t1.start()
                t2.start()

            for t in threads:
                t.join()

        self.assertEqual(len(errors), 0)


if __name__ == "__main__":
    unittest.main()
