"""
tests/test_system_anti_lag_engine.py
Forensic Verification Suite for System Anti-Lag & Gaming Pipeline Optimization.
"""

import os
import sys
import psutil
import platform
import unittest
from unittest.mock import patch, MagicMock

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)


class TestSystemAntiLagEngine(unittest.TestCase):

    def setUp(self):
        from core import session_journal, memory_policy, realtime_game_sentinel
        session_journal.RECOVERY_DONE_EVENT.set()
        memory_policy.clear_active_games()
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False
        with realtime_game_sentinel._SENTINEL_STATE_LOCK:
            realtime_game_sentinel._SENTINEL_INSTANCE = None

    def tearDown(self):
        from core import session_journal, memory_policy, realtime_game_sentinel
        session_journal.RECOVERY_DONE_EVENT.set()
        memory_policy.clear_active_games()
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False
        with realtime_game_sentinel._SENTINEL_STATE_LOCK:
            realtime_game_sentinel._SENTINEL_INSTANCE = None

    def test_mumu_immutable_guard(self):
        from core.mumu_scrcpy_optimizer import (
            MUMU_CONFIG_IMMUTABLE,
            apply_mumu_ultra_config,
            sync_mumu_engine_fps,
            sync_mumu_engine_cpu,
        )

        self.assertTrue(MUMU_CONFIG_IMMUTABLE)
        res1 = apply_mumu_ultra_config()
        self.assertTrue(res1.get("success", False))
        res2 = sync_mumu_engine_fps(120)
        self.assertTrue(res2.get("success", False))
        res3 = sync_mumu_engine_cpu(8)
        self.assertTrue(res3.get("success", False))

    @patch("psutil.process_iter")
    def test_background_bloat_eviction(self, mock_iter):
        from core import optimizer

        self.assertNotIn("chrome.exe", optimizer.BACKGROUND_BLOAT_TARGETS)
        self.assertIn("chrome.exe", optimizer.PROTECTED_PROCESSES)
        self.assertIn("discord.exe", optimizer.BACKGROUND_BLOAT_TARGETS)
        self.assertIn("spotify.exe", optimizer.BACKGROUND_BLOAT_TARGETS)
        self.assertIn("steamwebhelper.exe", optimizer.BACKGROUND_BLOAT_TARGETS)

        mock_p = MagicMock()
        mock_p.info = {"name": "spotify.exe", "pid": 7777}
        mock_p.cpu_affinity.return_value = list(range(16))
        mock_p.nice.return_value = psutil.NORMAL_PRIORITY_CLASS
        mock_iter.return_value = [mock_p]

        res = optimizer.isolate_background_processes_to_ccx1(active_game_pids=[99999])
        self.assertTrue(res.get("success", False))

    def test_audio_sanctuary_and_rnnoise(self):
        from core import audio_latency

        res = audio_latency.apply_wasapi_low_latency_audio()
        self.assertTrue(res.get("success", False))

    def test_gpu_clock_floor_lock(self):
        from core import gpu_clock_lock

        status = gpu_clock_lock.get_gpu_clock_lock_status()
        self.assertIsInstance(status, bool)
        res = gpu_clock_lock.apply_gpu_clock_floor_lock(source="sentinel")
        self.assertTrue(res.get("success", False), f"Failed with res: {res}")

    def test_strict_system_invariants(self):
        # Invariant 1: core/sound_feedback.py == 335 bytes
        sf_path = os.path.join(root, "core", "sound_feedback.py")
        sz = os.path.getsize(sf_path)
        self.assertEqual(sz, 335, f"core/sound_feedback.py must be 335 bytes, got {sz}")

        if platform.system() == "Windows":
            import winreg
            # Invariant 2: TurboSync == 0
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", 0, winreg.KEY_READ) as k:
                    val, _ = winreg.QueryValueEx(k, "TurboSync")
                    self.assertEqual(val, 0)
            except FileNotFoundError:
                pass

            # Invariant 3: GameDVR_FSEBehaviorMode == 0 or 2 (FSE bypass)
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", 0, winreg.KEY_READ) as k:
                    val, _ = winreg.QueryValueEx(k, "GameDVR_FSEBehaviorMode")
                    self.assertIn(val, (0, 2))
            except FileNotFoundError:
                pass

            # Invariant 4: OverlayTestMode absent, 0 (Native MPO), or 5 (MPO disabled by user/driver)
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\Dwm", 0, winreg.KEY_READ) as k:
                    val, _ = winreg.QueryValueEx(k, "OverlayTestMode")
                    self.assertIn(val, (0, 5))
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    unittest.main()
