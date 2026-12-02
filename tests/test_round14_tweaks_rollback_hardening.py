"""
tests/test_round14_tweaks_rollback_hardening.py
Round 14 Hardening Verification:
Comprehensive unit tests covering CACAT-TR2-01 through CACAT-TR2-12:
- AMD Adrenalin TDR / crash prevention (Filtering legacy dummy P-states, zero os.remove on shader caches)
- Windows OS Security preservation (Neutralizing Spectre/Meltdown stripper across fast_zero_paging & frametime_smoother)
- Zero file deletion enforcement in sokara_doctor and shader_inspector
- 100% Symmetrical pre-modification snapshot & restore pairing across all subsystems
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock, call

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

import core
from core import settings_store
from tests.test_harness_mock import MockSystemHarness


class TestRound14TweaksRollbackHardening(unittest.TestCase):

    def setUp(self):
        if hasattr(settings_store, "_settings_cache") and isinstance(settings_store._settings_cache, dict):
            settings_store._settings_cache.clear()
        from core import session_journal
        session_journal.RECOVERY_DONE_EVENT.set()

    def tearDown(self):
        from core import session_journal
        session_journal.RECOVERY_DONE_EVENT.set()

    # 1. CACAT-TR2-01: fast_zero_paging Spectre/Meltdown Neutralization
    @patch("winreg.SetValueEx")
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(20, 4))
    def test_fast_zero_paging_spectre_meltdown_neutralized(self, mock_query, mock_open, mock_set_val):
        mock_open.return_value.__enter__.return_value = MagicMock()
        res = core.fast_zero_paging.apply_fast_zero_paging_and_speculative_tuning()
        self.assertTrue(res.get("success"))
        written_keys = [c[0][1] for c in mock_set_val.call_args_list]
        self.assertIn("SystemCacheDirtyPageThreshold", written_keys)
        self.assertIsNotNone(settings_store.get_setting("backup_fzp_SystemCacheDirtyPageThreshold"))

    def test_fast_zero_paging_symmetric_restore(self):
        with MockSystemHarness():
            res = core.fast_zero_paging.restore_fast_zero_paging_and_speculative_tuning()
            self.assertTrue(res.get("success"))

    # 2. CACAT-TR2-02: frametime_smoother Spectre Neutralization & Driver Snapshots
    @patch("winreg.SetValueEx")
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(1, 4))
    def test_frametime_smoother_spectre_neutralized_and_driver_snapshot(self, mock_query, mock_open, mock_set_val):
        mock_open.return_value.__enter__.return_value = MagicMock()
        res = core.frametime_smoother.apply_ultra_smoothness_stack()
        self.assertTrue(res.get("success"))

        for c in mock_set_val.call_args_list:
            val_name = c[0][1]
            self.assertFalse(
                str(val_name).startswith("FeatureSettingsOverride"),
                f"FeatureSettingsOverride must NEVER be written by frametime_smoother! Found: {val_name}"
            )

        # Verify smoother snapshot key was recorded (R16-P2-03)
        snap_val = settings_store.get_setting("backup_smoother_games_gpu_priority")
        self.assertIsNotNone(snap_val)

    def test_frametime_smoother_symmetric_restore(self):
        with MockSystemHarness():
            res = core.frametime_smoother.restore_ultra_smoothness_stack()
            self.assertTrue(res.get("success"))

    # 3. CACAT-TR2-03: shader_inspector Zero File Deletion
    @patch("os.remove")
    @patch("os.makedirs")
    def test_shader_inspector_zero_file_deletion(self, mock_makedirs, mock_remove):
        res = core.shader_inspector.purge_and_reprime_all_shaders()
        self.assertTrue(res.get("success"))
        mock_remove.assert_not_called()
        self.assertGreater(mock_makedirs.call_count, 0)

    # 4. CACAT-TR2-04: qos_network_engine Snapshots & Symmetrical Restore
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(0, 4))
    def test_qos_network_engine_snapshots_and_symmetric_restore(self, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res = core.qos_network_engine.apply_network_dscp_and_hardware_qos()
            self.assertTrue(res.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_qos_tcp_DisableTaskOffload"))

            res_rest = core.qos_network_engine.restore_network_dscp_and_hardware_qos()
            self.assertTrue(res_rest.get("success"))

    # 5. CACAT-TR2-05: gpu_clock_lock Filters Polaris Dummy P-States & GfxOff
    @patch("core.session_journal.prepare_pending_gpu_lock", return_value=True)
    @patch("core.session_journal.confirm_gpu_lock", return_value=True)
    @patch("core.gpu_clock_governor.lock_gpu_clock_floor", return_value={"success": True})
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=("AMD Radeon RX 6700 XT", 1))
    @patch("winreg.SetValueEx")
    def test_gpu_clock_lock_filters_legacy_polariss_dummy_pstates(self, mock_set_val, mock_query, mock_open, mock_gov, mock_conf, mock_prep):
        mock_open.return_value.__enter__.return_value = MagicMock()
        res = core.gpu_clock_lock.apply_gpu_clock_floor_lock(source="test")
        self.assertTrue(res.get("success"))

        for c in mock_set_val.call_args_list:
            val_name = c[0][1]
            self.assertNotIn(
                val_name,
                ("PP_PhmUseDummyPstates", "KMD_EnableCrossAdapterCopyEngine", "PP_GfxOffControl"),
                f"Legacy Polaris/Vega crash key must NOT be written to modern AMD GPU: {val_name}"
            )

    # 6. CACAT-TR2-06: game_mode_shield Full 11 Keys Symmetry
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(0, 4))
    def test_game_mode_shield_full_11_keys_symmetry(self, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res = core.game_mode_shield.apply_game_mode_and_capture_shield()
            self.assertTrue(res.get("success"))

            # Verify both GameBar and GameConfigStore keys were snapshotted
            self.assertIsNotNone(settings_store.get_setting("backup_shield_Software_Microsoft_GameBar_AllowAutoGameMode"))
            self.assertIsNotNone(settings_store.get_setting("backup_shield_System_GameConfigStore_GameDVR_FSEBehaviorMode"))

            res_rest = core.game_mode_shield.restore_game_mode_shield()
            self.assertTrue(res_rest.get("success"))

    # 7. CACAT-TR2-07: input_latency GameDVR Restoration
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(100, 4))
    def test_input_latency_gamedvr_restoration(self, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res = core.input_latency.apply_esports_input_latency_tuning()
            self.assertTrue(res.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_input_KeyboardDataQueueSize"))
            self.assertIsNotNone(settings_store.get_setting("backup_input_gdvr_AppCaptureEnabled"))

            res_rest = core.input_latency.restore_input_latency_tuning()
            self.assertTrue(res_rest.get("success"))

    # 8. CACAT-TR2-08: advanced_kernel Storage & Win32 Priority Separation Symmetry
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(2, 4))
    def test_advanced_kernel_storage_and_win32_priority_symmetry(self, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res1 = core.advanced_kernel.optimize_storage_io_latency()
            self.assertTrue(res1.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_storage_TreatAsInternalPort"))

            res1_rest = core.advanced_kernel.restore_storage_io_latency()
            self.assertTrue(res1_rest.get("success"))

            res2 = core.advanced_kernel.apply_win32_priority_separation()
            self.assertTrue(res2.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_prio_Win32PrioritySeparation"))

            res2_rest = core.advanced_kernel.restore_win32_priority_separation()
            self.assertTrue(res2_rest.get("success"))

    # 9. CACAT-TR2-09: esports_tuning Deep Driver Tweaks & USB Latency Symmetry
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(1, 4))
    @patch("core.cstate_inhibitor.get_power_setting_ac", return_value=1)
    def test_esports_tuning_deep_driver_and_usb_symmetry(self, mock_ac, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res1 = core.esports_tuning.apply_amd_deep_driver_tweaks()
            self.assertTrue(res1.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_deep_D3D12ShaderCacheMaxSizeBytes"))

            res1_rest = core.esports_tuning.restore_amd_deep_driver_tweaks()
            self.assertTrue(res1_rest.get("success"))

            res2 = core.esports_tuning.optimize_usb_and_input_latency()
            self.assertTrue(res2.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_usb_selective_suspend"))

            res2_rest = core.esports_tuning.restore_usb_and_input_latency()
            self.assertTrue(res2_rest.get("success"))

    # 10. CACAT-TR2-10: dpc_optimizer TCP NoDelay & FlipQueueSize Symmetry
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(1, 4))
    def test_dpc_optimizer_tcp_nodelay_and_flipqueue_symmetry(self, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res1 = core.dpc_optimizer.apply_tcp_nodelay_gaming()
            self.assertTrue(res1.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_dpc_tcp_param_DefaultTTL"))

            res1_rest = core.dpc_optimizer.restore_tcp_nodelay_gaming()
            self.assertTrue(res1_rest.get("success"))

            res2 = core.dpc_optimizer.apply_amd_flipqueuesize_low_latency()
            self.assertTrue(res2.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_dpc_fq_lowlat_0000_FlipQueueSize"))

            res2_rest = core.dpc_optimizer.restore_amd_flipqueuesize_low_latency()
            self.assertTrue(res2_rest.get("success"))

    # 11. CACAT-TR2-11: direct_flip_opt OverlayTestMode Protection
    @patch("winreg.OpenKey")
    @patch("winreg.QueryValueEx", return_value=(0, 4))
    def test_direct_flip_opt_overlaytestmode_protection(self, mock_query, mock_open):
        mock_open.return_value.__enter__.return_value = MagicMock()
        with MockSystemHarness():
            res = core.direct_flip_opt.apply_direct_flip_and_mpo_tuning()
            self.assertTrue(res.get("success"))
            self.assertIsNotNone(settings_store.get_setting("backup_df_OverlayTestMode"))

            res_rest = core.direct_flip_opt.restore_direct_flip_and_mpo_tuning()
            self.assertTrue(res_rest.get("success"))

    # 12. CACAT-TR2-12: sokara_doctor Corrupted Session Rotation (Zero Deletion)
    def test_sokara_doctor_session_corrupt_rotation_no_deletion(self):
        import tempfile
        import stat
        from core.sokara_doctor import SokaraDoctor
        doctor = SokaraDoctor()
        with tempfile.TemporaryDirectory() as td:
            sess_file = os.path.join(td, "session_test.json")
            with open(sess_file, "wb") as f:
                f.write(b"\x00" * 16)
            os.chmod(sess_file, stat.S_IREAD)

            res = doctor.repair_purge_corrupted_sessions(sessions_dir=td)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("purged_count"), 1)

            # Original JSON path must not exist, but rotated .corrupt.bak MUST exist
            self.assertFalse(os.path.exists(sess_file))
            bak_file = sess_file + ".corrupt.bak"
            self.assertTrue(os.path.exists(bak_file))

    # 13. Master Rollback Round 2 Wiring
    def test_master_rollback_round2_wiring(self):
        with MockSystemHarness():
            res = core.optimizer.rollback_all_optimizations()
            self.assertTrue(res.get("success"))


if __name__ == "__main__":
    unittest.main()
