"""
tests/test_sokara_doctor.py
Unit tests for SokaraDoctor diagnostic engine, system integrity scan,
live Zen 2 pipeline diagnostics, error triage, and auto-repair.
"""

import os
import sys
import stat
import json
import tempfile
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from core.sokara_doctor import SokaraDoctor, SOUND_FEEDBACK_EXPECTED_BYTES
from core import affinity_arbiter, profiles, settings_store


class TestSokaraDoctor(unittest.TestCase):

    def setUp(self):
        self.doctor = SokaraDoctor(project_root=root_dir)

    def test_doctor_initialization(self):
        self.assertEqual(self.doctor.project_root, root_dir)
        self.assertTrue(os.path.exists(self.doctor.logs_dir))
        self.assertIn("FPSBooster", self.doctor.appdata_dir)

    def test_scan_system_integrity(self):
        res = self.doctor.scan_system_integrity()
        self.assertIsInstance(res, dict)
        self.assertIn("timestamp", res)
        self.assertIn("overall_status", res)
        self.assertIn("checks", res)
        self.assertIn("issues", res)

        # File invariants check
        invariants = res["checks"].get("file_invariants", {})
        self.assertIn("core/sound_feedback.py", invariants)
        self.assertEqual(invariants["core/sound_feedback.py"]["size_bytes"], SOUND_FEEDBACK_EXPECTED_BYTES)
        self.assertEqual(invariants["core/sound_feedback.py"]["status"], "PASS")

        # Bytecode & syntax integrity check
        bc = res["checks"].get("bytecode_integrity", {})
        self.assertGreater(bc.get("pyc_files_checked", 0), 50)
        self.assertEqual(len(bc.get("pyc_failures", [])), 0)
        self.assertEqual(len(bc.get("py_failures", [])), 0)

        # Module imports check
        imports = res["checks"].get("module_imports", {})
        self.assertIn("core.optimizer", imports)
        self.assertTrue(imports["core.optimizer"]["imported"])
        self.assertIn("core.affinity_arbiter", imports)
        self.assertTrue(imports["core.affinity_arbiter"]["imported"])
        self.assertIn("ui.theme", imports)
        self.assertTrue(imports["ui.theme"]["imported"])

        # Module shadowing check
        shadow = res["checks"].get("module_shadowing", {})
        for lib in ["ctypes", "psutil", "winreg", "json", "threading"]:
            self.assertIn(lib, shadow)
            self.assertFalse(shadow[lib]["shadowed"])

    def test_scan_detects_corrupt_pyc_and_invalid_sound(self):
        with tempfile.TemporaryDirectory() as td:
            core_sub = os.path.join(td, "core")
            os.makedirs(core_sub, exist_ok=True)

            # Corrupted pyc file (invalid magic)
            bad_pyc = os.path.join(core_sub, "bad_module.pyc")
            with open(bad_pyc, "wb") as f:
                f.write(b"CORRUPT_BYTES_XYZ")

            # Corrupted sound_feedback.py (wrong size)
            bad_sf = os.path.join(core_sub, "sound_feedback.py")
            with open(bad_sf, "wb") as f:
                f.write(b"# invalid size\n")

            mock_doc = SokaraDoctor(project_root=td)
            scan = mock_doc.scan_system_integrity()

            # Assert failures detected
            bc = scan["checks"]["bytecode_integrity"]
            self.assertGreaterEqual(len(bc["pyc_failures"]), 1)
            self.assertEqual(scan["checks"]["file_invariants"]["core/sound_feedback.py"]["status"], "FAIL")
            self.assertEqual(scan["overall_status"], "CRITICAL_FAIL")

    def test_repair_sound_feedback(self):
        with tempfile.TemporaryDirectory() as td:
            core_sub = os.path.join(td, "core")
            os.makedirs(core_sub, exist_ok=True)
            sf_target = os.path.join(core_sub, "sound_feedback.py")

            # Initially wrong
            with open(sf_target, "wb") as f:
                f.write(b"wrong")

            mock_doc = SokaraDoctor(project_root=td)
            rep = mock_doc.repair_sound_feedback(sound_feedback_path=sf_target)
            self.assertTrue(rep.get("success"))
            self.assertEqual(os.path.getsize(sf_target), SOUND_FEEDBACK_EXPECTED_BYTES)

    def test_diagnose_live_pipeline(self):
        res = self.doctor.diagnose_live_pipeline()
        self.assertIsInstance(res, dict)
        self.assertIn("hardware", res)
        self.assertIn("ccx_partitioning", res)
        self.assertIn("arbiter", res)
        self.assertIn("audio_sanctuary", res)
        self.assertIn("timer_resolution", res)
        self.assertIn("memory", res)
        self.assertIn("sentinel_and_conflicts", res)

        # Zen 2 Dual-CCX partitioning pairwise mutual disjointness
        ccx = res["ccx_partitioning"]
        self.assertTrue(ccx["strictly_disjoint"], "Zen 2 CCX zones must be strictly pairwise disjoint")
        self.assertEqual(ccx["status"], "PASS")
        self.assertEqual(ccx["game_zone_ccx0"], list(range(8)))
        self.assertEqual(ccx["sanctuary_cores"], [14, 15])

        # Active game detection field
        sentinel_info = res["sentinel_and_conflicts"]
        self.assertIn("active_game", sentinel_info)
        self.assertIn("active_game_detected", sentinel_info["active_game"])

        # Memory metrics
        mem = res["memory"]
        self.assertGreater(mem["total_gb"], 0.0)
        self.assertGreaterEqual(mem["standby_list_mb"], 0.0)
        self.assertIn(mem["pressure_level"], ["NORMAL", "WARNING", "CRITICAL"])

    def test_error_triage_clean_and_corrupt(self):
        # 1. Clean triage
        triage = self.doctor.triage_errors()
        self.assertIsInstance(triage, dict)
        self.assertIn("crash_log_summary", triage)
        self.assertIn("flight_recorder_anomalies", triage)
        self.assertIn("actionable_root_causes", triage)

        # 2. Simulated multi-crash log triage
        with tempfile.TemporaryDirectory() as td:
            mock_doctor = SokaraDoctor(project_root=root_dir, appdata_dir=td)
            crash_file = os.path.join(td, "crash.log")
            with open(crash_file, "w", encoding="utf-8") as f:
                f.write(
                    "--- CRASH LOG ---\n"
                    "json.decoder.JSONDecodeError: Expecting value: line 1 column 1\n"
                    "--- CRASH LOG ---\n"
                    "AttributeError: module 'ui.theme' has no attribute 'COLOR_BG_PRIMARY'\n"
                    "--- CRASH LOG ---\n"
                    "psutil.AccessDenied: (pid=1234)\n"
                )

            # Simulated flight anomaly dump
            anom_file = os.path.join(mock_doctor.logs_dir, "flight_anomaly_test.json")
            with open(anom_file, "w", encoding="utf-8") as f:
                json.dump({"reason": "Frametime variance 42.5ms"}, f)

            try:
                sim_triage = mock_doctor.triage_errors()
                causes = sim_triage.get("actionable_root_causes", [])

                # Verify multiple distinct causes extracted
                defects = [c.get("defect", "") for c in causes]
                has_theme = any("Theme Color" in d for d in defects)
                has_json = any("JSON File" in d for d in defects)
                has_access = any("AccessDenied" in d for d in defects)
                has_anom = any("flight_anomaly_test.json" in d for d in defects)

                self.assertTrue(has_theme, "Must detect theme constant crash")
                self.assertTrue(has_json, "Must detect JSONDecodeError crash")
                self.assertTrue(has_access, "Must detect AccessDenied crash")
                self.assertTrue(has_anom, "Must detect flight anomaly dump")
            finally:
                if os.path.exists(anom_file):
                    os.remove(anom_file)

    def test_repair_corrupted_profiles_isolated(self):
        with tempfile.TemporaryDirectory() as td:
            mock_doctor = SokaraDoctor(project_root=root_dir, appdata_dir=td)
            prof_file = os.path.join(td, "profiles.json")

            # Corrupt with null bytes
            with open(prof_file, "wb") as f:
                f.write(b"\x00" * 256)

            res = mock_doctor.repair_corrupted_profiles(profiles_path=prof_file)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("mode"), "reset_defaults")
            self.assertEqual(len(res.get("profiles_restored", [])), 17)

            with open(prof_file, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self.assertEqual(len(loaded), 17)
            self.assertIn("Delta Force: Hawk Ops", loaded)

    def test_repair_preserves_custom_profiles_when_not_corrupt(self):
        with tempfile.TemporaryDirectory() as td:
            mock_doctor = SokaraDoctor(project_root=root_dir, appdata_dir=td)
            prof_file = os.path.join(td, "profiles.json")

            custom_data = {
                "My Super Custom Game": {
                    "target_fps": 144,
                    "affinity_mode": "CCX0_GAMING",
                }
            }
            with open(prof_file, "w", encoding="utf-8") as f:
                json.dump(custom_data, f)

            # Repair with force=False should non-destructively merge
            res = mock_doctor.repair_corrupted_profiles(force=False, profiles_path=prof_file)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("mode"), "merge")

            with open(prof_file, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self.assertIn("My Super Custom Game", loaded)
            self.assertIn("Delta Force: Hawk Ops", loaded)
            self.assertGreaterEqual(len(loaded), 18)

    def test_repair_handles_readonly_files(self):
        with tempfile.TemporaryDirectory() as td:
            mock_doctor = SokaraDoctor(project_root=root_dir, appdata_dir=td)
            prof_file = os.path.join(td, "profiles.json")

            with open(prof_file, "w", encoding="utf-8") as f:
                f.write("{}")

            # Make read-only
            os.chmod(prof_file, stat.S_IREAD)

            # Repair should succeed without PermissionError
            res = mock_doctor.repair_corrupted_profiles(force=True, profiles_path=prof_file)
            self.assertTrue(res.get("success"))

            # Test session purge on read-only file
            sess_dir = os.path.join(td, "sessions")
            os.makedirs(sess_dir, exist_ok=True)
            bad_sess = os.path.join(sess_dir, "bad_sess.json")
            with open(bad_sess, "wb") as f:
                f.write(b"\x00" * 32)
            os.chmod(bad_sess, stat.S_IREAD)

            purge_res = mock_doctor.repair_purge_corrupted_sessions(sessions_dir=sess_dir)
            self.assertTrue(purge_res.get("success"))
            self.assertEqual(purge_res.get("purged_count"), 1)
            self.assertFalse(os.path.exists(bad_sess))

    def test_repair_stale_arbiter_locks(self):
        fake_pid = 88888888
        import psutil
        while psutil.pid_exists(fake_pid):
            fake_pid -= 1

        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE[fake_pid] = {
                "cpus": [0, 1],
                "requester": "daemon",
                "priority": 70,
                "create_time": 0.0,
            }

        try:
            res = self.doctor.repair_stale_arbiter_locks()
            self.assertTrue(res.get("success"))
            self.assertGreaterEqual(res.get("evicted_locks_count", 0), 1)

            with affinity_arbiter._ARBITER_LOCK:
                self.assertNotIn(fake_pid, affinity_arbiter._ACTIVE_AFFINITY_STATE)
        finally:
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._ACTIVE_AFFINITY_STATE.pop(fake_pid, None)

    def test_export_diagnostic_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            paths = self.doctor.export_diagnostic_bundle(output_dir=td)
            self.assertIn("json_bundle", paths)
            self.assertIn("markdown_report", paths)
            self.assertTrue(os.path.exists(paths["json_bundle"]))
            self.assertTrue(os.path.exists(paths["markdown_report"]))

            with open(paths["json_bundle"], "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("system_integrity", data)
            self.assertIn("live_pipeline", data)
            self.assertIn("error_triage", data)

            with open(paths["markdown_report"], "r", encoding="utf-8") as f:
                md_text = f.read()
            self.assertIn("Sokara Boost Radeon — Diagnostic & Health Audit Report", md_text)
            self.assertIn("Executive Summary", md_text)
            self.assertIn("Live Hardware & Pipeline Diagnostics", md_text)

    def test_ui_doctor_widget_and_dialog_init(self):
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["", "-platform", "offscreen"])

        from ui.sokara_doctor_widget import SokaraDoctorWidget, SokaraDoctorDialog
        widget = SokaraDoctorWidget()
        self.assertIsNotNone(widget.btn_scan)
        self.assertIsNotNone(widget.btn_repair)
        self.assertIsNotNone(widget.btn_export)
        self.assertIsNotNone(widget.btn_rollback)
        self.assertIsNotNone(widget.report_viewer)

        # Test finished callback handler without raising
        widget._on_diagnose_finished({"markdown": "TEST MD", "data": {"system_integrity": {"overall_status": "NOMINAL"}}})
        self.assertIn("TEST MD", widget.report_viewer.toPlainText())

        dialog = SokaraDoctorDialog()
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.windowTitle(), "Sokara Boost — Advanced System Doctor & Debug Toolkit")


if __name__ == "__main__":
    unittest.main()
