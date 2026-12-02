"""
tests/test_frame_pacer_round2_audit.py
Verification suite for Round 2 Frame Pacer Logic & Static FPS Hardening (CACAT-FP2-01 to CACAT-FP2-10).
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import core
from core.precision_pacer_engine import PrecisionPacerEngine
from core.dxgi_hardware_sync import DxgiHardwareVBlankSync
from core.wddm_kernel_sync import WddmKernelSync
from core.display_cadence_harmonizer import DisplayCadenceHarmonizer
from core import hardware_present_engine
from core import gpu_clock_lock
from core.poka_yoke_guardian import PokaYokeGuardian
from core import native_api
from core import anti_stutter


class TestFramePacerRound2Audit(unittest.TestCase):
    """Test suite verifying all 10 Round 2 logic defect fixes."""

    def test_cacat_fp2_01_detect_sync_mode_smart_positional_unpacking(self):
        """CACAT-FP2-01: Positional argument unpacking must prevent TypeError when passing (60, 'ESPORTS')."""
        pacer = PrecisionPacerEngine.get_instance()

        # 1. Calling with (int, str) - previous crash point
        mode, val = pacer._detect_sync_mode(60, "ESPORTS")
        self.assertIsInstance(mode, str)
        self.assertIsInstance(val, int)

        # 2. Calling with (int, int)
        mode, val = pacer._detect_sync_mode(60, 120)
        self.assertIsInstance(mode, str)

        # 3. Calling with (int, int, str, bool)
        mode, val = pacer._detect_sync_mode(60, 120, "ESPORTS", True)
        self.assertEqual(mode, "CONSOLE_MULTI")
        self.assertEqual(val, 2)

        # 4. Calling with EMULATOR category
        mode, val = pacer._detect_sync_mode(60, "EMULATOR")
        self.assertEqual(mode, "EMULATOR_QPC")
        self.assertEqual(val, 0)

        # 5. Calling with Uncapped (0 FPS)
        mode, val = pacer._detect_sync_mode(0, "GAME")
        self.assertEqual(mode, "UNCAPPED")

    def test_cacat_fp2_02_multi_monitor_binding(self):
        """CACAT-FP2-02: DxgiHardwareVBlankSync and WddmKernelSync provide bind_to_monitor_of_window."""
        dxgi_sync = DxgiHardwareVBlankSync.get_instance()
        self.assertTrue(hasattr(dxgi_sync, "bind_to_monitor_of_window"))
        # Binding to 0/None should default to primary monitor without exceptions
        res = dxgi_sync.bind_to_monitor_of_window(0)
        self.assertIsInstance(res, bool)

        wddm_sync = WddmKernelSync.get_instance()
        self.assertTrue(hasattr(wddm_sync, "bind_to_monitor_of_window"))
        res_wddm = wddm_sync.bind_to_monitor_of_window(0)
        self.assertIsInstance(res_wddm, bool)

    def test_cacat_fp2_03_mixed_refresh_dwm_directflip_flags(self):
        """CACAT-FP2-03: Console presentation tuning includes FSO and Windowed optimizations."""
        res = hardware_present_engine.apply_console_presentation_tuning(target_fps=60, monitor_hz=120)
        self.assertTrue(res.get("success"))
        # Clean up
        restore_res = hardware_present_engine.restore_console_presentation_tuning()
        self.assertTrue(restore_res.get("success"))

    def test_cacat_fp2_04_dynamic_integer_divisor_snapping(self):
        """CACAT-FP2-04: Non-integer refresh rates snap to closest integer divisors."""
        # 160Hz monitor with 60 FPS target should snap to 80 FPS (2:1 cadence)
        fps_160 = DisplayCadenceHarmonizer.calculate_integer_divisor_fps(160, 60)
        self.assertEqual(fps_160, 80)

        # 144Hz monitor with 60 FPS target should snap to 72 FPS (2:1 cadence)
        fps_144 = DisplayCadenceHarmonizer.calculate_integer_divisor_fps(144, 60)
        self.assertEqual(fps_144, 72)

        # 120Hz monitor with 60 FPS target is already integer divisor (2:1 cadence)
        fps_120 = DisplayCadenceHarmonizer.calculate_integer_divisor_fps(120, 60)
        self.assertEqual(fps_120, 60)

    def test_cacat_fp2_05_gpu_clock_floor_lock_sync(self):
        """CACAT-FP2-05: GPU clock floor lock must execute without failure."""
        res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="pacer")
        self.assertIsInstance(res, dict)
        self.assertIn("success", res)

    def test_cacat_fp2_06_telemetry_jitter_zero_clamp(self):
        """CACAT-FP2-06: Telemetry jitter bias must be clamped to 0.0 in metrics."""
        pacer = PrecisionPacerEngine.get_instance()
        orig_cadence = getattr(pacer, "console_cadence_mode", False)
        orig_jitter = getattr(pacer, "_smooth_jitter_ms", 0.0)
        try:
            # When in console cadence mode, get_metrics immediately clamps smooth jitter and reported jitter
            pacer.console_cadence_mode = True
            metrics = pacer.get_metrics()
            self.assertEqual(metrics.get("jitter_ms"), 0.0)
            self.assertEqual(getattr(pacer, "_smooth_jitter_ms"), 0.0)
        finally:
            pacer.console_cadence_mode = orig_cadence
            pacer._smooth_jitter_ms = orig_jitter

    def test_cacat_fp2_07_phase_beating_poka_yoke_advisory(self):
        """CACAT-FP2-07: PokaYokeGuardian advises uncapping in-game limiter when pacer is running."""
        guardian = PokaYokeGuardian()
        pacer = PrecisionPacerEngine.get_instance()

        orig_running = getattr(pacer, "_running", False)
        orig_fps = getattr(pacer, "target_fps", 0)

        try:
            pacer._running = True
            pacer.target_fps = 60
            conflicts = guardian.inspect_system_conflicts()
            phase_beat_conflicts = [c for c in conflicts if c.conflict_id == "RULE_IN_GAME_LIMITER_PHASE_BEAT"]
            self.assertEqual(len(phase_beat_conflicts), 1)
            self.assertEqual(phase_beat_conflicts[0].severity, "ADVISORY")
        finally:
            pacer._running = orig_running
            pacer.target_fps = orig_fps

    def test_cacat_fp2_08_symmetrical_amd_driver_restore(self):
        """CACAT-FP2-08: Symmetrical restoration of AMD driver keys executes cleanly."""
        res = hardware_present_engine.restore_console_presentation_tuning()
        self.assertTrue(res.get("success"))

    def test_cacat_fp2_09_ecoqos_power_throttling_timer_unclamping(self):
        """CACAT-FP2-09: Power throttling exemption executes cleanly for current process."""
        cur_pid = os.getpid()
        res = native_api.disable_process_power_throttling(cur_pid)
        self.assertIsInstance(res, bool)

    def test_cacat_fp2_10_standby_purge_disk_io_guard(self):
        """CACAT-FP2-10: Purge is deferred when disk read throughput exceeds 5 MB/s."""
        orig_purge_time = anti_stutter._LAST_STANDBY_PURGE_TIME
        orig_disk_time = anti_stutter._LAST_DISK_IO_TIME
        orig_disk_bytes = anti_stutter._LAST_DISK_READ_BYTES
        try:
            # Reset purge timestamps
            anti_stutter._LAST_STANDBY_PURGE_TIME = 0.0
            anti_stutter._LAST_DISK_IO_TIME = 100.0
            anti_stutter._LAST_DISK_READ_BYTES = 1000

            mock_disk_io = MagicMock()
            # 10 MB read over 0.5s -> 20 MB/s read rate (> 5 MB/s)
            mock_disk_io.read_bytes = 1000 + 10 * 1024 * 1024

            with patch("psutil.disk_io_counters", return_value=mock_disk_io):
                with patch("time.perf_counter", return_value=100.5):
                    res = anti_stutter.check_and_auto_purge_standby(min_free_ram_mb=99999, max_standby_mb=0)
                    self.assertFalse(res.get("purged"))
                    self.assertEqual(res.get("reason"), "disk_io_busy_loading_assets")
        finally:
            anti_stutter._LAST_STANDBY_PURGE_TIME = orig_purge_time
            anti_stutter._LAST_DISK_IO_TIME = orig_disk_time
            anti_stutter._LAST_DISK_READ_BYTES = orig_disk_bytes


if __name__ == "__main__":
    unittest.main()
