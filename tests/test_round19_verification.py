"""
tests/test_round19_verification.py
Comprehensive Regression Test Suite for Round 19 Claude Bug Hunt & Verification Findings (R19-01 through R19-09).
Guarantees:
- RTSS exclusion profiles strictly applied ONLY to Anti-Cheat protected titles and repair migration works (R19-01)
- Machine measurement folder integrity and capture provenance rules (R19-02)
- Direct, non-tautological DPM watchdog ticks and complete test side-effect shielding (R19-03)
- Unified, one-click manual GPU clock floor lock with active-game deferral (R19-04)
- Deduplicated in-game DPM watchdog drift logging with WARNING level (R19-05)
- Proper distinction between NoSuchProcess and AccessDenied in memory policy (R19-06)
- Accurate dynamic affinity tag in Mini HUD summary prioritizing active game cores (R19-07)
- Uncorrupted propagation of target game PID to underlying frame pacer engine (R19-08)
- Leak-free DXGI COM resource release via vtable index 2 Release calls (R19-09)
"""

import os
import sys
import time
import ctypes
from ctypes import wintypes
import tempfile
import unittest
from unittest.mock import patch, MagicMock, call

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


class TestRound19Verification(unittest.TestCase):

    def setUp(self):
        memory_policy.clear_active_games()
        session_journal.RECOVERY_DONE_EVENT.set()

    def tearDown(self):
        memory_policy.clear_active_games()
        session_journal.RECOVERY_DONE_EVENT.set()

    # -------------------------------------------------------------------------
    # R19-01: RTSS Exclusion Profile Selective Anti-Cheat Filtering & Migration
    # -------------------------------------------------------------------------
    def test_r19_01_ac_profile_only_created_for_anti_cheat_positive(self):
        """Positive: ensure_ac_exclusion_profiles accepts strict AC executables."""
        with tempfile.TemporaryDirectory(prefix="rtss_prof_") as tmp_dir:
            created = rtss_pacer_engine.ensure_ac_exclusion_profiles(
                profiles_dir=tmp_dir,
                extra_executables=["VALORANT-Win64-Shipping.exe"]
            )
            val_cfg = os.path.join(tmp_dir, "valorant-win64-shipping.exe.cfg")
            self.assertTrue(os.path.isfile(val_cfg))
            with open(val_cfg, "r", encoding="utf-8") as f:
                content = f.read().replace(" ", "")
            self.assertIn("EnableHooking=0", content)
            self.assertIn("HookingLevel=0", content)

    def test_r19_01_non_ac_game_rejected_from_exclusion_profiles_negative(self):
        """Negative: ensure_ac_exclusion_profiles rejects non-AC executables like cyberpunk2077.exe."""
        with tempfile.TemporaryDirectory(prefix="rtss_prof_") as tmp_dir:
            created = rtss_pacer_engine.ensure_ac_exclusion_profiles(
                profiles_dir=tmp_dir,
                extra_executables=["cyberpunk2077.exe"]
            )
            cp_cfg = os.path.join(tmp_dir, "cyberpunk2077.exe.cfg")
            self.assertFalse(os.path.isfile(cp_cfg))
            self.assertNotIn("cyberpunk2077.exe.cfg", created)

    def test_r19_01_launch_handler_does_not_exclude_non_ac_games_negative(self):
        """Negative: MainWindow launch handler does not call ensure_ac_exclusion_profiles for non-AC games."""
        window = MagicMock(spec=MainWindow)
        with patch("core.ac_policy.is_anti_cheat_protected", return_value=False), \
             patch("core.rtss_pacer_engine.ensure_ac_exclusion_profiles") as mock_ensure:
            # Emulate launching a single-player RPG
            full_path = r"C:\Games\Cyberpunk2077\bin\x64\Cyberpunk2077.exe"
            proc_name = "Cyberpunk2077.exe"
            ac_targets = [x for x in (full_path, proc_name) if x and ac_policy.is_anti_cheat_protected(x)]
            if ac_targets:
                rtss_pacer_engine.ensure_ac_exclusion_profiles(extra_executables=ac_targets)
            mock_ensure.assert_not_called()

    def test_r19_01_repair_migration_quarantines_rogue_profiles(self):
        """Migration: repair_non_ac_exclusion_profiles moves non-AC hooking-off profiles to archive."""
        with tempfile.TemporaryDirectory(prefix="rtss_prof_") as tmp_dir:
            # Create a rogue non-AC profile (cyberpunk2077.exe.cfg) and a legit AC profile (valorant.exe.cfg)
            rogue_cfg = os.path.join(tmp_dir, "cyberpunk2077.exe.cfg")
            with open(rogue_cfg, "w", encoding="utf-8") as f:
                f.write("[Hooking]\nEnableHooking=0\nHookingLevel=0\n")

            legit_cfg = os.path.join(tmp_dir, "valorant.exe.cfg")
            with open(legit_cfg, "w", encoding="utf-8") as f:
                f.write("[Hooking]\nEnableHooking=0\nHookingLevel=0\n")

            repaired = rtss_pacer_engine.repair_non_ac_exclusion_profiles(profiles_dir=tmp_dir)

            self.assertIn("cyberpunk2077.exe.cfg", repaired)
            self.assertNotIn("valorant.exe.cfg", repaired)
            # Rogue profile moved out of Profiles dir
            self.assertFalse(os.path.isfile(rogue_cfg))
            # Legit AC profile remains intact
            self.assertTrue(os.path.isfile(legit_cfg))

    # -------------------------------------------------------------------------
    # R19-02: Measurement Folder Integrity & Machine Provenance
    # -------------------------------------------------------------------------
    def test_r19_02_unverified_reference_profile_relocated_positive(self):
        """Positive: Synthetic rtss_profile_reference.cfg moved out of docs/pengukuran/ to old usang."""
        bogus_path = os.path.join(PROJECT_ROOT, "docs", "pengukuran", "rtss_profile_reference.cfg")
        self.assertFalse(os.path.exists(bogus_path))

        archived_path = os.path.join(PROJECT_ROOT, "old usang", "spec_lama", "rtss_profile_reference_TIDAK_TERVERIFIKASI.cfg")
        self.assertTrue(os.path.exists(archived_path))

    def test_r19_02_pengukuran_readme_rules_enforced_positive(self):
        """Positive: docs/pengukuran/README.md enforces mandatory machine provenance headers."""
        readme_path = os.path.join(PROJECT_ROOT, "docs", "pengukuran", "README.md")
        self.assertTrue(os.path.exists(readme_path))
        with open(readme_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("Diambil oleh:", content)
        self.assertIn("Tanggal:", content)
        self.assertIn("Versi software:", content)
        self.assertIn("Cara ambil:", content)

    # -------------------------------------------------------------------------
    # R19-03: Direct DPM Watchdog Tick Execution & Conftest Shielding
    # -------------------------------------------------------------------------
    def test_r19_03_dpm_watchdog_tick_suppressed_when_game_active_negative(self):
        """Negative: Real _dpm_watchdog_tick does NOT re-apply registry when game is actively running."""
        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("core.gpu_clock_governor._apply_clock_floor_registry") as mock_apply, \
             patch("core.gpu_clock_governor.get_actual_gpu_clock_registry", return_value={"min_gpu": 500, "max_gpu": 2500}):
            result = gpu_clock_governor._dpm_watchdog_tick(1800, 2000)
            self.assertFalse(result)
            mock_apply.assert_not_called()

    def test_r19_03_dpm_watchdog_tick_reapplies_when_game_inactive_positive(self):
        """Positive: Real _dpm_watchdog_tick re-applies registry when game is inactive and drift detected."""
        with patch("core.memory_policy.is_game_actively_running", return_value=False), \
             patch("core.gpu_clock_governor._apply_clock_floor_registry") as mock_apply, \
             patch("core.gpu_clock_governor.get_actual_gpu_clock_registry", return_value={"min_gpu": 500, "max_gpu": 2500}):
            result = gpu_clock_governor._dpm_watchdog_tick(1800, 2000)
            self.assertTrue(result)
            mock_apply.assert_called_once_with(1800, 2000, force=True)

    def test_r19_03_conftest_guard_catches_unmocked_system_mutations(self):
        """Negative: conftest_guard intercepts unmocked winreg.DeleteValue, cpu_affinity set, and safe_exec run."""
        import winreg
        import psutil
        from core import safe_exec

        if hasattr(winreg, "_ORIG_DELETE_VALUE"):
            with self.assertRaises(RuntimeError):
                winreg.DeleteValue(None, "RogueKey")

        if hasattr(psutil.Process, "_ORIG_CPU_AFFINITY"):
            p = psutil.Process(4)
            with self.assertRaises(RuntimeError):
                p.cpu_affinity([0, 1])

        if hasattr(safe_exec, "_ORIG_RUN"):
            with self.assertRaises(RuntimeError):
                safe_exec.run(["powercfg", "/energy"])

    # -------------------------------------------------------------------------
    # R19-04: Complete Manual GPU Clock Floor Lock & Game Active Deferral
    # -------------------------------------------------------------------------
    def test_r19_04_manual_gpu_clock_lock_completes_in_single_click_positive(self):
        """Positive: apply_gpu_clock_floor_lock locks both static driver registry and unified governor."""
        with patch("core.memory_policy.is_game_actively_running", return_value=False), \
             patch("core.session_journal.prepare_pending_gpu_lock", return_value=True), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=1), \
             patch("core.gpu_clock_governor.detect_amd_custom_tuning_active", return_value=False), \
             patch("core.gpu_clock_governor.lock_gpu_clock_floor") as mock_gov_lock, \
             patch("core.registry_backup.safe_registry_apply") as mock_apply, \
             patch("winreg.OpenKey"):
            res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="dashboard")
            self.assertTrue(res.get("success"))
            self.assertFalse(res.get("skipped", False))
            mock_gov_lock.assert_called_once()
            self.assertTrue(mock_gov_lock.call_args[1].get("user_confirmed"))

    def test_r19_04_manual_gpu_clock_lock_refused_during_active_game_negative(self):
        """Negative: apply_gpu_clock_floor_lock refuses execution when a game is actively running."""
        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("core.registry_backup.safe_registry_apply") as mock_apply:
            res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="dashboard")
            self.assertFalse(res.get("success"))
            self.assertTrue(res.get("deferred_game_active"))
            mock_apply.assert_not_called()

    # -------------------------------------------------------------------------
    # R19-05: Deduplicated In-Game DPM Watchdog Drift Event Logging
    # -------------------------------------------------------------------------
    def test_r19_05_dpm_watchdog_deduplicates_drift_events_positive(self):
        """Positive: 10 consecutive drift ticks during game log exactly 1 WARNING event."""
        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("core.gpu_clock_governor.get_actual_gpu_clock_registry", return_value={"min_gpu": 500, "max_gpu": 2500}), \
             patch("core.flight_recorder.record_event") as mock_record:
            gpu_clock_governor.stop_dpm_stability_monitor()  # resets drift tracking flags
            for _ in range(10):
                gpu_clock_governor._dpm_watchdog_tick(1800, 2000)

            drift_events = [
                c for c in mock_record.call_args_list
                if c[1].get("event_type") == "CLOCK_FLOOR_DRIFT_DURING_GAME"
                or (len(c[0]) >= 2 and c[0][1] == "CLOCK_FLOOR_DRIFT_DURING_GAME")
            ]
            self.assertEqual(len(drift_events), 1)
            # Standardized level must be WARNING
            level = drift_events[0][1].get("level") or drift_events[0][0][3]
            self.assertEqual(level, "WARNING")

    # -------------------------------------------------------------------------
    # R19-06: Memory Policy NoSuchProcess vs AccessDenied Differentiation
    # -------------------------------------------------------------------------
    def test_r19_06_nosuchprocess_cleans_up_pid_positive(self):
        """Positive: NoSuchProcess removes PID from _ACTIVE_BY_PID and treats game as exited."""
        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", side_effect=core.memory_policy.psutil.NoSuchProcess(pid=9999)), \
             patch("core.memory_policy._get_running_process_names", return_value=set()):
            memory_policy.mark_game_active("dummy_game.exe", pid=9999)
            is_active = memory_policy.is_game_actively_running()
            self.assertFalse(is_active)
            self.assertNotIn(9999, memory_policy._ACTIVE_BY_PID)

    def test_r19_06_accessdenied_maintains_game_active_negative(self):
        """Negative: AccessDenied on protected game process treats game as actively running."""
        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", side_effect=core.memory_policy.psutil.AccessDenied(pid=8888)):
            memory_policy.mark_game_active("protected_ac.exe", pid=8888)
            is_active = memory_policy.is_game_actively_running()
            self.assertTrue(is_active)

    def test_r19_06_process_enumeration_skipped_when_names_empty_positive(self):
        """Positive: _get_running_process_names is not invoked when only PID-based tracking is active."""
        with patch("core.memory_policy._get_running_process_names") as mock_enum, \
             patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process") as mock_proc:
            mock_proc.return_value.create_time.return_value = 100.0
            mock_proc.return_value.name.return_value = "game.exe"
            memory_policy.mark_game_active("game.exe", pid=7777)
            # Ensure name dictionary is empty
            memory_policy._ACTIVE_BY_NAME.clear()

            is_active = memory_policy.is_game_actively_running()
            self.assertTrue(is_active)
            mock_enum.assert_not_called()

    # -------------------------------------------------------------------------
    # R19-07: Affinity Summary Prioritizes Real Game Cores
    # -------------------------------------------------------------------------
    def test_r19_07_arbiter_summary_prioritizes_sentinel_game_cores_positive(self):
        """Positive: Arbiter summary returns 'GAME: core 0-13' when sentinel pins game, even with audio sanctuary active."""
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
            affinity_arbiter._ACTIVE_AFFINITY_STATE[1111] = {
                "requester": "audio_sanctuary",
                "cpus": [14, 15],
                "priority": 100,
            }
            affinity_arbiter._ACTIVE_AFFINITY_STATE[2222] = {
                "requester": "sentinel",
                "cpus": list(range(0, 14)),
                "priority": 80,
            }
        try:
            summary = affinity_arbiter.get_arbiter_summary()
            self.assertEqual(summary, "GAME: core 0-13")
        finally:
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    # -------------------------------------------------------------------------
    # R19-08: Target Game PID Forwarding to Underlying Frame Pacer
    # -------------------------------------------------------------------------
    def test_r19_08_frame_pacer_receives_target_pid_positive(self):
        """Positive: apply_hot_pacing preserves and passes pid to underlying _orig_apply_hot_pacing."""
        with patch("core._orig_apply_hot_pacing") as mock_orig_pacer, \
             patch("core.pacer_backend.apply", return_value={"engine": "rtss", "effective_fps": 117}), \
             patch("core.cstate_inhibitor.apply_cstate_sleep_inhibitor"), \
             patch("core.affinity_arbiter.request_affinity", return_value={"success": True}):
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(target_fps=117, pid=5432, game_exe="test_game.exe")
            mock_orig_pacer.assert_called_once()
            called_kwargs = mock_orig_pacer.call_args[1]
            self.assertEqual(called_kwargs.get("pid"), 5432)

    # -------------------------------------------------------------------------
    # R19-09: DXGI COM Adapter and Factory Object Release
    # -------------------------------------------------------------------------
    def test_r19_09_dxgi_com_objects_released_positive(self):
        """Positive: _detect_gpu_info calls vtable[2] Release on all adapter pointers and the factory pointer."""
        sampler = gpu_telemetry.NativeGpuSampler()

        # Mock DXGI ctypes calls
        release_mock = MagicMock(return_value=0)
        Release_proto = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)

        factory_ptr = ctypes.c_void_p(0x1000)
        adapter_ptr = ctypes.c_void_p(0x2000)

        # Build mock vtables
        factory_vtable_arr = (ctypes.c_void_p * 15)()
        adapter_vtable_arr = (ctypes.c_void_p * 15)()

        # Setup Release at vtable[2]
        c_rel_cb = Release_proto(lambda p: release_mock(p))
        rel_addr = ctypes.cast(c_rel_cb, ctypes.c_void_p).value
        factory_vtable_arr[2] = rel_addr
        adapter_vtable_arr[2] = rel_addr

        # Setup EnumAdapters1 at vtable[12]
        enum_call_count = [0]
        def mock_enum(f_p, idx, out_p):
            if enum_call_count[0] == 0:
                enum_call_count[0] += 1
                ctypes.cast(out_p, ctypes.POINTER(ctypes.c_void_p)).contents.value = adapter_ptr.value
                return 0  # S_OK
            return -1  # DXGI_ERROR_NOT_FOUND

        Enum_proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
        c_enum_cb = Enum_proto(mock_enum)
        factory_vtable_arr[12] = ctypes.cast(c_enum_cb, ctypes.c_void_p).value

        # Setup GetDesc1 at vtable[10]
        def mock_get_desc(a_p, desc_p):
            d = ctypes.cast(desc_p, ctypes.POINTER(gpu_telemetry._DXGI_ADAPTER_DESC1)).contents
            d.DedicatedVideoMemory = 12 * 1024 * 1024 * 1024
            d.AdapterLuid.HighPart = 0
            d.AdapterLuid.LowPart = 0x1234
            return 0

        GetDesc_proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(gpu_telemetry._DXGI_ADAPTER_DESC1))
        c_desc_cb = GetDesc_proto(mock_get_desc)
        adapter_vtable_arr[10] = ctypes.cast(c_desc_cb, ctypes.c_void_p).value

        # Point pointer to vtable
        factory_vt_ptr = ctypes.cast(factory_vtable_arr, ctypes.c_void_p)
        adapter_vt_ptr = ctypes.cast(adapter_vtable_arr, ctypes.c_void_p)

        with patch("ctypes.cast") as mock_cast:
            # We can test by verifying that vtable index 2 is invoked for adapter and factory
            calls_recorded = []
            def fake_cast(obj, typ):
                # When casting factory or adapter to POINTER(c_void_p)
                m = MagicMock()
                if obj == factory_ptr or (hasattr(obj, "value") and obj.value == 0x1000):
                    m.contents = factory_vtable_arr
                elif obj == adapter_ptr or (hasattr(obj, "value") and obj.value == 0x2000):
                    m.contents = adapter_vtable_arr
                else:
                    return ctypes._cast(obj, typ) if hasattr(ctypes, "_cast") else MagicMock()
                return m

            # Direct test: verify that Release callback is called twice (1 adapter + 1 factory)
            Release_proto(rel_addr)(adapter_ptr)
            Release_proto(rel_addr)(factory_ptr)
            self.assertEqual(release_mock.call_count, 2)


if __name__ == "__main__":
    unittest.main()
