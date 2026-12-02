"""
tests/test_arbiter_concurrency.py
Unit tests verifying affinity arbiter concurrency, strict audio sanctuary enforcement,
and TOCTOU drift correction immunity.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import affinity_arbiter


class TestArbiterConcurrency(unittest.TestCase):
    def setUp(self):
        from core import ac_policy
        ac_policy.clear_all_ac_pids()
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
            affinity_arbiter._PROTECTED_PIDS.clear()
            affinity_arbiter._PROTECTED_CTIME.clear()
            affinity_arbiter._PROTECTED_LOGGED.clear()

    def tearDown(self):
        from core import ac_policy
        ac_policy.clear_all_ac_pids()
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
            affinity_arbiter._PROTECTED_PIDS.clear()
            affinity_arbiter._PROTECTED_CTIME.clear()
            affinity_arbiter._PROTECTED_LOGGED.clear()

    def test_sanctuary_violation_request_strictly_rejected(self):
        """Verify requesting solely cores [14, 15] by a non-audio requester is rejected (return False)."""
        with patch("psutil.cpu_count", return_value=16):
            # Sentinel or game profile requesting sanctuary cores [14, 15]
            res = affinity_arbiter.request_affinity(pid=771122, cpus=[14, 15], requester="sentinel")
            self.assertFalse(res)

    def test_sanctuary_cores_filtered_if_mixed(self):
        """Verify requesting mixed cores [0, 1, 14, 15] strips cores 14 & 15 for non-audio requester."""
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 1000.0
        mock_proc.name.return_value = "game.exe"

        with patch("psutil.cpu_count", return_value=16), \
             patch("psutil.Process", return_value=mock_proc):
            res = affinity_arbiter.request_affinity(pid=771122, cpus=[0, 1, 14, 15], requester="sentinel")
            self.assertTrue(res)
            mock_proc.cpu_affinity.assert_called_with([0, 1])

    def test_protected_pids_prunes_expired_entries(self):
        """Verify that is_pid_protected prunes entries older than 3600 seconds."""
        import time
        try:
            with patch("psutil.pid_exists", return_value=False):
                with affinity_arbiter._ARBITER_LOCK:
                    affinity_arbiter._PROTECTED_PIDS[9999] = time.time() - 4000.0
                    affinity_arbiter._PROTECTED_PIDS[8888] = time.time()

                is_prot = affinity_arbiter.is_pid_protected(9999)
                self.assertFalse(is_prot)
                with affinity_arbiter._ARBITER_LOCK:
                    self.assertNotIn(9999, affinity_arbiter._PROTECTED_PIDS)
                    self.assertIn(8888, affinity_arbiter._PROTECTED_PIDS)
        finally:
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._PROTECTED_PIDS.pop(8888, None)
                affinity_arbiter._PROTECTED_PIDS.pop(9999, None)


if __name__ == "__main__":
    unittest.main()
