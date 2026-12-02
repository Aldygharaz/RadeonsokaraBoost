"""
tests/test_hotkey_registration.py
Regression tests for T6: Hotkey registration resilience and modifier invariants.
Verifies:
1. All registered hotkeys require modifiers (no bare F11 or single key hooks).
2. Failure in RegisterHotKey is recorded to flight_recorder with error code.
"""

import unittest
from unittest.mock import patch, MagicMock
import os
import sys

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import global_hotkeys


class TestHotkeyRegistration(unittest.TestCase):

    def test_all_hotkeys_require_modifiers(self):
        """No hotkey is registered without at least one modifier (MOD_CONTROL, MOD_ALT, MOD_SHIFT)."""
        registered_calls = []

        def mock_register(hWnd, id_val, fsModifiers, vk):
            registered_calls.append((id_val, fsModifiers, vk))
            return 1

        with patch("ctypes.windll.user32.RegisterHotKey", side_effect=mock_register), \
             patch("ctypes.windll.user32.UnregisterHotKey", return_value=1), \
             patch("ctypes.windll.user32.PeekMessageW", return_value=0):

            worker = global_hotkeys.GlobalHotkeyWorker()
            worker._running = False
            worker.run()

            self.assertGreater(len(registered_calls), 0)
            for id_val, mods, vk in registered_calls:
                # Modifiers without MOD_NOREPEAT (0x4000) must not be 0
                actual_modifiers = mods & ~global_hotkeys.MOD_NOREPEAT
                self.assertNotEqual(
                    actual_modifiers,
                    0,
                    f"Hotkey ID {id_val} (VK {hex(vk)}) was registered without any modifier!"
                )

    def test_register_hotkey_failure_recorded_to_flight_recorder(self):
        """When RegisterHotKey fails (returns 0), flight_recorder records the error."""
        with patch("ctypes.windll.user32.RegisterHotKey", return_value=0), \
             patch("ctypes.windll.kernel32.GetLastError", return_value=1409), \
             patch("core.flight_recorder.record_event") as mock_record:

            success = global_hotkeys._register_hotkey_safe(
                None,
                9999,
                global_hotkeys.MOD_CONTROL | global_hotkeys.MOD_ALT,
                global_hotkeys.VK_F11,
                "Test Hotkey"
            )
            self.assertFalse(success)
            self.assertTrue(mock_record.called)
            call_kwargs = mock_record.call_args[1] if mock_record.call_args[1] else {}
            call_args = mock_record.call_args[0]
            self.assertIn("WARN", [call_kwargs.get("level"), call_args[3] if len(call_args) > 3 else None])


if __name__ == "__main__":
    unittest.main()
