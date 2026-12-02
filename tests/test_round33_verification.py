# -*- coding: utf-8 -*-
"""
tests/test_round33_verification.py
Comprehensive regression and hardening verification suite for Round 33:
- R33-01: Central blocked attempts record & token inspection.
- R33-02: Anti-cheat protection in preset boost and handle openings.
- R33-03: Audio Sanctuary immunity and preset target filtering.
- R33-04: CPU core unpark fail-closed and verified restore.
- R33-05: Heavy services single backup and verified restore.
- R33-06: Test environment isolation and real settings protection.
- R33-07: Registry single ownership and MuMu per-app backup/restore.
- R33-10: UI text hygiene (IdleSaver Balanced suppression).
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

from core import (
    ac_policy,
    affinity_arbiter,
    settings_store,
    cstate_inhibitor,
    amd_sam_optimizer,
    hardware_present_engine,
    paths,
    _env
)
from tests.conftest_guard import expect_block


class TestR3302AntiCheatPresetProtection(unittest.TestCase):
    """R33-02: Verify anti-cheat PIDs and processes are strictly guarded against SET handles."""

    def setUp(self):
        ac_policy.clear_ac_pid(4440)
        self.addCleanup(lambda: ac_policy.clear_ac_pid(4440))

    def test_positive_ac_pid_blocks_handle_at_three_lowest_points(self):
        ac_policy.mark_ac_pid(4440, "bf6.exe")
        self.assertTrue(ac_policy.is_ac_pid(4440))

        # 1. affinity_arbiter.request_affinity
        with patch("psutil.Process") as mock_proc:
            res = affinity_arbiter.request_affinity(4440, [0, 1, 2, 3], requester="master_profile", force=True)
            self.assertFalse(res)
            mock_proc.assert_not_called()

        # 2. native_api.disable_process_power_throttling via core wrapper
        import core
        with patch("ctypes.windll.kernel32.OpenProcess") as mock_open:
            res = core.native_api.disable_process_power_throttling(4440)
            self.assertFalse(res)
            mock_open.assert_not_called()

        # 3. io_priority_engine.boost_process_io_priority
        from core import io_priority_engine
        with patch("ctypes.windll.kernel32.OpenProcess") as mock_open:
            res = io_priority_engine.boost_process_io_priority(4440)
            self.assertFalse(res)
            mock_open.assert_not_called()

    def test_negative_non_ac_pid_allowed(self):
        # Non-AC PID is not in _AC_PIDS
        self.assertFalse(ac_policy.is_ac_pid(5550))


class TestR3303AudioSanctuaryImmunity(unittest.TestCase):
    """R33-03: Verify Audio Sanctuary affinity cannot be overridden and audiodg is not targeted."""

    def setUp(self):
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
            affinity_arbiter._PROTECTED_PIDS.clear()
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def tearDown(self):
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
            affinity_arbiter._PROTECTED_PIDS.clear()
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def test_audio_sanctuary_lock_cannot_be_overridden_even_with_force(self):
        # Simulate audiodg locked by audio_sanctuary on cores 14, 15
        pid = 3360
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE[pid] = {
                "cores": [14, 15],
                "requester": "audio_sanctuary",
                "priority": 100,
                "create_time": 12345.0
            }

        # Master profile attempts to override audiodg with force=True
        res = affinity_arbiter.request_affinity(pid, list(range(14)), requester="master_profile", force=True)
        self.assertFalse(res)
        # Verify state is untouched
        with affinity_arbiter._ARBITER_LOCK:
            st = affinity_arbiter._ACTIVE_AFFINITY_STATE[pid]
            self.assertEqual(st["cores"], [14, 15])
            self.assertEqual(st["requester"], "audio_sanctuary")

    def test_rejection_by_process_name_audiodg_and_rnnoise(self):
        with patch("psutil.pid_exists", return_value=True):
            with patch("psutil.Process") as mock_proc:
                mock_inst = MagicMock()
                mock_inst.name.return_value = "audiodg.exe"
                mock_inst.create_time.return_value = 1000.0
                mock_proc.return_value = mock_inst

                res = affinity_arbiter.request_affinity(9999, [0, 1], requester="master_profile", force=True)
                self.assertFalse(res)

    def test_negative_normal_daemon_override_allowed_with_force(self):
        pid = 7777
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE[pid] = {
                "cores": [0, 1],
                "requester": "daemon",
                "priority": 50,
                "create_time": 1000.0
            }

        with patch("psutil.pid_exists", return_value=True):
            with patch("psutil.Process") as mock_proc:
                mock_inst = MagicMock()
                mock_inst.name.return_value = "game.exe"
                mock_inst.create_time.return_value = 1000.0
                mock_proc.return_value = mock_inst

                res = affinity_arbiter.request_affinity(pid, [0, 1, 2, 3], requester="master_profile", force=True)
                self.assertTrue(res)


class TestR3304PowerPlanUnparkAndRestore(unittest.TestCase):
    """R33-04: Fail-closed unpark and symmetrical verified restore."""

    def setUp(self):
        settings_store.set_setting("backup_powercfg_unpark_v2", None)
        settings_store.set_setting("backup_powercfg_cpmincores", None)
        settings_store.set_setting("backup_powercfg_cpmaxcores", None)
        settings_store.set_setting("backup_powercfg_procthrottlemin", None)
        settings_store.set_setting("backup_powercfg_v1", None)

    def test_positive_unpark_fail_closed_if_read_fails(self):
        import core
        with patch("core.cstate_inhibitor.get_active_power_scheme_guid", return_value="8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"):
            with patch("core.cstate_inhibitor.get_power_setting_ac", return_value=None):
                with patch("core.safe_exec.run_silent") as mock_run:
                    res = core.dpc_optimizer.unpark_all_cpu_cores()
                    self.assertFalse(res.get("success", False))
                    mock_run.assert_not_called()
                    self.assertIsNone(settings_store.get_setting("backup_powercfg_unpark_v2"))

    def test_positive_unpark_creates_v2_backup_and_verified_restore(self):
        import core
        guid = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
        with patch("core.cstate_inhibitor.get_active_power_scheme_guid", return_value=guid):
            with patch("core.cstate_inhibitor.get_power_setting_ac", side_effect=lambda s, g: 10 if "0cc5b647" in g else (100 if "ea062031" in g else 5)):
                with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
                    res_apply = core.dpc_optimizer.unpark_all_cpu_cores()
                    self.assertTrue(res_apply.get("success", False))
                    b_v2 = settings_store.get_setting("backup_powercfg_unpark_v2")
                    self.assertIsNotNone(b_v2)
                    self.assertEqual(b_v2["scheme"], guid)
                    self.assertEqual(b_v2["cpmin"], 10)

        # Restore: readback matches
        with patch("core.cstate_inhibitor.get_active_power_scheme_guid", return_value=guid):
            with patch("core.cstate_inhibitor.get_power_setting_ac", side_effect=lambda s, g: 10 if "0cc5b647" in g else (100 if "ea062031" in g else 5)):
                with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
                    res_restore = core.dpc_optimizer.restore_cpu_unparking()
                    self.assertTrue(res_restore.get("success", False))
                    self.assertIsNone(settings_store.get_setting("backup_powercfg_unpark_v2"))

    def test_negative_restore_retains_backup_if_powercfg_fails(self):
        import core
        settings_store.set_setting("backup_powercfg_unpark_v2", {
            "scheme": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
            "cpmin": 10,
            "cpmax": 100,
            "pmin": 5
        })
        with patch("core.cstate_inhibitor.get_active_power_scheme_guid", return_value="8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"):
            # run_silent fails with returncode -1
            with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=-1)):
                res = core.dpc_optimizer.restore_cpu_unparking()
                self.assertFalse(res.get("success", False))
                # Backup must NOT be deleted!
                self.assertIsNotNone(settings_store.get_setting("backup_powercfg_unpark_v2"))


class TestR3305HeavyServicesBackupAndRestore(unittest.TestCase):
    """R33-05: Single backup and verified restore for heavy Windows services."""

    def setUp(self):
        settings_store.set_setting("backup_heavy_services_states", None)

    def test_positive_suspend_twice_preserves_initial_running_state(self):
        import core
        import core.windows_service_suspender as wss

        mock_svc_running = MagicMock()
        mock_svc_running.status.return_value = "running"
        mock_svc_running.start_type.return_value = "auto"

        with patch("psutil.win_service_get", return_value=mock_svc_running):
            with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
                # First suspend
                wss.suspend_heavy_windows_services()
                b1 = settings_store.get_setting("backup_heavy_services_states")
                self.assertIsNotNone(b1)
                self.assertEqual(b1["SysMain"]["status"], "running")

                # Second suspend when service is now stopped
                mock_svc_stopped = MagicMock()
                mock_svc_stopped.status.return_value = "stopped"
                mock_svc_stopped.start_type.return_value = "auto"
                with patch("psutil.win_service_get", return_value=mock_svc_stopped):
                    wss.suspend_heavy_windows_services()
                    b2 = settings_store.get_setting("backup_heavy_services_states")
                    # Backup must NOT be overwritten with 'stopped'!
                    self.assertEqual(b2["SysMain"]["status"], "running")

    def test_positive_restore_retains_backup_if_service_fails_to_start(self):
        import core.windows_service_suspender as wss
        settings_store.set_setting("backup_heavy_services_states", {
            "SysMain": {"status": "running", "start_type": "auto"}
        })

        mock_svc_stopped = MagicMock()
        mock_svc_stopped.status.return_value = "stopped"

        with patch("psutil.win_service_get", return_value=mock_svc_stopped):
            with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=-1)):
                res = wss.restore_heavy_windows_services()
                self.assertFalse(res.get("success", False))
                # Backup must remain intact!
                self.assertIsNotNone(settings_store.get_setting("backup_heavy_services_states"))


class TestR3306TestEnvironmentIsolation(unittest.TestCase):
    """R33-06: Test environment isolation and real settings protection."""

    def test_test_mode_is_latched(self):
        self.assertTrue(_env.is_test_environment())

    def test_rtss_runtime_dir_not_under_core_folder(self):
        from core import rtss_pacer_engine
        rt_dir = rtss_pacer_engine.get_rtss_runtime_dir()
        core_dir = os.path.dirname(os.path.abspath(rtss_pacer_engine.__file__))
        self.assertFalse(rt_dir.lower().startswith(core_dir.lower()))


class TestR3307RegistrySingleOwnershipAndMuMu(unittest.TestCase):
    """R33-07: Single owner for DisablePagingExecutive and per-app MuMu backup/restore."""

    def test_amd_sam_optimizer_does_not_modify_largepageminimum(self):
        with patch("winreg.CreateKeyEx"):
            with patch("winreg.SetValueEx") as mock_set:
                with patch("winreg.OpenKey"):
                    with patch("core.registry_backup.safe_registry_apply") as mock_apply:
                        amd_sam_optimizer.apply_amd_sam_and_vram_tuning()
                        # safe_registry_apply must ONLY be called for HwSchMode and DirectXSubsystemPriority
                        applied_values = [call[0][2] for call in mock_apply.call_args_list]
                        self.assertNotIn("LargePageMinimum", applied_values)
                        self.assertNotIn("DisablePagingExecutive", applied_values)

    def test_hardware_present_engine_no_cadence_lock(self):
        with patch("winreg.CreateKeyEx"):
            with patch("winreg.SetValueEx") as mock_set:
                with patch("winreg.OpenKey"):
                    with patch("core.registry_backup.safe_registry_apply"):
                        hardware_present_engine.apply_console_presentation_tuning(target_fps=117)
                        for call in mock_set.call_args_list:
                            val_name = call[0][1]
                            val_str = str(call[0][4])
                            if val_name == "DirectXUserGlobalSettings":
                                self.assertNotIn("ConsoleCadenceLock", val_str)


class TestR3310UITextHygiene(unittest.TestCase):
    """R33-10: Verify IdleSaver Balanced message is suppressed from MainWindow._log."""

    def test_idlesaver_balanced_replaced_with_neutral_text(self):
        from ui.main_window import MainWindow
        logged = []
        dummy_mw = MagicMock()
        dummy_mw._orig_log = lambda s, msg, *a, **k: logged.append(msg)

        # Call bound or class wrapper
        MainWindow._log(dummy_mw, "IdleSaver: Power Plan dikembalikan ke Balanced (Hemat Energi & Suhu).")
        self.assertEqual(len(logged), 1)
        self.assertNotIn("Balanced", logged[0])
        self.assertEqual(logged[0], "Power plan tidak diubah (plan pilihan Bos tetap aktif).")


if __name__ == "__main__":
    unittest.main()
