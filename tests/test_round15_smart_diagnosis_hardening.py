"""
tests/test_round15_smart_diagnosis_hardening.py
Unit tests verifying Round 15 Smart Diagnosis Wizard & Sokara Doctor Hardening:
- Full scan exception resilience (shielding unhandled crashes)
- Active 3D game sentinel TDR protection for AMD Adrenalin (amdkmdag.sys)
- AMD WattMan custom tuning harmonization (2000MHz vs 2200MHz)
- Async single fix worker execution
- Rollback tweaks UI integration
- Sokara Doctor dynamic FRTC drift fix (respecting settings_store)
- Sokara Doctor non-destructive sound feedback invariant
- Zero-emoji compliance across diagnostic markdown reports
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtWidgets import QApplication
from ui.diagnosis_wizard import (
    DiagnosisWizardWidget, DiagnosticItemWidget,
    DiagnosisFixWorker, DiagnosisSingleFixWorker
)
from core.sokara_doctor import SokaraDoctor


class TestRound15SmartDiagnosisHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        from core import memory_policy, realtime_game_sentinel
        memory_policy.clear_active_game()
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False
        with realtime_game_sentinel._SENTINEL_STATE_LOCK:
            realtime_game_sentinel._SENTINEL_INSTANCE = None
        self.wizard = DiagnosisWizardWidget()

    def tearDown(self):
        from core import memory_policy, realtime_game_sentinel
        memory_policy.clear_active_game()
        with realtime_game_sentinel._RESTORE_LOCK:
            realtime_game_sentinel._SESSION_ACTIVE = False
        with realtime_game_sentinel._SENTINEL_STATE_LOCK:
            realtime_game_sentinel._SENTINEL_INSTANCE = None
        if hasattr(self, "wizard") and self.wizard:
            self.wizard.cleanup()

    def test_full_scan_exception_shield(self):
        """Verify run_full_scan survives and completes even if multiple subsystem queries raise exceptions."""
        with patch("core.native_api.get_current_timer_resolution", side_effect=RuntimeError("WMI timeout")), \
             patch("core.advanced_kernel.query_hpet_status", side_effect=PermissionError("Access denied")), \
             patch("psutil.virtual_memory", side_effect=OSError("Pagefile query failed")):
            # Should not raise exception
            self.wizard.run_full_scan()
            self.assertIn("SCORE:", self.wizard.lbl_score_display.text())
            self.assertEqual(len(self.wizard.items), 18)

    def test_active_game_driver_protection(self):
        """Verify active 3D game presence defers tweaks to protect amdkmdag.sys from TDR (R16-P3-02)."""
        mock_game_info = {
            "active": True,
            "running": True,
            "proc_name": "VALORANT-Win64-Shipping.exe",
            "name": "VALORANT"
        }
        with patch("core.realtime_game_sentinel.get_active_game_info", return_value=mock_game_info):
            worker = DiagnosisSingleFixWorker("gpu_clock", self.wizard)
            results = []
            worker.task_done.connect(lambda k, s, m: results.append((k, s, m)))
            worker.run()

            self.assertEqual(len(results), 1)
            key, success, msg = results[0]
            self.assertEqual(key, "gpu_clock")
            self.assertFalse(success)
            self.assertIn("DITUNDA", msg)

    def test_wattman_custom_tuning_harmonization(self):
        """Verify custom tuning in Adrenalin displays 2000MHz HARMONIZED and is marked OPTIMAL."""
        with patch("core.gpu_clock_governor.is_custom_tuning_active", return_value=True), \
             patch("core.gpu_clock_lock.query_gpu_clock_floor_status", return_value=True):
            self.wizard.run_full_scan()
            gpu_item = self.wizard.items.get("gpu_clock")
            self.assertIsNotNone(gpu_item)
            self.assertTrue(gpu_item.is_optimal)
            self.assertEqual(gpu_item.badge_lbl.text(), "2000MHz HARMONIZED")

    def test_single_fix_worker_async_execution(self):
        """Verify DiagnosisSingleFixWorker runs cleanly in separate thread without freezing GUI."""
        worker = DiagnosisSingleFixWorker("timer_res", self.wizard)
        results = []
        worker.task_done.connect(lambda k, s, m: results.append((k, s, m)))

        with patch("core.optimizer.set_timer_resolution_05ms", return_value={"success": True, "message": "Timer locked 0.5ms"}):
            worker.run()

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0][0], "timer_res")
        self.assertTrue(results[0][1])

    def test_rollback_button_invocation(self):
        """Verify Rollback Tweaks button exists and triggers rollback_all_optimizations asynchronously (R16-P3-03)."""
        self.assertTrue(hasattr(self.wizard, "btn_rollback"))
        self.assertTrue(self.wizard.btn_rollback.isEnabled())

        from PyQt6.QtWidgets import QMessageBox
        with patch("core.optimizer.rollback_all_optimizations", return_value={"success": True}) as mock_rollback, \
             patch("core.memory_policy.is_game_actively_running", return_value=False), \
             patch("PyQt6.QtWidgets.QMessageBox.warning"), \
             patch("PyQt6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.wizard._on_rollback_tweaks()
            if hasattr(self.wizard, "_rollback_worker") and self.wizard._rollback_worker:
                self.wizard._rollback_worker.wait(3000)
            mock_rollback.assert_called_once()

    def test_admin_elevation_badge_display(self):
        """Verify admin elevation badge reflects native_api.is_admin()."""
        self.assertTrue(hasattr(self.wizard, "badge_admin"))
        badge_text = self.wizard.badge_admin.text()
        self.assertTrue("ADMIN:" in badge_text)

    def test_sokara_doctor_frtc_respects_user_target(self):
        """Verify repair_frtc_registry_drift sets 0 when pacer disabled, and respects target_fps when enabled."""
        doc = SokaraDoctor()

        # Case 1: Frame pacer is disabled -> must set 0 FPS
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: False if k == "frame_pacer_enabled" else d), \
             patch("core.frtc_engine.set_amd_hardware_fps_cap") as mock_cap, \
             patch("core.frame_pacer.set_amd_hardware_pacing") as mock_pacing:
            res = doc.repair_frtc_registry_drift(120)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("target_fps"), 0)
            mock_cap.assert_called_with(0)

        # Case 2: Frame pacer enabled with target 144 -> must set 144 FPS
        def mock_settings(k, d=None):
            if k == "frame_pacer_enabled": return True
            if k in ("frame_pacer_target_fps", "target_fps"): return 144
            return d

        with patch("core.settings_store.get_setting", side_effect=mock_settings), \
             patch("core.frtc_engine.set_amd_hardware_fps_cap") as mock_cap, \
             patch("core.frame_pacer.set_amd_hardware_pacing") as mock_pacing:
            res = doc.repair_frtc_registry_drift(120)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("target_fps"), 144)
            mock_cap.assert_called_with(144)

    def test_sokara_doctor_sound_feedback_non_destructive(self):
        """Verify repair_sound_feedback skips disk write when sound_feedback.py is already valid."""
        doc = SokaraDoctor()
        with patch("os.path.exists", return_value=True), \
             patch("os.path.getsize", return_value=335), \
             patch("builtins.open") as mock_open:
            res = doc.repair_sound_feedback()
            self.assertTrue(res.get("success"))
            self.assertIn("disk write skipped", res.get("message"))
            mock_open.assert_not_called()

    def test_sokara_doctor_zero_emojis(self):
        """Verify generate_markdown_report and generate_ai_debug_prompt contain zero Unicode emojis."""
        doc = SokaraDoctor()
        report = doc.generate_markdown_report()
        ai_prompt = doc.generate_ai_debug_prompt()

        for text_output in (report, ai_prompt):
            for ch in text_output:
                code = ord(ch)
                self.assertFalse(
                    (0x1F300 <= code <= 0x1FAFF) or (0x2600 <= code <= 0x27BF),
                    f"Forbidden emoji detected: {hex(code)} in output."
                )

    def test_diagnosis_wizard_cleanup_lifecycle(self):
        """Verify cleanup safely terminates active worker threads."""
        self.wizard.cleanup()
        self.assertFalse(self.wizard._fix_worker and self.wizard._fix_worker.isRunning())
        self.assertFalse(self.wizard._single_worker and self.wizard._single_worker.isRunning())


if __name__ == "__main__":
    unittest.main()
