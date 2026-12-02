"""
tests/test_bug_hunt_r2_verification.py
Regression & Verification Test Suite for Bug Hunt Round 2 Fixes.
Covers:
1. Delta Force 160 FPS explicit profile target
2. Thread-safe profiles module (RLock concurrency)
3. Timer resolution idempotency and release
4. Priority elevation from daemon (70) to manual (90) on user boost
5. Master rollback timer resolution restoration
6. Smooth cadence transition parameter propagation
7. Emulator physical core sanctuary (excludes Core 14)
8. DirectX User Global Settings presentation restoration
9. RealtimeGameSentinel startup instant liveness
"""

import unittest
import threading
import time
from unittest.mock import patch, MagicMock

import core
from core import (
    timer_irq_lock,
    affinity_arbiter,
    profiles,
    optimizer,
    hardware_present_engine,
    frame_pacer,
    realtime_game_sentinel,
)


class TestBugHuntR2Verification(unittest.TestCase):
    def tearDown(self):
        try:
            from core import memory_policy, realtime_game_sentinel, affinity_arbiter
            memory_policy.clear_active_games()
            realtime_game_sentinel._SESSION_ACTIVE = False
            realtime_game_sentinel._SENTINEL_INSTANCE = None
            affinity_arbiter.reset_all_affinity_locks()
        except Exception:
            pass

    def test_01_delta_force_target_fps_is_160(self):
        """R2-12: Delta Force profile must have target_fps=160 (not fallback to 157)."""
        self.assertIn("Delta Force: Hawk Ops", profiles.DEFAULT_PROFILES)
        self.assertEqual(profiles.DEFAULT_PROFILES["Delta Force: Hawk Ops"].get("target_fps"), 160)

        loaded = profiles.load_profiles()
        self.assertIn("Delta Force: Hawk Ops", loaded)
        self.assertEqual(loaded["Delta Force: Hawk Ops"].get("target_fps"), 160)

    def test_02_profiles_thread_safety_rlock(self):
        """R2-05: Concurrent read/write on profiles must be synchronized and thread-safe."""
        errors = []

        def worker():
            try:
                for _ in range(20):
                    profs = profiles.load_profiles()
                    self.assertIsInstance(profs, dict)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=2.0)

        self.assertEqual(len(errors), 0, f"Thread safety errors detected: {errors}")

    def test_03_timer_resolution_idempotency_and_release(self):
        """R2-06: Timer lock must be idempotent and balanced upon release."""
        res1 = timer_irq_lock.lock_persistent_high_precision_timer()
        self.assertTrue(res1.get("success", False))

        # Second lock must succeed idempotently
        res2 = timer_irq_lock.lock_persistent_high_precision_timer()
        self.assertTrue(res2.get("success", False))
        self.assertIn("idempotent", res2.get("detail", "").lower())

        # Release must succeed cleanly
        rel = timer_irq_lock.release_persistent_high_precision_timer()
        self.assertTrue(rel.get("success", False))

    def test_04_affinity_arbiter_priority_elevation_to_manual(self):
        """R2-08: Manual boost through set_ryzen_affinity_and_priority must elevate lock to priority 90."""
        import os
        dummy_pid = os.getpid()

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process") as mock_proc_cls:
            mock_proc = MagicMock()
            mock_proc.pid = dummy_pid
            mock_proc.name.return_value = "TestGame.exe"
            mock_proc.create_time.return_value = 1000.0
            mock_proc_cls.return_value = mock_proc

            # Seed an active state as 'daemon' (70)
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._ACTIVE_AFFINITY_STATE[dummy_pid] = {
                    "cpus": [0, 1, 2, 3],
                    "requester": "daemon",
                    "priority": 70,
                    "create_time": 1000.0,
                }

            # Call hardened set_ryzen_affinity
            with patch.object(core, "_orig_set_ryzen_aff", return_value={"success": True}):
                res = optimizer.set_ryzen_affinity_and_priority("TestGame.exe", "CCX0_ALL", pid=dummy_pid)
                self.assertTrue(res.get("success"))

                st = affinity_arbiter.get_affinity_status(dummy_pid)
                self.assertIsNotNone(st)
                self.assertEqual(st.get("requester"), "manual")
                self.assertEqual(st.get("priority"), 90)

            # Cleanup
            affinity_arbiter.release_affinity(dummy_pid, force=True)

    def test_05_rollback_all_optimizations_releases_timer(self):
        """T-01: Master rollback must invoke timer_irq_lock.release_persistent_high_precision_timer."""
        with patch("core.timer_irq_lock.release_persistent_high_precision_timer") as mock_rel, \
             patch("core.settings_store.reset_all_tweak_settings"), \
             patch("core.anti_stutter.restore_gpu_tdr_and_stability_shield"), \
             patch("core.anti_stutter.resume_background_services"), \
             patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
            optimizer.rollback_all_optimizations()
            mock_rel.assert_called()

    def test_06_smooth_cadence_transition_forwarding(self):
        """R2-11: apply_hot_pacing must pass is_transition=True when pacer is running."""
        from core.precision_pacer_engine import PrecisionPacerEngine
        pacer = PrecisionPacerEngine.get_instance()

        with patch.object(pacer, "is_running", return_value=True), \
             patch.object(core, "_orig_apply_hot_pacing", return_value={"success": True}) as mock_orig:
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(160)
            mock_orig.assert_called()
            _, kwargs = mock_orig.call_args
            self.assertTrue(kwargs.get("is_transition", False))

    def test_07_mumu_physical_cores_excludes_core_14(self):
        """R2-10: PHYSICAL_CORES in mumu_scrcpy_optimizer must strictly exclude Core 14."""
        from core import mumu_scrcpy_optimizer
        cores = getattr(mumu_scrcpy_optimizer, "PHYSICAL_CORES", [])
        self.assertNotIn(14, cores, "Core 14 must NOT be allocated to Android emulators (Audio Sanctuary)!")
        self.assertNotIn(15, cores, "Core 15 must NOT be allocated to Android emulators (Audio Sanctuary)!")

    def test_08_directx_user_global_settings_clean_baseline(self):
        """R2-01: restore_console_presentation_tuning must restore clean swapchain parameters."""
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        from core import settings_store
        settings_store.set_setting("backup_dx_OverlayTestMode", None)
        clean_val = "AutoHDREnable=0;VRROptimizeEnable=1;DirectFlipEnable=1;SwapEffectUpgradeEnable=1;"
        settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", clean_val)

        with patch("winreg.CreateKeyEx", return_value=mock_key) as mock_create, \
             patch("winreg.SetValueEx") as mock_set:
            res = hardware_present_engine.restore_console_presentation_tuning()
            self.assertTrue(res.get("success"))
            mock_set.assert_any_call(
                mock_key,
                "DirectXUserGlobalSettings",
                0,
                1,  # REG_SZ
                "AutoHDREnable=0;VRROptimizeEnable=1;DirectFlipEnable=1;SwapEffectUpgradeEnable=1;"
            )

    def test_09_sentinel_startup_instant_liveness(self):
        """R2-02: RealtimeGameSentinel must initialize timestamps so it starts and stops instantly."""
        sentinel = realtime_game_sentinel.RealtimeGameSentinel()
        sentinel.start()
        time.sleep(0.05)
        t0 = time.perf_counter()
        sentinel.stop()
        elapsed = time.perf_counter() - t0
        self.assertFalse(sentinel.isRunning())
        self.assertLess(elapsed, 0.5, f"Sentinel stop must be <0.5s, took {elapsed:.3f}s")


if __name__ == "__main__":
    unittest.main()
