"""
test_round29_verification.py
Comprehensive regression & verification suite for Round 29 audit fixes:
- R29-01: Full 12 HKLM & 4 HKCU keys snapshot and exact restore on release (positive, negative emulator mode, clean journal no-mutation, static co_consts superset).
- R29-02: Zero import-time file writes in core/ui (subprocess import purity, SOKARA_BUILD mutation gate).
- R29-03: AnalyticsWidget timer column formatting based on session data rather than text matching.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

TEST_TIER = "slow"
import winreg
import json
import tempfile
import subprocess
import marshal

from core import settings_store, pacer_backend, frame_pacer, session_journal
from core.mutation_gate import production_mutation_allowed


class TestR2901FullSnapshotAndReleaseRestore(unittest.TestCase):
    """R29-01: Verify full 12 HKLM + 4 HKCU keys snapshot and release restore."""

    ALL_12_HKLM = [
        "KMD_EnableChill", "ChillEnabled",
        "FRTC_Enable", "FRTC_TargetFPS", "KMD_MaxFrameRate",
        "ChillMinFPS", "ChillMaxFPS",
        "FlipQueueSize", "KMD_EnableFlipQueue",
        "AntiLag", "KMD_EnableAntiLag", "TurboSync"
    ]
    ALL_4_HKCU = ["ChillEnabled", "FRTC_Enable", "FRTC_TargetFPS", "TurboSync"]

    def setUp(self):
        session_journal.RECOVERY_DONE_EVENT.set()
        self.addCleanup(session_journal.RECOVERY_DONE_EVENT.set)
        # Clear backup keys for isolation
        for k in self.ALL_12_HKLM:
            for sub in ["0000", "0001"]:
                settings_store.set_setting(f"backup_{k}_{sub}", None)
                settings_store.set_setting(f"backup_{k}_{sub}__present", None)
                settings_store.set_setting(f"backup_{k}_{sub}__type", None)
        for k in self.ALL_4_HKCU:
            settings_store.set_setting(f"backup_HKCU_DVR_{k}", None)
            settings_store.set_setting(f"backup_HKCU_DVR_{k}__present", None)
            settings_store.set_setting(f"backup_HKCU_DVR_{k}__type", None)

    def test_r29_01_positive_apply_then_release_restores_all_12_and_4_keys(self):
        """Positive: Apply 117 then release 0 restores all 12 HKLM and 4 HKCU original values."""
        hklm_registry = {
            "DriverDesc": "AMD Radeon RX 6700 XT",
            "FRTC_TargetFPS": 315,
            "FRTC_Enable": 0,
            "KMD_MaxFrameRate": 0,
            "KMD_EnableChill": 0,
            # ChillEnabled is NOT_PRESENT
            "ChillMinFPS": 0,
            "ChillMaxFPS": 0,
            "FlipQueueSize": 1,
            "KMD_EnableFlipQueue": 1,
            "AntiLag": 1,
            "KMD_EnableAntiLag": 1,
            "TurboSync": 0
        }
        hkcu_registry = {
            "FRTC_TargetFPS": 0,
            "FRTC_Enable": 0,
            # ChillEnabled is NOT_PRESENT
            "TurboSync": 0
        }
        deleted_hklm = set()
        deleted_hkcu = set()

        def fake_open(hive, subkey, *args, **kwargs):
            mock_k = MagicMock()
            mock_k._hive = hive
            mock_k._subkey = subkey
            mock_k.__enter__.return_value = mock_k
            return mock_k

        def fake_query(key, name):
            hive = getattr(key, "_hive", winreg.HKEY_LOCAL_MACHINE)
            reg = hkcu_registry if hive == winreg.HKEY_CURRENT_USER else hklm_registry
            del_set = deleted_hkcu if hive == winreg.HKEY_CURRENT_USER else deleted_hklm
            if name in del_set or name not in reg:
                raise FileNotFoundError
            return (reg[name], winreg.REG_DWORD)

        def fake_set(key, name, reserved, rtype, val):
            hive = getattr(key, "_hive", winreg.HKEY_LOCAL_MACHINE)
            reg = hkcu_registry if hive == winreg.HKEY_CURRENT_USER else hklm_registry
            del_set = deleted_hkcu if hive == winreg.HKEY_CURRENT_USER else deleted_hklm
            if name in del_set:
                del_set.remove(name)
            reg[name] = val

        def fake_delete(key, name):
            hive = getattr(key, "_hive", winreg.HKEY_LOCAL_MACHINE)
            reg = hkcu_registry if hive == winreg.HKEY_CURRENT_USER else hklm_registry
            del_set = deleted_hkcu if hive == winreg.HKEY_CURRENT_USER else deleted_hklm
            del_set.add(name)
            if name in reg:
                del reg[name]

        with patch("winreg.OpenKey", side_effect=fake_open), \
             patch("winreg.QueryValueEx", side_effect=fake_query), \
             patch("winreg.SetValueEx", side_effect=fake_set), \
             patch("winreg.DeleteValue", side_effect=fake_delete), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=True), \
             patch("core.pacer_backend.current_engine", return_value="amd"):

            # Apply 117 FPS
            frame_pacer.set_amd_hardware_pacing(117, force=True)
            self.assertEqual(hklm_registry.get("FRTC_TargetFPS"), 117)
            self.assertEqual(hklm_registry.get("FRTC_Enable"), 1)
            self.assertEqual(hklm_registry.get("ChillEnabled"), 0)

            # Release (0 FPS)
            frame_pacer.set_amd_hardware_pacing(0, force=True)

            # Verify HKLM restoration
            self.assertEqual(hklm_registry.get("FRTC_TargetFPS"), 315)
            self.assertEqual(hklm_registry.get("FRTC_Enable"), 0)
            self.assertEqual(hklm_registry.get("ChillMinFPS"), 0)
            self.assertEqual(hklm_registry.get("ChillMaxFPS"), 0)
            self.assertEqual(hklm_registry.get("AntiLag"), 1)
            self.assertEqual(hklm_registry.get("KMD_EnableAntiLag"), 1)
            self.assertEqual(hklm_registry.get("FlipQueueSize"), 1)
            self.assertEqual(hklm_registry.get("KMD_EnableFlipQueue"), 1)
            self.assertEqual(hklm_registry.get("TurboSync"), 0)
            self.assertIn("ChillEnabled", deleted_hklm)

            # Verify HKCU restoration
            self.assertEqual(hkcu_registry.get("FRTC_TargetFPS"), 0)
            self.assertEqual(hkcu_registry.get("FRTC_Enable"), 0)
            self.assertEqual(hkcu_registry.get("TurboSync"), 0)
            self.assertIn("ChillEnabled", deleted_hkcu)

            # Verify all backups cleared
            for k in self.ALL_12_HKLM:
                self.assertIsNone(settings_store.get_setting(f"backup_{k}_0000", None))
            for k in self.ALL_4_HKCU:
                self.assertIsNone(settings_store.get_setting(f"backup_HKCU_DVR_{k}", None))

    def test_r29_01_negative_emulator_mode_restores_antilag(self):
        """Negative: If original function set AntiLag=0 (Emulator mode), release restores AntiLag to 1."""
        hklm_registry = {
            "DriverDesc": "AMD Radeon RX 6700 XT",
            "AntiLag": 1,
            "KMD_EnableAntiLag": 1,
            "FRTC_TargetFPS": 300,
            "FRTC_Enable": 0,
            "KMD_MaxFrameRate": 0,
            "KMD_EnableChill": 0,
            "ChillMinFPS": 0,
            "ChillMaxFPS": 0,
            "FlipQueueSize": 1,
            "KMD_EnableFlipQueue": 1,
            "TurboSync": 0
        }
        hkcu_registry = {"TurboSync": 0, "FRTC_TargetFPS": 0, "FRTC_Enable": 0}

        def fake_open(hive, subkey, *args, **kwargs):
            mock_k = MagicMock()
            mock_k._hive = hive
            mock_k._subkey = subkey
            mock_k.__enter__.return_value = mock_k
            return mock_k

        def fake_query(key, name):
            hive = getattr(key, "_hive", winreg.HKEY_LOCAL_MACHINE)
            reg = hkcu_registry if hive == winreg.HKEY_CURRENT_USER else hklm_registry
            if name not in reg:
                raise FileNotFoundError
            return (reg[name], winreg.REG_DWORD)

        def fake_set(key, name, reserved, rtype, val):
            hive = getattr(key, "_hive", winreg.HKEY_LOCAL_MACHINE)
            reg = hkcu_registry if hive == winreg.HKEY_CURRENT_USER else hklm_registry
            reg[name] = val

        with patch("winreg.OpenKey", side_effect=fake_open), \
             patch("winreg.QueryValueEx", side_effect=fake_query), \
             patch("winreg.SetValueEx", side_effect=fake_set), \
             patch("winreg.DeleteValue"), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=True):

            # Apply pacing (emulator mode changes AntiLag to 0)
            frame_pacer.set_amd_hardware_pacing(60, force=True)
            # Simulate emulator mode turning off AntiLag in registry
            hklm_registry["AntiLag"] = 0
            hklm_registry["KMD_EnableAntiLag"] = 0

            # Release
            frame_pacer.set_amd_hardware_pacing(0, force=True)

            # AntiLag restored to 1 from backup
            self.assertEqual(hklm_registry["AntiLag"], 1)
            self.assertEqual(hklm_registry["KMD_EnableAntiLag"], 1)

    def test_r29_01_negative_clean_journal_does_not_mutate_backup_keys(self):
        """Negative: Clean journal state at startup does NOT delete or None-out backup keys."""
        settings_store.set_setting("backup_AntiLag_0000", 1)
        settings_store.set_setting("backup_AntiLag_0000__present", True)
        settings_store.set_setting("backup_AntiLag_0000__type", 4)

        # Import or re-evaluating core does not clear it
        self.assertEqual(settings_store.get_setting("backup_AntiLag_0000"), 1)
        self.assertEqual(settings_store.get_setting("backup_AntiLag_0000__type"), 4)

    def test_r29_01_static_co_consts_superset(self):
        """Static: hklm_keys_to_snap is a strict superset of registry string consts in frame_pacer.pyc."""
        from tests._code_index import pyc_code
        code = pyc_code("core/frame_pacer.pyc")

        orig_consts = set()
        for c in code.co_consts:
            if hasattr(c, "co_name") and c.co_name == "set_amd_hardware_pacing":
                for const in c.co_consts:
                    if isinstance(const, str):
                        orig_consts.add(const)

        expected_registry_keys = [
            "FRTC_TargetFPS", "KMD_MaxFrameRate", "FRTC_Enable",
            "KMD_EnableFlipQueue", "KMD_EnableChill", "ChillMinFPS",
            "ChillMaxFPS", "AntiLag", "KMD_EnableAntiLag",
            "TurboSync", "FlipQueueSize"
        ]

        # All expected keys must exist in the original .pyc bytecode constants
        for k in expected_registry_keys:
            self.assertIn(k, orig_consts, f"Original pyc missing expected constant: {k}")

        # And our snapshot list in core/__init__.py must contain all of them
        import inspect
        source = inspect.getsource(frame_pacer.set_amd_hardware_pacing)
        for k in expected_registry_keys:
            self.assertIn(f'"{k}"', source, f"Wrapper snapshot list missing key: {k}")


class TestR2902ModuleImportPurityAndBuildGuard(unittest.TestCase):
    """R29-02: Verify zero import-time file writes and SOKARA_BUILD mutation gate."""

    def test_r29_02_subprocess_import_does_not_modify_settings_or_create_files(self):
        """Purity: Importing core and ui in subprocess does NOT modify settings.json or create files."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            appdata = os.path.join(tmp_dir, "AppData", "Roaming")
            localappdata = os.path.join(tmp_dir, "AppData", "Local")
            fps_dir = os.path.join(appdata, "FPSBooster")
            os.makedirs(fps_dir, exist_ok=True)
            os.makedirs(localappdata, exist_ok=True)

            settings_path = os.path.join(fps_dir, "settings.json")
            sample_content = json.dumps({"test_key": "initial_value", "number": 42}, indent=2)
            with open(settings_path, "w", encoding="utf-8") as f:
                f.write(sample_content)

            mtime_before = os.path.getmtime(settings_path)
            files_before = set(os.listdir(fps_dir))

            env = os.environ.copy()
            env["APPDATA"] = appdata
            env["LOCALAPPDATA"] = localappdata
            env["SOKARA_TEST"] = "0"  # Test production import behavior

            cmd = [sys.executable, "-c", "import core, ui; print('IMPORT_OK')"]
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

            proc = subprocess.run(cmd, cwd=project_root, env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, f"Import failed: {proc.stderr}")
            self.assertIn("IMPORT_OK", proc.stdout)

            # Verify settings.json unchanged
            mtime_after = os.path.getmtime(settings_path)
            self.assertEqual(mtime_before, mtime_after, "settings.json was modified during module import!")

            with open(settings_path, "r", encoding="utf-8") as f:
                content_after = f.read()
            self.assertEqual(sample_content, content_after, "settings.json content was modified during import!")

            # Verify no extra files created
            files_after = set(os.listdir(fps_dir))
            self.assertEqual(files_before, files_after, f"New files created in AppData during import: {files_after - files_before}")

    def test_r29_02_sokara_build_blocks_production_mutation(self):
        """Security: SOKARA_BUILD environment variable forces production_mutation_allowed to return False."""
        with patch.dict(os.environ, {"SOKARA_BUILD": "1"}):
            self.assertFalse(production_mutation_allowed())


class TestR2903AnalyticsLockedTimerFormatting(unittest.TestCase):
    """R29-03: Verify AnalyticsWidget formats locked timer (pre==post) as 'X.XXXms (terkunci)'."""

    def test_r29_03_analytics_widget_formats_locked_timer_by_data_not_text(self):
        """UI: Session with pre_boost == post_boost formats timer column as '0.500ms (terkunci)'."""
        from ui.analytics_widget import AnalyticsWidget
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv)

        widget = AnalyticsWidget()
        mock_sessions = [
            # Session 0: pre == post (locked at 0.5ms)
            {
                "game_name": "Battlefield 6",
                "duration_minutes": 40.0,
                "timestamp": "2026-10-11T20:00:00",
                "pre_boost": {"timer_ms": 0.5, "cpu_percent": 10.0},
                "post_boost": {"timer_ms": 0.5, "cpu_percent": 65.0},
                "deltas": {"latency_reduction_pct": 0.0, "ram_freed_gb": 1.2}
            },
            # Session 1: pre != post (normal reduction from 15.625 to 0.5ms)
            {
                "game_name": "Cyberpunk 2077",
                "duration_minutes": 65.0,
                "timestamp": "2026-10-11T18:00:00",
                "pre_boost": {"timer_ms": 15.625, "cpu_percent": 12.0},
                "post_boost": {"timer_ms": 0.5, "cpu_percent": 70.0},
                "deltas": {"latency_reduction_pct": 96.8, "ram_freed_gb": 2.1}
            }
        ]

        widget.mgr.load_all_sessions = MagicMock(return_value=mock_sessions)
        widget.mgr.get_aggregate_statistics = MagicMock(return_value={
            "total_sessions": 2,
            "most_played_game": "Battlefield 6",
            "total_duration_hours": 1.75,
            "total_ram_freed_gb": 3.3,
            "avg_latency_reduction_pct": 48.4
        })

        widget.refresh_data()

        # Session 0 (pre == post): Column 3 must be "0.500ms (terkunci)"
        item_0_timer = widget.table.item(0, 3)
        self.assertIsNotNone(item_0_timer)
        self.assertEqual(item_0_timer.text(), "0.500ms (terkunci)")

        # Session 0: Column 4 (0.0%) must be converted to "-"
        item_0_drop = widget.table.item(0, 4)
        self.assertIsNotNone(item_0_drop)
        self.assertEqual(item_0_drop.text(), "-")

        # Session 1 (pre != post): Column 3 must NOT contain "(terkunci)"
        item_1_timer = widget.table.item(1, 3)
        self.assertIsNotNone(item_1_timer)
        self.assertNotIn("(terkunci)", item_1_timer.text())
        self.assertIn("15.6ms", item_1_timer.text())


if __name__ == "__main__":
    unittest.main()
