"""
tests/test_tweaks_and_rollback.py
Comprehensive unit and integration tests verifying application, atomic rollback,
idempotency, and complete safety of all optimizations and tweaks.
"""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from tests.test_harness_mock import MockSystemHarness
from core import optimizer, settings_store, tweak_verifier

TEST_TIER = "slow"


class TestTweaksAndRollback(unittest.TestCase):

    def test_rollback_all_optimizations_safe_harness(self):
        """Verify master rollback executes cleanly under MockSystemHarness."""
        with MockSystemHarness():
            res = optimizer.rollback_all_optimizations()
            self.assertIsInstance(res, dict)
            self.assertIn("success", res)
            self.assertTrue(res.get("success", False))

    def test_rollback_all_optimizations_atomic_settings_reset(self):
        """Verify master rollback atomically resets all tweak keys and active flags in settings_store."""
        with MockSystemHarness():
            # Dirty the settings store with active tweaks and profile flags
            settings_store.set_setting("tweak_usb_opt", True)
            settings_store.set_setting("tweak_gpu_clock", True)
            settings_store.set_setting("tweak_mpo_disable", True)
            settings_store.set_setting("tweak_amd_sam", True)
            settings_store.set_setting("game_desktop_enabled", True)
            settings_store.set_setting("frame_pacer_enabled", True)
            settings_store.set_setting("frame_pacer_target_fps", 144)

            # Assert settings were marked dirty
            self.assertTrue(settings_store.get_setting("tweak_usb_opt"))
            self.assertTrue(settings_store.get_setting("game_desktop_enabled"))
            self.assertTrue(settings_store.get_setting("frame_pacer_enabled"))

            # Execute master atomic rollback
            res = optimizer.rollback_all_optimizations()
            self.assertTrue(res.get("success", False))

            # Verify all tweak keys and flags were cleanly normalized to False/0
            self.assertFalse(settings_store.get_setting("tweak_usb_opt"))
            self.assertFalse(settings_store.get_setting("tweak_gpu_clock"))
            self.assertFalse(settings_store.get_setting("tweak_mpo_disable"))
            self.assertFalse(settings_store.get_setting("tweak_amd_sam"))
            self.assertFalse(settings_store.get_setting("game_desktop_enabled"))
            self.assertFalse(settings_store.get_setting("frame_pacer_enabled"))
            self.assertEqual(settings_store.get_setting("frame_pacer_target_fps"), 0)

    def test_rollback_all_optimizations_idempotency(self):
        """Verify calling master rollback repeatedly in succession causes zero errors or side effects."""
        with MockSystemHarness():
            for i in range(3):
                res = optimizer.rollback_all_optimizations()
                self.assertIsInstance(res, dict)
                self.assertTrue(res.get("success", False), f"Rollback cycle {i+1} failed")

    def test_individual_tweak_apply_and_restore_cycles(self):
        """Verify each tweak apply and restore subroutine functions cleanly and safely."""
        tweak_pairs = [
            ("apply_esports_input_latency_tuning", "restore_esports_input_latency_tuning"),
            ("apply_direct_flip_and_mpo_tuning", "restore_direct_flip_and_mpo_tuning"),
            ("apply_amd_deep_driver_tweaks", "restore_amd_deep_driver_tweaks"),
            ("apply_cstate_sleep_inhibitor", "restore_power_plan_balanced"),
            ("apply_network_dscp_and_hardware_qos", "restore_network_dscp_and_hardware_qos"),
            ("apply_fast_zero_paging_and_speculative_tuning", "restore_fast_zero_paging_and_speculative_tuning"),
            ("apply_gpu_clock_floor_lock", "restore_manual_gpu_floor_lock"),
            ("apply_esports_network_stack", "restore_esports_network_stack"),
            ("apply_amd_sam_and_vram_tuning", "restore_amd_sam_and_vram_tuning"),
            ("apply_wasapi_low_latency_audio", "restore_wasapi_audio"),
            ("apply_storage_io_latency_optimization", "restore_storage_io_latency"),
            ("apply_gpu_irq_pinning", "restore_gpu_irq_affinity"),
            ("apply_game_mode_and_capture_shield", "restore_game_mode_shield"),
            ("apply_amd_tessellation_cap", "restore_amd_tessellation"),
        ]

        def fake_enum_key(key, idx):
            if idx == 0:
                return "0000"
            raise OSError("No more keys")

        with MockSystemHarness(), \
             patch("winreg.EnumKey", side_effect=fake_enum_key), \
             patch("core.advanced_kernel._get_gpu_pci_instance_id", return_value="PCI\\VEN_1002&DEV_73DF\\00"):
            for apply_func_name, restore_func_name in tweak_pairs:
                apply_fn = getattr(optimizer, apply_func_name, None)
                restore_fn = getattr(optimizer, restore_func_name, None)
                self.assertIsNotNone(apply_fn, f"Missing {apply_func_name}")
                self.assertIsNotNone(restore_fn, f"Missing {restore_func_name}")

                apply_res = apply_fn()
                self.assertIsInstance(apply_res, dict, f"{apply_func_name} did not return dict")
                self.assertTrue(apply_res.get("success", False), f"{apply_func_name} reported failure: {apply_res}")

                restore_res = restore_fn()
                self.assertIsInstance(restore_res, dict, f"{restore_func_name} did not return dict")
                self.assertTrue(restore_res.get("success", False), f"{restore_func_name} reported failure: {restore_res}")

    def test_preset_profiles_apply_and_rollback(self):
        """Verify all major preset profiles apply cleanly and can be rolled back atomically."""
        presets = [
            "apply_gaming_mode",
            "apply_normal_mode",
            "apply_eco_saving_mode",
            "apply_competitive_esports_profile",
            "apply_streamer_balanced_profile",
            "apply_aaa_cinematic_profile",
        ]

        with MockSystemHarness():
            for preset in presets:
                preset_fn = getattr(optimizer, preset, None)
                self.assertIsNotNone(preset_fn, f"Missing {preset}")

                res = preset_fn()
                self.assertIsInstance(res, dict)
                self.assertTrue(res.get("success", False), f"{preset} failed")

                rb = optimizer.rollback_all_optimizations()
                self.assertTrue(rb.get("success", False), f"Rollback after {preset} failed")

    def test_browser_immunity_shield_during_tweak_execution(self):
        """Verify browsers (Chrome, Edge, etc.) are strictly shielded from termination during tweak operations."""
        with MockSystemHarness():
            with patch("core.optimizer.psutil.process_iter") as mock_iter:
                # Mock running processes including Chrome, Edge, and background bloat
                mock_chrome = MagicMock()
                mock_chrome.name.return_value = "chrome.exe"
                mock_chrome.pid = 1111

                mock_edge = MagicMock()
                mock_edge.name.return_value = "msedge.exe"
                mock_edge.pid = 2222

                mock_bloat = MagicMock()
                mock_bloat.name.return_value = "OneDrive.exe"
                mock_bloat.pid = 3333

                mock_iter.return_value = [mock_chrome, mock_edge, mock_bloat]

                # Ensure get_running_non_essential_processes never returns Chrome or Edge
                non_essential = optimizer.get_running_non_essential_processes()
                pids = [p["pid"] for p in non_essential]

                self.assertNotIn(1111, pids, "chrome.exe was marked as non-essential!")
                self.assertNotIn(2222, pids, "msedge.exe was marked as non-essential!")

                # Ensure kill_processes_by_pid refuses to kill chrome.exe or msedge.exe
                kill_res = optimizer.kill_processes_by_pid([1111, 2222])
                self.assertEqual(kill_res.get("killed_count", 0), 0)

    def test_tweak_verifier_full_registry_integrity(self):
        """Verify tweak verifier inspects all 21 verification items without errors."""
        mock_proc = MagicMock(returncode=0, stdout="test_output", stderr="")
        with patch("core.safe_exec.run_silent", return_value=mock_proc), \
             patch("core.safe_exec.run_powershell_silent", return_value=mock_proc):
            res = tweak_verifier.verify_all_tweak_states()
        self.assertIsInstance(res, dict)
        self.assertGreaterEqual(len(res), 20)
        for key, info in res.items():
            self.assertIn("active", info, f"Tweak {key} missing 'active' status")
            self.assertIn("detail", info, f"Tweak {key} missing 'detail' status")
            self.assertIsInstance(info["active"], bool)
            self.assertIsInstance(info["detail"], str)


if __name__ == "__main__":
    unittest.main()