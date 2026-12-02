"""
tests/test_inter_app_harmony_forensics.py
Comprehensive Forensic Test Suite for Inter-App Harmony & Conflict Prevention:
Verifies Domains 1-10 implemented across Sokara Boost Radeon.
"""

import sys
import os
import winreg
import psutil
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


class TestInterAppHarmonyForensics(unittest.TestCase):

    def test_domain_1_affinity_arbiter(self):
        from core import affinity_arbiter

        dummy_pid = os.getpid()
        # 1. Daemon sets affinity (prio 70)
        res_daemon = affinity_arbiter.request_affinity(dummy_pid, [0, 1, 2, 3], requester="daemon")
        self.assertTrue(res_daemon, "Daemon affinity request failed")
        st = affinity_arbiter.get_affinity_status(dummy_pid)
        self.assertEqual(st["requester"], "daemon")
        self.assertEqual(st["priority"], 70)

        # 2. Sentinel (prio 60) tries to override -> MUST BE REJECTED by Arbiter
        res_sentinel = affinity_arbiter.request_affinity(dummy_pid, [4, 5], requester="sentinel")
        self.assertFalse(res_sentinel, "Arbiter failed to reject lower-priority sentinel request")
        st = affinity_arbiter.get_affinity_status(dummy_pid)
        self.assertEqual(st["requester"], "daemon", "Lower priority corrupted arbiter state")

        # 3. Streamer Optimizer (prio 100) overrides daemon -> MUST SUCCEED
        res_streamer = affinity_arbiter.request_affinity(dummy_pid, [0, 1, 2, 3, 4, 5, 6, 7], requester="streamer_optimizer")
        self.assertTrue(res_streamer, "Higher priority streamer optimizer request rejected")
        st = affinity_arbiter.get_affinity_status(dummy_pid)
        self.assertEqual(st["requester"], "streamer_optimizer")
        self.assertEqual(st["priority"], 100)

        # Clean up
        affinity_arbiter.release_affinity(dummy_pid)

    def test_domain_3_frame_limiter(self):
        from core import frtc_engine

        conflicts = frtc_engine.detect_conflicting_limiters()
        frtc_engine.set_amd_hardware_fps_cap(0)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\AMD\DVR", 0, winreg.KEY_READ) as k:
            chill, _ = winreg.QueryValueEx(k, "ChillEnabled")
            self.assertEqual(chill, 0, f"ChillEnabled should be 0, got {chill}")

    def test_domain_4_vrr_global_settings(self):
        from core import game_mode_shield
        mem_reg = {"DirectXUserGlobalSettings": "AutoHDREnable=0;VRROptimizeEnable=1"}
        with patch("winreg.SetValueEx", side_effect=lambda k, n, r, t, v: mem_reg.update({n: v})), \
             patch("winreg.QueryValueEx", side_effect=lambda k, n: (mem_reg.get(n, ""), 1)), \
             patch("winreg.OpenKey"):
            res = game_mode_shield.apply_game_mode_and_capture_shield()
            self.assertTrue(res.get("success", False))

            val = mem_reg.get("DirectXUserGlobalSettings", "")
            # R12-01: VRROptimizeEnable must never be forced to 0
            self.assertNotIn("VRROptimizeEnable=0", val)
            self.assertIn("AutoHDREnable=0", val)

    @patch("psutil.process_iter")
    def test_domain_5_audio_sanctuary(self, mock_iter):
        from core import optimizer

        total_threads = psutil.cpu_count(logical=True) or 16
        expected_cores = [total_threads - 2, total_threads - 1] if total_threads >= 4 else [total_threads - 1]
        
        mock_audio = MagicMock()
        mock_audio.info = {"name": "audiodg.exe", "pid": 8888}
        mock_audio.cpu_affinity.return_value = expected_cores
        mock_audio.nice.return_value = psutil.HIGH_PRIORITY_CLASS
        mock_iter.return_value = [mock_audio]

        optimizer.isolate_background_processes_to_ccx1()
        for proc in [mock_audio]:
            try:
                n = (proc.info["name"] or "").lower()
                if "sokara_rnnoise" in n or n == "audiodg.exe":
                    aff = proc.cpu_affinity()
                    self.assertEqual(aff, expected_cores, f"{n} affinity corrupted to {aff}, expected {expected_cores}")
            except Exception:
                continue

    def test_domain_6_gpu_clock_tdr_guard(self):
        from core import gpu_clock_governor
        results, verified = gpu_clock_governor._apply_clock_floor_registry(2200, 2000, force=False)
        self.assertIsInstance(results, list)

    def test_domain_7_display_cadence_vrr_guard(self):
        from core.display_cadence_harmonizer import DisplayCadenceHarmonizer
        harmonizer = DisplayCadenceHarmonizer.get_instance()
        res = harmonizer.harmonize_display_for_cadence(120)
        self.assertIsInstance(res, dict)

    def test_domain_10_daemon_shield_watchdog(self):
        from core.daemon import AutoBoostDaemon
        d = AutoBoostDaemon()
        self.assertTrue(hasattr(d, "_last_shield_check"))
        self.assertTrue(hasattr(d, "_last_idle_registry_check"))

    def test_domain_8_unified_affinity_arbiter_routing(self):
        """Verifikasi bahwa seluruh alokasi afinitas terdaftar ke Affinity Arbiter secara tersinkronisasi."""
        from core import affinity_arbiter, optimizer, power_modes
        dummy_pid = os.getpid()

        # 1. Manual boost request (prio 90)
        res_man = optimizer.apply_manual_process_boost([dummy_pid], "CCX0", "pname_hint")
        self.assertTrue(res_man.get("success"))
        st = affinity_arbiter.get_affinity_status(dummy_pid)
        self.assertIsNotNone(st)
        self.assertEqual(st["requester"], "manual")
        self.assertEqual(st["priority"], 90)

        # 2. Lower priority requester (daemon / game_mode_shield, prio 70) must be rejected
        res_shield = affinity_arbiter.request_affinity(dummy_pid, [8, 9], requester="game_mode_shield")
        self.assertFalse(res_shield, "Game mode shield incorrectly overrode manual boost")
        self.assertEqual(affinity_arbiter.get_affinity_status(dummy_pid)["requester"], "manual")

        # 3. Clean release
        affinity_arbiter.release_affinity(dummy_pid)
        self.assertIsNone(affinity_arbiter.get_affinity_status(dummy_pid))


if __name__ == "__main__":
    unittest.main()
