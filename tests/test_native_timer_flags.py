"""
tests/test_native_timer_flags.py
Unit tests verifying Windows 11 24H2 timer resolution flags:
- PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION (0x4) included in ControlMask and StateMask
- Mock SetProcessInformation verifies mask 0x4 is properly passed to kernel32
- Windows 11 24H2 (build >= 26100) triggers unthrottling for the calling process
NOTE: Real OS kernel timer behavior on Windows 11 24H2 must be verified manually on user hardware
using tools like clockres.exe and PresentMon.
"""

import unittest
from unittest.mock import patch, MagicMock
import ctypes
from ctypes import wintypes
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


class TestNativeTimerFlags(unittest.TestCase):

    def test_disable_process_power_throttling_sets_ignore_timer_flag_0x4(self):
        """Verify that disable_process_power_throttling configures mask 0x4 (IGNORE_TIMER_RESOLUTION)."""
        from core import native_api

        captured_states = []

        mock_k32 = MagicMock()
        mock_k32.OpenProcess.return_value = 12345
        mock_k32.CloseHandle.return_value = True

        def mock_set_proc_info(h_proc, info_class, ptr_state, size):
            # Access underlying struct through _obj
            state_obj = getattr(ptr_state, "_obj", None)
            if state_obj:
                captured_states.append({
                    "Version": state_obj.Version,
                    "ControlMask": state_obj.ControlMask,
                    "StateMask": state_obj.StateMask,
                })
            return 1

        mock_k32.SetProcessInformation.side_effect = mock_set_proc_info

        with patch.object(native_api, "kernel32", mock_k32), \
             patch.object(native_api, "IS_WINDOWS", True):
            success = native_api.disable_process_power_throttling(9999)
            self.assertTrue(success)
            self.assertEqual(len(captured_states), 1)

            state = captured_states[0]
            self.assertEqual(state["Version"], 1)
            # Mask 0x4 (IGNORE_TIMER_RESOLUTION) must be present in ControlMask
            self.assertTrue(bool(state["ControlMask"] & 0x4), "ControlMask missing 0x4 IGNORE_TIMER_RESOLUTION")
            # Mask 0x1 (EXECUTION_SPEED) must also be present in ControlMask
            self.assertTrue(bool(state["ControlMask"] & 0x1), "ControlMask missing 0x1 EXECUTION_SPEED")
            # StateMask must be 0: neither execution speed throttled nor timer resolution ignored
            self.assertEqual(state["StateMask"] & 0x4, 0, "StateMask must NOT have 0x4 set (should honor timer resolution)")
            self.assertEqual(state["StateMask"] & 0x1, 0, "StateMask must NOT have 0x1 set (should unthrottle speed)")
            self.assertEqual(state["StateMask"], 0, "StateMask must be exactly 0 for full unthrottling")

    def test_win11_24h2_timer_irq_lock_unthrottles_self(self):
        """Verify Windows 11 build 26100+ unthrottles current process in timer_irq_lock."""
        from core import timer_irq_lock, native_api

        fake_version = MagicMock()
        fake_version.build = 26100

        with patch("sys.getwindowsversion", return_value=fake_version, create=True), \
             patch("core.native_api.disable_process_power_throttling", return_value=True) as mock_unthrottle:
            res = timer_irq_lock.lock_persistent_high_precision_timer()
            self.assertTrue(res["success"])
            mock_unthrottle.assert_called_with(os.getpid())
            self.assertIn("Windows 11 24H2+", res["detail"])


if __name__ == "__main__":
    unittest.main()
