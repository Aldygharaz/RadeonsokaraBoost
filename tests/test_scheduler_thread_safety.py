"""
tests/test_scheduler_thread_safety.py
Unit tests verifying ProActiveSchedulerWorker thread-safety under concurrent apply/restore.
"""
import os
import sys
import threading
import unittest
from unittest.mock import patch, MagicMock
import psutil

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.dynamic_scheduler import ProActiveSchedulerWorker


class TestSchedulerThreadSafety(unittest.TestCase):
    def test_concurrent_apply_and_restore_no_exceptions(self):
        """Verify that concurrent mutations to deprioritized processes do not raise RuntimeError."""
        worker = ProActiveSchedulerWorker()
        worker.active_game_name = "testgame.exe"

        errors = []

        def spam_apply():
            for i in range(100):
                try:
                    with worker._lock:
                        worker._deprioritized_pids[1000 + i] = {
                            "pid": 1000 + i,
                            "create_time": 100.0,
                            "name": f"proc_{i}.exe",
                            "orig_nice": psutil.NORMAL_PRIORITY_CLASS,
                            "orig_io_prio": 2,
                        }
                except Exception as e:
                    errors.append(e)

        def spam_restore():
            for _ in range(50):
                try:
                    with patch("psutil.Process"):
                        worker._restore_background_priorities()
                except Exception as e:
                    errors.append(e)

        t1 = threading.Thread(target=spam_apply)
        t2 = threading.Thread(target=spam_restore)

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(len(errors), 0)


if __name__ == "__main__":
    unittest.main()
