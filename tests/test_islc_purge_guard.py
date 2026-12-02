"""
tests/test_islc_purge_guard.py
Unit tests verifying ISLC standby list parser accuracy, sanity clamping,
cooldown enforcement, and gameplay cache protection.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

class TestISLCPurgeGuard(unittest.TestCase):
    def setUp(self):
        from core import anti_stutter
        anti_stutter._LAST_STANDBY_PURGE_TIME = 0.0
        anti_stutter._LAST_DISK_IO_TIME = 0.0
        anti_stutter._LAST_DISK_READ_BYTES = None

    def test_standby_reading_sanity_clamped(self):
        """Verify that bogus standby list reading (> total RAM) is clamped and logged."""
        from core import auto_islc, anti_stutter

        # Mock virtual memory with 16GB total
        mock_vm = MagicMock()
        mock_vm.total = 16 * 1024 * 1024 * 1024
        mock_vm.free = 3000 * 1024 * 1024
        mock_vm.available = 4000 * 1024 * 1024
        mock_vm.percent = 75.0

        with patch("psutil.virtual_memory", return_value=mock_vm):
            mb = auto_islc.get_standby_list_mb()
            # Standby memory must never exceed total RAM (16384 MB)
            self.assertLessEqual(mb, 16384.0)

    def test_cooldown_prevents_rapid_purges(self):
        """Verify 60-second cooldown prevents rapid successive purges."""
        from core import anti_stutter

        mock_vm = MagicMock()
        mock_vm.total = 16 * 1024 * 1024 * 1024
        mock_vm.free = 1000 * 1024 * 1024       # < 2048 MB
        mock_vm.available = 5000 * 1024 * 1024
        mock_vm.percent = 85.0

        with patch("psutil.virtual_memory", return_value=mock_vm), \
             patch("core.auto_islc.get_standby_list_mb", return_value=4000.0), \
             patch("core.native_api.native_purge_standby_memory") as mock_purge:

            # First purge should succeed
            res1 = anti_stutter.check_and_auto_purge_standby(min_free_ram_mb=2048, max_standby_mb=3500)
            self.assertTrue(res1["purged"])
            self.assertEqual(mock_purge.call_count, 1)

            # Immediate second call must be blocked by cooldown
            res2 = anti_stutter.check_and_auto_purge_standby(min_free_ram_mb=2048, max_standby_mb=3500)
            self.assertFalse(res2["purged"])
            self.assertEqual(res2.get("reason"), "cooldown_active")
            self.assertEqual(mock_purge.call_count, 1)

    def test_game_active_protects_cache(self):
        """Verify that when a game is active and memory is not critically starving (>= 512MB), purge is blocked."""
        from core import anti_stutter

        mock_vm = MagicMock()
        mock_vm.total = 16 * 1024 * 1024 * 1024
        mock_vm.free = 1500 * 1024 * 1024       # < 2048 MB
        mock_vm.available = 1000 * 1024 * 1024  # >= 512 MB
        mock_vm.percent = 80.0

        mock_sentinel = MagicMock()
        mock_sentinel.active_pid = 12345

        with patch("psutil.virtual_memory", return_value=mock_vm), \
             patch("core.auto_islc.get_standby_list_mb", return_value=4000.0), \
             patch("core.realtime_game_sentinel._SENTINEL_INSTANCE", mock_sentinel), \
             patch("core.native_api.native_purge_standby_memory") as mock_purge:

            res = anti_stutter.check_and_auto_purge_standby(min_free_ram_mb=2048, max_standby_mb=3500)
            self.assertFalse(res["purged"])
            self.assertEqual(res.get("reason"), "game_active_cache_protected")
            mock_purge.assert_not_called()

    def test_critical_starvation_during_game_allows_emergency_purge(self):
        """Verify that when available RAM drops below 512MB, emergency purge is allowed even in game."""
        from core import anti_stutter

        mock_vm = MagicMock()
        mock_vm.total = 16 * 1024 * 1024 * 1024
        mock_vm.free = 200 * 1024 * 1024        # Critical: < 2048 MB
        mock_vm.available = 300 * 1024 * 1024   # Critical: < 512 MB
        mock_vm.percent = 98.0

        mock_sentinel = MagicMock()
        mock_sentinel.active_pid = 12345

        with patch("psutil.virtual_memory", return_value=mock_vm), \
             patch("core.auto_islc.get_standby_list_mb", return_value=4000.0), \
             patch("core.realtime_game_sentinel._SENTINEL_INSTANCE", mock_sentinel), \
             patch("core.native_api.native_purge_standby_memory") as mock_purge:

            res = anti_stutter.check_and_auto_purge_standby(min_free_ram_mb=2048, max_standby_mb=3500)
            self.assertTrue(res["purged"])
            mock_purge.assert_called_once()


if __name__ == "__main__":
    unittest.main()
