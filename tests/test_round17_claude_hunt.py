"""
tests/test_round17_claude_hunt.py
Regression Test Suite for Round 17 Claude Bug Hunt Findings (R17-01 through R17-11).
Covers positive and negative test cases for telemetry hygiene, crash dump rate limiting,
PDH Dedicated Usage VRAM, thread-safe memory policy, sentinel clock lock removal,
RTSS anti-cheat dynamic profiles, thermal shield standby, dGPU prioritization,
non-blocking WAL recovery on main thread, unelevated game launching, and repo hygiene.
"""

import os
import sys
import time
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import core
from core import (
    memory_policy,
    gpu_telemetry,
    thermal_shield,
    realtime_game_sentinel,
    gpu_clock_lock,
    rtss_pacer_engine,
    pacer_backend,
    ac_policy,
    session_journal,
    settings_store,
)


class TestRound17ClaudeHunt(unittest.TestCase):

    def setUp(self):
        memory_policy.clear_active_games()
        session_journal.RECOVERY_DONE_EVENT.set()

    def tearDown(self):
        memory_policy.clear_active_games()
        session_journal.RECOVERY_DONE_EVENT.set()

    # -------------------------------------------------------------------------
    # R17-01: Mini HUD None Handling & Crash Dump Rate Limiting
    # -------------------------------------------------------------------------
    def test_r17_01_mini_hud_none_temp_positive(self):
        """Positive: Mini HUD update handles gpu_temp_c=None and formats label with N/A."""
        from ui import _safe_hud_update
        hud = MagicMock()
        hud.isVisible.return_value = True
        hud.gpu_lbl = MagicMock()

        data = {
            "fps": 120,
            "frametime_ms": 8.33,
            "cpu_percent": 25.0,
            "gpu_percent": 60.0,
            "gpu_temp_c": None,
            "vram_used_gb": None,
        }
        # Must execute without raising TypeError
        with patch.object(core.optimizer, "get_live_telemetry_snapshot", return_value=data):
            _safe_hud_update(hud, data)
        hud.gpu_lbl.setText.assert_called_with("GPU: RX 6700XT (60% | N/A | N/A VRAM)")

    def test_r17_01_mini_hud_valid_temp_positive(self):
        """Positive: Mini HUD update formats valid float temperature as 62C."""
        from ui import _safe_hud_update
        hud = MagicMock()
        hud.isVisible.return_value = True
        hud.gpu_lbl = MagicMock()
        data = {
            "fps": 120,
            "frametime_ms": 8.33,
            "cpu_percent": 25.0,
            "gpu_percent": 60.0,
            "gpu_temp_c": 62.0,
            "vram_used_gb": 4.5,
        }
        _safe_hud_update(hud, data)
        hud.gpu_lbl.setText.assert_called_with("GPU: RX 6700XT (60% | 62C | 4.5GB VRAM)")

    def test_r17_01_crash_dump_rate_limiting_negative(self):
        """Negative: 10 identical exceptions within 5 seconds produce at most 1 dump file."""
        import main
        temp_dir = tempfile.mkdtemp(prefix="sokara_test_crash_")
        orig_cache = dict(main._CRASH_SIGNATURE_CACHE)
        main._CRASH_SIGNATURE_CACHE.clear()

        try:
            for _ in range(10):
                try:
                    raise ValueError("Simulated identical error")
                except ValueError:
                    main.dump_blackbox_crash(*sys.exc_info(), output_dir=temp_dir)

            dump_files = [f for f in os.listdir(temp_dir) if f.startswith("blackbox_crash_") and f.endswith(".json")]
            self.assertEqual(len(dump_files), 1)
        finally:
            main._CRASH_SIGNATURE_CACHE = orig_cache
            # Zero Deletion: Temp directory preserved in %TEMP% without rmtree

    # -------------------------------------------------------------------------
    # R17-02: VRAM PDH Dedicated Usage & No Fake Math
    # -------------------------------------------------------------------------
    def test_r17_02_vram_pdh_positive(self):
        """Positive: NativeGpuSampler queries PDH Dedicated Usage and returns true MB (mocked 8GB)."""
        import ctypes
        from ctypes import wintypes
        sampler = gpu_telemetry.NativeGpuSampler()
        sampler.h_counter_vram = 12345
        sampler.target_luid = "luid_0x00000000_0x00001234"

        class MockItem(ctypes.Structure):
            _fields_ = [
                ("szName", wintypes.LPWSTR),
                ("FmtValue_CStatus", wintypes.DWORD),
                ("FmtValue_Double", ctypes.c_double),
            ]

        def fake_pdh_array(h_counter, fmt, p_buf_size, p_item_count, p_buffer):
            if p_buffer is None:
                p_buf_size._obj.value = ctypes.sizeof(MockItem) * 2
                p_item_count._obj.value = 2
                return 0
            items = (MockItem * 2)()
            items[0].szName = "luid_0x00000000_0x00009999_phys_0"
            items[0].FmtValue_CStatus = 0
            items[0].FmtValue_Double = 512.0 * 1048576.0
            items[1].szName = "luid_0x00000000_0x00001234_phys_0"
            items[1].FmtValue_CStatus = 0
            items[1].FmtValue_Double = 8589934592.0
            ctypes.memmove(p_buffer, ctypes.byref(items), ctypes.sizeof(items))
            p_item_count._obj.value = 2
            return 0

        with patch.object(gpu_telemetry.pdh, "PdhGetFormattedCounterArrayW", side_effect=fake_pdh_array), \
             patch.object(gpu_telemetry.pdh, "PdhCollectQueryData", return_value=0):
            res = sampler.sample()
            self.assertEqual(res.get("vram_source"), "pdh")
            self.assertEqual(res.get("vram_used_mb"), 8192.0)

    def test_r17_02_vram_pdh_failure_negative(self):
        """Negative: PDH counter failure returns vram_used_mb=None, never fake formula."""
        sampler = gpu_telemetry.NativeGpuSampler()
        sampler.h_counter_vram = None
        res = sampler.sample()
        self.assertIsNone(res.get("vram_used_mb"))
        self.assertEqual(res.get("vram_source"), "unavailable")

    def test_r17_02_no_fake_vram_formula_negative(self):
        """Negative: Grep verifies gpu_percent/100.0*0.4 is completely eliminated from gpu_telemetry.py."""
        p = os.path.join(PROJECT_ROOT, "core", "gpu_telemetry.py")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        self.assertNotIn("gpu_percent/100.0*0.4", code.replace(" ", ""))

    # -------------------------------------------------------------------------
    # R17-03: Thread-Safe Memory Policy & Stale Eviction
    # -------------------------------------------------------------------------
    def test_r17_03_memory_policy_stale_eviction_positive(self):
        """Positive: mark_game_active without PID evicts stale entry after 15s grace period."""
        memory_policy.clear_active_games()
        memory_policy.mark_game_active("nonexistent_fake_proc.exe")
        # Within grace period: returns True
        self.assertTrue(memory_policy.is_game_actively_running())

        # Age the registration past 15 seconds
        with memory_policy._POLICY_LOCK:
            memory_policy._ACTIVE_BY_NAME["nonexistent_fake_proc.exe"] = time.time() - 20.0

        # After grace period with no live process: evicts and returns False
        self.assertFalse(memory_policy.is_game_actively_running())

    def test_r17_03_memory_policy_pid_positive(self):
        """Positive: mark_game_active with live PID tracks active game until exit."""
        my_pid = os.getpid()
        memory_policy.clear_active_games()
        memory_policy.mark_game_active("self.exe", pid=my_pid)
        self.assertTrue(memory_policy.is_game_actively_running())

        memory_policy.mark_game_exited(pid=my_pid)
        self.assertFalse(memory_policy.is_game_actively_running())

    def test_r17_03_memory_policy_case_insensitive_exit_negative(self):
        """Negative: mark_game_exited case-insensitively clears uppercase entry."""
        memory_policy.clear_active_games()
        memory_policy.mark_game_active("doom_eternal.exe")
        self.assertTrue(memory_policy.is_game_actively_running())

        memory_policy.mark_game_exited("DOOM_ETERNAL.EXE")
        self.assertFalse(memory_policy.is_game_actively_running())

    def test_r17_03_memory_policy_concurrency_negative(self):
        """Negative: Concurrent operations from 2 threads do not raise RuntimeError."""
        memory_policy.clear_active_games()
        errors = []

        def worker1():
            try:
                for i in range(1000):
                    memory_policy.mark_game_active(f"proc_{i % 50}.exe", pid=i % 100)
                    memory_policy.is_game_actively_running()
            except Exception as e:
                errors.append(e)

        def worker2():
            try:
                for i in range(1000):
                    memory_policy.mark_game_exited(f"proc_{i % 50}.exe", pid=i % 100)
                    memory_policy.is_game_actively_running()
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=worker1)
        t2 = threading.Thread(target=worker2)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(errors, [])

    # -------------------------------------------------------------------------
    # R17-04: GPU Clock Floor Lock Removed from Sentinel Loop
    # -------------------------------------------------------------------------
    def test_r17_04_sentinel_game_start_no_gpu_lock_positive(self):
        """Positive: Sentinel game detection does NOT call apply_gpu_clock_floor_lock or lock_gpu_clock_floor."""
        sentinel = realtime_game_sentinel.RealtimeGameSentinel()
        with patch("core.gpu_clock_lock.apply_gpu_clock_floor_lock") as mock_apply, \
             patch("core.gpu_clock_governor.lock_gpu_clock_floor") as mock_gov, \
             patch("core.frame_pacer.apply_hot_pacing"), \
             patch("core.hardware_present_engine.enforce_process_directflip_preferences"), \
             patch("core.native_api.set_timer_resolution"), \
             patch("core.optimizer.isolate_background_processes_to_ccx1"), \
             patch("core.audio_latency.apply_wasapi_low_latency_audio"), \
             patch("core.affinity_arbiter.request_affinity"):
            sentinel._apply_instant_game_lock(os.getpid())
            mock_apply.assert_not_called()
            mock_gov.assert_not_called()

    def test_r17_04_manual_trigger_allowed_positive(self):
        """Positive: apply_gpu_clock_floor_lock obeys mode guard and does not write registry when off."""
        # When mode is 'off' (default): skips writing registry
        with patch("core.settings_store.get_setting", return_value="off"), \
             patch("core.registry_backup.safe_registry_apply") as mock_safe:
            res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="pacer")
            self.assertFalse(res.get("success"))
            self.assertTrue(res.get("skipped"))
            mock_safe.assert_not_called()

    # -------------------------------------------------------------------------
    # R17-05: RTSS Anti-Cheat Dynamic Profiles & HookingLevel=0
    # -------------------------------------------------------------------------
    def test_r17_05_dynamic_ac_profile_generation_positive(self):
        """Positive: ensure_ac_exclusion_profiles creates profile with HookingLevel=0 and EnableHooking=0."""
        temp_dir = tempfile.mkdtemp(prefix="sokara_test_rtss_prof_")
        try:
            with patch("core.ac_policy.is_anti_cheat_protected", side_effect=lambda x: True if "custom_ac_title" in x else ac_policy.is_anti_cheat_protected(x)):
                created = rtss_pacer_engine.ensure_ac_exclusion_profiles(
                    profiles_dir=temp_dir, extra_executables=["custom_ac_title.exe"]
                )
            self.assertIn("custom_ac_title.exe.cfg", created)
            cfg_path = os.path.join(temp_dir, "custom_ac_title.exe.cfg")
            self.assertTrue(os.path.isfile(cfg_path))
            with open(cfg_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("[Hooking]", content)
            self.assertIn("EnableHooking=0", content.replace(" ", ""))
            self.assertIn("HookingLevel=0", content.replace(" ", ""))
        finally:
            pass  # Zero Deletion: Temp directory preserved without rmtree

    def test_r17_05_profile_backup_on_rewrite_negative(self):
        """Negative: Overwriting existing RTSS profile creates .bak backup before saving."""
        temp_dir = tempfile.mkdtemp(prefix="sokara_test_rtss_bak_")
        try:
            cfg_path = os.path.join(temp_dir, "test_game.exe.cfg")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("[General]\nVersion=1\n")

            rtss_pacer_engine.patch_profile_file(cfg_path, enable_hooking=False)
            bak_path = f"{cfg_path}.bak"
            self.assertTrue(os.path.isfile(bak_path))
            with open(bak_path, "r", encoding="utf-8") as f:
                self.assertIn("Version=1", f.read())
        finally:
            pass  # Zero Deletion: Temp directory preserved without rmtree

    # -------------------------------------------------------------------------
    # R17-06: STATUS_TEMUAN.md 4 Standardized Statuses
    # -------------------------------------------------------------------------
    def test_r17_06_status_temuan_valid_statuses_positive(self):
        """Positive: STATUS_TEMUAN.md only uses OPEN, FIXED-UNIT, VERIFIED-MACHINE, WONTFIX."""
        status_file = os.path.join(PROJECT_ROOT, "docs", "audit", "STATUS_TEMUAN.md")
        self.assertTrue(os.path.isfile(status_file))
        allowed_statuses = {"OPEN", "FIXED-UNIT", "VERIFIED-MACHINE", "WONTFIX"}

        with open(status_file, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line_str = line.strip()
                if not line_str.startswith("|") or "ID" in line_str or "---" in line_str:
                    continue
                parts = [p.strip() for p in line_str.split("|")[1:-1]]
                if len(parts) >= 4:
                    status = parts[3]
                    self.assertIn(
                        status,
                        allowed_statuses,
                        f"Baris '{line_str}' memakai status '{status}' yang tidak valid!",
                    )

    # -------------------------------------------------------------------------
    # R17-07: Thermal Shield Standby & Clean None Contract
    # -------------------------------------------------------------------------
    def test_r17_07_thermal_shield_standby_positive(self):
        """Positive: thermal_shield.evaluate_thermal_status reports GPU Sensor N/A when temp is None."""
        res = thermal_shield.evaluate_thermal_status(cpu_temp_c=65.0, gpu_temp_c=None)
        self.assertEqual(res["status"], "OPTIMAL THERMAL HEADROOM")
        self.assertIn("GPU Sensor N/A (Thermal Shield Standby)", res["message"])
        self.assertFalse(res.get("gpu_sensor_available", True))

    def test_r17_07_no_fragile_frame_inspection_negative(self):
        """Negative: No sys._getframe or _NullTemp class in core/gpu_telemetry.py."""
        p = os.path.join(PROJECT_ROOT, "core", "gpu_telemetry.py")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        self.assertNotIn("_NullTemp", code)
        self.assertNotIn("sys._getframe", code)

    # -------------------------------------------------------------------------
    # R17-08: dGPU Prioritization & No Hardcoded 12272 Fallback
    # -------------------------------------------------------------------------
    def test_r17_08_no_hardcoded_12272_fallback_negative(self):
        """Negative: Executable logic in core/gpu_telemetry.py contains no 12272 fallback."""
        p = os.path.join(PROJECT_ROOT, "core", "gpu_telemetry.py")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        for idx, line in enumerate(lines, 1):
            stripped = line.strip()
            # Ignore comments and docstrings
            if stripped.startswith("#") or stripped.startswith('"""') or stripped.startswith("'''"):
                continue
            self.assertNotIn("12272", line, f"Found hardcoded 12272 in executable code at line {idx}: {line}")

    # -------------------------------------------------------------------------
    # R17-09: Non-Blocking WAL Recovery Wait on Main Thread
    # -------------------------------------------------------------------------
    def test_r17_09_gpu_clock_lock_nonblocking_main_thread_positive(self):
        """Positive: Main GUI thread returns immediately with deferred_recovery when WAL recovery is pending."""
        session_journal.RECOVERY_DONE_EVENT.clear()
        try:
            t0 = time.time()
            with patch("core.settings_store.get_setting", return_value="manual"):
                res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="dashboard")
            elapsed = time.time() - t0
            # Must return in under 100ms without blocking for 5.0 seconds
            self.assertLess(elapsed, 0.1)
            self.assertFalse(res.get("success"))
            self.assertTrue(res.get("deferred_recovery"))
        finally:
            session_journal.RECOVERY_DONE_EVENT.set()

    # -------------------------------------------------------------------------
    # R17-10: Unelevated Game Launch & Accurate Toast Text
    # -------------------------------------------------------------------------
    def test_r17_09_launch_toast_no_ccx0_text_positive(self):
        """Positive: Code in ui/__init__.py contains zero occurrences of 'CCX0 Locked' in launch toasts."""
        p = os.path.join(PROJECT_ROOT, "ui", "__init__.py")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        self.assertNotIn("CCX0 Locked", code)

    # -------------------------------------------------------------------------
    # R17-11: .gitignore Hybrid Whitelist & Repo Hygiene
    # -------------------------------------------------------------------------
    def test_r17_11_gitignore_whitelist_positive(self):
        """Positive: .gitignore explicitly whitelists !core/*.pyc and !ui/*.pyc."""
        p = os.path.join(PROJECT_ROOT, ".gitignore")
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        self.assertIn("!core/*.pyc", content)
        self.assertIn("!ui/*.pyc", content)


if __name__ == "__main__":
    unittest.main()
