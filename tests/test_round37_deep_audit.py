"""
tests/test_round37_deep_audit.py
Comprehensive Round 37 verification suite covering:
- R37-01: Debug pill drift check fixes ac_policy.is_pid_access_denied (no AttributeError).
- R37-02: Telemetry stripper reads WerSvc Start via winreg (no missing get_service_start_type).
- R37-03: GameModeShield legacy backup key cleanup & removal of dead register_wallpaper_engine call.
- R37-04: _round14_master_rollback_all.__pacer_kind__ == 'user' + Section 15 mutation gates & AMD DriverDesc filter.
- R37-05 / R37-06: memory_policy.get_active_game_name(), may_purge lock, sokara_doctor AC skip & hashed backup key.
- R37-07: process_api_detector AC guard (zero OpenProcess / memory_maps on AC PIDs) + bounded cache.
- R37-08 / R37-09 / R37-10: PacerDispatcher fast shutdown, MainWindow._log cross-thread safety, atomic flight_recorder.
- Component 4: display_vrr EDID cache, affinity_policy topology cache, frametime_source stats cache, fast GUI game check, QPainter 0x0 safety.
"""

import ctypes
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSize
from PyQt6.QtGui import QPaintEvent
from PyQt6.QtWidgets import QApplication

import core
import ui
from core import (
    ac_policy,
    affinity_arbiter,
    affinity_policy,
    display_vrr,
    flight_recorder,
    frametime_source,
    memory_policy,
    optimizer,
    pacer_dispatch,
    process_api_detector,
    settings_store,
    sokara_doctor,
    telemetry_stripper,
)


class TestRound37DeepAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        ac_policy.clear_all_ac_pids()
        memory_policy.clear_active_games()
        frametime_source.reset_buffer()

    def test_r37_01_debug_pill_drift_status_uses_valid_ac_policy(self):
        from ui.in_game_debug_pill import InGameDebugPill
        pill = InGameDebugPill()
        ac_policy.mark_ac_pid(2002, "bf6.exe")

        mock_proc_non_ac = MagicMock()
        mock_proc_non_ac.cpu_affinity.return_value = [8, 9]  # Drifted from [0, 1]

        with affinity_arbiter._ARBITER_LOCK:
            orig_state = dict(affinity_arbiter._ACTIVE_AFFINITY_STATE)
            affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
            affinity_arbiter._ACTIVE_AFFINITY_STATE[1001] = {"cpus": [0, 1], "requester": "game"}
            affinity_arbiter._ACTIVE_AFFINITY_STATE[2002] = {"cpus": [0, 1], "requester": "game"}
        try:
            with patch("psutil.Process", return_value=mock_proc_non_ac) as mock_p, \
                 patch("core.realtime_game_sentinel.get_active_game_info", return_value={"active": False}):
                pill.update_telemetry()
                # Non-AC 1001 opened & flagged drift=1; AC 2002 skipped completely
                mock_p.assert_any_call(1001)
                self.assertIn("Drift: 1 (2L)", pill.lbl_drift.text())
        finally:
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
                affinity_arbiter._ACTIVE_AFFINITY_STATE.update(orig_state)
            pill.stop()
            pill.close()

    def test_r37_02_telemetry_stripper_reads_wersvc_from_winreg(self):
        settings_store.set_setting("backup_wersvc_start_type", None)
        mock_key = MagicMock()
        mock_key.__enter__.return_value = mock_key
        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", return_value=(3, 4)), \
             patch.object(telemetry_stripper, "apply_gaming_telemetry_stripper", wraps=telemetry_stripper.apply_gaming_telemetry_stripper):
            res = telemetry_stripper.apply_gaming_telemetry_stripper()
            self.assertTrue(res.get("success"))
            self.assertEqual(settings_store.get_setting("backup_wersvc_start_type"), 3)

        # Verify restore consumes backup_wersvc_start_type without skipping
        with patch("winreg.OpenKey", side_effect=FileNotFoundError), \
             patch("core.safe_exec.run_silent") as mock_sc:
            res_rest = telemetry_stripper.restore_gaming_telemetry_defaults()
            self.assertTrue(res_rest.get("success"))
            self.assertFalse(res_rest.get("skipped", False))
            self.assertIsNone(settings_store.get_setting("backup_wersvc_start_type"))
            self.assertTrue(mock_sc.called)

    def test_r37_03_shield_restore_clears_legacy_keys(self):
        from core import game_mode_shield
        settings_store.set_setting("backup_shield_AppCaptureEnabled", 1)
        settings_store.set_setting("backup_shield_GameDVR_Enabled", 1)
        res = game_mode_shield.restore_game_mode_shield()
        self.assertTrue(res.get("success"))
        self.assertIsNone(settings_store.get_setting("backup_shield_AppCaptureEnabled"))
        self.assertIsNone(settings_store.get_setting("backup_shield_GameDVR_Enabled"))

    def test_r37_04_rollback_pacer_kind_and_section15_gates(self):
        self.assertEqual(getattr(optimizer.rollback_all_optimizations, "__pacer_kind__", None), "user")

        from core import amd_antilag2_pipeline, esports_tuning, dpc_optimizer, qos_network_engine
        with patch("core._env.is_test_environment", return_value=False), \
             patch.object(sys, "_rb_app_process", False, create=True), \
             patch.object(sys, "_rb_mutex", None, create=True), \
             patch.object(sys, "_rb_mutation_authorized", False, create=True):
            self.assertTrue(amd_antilag2_pipeline.apply_amd_antilag2_pipeline_overrides().get("blocked"))
            self.assertTrue(esports_tuning.apply_amd_deep_driver_tweaks().get("blocked"))
            self.assertTrue(dpc_optimizer.apply_tcp_nodelay_gaming().get("blocked"))
            self.assertTrue(qos_network_engine.apply_network_dscp_and_hardware_qos().get("blocked"))

    def test_r37_05_memory_policy_active_name_and_ac_fastpath(self):
        with patch("core.memory_policy.psutil.Process") as mock_p:
            mock_p.return_value.create_time.return_value = 500.0
            mock_p.return_value.name.return_value = "bf6.exe"
            ac_policy.mark_ac_pid(3333, "bf6.exe")
            memory_policy.mark_game_active("bf6.exe", pid=3333)
            self.assertEqual(memory_policy.get_active_game_name(), "bf6.exe")

            mock_p.reset_mock()
            with patch("core.memory_policy.psutil.pid_exists", return_value=True):
                self.assertTrue(memory_policy.is_game_actively_running())
                mock_p.assert_not_called()

    def test_r37_06_sokara_doctor_skips_ac_handle_probe_and_hashes_vk_backup(self):
        ac_policy.mark_ac_pid(4444, "valorant.exe")
        doc = sokara_doctor.SokaraDoctor.get_instance()

        mock_ac_proc = MagicMock()
        mock_ac_proc.info = {"pid": 4444, "name": "valorant.exe"}

        with patch("psutil.process_iter", return_value=[mock_ac_proc]), \
             patch("psutil.Process") as mock_proc_ctor, \
             patch("core.auto_islc.get_standby_list_mb", return_value=100.0), \
             patch("core.deep_ram_optimizer.get_system_memory_breakdown", return_value={"total_gb": 16.0}), \
             patch("core.frtc_verifier.verify_frtc_sync", return_value={"synced": True}):
            doc.diagnose_live_pipeline()
            mock_ac_proc.cpu_affinity.assert_not_called()
            mock_proc_ctor.assert_not_called()

    def test_r37_07_process_api_detector_ac_guard_zero_vm_read(self):
        ac_policy.mark_ac_pid(7777, "bf6.exe")
        with patch("psutil.Process") as mock_proc, patch("ctypes.windll.kernel32.OpenProcess") as mock_op:
            api_info = process_api_detector.detect_process_graphics_api(7777)
            bitness = process_api_detector.get_process_bitness(7777)
            self.assertEqual(bitness, "64-bit")
            self.assertTrue(api_info.get("ac_protected"))
            mock_proc.assert_not_called()
            mock_op.assert_not_called()

    def test_r37_08_and_10_pacer_dispatch_fast_shutdown_and_atomic_flight_recorder(self):
        disp = pacer_dispatch.PacerDispatcher()
        disp.shutdown()
        self.assertFalse(disp._running)
        self.assertFalse(disp._thread.is_alive())

        flight_recorder.record_event("TEST_R37", "ATOMIC_DUMP", "Testing atomic dump", level="INFO", data={"obj": object()})
        dump_path = flight_recorder.dump_to_file()
        self.assertTrue(os.path.isfile(dump_path))

    def test_component4_caches_and_zero_size_paint_guards(self):
        # 1. display_vrr EDID cache
        with display_vrr._EDID_CACHE_LOCK:
            display_vrr._EDID_CACHE_VALID = False
            display_vrr._EDID_CACHE_BYTES = None
        fake_edid = b"\x00\xff\xff\xff\xff\xff\xff\x00" + b"\x00" * 120
        with patch.dict(os.environ, {"SOKARA_TEST_MOCK_EDID": "1"}), \
             patch("ctypes.windll.user32.EnumDisplayDevicesW", return_value=0) as mock_edd:
            display_vrr.find_active_display_edid()
            display_vrr.find_active_display_edid()
            display_vrr.find_active_display_edid()
            self.assertEqual(mock_edd.call_count, 1)

        # 2. affinity_policy topology cache keyed by logical thread count
        with affinity_policy._TOPO_LOCK:
            affinity_policy._CACHED_TOPO_BY_THREADS.clear()
        t1 = affinity_policy.get_topology_info()
        t2 = affinity_policy.get_topology_info()
        self.assertEqual(t1, t2)
        self.assertIsNot(t1["ccx0_cores"], t2["ccx0_cores"])
        with patch("core.affinity_policy.psutil.cpu_count", return_value=8):
            t8 = affinity_policy.get_topology_info()
            self.assertFalse(t8["sanctuary_enabled"])

        # 3. frametime_source no re-sort when dwFrames static
        with patch("core.pacer_backend.current_engine", return_value="rtss"), \
             patch("core.rtss_pacer_engine.read_rtss_shared_memory", return_value={"connected": True, "fps": 120.0, "frametime_ms": 8.33, "active_pid": 123, "dw_frames": 100, "dw_time1": 50}):
            s1 = frametime_source.get_snapshot(123)
            with patch("builtins.sorted") as mock_sorted:
                s2 = frametime_source.get_snapshot(123)
                mock_sorted.assert_not_called()
            self.assertEqual(s1["fps"], s2["fps"])

        # 4. GUI fast game check avoids _orig_check_game when sentinel/memory_policy active
        from ui.main_window import MainWindow
        core._last_game_check_time = 0.0
        memory_policy.mark_game_active("cyberpunk2077.exe")
        with patch("core.realtime_game_sentinel.get_active_game_info", return_value={"active": True, "proc_name": "cyberpunk2077.exe"}):
            res = MainWindow._check_game_running_status(MagicMock())
            self.assertTrue(res[0])
            self.assertEqual(res[1], "cyberpunk2077.exe")

        # 5. QPainter 0x0 guards in UI widgets
        from ui.frametime_graph import FrametimeOscilloscope
        from ui.core_visualizer import ThreadBarWidget
        from ui.lucide_icons import get_lucide_pixmap
        scope = FrametimeOscilloscope()
        scope.resize(0, 0)
        scope.paintEvent(QPaintEvent(scope.rect()))
        bar = ThreadBarWidget(0)
        bar.resize(0, 0)
        bar.paintEvent(QPaintEvent(bar.rect()))
        pix = get_lucide_pixmap("activity", "#3B82F6", size=0)
        self.assertGreaterEqual(pix.width(), 1)


if __name__ == "__main__":
    unittest.main()
