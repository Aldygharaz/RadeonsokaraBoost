"""
tests/test_restore_race.py
Unit tests verifying session generation tracking, race immunity between
concurrent boost and restore operations, and async non-blocking execution.
"""
import os
import sys
import time
import threading
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import realtime_game_sentinel


class TestRestoreRace(unittest.TestCase):
    def tearDown(self):
        from core import memory_policy, realtime_game_sentinel
        memory_policy.clear_active_games()
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False
        with realtime_game_sentinel._SENTINEL_STATE_LOCK:
            realtime_game_sentinel._SENTINEL_INSTANCE = None

    def test_generation_counter_increments_and_cancels_stale_restore(self):
        """Verify that a slow restore is aborted if a new session starts (generation mismatch)."""
        gen1 = realtime_game_sentinel.mark_session_active(source="test_game_1")
        self.assertTrue(realtime_game_sentinel.is_session_active())

        restore_started = threading.Event()
        proceed_restore = threading.Event()
        gpu_restore_called = False

        def slow_restore_gpu(source):
            nonlocal gpu_restore_called
            restore_started.set()
            proceed_restore.wait(timeout=2.0)
            gpu_restore_called = True
            return {"success": True}

        with patch("core.optimizer.restore_isolated_background_processes"), \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor", side_effect=slow_restore_gpu), \
             patch("core.anti_stutter.resume_background_services"):

            # Trigger restore for gen1
            realtime_game_sentinel.unified_restore_system_state(source="sentinel", async_exec=True)
            self.assertTrue(restore_started.wait(timeout=1.0))

            # While restore is in flight, a new session starts!
            gen2 = realtime_game_sentinel.mark_session_active(source="test_game_2")
            self.assertGreater(gen2, gen1)

            # Let slow restore proceed
            proceed_restore.set()
            time.sleep(0.1)

            # Sesi baru harus tetap aktif
            self.assertTrue(realtime_game_sentinel.is_session_active())

    def test_idempotent_multiple_restores(self):
        """Verify that calling unified_restore_system_state repeatedly returns False when inactive."""
        # Session not active
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False

        res = realtime_game_sentinel.unified_restore_system_state(source="sentinel", async_exec=False)
        self.assertFalse(res)


if __name__ == "__main__":
    unittest.main()
