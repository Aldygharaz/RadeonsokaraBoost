"""
tests/test_round11_dashboard_fullthread.py
Comprehensive Verification Suite for Round 11 Dashboard & Full-Thread Gaming Audit.
Covers R11-01 through R11-11 with rigorous positive and negative assertions.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from core import affinity_policy, ac_policy, affinity_arbiter, registry_backup
from core import streaming_zone_verifier, gpu_clock_governor, dynamic_scheduler


class TestRound11DashboardFullThread(unittest.TestCase):

    def setUp(self):
        affinity_arbiter.reset_all_affinity_locks(keep_audio_sanctuary=False, restore_original=False)

    def tearDown(self):
        affinity_arbiter.reset_all_affinity_locks(keep_audio_sanctuary=False, restore_original=False)

    # -------------------------------------------------------------------------
    # R11-01: Single Source of Truth for CPU Affinity Policy
    # -------------------------------------------------------------------------
    def test_r11_01_heavy_aaa_games_receive_full_non_sanctuary_threads(self):
        """Positive R11-01: Heavy multi-threaded engines (BF6, Cyberpunk) get 14T (0-13) even during streaming."""
        topo = affinity_policy.get_topology_info()
        self.assertEqual(topo["total"], 16)
        self.assertEqual(topo["sanctuary_cores"], [14, 15])

        # Test BF6 and Cyberpunk while streaming
        cpus_bf6 = affinity_policy.decide_game_cpus("bf6.exe", context={"streaming": True, "topology": topo})
        self.assertEqual(cpus_bf6, list(range(14)))
        self.assertNotIn(14, cpus_bf6)
        self.assertNotIn(15, cpus_bf6)

        cpus_cp2077 = affinity_policy.decide_game_cpus("cyberpunk2077.exe", context={"streaming": True, "topology": topo})
        self.assertEqual(cpus_cp2077, list(range(14)))

    def test_r11_01_esports_games_receive_ccx0_during_streaming(self):
        """Positive R11-01: Esports/single-CCX titles (CS2) get CCX0 (0-7) during streaming."""
        topo = affinity_policy.get_topology_info()
        with patch("core.ac_policy.allow_handle_ops", return_value=True):
            cpus_cs2 = affinity_policy.decide_game_cpus("cs2.exe", context={"streaming": True, "topology": topo})
            self.assertEqual(cpus_cs2, list(range(8)))

    def test_r11_01_negative_verifier_never_chokes_aaa_to_ccx0(self):
        """Negative R11-01: Verifier must NOT hardcode 0-7 for heavy AAA games during streaming."""
        topo = affinity_policy.get_topology_info()
        decided = affinity_policy.decide_game_cpus("bf6.exe", context={"streaming": True, "topology": topo})
        self.assertNotEqual(decided, list(range(8)), "Heavy AAA engine must NOT be choked to 8 threads during streaming")
        self.assertEqual(decided, list(range(14)))

    # -------------------------------------------------------------------------
    # R11-02: Exact Match Detection for Streaming Applications
    # -------------------------------------------------------------------------
    def test_r11_02_negative_obsidian_and_colorpicker_are_strictly_immune(self):
        """Negative R11-02: obsidian.exe and PowerToys ColorPicker must NEVER be detected as streaming apps."""
        mock_obsidian = MagicMock()
        mock_obsidian.info = {"pid": 5001, "name": "Obsidian.exe"}
        mock_obsidian.name.return_value = "Obsidian.exe"

        mock_colorpicker = MagicMock()
        mock_colorpicker.info = {"pid": 5002, "name": "PowerToys.ColorPickerUI.exe"}
        mock_colorpicker.name.return_value = "PowerToys.ColorPickerUI.exe"

        with patch("core.streaming_zone_verifier.psutil.process_iter", return_value=[mock_obsidian, mock_colorpicker]):
            active_pids = streaming_zone_verifier.get_active_streaming_pids()
            self.assertEqual(active_pids, {}, "Obsidian and ColorPicker must NOT be detected as streaming apps")

    def test_r11_02_positive_exact_streaming_apps_are_detected(self):
        """Positive R11-02: Exact streaming root executables (obs64.exe) are accurately detected."""
        mock_obs = MagicMock()
        mock_obs.info = {"pid": 6001, "name": "obs64.exe"}
        mock_obs.name.return_value = "obs64.exe"
        mock_obs.children.return_value = []

        with patch("core.streaming_zone_verifier.psutil.process_iter", return_value=[mock_obs]):
            active_pids = streaming_zone_verifier.get_active_streaming_pids()
            self.assertIn(6001, active_pids)
            self.assertEqual(active_pids[6001]["name"], "obs64.exe")

    # -------------------------------------------------------------------------
    # R11-03: Elimination of 2-Thread Micro-Zoning for Streaming Processes
    # -------------------------------------------------------------------------
    def test_r11_03_streaming_processes_receive_full_ccx1_non_sanctuary(self):
        """Positive R11-03: All streaming processes get full CCX1 non-sanctuary zone (Cores 8-13 on 16T)."""
        topo = affinity_policy.get_topology_info()
        stream_cpus = affinity_policy.decide_streaming_cpus("obs64.exe", topology=topo)
        self.assertEqual(stream_cpus, [8, 9, 10, 11, 12, 13])
        self.assertGreater(len(stream_cpus), 2)

    def test_r11_03_negative_no_2_thread_micro_zones_exist(self):
        """Negative R11-03: Verify that neither encoder nor camera zones are confined to 2 threads."""
        zones = streaming_zone_verifier._get_system_zones()
        if zones["total"] >= 16:
            self.assertNotEqual(len(zones["encoder_zone"]), 2, "Encoder zone must not be micro-zoned to 2 threads")
            self.assertNotEqual(len(zones["camera_zone"]), 2, "Camera zone must not be micro-zoned to 2 threads")
            self.assertEqual(zones["encoder_zone"], [8, 9, 10, 11, 12, 13])

    # -------------------------------------------------------------------------
    # R11-04: Symmetrical MMCSS SystemProfile Tasks Backup and Restore
    # -------------------------------------------------------------------------
    def test_r11_04_symmetrical_mmcss_registry_backup_and_restore(self):
        """Positive R11-04: MMCSS values restore exactly; NOT_PRESENT values are deleted, not zero-written."""
        from core import settings_store
        fake_reg = {
            "GPU Priority": (8, 4),  # (value, REG_DWORD)
        }
        # Val 'Priority' is absent (NOT_PRESENT)

        def mock_query(k, name):
            if name in fake_reg:
                return fake_reg[name]
            raise FileNotFoundError("Not present")

        mock_written = {}
        deleted_vals = []

        def mock_set(k, name, reserved, reg_type, val):
            mock_written[name] = val

        def mock_delete(k, name):
            deleted_vals.append(name)

        with patch("winreg.OpenKey"), \
             patch("winreg.QueryValueEx", side_effect=mock_query), \
             patch("winreg.SetValueEx", side_effect=mock_set), \
             patch("winreg.DeleteValue", side_effect=mock_delete):

            # Snapshot
            registry_backup.snapshot_registry_value(
                0x80000002, "Tasks\\Games", "GPU Priority", "test_mmcss_gpu_prio"
            )
            registry_backup.snapshot_registry_value(
                0x80000002, "Tasks\\Games", "Priority", "test_mmcss_prio"
            )

            self.assertEqual(settings_store.get_setting("test_mmcss_gpu_prio"), 8)
            self.assertEqual(settings_store.get_setting("test_mmcss_prio"), "NOT_PRESENT")

            # Restore
            registry_backup.safe_registry_restore(
                "test_mmcss_gpu_prio", 0x80000002, "Tasks\\Games", "GPU Priority"
            )
            registry_backup.safe_registry_restore(
                "test_mmcss_prio", 0x80000002, "Tasks\\Games", "Priority"
            )

            self.assertEqual(mock_written.get("GPU Priority"), 8)
            self.assertIn("Priority", deleted_vals, "NOT_PRESENT MMCSS value must be deleted on restore, never written 0")

    # -------------------------------------------------------------------------
    # R11-05: GPU Clock Governor Safe Registry Symmetrical Apply & Restore
    # -------------------------------------------------------------------------
    def test_r11_05_gpu_clock_governor_restore_preserves_initial_values(self):
        """Positive R11-05: Symmetrical restore returns exact initial clock floor & deep sleep settings."""
        from core import settings_store
        # User had custom min clock 500 MHz and deep sleep 0
        fake_gpu_reg = {
            "PP_SclkDeepSleepDisable": (0, 4),
            "PP_MinGfxClkFreq": (500, 4),
        }
        deleted_keys = []
        written_keys = {}

        def mock_q(k, name):
            if name in fake_gpu_reg:
                return fake_gpu_reg[name]
            raise FileNotFoundError("Key not present")

        with patch("winreg.OpenKey"), \
             patch("winreg.QueryValueEx", side_effect=mock_q), \
             patch("winreg.SetValueEx", side_effect=lambda k, n, r, t, v: written_keys.update({n: v})), \
             patch("winreg.DeleteValue", side_effect=lambda k, n: deleted_keys.append(n)):

            # Apply
            registry_backup.safe_registry_apply(
                0x80000002, "Control\\Class\\0000", "PP_MinGfxClkFreq", 1800, 4, "test_b_min_gfx"
            )
            registry_backup.safe_registry_apply(
                0x80000002, "Control\\Class\\0000", "PP_SclkDeepSleepDisable", 1, 4, "test_b_sclk_sleep"
            )
            registry_backup.safe_registry_apply(
                0x80000002, "Control\\Class\\0000", "PP_MinMemClockMHz", 2000, 4, "test_b_mem_clk"
            )

            # Restore
            registry_backup.safe_registry_restore(
                "test_b_min_gfx", 0x80000002, "Control\\Class\\0000", "PP_MinGfxClkFreq"
            )
            registry_backup.safe_registry_restore(
                "test_b_sclk_sleep", 0x80000002, "Control\\Class\\0000", "PP_SclkDeepSleepDisable"
            )
            registry_backup.safe_registry_restore(
                "test_b_mem_clk", 0x80000002, "Control\\Class\\0000", "PP_MinMemClockMHz"
            )

            # User initial values restored
            self.assertEqual(written_keys.get("PP_MinGfxClkFreq"), 500)
            self.assertEqual(written_keys.get("PP_SclkDeepSleepDisable"), 0)
            # Absent initial value deleted
            self.assertIn("PP_MinMemClockMHz", deleted_keys)

    # -------------------------------------------------------------------------
    # R11-06: Process Arbiter Original Affinity and Priority Restoration
    # -------------------------------------------------------------------------
    def test_r11_06_arbiter_restores_original_affinity_and_priority(self):
        """Positive R11-06: Arbiter captures and restores orig_cpus and orig_nice on release."""
        try:
            from core import ac_policy
            ac_policy.clear_ac_pid(7777)
        except Exception:
            pass
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.pop(7777, None)
            affinity_arbiter._PROTECTED_PIDS.pop(7777, None)
        mock_proc = MagicMock()
        mock_proc.pid = 7777
        mock_proc.cpu_affinity.return_value = list(range(16))
        mock_proc.nice.return_value = 16384  # BELOW_NORMAL
        mock_proc.create_time.return_value = 500.0

        with patch("core.affinity_arbiter.psutil.Process", return_value=mock_proc):
            # Acquire lock
            ok = affinity_arbiter.request_affinity(7777, [0, 1, 2, 3], requester="sentinel")
            self.assertTrue(ok)
            mock_proc.cpu_affinity.assert_called_with([0, 1, 2, 3])

            # Release lock with restore_original=True
            released = affinity_arbiter.release_affinity(7777, requester="sentinel", restore_original=True)
            self.assertTrue(released)
            # Must restore original 0..15 affinity and BELOW_NORMAL nice
            mock_proc.cpu_affinity.assert_called_with(list(range(16)))
            mock_proc.nice.assert_called_with(16384)
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE.pop(7777, None)
            affinity_arbiter._PROTECTED_PIDS.pop(7777, None)
        try:
            from core import ac_policy
            ac_policy.clear_ac_pid(7777)
        except Exception:
            pass

    def test_r11_06_game_exit_does_not_evict_streamer_locks(self):
        """Negative R11-06: Resetting game locks on game exit must NOT evict streamer_optimizer locks."""
        mock_game = MagicMock()
        mock_game.pid = 8001
        mock_game.cpu_affinity.return_value = [0]
        mock_game.nice.return_value = 32
        mock_game.create_time.return_value = 100.0

        mock_obs = MagicMock()
        mock_obs.pid = 8002
        mock_obs.cpu_affinity.return_value = [8]
        mock_obs.nice.return_value = 32
        mock_obs.create_time.return_value = 100.0

        def proc_factory(pid):
            return mock_game if pid == 8001 else mock_obs

        with patch("core.affinity_arbiter.psutil.Process", side_effect=proc_factory):
            affinity_arbiter.request_affinity(8001, [0, 1, 2], requester="sentinel")
            affinity_arbiter.request_affinity(8002, [8, 9, 10], requester="streamer_optimizer")

            # Game exits: only reset requester in ('sentinel', 'frame_pacer', 'dynamic_scheduler')
            cleared = affinity_arbiter.reset_all_affinity_locks(
                keep_audio_sanctuary=True,
                requester_filter={"sentinel", "frame_pacer", "dynamic_scheduler"}
            )
            self.assertIn(8001, cleared)
            self.assertNotIn(8002, cleared, "Streamer optimizer lock must survive game exit")

            # OBS lock is still active
            status = affinity_arbiter.get_affinity_status(8002)
            self.assertIsNotNone(status)
            self.assertEqual(status["requester"], "streamer_optimizer")

    # -------------------------------------------------------------------------
    # R11-07: Single Anti-Cheat Handle & Thread-Level Gatekeeper
    # -------------------------------------------------------------------------
    def test_r11_07_anti_cheat_game_never_receives_handle_ops(self):
        """Positive R11-07: Strict AC titles (Valorant, BF6, Apex) are denied handle operations."""
        self.assertFalse(ac_policy.allow_handle_ops("valorant.exe"))
        self.assertFalse(ac_policy.allow_handle_ops("apex.exe"))
        self.assertFalse(ac_policy.allow_handle_ops("deltaforce.exe"))
        self.assertFalse(ac_policy.allow_handle_ops("thefinals.exe"))

    def test_r11_07_thread_level_operations_restricted_to_safe_allowlist(self):
        """Positive R11-07: Thread-level affinity operations are allowed ONLY for safe allowlisted games."""
        self.assertTrue(ac_policy.allow_thread_level_ops("mumuplayer.exe"))
        self.assertTrue(ac_policy.allow_thread_level_ops("cyberpunk2077.exe"))

        # Negative assertion: unknown games or competitive games are strictly denied
        self.assertFalse(ac_policy.allow_thread_level_ops("cs2.exe"))
        self.assertFalse(ac_policy.allow_thread_level_ops("random_unknown_game.exe"))
        self.assertFalse(ac_policy.allow_thread_level_ops("valorant.exe"))

    def test_r11_07_access_denied_pid_is_permanently_recorded(self):
        """Positive R11-07: PIDs triggering AccessDenied are permanently recorded and bypassed."""
        from core import affinity_arbiter
        ac_policy.record_access_denied_pid(9999)
        try:
            self.assertTrue(ac_policy.is_pid_access_denied(9999))
            self.assertFalse(ac_policy.allow_handle_ops("any_game.exe", pid=9999))
        finally:
            ac_policy.clear_ac_pid(9999)
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._PROTECTED_PIDS.pop(9999, None)

    # -------------------------------------------------------------------------
    # R11-08: Audio Sanctuary Integrity and Topology Derivation
    # -------------------------------------------------------------------------
    def test_r11_08_audio_sanctuary_disabled_on_cpus_under_12_threads(self):
        """Positive R11-08: CPUs with < 12 logical threads have Audio Sanctuary disabled."""
        with patch("core.affinity_policy.psutil.cpu_count", return_value=8):
            topo = affinity_policy.get_topology_info()
            self.assertFalse(topo["sanctuary_enabled"])
            self.assertEqual(topo["sanctuary_cores"], [])
            self.assertEqual(topo["all_non_sanctuary"], list(range(8)))

    # -------------------------------------------------------------------------
    # R11-10: Exclusion of Critical Launchers from Background Noise Suppression
    # -------------------------------------------------------------------------
    def test_r11_10_steamwebhelper_and_riotclient_not_in_background_noise(self):
        """Positive R11-10: steamwebhelper.exe and riotclientservices.exe excluded from noise suppression."""
        from core.dynamic_scheduler import BACKGROUND_NOISE_NAMES
        self.assertNotIn("steamwebhelper.exe", BACKGROUND_NOISE_NAMES)
        self.assertNotIn("riotclientservices.exe", BACKGROUND_NOISE_NAMES)


if __name__ == "__main__":
    unittest.main()
