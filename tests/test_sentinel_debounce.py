"""
tests/test_sentinel_debounce.py
Unit tests verifying RealtimeGameSentinel debounce, 8s unfocus grace period,
and unified idempotent restore.
"""
import os
import sys
import time
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication

class TestSentinelDebounce(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not QCoreApplication.instance():
            cls.app = QApplication([])
        else:
            cls.app = QCoreApplication.instance()

    def tearDown(self):
        from core import memory_policy, realtime_game_sentinel
        memory_policy.clear_active_games()
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False
        with realtime_game_sentinel._SENTINEL_STATE_LOCK:
            realtime_game_sentinel._SENTINEL_INSTANCE = None

    def test_transient_launcher_process_under_3s_debounced(self):
        """Verify process alive < 3.0 seconds does NOT trigger heavy boost lock."""
        from core.realtime_game_sentinel import RealtimeGameSentinel

        sentinel = RealtimeGameSentinel()
        sentinel._running = False  # do not run background loop

        mock_proc = MagicMock()
        mock_proc.name.return_value = "bf6.exe"
        # Process created 1.0 second ago (too young)
        mock_proc.create_time.return_value = time.time() - 1.0

        with patch("psutil.Process", return_value=mock_proc), \
             patch.object(sentinel, "_apply_instant_game_lock") as mock_lock:

            sentinel._check_and_boost_pid(5555)

            # Heavy boost must not have triggered
            mock_lock.assert_not_called()
            self.assertEqual(sentinel.active_pid, 0)

    def test_stable_game_process_over_3s_boosted(self):
        """Verify process alive >= 3.0 seconds triggers heavy boost lock."""
        from core.realtime_game_sentinel import RealtimeGameSentinel

        sentinel = RealtimeGameSentinel()
        sentinel._running = False

        mock_proc = MagicMock()
        mock_proc.name.return_value = "bf6.exe"
        # Process created 5.0 seconds ago (stable)
        mock_proc.create_time.return_value = time.time() - 5.0

        with patch("psutil.Process", return_value=mock_proc), \
             patch.object(sentinel, "_apply_instant_game_lock") as mock_lock:

            sentinel._check_and_boost_pid(5555)

            mock_lock.assert_called_once_with(5555)
            self.assertEqual(sentinel.active_pid, 5555)

    def test_grace_period_cancels_unfocus_flapping(self):
        """Verify that relaunching or switching games within grace period cancels pending unfocus."""
        from core.realtime_game_sentinel import RealtimeGameSentinel

        sentinel = RealtimeGameSentinel()
        sentinel._running = False

        # Set pending unfocus
        sentinel._pending_unfocus = {
            "pid": 5555,
            "proc_name": "bf6.exe",
            "time": time.perf_counter()
        }

        mock_proc = MagicMock()
        mock_proc.name.return_value = "bf6.exe"
        mock_proc.create_time.return_value = time.time() - 4.0

        with patch("psutil.Process", return_value=mock_proc), \
             patch.object(sentinel, "_apply_instant_game_lock"):

            sentinel._check_and_boost_pid(6666)

            # Pending unfocus must be canceled
            self.assertIsNone(sentinel._pending_unfocus)
            self.assertEqual(sentinel.active_pid, 6666)

    def test_unified_restore_is_idempotent(self):
        """Verify unified_restore_system_state only executes once when called multiple times."""
        from core.realtime_game_sentinel import unified_restore_system_state
        import core.realtime_game_sentinel as rgs

        # Mark system as boosted (not restored)
        rgs._SYSTEM_RESTORED = False
        rgs.mark_session_active(source="test")

        with patch("core.optimizer.restore_isolated_background_processes") as mock_opt, \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor") as mock_gpu, \
             patch("core.anti_stutter.resume_background_services") as mock_svc:

            # First restore
            res1 = unified_restore_system_state(source="test", dead_pid=111)
            self.assertTrue(res1)
            mock_opt.assert_called_once()
            mock_gpu.assert_called_once()
            mock_svc.assert_called_once()

            # Second restore call must be a no-op (idempotent)
            res2 = unified_restore_system_state(source="test", dead_pid=111)
            self.assertFalse(res2)
            self.assertEqual(mock_opt.call_count, 1)
            self.assertEqual(mock_gpu.call_count, 1)
            self.assertEqual(mock_svc.call_count, 1)


if __name__ == "__main__":
    unittest.main()
