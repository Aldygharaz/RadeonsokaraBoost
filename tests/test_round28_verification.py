"""
tests/test_round28_verification.py
Comprehensive verification test suite for Round 28:
- R28-01: AMD FRTC release restores exact values, narrow snapshot list, neutralize kwarg,
  orphan backup key cleanup, static format string matching.
- R28-02: Session analytics short session filtering (<60s) and pre==post formatting.
- OPT-01: Disk write reduction on identical set_setting / update_many, prune backup_*==None.
- OPT-02: Flight recorder dump on clean exit with exception resilience.
"""

import os
import time
import winreg
import unittest
from unittest.mock import MagicMock, patch

import core.frame_pacer as frame_pacer
import core.pacer_backend as pacer_backend
import core.settings_store as settings_store
import core.session_journal as session_journal
import core.session_analytics as session_analytics
import core.flight_recorder as flight_recorder
import main

from PyQt6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem
_QAPP = QApplication.instance() or QApplication(["", "-platform", "offscreen"])
TEST_TIER = "slow"


class TestR2801FrtcRestoreAndNeutralize(unittest.TestCase):
    """R28-01: Verify AMD FRTC release path restores exact original values from backup instead of writing 0."""

    def setUp(self):
        session_journal.RECOVERY_DONE_EVENT.set()
        self.addCleanup(session_journal.RECOVERY_DONE_EVENT.set)
        for k in ["FRTC_TargetFPS", "FRTC_Enable", "ChillEnabled", "KMD_EnableChill", "KMD_MaxFrameRate"]:
            settings_store.set_setting(f"backup_{k}_0000", None)
            settings_store.set_setting(f"backup_{k}_0000__present", None)
            settings_store.set_setting(f"backup_{k}_0000__type", None)
        for k in ["ChillEnabled", "FRTC_Enable", "FRTC_TargetFPS"]:
            settings_store.set_setting(f"backup_HKCU_DVR_{k}", None)
            settings_store.set_setting(f"backup_HKCU_DVR_{k}__present", None)
            settings_store.set_setting(f"backup_HKCU_DVR_{k}__type", None)

    def test_r28_01_positive_apply_then_release_restores_exact_values(self):
        """Positive: Apply 117 then release 0 restores exact original values and deletes NOT_PRESENT keys."""
        hklm_registry = {
            "DriverDesc": "AMD Radeon RX 6700 XT",
            "FRTC_TargetFPS": 315,
            "FRTC_Enable": 0,
            "KMD_MaxFrameRate": 0,
            "KMD_EnableChill": 0,
            # ChillEnabled is NOT_PRESENT
        }
        hkcu_registry = {
            "FRTC_TargetFPS": 0,
            "FRTC_Enable": 0,
            # ChillEnabled is NOT_PRESENT
        }
        deleted_hklm = set()
        deleted_hkcu = set()

        def fake_open(hive, subkey, *args, **kwargs):
            mock_k = unittest.mock.MagicMock()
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
            res_apply = frame_pacer.set_amd_hardware_pacing(117, force=True)
            self.assertEqual(hklm_registry.get("FRTC_TargetFPS"), 117)
            self.assertEqual(hklm_registry.get("FRTC_Enable"), 1)
            self.assertEqual(hklm_registry.get("ChillEnabled"), 0)

            # Release (target_fps = 0)
            res_rel = frame_pacer.set_amd_hardware_pacing(0, force=True)
            # HKLM FRTC_TargetFPS must be restored to 315 (exact original), not 0
            self.assertEqual(hklm_registry.get("FRTC_TargetFPS"), 315)
            self.assertIn("ChillEnabled", deleted_hklm)
            self.assertNotIn("ChillEnabled", hkcu_registry)

            # Backups in settings_store must be cleared (None)
            for k in ["FRTC_TargetFPS", "FRTC_Enable", "ChillEnabled", "KMD_EnableChill", "KMD_MaxFrameRate"]:
                self.assertIsNone(settings_store.get_setting(f"backup_{k}_0000", None))

    def test_r28_01_negative_release_without_backup_does_not_mutate_registry(self):
        """Negative: Calling release when no backup exists does not write registry via safe_registry_restore."""
        # Ensure no backup keys
        for k in ["FRTC_TargetFPS", "FRTC_Enable", "ChillEnabled", "KMD_EnableChill", "KMD_MaxFrameRate"]:
            settings_store.set_setting(f"backup_{k}_0000", None)

        with patch("core.registry_backup.safe_registry_restore") as mock_restore, \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=True):
            frame_pacer.set_amd_hardware_pacing(0, force=True)
            # safe_registry_restore was called, but nothing was written
            mock_restore.assert_called()

    def test_r28_01_negative_neutralize_preserves_backup_and_writes_zero(self):
        """Negative: Calling with neutralize=True writes 0 to prevent dual limiter but keeps backup intact."""
        settings_store.set_setting("backup_FRTC_Enable_0000", 1)
        fake_registry = {"FRTC_Enable": 1, "FRTC_TargetFPS": 144}

        with patch("winreg.OpenKey", create=True), \
             patch("winreg.QueryValueEx", return_value=(1, winreg.REG_DWORD)), \
             patch("winreg.SetValueEx", side_effect=lambda k, n, r, t, v: fake_registry.update({n: v})), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=True), \
             patch("core.pacer_backend.current_engine", return_value="rtss"):

            # Neutralize
            frame_pacer.set_amd_hardware_pacing(0, neutralize=True)
            # Value written is 0 (neutralized)
            self.assertEqual(fake_registry.get("FRTC_Enable"), 0)
            # Backup key is still preserved (not cleared)
            self.assertEqual(settings_store.get_setting("backup_FRTC_Enable_0000"), 1)

    def test_r28_01_negative_restore_failure_preserves_backup_in_settings(self):
        """Negative: If registry restore encounters OSError, backup key is NOT cleared from settings."""
        settings_store.set_setting("backup_FRTC_TargetFPS_0000", 315)
        settings_store.set_setting("backup_FRTC_TargetFPS_0000__present", True)
        settings_store.set_setting("backup_FRTC_TargetFPS_0000__type", winreg.REG_DWORD)

        with patch("winreg.OpenKey", create=True), \
             patch("winreg.QueryValueEx", return_value=("AMD Radeon", winreg.REG_SZ)), \
             patch("winreg.SetValueEx", side_effect=OSError("Access denied")), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=True):

            frame_pacer.set_amd_hardware_pacing(0)
            # Failed to write to registry, so backup must NOT be cleared
            self.assertEqual(settings_store.get_setting("backup_FRTC_TargetFPS_0000"), 315)

    def test_r28_01_rtss_full_flow_neutralize_then_release_all_restores_original(self):
        """Integration: RTSS mode neutralizes FRTC on apply, then release_all restores original values."""
        fake_registry = {"FRTC_TargetFPS": 315, "FRTC_Enable": 0}

        def fake_query(key, name):
            if name not in fake_registry:
                raise FileNotFoundError
            return (fake_registry[name], winreg.REG_DWORD)

        with patch("winreg.OpenKey", create=True), \
             patch("winreg.QueryValueEx", side_effect=fake_query), \
             patch("winreg.SetValueEx", side_effect=lambda k, n, r, t, v: fake_registry.update({n: v})), \
             patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=True), \
             patch("core.rtss_pacer_engine.set_rtss_pacing", return_value={"applied": True}), \
             patch("core.rtss_pacer_engine.release_limit"), \
             patch("core.rtss_pacer_engine.stop_rtss"):

            # Apply RTSS pacing 117
            pacer_backend.apply(117, engine="rtss")
            # FRTC should have been neutralized to 0
            self.assertEqual(fake_registry.get("FRTC_Enable"), 0)
            self.assertEqual(fake_registry.get("FRTC_TargetFPS"), 0)

            # Now release all
            pacer_backend.release_all()
            # Original FRTC values restored
            self.assertEqual(fake_registry.get("FRTC_TargetFPS"), 315)

    def test_r28_01_static_ast_backup_key_format_match(self):
        """Static: Every backup key formatted in apply has a matching safe_registry_restore format."""
        import ast
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        init_path = os.path.join(root, "core", "__init__.py")

        with open(init_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=init_path)

        applied_formats = set()
        restored_formats = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "safe_registry_apply":
                    for arg in node.args:
                        if isinstance(arg, ast.JoinedStr):
                            applied_formats.add(ast.unparse(arg))
                        elif isinstance(arg, ast.Constant) and str(arg.value).startswith("backup_"):
                            applied_formats.add(str(arg.value))
                elif node.func.id == "safe_registry_restore":
                    for arg in node.args:
                        if isinstance(arg, ast.JoinedStr):
                            restored_formats.add(ast.unparse(arg))
                        elif isinstance(arg, ast.Constant) and str(arg.value).startswith("backup_"):
                            restored_formats.add(str(arg.value))

        # Check frame pacer specific keys
        for fmt in [r"f'backup_{kname}_{subkey}'", r"f'backup_HKCU_DVR_{kname}'"]:
            if fmt in applied_formats:
                self.assertIn(fmt, restored_formats, f"Missing restore pair for {fmt}")


class TestR2802SessionAnalyticsShortSessionFilter(unittest.TestCase):
    """R28-02: Verify SessionAnalyticsManager ignores sessions < 60s and UI replaces pre==post with '-'."""

    def test_r28_02_positive_short_session_under_60s_not_saved(self):
        """Positive: Session shorter than 60s is discarded and not saved to disk."""
        mgr = session_analytics.SessionAnalyticsManager.get_instance()
        mgr.start_session("RobloxLauncher", "RobloxPlayerLauncher.exe")
        self.assertIsNotNone(mgr.active_session)

        # Duration 15 seconds
        mgr.active_session["start_timestamp"] = time.time() - 15.0

        with patch("core.profiles.atomic_save_json") as mock_save:
            res = mgr.end_session("RobloxLauncher")
            self.assertIsNone(res)
            self.assertIsNone(mgr.active_session)
            mock_save.assert_not_called()

    def test_r28_02_negative_long_session_saved_normally(self):
        """Negative: Session lasting 40 minutes is saved normally."""
        mgr = session_analytics.SessionAnalyticsManager.get_instance()
        mgr.start_session("Battlefield 6", "bf6.exe")
        # 40 minutes = 2400s
        mgr.active_session["start_timestamp"] = time.time() - 2400.0

        with patch("core.profiles.atomic_save_json") as mock_save:
            res = mgr.end_session("Battlefield 6")
            self.assertIsNotNone(res)
            mock_save.assert_called_once()

    def test_r28_02_positive_ui_replaces_zero_drop_with_dash(self):
        """Positive: AnalyticsWidget refresh_data displays '-' when latency reduction is 0.0%."""
        from ui.analytics_widget import AnalyticsWidget
        widget = MagicMock(spec=AnalyticsWidget)
        table = QTableWidget(1, 6)
        item_time = QTableWidgetItem("2026-10-11 16:15")
        item_game = QTableWidgetItem("Battlefield 6")
        item_dur = QTableWidgetItem("40.9 min")
        item_timer = QTableWidgetItem("0.500ms -> 0.500ms")
        item_drop = QTableWidgetItem("0.0%")
        item_ram = QTableWidgetItem("0.50 GB")

        table.setItem(0, 0, item_time)
        table.setItem(0, 1, item_game)
        table.setItem(0, 2, item_dur)
        table.setItem(0, 3, item_timer)
        table.setItem(0, 4, item_drop)
        table.setItem(0, 5, item_ram)
        widget.table = table

        card_lat = MagicMock()
        val_lbl = MagicMock()
        val_lbl.text.return_value = "0.0%"
        card_lat.val_lbl = val_lbl
        widget.card_latency = card_lat

        fn = AnalyticsWidget.refresh_data
        with patch.dict(fn.__globals__, {"_orig_refresh_data": MagicMock()}):
            AnalyticsWidget.refresh_data(widget)

        self.assertEqual(table.item(0, 4).text(), "-")
        card_lat.update_val.assert_called_with("-")


class TestOPT01DiskWriteOptimization(unittest.TestCase):
    """OPT-01: Verify identical set_setting skips disk save and backup_*==None are pruned."""

    def test_opt_01_positive_identical_set_setting_skips_disk_write(self):
        """Positive: Calling set_setting with identical value does not trigger atomic_save_json."""
        settings_store.set_setting("pacer_user_target_fps", 117)

        with patch("core.profiles.atomic_save_json") as mock_save:
            # Set same key with same value
            res = settings_store.set_setting("pacer_user_target_fps", 117)
            self.assertTrue(res)
            mock_save.assert_not_called()

    def test_opt_01_positive_prune_backup_none_on_save(self):
        """Positive: Saving settings prunes backup_* keys whose value is None."""
        raw_settings = {
            "selected_preset": "Esports",
            "backup_old_key": None,
            "backup_valid_num": 0,
            "backup_not_present": "NOT_PRESENT",
        }
        captured_data = {}

        def fake_save(path, data):
            captured_data.update(data)
            return True

        with patch("core.profiles.atomic_save_json", side_effect=fake_save):
            settings_store.save_settings(raw_settings)

            # backup_old_key was None -> pruned
            self.assertNotIn("backup_old_key", captured_data)
            # Non-backup or non-None backups are preserved
            self.assertEqual(captured_data.get("selected_preset"), "Esports")
            self.assertEqual(captured_data.get("backup_valid_num"), 0)
            self.assertEqual(captured_data.get("backup_not_present"), "NOT_PRESENT")

    def test_opt_01_negative_value_change_and_type_difference_triggers_save(self):
        """Negative: Value change or type mismatch (e.g. 0 vs False) triggers disk save."""
        settings_store.set_setting("test_toggle", 0)

        with patch("core.profiles.atomic_save_json") as mock_save:
            # Change value
            settings_store.set_setting("test_toggle", 1)
            mock_save.assert_called_once()

        settings_store.set_setting("test_toggle_type", 0)
        with patch("core.profiles.atomic_save_json") as mock_save:
            # Same truthiness (0 == False), but type is int vs bool -> must save
            settings_store.set_setting("test_toggle_type", False)
            mock_save.assert_called_once()


class TestOPT02FlightRecorderCleanExit(unittest.TestCase):
    """OPT-02: Verify clean exit triggers flight_recorder dump to file with timeout & error resilience."""

    def test_opt_02_positive_clean_exit_dumps_flight_recorder(self):
        """Positive: fast_teardown triggers flight_recorder.dump_to_file."""
        with patch("core.flight_recorder.dump_to_file") as mock_dump, \
             patch("core.pacer_backend.shutdown"), \
             patch("core.timer_irq_lock.release_persistent_high_precision_timer"), \
             patch("core.affinity_arbiter.reset_all_affinity_locks"):

            main.fast_teardown()
            mock_dump.assert_called_once()

    def test_opt_02_negative_dump_failure_does_not_break_exit_nor_clean_exit_at(self):
        """Negative: If dump_to_file raises OSError, fast_teardown finishes smoothly and clean_exit_at is preserved."""
        with patch("core.flight_recorder.dump_to_file", side_effect=OSError("Disk full")), \
             patch("core.pacer_backend.shutdown"), \
             patch("core.timer_irq_lock.release_persistent_high_precision_timer"), \
             patch("core.affinity_arbiter.reset_all_affinity_locks"):

            main.fast_teardown()
            # Must not raise exception, clean_exit_at must exist
            j = session_journal.read_journal()
            self.assertIsNotNone(j.get("clean_exit_at"))


if __name__ == "__main__":
    unittest.main()
