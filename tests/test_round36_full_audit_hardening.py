"""
tests/test_round36_full_audit_hardening.py
Comprehensive Round 36 verification suite covering:
- Deep-copy journal defaults & IO priority recovery in session_journal
- 64-bit Win32 / NTAPI ctypes signatures (HMONITOR, HANDLE, RegisterHotKey, Timer/IO)
- Shutdown idempotency (_fast_teardown_once)
- Bounded caches & PID-reuse protection in ac_policy
- Batched journal writes & AC skip in dynamic_scheduler
- Hot-path optimizations (audio_latency no-op skip, streaming_zone single scan)
- Security & mutation gating (fast_zero_paging R12-12 default-safe, service suspender wuauserv exclusion, DirectFlip/MSI/Network gates, OpenKey NOT_PRESENT restore)
"""

import ctypes
from ctypes import wintypes
import copy
import os
import unittest
from unittest.mock import MagicMock, patch

from core import (
    ac_policy,
    audio_latency,
    dynamic_scheduler,
    dxgi_hardware_sync,
    fast_zero_paging,
    global_hotkeys,
    gpu_telemetry,
    hardware_present_engine,
    msi_injector,
    network_traffic,
    registry_backup,
    session_journal,
    settings_store,
    streaming_zone_verifier,
    timer_irq_lock,
    windows_service_suspender,
)


class TestRound36Hardening(unittest.TestCase):
    def tearDown(self):
        ac_policy.clear_all_ac_pids()
        settings_store.set_setting("tweak_allow_speculative_override", None)

    def test_ac_policy_provider_map_and_bounded_denied_cache_with_pid_reuse(self):
        self.assertIn("eaanticheat.gameservice.exe", ac_policy.EXACT_PROVIDER_MAP)
        self.assertIn("vgc.exe", ac_policy.EXACT_PROVIDER_MAP)
        self.assertIn("easyanticheat.exe", ac_policy.EXACT_PROVIDER_MAP)
        self.assertIn("battleye.exe", ac_policy.EXACT_PROVIDER_MAP)

        with patch("core.ac_policy.psutil.pid_exists", return_value=True), \
             patch("core.ac_policy.psutil.Process") as mock_proc:
            mock_proc.return_value.create_time.return_value = 100.0
            ac_policy.record_access_denied_pid(9001)
            self.assertTrue(ac_policy.is_pid_access_denied(9001))

            # Simulate PID reuse: same PID now created at t=250.0 -> cache must invalidate
            mock_proc.return_value.create_time.return_value = 250.0
            self.assertFalse(ac_policy.is_pid_access_denied(9001))

        # Verify bounded size (>256 triggers dead-PID pruning)
        with patch("core.ac_policy.psutil.pid_exists", return_value=False):
            with ac_policy._AC_PIDS_LOCK:
                for p in range(10000, 10265):
                    ac_policy._PERMANENT_DENIED_PIDS[p] = 1.0
            ac_policy.record_access_denied_pid(99999)
            self.assertLessEqual(len(ac_policy._PERMANENT_DENIED_PIDS), 2)

    def test_session_journal_deepcopy_and_io_priority_restore(self):
        with patch("core.session_journal.os.path.exists", return_value=False):
            j1 = session_journal.read_journal()
            j2 = session_journal.read_journal()
            j1["deprioritized_processes"].append({"pid": 1234, "name": "spotify.exe"})
            j1["rtss"]["touched_profiles"].append("C:\\dummy.cfg")
            self.assertEqual(j2["deprioritized_processes"], [])
            self.assertEqual(j2["rtss"]["touched_profiles"], [])
            self.assertEqual(session_journal.DEFAULT_JOURNAL["deprioritized_processes"], [])
            self.assertEqual(session_journal.DEFAULT_JOURNAL["rtss"]["touched_profiles"], [])

        # Verify reconcile_startup_recovery restores orig_io_prio when present
        mock_journal = copy.deepcopy(session_journal.DEFAULT_JOURNAL)
        mock_journal["dirty"] = True
        mock_journal["boot_id"] = session_journal._get_current_boot_id()
        mock_journal["deprioritized_processes"] = [
            {"pid": 4567, "name": "spotify.exe", "orig_nice": 32, "orig_io_prio": 2, "create_time": 0.0}
        ]
        mock_proc = MagicMock()
        mock_proc.name.return_value = "spotify.exe"
        mock_proc.create_time.return_value = 10.0
        with patch("core.session_journal.read_journal", return_value=mock_journal), \
             patch("core.session_journal.write_journal", return_value=True), \
             patch("core.session_journal.get_active_game_info", create=True), \
             patch("core.realtime_game_sentinel.get_active_game_info", return_value={"active": False}), \
             patch("core.session_journal.psutil.pid_exists", return_value=True), \
             patch("core.session_journal.psutil.Process", return_value=mock_proc), \
             patch("core.advanced_kernel.set_process_io_priority") as mock_set_io:
            res = session_journal.reconcile_startup_recovery()
            self.assertTrue(res.get("needed_recovery"))
            self.assertIn(4567, res.get("pids_reprioritized", []))
            mock_set_io.assert_any_call(4567, priority_level=2)

    def test_fast_zero_paging_default_safe_r12_12_and_opt_in(self):
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", side_effect=FileNotFoundError), \
             patch("winreg.SetValueEx") as mock_set:
            settings_store.set_setting("tweak_allow_speculative_override", False)
            res = fast_zero_paging.apply_fast_zero_paging_and_speculative_tuning()
            self.assertTrue(res.get("success"))
            written_names = [call[0][1] for call in mock_set.call_args_list]
            self.assertIn("SystemCacheDirtyPageThreshold", written_names)
            self.assertNotIn("FeatureSettingsOverride", written_names)
            self.assertNotIn("FeatureSettingsOverrideMask", written_names)

            mock_set.reset_mock()
            settings_store.set_setting("tweak_allow_speculative_override", True)
            res_opt = fast_zero_paging.apply_fast_zero_paging_and_speculative_tuning()
            self.assertTrue(res_opt.get("success"))
            written_opt = [call[0][1] for call in mock_set.call_args_list]
            self.assertIn("FeatureSettingsOverride", written_opt)
            self.assertIn("FeatureSettingsOverrideMask", written_opt)

    def test_windows_service_suspender_excludes_wuauserv(self):
        self.assertNotIn("wuauserv", windows_service_suspender.TARGET_HEAVY_SERVICES)
        with patch("core.safe_exec.run_silent") as mock_run:
            windows_service_suspender.suspend_heavy_windows_services()
            cmds = [c[0][0] for c in mock_run.call_args_list]
            self.assertFalse(any("wuauserv" in cmd for cmd in cmds))
            self.assertTrue(any("SysMain" in cmd for cmd in cmds))

    def test_ctypes_64bit_signatures_configured(self):
        if not hasattr(ctypes, "windll"):
            self.skipTest("Windows ctypes only")
        self.assertTrue(hasattr(timer_irq_lock, "_TIMER_LOCK"))
        self.assertTrue(callable(gpu_telemetry.close_gpu_telemetry))
        gpu_telemetry.close_gpu_telemetry()

        hotkeys_u32 = getattr(global_hotkeys, "user32", None)
        if hotkeys_u32 is not None:
            self.assertIsNotNone(hotkeys_u32.RegisterHotKey.argtypes)
            self.assertEqual(hotkeys_u32.RegisterHotKey.restype, wintypes.BOOL)

        sync = dxgi_hardware_sync.DxgiHardwareVBlankSync()
        with patch.object(sync, "close"), patch.object(sync, "_init_dxgi", return_value=False):
            sync.bind_to_monitor_of_window(hwnd=1234)
        self.assertEqual(ctypes.windll.user32.MonitorFromWindow.restype, wintypes.HMONITOR)

    def test_dynamic_scheduler_batch_journal_and_ac_skip(self):
        sched = dynamic_scheduler.ProActiveSchedulerWorker()
        mock_bg = MagicMock()
        mock_bg.info = {"pid": 5555, "name": "spotify.exe"}
        mock_bg.nice.return_value = 32
        mock_bg.create_time.return_value = 100.0
        mock_ac = MagicMock()
        mock_ac.info = {"pid": 6666, "name": "eaanticheat.gameservice.exe"}

        sched.active_game_name = "testgame.exe"
        with patch("core.dynamic_scheduler.psutil.process_iter", return_value=[mock_bg, mock_ac]), \
             patch("core.dynamic_scheduler.psutil.Process", return_value=mock_bg), \
             patch("core.dynamic_scheduler.psutil.pid_exists", return_value=True), \
             patch("core.affinity_arbiter.request_affinity", return_value=True), \
             patch("core.dynamic_scheduler.advanced_kernel.set_process_io_priority", return_value=True), \
             patch("core.session_journal.record_deprioritized_processes_batch") as mock_batch:
            sched._apply_dynamic_priorities()
            self.assertEqual(mock_batch.call_count, 1)
            records = mock_batch.call_args[0][0]
            pids = [r["pid"] for r in records]
            self.assertIn(5555, pids)
            self.assertNotIn(6666, pids)

    def test_audio_latency_noop_skips_arbiter_when_already_pinned(self):
        mock_proc = MagicMock()
        mock_proc.info = {"pid": 7777, "name": "audiodg.exe"}
        mock_proc.pid = 7777
        mock_proc.name.return_value = "audiodg.exe"
        mock_proc.cpu_affinity.return_value = [14, 15]
        mock_proc.nice.return_value = audio_latency.psutil.HIGH_PRIORITY_CLASS

        audio_latency._CACHED_AUDIO_PIDS.clear()
        audio_latency._AUDIO_SCAN_TS = 0.0

        with patch("core.audio_latency.psutil.process_iter", return_value=[mock_proc]), \
             patch("core.audio_latency.psutil.Process", return_value=mock_proc), \
             patch("core.audio_latency.psutil.cpu_count", return_value=16), \
             patch("core.affinity_arbiter.get_affinity_status", return_value={"requester": "audio_sanctuary", "cpus": [14, 15]}), \
             patch("core.affinity_arbiter.request_affinity") as mock_req:
            audio_latency.enforce_audio_sanctuary_cores()
            mock_req.assert_not_called()

    def test_streaming_zone_single_scan_reuse(self):
        passed_procs = {8888: {"name": "obs64.exe", "is_camera": False}}
        mock_proc = MagicMock()
        mock_proc.cpu_affinity.return_value = [8, 9, 10, 11, 12, 13]
        with patch("core.streaming_zone_verifier.psutil.process_iter") as mock_iter, \
             patch("core.streaming_zone_verifier.psutil.Process", return_value=mock_proc), \
             patch("core.affinity_arbiter.request_affinity", return_value=True):
            streaming_zone_verifier.enforce_streaming_zone_assignments(streaming_procs=passed_procs)
            mock_iter.assert_not_called()

    def test_production_mutation_gates_block_unauthorized_caller(self):
        import sys
        with patch("core._env.is_test_environment", return_value=False), \
             patch.object(sys, "_rb_app_process", False, create=True), \
             patch.object(sys, "_rb_mutex", None, create=True), \
             patch.object(sys, "_rb_mutation_authorized", False, create=True):
            res_df = hardware_present_engine.enforce_process_directflip_preferences(r"C:\Games\Test\test.exe")
            self.assertFalse(res_df.get("success"))
            res_df_r = hardware_present_engine.restore_process_directflip_preferences(r"C:\Games\Test\test.exe")
            self.assertFalse(res_df_r.get("success"))
            res_msi = msi_injector.apply_msi_x_overdrive()
            self.assertFalse(res_msi.get("success"))
            res_net = network_traffic.apply_godtier_network_overdrive()
            self.assertFalse(res_net.get("success"))

    def test_registry_backup_not_present_uses_openkey_no_empty_subkey_creation(self):
        settings_store.set_setting("test_r36_not_present_key", "NOT_PRESENT")
        with patch("winreg.OpenKey", side_effect=FileNotFoundError) as mock_open, \
             patch("winreg.CreateKeyEx") as mock_create:
            registry_backup.safe_registry_restore(
                "test_r36_not_present_key",
                registry_backup.winreg.HKEY_CURRENT_USER,
                r"Software\SokaraNonExistentTestKey",
                "DummyVal",
                subsystem="TEST_R36",
            )
            mock_open.assert_called_once()
            mock_create.assert_not_called()
        self.assertIsNone(settings_store.get_setting("test_r36_not_present_key"))

    def test_main_fast_teardown_once_is_idempotent(self):
        import main as app_main
        with patch.object(app_main, "_TEARDOWN_DONE", False), \
             patch("main.fast_teardown") as mock_td:
            app_main._fast_teardown_once()
            app_main._fast_teardown_once()
            self.assertEqual(mock_td.call_count, 1)

    def test_radeonboost_spec_excludes_nonexistent_mini_overlay_original(self):
        spec_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "RadeonBoost.spec")
        with open(spec_path, "r", encoding="utf-8") as f:
            spec_text = f.read()
        self.assertNotIn("ui.mini_overlay_original", spec_text)


if __name__ == "__main__":
    unittest.main()
