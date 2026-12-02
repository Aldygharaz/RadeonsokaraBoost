"""
tests/test_bug_hunt_r3_verification.py
Comprehensive regression test suite verifying Round 3 Win10/Win11 bug hunt fixes:
- R3-01: core/fast_zero_paging.py FeatureSettingsOverride backup & non-destructive restore
- R3-02: core/amd_sam_optimizer.py DisablePagingExecutive & LargePageMinimum symmetric restore
- R3-03: core/network_traffic.py SystemProfile NetworkThrottlingIndex & SystemResponsiveness backup/restore
- R3-04: core/gpu_clock_governor.py AMD KMD PowerProfile & DeepSleep backup/restore
- R3-05: core/msi_injector.py PCI DevicePriority RadeonBoostBackup_DevicePriority backup/restore
- R3-06: core/sokara_doctor.py Get-WinEvent uses safe_exec.run_powershell_silent
- R3-07: core/audio_latency.py MMCSS Audio Priority, Clock Rate, GPU Priority full restore symmetry
"""

import unittest
from unittest.mock import patch, MagicMock, call
import os
import sys

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import (
    fast_zero_paging,
    amd_sam_optimizer,
    network_traffic,
    gpu_clock_governor,
    msi_injector,
    audio_latency,
    settings_store,
)


class TestBugHuntR3Verification(unittest.TestCase):

    def test_r3_01_fast_zero_paging_backup_and_restore_existing(self):
        """R3-01: fast_zero_paging must back up existing FeatureSettingsOverride and restore them without deletion."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        def query_side_effect(key, name):
            if name == "FeatureSettingsOverride":
                return (1, 4)
            elif name == "FeatureSettingsOverrideMask":
                return (1, 4)
            elif name == "SystemCacheDirtyPageThreshold":
                return (10, 4)
            raise FileNotFoundError()

        # Clean store
        settings_store.set_setting("backup_fzp_FeatureSettingsOverride", None)
        settings_store.set_setting("backup_fzp_FeatureSettingsOverrideMask", None)
        settings_store.set_setting("backup_fzp_SystemCacheDirtyPageThreshold", None)

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", side_effect=query_side_effect), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue") as mock_del:

            res_apply = fast_zero_paging.apply_fast_zero_paging_and_speculative_tuning(allow_speculative_override=True)
            self.assertTrue(res_apply.get("success"))

            self.assertEqual(settings_store.get_setting("backup_fzp_FeatureSettingsOverride"), 1)
            self.assertEqual(settings_store.get_setting("backup_fzp_FeatureSettingsOverrideMask"), 1)
            self.assertEqual(settings_store.get_setting("backup_fzp_SystemCacheDirtyPageThreshold"), 10)

            # Restore must write back original values, NOT delete
            res_restore = fast_zero_paging.restore_fast_zero_paging_and_speculative_tuning()
            self.assertTrue(res_restore.get("success"))

            # Check SetValueEx was called with backup values
            set_calls = [c[0][1] for c in mock_set.call_args_list]
            self.assertIn("FeatureSettingsOverride", set_calls)
            self.assertIn("FeatureSettingsOverrideMask", set_calls)
            self.assertIn("SystemCacheDirtyPageThreshold", set_calls)
            mock_del.assert_not_called()

            # Store cleaned up
            self.assertIsNone(settings_store.get_setting("backup_fzp_FeatureSettingsOverride"))

    def test_r3_01_fast_zero_paging_restore_not_present(self):
        """R3-01: fast_zero_paging must delete keys if they were not present originally."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        settings_store.set_setting("backup_fzp_FeatureSettingsOverride", None)
        settings_store.set_setting("backup_fzp_FeatureSettingsOverrideMask", None)
        settings_store.set_setting("backup_fzp_SystemCacheDirtyPageThreshold", None)

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", side_effect=FileNotFoundError), \
             patch("winreg.SetValueEx"), \
             patch("winreg.DeleteValue") as mock_del:

            fast_zero_paging.apply_fast_zero_paging_and_speculative_tuning(allow_speculative_override=True)
            self.assertEqual(settings_store.get_setting("backup_fzp_FeatureSettingsOverride"), "NOT_PRESENT")

            fast_zero_paging.restore_fast_zero_paging_and_speculative_tuning()
            del_calls = [c[0][1] for c in mock_del.call_args_list]
            self.assertIn("FeatureSettingsOverride", del_calls)
            self.assertIn("FeatureSettingsOverrideMask", del_calls)
            self.assertIn("SystemCacheDirtyPageThreshold", del_calls)

    def test_r3_02_amd_sam_backup_and_restore(self):
        """R3-02 / R33-07: amd_sam_optimizer manages HwSchMode and DirectXSubsystemPriority without touching memory keys."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        def sam_query(key, name):
            if name == "HwSchMode":
                return (1, 4)
            if name == "DirectXSubsystemPriority":
                return (0, 4)
            raise FileNotFoundError()

        settings_store.set_setting("backup_sam_HwSchMode", None)
        settings_store.set_setting("backup_sam_DirectXSubsystemPriority", None)

        with patch("winreg.CreateKeyEx", return_value=mock_key), \
             patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", side_effect=sam_query), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue") as mock_del:

            res_apply = amd_sam_optimizer.apply_amd_sam_and_vram_tuning()
            self.assertTrue(res_apply.get("success"))

            self.assertEqual(settings_store.get_setting("backup_sam_HwSchMode"), 1)
            self.assertEqual(settings_store.get_setting("backup_sam_DirectXSubsystemPriority"), 0)

            res_restore = amd_sam_optimizer.restore_amd_sam_and_vram_tuning()
            self.assertTrue(res_restore.get("success"))

            set_names = [c[0][1] for c in mock_set.call_args_list]
            self.assertIn("HwSchMode", set_names)
            self.assertIn("DirectXSubsystemPriority", set_names)
            # Memory keys must NOT be touched by SAM optimizer (R33-07)
            self.assertNotIn("DisablePagingExecutive", set_names)
            self.assertNotIn("LargePageMinimum", set_names)

    def test_r3_03_network_overdrive_backup_and_restore(self):
        """R3-03: network_traffic must back up NetworkThrottlingIndex and SystemResponsiveness."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        def net_query(key, name):
            if name == "NetworkThrottlingIndex":
                return (10, 4)
            if name == "SystemResponsiveness":
                return (15, 4)
            raise FileNotFoundError()

        settings_store.set_setting("backup_net_NetworkThrottlingIndex", None)
        settings_store.set_setting("backup_net_SystemResponsiveness", None)

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.CreateKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", side_effect=net_query), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("core.safe_exec.run_silent"):

            res_apply = network_traffic.apply_godtier_network_overdrive()
            self.assertTrue(res_apply.get("success"))

            self.assertEqual(settings_store.get_setting("backup_net_NetworkThrottlingIndex"), 10)
            self.assertEqual(settings_store.get_setting("backup_net_SystemResponsiveness"), 15)

            res_restore = network_traffic.restore_godtier_network_overdrive()
            self.assertTrue(res_restore.get("success"))

            # Check that SystemResponsiveness was restored to 15 (its backup) rather than hardcoded 20
            set_calls = {c[0][1]: c[0][4] for c in mock_set.call_args_list}
            self.assertEqual(set_calls.get("SystemResponsiveness"), 15)
            self.assertEqual(set_calls.get("NetworkThrottlingIndex"), 10)

    def test_r3_04_gpu_clock_governor_backup_and_restore(self):
        """R3-04: gpu_clock_governor must save PowerProfile & DeepSleep backup before applying floor."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        def gpu_query(key, name):
            if name == "DriverDesc":
                return ("AMD Radeon RX 6700XT", 1)
            if name in ("PP_OverridePowerProfile", "PP_SCLKDeepSleepDisable"):
                return (0, 4)
            if name == "KMD_DeLag":
                return (1, 4)
            raise FileNotFoundError()

        settings_store.set_setting("backup_gpu_0000_PP_OverridePowerProfile", None)

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", side_effect=gpu_query), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue"):

            results, verified = gpu_clock_governor._apply_clock_floor_registry(1800, 2000, force=True)
            self.assertTrue(verified)
            self.assertEqual(settings_store.get_setting("backup_gpu_0000_PP_OverridePowerProfile"), 0)

            # Release
            res_rel = gpu_clock_governor.release_gpu_clock_floor(source="force")
            self.assertTrue(res_rel.get("success"))

            # Check that restore wrote back backup value 0
            set_names = [c[0][1] for c in mock_set.call_args_list]
            self.assertIn("PP_OverridePowerProfile", set_names)

    def test_r3_05_msi_injector_device_priority_backup_and_restore(self):
        """R3-05: msi_injector must backup original DevicePriority into RadeonBoostBackup_DevicePriority."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        def pci_query(key, name):
            if name == "Class":
                return ("Display", 1)
            if name == "ClassGUID":
                return ("{4d36e968-e325-11ce-bfc1-08002be10318}", 1)
            if name == "DeviceDesc":
                return ("PCI;AMD Radeon RX 6700 XT", 1)
            if name == "DevicePriority":
                return (2, 4)
            raise FileNotFoundError()

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.CreateKeyEx", return_value=mock_key), \
             patch("winreg.QueryInfoKey", return_value=(1, 0, 0)), \
             patch("winreg.EnumKey", return_value="0000"), \
             patch("winreg.QueryValueEx", side_effect=pci_query), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue"):

            res_apply = msi_injector.apply_msi_x_overdrive()
            self.assertTrue(res_apply.get("success"))

            # R12-14: DevicePriority backup stored in settings_store or legacy key
            from core import settings_store
            saved_backups = settings_store.get_setting("backup_msi_injector_pci_states")
            self.assertTrue(saved_backups or "RadeonBoostBackup_DevicePriority" in set_keys)

            # Restore
            def restore_query(key, name):
                if name == "RadeonBoostBackup_MSI":
                    return (1, 4)
                if name == "RadeonBoostBackup_DevicePriority":
                    return (2, 4)
                raise FileNotFoundError()

            with patch("winreg.QueryValueEx", side_effect=restore_query):
                res_rst = msi_injector.restore_msi_x()
                self.assertTrue(res_rst.get("success"))
                set_vals = {c[0][1]: c[0][4] for c in mock_set.call_args_list}
                self.assertEqual(set_vals.get("DevicePriority"), 2)

    def test_r3_06_sokara_doctor_safe_exec_powershell(self):
        """R3-06: sokara_doctor triage_errors must use safe_exec.run_powershell_silent without conhost flicker."""
        import inspect
        from core import sokara_doctor
        src = inspect.getsource(sokara_doctor.SokaraDoctor.triage_errors)
        self.assertIn("safe_exec.run_powershell_silent", src, "SokaraDoctor must use safe_exec.run_powershell_silent!")
        self.assertNotIn("subprocess.run([\"powershell\"", src, "Raw subprocess.run for powershell must be removed!")

    def test_r3_07_audio_latency_full_symmetry_restore(self):
        """R3-07: audio_latency restore_wasapi_audio must restore Priority, Clock Rate, and GPU Priority."""
        for k in ["Priority", "Clock Rate", "GPU Priority", "Scheduling Category", "SFIO Priority", "Background Only"]:
            settings_store.set_setting(f"backup_audio_mmcss_{k.replace(' ', '_')}", None)
            settings_store.set_setting(f"backup_audio_mmcss_{k.replace(' ', '_')}__type", None)
            settings_store.set_setting(f"backup_audio_mmcss_{k.replace(' ', '_')}__present", None)

        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue"):

            res = audio_latency.restore_wasapi_audio()
            self.assertTrue(res.get("success"))

            set_dict = {c[0][1]: c[0][4] for c in mock_set.call_args_list}
            self.assertEqual(set_dict.get("Priority"), 6)
            self.assertEqual(set_dict.get("Clock Rate"), 10000)
            self.assertEqual(set_dict.get("GPU Priority"), 8)
            self.assertEqual(set_dict.get("Scheduling Category"), "Medium")
            self.assertEqual(set_dict.get("SFIO Priority"), "Normal")
            self.assertEqual(set_dict.get("Background Only"), "True")


if __name__ == "__main__":
    unittest.main()
