"""
tests/test_gpu_dpm_monitor.py
Unit tests for GPU DPM Clock Floor and Power-State Watchdog.
"""
import os
import sys
import unittest
import time

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import gpu_clock_governor


class TestGpuDpmMonitor(unittest.TestCase):

    def setUp(self):
        gpu_clock_governor.stop_dpm_stability_monitor()

    def tearDown(self):
        gpu_clock_governor.stop_dpm_stability_monitor()

    def test_dpm_monitor_lifecycle(self):
        self.assertFalse(gpu_clock_governor._DPM_MONITOR_RUNNING)
        gpu_clock_governor.start_dpm_stability_monitor(interval_s=60.0)
        self.assertTrue(gpu_clock_governor._DPM_MONITOR_RUNNING)
        self.assertIsNotNone(gpu_clock_governor._DPM_MONITOR_THREAD)
        self.assertTrue(gpu_clock_governor._DPM_MONITOR_THREAD.is_alive())

        gpu_clock_governor.stop_dpm_stability_monitor()
        self.assertFalse(gpu_clock_governor._DPM_MONITOR_RUNNING)

    def test_trigger_dpm_keepalive_safe_execution(self):
        # Triggering keepalive should not raise unhandled exceptions
        try:
            gpu_clock_governor._trigger_dpm_keepalive()
        except Exception as e:
            self.fail(f"_trigger_dpm_keepalive raised unexpected exception: {e}")


if __name__ == "__main__":
    unittest.main()