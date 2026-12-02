"""
tests/test_anticheat_safe_mode.py
Unit tests verifying Anti-Cheat Safe Mode:
- Tightened regex matches genuine anti-cheat games but rejects false positives (codec.exe, rustdesk.exe)
- Zero process-handle manipulation (OpenProcess, SetInformation, nice, direct affinity) into protected AC game processes
- System-level optimizations remain fully active
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.dynamic_scheduler import STRICT_ANTICHEAT_PATTERN
from core.realtime_game_sentinel import RealtimeGameSentinel


class TestAntiCheatSafeMode(unittest.TestCase):
    def tearDown(self):
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def test_regex_tightened_false_positive_immunity(self):
        """Verify regex does not match non-game tools containing substrings like 'codec' or 'rustdesk'."""
        self.assertIsNone(STRICT_ANTICHEAT_PATTERN.search("codec.exe"))
        self.assertIsNone(STRICT_ANTICHEAT_PATTERN.search("rustdesk.exe"))
        self.assertIsNone(STRICT_ANTICHEAT_PATTERN.search("my_code.exe"))

        # Must match actual game binaries
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("bf6.exe"))
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("bf2042.exe"))
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("deltaforce.exe"))
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("valorant.exe"))
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("r5apex.exe"))
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("rust.exe"))
        self.assertIsNotNone(STRICT_ANTICHEAT_PATTERN.search("cod.exe"))

    def test_ac_safe_mode_leaves_game_process_handles_untouched(self):
        """Verify that when an anti-cheat game is detected, no direct process handle manipulation occurs."""
        sentinel = RealtimeGameSentinel()

        mock_proc = MagicMock()
        mock_proc.name.return_value = "bf6.exe"

        with patch("psutil.Process", return_value=mock_proc), \
             patch("core.affinity_arbiter.request_affinity") as mock_arbiter_req, \
             patch("core.native_api.disable_process_power_throttling") as mock_throttle, \
             patch("core.io_priority_engine.boost_process_io_priority") as mock_ioprio, \
             patch("core.native_api.set_timer_resolution") as mock_timer, \
             patch("core.gpu_clock_lock.apply_gpu_clock_floor_lock") as mock_gpu:

            sentinel._apply_instant_game_lock(pid=7777)

            # Direct process modifications MUST NOT be called on game PID 7777
            game_affinity_calls = [
                c for c in mock_arbiter_req.call_args_list
                if (c[0] and c[0][0] == 7777) or c[1].get("pid") == 7777
            ]
            self.assertEqual(len(game_affinity_calls), 0)
            mock_proc.nice.assert_not_called()
            mock_throttle.assert_not_called()
            mock_ioprio.assert_not_called()

            # System-level optimizations: timer resolution set, GPU clock floor lock not automated (R17-04)
            mock_timer.assert_called_with(0.5)
            mock_gpu.assert_not_called()


if __name__ == "__main__":
    unittest.main()
