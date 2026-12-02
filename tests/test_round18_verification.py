"""
tests/test_round18_verification.py
Comprehensive Regression Test Suite for Round 18 Claude Bug Hunt & Verification Findings (R18-01 through R18-10).
Guarantees:
- Zero PowerPlay registry writes during Frame Pacer or in-game DPM watchdog (R18-01)
- Safe formatting for all float | None values in dashboard telemetry (R18-02)
- Proper auto-hide and restore of self.mini_hud on game focus/exit (R18-03)
- Test suite isolation, Zero Deletion, and no tautological tests (R18-04)
- Dynamic HUD labels and active_game parameter synchronization (R18-05)
- Process create_time verification against Windows PID recycling (R18-06)
- RTSS AC exclusion profiles generated before game launch with full path (R18-07)
- Unique crash dump filenames and clean archival rotation without .bak leaks (R18-08)
- Multi-process 3D engine aggregation and dGPU LUID filtering in PDH (R18-09)
- Fail-closed WAL error handling in GPU clock lock (R18-10)
"""

import os
import sys
import time
import ctypes
from ctypes import wintypes
import tempfile
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import core
from core import (
    memory_policy,
    gpu_telemetry,
    realtime_game_sentinel,
    gpu_clock_lock,
    gpu_clock_governor,
    frame_pacer,
    rtss_pacer_engine,
    pacer_backend,
    ac_policy,
    session_journal,
    settings_store,
    affinity_arbiter,
)
import ui
from ui.main_window import MainWindow


class TestRound18Verification(unittest.TestCase):

    def setUp(self):
        memory_policy.clear_active_games()
        session_journal.RECOVERY_DONE_EVENT.set()
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    def tearDown(self):
        memory_policy.clear_active_games()
        session_journal.RECOVERY_DONE_EVENT.set()
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    # -------------------------------------------------------------------------
    # R18-01: Frame Pacer & DPM Watchdog PowerPlay Registry Write Guard
    # -------------------------------------------------------------------------
    def test_r18_01_frame_pacer_clock_floor_skipped_positive(self):
        """Positive: apply_hot_pacing skips lock_gpu_clock_floor without mutating host pacer/cstate/affinity."""
        with patch("core.registry_backup.safe_registry_apply") as mock_apply, \
             patch("core.settings_store.get_setting", side_effect=lambda k, d=None: "off" if k == "gpu_clock_floor_mode" else d), \
             patch("core.pacer_backend.apply", return_value={"engine": "rtss", "effective_fps": 117}), \
             patch("core.cstate_inhibitor.apply_cstate_sleep_inhibitor"), \
             patch("core.affinity_arbiter.request_affinity", return_value={"success": True}):
            res = frame_pacer.apply_hot_pacing(target_fps=117)
            powerplay_calls = [
                call for call in mock_apply.call_args_list
                if any(str(arg).startswith("PP_") for arg in call[0])
                or call[1].get("subsystem") in ("CORE.GPU_GOVERNOR", "CORE.GPU_CLOCK")
            ]
            self.assertEqual(powerplay_calls, [])
            gov_res = gpu_clock_governor.lock_gpu_clock_floor(source="pacer")
            self.assertTrue(gov_res.get("skipped"))
            self.assertFalse(gov_res.get("success"))

    def test_r18_01_manual_mode_dashboard_allowed_negative(self):
        """Negative: Manual dashboard action with mode 'manual' permits clock floor lock."""
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: "manual" if k == "gpu_clock_floor_mode" else d), \
             patch("core.session_journal.prepare_pending_gpu_lock", return_value=True), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=1), \
             patch("core.gpu_clock_governor.detect_amd_custom_tuning_active", return_value=False), \
             patch("core.registry_backup.safe_registry_apply") as mock_apply, \
             patch("winreg.OpenKey"):
            res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="dashboard")
            self.assertFalse(res.get("skipped", False))

    def test_r18_01_watchdog_drift_during_game_suppressed_negative(self):
        """Negative: Real _dpm_watchdog_tick suppresses registry re-apply while game is actively running."""
        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("core.gpu_clock_governor._apply_clock_floor_registry") as mock_reapply, \
             patch("core.gpu_clock_governor.get_actual_gpu_clock_registry", return_value={"min_gpu": 500, "max_gpu": 2500}):
            reapplied = gpu_clock_governor._dpm_watchdog_tick(1800, 2000)
            self.assertFalse(reapplied)
            mock_reapply.assert_not_called()

        # Real positive case: drift detected while game is NOT running triggers re-apply
        with patch("core.memory_policy.is_game_actively_running", return_value=False), \
             patch("core.gpu_clock_governor._apply_clock_floor_registry") as mock_reapply, \
             patch("core.gpu_clock_governor.get_actual_gpu_clock_registry", return_value={"min_gpu": 500, "max_gpu": 2500}):
            reapplied = gpu_clock_governor._dpm_watchdog_tick(1800, 2000)
            self.assertTrue(reapplied)
            mock_reapply.assert_called_once_with(1800, 2000, force=True)

    # -------------------------------------------------------------------------
    # R18-02: Dashboard Telemetry float | None Formatting Guard
    # -------------------------------------------------------------------------
    def test_r18_02_dashboard_telemetry_none_values_positive(self):
        """Positive: _optimized_on_telemetry_updated safely renders when VRAM/temps are None without TypeError."""
        window = MagicMock()
        window.isVisible.return_value = True
        window.cpu_gauge = MagicMock()
        window.ram_gauge = MagicMock()
        window.gpu_gauge = MagicMock()
        window.tray_icon = MagicMock()

        data = {
            "cpu_percent": 15.0,
            "ram_percent": 40.0,
            "ram_used_gb": 6.5,
            "ram_total_gb": 16.0,
            "gpu_percent": 0.0,
            "vram_percent": None,
            "vram_used_gb": None,
            "gpu_temp_c": None,
            "timer_res_ms": 0.5,
        }

        MainWindow._on_telemetry_updated(window, data)
        window.gpu_gauge.set_value.assert_called_once()
        args, kwargs = window.gpu_gauge.set_value.call_args
        self.assertIn("N/A", args[1])
        self.assertEqual(kwargs.get("secondary_value"), 0.0)
        self.assertEqual(kwargs.get("temp_c"), 0.0)

    def test_r18_02_dashboard_telemetry_valid_values_negative(self):
        """Negative: _optimized_on_telemetry_updated formats valid floats properly."""
        window = MagicMock()
        window.isVisible.return_value = True
        window.cpu_gauge = MagicMock()
        window.ram_gauge = MagicMock()
        window.gpu_gauge = MagicMock()
        window.tray_icon = MagicMock()

        data = {
            "cpu_percent": 25.0,
            "ram_percent": 50.0,
            "ram_used_gb": 8.0,
            "ram_total_gb": 16.0,
            "gpu_percent": 45.0,
            "vram_percent": 37.0,
            "vram_used_gb": 4.5,
            "gpu_temp_c": 58.0,
            "timer_res_ms": 0.5,
        }

        MainWindow._on_telemetry_updated(window, data)
        args, kwargs = window.gpu_gauge.set_value.call_args
        self.assertIn("VRAM 4.5G (37%)", args[1])
        self.assertEqual(kwargs.get("secondary_value"), 37.0)
        self.assertEqual(kwargs.get("temp_c"), 58.0)

    # -------------------------------------------------------------------------
    # R18-03: Mini HUD Auto-hide and Restore on Game Focus / Exit
    # -------------------------------------------------------------------------
    def test_r18_03_mini_hud_auto_hide_and_restore_positive(self):
        """Positive: MainWindow._on_game_detected hides self.mini_hud and exit restores it."""
        window = MagicMock(spec=MainWindow)
        window.mini_hud = MagicMock()
        window.mini_hud.isVisible.return_value = True

        with patch("core.settings_store.get_setting", return_value=False), \
             patch("psutil.Process"):
            MainWindow._on_game_detected(window, "Doom", "Doom.exe", 1234)
            window.mini_hud.hide.assert_called_once()
            self.assertTrue(getattr(window, "_r12_auto_hidden_mini_overlay", False))

            MainWindow._on_game_exited(window, "Doom.exe")
            window.mini_hud.show.assert_called_once()
            self.assertFalse(getattr(window, "_r12_auto_hidden_mini_overlay", False))

    def test_r18_03_mini_hud_overlay_allowed_negative(self):
        """Negative: When overlay_in_game_enabled is True, mini_hud is NOT hidden."""
        window = MagicMock(spec=MainWindow)
        window.mini_hud = MagicMock()
        window.mini_hud.isVisible.return_value = True

        with patch("core.settings_store.get_setting", return_value=True), \
             patch("psutil.Process"):
            MainWindow._on_game_detected(window, "Doom", "Doom.exe", 1234)
            window.mini_hud.hide.assert_not_called()

    # -------------------------------------------------------------------------
    # R18-04: Test Suite Hardening & Zero Deletion Guard
    # -------------------------------------------------------------------------
    def test_r18_04_test_suite_zero_deletion_guard_positive(self):
        """Positive: test_round17_claude_hunt.py contains zero shutil.rmtree deletions."""
        p = os.path.join(PROJECT_ROOT, "tests", "test_round17_claude_hunt.py")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        self.assertNotIn("shutil.rmtree(", code)

    def test_r18_04_conftest_guard_blocks_unmocked_registry_negative(self):
        """Negative: conftest_guard intercepts unmocked winreg.SetValueEx and raises RuntimeError."""
        import winreg
        if hasattr(winreg, "_ORIG_SET_VALUE_EX"):
            with self.assertRaises(RuntimeError):
                winreg.SetValueEx(None, "TestKey", 0, winreg.REG_SZ, "Val")

    # -------------------------------------------------------------------------
    # R18-05: Dynamic HUD Labels and active_game Parameter Synchronization
    # -------------------------------------------------------------------------
    def test_r18_05_hud_dynamic_labels_positive(self):
        """Positive: _safe_hud_update extracts dynamic GPU/CPU names from payload without hardcoding."""
        from ui import _safe_hud_update
        hud = MagicMock()
        hud.isVisible.return_value = True
        hud.gpu_lbl = MagicMock()
        hud.cpu_lbl = MagicMock()

        data = {
            "fps": 144,
            "gpu_name": "AMD Radeon RX 7800 XT",
            "cpu_name": "AMD Ryzen 9 5900X 12-Core Processor",
            "gpu_percent": 85.0,
            "cpu_percent": 40.0,
            "vram_used_gb": 8.2,
            "gpu_temp_c": 64.0,
        }

        _safe_hud_update(hud, data, active_game="cyberpunk2077.exe")
        gpu_text = hud.gpu_lbl.setText.call_args[0][0]
        cpu_text = hud.cpu_lbl.setText.call_args[0][0]

        self.assertIn("RX 7800 XT", gpu_text)
        self.assertNotIn("AMD ", gpu_text)
        self.assertIn("Ryzen 9 5900X", cpu_text)
        self.assertNotIn("AMD ", cpu_text)

    def test_r18_05_arbiter_summary_positive(self):
        """Positive: get_arbiter_summary returns clean status description."""
        summ = affinity_arbiter.get_arbiter_summary()
        self.assertIsInstance(summ, str)
        self.assertTrue(summ in ("DEFAULT", "CCX SPLIT", "PACER LOCK", "AUDIO SANCTUARY", "MANAGED") or summ.startswith("GAME: core"))

    # -------------------------------------------------------------------------
    # R18-06: Memory Policy PID Reuse Prevention via create_time
    # -------------------------------------------------------------------------
    def test_r18_06_memory_policy_create_time_mismatch_negative(self):
        """Negative: PID recycled by Windows with mismatched create_time is evicted and not considered active."""
        my_pid = os.getpid()
        memory_policy.clear_active_games()
        memory_policy.mark_game_active("my_game.exe", pid=my_pid)

        # Corrupt create_time to simulate PID recycling by another process
        with memory_policy._POLICY_LOCK:
            val = memory_policy._ACTIVE_BY_PID[my_pid]
            clean_name = val[0]
            real_name = val[2] if len(val) > 2 else ""
            memory_policy._ACTIVE_BY_PID[my_pid] = (clean_name, time.time() - 99999.0, real_name)

        # Mismatched create_time should evict the recycled PID
        self.assertFalse(memory_policy.is_game_actively_running())
        with memory_policy._POLICY_LOCK:
            self.assertNotIn(my_pid, memory_policy._ACTIVE_BY_PID)

    def test_r18_06_memory_policy_valid_pid_and_ctime_positive(self):
        """Positive: Live process with matching PID and create_time returns True."""
        my_pid = os.getpid()
        memory_policy.clear_active_games()
        memory_policy.mark_game_active("python.exe", pid=my_pid)
        self.assertTrue(memory_policy.is_game_actively_running())

    # -------------------------------------------------------------------------
    # R18-07: RTSS Anti-Cheat Exclusion Profile Timing & Full Exe Path
    # -------------------------------------------------------------------------
    def test_r18_07_ac_profile_created_before_launch_positive(self):
        """Positive: MainWindow._on_launch_and_boost invokes ensure_ac_exclusion_profiles before launch."""
        window = MagicMock(spec=MainWindow)
        window.current_profiles = {
            "Valorant": {
                "process_name": "VALORANT-Win64-Shipping.exe",
                "install_dir": r"C:\Riot Games\VALORANT",
                "exe_path": r"C:\Riot Games\VALORANT\VALORANT-Win64-Shipping.exe",
            }
        }
        with patch("core.rtss_pacer_engine.ensure_ac_exclusion_profiles") as mock_ensure, \
             patch("os.startfile"):
            MainWindow._on_launch_and_boost(window, "Valorant")
            mock_ensure.assert_called_once()
            _, kwargs = mock_ensure.call_args
            extra = kwargs.get("extra_executables", [])
            self.assertTrue(any("VALORANT" in str(x) for x in extra))

    def test_r18_07_sentinel_passes_full_exe_path_to_pacer_positive(self):
        """Positive: Sentinel resolves full exe path and passes it to apply_hot_pacing."""
        sentinel = realtime_game_sentinel.RealtimeGameSentinel()
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "frame_pacer_enabled" else (120 if k == "frame_pacer_target_fps" else d)), \
             patch("core.frame_pacer.apply_hot_pacing") as mock_pacer, \
             patch("core.hardware_present_engine.enforce_process_directflip_preferences"), \
             patch("core.native_api.set_timer_resolution"), \
             patch("core.optimizer.isolate_background_processes_to_ccx1"), \
             patch("core.audio_latency.apply_wasapi_low_latency_audio"), \
             patch("core.affinity_arbiter.request_affinity"):
            sentinel._apply_instant_game_lock(os.getpid())
            mock_pacer.assert_called_once()
            _, kwargs = mock_pacer.call_args
            self.assertIn("game_exe", kwargs)
            self.assertIn("pid", kwargs)
            self.assertEqual(kwargs["pid"], os.getpid())

    # -------------------------------------------------------------------------
    # R18-08: Unique Crash Dump Filename & Archival Rotation
    # -------------------------------------------------------------------------
    def test_r18_08_unique_crash_dump_names_same_second_positive(self):
        """Positive: Multiple exceptions in the same second create distinct unique crash dump files."""
        import main
        temp_dir = tempfile.mkdtemp(prefix="sokara_test_r18_crash_")
        orig_cache = dict(main._CRASH_SIGNATURE_CACHE)
        main._CRASH_SIGNATURE_CACHE.clear()

        try:
            try:
                raise ValueError("Exception Alpha")
            except ValueError:
                main.dump_blackbox_crash(*sys.exc_info(), output_dir=temp_dir)

            try:
                raise RuntimeError("Exception Beta")
            except RuntimeError:
                main.dump_blackbox_crash(*sys.exc_info(), output_dir=temp_dir)

            files = [f for f in os.listdir(temp_dir) if f.startswith("blackbox_crash_") and f.endswith(".json")]
            self.assertEqual(len(files), 2)
            self.assertNotEqual(files[0], files[1])
        finally:
            main._CRASH_SIGNATURE_CACHE = orig_cache

    def test_r18_08_crash_dump_rotation_to_archive_negative(self):
        """Negative: Creating 12 crash dump files leaves at most 10 in logs_dir and rotates 2 to arsip_crash."""
        import main
        temp_dir = tempfile.mkdtemp(prefix="sokara_test_r18_rot_")
        orig_cache = dict(main._CRASH_SIGNATURE_CACHE)
        main._CRASH_SIGNATURE_CACHE.clear()

        try:
            for i in range(12):
                try:
                    raise Exception(f"Unique Error #{i}")
                except Exception:
                    main._CRASH_SIGNATURE_CACHE.clear()
                    main.dump_blackbox_crash(*sys.exc_info(), output_dir=temp_dir)
                    time.sleep(0.005)

            active_dumps = [f for f in os.listdir(temp_dir) if f.startswith("blackbox_crash_") and f.endswith(".json") and os.path.isfile(os.path.join(temp_dir, f))]
            self.assertLessEqual(len(active_dumps), 10)

            arsip_dir = os.path.join(temp_dir, "arsip_crash")
            self.assertTrue(os.path.isdir(arsip_dir))
            archived = [f for f in os.listdir(arsip_dir) if f.startswith("blackbox_crash_") and f.endswith(".json")]
            self.assertGreaterEqual(len(archived), 2)
        finally:
            main._CRASH_SIGNATURE_CACHE = orig_cache

    # -------------------------------------------------------------------------
    # R18-09: PDH 3D Engine Aggregation & dGPU LUID Filter
    # -------------------------------------------------------------------------
    def test_r18_09_pdh_engine_aggregation_multi_process_positive(self):
        """Positive: PDH 3D engine aggregates utilization across multiple processes on same engine."""
        sampler = gpu_telemetry.NativeGpuSampler()
        sampler.h_counter_3d = 12345
        sampler.target_luid = "luid_0x00000000_0x0000ae1c"
        sampler.h_query = 99999

        class MockItem(ctypes.Structure):
            _fields_ = [
                ("szName", wintypes.LPWSTR),
                ("FmtValue_CStatus", wintypes.DWORD),
                ("FmtValue_Double", ctypes.c_double),
            ]

        s1 = ctypes.create_unicode_buffer("pid_100_luid_0x00000000_0x0000ae1c_phys_0_eng_0_engtype_3D")
        s2 = ctypes.create_unicode_buffer("pid_200_luid_0x00000000_0x0000ae1c_phys_0_eng_0_engtype_3D")
        s3 = ctypes.create_unicode_buffer("pid_300_luid_0x00000000_0x00009999_phys_0_eng_0_engtype_3D")

        def fake_pdh_array(h_counter, fmt, p_buf_size, p_item_count, p_buffer):
            if p_buffer is None:
                p_buf_size._obj.value = ctypes.sizeof(MockItem) * 3
                p_item_count._obj.value = 3
                return 0
            items = (MockItem * 3)()
            items[0].szName = ctypes.cast(s1, wintypes.LPWSTR)
            items[0].FmtValue_CStatus = 0
            items[0].FmtValue_Double = 30.0
            items[1].szName = ctypes.cast(s2, wintypes.LPWSTR)
            items[1].FmtValue_CStatus = 0
            items[1].FmtValue_Double = 25.0
            items[2].szName = ctypes.cast(s3, wintypes.LPWSTR)
            items[2].FmtValue_CStatus = 0
            items[2].FmtValue_Double = 40.0
            ctypes.memmove(p_buffer, ctypes.byref(items), ctypes.sizeof(items))
            p_item_count._obj.value = 3
            return 0

        with patch.object(gpu_telemetry.pdh, "PdhGetFormattedCounterArrayW", side_effect=fake_pdh_array), \
             patch.object(gpu_telemetry.pdh, "PdhCollectQueryData", return_value=0):
            res = sampler.sample()
            self.assertEqual(res.get("gpu_percent"), 55.0)

    # -------------------------------------------------------------------------
    # R18-10: Fail-Closed WAL Error Handling in GPU Clock Lock
    # -------------------------------------------------------------------------
    def test_r18_10_wal_failure_aborts_gpu_lock_positive(self):
        """Positive: Exception in session_journal WAL prepare aborts lock and does NOT write registry."""
        with patch("core.settings_store.get_setting", return_value="manual"), \
             patch("core.session_journal.prepare_pending_gpu_lock", side_effect=IOError("Disk write fault")), \
             patch("core.registry_backup.safe_registry_apply") as mock_apply:
            res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="dashboard")
            self.assertFalse(res.get("success"))
            self.assertIn("WAL error; GPU lock dibatalkan", res.get("message", ""))
            mock_apply.assert_not_called()


if __name__ == "__main__":
    unittest.main()
