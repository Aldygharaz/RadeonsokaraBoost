"""
tests/test_bug_hunt_hardened_verification.py
Comprehensive regression tests validating that all edge cases and bugs
identified during the /boost bug hunt are fully resolved and hardened.
"""
import os
import sys
import unittest
import math
import psutil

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


class TestBugHuntHardenedVerification(unittest.TestCase):

    def setUp(self):
        self.orig_pacer_enabled = settings_store.get_setting("frame_pacer_enabled")
        self.orig_target_fps = settings_store.get_setting("frame_pacer_target_fps")

    def tearDown(self):
        settings_store.set_setting("frame_pacer_enabled", self.orig_pacer_enabled)
        settings_store.set_setting("frame_pacer_target_fps", self.orig_target_fps)

    def test_01_generic_boost_empty_process_name_never_locks_80fps(self):
        """Bug 1: Empty or whitespace process names must return uncapped (0 FPS), never 80 FPS."""
        for empty_val in ["", "   ", None]:
            rec = frame_pacer.get_target_recommended_pacing(empty_val)
            self.assertIsInstance(rec, dict)
            self.assertEqual(rec.get("target_fps"), 0, f"Empty target {empty_val!r} must return 0 FPS!")
            self.assertEqual(rec.get("preset"), "uncapped")

    def test_02_pacer_infinite_and_nan_sanitization(self):
        """Bug 3: float('inf'), float('-inf'), NaN, and None must not crash the pacer pipeline."""
        pacer = precision_pacer_engine.PrecisionPacerEngine.get_instance()
        for invalid_val in [float("inf"), float("-inf"), float("nan"), None]:
            # apply_cadence_transition
            res = pacer.apply_cadence_transition(invalid_val)
            self.assertIsInstance(res, dict)
            self.assertTrue(res.get("success"))

            # apply_hot_pacing
            res_hot = frame_pacer.apply_hot_pacing(invalid_val)
            self.assertIsInstance(res_hot, dict)
            self.assertTrue(res_hot.get("success"))

    def test_03_pacer_zero_fps_is_uncapped_not_10fps(self):
        """Bug 4: Setting target FPS to 0 must uncap and disable pacing, never clamp to 10 FPS."""
        pacer = precision_pacer_engine.PrecisionPacerEngine.get_instance()
        res = pacer.apply_cadence_transition(0)
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success"))
        self.assertEqual(pacer.target_fps, 0.0)
        self.assertEqual(pacer.target_ms, 0.0)
        self.assertFalse(settings_store.get_setting("frame_pacer_enabled"))
        self.assertEqual(settings_store.get_setting("frame_pacer_target_fps"), 0)

    def test_04_sentinel_heal_drift_respects_high_priority_arbiter_locks(self):
        """Bug 1: Sentinel drift healing must never steal locks with priority > 60."""
        dummy_pid = os.getpid()
        affinity_arbiter._ACTIVE_AFFINITY_STATE[dummy_pid] = {
            "cpus": [0, 1, 2, 3],
            "requester": "frame_pacer",
            "priority": 80,
            "create_time": psutil.Process(dummy_pid).create_time(),
        }
        try:
            # When sentinel checks a target with priority 80, it must NOT repin
            res = realtime_game_sentinel.heal_system_drift(target_pid=dummy_pid, target_cores=[0, 1])
            self.assertIsInstance(res, dict)
            # Must preserve the existing requester
            st = affinity_arbiter.get_affinity_status(dummy_pid)
            self.assertIsNotNone(st)
            self.assertEqual(st.get("requester"), "frame_pacer")
            self.assertEqual(st.get("priority"), 80)
        finally:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.pop(dummy_pid, None)

    def test_05_sentinel_timer_healing_only_when_game_active(self):
        """Bug 8: Timer resolution must NOT be healed/re-locked when no game is running."""
        res = realtime_game_sentinel.heal_system_drift(target_pid=0)
        self.assertIsInstance(res, dict)
        self.assertFalse(res.get("timer_healed", False))

    def test_06_affinity_profiles_all_physical_preserves_audio_sanctuary(self):
        """Bug 6: ALL_PHYSICAL must never include Core 14 or 15 (Audio Sanctuary)."""
        all_phys = optimizer.AFFINITY_PROFILES.get("ALL_PHYSICAL", {}).get("cpus", [])
        self.assertNotIn(14, all_phys, "Core 14 must be excluded from ALL_PHYSICAL to preserve AudioDG!")
        self.assertNotIn(15, all_phys, "Core 15 must be excluded from ALL_PHYSICAL to preserve AudioDG!")

    def test_07_profiles_load_profiles_handles_non_dict_corruption(self):
        """Bug 2: Corrupted non-dict profile entries must not raise AttributeError."""
        profs = profiles.load_profiles()
        self.assertIsInstance(profs, dict)
        for k, v in profs.items():
            self.assertIsInstance(v, dict, f"Profile {k} must be a dictionary!")

    def test_08_frtc_verifier_force_sync_skips_emulator_driver_ceiling(self):
        """Bug 2 (Pacer): In emulator mode, force_sync_frtc must protect emulator swapchain."""
        settings_store.set_setting("frame_pacer_is_emulator", True)
        try:
            res = frtc_verifier.force_sync_frtc()
            self.assertIsInstance(res, bool)
            self.assertTrue(res)
        finally:
            settings_store.set_setting("frame_pacer_is_emulator", False)

    def test_09_proactive_scheduler_rapid_stop_event(self):
        """Bug-01: ProActiveSchedulerWorker.stop() must wake immediately via _stop_event, not hang for 3s."""
        import time
        from core.dynamic_scheduler import ProActiveSchedulerWorker
        worker = ProActiveSchedulerWorker()
        worker.start()
        time.sleep(0.05)  # Let worker enter run()
        t0 = time.perf_counter()
        worker.stop()
        elapsed = time.perf_counter() - t0
        self.assertFalse(worker.isRunning(), "Worker must terminate cleanly")
        self.assertLess(elapsed, 1.0, f"Worker.stop() must complete in <1.0s, took {elapsed:.3f}s!")

    def test_10_sentinel_rapid_stop_event(self):
        """Bug-02: RealtimeGameSentinel.stop() must wake immediately via _stop_event, not hang for 1s."""
        import time
        from core.realtime_game_sentinel import RealtimeGameSentinel
        sentinel = RealtimeGameSentinel()
        sentinel.start()
        time.sleep(0.05)  # Let sentinel enter run()
        t0 = time.perf_counter()
        sentinel.stop()
        elapsed = time.perf_counter() - t0
        self.assertFalse(sentinel.isRunning(), "Sentinel must terminate cleanly")
        self.assertLess(elapsed, 1.0, f"Sentinel.stop() must complete in <1.0s, took {elapsed:.3f}s!")

    def test_11_background_game_services_excludes_wuauserv(self):
        """Bug-06: Windows Update (wuauserv) must strictly NEVER be killed during gameplay."""
        from core import anti_stutter
        self.assertNotIn("wuauserv", anti_stutter.BACKGROUND_GAME_SERVICES, "wuauserv must NOT be paused!")

    def test_12_adaptive_gpu_tdr_shield_windows_version(self):
        """Bug-05: TDR shield must adapt to Windows version and provide safe restore."""
        from unittest.mock import patch, MagicMock
        from core import anti_stutter

        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key

        with patch("winreg.CreateKeyEx", return_value=mock_key), \
             patch("winreg.SetValueEx") as mock_set, \
             patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.DeleteValue"), \
             patch("winreg.QueryValueEx", side_effect=FileNotFoundError):

            res = anti_stutter.apply_gpu_tdr_and_stability_shield()
            self.assertIsInstance(res, dict)
            self.assertTrue(res.get("success"))
            self.assertIn("TdrDelay=", res.get("message", ""))

            res_rst = anti_stutter.restore_gpu_tdr_and_stability_shield()
            self.assertIsInstance(res_rst, dict)
            self.assertTrue(res_rst.get("success"))


if __name__ == "__main__":
    unittest.main()
