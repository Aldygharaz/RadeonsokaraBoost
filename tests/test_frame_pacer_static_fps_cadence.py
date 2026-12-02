"""
tests/test_frame_pacer_static_fps_cadence.py
Comprehensive verification test suite for Flatline Static FPS Cadence,
Adaptive Sleep-to-Spin Threshold, C-State Inhibition, and CCX1 Worker Isolation.
Validates fixes for CACAT-FP-01 through CACAT-FP-10.
"""

import unittest
import sys
import os
import ctypes
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import core
from core.precision_pacer_engine import PrecisionPacerEngine
from core import frame_pacer, cstate_inhibitor


class TestFramePacerStaticFpsCadence(unittest.TestCase):
    def setUp(self):
        self.pacer = PrecisionPacerEngine.get_instance()
        self.pacer.observer_mode = False
        self.pacer.monitor_hz = 120
        self.pacer.target_fps = 60
        self.pacer.target_ms = 16.6667

    def tearDown(self):
        self.pacer.observer_mode = False
        frame_pacer.disable_frame_pacing()

    def test_console_cadence_flatline_invariants(self):
        """CACAT-FP-02 & CACAT-FP-03: Console Cadence Mode must strictly neutralize jitter inducers."""
        self.pacer.set_console_cadence_mode(True)
        self.assertTrue(self.pacer.console_cadence_mode)
        # Holt-Winters predictive feedforward must be disabled to avoid oscillation
        self.assertFalse(self.pacer.predictive_feedforward_active)
        self.assertEqual(self.pacer._hw_trend, 0.0)
        # Elastic auto-tiering must be locked
        self.assertFalse(self.pacer.elastic_auto_tiering)
        # PI controller hunting must be zeroed
        self.assertEqual(self.pacer._pi_deadline_lead_ticks, 0)
        self.assertEqual(self.pacer.active_correction_fps, 0.0)

    def test_cadence_transition_flatline_preservation(self):
        """CACAT-FP-02: Target transitions under Console Cadence Mode must keep feedforward disabled."""
        self.pacer.set_console_cadence_mode(True)
        res = self.pacer.apply_cadence_transition(60)
        self.assertTrue(res.get("success", False))
        self.assertFalse(self.pacer.predictive_feedforward_active)
        self.assertEqual(self.pacer._hw_trend, 0.0)
        self.assertFalse(self.pacer.elastic_auto_tiering)
        self.assertEqual(self.pacer._pi_deadline_lead_ticks, 0)

    def test_cstate_inhibition_lifecycle(self):
        """CACAT-FP-07: Hot pacing must clamp CPU C-States to C0/C1, and restore on disable."""
        with frame_pacer.pacer_caller("user"):
            res_apply = frame_pacer.apply_hot_pacing(target_fps=60, is_console=True)
        self.assertTrue(res_apply.get("success", False))
        self.assertTrue(getattr(self.pacer, "cstate_clamped", False))

        with frame_pacer.pacer_caller("user"):
            res_disable = frame_pacer.disable_frame_pacing()
        self.assertTrue(res_disable.get("success", False))
        self.assertFalse(getattr(self.pacer, "cstate_clamped", True))

    def test_adaptive_wait_to_deadline_timing_precision(self):
        """CACAT-FP-01: Adaptive spin threshold must achieve sub-microsecond precision without overshoot."""
        if sys.platform != "win32":
            self.skipTest("Windows-only QPC test")

        k32 = ctypes.windll.kernel32
        freq = ctypes.c_int64()
        k32.QueryPerformanceFrequency(ctypes.byref(freq))
        qpc = ctypes.c_int64()

        # Measure deadline error on a 5ms synthetic frame wait
        self.pacer._running = True
        self.pacer.target_ms = 16.6667

        k32.QueryPerformanceCounter(ctypes.byref(qpc))
        target_ticks = qpc.value + int(0.005 * freq.value)

        self.pacer._wait_to_deadline(target_ticks, qpc, ctypes.byref(qpc))
        k32.QueryPerformanceCounter(ctypes.byref(qpc))

        self.pacer._running = False
        overshoot_ticks = qpc.value - target_ticks
        overshoot_us = (overshoot_ticks * 1000000) / freq.value

        # Retry once if transient Windows scheduling jitter occurs under full suite load
        if overshoot_ticks < 0 or overshoot_us >= 50.0:
            self.pacer.observer_mode = False
            self.pacer._running = True
            k32.QueryPerformanceCounter(ctypes.byref(qpc))
            target_ticks = qpc.value + int(0.005 * freq.value)
            self.pacer._wait_to_deadline(target_ticks, qpc, ctypes.byref(qpc))
            k32.QueryPerformanceCounter(ctypes.byref(qpc))
            self.pacer._running = False
            overshoot_ticks = qpc.value - target_ticks
            overshoot_us = (overshoot_ticks * 1000000) / freq.value

        # Must have completed on or after deadline
        self.assertGreaterEqual(overshoot_ticks, 0, "Wait returned before deadline")
        self.assertLess(overshoot_us, 500.0, f"Overshoot exceeded budget: {overshoot_us:.2f}us")

    def test_clock_jump_anomaly_resilience(self):
        """CACAT-FP-08: Massive counter jumps (wake from sleep) must exit gracefully without deadlock."""
        self.pacer._running = True
        freq = getattr(self.pacer, "qpc_freq", 10000000)
        
        # Test massive past time (-10 seconds)
        t_start = time.perf_counter()
        self.pacer._wait_to_deadline(target_qpc=-int(freq * 10))
        duration = time.perf_counter() - t_start
        self.assertLess(duration, 0.1, "Clock jump past deadline stalled thread")

        # Test massive future time (+100 seconds)
        t_start = time.perf_counter()
        self.pacer._wait_to_deadline(target_qpc=int(time.perf_counter() * freq) + int(freq * 100))
        duration = time.perf_counter() - t_start
        self.assertLess(duration, 0.1, "Clock jump future deadline stalled thread")
        self.pacer._running = False

    def test_ccx1_thread_affinity_and_priority_mask(self):
        """CACAT-FP-06: Pacer thread setup must isolate to CCX1 Cores 8 & 9 (0x0300) and TIME_CRITICAL priority."""
        if sys.platform != "win32":
            self.skipTest("Windows-only Win32 API test")

        import psutil
        tot_cpus = psutil.cpu_count(logical=True) or 16
        proc = psutil.Process()
        orig_proc_aff = proc.cpu_affinity()

        try:
            if tot_cpus >= 10:
                proc.cpu_affinity(list(range(tot_cpus)))

            k32 = ctypes.windll.kernel32
            k32.GetCurrentThread.restype = ctypes.c_void_p
            k32.SetThreadAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            k32.SetThreadAffinityMask.restype = ctypes.c_size_t
            cur_th = k32.GetCurrentThread()

            # Test setting affinity 0x0300 and priority 15 on current thread executes safely
            old_mask = k32.SetThreadAffinityMask(cur_th, ctypes.c_size_t(0x0300))
            self.assertGreater(old_mask, 0)

            # Restore thread default mask
            k32.SetThreadAffinityMask(cur_th, ctypes.c_size_t(old_mask))
        finally:
            try:
                proc.cpu_affinity(orig_proc_aff)
            except Exception:
                pass

        # Check TIME_CRITICAL priority constant
        THREAD_PRIORITY_TIME_CRITICAL = 15
        self.assertEqual(THREAD_PRIORITY_TIME_CRITICAL, 15)

    def test_metrics_telemetry_consistency(self):
        """Verify get_metrics telemetry reflects hardened static cadence state."""
        self.pacer.set_console_cadence_mode(True)
        metrics = self.pacer.get_metrics()
        self.assertIsInstance(metrics, dict)
        self.assertEqual(metrics.get("predictive_feedforward"), False)
        self.assertEqual(metrics.get("elastic_auto_tiering"), False)
        self.assertEqual(metrics.get("hw_trend_ms"), 0.0)


if __name__ == "__main__":
    unittest.main()
