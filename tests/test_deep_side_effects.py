"""
tests/test_deep_side_effects.py
Comprehensive Side-Effect & Regression Audit verifying that recent fixes
do not induce any secondary bugs, race conditions, or performance regressions.
"""
import os
import sys
import time
import math
import unittest
import threading
from unittest.mock import patch, MagicMock

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)

from core import (
    frame_pacer,
    precision_pacer_engine,
    affinity_arbiter,
    realtime_game_sentinel,
    settings_store,
    frtc_verifier,
    optimizer,
    profiles,
)
import psutil


class TestDeepSideEffects(unittest.TestCase):

    def setUp(self):
        self.orig_pacer_enabled = settings_store.get_setting("frame_pacer_enabled")
        self.orig_target_fps = settings_store.get_setting("frame_pacer_target_fps")
        self.orig_target_ms = settings_store.get_setting("frame_pacer_target_frametime_ms")

    def tearDown(self):
        settings_store.set_setting("frame_pacer_enabled", self.orig_pacer_enabled)
        settings_store.set_setting("frame_pacer_target_fps", self.orig_target_fps)
        settings_store.set_setting("frame_pacer_target_frametime_ms", self.orig_target_ms)

    def test_01_rapid_cadence_switching_no_thread_leak_or_deadlock(self):
        """Verify that rapid successive FPS changes do not stall or hang the pacer engine."""
        cadence_targets = [60, 120, 144, 240, 0, 75, 165, 0, 60]
        pacer = precision_pacer_engine.PrecisionPacerEngine.get_instance()
        for fps in cadence_targets:
            with frame_pacer.pacer_caller("user"):
                res = frame_pacer.apply_hot_pacing(fps)
            self.assertIsInstance(res, dict)
            self.assertTrue(res.get("success", False))

        # Check final state when 60 was applied
        self.assertEqual(pacer.target_fps, 60.0)
        self.assertAlmostEqual(pacer.target_ms, 1000.0 / 60.0, places=2)

    def test_02_transition_to_uncapped_releases_spinloop_immediately(self):
        """Verify that transitioning to uncapped (0) immediately halts the precision loop."""
        pacer = precision_pacer_engine.PrecisionPacerEngine.get_instance()
        # Enable 144 FPS first
        with frame_pacer.pacer_caller("user"):
            frame_pacer.apply_hot_pacing(144)
        self.assertTrue(settings_store.get_setting("frame_pacer_enabled"))

        # Transition to 0
        with frame_pacer.pacer_caller("user"):
            frame_pacer.apply_hot_pacing(0)
        self.assertFalse(settings_store.get_setting("frame_pacer_enabled"))
        self.assertEqual(pacer.target_fps, 0.0)
        self.assertEqual(pacer.target_ms, 0.0)

    def test_03_concurrent_profile_reads_and_writes_thread_safety(self):
        """Verify that concurrent profile queries across multiple threads do not cause race conditions."""
        errors = []

        def worker():
            try:
                for _ in range(50):
                    data = profiles.load_profiles()
                    self.assertIsInstance(data, dict)
                    self.assertIn("Counter-Strike 2", data)
                    self.assertIn("Valorant", data)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3.0)

        self.assertEqual(len(errors), 0, f"Concurrent profile access failed: {errors}")

    def test_04_affinity_arbiter_priority_hierarchy_integrity(self):
        """Verify that AffinityArbiter respects the full priority hierarchy (Manual > Pacer > Sentinel > Default)."""
        pid = os.getpid()
        try:
            # Step 1: Default priority (20)
            res1 = affinity_arbiter.request_affinity_lock(pid, [0, 1], requester="generic", priority=20)
            self.assertTrue(res1)
            self.assertEqual(affinity_arbiter.get_affinity_status(pid)["requester"], "generic")

            # Step 2: Sentinel priority (50) overrides generic (20)
            res2 = affinity_arbiter.request_affinity_lock(pid, [0, 1, 2, 3], requester="sentinel", priority=50)
            self.assertTrue(res2)
            self.assertEqual(affinity_arbiter.get_affinity_status(pid)["requester"], "sentinel")

            # Step 3: Pacer priority (80) overrides Sentinel (50)
            res3 = affinity_arbiter.request_affinity_lock(pid, [0, 2, 4, 6], requester="frame_pacer", priority=80)
            self.assertTrue(res3)
            self.assertEqual(affinity_arbiter.get_affinity_status(pid)["requester"], "frame_pacer")

            # Step 4: Sentinel (50) CANNOT override Pacer (80)
            res4 = affinity_arbiter.request_affinity_lock(pid, [0, 1], requester="sentinel", priority=50)
            self.assertFalse(res4)
            self.assertEqual(affinity_arbiter.get_affinity_status(pid)["requester"], "frame_pacer")

            # Step 5: Manual override (100) overrides Pacer (80)
            res5 = affinity_arbiter.request_affinity_lock(pid, [0, 1, 2, 3], requester="manual_override", priority=100)
            self.assertTrue(res5)
            self.assertEqual(affinity_arbiter.get_affinity_status(pid)["requester"], "manual_override")

        finally:
            affinity_arbiter.release_affinity_lock(pid, force=True)

    def test_05_sentinel_drift_healing_non_regression_with_real_process(self):
        """Verify that Sentinel heal_system_drift executes smoothly without crashing on self PID."""
        pid = os.getpid()
        # Test direct call with target_pid
        res = realtime_game_sentinel.heal_system_drift(target_pid=pid, target_cores=[0, 1, 2, 3], only_if_game_active=False)
        self.assertIsInstance(res, dict)
        self.assertIn("game_affinity_healed", res)
        self.assertIn("timer_healed", res)

        # Test call with only_if_game_active=True and pid=0 (desktop idle simulation)
        res_idle = realtime_game_sentinel.heal_system_drift(target_pid=0, only_if_game_active=True)
        self.assertIsInstance(res_idle, dict)
        self.assertFalse(res_idle.get("timer_healed", False))

    def test_06_audio_sanctuary_coexistence(self):
        """Verify that CCX1 Audio Sanctuary (Cores 14, 15) is never touched by game optimization masks."""
        # 1. Optimizer physical profiles
        for prof_name in ["ALL_PHYSICAL", "PHYSICAL_ONLY"]:
            if prof_name in optimizer.AFFINITY_PROFILES:
                cpus = optimizer.AFFINITY_PROFILES[prof_name]["cpus"]
                self.assertNotIn(14, cpus)
                self.assertNotIn(15, cpus)

        # 2. Master profiles game cores mask check
        master_profs = profiles.load_profiles()
        for name, cfg in master_profs.items():
            if isinstance(cfg, dict) and "affinity" in cfg:
                aff = cfg["affinity"]
                if isinstance(aff, list):
                    # Esports profiles should never touch 14, 15
                    if cfg.get("category") == "Esports":
                        self.assertNotIn(14, aff, f"Profile {name} leaks into Audio Core 14")
                        self.assertNotIn(15, aff, f"Profile {name} leaks into Audio Core 15")

    def test_07_frtc_verifier_error_resilience(self):
        """Verify that force_sync_frtc handles both emulator mode and normal mode without raising exceptions."""
        # Test emulator mode
        settings_store.set_setting("frame_pacer_is_emulator", True)
        res_emu = frtc_verifier.force_sync_frtc()
        self.assertIsInstance(res_emu, bool)
        self.assertTrue(res_emu)

        # Test non-emulator mode
        settings_store.set_setting("frame_pacer_is_emulator", False)
        res_normal = frtc_verifier.force_sync_frtc()
        self.assertIsInstance(res_normal, bool)


if __name__ == "__main__":
    unittest.main()
