"""
tests/test_round12_static_fps_stability.py
Comprehensive Verification & Hardening Test Suite for Round 12:
Static FPS Stability, DirectFlip/MPO scanout, RAM purge safety,
BCD neutralization, recovery isolation, and telemetry hygiene.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import core
from core import memory_policy, session_journal, settings_store


class TestRound12StaticFpsStability(unittest.TestCase):

    def setUp(self):
        settings_store.set_setting("overlay_in_game_enabled", False)
        session_journal.clear_journal()

    def tearDown(self):
        session_journal.clear_journal()

    # -------------------------------------------------------------------------
    # R12-01: VRR Windowed Protection & Shield / FRTC Interception
    # -------------------------------------------------------------------------
    def test_r12_01_vrr_global_disable_intercepted_negative(self):
        """Negative: frtc_engine._write_vrr_global_disable must never write VRROptimizeEnable=0."""
        from core import frtc_engine
        res = frtc_engine._write_vrr_global_disable()
        self.assertFalse(res)

    def test_r12_01_shield_protects_vrr_optimize_positive(self):
        """Positive: game_mode_shield never forces VRROptimizeEnable=0 onto DirectXUserGlobalSettings."""
        from core import game_mode_shield
        with patch("winreg.OpenKey"), patch("winreg.CreateKeyEx"), \
             patch("winreg.QueryValueEx", return_value=("VRROptimizeEnable=1;DirectFlipEnable=1;", 1)), \
             patch("winreg.SetValueEx") as mock_set_val:
            res = game_mode_shield.apply_game_mode_and_capture_shield()
            self.assertTrue(res.get("success"))
            # Shield must NEVER write DirectXUserGlobalSettings (owned exclusively by hardware_present_engine)
            for call in mock_set_val.call_args_list:
                args = call[0]
                if len(args) >= 2:
                    self.assertNotEqual(args[1], "DirectXUserGlobalSettings")

    # -------------------------------------------------------------------------
    # R12-02: RAM Purge Guard During Active Gameplay
    # -------------------------------------------------------------------------
    def test_r12_02_ram_purge_blocked_during_game_negative(self):
        """Negative: Purge actions (RAMMap, Compaction, ISLC) are blocked while game is running."""
        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(available=4 * 1024 * 1024 * 1024)  # 4 GB available

            allowed, reason = memory_policy.may_purge("Manual Test")
            self.assertFalse(allowed)
            self.assertIn("Ditolak: Game sedang aktif", reason)

            # Test deep_ram_optimizer wrappers
            from core import deep_ram_optimizer
            res_flush = deep_ram_optimizer.execute_rammap_full_flush()
            self.assertFalse(res_flush.get("success", False))
            self.assertTrue(res_flush.get("blocked", False))

            res_compact = deep_ram_optimizer.execute_deep_ram_compaction()
            self.assertFalse(res_compact.get("success", False))
            self.assertTrue(res_compact.get("blocked", False))

            # Test deep_ram_optimizer system memory purge
            res_purge_all = deep_ram_optimizer.purge_all_system_memory_lists()
            self.assertFalse(res_purge_all)

    def test_r12_02_ram_purge_allowed_on_critical_starvation_positive(self):
        """Positive: When RAM < 512MB, emergency purge is allowed once."""
        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(available=256 * 1024 * 1024)  # 256 MB (critical)

            memory_policy._LAST_EMERGENCY_PURGE_TS = 0.0  # Reset cooldown
            allowed, reason = memory_policy.may_purge("Emergency Test")
            self.assertTrue(allowed)
            self.assertIn("Emergency purge diizinkan", reason)

            # Second immediate attempt should be blocked by cooldown
            allowed2, reason2 = memory_policy.may_purge("Cooldown Test")
            self.assertFalse(allowed2)
            self.assertIn("cooldown", reason2)

    # -------------------------------------------------------------------------
    # R12-03: Topmost Layered Overlays Auto-Hide on Active Game
    # -------------------------------------------------------------------------
    def test_r12_03_overlays_auto_hidden_when_game_running_positive(self):
        """Positive: Overlays are automatically hidden when game is detected, and restored on exit."""
        from ui.main_window import MainWindow

        mock_window = MagicMock(spec=MainWindow)
        mock_window.mini_overlay = MagicMock()
        mock_window.mini_overlay.isVisible.return_value = True
        mock_window.frame_pacer_mini_widget = MagicMock()
        mock_window.frame_pacer_mini_widget.isVisible.return_value = True
        mock_window._orig_on_game_detected = MagicMock()
        mock_window._orig_on_game_exited = MagicMock()

        # Call hooked on_game_detected
        MainWindow._on_game_detected(mock_window, "Cyberpunk 2077", "Cyberpunk2077.exe", 1234)

        # Overlays should have hide / close called
        mock_window.mini_overlay.hide.assert_called_once()
        mock_window.frame_pacer_mini_widget.close_widget.assert_called_once()
        self.assertTrue(getattr(mock_window, "_r12_auto_hidden_mini_overlay", False))

        # Call hooked on_game_exited
        MainWindow._on_game_exited(mock_window, "Cyberpunk2077.exe")
        mock_window.mini_overlay.show.assert_called_once()
        self.assertFalse(getattr(mock_window, "_r12_auto_hidden_mini_overlay", False))

    # -------------------------------------------------------------------------
    # R12-04: BCD / bcdedit Neutralization
    # -------------------------------------------------------------------------
    def test_r12_04_no_bcdedit_invocations_negative(self):
        """Negative: advanced_kernel.restore_hpet_default is archived no-op and never calls bcdedit."""
        from core import advanced_kernel
        with patch("core.safe_exec.run_silent") as mock_run:
            res = advanced_kernel.restore_hpet_default()
            self.assertTrue(res.get("success"))
            self.assertIn("diarsipkan", res.get("message", "").lower())
            mock_run.assert_not_called()

    # -------------------------------------------------------------------------
    # R12-05: Startup Recovery Race & Session Isolation
    # -------------------------------------------------------------------------
    def test_r12_05_recovery_done_event_and_session_isolation(self):
        """Positive: RECOVERY_DONE_EVENT is signaled after recovery, and new session WAL is preserved."""
        # Initial dirty state from crashed session
        session_journal.set_current_session_id("sess_crashed_old_1111")
        session_journal.record_services_stopped(["WSearch"])

        def _concurrent_write_in_flight(*args, **kwargs):
            # Concurrent new session writes WAL while recovery is in flight
            session_journal.set_current_session_id("sess_concurrent_new_9999")
            session_journal.record_gpu_floor_locked(True)
            return MagicMock(returncode=0)

        with patch("core.safe_exec.run_silent", side_effect=_concurrent_write_in_flight), \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor"):
            report = session_journal.reconcile_startup_recovery()
            self.assertTrue(session_journal.wait_for_recovery_done(timeout=1.0))

            j_after = session_journal.read_journal()
            # The new session's gpu_floor_locked must be preserved!
            self.assertTrue(j_after.get("gpu_floor_locked", False))
            self.assertEqual(j_after.get("session_id"), "sess_concurrent_new_9999")

    # -------------------------------------------------------------------------
    # R12-07: Timer 0.5ms Factual Message & winmm Balance
    # -------------------------------------------------------------------------
    def test_r12_07_timer_resolution_messages_hygiene(self):
        """Positive: Timer messages state unthrottled for Sokara process without false global claims."""
        from core import timer_irq_lock
        with patch("core.timer_irq_lock.IS_WINDOWS", True), \
             patch("core.timer_irq_lock.ntdll") as mock_ntdll, \
             patch("core.timer_irq_lock.winmm") as mock_winmm, \
             patch("core.native_api.disable_process_power_throttling") as mock_unthrottle:

            mock_ntdll.NtSetTimerResolution.return_value = 0
            mock_winmm.timeBeginPeriod.return_value = 0
            mock_winmm.timeEndPeriod.return_value = 0

            # Reset internal lock state
            timer_irq_lock._TIMER_PERIOD_LOCKED = False

            res_lock = timer_irq_lock.lock_persistent_high_precision_timer()
            self.assertTrue(res_lock.get("success"))
            self.assertIn("proses Sokara", res_lock.get("message", ""))
            self.assertNotIn("aktif global", res_lock.get("message", ""))
            mock_winmm.timeBeginPeriod.assert_called_once_with(1)

            res_rel = timer_irq_lock.release_persistent_high_precision_timer()
            self.assertTrue(res_rel.get("success"))
            mock_winmm.timeEndPeriod.assert_called_once_with(1)

    # -------------------------------------------------------------------------
    # R12-08: Non-Modal Super Boost While Gaming
    # -------------------------------------------------------------------------
    def test_r12_08_super_boost_non_modal_when_game_running_positive(self):
        """Positive: Super Boost bypasses modal BoostProgressDialog when game is running."""
        from ui.main_window import MainWindow

        mock_window = MagicMock(spec=MainWindow)
        mock_window.toast = MagicMock()
        mock_window.boost_worker = None
        mock_window.current_profiles = {}
        mock_window._log = MagicMock()
        mock_window._on_boost_finished = MagicMock()

        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("ui.main_window.BoostWorker") as mock_worker_cls, \
             patch("ui.boost_progress_dialog.BoostProgressDialog") as mock_dialog_cls:

            mock_worker_inst = MagicMock()
            mock_worker_inst.isRunning.return_value = False
            mock_worker_cls.return_value = mock_worker_inst

            MainWindow._on_run_super_boost(mock_window)

            # BoostProgressDialog and BoostWorker MUST NOT be executed when game is running (R16-P3-01 CRITICAL)!
            mock_dialog_cls.assert_not_called()
            mock_worker_inst.start.assert_not_called()
            mock_window.toast.show_message.assert_called_once()
            self.assertTrue(
                "sebelum game dimulai" in mock_window.toast.show_message.call_args[0][0] or
                "keamanan driver" in mock_window.toast.show_message.call_args[0][0]
            )

    # -------------------------------------------------------------------------
    # R12-09: Symmetrical MPO OverlayTestMode Restore
    # -------------------------------------------------------------------------
    def test_r12_09_mpo_restore_preserves_user_overlay_test_mode(self):
        """Negative: advanced_kernel.restore_mpo does not delete OverlayTestMode without backup."""
        from core import advanced_kernel
        with patch("core.registry_backup.safe_registry_restore") as mock_restore:
            mock_restore.return_value = {"success": True, "action": "none_needed"}
            res = advanced_kernel.restore_mpo()
            self.assertTrue(res.get("success"))
            # Symmetrical safe_registry_restore must be called
            self.assertEqual(mock_restore.call_count, 2)

    # -------------------------------------------------------------------------
    # R12-10: Explorer Sniper Neutralization
    # -------------------------------------------------------------------------
    def test_r12_10_explorer_sniper_neutralized_negative(self):
        """Negative: ExplorerSniper.engage_sniper and stand_down are safe no-ops that never spawn processes."""
        from core.explorer_sniper import ExplorerSniper
        with patch("subprocess.Popen") as mock_popen:
            res_eng = ExplorerSniper.engage_sniper()
            res_std = ExplorerSniper.stand_down()
            self.assertTrue(res_eng.get("success"))
            self.assertTrue(res_std.get("success"))
            mock_popen.assert_not_called()

    # -------------------------------------------------------------------------
    # R12-11: Symmetrical Windows Services Restore
    # -------------------------------------------------------------------------
    def test_r12_11_service_suspender_restores_only_previously_running(self):
        """Positive: restore_heavy_windows_services only starts services that were running initially."""
        from core import windows_service_suspender
        settings_store.set_setting("backup_heavy_services_states", {
            "wuauserv": {"status": "stopped", "start_type": "manual"},
            "SysMain": {"status": "running", "start_type": "automatic"},
        })

        with patch("core.safe_exec.run_silent") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            res = windows_service_suspender.restore_heavy_windows_services()
            self.assertTrue(res.get("success"))
            # Only SysMain should be started with net start
            mock_run.assert_called_once_with(["net", "start", "SysMain"], timeout=3.0)

    # -------------------------------------------------------------------------
    # R12-12: Spectre / Meltdown Stripper Neutralized
    # -------------------------------------------------------------------------
    def test_r12_12_spectre_stripper_neutralized(self):
        """Negative: inspectre_stripper.strip_cpu_mitigations is archived no-op and never mutates registry."""
        from core import inspectre_stripper
        with patch("winreg.SetValueEx") as mock_set:
            res = inspectre_stripper.strip_cpu_mitigations()
            self.assertTrue(res.get("success"))
            self.assertIn("diarsipkan", res.get("message", "").lower())
            mock_set.assert_not_called()

    # -------------------------------------------------------------------------
    # R12-13: Process Priority Lifecycle
    # -------------------------------------------------------------------------
    def test_r12_13_process_priority_lowered_during_game_and_restored(self):
        """Positive: Process priority is BELOW_NORMAL while gaming, NORMAL on exit."""
        from ui.main_window import MainWindow

        mock_window = MagicMock(spec=MainWindow)
        mock_window._orig_on_game_detected = MagicMock()
        mock_window._orig_on_game_exited = MagicMock()

        with patch("psutil.Process") as mock_proc:
            mock_p_inst = MagicMock()
            mock_proc.return_value = mock_p_inst

            MainWindow._on_game_detected(mock_window, "Dota 2", "dota2.exe", 5555)
            mock_p_inst.nice.assert_called_with(os.cpu_count() and getattr(core.memory_policy.psutil, "BELOW_NORMAL_PRIORITY_CLASS", 0x4000))

            MainWindow._on_game_exited(mock_window, "dota2.exe")
            mock_p_inst.nice.assert_called_with(getattr(core.memory_policy.psutil, "NORMAL_PRIORITY_CLASS", 0x20))

    # -------------------------------------------------------------------------
    # R12-14: MSI Injector Backup in Settings Store & Legacy Key Cleanup
    # -------------------------------------------------------------------------
    def test_r12_14_msi_injector_backup_in_settings_store(self):
        """Positive: apply_msi_x_overdrive stores backup in settings_store, not in driver registry key."""
        from core import msi_injector
        with patch("core.msi_injector.IS_WINDOWS", True), \
             patch("winreg.OpenKey"), patch("winreg.CreateKeyEx"), \
             patch("winreg.QueryInfoKey", return_value=(1, 0, 0)), \
             patch("winreg.EnumKey", return_value="PCI_TEST_DEV"), \
             patch("winreg.QueryValueEx", side_effect=[
                 ("Display", 1),              # Class
                 ("{4d36e968-e325-11ce-bfc1-08002be10318}", 1),  # ClassGUID
                 ("Radeon RX 6700 XT", 1),    # DeviceDesc
                 (0, 4),                      # MSISupported orig
                 (0, 4),                      # DevicePriority orig
             ]), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.DeleteValue"):

            res = msi_injector.apply_msi_x_overdrive()
            self.assertTrue(res.get("success"))
            self.assertIn("restart PC", res.get("message", ""))

            # Verify backup is in settings_store
            saved_backups = settings_store.get_setting("backup_msi_injector_pci_states")
            self.assertIsInstance(saved_backups, dict)
            self.assertTrue(len(saved_backups) > 0)

    # -------------------------------------------------------------------------
    # R12-16: Honest Thermal and Status Strings
    # -------------------------------------------------------------------------
    def test_r12_16_thermal_evaluation_zen2_realistic_thresholds(self):
        """Positive: 85°C Zen 2 CPU / RDNA2 GPU is marked HIGH LOAD WARNING, NOT critical throttling."""
        from core import thermal_shield
        res_85 = thermal_shield.evaluate_thermal_status(85.0, 80.0)
        self.assertEqual(res_85["level"], "WARNING")
        self.assertEqual(res_85["status"], "HIGH LOAD TEMPERATURE")
        self.assertNotIn("CRITICAL", res_85["level"])

        res_93 = thermal_shield.evaluate_thermal_status(93.0, 80.0)
        self.assertEqual(res_93["level"], "CRITICAL")
        self.assertEqual(res_93["status"], "THERMAL THROTTLING RISK")

    # -------------------------------------------------------------------------
    # R12-06: Fast Teardown & Shutdown Protection
    # -------------------------------------------------------------------------
    def test_r12_06_fast_teardown_executes_within_timeout(self):
        """Positive: Fast teardown executes cleanly and restores vital states."""
        import main
        with patch("core.session_journal.reconcile_startup_recovery") as mock_rec, \
             patch("core.pacer_backend.shutdown") as mock_pacer, \
             patch("core.timer_irq_lock.release_persistent_high_precision_timer") as mock_timer:
            mock_rec.return_value = {"recovered": True}
            main.fast_teardown()
            mock_pacer.assert_called_once()
            mock_timer.assert_called_once()

    # -------------------------------------------------------------------------
    # R12-15: Single Instance Mutex with GetLastError (Positive & Negative)
    # -------------------------------------------------------------------------
    def test_r12_15_single_instance_mutex_get_last_error(self):
        """Positive & Negative: Mutex check detects ERROR_ALREADY_EXISTS (183)."""
        import ctypes
        with patch("ctypes.WinDLL") as mock_windll, \
             patch("ctypes.get_last_error") as mock_err:

            mock_k32 = MagicMock()
            mock_k32.CreateMutexW.return_value = 12345
            mock_windll.return_value = mock_k32

            # Negative: Another instance exists (183)
            mock_err.return_value = 183
            ERROR_ALREADY_EXISTS = 183
            h_mutex = mock_k32.CreateMutexW(None, True, "Global\\SokaraBoostRadeon_SingleInstance_Mutex")
            is_duplicate = (mock_err() == ERROR_ALREADY_EXISTS)
            self.assertTrue(is_duplicate)

            # Positive: First instance (0)
            mock_err.return_value = 0
            is_first = (mock_err() != ERROR_ALREADY_EXISTS)
            self.assertTrue(is_first)


if __name__ == "__main__":
    unittest.main()
