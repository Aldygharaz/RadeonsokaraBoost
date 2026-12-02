"""
tests/test_streamer_livestream_gaming_harmony.py
Unit tests for Streamer Livestream and Gaming CCX Harmony, Audio Sanctuary, and Affinity Arbiter.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock
import psutil

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)

from core import streamer_optimizer, affinity_arbiter, frame_pacer


class TestStreamerLivestreamGamingHarmony(unittest.TestCase):

    def setUp(self):
        affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    def tearDown(self):
        affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    def test_optimize_and_restore_streamer_dual_ccx_split(self):
        with patch.object(psutil.Process, "nice"), patch.object(psutil.Process, "cpu_affinity"):
            res_opt = streamer_optimizer.optimize_streamer_dual_ccx_split()
            self.assertIsInstance(res_opt, dict)
            self.assertTrue(res_opt.get("success", False))

            res_rest = streamer_optimizer.restore_streamer_dual_ccx_split()
            self.assertIsInstance(res_rest, dict)
            self.assertTrue(res_rest.get("success", False))

    def test_frame_pacer_pin_target_to_ccx(self):
        fake_pid = 77777
        with patch("core.streamer_optimizer.is_streaming_app_running", return_value=True):
            with patch("psutil.Process") as mock_proc_cls:
                mock_proc = MagicMock()
                mock_proc.name.return_value = "DeltaForce-Win64-Shipping.exe"
                mock_proc.create_time.return_value = 1000.0
                mock_proc.children.return_value = []
                mock_proc_cls.return_value = mock_proc

                res = frame_pacer.pin_target_to_ccx(fake_pid)
                self.assertTrue(res.get("success"))

            st = affinity_arbiter.get_affinity_status(fake_pid)
            self.assertIsNotNone(st)
            self.assertEqual(len(st["cpus"]), 12)
            self.assertEqual(st["cpus"], list(range(12)))
            self.assertNotIn(12, st["cpus"])
            self.assertNotIn(13, st["cpus"])
            self.assertNotIn(14, st["cpus"])
            self.assertNotIn(15, st["cpus"])

    def test_optimizer_force_affinity_overrides_high_priority_lock(self):
        """Verify optimizer.set_ryzen_affinity_and_priority with force=True breaks through high-priority lock."""
        from core import optimizer
        fake_pid = 88888

        # Lock with streamer_optimizer (priority 100)
        affinity_arbiter._ACTIVE_AFFINITY_STATE[fake_pid] = {
            "cpus": list(range(12)),
            "requester": "streamer_optimizer",
            "priority": 100,
            "create_time": 1000.0,
        }

        with patch("psutil.Process") as mock_proc_cls:
            mock_proc = MagicMock()
            mock_proc.name.return_value = "DeltaForce-Win64-Shipping.exe"
            mock_proc.create_time.return_value = 1000.0
            mock_proc_cls.return_value = mock_proc

            # Standard request (force=False) must be rejected
            res_rejected = affinity_arbiter.request_affinity(fake_pid, list(range(16)), requester="daemon", force=False)
            self.assertFalse(res_rejected)

            # Request with force=True must succeed
            res_forced = affinity_arbiter.request_affinity(fake_pid, list(range(16)), requester="daemon", force=True)
            self.assertTrue(res_forced)
            # On systems with >=8 cores, cores 14 & 15 are guarded by Audio Sanctuary
            allocated = affinity_arbiter.get_affinity_status(fake_pid)["cpus"]
            self.assertIn(len(allocated), (14, 16))

    def test_sentinel_universal_dead_pid_release(self):
        """Verify release_affinity with requester=None unconditionally evicts dead process lock."""
        fake_pid = 55555
        affinity_arbiter._ACTIVE_AFFINITY_STATE[fake_pid] = {
            "cpus": list(range(12)),
            "requester": "streamer_optimizer",
            "priority": 100,
        }

        # Release with sentinel requester must fail to evict if requester mismatch
        affinity_arbiter.release_affinity(fake_pid, requester="sentinel")
        self.assertIn(fake_pid, affinity_arbiter._ACTIVE_AFFINITY_STATE)

        # Release with requester=None must evict immediately
        affinity_arbiter.release_affinity(fake_pid, requester=None)
        self.assertNotIn(fake_pid, affinity_arbiter._ACTIVE_AFFINITY_STATE)


if __name__ == "__main__":
    unittest.main()
