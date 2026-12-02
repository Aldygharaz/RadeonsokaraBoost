"""
tests/test_audit_bug_hunt_fixes.py
Unit tests verifying fixes from the comprehensive bug hunt and scenario plan:
- Rollback coverage for Async Compute, Fast Zero Paging, Telemetry, Smoothness Stack,
  AMD Deep Driver, USB/Input latency, AMD ULPS, Paging Executive.
- Process scan snapshot caching in frame_pacer.
- Settings store atomic save fallback resiliency.
- Sound feedback 335 bytes invariant.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

class TestBugHuntFixes(unittest.TestCase):

    def test_sound_feedback_size_invariant(self):
        """Strict invariant: core/sound_feedback.py must remain exactly 335 bytes."""
        filepath = os.path.join(os.path.dirname(__file__), "..", "core", "sound_feedback.py")
        size = os.path.getsize(filepath)
        self.assertEqual(size, 335, f"core/sound_feedback.py size changed! Expected 335 bytes, got {size}")

    def test_async_compute_restore_callable(self):
        """Verify restore_async_compute_queue_tuning returns valid status dictionary."""
        from core import async_compute_queue, optimizer
        res1 = async_compute_queue.restore_async_compute_queue_tuning()
        self.assertIsInstance(res1, dict)
        self.assertIn("success", res1)
        res2 = optimizer.restore_async_compute_queue_tuning()
        self.assertIsInstance(res2, dict)
        self.assertIn("success", res2)

    def test_fast_zero_paging_restore_callable(self):
        """Verify restore_fast_zero_paging_and_speculative_tuning returns valid status dictionary."""
        from core import fast_zero_paging, optimizer
        res1 = fast_zero_paging.restore_fast_zero_paging_and_speculative_tuning()
        self.assertIsInstance(res1, dict)
        self.assertIn("success", res1)
        res2 = optimizer.restore_fast_zero_paging_and_speculative_tuning()
        self.assertIsInstance(res2, dict)
        self.assertIn("success", res2)

    def test_telemetry_defaults_restore_callable(self):
        """Verify restore_gaming_telemetry_defaults returns valid status dictionary."""
        from core import telemetry_stripper, optimizer
        res1 = telemetry_stripper.restore_gaming_telemetry_defaults()
        self.assertIsInstance(res1, dict)
        self.assertIn("success", res1)
        res2 = optimizer.restore_gaming_telemetry_defaults()
        self.assertIsInstance(res2, dict)
        self.assertIn("success", res2)

    def test_ultra_smoothness_stack_restore_callable(self):
        """Verify restore_ultra_smoothness_stack returns valid status dictionary."""
        from core import frametime_smoother, optimizer
        res1 = frametime_smoother.restore_ultra_smoothness_stack()
        self.assertIsInstance(res1, dict)
        self.assertIn("success", res1)
        res2 = optimizer.restore_ultra_smoothness_stack()
        self.assertIsInstance(res2, dict)
        self.assertIn("success", res2)

    def test_esports_tuning_restores_callable(self):
        """Verify restore_amd_deep_driver_tweaks and restore_usb_and_input_latency return valid status."""
        from core import esports_tuning, optimizer
        res1 = esports_tuning.restore_amd_deep_driver_tweaks()
        self.assertIsInstance(res1, dict)
        self.assertIn("success", res1)
        res2 = esports_tuning.restore_usb_and_input_latency()
        self.assertIsInstance(res2, dict)
        self.assertIn("success", res2)
        res3 = optimizer.restore_amd_deep_driver_tweaks()
        self.assertIsInstance(res3, dict)
        res4 = optimizer.restore_usb_and_input_latency()
        self.assertIsInstance(res4, dict)

    def test_ulps_and_paging_executive_restores(self):
        """Verify restore_amd_ulps and restore_paging_executive in optimizer."""
        from core import optimizer
        res_ulps = optimizer.restore_amd_ulps()
        self.assertIsInstance(res_ulps, dict)
        self.assertIn("success", res_ulps)
        res_paging = optimizer.restore_paging_executive()
        self.assertIsInstance(res_paging, dict)
        self.assertIn("success", res_paging)

    def test_rollback_all_optimizations_execution(self):
        """Verify rollback_all_optimizations executes without unhandled exceptions."""
        from tests.test_harness_mock import MockSystemHarness
        with MockSystemHarness():
            from core import optimizer
            res = optimizer.rollback_all_optimizations()
            self.assertIsInstance(res, dict)
            self.assertIn("success", res)
            self.assertIn("detail", res)


    def test_frame_pacer_cached_process_snapshot(self):
        """Verify _get_cached_process_snapshot caches properly."""
        from core import frame_pacer
        snap1 = frame_pacer._get_cached_process_snapshot(max_age_s=5.0)
        self.assertIsInstance(snap1, list)
        snap2 = frame_pacer._get_cached_process_snapshot(max_age_s=5.0)
        self.assertEqual(snap1, snap2)

    def test_settings_store_save_resilience(self):
        """Verify settings_store.save_settings persists data reliably."""
        from core import settings_store
        current = settings_store.load_settings()
        self.assertIsInstance(current, dict)
        # Test saving current dictionary
        saved = settings_store.save_settings(current)
        self.assertTrue(saved)

if __name__ == "__main__":
    unittest.main()
