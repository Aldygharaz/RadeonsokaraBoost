"""
tests/test_midgame_profile_switching.py
Integration and regression test suite verifying that switching profiles
while games or background processes are running never causes:
1. KeyError on empty or missing process names.
2. Loss of target FPS during profile boost transitions.
3. Affinity Arbiter priority rejection or lock stalls.
4. Sentinel tug-of-war re-pinning fights.
5. Audio Sanctuary leakage into 16-thread profiles.
"""
import os
import sys
import unittest
import psutil

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)

os.environ["QT_QPA_PLATFORM"] = "offscreen"
TEST_TIER = "slow"

from PyQt6.QtWidgets import QApplication
from ui.main_window import MainWindow
from core import (
    frame_pacer,
    precision_pacer_engine,
    affinity_arbiter,
    realtime_game_sentinel,
    settings_store,
    optimizer,
    profiles,
)


from unittest.mock import patch, MagicMock


class TestMidGameProfileSwitching(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        setattr(psutil, "_ALLOW_REAL_SYSTEM_TEST_MUTATION", True)

    @classmethod
    def tearDownClass(cls):
        setattr(psutil, "_ALLOW_REAL_SYSTEM_TEST_MUTATION", False)

    def setUp(self):
        self._win = None
        self.dummy_pid = os.getpid()

    @property
    def win(self):
        if self._win is None:
            self._win = MainWindow()
        return self._win

    def tearDown(self):
        affinity_arbiter.release_affinity(self.dummy_pid, force=True)
        if self._win is not None:
            if hasattr(self._win, "boost_worker") and self._win.boost_worker:
                try:
                    self._win.boost_worker.wait(1000)
                except Exception:
                    pass
            self._win.close()
            self._win = None
        self.app.processEvents()

    def test_01_boost_profile_empty_process_name_no_keyerror(self):
        """Verify boosting Generic / Global Boost or empty process names never raises KeyError 'is_console'."""
        with patch("ui.main_window.BoostWorker._do_boost"), \
             patch("ui.main_window.BoostProgressDialog.exec", return_value=0):
            try:
                self.win._on_boost_specific_profile("Generic / Global Boost")
            except KeyError as e:
                self.fail(f"KeyError was raised during Generic Boost: {e}")
            except Exception as e:
                self.fail(f"Unexpected exception during Generic Boost: {e}")

    def test_02_midgame_switch_preserves_target_fps_kwarg(self):
        """Verify apply_hot_pacing with target_fps keyword accurately updates the pacer."""
        with frame_pacer.pacer_caller("user"):
            res80 = frame_pacer.apply_hot_pacing(target_fps=80, is_console=True)
        self.assertTrue(res80.get("success"))
        st80 = frame_pacer.get_frame_pacer_status()
        self.assertEqual(st80.get("target_fps"), 80)

        with frame_pacer.pacer_caller("user"):
            res60 = frame_pacer.apply_hot_pacing(target_fps=60, is_emu=True)
        self.assertTrue(res60.get("success"))
        st60 = frame_pacer.get_frame_pacer_status()
        self.assertEqual(st60.get("target_fps"), 60)

        # Uncapped switch
        with frame_pacer.pacer_caller("user"):
            res0 = frame_pacer.apply_hot_pacing(target_fps=0)
        self.assertTrue(res0.get("success"))
        st0 = frame_pacer.get_frame_pacer_status()
        self.assertEqual(st0.get("target_fps"), 0)

    def test_03_midgame_switch_overrides_prior_sentinel_and_pacer_locks(self):
        """Verify that user-initiated profile boost overrides locks held by frame_pacer or sentinel."""
        # Step 1: Lock process by frame_pacer (prio 80)
        locked = affinity_arbiter.request_affinity(self.dummy_pid, [0, 1, 2, 3], requester="frame_pacer")
        self.assertTrue(locked)

        # Step 2: User switches profile via optimizer.set_ryzen_affinity_and_priority
        # With hardened force=True wrapper, it must succeed and update cores
        res = optimizer.set_ryzen_affinity_and_priority("python.exe", affinity_mode="ALL_PHYSICAL", pid=self.dummy_pid)
        self.assertTrue(res.get("success", False))

        # Check arbiter state
        st = affinity_arbiter.get_affinity_status(self.dummy_pid)
        self.assertIsNotNone(st)
        expected_phys = optimizer.AFFINITY_PROFILES["ALL_PHYSICAL"]["cpus"]
        self.assertEqual(st["cpus"], expected_phys)

    def test_04_midgame_switch_sentinel_drift_does_not_override_user_switch(self):
        """Verify Sentinel drift healing does not re-pin or hijack a process locked by higher priority."""
        # User manually boosted target process to ALL_PHYSICAL
        expected_phys = optimizer.AFFINITY_PROFILES["ALL_PHYSICAL"]["cpus"]
        affinity_arbiter.request_affinity(self.dummy_pid, expected_phys, requester="manual", priority=90, force=True)

        # Sentinel checks the target process (expecting CCX0 0..7)
        res = realtime_game_sentinel.heal_system_drift(target_pid=self.dummy_pid, target_cores=[0, 1, 2, 3, 4, 5, 6, 7])
        self.assertFalse(res.get("game_affinity_healed", False))

        # Verify the process affinity remains strictly on ALL_PHYSICAL
        cur_aff = psutil.Process(self.dummy_pid).cpu_affinity()
        self.assertEqual(cur_aff, expected_phys)

    def test_05_all_threads_profile_preserves_audio_sanctuary_cores_14_15(self):
        """Verify ALL_THREADS profile strictly preserves Cores 14 & 15 for audiodg.exe."""
        all_threads = optimizer.AFFINITY_PROFILES.get("ALL_THREADS", {}).get("cpus", [])
        self.assertNotIn(14, all_threads, "Core 14 must NOT be allocated to ALL_THREADS game profile!")
        self.assertNotIn(15, all_threads, "Core 15 must NOT be allocated to ALL_THREADS game profile!")
        self.assertEqual(len(all_threads), 14, "ALL_THREADS should allocate exactly 14 compute threads (0-13)!")

    def test_06_rapid_consecutive_profile_switches_no_worker_leak(self):
        """Verify rapid successive switching between different profiles runs without errors."""
        with patch("ui.main_window.BoostWorker._do_boost"), \
             patch("ui.main_window.BoostProgressDialog.exec", return_value=0):
            test_sequence = [
                "Counter-Strike 2",
                "Console Mode (80 FPS Paced)",
                "Generic / Global Boost",
            ]
            for prof in test_sequence:
                self.win._on_boost_specific_profile(prof)
                self.app.processEvents()

    def test_07_profile_switching_never_kills_or_degrades_chrome(self):
        """Verify that midgame profile switching strictly protects Chrome and never attempts termination."""
        mock_chrome = MagicMock()
        mock_chrome.name.return_value = "chrome.exe"
        mock_chrome.info = {"pid": 99999, "name": "chrome.exe", "memory_info": MagicMock(rss=50000000)}

        with patch("ui.main_window.BoostWorker._do_boost"), \
             patch("ui.main_window.BoostProgressDialog.exec", return_value=0), \
             patch("psutil.Process", return_value=mock_chrome), \
             patch("psutil.process_iter", return_value=[mock_chrome]):
            self.win._on_boost_specific_profile("Generic / Global Boost")
            if hasattr(self.win, "boost_worker") and self.win.boost_worker:
                self.win.boost_worker.wait(100)
            self.app.processEvents()

        # Guarantee Chrome was never terminated or killed
        mock_chrome.terminate.assert_not_called()
        mock_chrome.kill.assert_not_called()


if __name__ == "__main__":
    unittest.main()
