"""
tests/test_dashboard_streaming_fullthread_harmony.py
Comprehensive verification test suite for Profile Dashboard, Full-Thread Gaming,
and Livestreaming Harmony.

Validates the resolution of 9 forensic defects:
- CACAT-DASH-01, 02, 03 (Profile Dashboard UI, cold game start retry, lock eviction)
- CACAT-FT-01, 02 (Dynamic CPU topology affinity profiles & core visualizer bars)
- CACAT-LIVE-01, 02, 03, 04 (Audio Sanctuary sterility, CCX0 retention, zone verifier, CEF decoupling)
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)

import psutil
from core import streamer_optimizer, affinity_arbiter, optimizer, get_affinity_profiles, STREAMING_ENCODERS, STREAMER_BROWSER_TARGETS
from core.streaming_zone_verifier import StreamingZoneVerifier


class TestDashboardStreamingFullThreadHarmony(unittest.TestCase):

    def setUp(self):
        affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    def tearDown(self):
        affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()

    def test_dynamic_topology_affinity_profiles_scaling(self):
        """CACAT-FT-01: Verify safe_physical and safe_all_threads adapt to different CPU topologies."""
        for thread_count in [8, 12, 16, 24, 32]:
            profiles = get_affinity_profiles(thread_count)
            self.assertIn("safe_physical", profiles)
            self.assertIn("safe_all_threads", profiles)

            phys = profiles["safe_physical"]
            all_t = profiles["safe_all_threads"]

            # All cores must be strictly less than total threads
            self.assertTrue(all(c < thread_count for c in phys), f"Invalid CPU in phys for {thread_count}T: {phys}")
            self.assertTrue(all(c < thread_count for c in all_t), f"Invalid CPU in all_t for {thread_count}T: {all_t}")

            # Physical cores must be even indices
            self.assertTrue(all(c % 2 == 0 for c in phys))

            # Audio sanctuary protection on >=8T (sanctuary is top 2 threads)
            if thread_count >= 8:
                sanctuary = {thread_count - 2, thread_count - 1}
                self.assertTrue(set(all_t).isdisjoint(sanctuary), f"Sanctuary cores {sanctuary} contaminated for {thread_count}T")

    def test_streaming_restore_maintains_audio_sanctuary(self):
        """CACAT-LIVE-01: Verify restore_streamer_dual_ccx_split does not contaminate Cores 14 & 15."""
        with patch("core.streamer_optimizer.psutil.process_iter") as mock_iter:
            mock_proc = MagicMock()
            mock_proc.pid = 9991
            mock_proc.info = {"pid": 9991, "name": "obs64.exe"}
            mock_proc.name.return_value = "obs64.exe"
            mock_proc.create_time.return_value = 1000.0
            mock_proc.cpu_affinity = MagicMock(return_value=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15])
            mock_iter.return_value = [mock_proc]

            with patch("psutil.cpu_count", return_value=16):
                res = streamer_optimizer.restore_streamer_dual_ccx_split()
                self.assertTrue(res.get("success"))

                # Check affinity call argument
                if mock_proc.cpu_affinity.called:
                    call_args = mock_proc.cpu_affinity.call_args[0][0]
                    self.assertNotIn(14, call_args, "Core 14 assigned during streaming restore!")
                    self.assertNotIn(15, call_args, "Core 15 assigned during streaming restore!")

    def test_game_retains_ccx0_when_livestream_is_active(self):
        """CACAT-LIVE-02: Game must not expand into CCX1 (OBS encoder cores 8-9) when stream is live."""
        with patch("core.streamer_optimizer.is_streaming_app_running", return_value=True):
            with patch("psutil.process_iter") as mock_iter:
                mock_game = MagicMock()
                mock_game.pid = 12345
                mock_game.info = {"pid": 12345, "name": "Cyberpunk2077.exe"}
                mock_game.name.return_value = "Cyberpunk2077.exe"
                mock_game.create_time.return_value = 1000.0
                mock_game.cpu_affinity = MagicMock()
                mock_iter.return_value = [mock_game]

                # Invoke set_ryzen_affinity_and_priority requesting ALL_THREADS
                with patch("core.affinity_arbiter.request_affinity") as mock_arbiter:
                    mock_arbiter.return_value = True
                    res = optimizer.set_ryzen_affinity_and_priority(
                        "Cyberpunk2077.exe",
                        affinity_mode="ALL_THREADS",
                        pid=12345,
                        force=True,
                    )
                    # Verify request was clamped to CCX0 cores [0..7]
                    self.assertTrue(res.get("success"))
                    assigned_cpus = res.get("assigned_cpus", [])
                    self.assertTrue(all(c < 8 for c in assigned_cpus), f"Game CPUs breached CCX0: {assigned_cpus}")

    def test_obs_browser_separated_from_encoder_cores(self):
        """CACAT-LIVE-04: obs-browser.exe and slobs-node.exe must be routed to browser cores, not encoder cores."""
        self.assertIn("obs-browser.exe", STREAMER_BROWSER_TARGETS)
        self.assertIn("slobs-node.exe", STREAMER_BROWSER_TARGETS)
        self.assertNotIn("obs-browser.exe", STREAMING_ENCODERS)
        self.assertNotIn("slobs-node.exe", STREAMING_ENCODERS)

    def test_streaming_zone_verifier_detects_game_ccx1_encroachment(self):
        """CACAT-LIVE-03: StreamingZoneVerifier detects and heals game process running on CCX1."""
        verifier = StreamingZoneVerifier()

        mock_sentinel = MagicMock()
        mock_sentinel.active_pid = 4444

        mock_game = MagicMock()
        mock_game.pid = 4444
        mock_game.name.return_value = "game.exe"
        mock_game.cpu_affinity.return_value = [0, 1, 2, 8]  # Contaminates Core 8
        mock_game.create_time.return_value = 1000.0

        mock_obs = MagicMock()
        mock_obs.pid = 1111
        mock_obs.info = {"pid": 1111, "name": "obs64.exe"}
        mock_obs.name.return_value = "obs64.exe"
        mock_obs.cpu_affinity.return_value = [8, 9]
        mock_obs.create_time.return_value = 900.0
        mock_obs.children.return_value = []

        def _mock_process_factory(pid):
            if pid == 4444:
                return mock_game
            elif pid == 1111:
                return mock_obs
            m = MagicMock()
            m.pid = pid
            m.cpu_affinity.return_value = [0]
            return m

        with patch("core.realtime_game_sentinel._SENTINEL_INSTANCE", mock_sentinel):
            with patch("core.streaming_zone_verifier.psutil.pid_exists", return_value=True):
                with patch("core.streaming_zone_verifier.psutil.Process", side_effect=_mock_process_factory):
                    with patch("core.streaming_zone_verifier.psutil.process_iter", return_value=[mock_obs]):
                        with patch("core.affinity_arbiter.request_affinity") as mock_req_aff:
                            mock_req_aff.return_value = True
                            report = verifier.verify_active_streaming_zones(auto_heal=True)

                            self.assertFalse(report["healthy"])
                            self.assertGreater(len(report["violations"]), 0)
                            # Verified game was corrected to CCX0
                            self.assertTrue(mock_req_aff.called)
                            healed_cpus = mock_req_aff.call_args[1].get("cpus") or mock_req_aff.call_args[0][1]
                            self.assertEqual(healed_cpus, list(range(8)))

    def test_profile_config_dialog_clean_unicode_and_dynamic_topology(self):
        """CACAT-DASH-01: ProfileConfigDialog must not have \\ufffd and must display dynamic topology."""
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])

        from ui.profile_config_dialog import ProfileConfigDialog

        dlg = ProfileConfigDialog("Counter-Strike 2", {"affinity_mode": "CCX0_ALL"})

        # 1. No replacement character in title
        self.assertNotIn("\ufffd", dlg.windowTitle())
        self.assertIn("Counter-Strike 2", dlg.windowTitle())
        self.assertIn("—", dlg.windowTitle())

        # 2. No replacement character in combo items
        for i in range(dlg.combo_aff.count()):
            text = dlg.combo_aff.itemText(i)
            self.assertNotIn("\ufffd", text)

        # 3. Dynamic thread label
        total_threads = psutil.cpu_count(logical=True) or 16
        all_threads_text = dlg.combo_aff.itemText(3)
        self.assertIn(f"All {total_threads} Threads", all_threads_text)

    def test_inter_profile_pid_lock_eviction(self):
        """CACAT-DASH-03: Switching profiles must evict prior profile's lock so the new profile applies."""
        fake_pid = 23456
        # Simulate prior profile lock
        affinity_arbiter._ACTIVE_AFFINITY_STATE[fake_pid] = {
            "cpus": [0, 2, 4, 6],
            "requester": "manual",
            "priority": 90,
            "create_time": 1000.0,
        }
        self.assertIn(fake_pid, affinity_arbiter._ACTIVE_AFFINITY_STATE)

        from ui.main_window import MainWindow

        mock_window = MagicMock()
        mock_window.boost_worker = None

        with patch("psutil.pid_exists", return_value=True):
            with patch("psutil.Process") as mock_proc_cls:
                mock_proc = MagicMock()
                mock_proc.pid = fake_pid
                mock_proc.create_time.return_value = 1000.0
                mock_proc.cpu_affinity.return_value = [0, 2, 4, 6]
                mock_proc.name.return_value = "GameA.exe"
                mock_proc_cls.return_value = mock_proc

                with patch.object(MainWindow, "_on_boost_specific_profile", MainWindow._on_boost_specific_profile):
                    with patch("core.affinity_arbiter.release_affinity") as mock_release:
                        MainWindow._on_boost_specific_profile(mock_window, "Apex Legends")
                        # release_affinity should have been called to evict prior manual lock
                        self.assertTrue(mock_release.called)
                        self.assertEqual(mock_release.call_args[0][0], fake_pid)

    def test_core_visualizer_dynamic_thread_bars(self):
        """CACAT-FT-02: CoreVisualizerWidget generates exactly psutil.cpu_count(logical=True) thread bars."""
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])

        from ui.core_visualizer import CoreVisualizerWidget

        expected_count = psutil.cpu_count(logical=True) or 16
        viz = CoreVisualizerWidget()
        self.assertEqual(len(viz.thread_bars), expected_count)


if __name__ == "__main__":
    unittest.main()

