"""
tests/test_flight_recorder_paths.py
Unit tests verifying flight_recorder absolute paths, asynchronous non-blocking dump,
and archive-based retention policy.
"""
import os
import sys
import time
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import flight_recorder


class TestFlightRecorderPaths(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="flight_paths_test_")
        self.patcher = patch.object(flight_recorder, "get_logs_dir", return_value=self.test_dir)
        self.patcher.start()
        flight_recorder.clear()

    def tearDown(self):
        self.patcher.stop()

    def test_anomaly_dump_writes_to_logs_dir_and_returns_rapidly(self):
        """Verify trigger_anomaly_dump writes to absolute logs directory and returns asynchronously."""
        flight_recorder.record_event("TEST", "EVENT_1", "Test message 1")
        t0 = time.perf_counter()
        dump_path = flight_recorder.trigger_anomaly_dump("Unit Test Trigger", min_interval_s=0.0, async_exec=True)
        elapsed = time.perf_counter() - t0

        self.assertIsNotNone(dump_path)
        # Non-blocking async execution must return under 50ms
        self.assertLess(elapsed, 0.050)
        self.assertTrue(dump_path.startswith(self.test_dir))

        # Wait briefly for worker thread to complete writing
        time.sleep(0.1)
        self.assertTrue(os.path.exists(dump_path))

    def test_retention_archives_older_dumps_without_deletion(self):
        """Verify that when dumps exceed max_dumps (20), older files are moved to archive/ subfolder."""
        # Create 22 dummy flight anomaly dumps
        for i in range(23):
            fp = os.path.join(self.test_dir, f"flight_anomaly_test_{i:02d}.json")
            with open(fp, "w") as f:
                f.write("{}")
            # stagger mtime
            os.utime(fp, (time.time() + i, time.time() + i))

        flight_recorder._enforce_dump_retention(self.test_dir, max_dumps=20)

        # Count active dumps in logs_dir
        active_dumps = [f for f in os.listdir(self.test_dir) if f.startswith("flight_") and f.endswith(".json")]
        self.assertLessEqual(len(active_dumps), 20)

        archive_dir = os.path.join(self.test_dir, "archive")
        self.assertTrue(os.path.exists(archive_dir))
        archived_dumps = os.listdir(archive_dir)
        self.assertGreater(len(archived_dumps), 0)


if __name__ == "__main__":
    unittest.main()
