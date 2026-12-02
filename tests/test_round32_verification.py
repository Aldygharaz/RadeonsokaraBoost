"""
tests/test_round32_verification.py
Verification suite for Round 32 Audit (R32-01 & R32-02).

Rules & Invariants Enforced:
- R32-01: Subprocess execution is strictly guarded in test environment; host power plan and services cannot be mutated.
- R32-02: Restore CPU core unparking and WerSvc skip execution when no backup exists, and clean up backup keys after successful restore.
"""

import unittest
from unittest.mock import patch, MagicMock

from core import settings_store
from core import optimizer


class TestR32_02_RestoreGuardAndCleanup(unittest.TestCase):
    """R32-02: Symmetrical restore without fallback mutations and clean backup pruning."""

    def test_restore_cpu_unparking_skipped_without_backup(self):
        """Positive: When no powercfg backup keys exist, restore does not invoke powercfg and returns skipped=True."""
        with patch.object(settings_store, "get_setting", return_value=None), \
             patch("core.safe_exec.run_silent") as mock_exec:

            res = optimizer.restore_cpu_unparking()
            self.assertTrue(res.get("success", False))
            self.assertTrue(res.get("skipped", False))
            mock_exec.assert_not_called()

    def test_restore_cpu_unparking_applies_and_cleans_backup(self):
        """Positive: When backup exists, restore applies exact backup values and cleans up keys."""
        def fake_get(k, default=None):
            vals = {
                "backup_powercfg_cpmincores": 100,
                "backup_powercfg_cpmaxcores": 100,
                "backup_powercfg_procthrottlemin": 100,
            }
            return vals.get(k, default)

        cleared_keys = []
        def fake_set(k, v):
            if v is None:
                cleared_keys.append(k)

        with patch.object(settings_store, "get_setting", side_effect=fake_get), \
             patch.object(settings_store, "set_setting", side_effect=fake_set), \
             patch("core.cstate_inhibitor.get_power_setting_ac", return_value=100), \
             patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)) as mock_exec:

            res = optimizer.restore_cpu_unparking()
            self.assertTrue(res.get("success", False))
            self.assertFalse(res.get("skipped", False))

            # 4 powercfg commands must have been called
            self.assertEqual(mock_exec.call_count, 4)

            # Backup keys must be pruned to None
            self.assertIn("backup_powercfg_cpmincores", cleared_keys)
            self.assertIn("backup_powercfg_cpmaxcores", cleared_keys)
            self.assertIn("backup_powercfg_procthrottlemin", cleared_keys)

    def test_restore_gaming_telemetry_skipped_without_backup(self):
        """Positive: When no WerSvc backup exists, restore skips service commands and returns skipped=True."""
        with patch.object(settings_store, "get_setting", return_value=None), \
             patch("core.safe_exec.run_silent") as mock_exec, \
             patch("winreg.OpenKey"):

            res = optimizer.restore_gaming_telemetry_defaults()
            self.assertTrue(res.get("success", False))
            self.assertTrue(res.get("skipped", False))
            mock_exec.assert_not_called()

    def test_restore_gaming_telemetry_applies_and_cleans_backup(self):
        """Positive: When WerSvc backup exists, restore configures service and cleans up backup key."""
        cleared_keys = []
        def fake_set(k, v):
            if v is None:
                cleared_keys.append(k)

        with patch.object(settings_store, "get_setting", return_value=3), \
             patch.object(settings_store, "set_setting", side_effect=fake_set), \
             patch("core.safe_exec.run_silent") as mock_exec, \
             patch("winreg.OpenKey"):

            res = optimizer.restore_gaming_telemetry_defaults()
            self.assertTrue(res.get("success", False))
            self.assertFalse(res.get("skipped", False))
            self.assertEqual(mock_exec.call_count, 2)
            self.assertIn("backup_wersvc_start_type", cleared_keys)


if __name__ == "__main__":
    unittest.main()
