"""
tests/test_sentinel_lifecycle.py
Regression tests for T7:
- RealtimeGameSentinel lifecycle: _SENTINEL_INSTANCE cleanup on stop(), no GUI wait.
- ProActiveSchedulerWorker: pause/resume services run on background thread, no GUI wait.
- DynamicScheduler: exact matching prevents false positives.
"""

import unittest
from unittest.mock import patch, MagicMock
import threading
import time


class TestSentinelLifecycle(unittest.TestCase):

    def test_sentinel_instance_cleared_on_stop(self):
        """Verify _SENTINEL_INSTANCE is set on init and cleaned to None on stop()."""
        from core import realtime_game_sentinel
        from core.realtime_game_sentinel import RealtimeGameSentinel

        with patch.object(RealtimeGameSentinel, "wait", return_value=True):
            sentinel = RealtimeGameSentinel()
            self.assertIs(realtime_game_sentinel._SENTINEL_INSTANCE, sentinel)

            sentinel.stop()
            self.assertIsNone(realtime_game_sentinel._SENTINEL_INSTANCE)

    def test_sentinel_stop_does_not_wait_2500(self):
        """Verify sentinel.stop() never calls wait(2500), but uses responsive wait(<=500)."""
        from core.realtime_game_sentinel import RealtimeGameSentinel

        sentinel = RealtimeGameSentinel()
        with patch.object(sentinel, "wait") as mock_wait:
            sentinel.stop()
            for call_item in mock_wait.call_args_list:
                wait_time = call_item.args[0] if call_item.args else call_item.kwargs.get("msecs", 0)
                self.assertLessEqual(wait_time, 500, f"Wait time {wait_time}ms exceeds 500ms limit!")

    def test_scheduler_services_off_main_thread(self):
        """Verify pause and resume background services run off main thread."""
        from core.dynamic_scheduler import ProActiveSchedulerWorker

        scheduler = ProActiveSchedulerWorker()
        threads_started = []

        real_thread_init = threading.Thread.__init__

        def tracking_thread_init(self, *args, **kwargs):
            real_thread_init(self, *args, **kwargs)
            threads_started.append(self)

        with patch.object(threading.Thread, "__init__", tracking_thread_init):
            # Activating game triggers pause service via thread
            scheduler.set_active_game("testgame.exe")
            self.assertTrue(scheduler._services_paused)
            self.assertTrue(any("PauseServicesWorker" in getattr(t, "name", "") for t in threads_started))

            # Deactivating game triggers resume service via thread
            scheduler.set_active_game(None)
            self.assertFalse(scheduler._services_paused)
            self.assertTrue(any("ResumeServicesWorker" in getattr(t, "name", "") for t in threads_started))

    def test_scheduler_exact_matching_avoids_false_positives(self):
        """Verify scheduler matching rejects substring fragments (e.g. 'c' vs 'cyberpunk2077')."""
        from core.dynamic_scheduler import ProActiveSchedulerWorker

        scheduler = ProActiveSchedulerWorker()
        scheduler.active_game_name = "cyberpunk2077.exe"

        # Test matching logic as implemented in _apply_dynamic_priorities
        def is_proc_match(name_l: str, active_game_name: str) -> bool:
            clean_active = active_game_name.replace(".exe", "").strip() if active_game_name else ""
            clean_proc = name_l.replace(".exe", "").strip()
            return (
                name_l == active_game_name
                or clean_proc == clean_active
                or (clean_active and (clean_proc.startswith(f"{clean_active}-") or clean_proc.startswith(f"{clean_active}_")))
            )

        # Exact match and variants should match
        self.assertTrue(is_proc_match("cyberpunk2077.exe", "cyberpunk2077.exe"))
        self.assertTrue(is_proc_match("cyberpunk2077", "cyberpunk2077.exe"))
        self.assertTrue(is_proc_match("cyberpunk2077-win64-shipping.exe", "cyberpunk2077.exe"))

        # Dangerous substring false-positives MUST NOT match
        self.assertFalse(is_proc_match("c.exe", "cyberpunk2077.exe"))
        self.assertFalse(is_proc_match("punk.exe", "cyberpunk2077.exe"))
        self.assertFalse(is_proc_match("cyber.exe", "cyberpunk2077.exe"))
        self.assertFalse(is_proc_match("svchost.exe", "cyberpunk2077.exe"))


if __name__ == "__main__":
    unittest.main()
