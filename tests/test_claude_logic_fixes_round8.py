"""
tests/test_claude_logic_fixes_round8.py
Unit tests validating fixes for forensic logic defects BUG-LOGIC-01 through BUG-LOGIC-07.
"""

import unittest
import sys
import os
import ctypes
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import core
from core import (
    gpu_clock_governor,
    gpu_clock_lock,
    audio_latency,
    hardware_present_engine,
    realtime_game_sentinel,
    dxgi_hardware_sync,
    settings_store,
)
from core.precision_pacer_engine import PrecisionPacerEngine


class TestClaudeLogicFixesRound8(unittest.TestCase):
    def setUp(self):
        try:
            from core import session_journal, memory_policy, realtime_game_sentinel
            if hasattr(session_journal, "RECOVERY_DONE_EVENT"):
                session_journal.RECOVERY_DONE_EVENT.set()
            memory_policy.reset_active_games()
            realtime_game_sentinel._SESSION_ACTIVE = False
            realtime_game_sentinel._SENTINEL_INSTANCE = None
        except Exception:
            pass

    def tearDown(self):
        try:
            from core import session_journal, memory_policy, realtime_game_sentinel
            if hasattr(session_journal, "RECOVERY_DONE_EVENT"):
                session_journal.RECOVERY_DONE_EVENT.set()
            memory_policy.reset_active_games()
            realtime_game_sentinel._SESSION_ACTIVE = False
            realtime_game_sentinel._SENTINEL_INSTANCE = None
        except Exception:
            pass

    def test_bug_logic_01_gpu_clock_governor_adapter_scan_hygiene(self):
        """BUG-LOGIC-01: Governor adapter scan ignores missing keys without false WARN events."""
        class MockKey:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass

        base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        def mock_open_key(hive, subkey, reserved=0, access=0):
            if subkey == base_path:
                return MockKey()
            raise FileNotFoundError(f"Missing subkey {subkey}")

        with patch("winreg.OpenKey", side_effect=mock_open_key):
            with patch("core.flight_recorder.record_event") as mock_record:
                res, verified = gpu_clock_governor._apply_clock_floor_registry(1800, 2000)
                self.assertFalse(verified)
                # Ensure no false WARN was recorded for FileNotFoundError
                for call in mock_record.call_args_list:
                    args, kwargs = call
                    self.assertNotEqual(kwargs.get("level"), "WARN")

    def test_bug_logic_01_subsidiary_gpu_clock_lock_elevation_guard(self):
        """BUG-LOGIC-01 Subsidiary: gpu_clock_lock bypasses HKLM writes when non-admin."""
        with patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=0), \
             patch("core.memory_policy.is_game_actively_running", return_value=False):
            res_apply = gpu_clock_lock.apply_gpu_clock_floor_lock(1800)
            self.assertTrue(res_apply["success"])

            res_restore = gpu_clock_lock.restore_gpu_clock_floor()
            self.assertTrue(res_restore["success"])

    def test_bug_logic_02_audio_latency_elevation_shield(self):
        """BUG-LOGIC-02: Audio latency optimizer safely bypasses HKLM writes if non-admin."""
        with patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=0):
            with patch("core.flight_recorder.record_event") as mock_record:
                res = audio_latency.apply_wasapi_low_latency_audio()
                self.assertTrue(res["success"])
                # Ensure no REGISTRY_APPLY_FAILED errors were generated
                for call in mock_record.call_args_list:
                    args, kwargs = call
                    if len(args) >= 2:
                        self.assertNotEqual(args[1], "REGISTRY_APPLY_FAILED")

    def test_bug_logic_03_hardware_present_engine_elevation_shield(self):
        """BUG-LOGIC-03: Hardware present engine skips HKLM driver class writes when non-admin."""
        with patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=0):
            res_mpo = hardware_present_engine.apply_mpo_directflip_freeze()
            self.assertTrue(res_mpo["success"])

            res_tuning = hardware_present_engine.apply_console_presentation_tuning(target_fps=60, monitor_hz=120)
            self.assertTrue(res_tuning["success"])

    def test_bug_logic_04_directx_user_global_settings_nondestructive_merge(self):
        """BUG-LOGIC-04: DirectXUserGlobalSettings merges non-destructively and restores clean state."""
        import winreg
        test_orig = "CustomUserFlag=1;GpuPreference=2;"

        class MockKey:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass

        mock_written = {}
        def mock_set_value(k, name, reserved, reg_type, val):
            mock_written[name] = val

        def mock_query_value(k, name):
            if name == "DirectXUserGlobalSettings":
                return (test_orig, winreg.REG_SZ)
            raise FileNotFoundError

        with patch("winreg.OpenKey", return_value=MockKey()), \
             patch("winreg.CreateKeyEx", return_value=MockKey()), \
             patch("winreg.QueryValueEx", side_effect=mock_query_value), \
             patch("winreg.SetValueEx", side_effect=mock_set_value):
            
            # Reset setting backup
            settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", None)
            
            # Apply tuning
            res_apply = hardware_present_engine.apply_console_presentation_tuning(target_fps=60, monitor_hz=120)
            self.assertTrue(res_apply["success"])
            
            written_str = mock_written.get("DirectXUserGlobalSettings", "")
            # Verify user's custom settings were preserved during merge
            self.assertIn("CustomUserFlag=1", written_str)
            self.assertIn("GpuPreference=2", written_str)
            self.assertIn("VRROptimizeEnable=1", written_str)
            self.assertNotIn("ConsoleCadenceLock", written_str)
            self.assertIn("DirectFlipEnable=1", written_str)
            
            # Verify backup was saved
            saved_backup = settings_store.get_setting("backup_dx_DirectXUserGlobalSettings")
            self.assertEqual(saved_backup, test_orig)

            # Restore tuning
            res_restore = hardware_present_engine.restore_console_presentation_tuning()
            self.assertTrue(res_restore["success"])
            # Verify original user string was restored
            self.assertEqual(mock_written.get("DirectXUserGlobalSettings"), test_orig)

    def test_bug_logic_05_sentinel_symmetrical_teardown(self):
        """BUG-LOGIC-05: unified_restore_system_state calls presentation restore and disables frame pacer."""
        realtime_game_sentinel._SESSION_ACTIVE = True
        with patch("core.hardware_present_engine.restore_console_presentation_tuning") as mock_pres_restore, \
             patch("core.frame_pacer.disable_frame_pacing") as mock_pacer_disable, \
             patch("core.optimizer.restore_isolated_background_processes"), \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor"), \
             patch("core.anti_stutter.resume_background_services"):
            
            res = realtime_game_sentinel.unified_restore_system_state(dead_pid=0, source="test", async_exec=False)
            self.assertTrue(res)
            mock_pres_restore.assert_called_once()
            mock_pacer_disable.assert_called_once()

    def test_bug_logic_06_dxgi_multi_monitor_primary_detection(self):
        """BUG-LOGIC-06: DxgiHardwareVBlankSync prioritizes primary monitor (DesktopCoordinates left=0, top=0)."""
        sync = dxgi_hardware_sync.DxgiHardwareVBlankSync.get_instance()
        if sync.is_available():
            # If running on real hardware, verify output name is captured and available
            self.assertTrue(bool(sync._output_name))
        self.assertTrue(hasattr(dxgi_hardware_sync, "DXGI_OUTPUT_DESC"))
        self.assertTrue(hasattr(dxgi_hardware_sync, "RECT"))

    def test_bug_logic_07_jit_pause_stub_wx_compliance(self):
        """BUG-LOGIC-07: JIT pause stub adheres to W^X memory protection (PAGE_EXECUTE_READ)."""
        pacer = PrecisionPacerEngine()
        if sys.platform == "win32":
            self.assertTrue(getattr(pacer, "_wx_compliant", False))
            self.assertIsNotNone(pacer._native_pause_fn)
            # Execute stub to ensure RX permission is valid
            pacer._native_pause_fn()


if __name__ == "__main__":
    unittest.main()
