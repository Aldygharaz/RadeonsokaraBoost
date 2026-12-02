"""
tests/test_affinity_drift_monitor.py
Unit tests for CPU affinity drift detection and auto-correction.
"""
import os
import sys
import unittest
import psutil

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import affinity_arbiter


class TestAffinityDriftMonitor(unittest.TestCase):

    def setUp(self):
        self.pid = os.getpid()
        self.proc = psutil.Process(self.pid)
        self.original_aff = self.proc.cpu_affinity()

    def tearDown(self):
        affinity_arbiter.release_affinity(self.pid)
        try:
            self.proc.cpu_affinity(self.original_aff)
        except Exception:
            pass

    def test_drift_detection_and_correction(self):
        if len(self.original_aff) >= 2:
            target = [0, 1]
        else:
            target = [0]
        req = affinity_arbiter.request_affinity(self.pid, target, requester="daemon", force=True)
        self.assertTrue(req)

        if len(self.original_aff) >= 4:
            drifted = [0, 1, 2, 3]
        else:
            drifted = self.original_aff
        self.proc.cpu_affinity(drifted)
        self.assertEqual(set(self.proc.cpu_affinity()), set(drifted))

        corrections = affinity_arbiter.check_and_correct_affinity_drift()
        curr_aff = set(self.proc.cpu_affinity())
        self.assertEqual(curr_aff, set(target))

    def test_clear_stale_pids(self):
        fake_pid = 99999999
        while psutil.pid_exists(fake_pid):
            fake_pid -= 1
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE[fake_pid] = {
                'cpus': [0, 1],
                'requester': 'daemon',
                'priority': 70,
                'create_time': 0.0,
            }
        affinity_arbiter.clear_stale_pids()
        with affinity_arbiter._ARBITER_LOCK:
            self.assertNotIn(fake_pid, affinity_arbiter._ACTIVE_AFFINITY_STATE)


if __name__ == "__main__":
    unittest.main()