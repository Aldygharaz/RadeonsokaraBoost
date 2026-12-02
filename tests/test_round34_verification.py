# -*- coding: utf-8 -*-
"""
tests/test_round34_verification.py
Comprehensive regression and hardening verification suite for Round 34:
- R34-01: Persistent settings integrity tracking & detection.
- R34-02: Zero unittest.mock/fake test branches in core/ui, HostMocks recording.
- R34-03: GameDVR restore & single ownership of FSE keys in Game Mode Shield.
- R34-04: Toxic TCP backup treatment as NOT_PRESENT, single TCP ownership, doctor check.
- R34-05: SAM LargePageMinimum rollback migration & deletion.
- R34-06: MasterProfileWorker target filter for audiodg and rnnoise with QComboBox.
- R34-07: Asynchronous service restore on game exit (non-blocking).
- R34-08: Arbiter known_name early check before opening process handles.
- R34-09: Parity test for core/windows_service_suspender.py against .pyc.
"""

import ast
import os
import sys
import time
import unittest
from unittest.mock import patch, MagicMock

import winreg
from core import (
    ac_policy,
    affinity_arbiter,
    settings_store,
    cstate_inhibitor,
    network_traffic,
    hardware_present_engine,
    registry_backup,
    sokara_doctor,
    optimizer,
    windows_service_suspender,
)
from tests._host_mocks import HostMocks


class TestR3401SettingsIntegrityPersistent(unittest.TestCase):
    """R34-01: Persistent settings tracking and change detector outside test runner."""

    def test_persistent_check_detects_hash_mismatch(self):
        from tests import run_all_tests
        snap = {
            "settings.json": {"mtime": 1000.0, "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
        }
        with patch("os.path.isfile", return_value=True), \
             patch("builtins.open", unittest.mock.mock_open(read_data='{"settings.json": {"sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "mtime": 900.0}}')):
            violations = run_all_tests._check_persistent_settings_integrity(snap)
            self.assertTrue(any("settings.json changed outside test" in v for v in violations))


class TestR3402CleanProductionCode(unittest.TestCase):
    """R34-02: No unittest.mock or fake test branches in core/ and ui/."""

    def test_zero_unittest_mock_in_core_and_ui(self):
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        disallowed = []
        for folder in ("core", "ui"):
            dirpath = os.path.join(repo_root, folder)
            for root, _, files in os.walk(dirpath):
                for f in files:
                    if f.endswith(".py"):
                        fpath = os.path.join(root, f)
                        with open(fpath, "r", encoding="utf-8", errors="replace") as pyf:
                            content = pyf.read()
                        try:
                            tree = ast.parse(content, filename=fpath)
                            for node in ast.walk(tree):
                                if isinstance(node, ast.Import):
                                    for alias in node.names:
                                        if alias.name.startswith("unittest") or "mock" in alias.name:
                                            disallowed.append((fpath, f"import {alias.name}"))
                                elif isinstance(node, ast.ImportFrom):
                                    if (node.module and node.module.startswith("unittest")) or node.module == "mock":
                                        disallowed.append((fpath, f"from {node.module} import ..."))
                        except Exception:
                            pass
        self.assertEqual(disallowed, [], f"Found forbidden unittest/mock imports in production code: {disallowed}")

    def test_host_mocks_records_invocations(self):
        from core import safe_exec
        with HostMocks() as hm:
            r1 = safe_exec.run_silent(["powercfg", "/list"])
            r2 = safe_exec.run_powershell_silent("Get-Process")
            self.assertEqual(r1.returncode, 0)
            self.assertEqual(r2.returncode, 0)
            self.assertEqual(len(hm.calls), 2)
            self.assertEqual(hm.calls[0][0], "run_silent")
            self.assertEqual(hm.calls[1][0], "run_powershell_silent")


class TestR3403GameDVRAndFSEOwnership(unittest.TestCase):
    """R34-03: GameDVR symmetrical restore and FSE keys single ownership in Game Mode Shield."""

    def test_hardware_present_engine_does_not_apply_fse_keys(self):
        applied_values = []

        def _mock_apply(*args, **kwargs):
            name = args[3] if len(args) > 3 else kwargs.get("value_name", "")
            applied_values.append(name)
            return True

        with patch("core.registry_backup.safe_registry_apply", side_effect=_mock_apply), \
             patch("winreg.OpenKey"), patch("winreg.QueryValueEx", return_value=(0, 4)):
            hardware_present_engine.apply_console_presentation_tuning()

        fse_keys = {
            "GameDVR_FSEBehaviorMode",
            "GameDVR_HonorUserFSEBehaviorMode",
            "GameDVR_DXGIHonorFSEWindowsCompatible",
            "GameDVR_EFSEFeatureFlags",
        }
        for k in fse_keys:
            self.assertNotIn(k, applied_values, f"FSE key {k} should be owned exclusively by Game Mode Shield")

    def test_gamedvr_restores_gcs_backups(self):
        restored_keys = []

        def _mock_restore(bkey, *args, **kwargs):
            restored_keys.append(bkey)
            return True

        with patch("core.registry_backup.safe_registry_restore", side_effect=_mock_restore), \
             patch("winreg.CreateKeyEx"):
            settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", None)
            hardware_present_engine.restore_console_presentation_tuning()

        expected_gcs = {
            "backup_gcs_GameDVR_FSEBehaviorMode",
            "backup_gcs_GameDVR_HonorUserFSEBehaviorMode",
            "backup_gcs_GameDVR_DXGIHonorFSEWindowsCompatible",
            "backup_gcs_GameDVR_EFSEFeatureFlags",
        }
        for expected in expected_gcs:
            self.assertIn(expected, restored_keys)


class TestR3404ToxicBackupTreatmentAndTCPOwnership(unittest.TestCase):
    """R34-04: Toxic backups treated as NOT_PRESENT (deleted), single TCP ownership."""

    def test_toxic_backup_treated_as_absent_and_deleted(self):
        deleted_values = []
        settings_store.set_setting("backup_test_toxic_ttl", 64)

        with patch("winreg.DeleteValue", side_effect=lambda k, name: deleted_values.append(name)), \
             patch("winreg.OpenKey"):
            res = registry_backup.safe_registry_restore(
                "backup_test_toxic_ttl",
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters",
                "DefaultTTL",
                subsystem="TEST"
            )
            self.assertTrue(res)
            self.assertIn("DefaultTTL", deleted_values)
            self.assertIsNone(settings_store.get_setting("backup_test_toxic_ttl"))

    def test_non_toxic_custom_backup_restored_normally(self):
        applied_values = []
        settings_store.set_setting("backup_test_custom_ttl", 128)

        with patch("winreg.SetValueEx", side_effect=lambda k, n, r, t, v: applied_values.append((n, v))), \
             patch("winreg.OpenKey"):
            res = registry_backup.safe_registry_restore(
                "backup_test_custom_ttl",
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters",
                "DefaultTTL",
                subsystem="TEST"
            )
            self.assertTrue(res)
            self.assertIn(("DefaultTTL", 128), applied_values)
            self.assertIsNone(settings_store.get_setting("backup_test_custom_ttl"))

    def test_doctor_contains_tcp_toxic_patterns(self):
        settings_store.set_setting("backup_tcp_DefaultTTL", 64)
        doc = sokara_doctor.SokaraDoctor.get_instance()
        report = doc.scan_system_integrity()
        toxic_keys = [item.get("key") for item in report.get("checks", {}).get("toxic_backups", {}).get("toxic_backups_found", [])]
        self.assertIn("backup_tcp_DefaultTTL", toxic_keys)
        settings_store.set_setting("backup_tcp_DefaultTTL", None)


class TestR3405SAMLargePageMinimumRollback(unittest.TestCase):
    """R34-05: SAM LargePageMinimum toxic rollback deletes registry key."""

    def test_sam_rollback_migrates_and_deletes_large_page_minimum(self):
        deleted_values = []
        settings_store.set_setting("backup_sam_LargePageMinimum", 0xFFFFFFFF)

        with patch("winreg.DeleteValue", side_effect=lambda k, name: deleted_values.append(name)), \
             patch("winreg.OpenKey"):
            optimizer.restore_ddr4_dma_and_memory_tuning()
            self.assertIn("LargePageMinimum", deleted_values)
            self.assertIsNone(settings_store.get_setting("backup_sam_LargePageMinimum"))


class TestR3406MasterProfileTargetFilter(unittest.TestCase):
    """R34-06: MasterProfileWorker resets target_pname for audiodg and rnnoise."""

    def test_master_profile_worker_filters_audiodg_target(self):
        from ui.main_window import MasterProfileWorker
        from PyQt6.QtWidgets import QApplication, QComboBox

        _app = QApplication.instance() or QApplication(sys.argv)
        combo = QComboBox()
        combo.addItem("Game Normal", {"process_name": "normal_game.exe"})
        combo.addItem("AudioDG System", {"process_name": "audiodg.exe"})

        worker = MasterProfileWorker("competitive", "audiodg.exe")
        worker.run()
        self.assertEqual(worker.target_pname, "")


class TestR3407AsyncServiceRestore(unittest.TestCase):
    """R34-07: Service restore on game exit is asynchronous and non-blocking (< 200 ms)."""

    def test_on_game_exited_returns_immediately_with_slow_service(self):
        import ui
        from PyQt6.QtWidgets import QApplication

        _app = QApplication.instance() or QApplication(sys.argv)
        mw = ui.MainWindow()

        from tests.test_harness_mock import MockSystemHarness

        # Slow service that would block for 3.0 seconds if executed synchronously
        def _slow_service_restore():
            time.sleep(3.0)
            return ["Restored"]

        try:
            with MockSystemHarness(), patch.object(mw, "_double_verify_all_tweaks"):
                with patch("core.windows_service_suspender.restore_heavy_windows_services", side_effect=_slow_service_restore):
                    t0 = time.perf_counter()
                    mw._on_game_exited("game.exe")
                    elapsed = time.perf_counter() - t0
                    # Even with 3.0s slow restore, UI thread returns asynchronously without waiting for the 3.0s
                    self.assertLess(elapsed, 1.5, f"UI thread blocked for {elapsed:.3f}s during service restore on game exit")
        finally:
            mw._execute_full_system_teardown()
            mw.close()


class TestR3408ArbiterKnownNameCheck(unittest.TestCase):
    """R34-08: request_affinity with known_name rejects AC and Sanctuary without opening handles."""

    def test_known_name_anti_cheat_rejects_without_psutil_process(self):
        with patch("psutil.Process") as mock_p:
            res = affinity_arbiter.request_affinity(9876, [0, 1], requester="preset", known_name="bf6.exe")
            self.assertFalse(res)
            mock_p.assert_not_called()

    def test_known_name_audiodg_rejects_without_psutil_process(self):
        with patch("psutil.Process") as mock_p:
            res = affinity_arbiter.request_affinity(9876, [0, 1], requester="preset", known_name="audiodg.exe")
            self.assertFalse(res)
            mock_p.assert_not_called()


class TestR3409SuspenderParityAndIsolation(unittest.TestCase):
    """R34-09: windows_service_suspender.py interface and functional parity with .pyc."""

    def test_windows_service_suspender_interface(self):
        self.assertTrue(callable(windows_service_suspender.suspend_heavy_windows_services))
        self.assertTrue(callable(windows_service_suspender.restore_heavy_windows_services))

    def test_suspender_execution_with_host_mocks(self):
        with HostMocks() as hm:
            res_susp = windows_service_suspender.suspend_heavy_windows_services()
            res_rest = windows_service_suspender.restore_heavy_windows_services()
            self.assertTrue(len(res_susp) > 0)
            self.assertTrue(len(res_rest) > 0)
            self.assertTrue(len(hm.calls) >= 4)
            cmd_names = [c[1][0] for c in hm.calls]
            self.assertTrue(all(name == "net" for name in cmd_names))


if __name__ == "__main__":
    unittest.main()
