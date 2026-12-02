"""
tests/test_anticheat_accessdenied.py
Regression test suite for T5: Anti-cheat AccessDenied resilience and sanctuary preservation.
Verifies:
1. psutil.Process.cpu_affinity / nice raising AccessDenied does not leak exceptions,
   marks PID protected, and logs rate-limited flight_recorder event.
2. Protected PID blocks repeated retries within the 60s cooldown window.
3. reset_all_affinity_locks strictly excludes Cores 14 & 15 for normal processes.
4. io_priority_engine returns False if either IO priority or page priority fails.
"""

import unittest
from unittest.mock import patch, MagicMock
import psutil
import os
import sys

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import affinity_arbiter, io_priority_engine


class TestAntiCheatAccessDenied(unittest.TestCase):

    def setUp(self):
        affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
        affinity_arbiter._PROTECTED_PIDS.clear()
        affinity_arbiter._PROTECTED_CTIME.clear()
        affinity_arbiter._PROTECTED_LOGGED.clear()
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def test_access_denied_marks_pid_protected_and_logs(self):
        """When proc.cpu_affinity raises AccessDenied, arbiter records event and protects PID."""
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 1000.0
        mock_proc.cpu_affinity.side_effect = psutil.AccessDenied(pid=1234)

        with patch("psutil.Process", return_value=mock_proc), \
             patch("core.flight_recorder.record_event") as mock_record:

            success = affinity_arbiter.request_affinity(1234, [0, 1, 2, 3], requester="sentinel")
            self.assertFalse(success)
            self.assertTrue(affinity_arbiter.is_pid_protected(1234))

            # Flight recorder event recorded with level WARN
            self.assertTrue(mock_record.called)
            call_kwargs = mock_record.call_args[1] if mock_record.call_args[1] else {}
            call_args = mock_record.call_args[0]
            # Verify event_type or level
            self.assertIn("WARN", [call_kwargs.get("level"), call_args[3] if len(call_args) > 3 else None])

    def test_protected_pid_blocks_immediate_retry(self):
        """A protected PID is not retried within 60s cooldown."""
        with patch("psutil.pid_exists", return_value=False), \
             patch("psutil.Process") as mock_proc:
            affinity_arbiter.mark_pid_protected(5678, "test_anticheat")
            self.assertTrue(affinity_arbiter.is_pid_protected(5678))

            success = affinity_arbiter.request_affinity(5678, [0, 1, 2, 3], requester="sentinel")
            self.assertFalse(success)
            mock_proc.assert_not_called()

    def test_reset_all_affinity_locks_excludes_cores_14_15(self):
        """reset_all_affinity_locks never passes Cores 14 & 15 to normal processes."""
        # Setup a locked process
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 2000.0

        affinity_arbiter._ACTIVE_AFFINITY_STATE[9999] = {
            "cpus": [0, 1, 2, 3],
            "requester": "sentinel",
            "priority": 60,
            "create_time": 2000.0,
        }

        with patch("psutil.Process", return_value=mock_proc), \
             patch("psutil.cpu_count", return_value=16):

            released = affinity_arbiter.reset_all_affinity_locks(keep_audio_sanctuary=True)
            self.assertIn(9999, released)

            # Inspect cpu_affinity call on mock_proc
            mock_proc.cpu_affinity.assert_called_once()
            assigned_cores = mock_proc.cpu_affinity.call_args[0][0]
            self.assertNotIn(14, assigned_cores, "Core 14 must not be allocated on reset!")
            self.assertNotIn(15, assigned_cores, "Core 15 must not be allocated on reset!")
            self.assertEqual(assigned_cores, list(range(14)))

    def test_io_priority_engine_returns_false_if_either_step_fails(self):
        """io_priority_engine returns False if status_io != 0 or status_page != 0."""
        with patch("ctypes.windll.kernel32.OpenProcess", return_value=123), \
             patch("ctypes.windll.kernel32.CloseHandle"), \
             patch("ctypes.windll.ntdll.NtSetInformationProcess") as mock_nt:

            # 1. IO succeeds (0), Page fails (0xC0000001) -> False
            mock_nt.side_effect = [0, 0xC0000001]
            self.assertFalse(io_priority_engine.set_process_high_io_and_memory_priority(8888))

            # 2. IO fails (0xC0000001), Page succeeds (0) -> False
            mock_nt.side_effect = [0xC0000001, 0]
            self.assertFalse(io_priority_engine.set_process_high_io_and_memory_priority(8888))

            # 3. Both succeed (0, 0) -> True
            mock_nt.side_effect = [0, 0]
            self.assertTrue(io_priority_engine.set_process_high_io_and_memory_priority(8888))


if __name__ == "__main__":
    unittest.main()
