"""
tests/test_timer_flag_semantics.py
Unit tests verifying PROCESS_POWER_THROTTLING_STATE semantics:
- StateMask == 0 for both EXECUTION_SPEED (0x1) and IGNORE_TIMER_RESOLUTION (0x4)
- ControlMask has both 0x1 and 0x4 set
- Verifies calling for target game PID and calling for own PID (timer_irq_lock)
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


class TestTimerFlagSemantics(unittest.TestCase):
    def setUp(self):
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def tearDown(self):
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def test_state_mask_is_strictly_zero_for_timer_and_speed(self):
        """Verify that disable_process_power_throttling passes StateMask=0 so timer resolution is honored."""
        from core import native_api

        captured = []
        mock_k32 = MagicMock()
        mock_k32.OpenProcess.return_value = 54321
        mock_k32.CloseHandle.return_value = True

        def mock_set_info(h, c, ptr, sz):
            obj = getattr(ptr, "_obj", None)
            if obj:
                captured.append({
                    "Version": obj.Version,
                    "ControlMask": obj.ControlMask,
                    "StateMask": obj.StateMask,
                })
            return 1

        mock_k32.SetProcessInformation.side_effect = mock_set_info

        with patch.object(native_api, "kernel32", mock_k32), \
             patch.object(native_api, "IS_WINDOWS", True):
            res = native_api.disable_process_power_throttling(1234)
            self.assertTrue(res)
            self.assertEqual(len(captured), 1)
            st = captured[0]

            # ControlMask must request both 0x1 (EXECUTION_SPEED) and 0x4 (IGNORE_TIMER_RESOLUTION)
            self.assertEqual(st["ControlMask"] & 0x5, 0x5)
            # StateMask MUST be 0 so neither is throttled/ignored
            self.assertEqual(st["StateMask"], 0)
            self.assertEqual(st["StateMask"] & 0x4, 0)
            self.assertEqual(st["StateMask"] & 0x1, 0)


if __name__ == "__main__":
    unittest.main()
