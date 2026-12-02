import unittest
import sys
import os
import ctypes

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.precision_pacer_engine import PrecisionPacerEngine
from core.display_cadence_harmonizer import DisplayCadenceHarmonizer
from core import frame_pacer, startup_validator
import core

class TestConsoleFramePacerFlatline(unittest.TestCase):
    def setUp(self):
        self.pacer = PrecisionPacerEngine()
        self.pacer.monitor_hz = 120
        self.pacer.target_fps = 60
        self.pacer.console_cadence_mode = True
        
    def test_esports_trap_bypassed(self):
        """Test #1: Esports games should NOT be trapped in QPC_SPINWAIT if console cadence is ON."""
        sync_mode, skip_count = self.pacer._detect_sync_mode(target_fps=60, target_category="ESPORTS")
        self.assertEqual(sync_mode, "CONSOLE_MULTI")
        self.assertEqual(skip_count, 2)
        
    def test_emulator_immunity(self):
        """Test #2: Emulator must always be protected and return EMULATOR_QPC."""
        sync_mode, skip_count = self.pacer._detect_sync_mode(target_fps=60, target_category="EMULATOR")
        self.assertEqual(sync_mode, "EMULATOR_QPC")
        
    def test_blackout_neutralization_and_instance_state(self):
        """Test #3: DisplayCadenceHarmonizer returns 100% ABI dict without modeswitch and syncs instance state."""
        from unittest.mock import patch
        from core import display_vrr
        inst = DisplayCadenceHarmonizer.get_instance()
        with patch.object(frame_pacer, "get_primary_monitor_refresh_rate", return_value=120), \
             patch.object(display_vrr, "is_vrr_active", return_value=False):
            res = DisplayCadenceHarmonizer.harmonize_display_for_cadence(target_fps=60, target_category="ESPORTS")
            self.assertTrue(res["success"])
            self.assertFalse(res["switched"])
            self.assertTrue(res["skipped"])
            self.assertEqual(res["target_fps"], 60)
            self.assertIn("ratio", res)
            # Verify instance state is synchronized to suppress Poka-Yoke judder warnings
            self.assertTrue(inst._is_harmonized)
            self.assertEqual(inst._harmonized_target_fps, 60)

            res_restore = DisplayCadenceHarmonizer.restore_native_display_rate()
            self.assertTrue(res_restore["success"])
            self.assertFalse(res_restore["restored"])
            self.assertIn("hz", res_restore)
            self.assertFalse(inst._is_harmonized)
            self.assertEqual(inst._harmonized_target_fps, 0)

    def test_160hz_non_vrr_snaps_to_80_divisor(self):
        """Non-VRR 160Hz monitor snaps 60 FPS request to 80 FPS (2:1 integer cadence)."""
        from unittest.mock import patch
        from core import display_vrr
        inst = DisplayCadenceHarmonizer.get_instance()
        with patch.object(frame_pacer, "get_primary_monitor_refresh_rate", return_value=160), \
             patch.object(display_vrr, "is_vrr_active", return_value=False):
            res = DisplayCadenceHarmonizer.harmonize_display_for_cadence(target_fps=60, target_category="ESPORTS")
            self.assertTrue(res["success"])
            self.assertEqual(res["cur_hz"], 160)
            self.assertEqual(res["harmonized_fps"], 80)
            self.assertEqual(res["ratio"], "2:1")
            self.assertEqual(inst._harmonized_target_fps, 80)
        
    def test_elastic_auto_tiering_disabled(self):
        """Test #4: Elastic auto-tiering must be disabled during hot pacing apply."""
        class DummyPacer:
            def __init__(self):
                self._running = True
                self.elastic_disabled = False
            def is_running(self):
                return self._running
            def set_elastic_auto_tiering(self, state):
                self.elastic_disabled = not state
                
        orig_get = PrecisionPacerEngine.get_instance
        dummy = DummyPacer()
        PrecisionPacerEngine.get_instance = classmethod(lambda cls: dummy)
        
        try:
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(target_fps=60, is_console=True)
            self.assertTrue(dummy.elastic_disabled, "Elastic auto-tiering was not disabled!")
        finally:
            PrecisionPacerEngine.get_instance = orig_get

    def test_kernel32_64bit_ctypes_signatures(self):
        """Test #5: kernel32 VirtualAlloc and timer functions must have c_void_p restype to avoid 32-bit truncation."""
        if sys.platform == "win32":
            k32 = ctypes.windll.kernel32
            self.assertEqual(k32.VirtualAlloc.restype, ctypes.c_void_p)
            if hasattr(k32, "CreateWaitableTimerExW"):
                self.assertEqual(k32.CreateWaitableTimerExW.restype, ctypes.c_void_p)
            self.assertEqual(k32.WaitForSingleObject.restype, ctypes.c_ulong)
            self.assertEqual(k32.CloseHandle.restype, ctypes.c_int)

    def test_detect_sync_mode_type_resilience(self):
        """Test #6: _detect_sync_mode must gracefully handle None, strings, and non-numeric target_fps."""
        self.assertEqual(self.pacer._detect_sync_mode(None), ("UNCAPPED", 0))
        self.assertEqual(self.pacer._detect_sync_mode(""), ("UNCAPPED", 0))
        self.assertEqual(self.pacer._detect_sync_mode(-10), ("UNCAPPED", 0))
        self.assertEqual(self.pacer._detect_sync_mode("invalid"), ("UNCAPPED", 0))
        self.assertEqual(self.pacer._detect_sync_mode("60"), ("CONSOLE_MULTI", 2))
        self.assertEqual(self.pacer._detect_sync_mode(120), ("CONSOLE_1:1", 1))

    def test_startup_validator_softening(self):
        """Test #7: StartupValidator AMD_DeLag and VRR issues must be marked as LOW severity to avoid false alarms."""
        sv = startup_validator.StartupValidator()
        issues = sv.run_all()
        for iss in issues:
            domain = getattr(iss, "domain", "")
            if domain in ("AMD_DeLag", "Global_VRR_User"):
                self.assertEqual(iss.severity, "LOW", f"Issue {domain} should be LOW severity, got {iss.severity}")

if __name__ == '__main__':
    unittest.main()
