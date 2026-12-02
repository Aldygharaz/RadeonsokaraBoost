"""
tests/test_registry_nondestructive.py
Regression tests for T4: Non-destructive, fail-closed registry operations and safe restoration.
Verifies:
1. QueryValueEx -> save backup -> SetValueEx sequence.
2. Fail-closed: write aborted if backup save/verification fails.
3. Idempotent: calling apply twice does NOT overwrite original backup.
4. Exact restore: returns exact value and reg_type; DeleteValue ONLY if originally NOT_PRESENT.
5. DirectXUserGlobalSettings: merges user keys and preserves existing user flags.
"""

import unittest
from unittest.mock import patch, MagicMock, call
import winreg
import os
import sys

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import settings_store
from core.registry_backup import safe_registry_apply, safe_registry_restore, merge_key_value_string, NOT_PRESENT


class TestRegistryNonDestructive(unittest.TestCase):

    def setUp(self):
        self.mock_key = MagicMock()
        self.mock_key.__enter__.return_value = self.mock_key

    def test_apply_and_restore_cycle_with_existing_value(self):
        """QueryValueEx -> save backup -> SetValueEx; restore writes exact value & type."""
        b_key = "test_backup_sample_key"
        settings_store.set_setting(b_key, None)

        def mock_query(k, name):
            if name == "SampleParam":
                return (42, winreg.REG_DWORD)
            raise FileNotFoundError()

        with patch("winreg.OpenKey", return_value=self.mock_key), \
             patch("winreg.QueryValueEx", side_effect=mock_query), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue") as mock_del:

            # 1. Apply
            success = safe_registry_apply(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\TestSubkey",
                "SampleParam",
                99,
                winreg.REG_DWORD,
                b_key,
                subsystem="TEST"
            )
            self.assertTrue(success)
            self.assertEqual(settings_store.get_setting(b_key), 42)
            mock_set.assert_called_with(self.mock_key, "SampleParam", 0, winreg.REG_DWORD, 99)

            # 2. Restore
            restored = safe_registry_restore(
                b_key,
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\TestSubkey",
                "SampleParam",
                subsystem="TEST"
            )
            self.assertTrue(restored)
            # Restore must have called SetValueEx with original 42 and NOT DeleteValue
            mock_del.assert_not_called()
            mock_set.assert_called_with(self.mock_key, "SampleParam", 0, winreg.REG_DWORD, 42)
            # Backup key cleared after restore
            self.assertIsNone(settings_store.get_setting(b_key))

    def test_apply_and_restore_cycle_when_not_present_originally(self):
        """When not present originally, restore must call DeleteValue."""
        b_key = "test_backup_not_present_key"
        settings_store.set_setting(b_key, None)

        with patch("winreg.OpenKey", side_effect=FileNotFoundError), \
             patch("winreg.CreateKeyEx", return_value=self.mock_key), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue") as mock_del:

            success = safe_registry_apply(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\TestSubkey",
                "NewParam",
                1,
                winreg.REG_DWORD,
                b_key,
                subsystem="TEST"
            )
            self.assertTrue(success)
            self.assertEqual(settings_store.get_setting(b_key), NOT_PRESENT)

            # Restore must call DeleteValue
            with patch("winreg.OpenKey", return_value=self.mock_key):
                restored = safe_registry_restore(
                    b_key,
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\TestSubkey",
                    "NewParam",
                    subsystem="TEST"
                )
                self.assertTrue(restored)
                mock_del.assert_called_with(self.mock_key, "NewParam")
                self.assertIsNone(settings_store.get_setting(b_key))

    def test_apply_idempotent_never_overwrites_existing_backup(self):
        """Calling safe_registry_apply twice preserves original backup."""
        b_key = "test_backup_idempotent_key"
        settings_store.set_setting(b_key, None)

        query_count = [0]
        def mock_query(k, name):
            query_count[0] += 1
            if query_count[0] == 1:
                return (10, winreg.REG_DWORD)
            return (20, winreg.REG_DWORD)

        with patch("winreg.OpenKey", return_value=self.mock_key), \
             patch("winreg.QueryValueEx", side_effect=mock_query), \
             patch("winreg.SetValueEx"):

            # 1st apply: backup set to 10
            safe_registry_apply(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\TestSubkey",
                "ParamX",
                20,
                winreg.REG_DWORD,
                b_key
            )
            self.assertEqual(settings_store.get_setting(b_key), 10)

            # 2nd apply: should NOT overwrite backup even if current val is 20
            safe_registry_apply(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\TestSubkey",
                "ParamX",
                30,
                winreg.REG_DWORD,
                b_key
            )
            self.assertEqual(settings_store.get_setting(b_key), 10)

    def test_fail_closed_aborts_write_if_backup_fails(self):
        """If saving backup to settings_store fails verification, registry write is aborted."""
        b_key = "test_backup_fail_closed"
        settings_store.set_setting(b_key, None)

        with patch("winreg.OpenKey", return_value=self.mock_key), \
             patch("winreg.QueryValueEx", return_value=(55, winreg.REG_DWORD)), \
             patch("core.settings_store.set_setting"), \
             patch("core.settings_store.get_setting", return_value=None), \
             patch("winreg.SetValueEx") as mock_set:

            success = safe_registry_apply(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\TestSubkey",
                "ParamY",
                999,
                winreg.REG_DWORD,
                b_key
            )
            self.assertFalse(success)
            mock_set.assert_not_called()

    def test_merge_key_value_string_preserves_user_options(self):
        """merge_key_value_string merges updates without wiping existing user flags."""
        orig = "SwapEffectUpgradeEnable=1;OtherSetting=abc;"
        updates = {"SwapEffectUpgradeEnable": 1, "VRRFlag": 2}
        result = merge_key_value_string(orig, updates)
        self.assertIn("SwapEffectUpgradeEnable=1", result)
        self.assertIn("OtherSetting=abc", result)
        self.assertIn("VRRFlag=2", result)


if __name__ == "__main__":
    unittest.main()
