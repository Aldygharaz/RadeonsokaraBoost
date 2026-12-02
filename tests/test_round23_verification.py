"""
tests/test_round23_verification.py
Regression & Verification Test Suite for Round 23 Audit (R23-01 through R23-03).
Covers:
1. R23-01: pacer_kind decorator, exact caller coverage & runtime attributes.
2. R23-02: Permanent _rb_app_process marker, unblocked release/uncap operations (target_fps <= 0).
3. R23-03: run_diagnostic_doctor.bat UAC self-elevation & app closure warning.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

import core
from core import mutation_gate, frame_pacer
from tests.test_pacer_caller_coverage import EXACT_PACER_CALLERS


class TestRound23Verification(unittest.TestCase):

    def setUp(self):
        self.root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self._orig_mutex = getattr(sys, "_rb_mutex", None)
        self._orig_app_process = getattr(sys, "_rb_app_process", None)

    def tearDown(self):
        sys._rb_mutex = self._orig_mutex
        if self._orig_app_process is not None:
            sys._rb_app_process = self._orig_app_process
        else:
            if hasattr(sys, "_rb_app_process"):
                delattr(sys, "_rb_app_process")

    # =========================================================================
    # R23-01: pacer_kind decorator & exact caller classification
    # =========================================================================

    def test_r23_01_pacer_kind_decorator_sets_context_and_attribute(self):
        """pacer_kind decorator attaches __pacer_kind__ and sets thread-local context during run."""
        captured_kind = None

        @frame_pacer.pacer_kind("auto_release")
        def dummy_action():
            nonlocal captured_kind
            captured_kind = frame_pacer._current_pacer_caller()
            return "success"

        self.assertEqual(getattr(dummy_action, "__pacer_kind__", None), "auto_release")
        result = dummy_action()
        self.assertEqual(result, "success")
        self.assertEqual(captured_kind, "auto_release")

    def test_r23_01_on_game_detected_is_auto_skip(self):
        """MainWindow._on_game_detected must be classified and tagged as auto_skip."""
        from ui.main_window import MainWindow
        self.assertEqual(getattr(MainWindow._on_game_detected, "__pacer_kind__", None), "auto_skip")

    def test_r23_01_teardown_is_auto_release(self):
        """MainWindow._execute_full_system_teardown must be classified and tagged as auto_release."""
        from ui.main_window import MainWindow
        self.assertEqual(getattr(MainWindow._execute_full_system_teardown, "__pacer_kind__", None), "auto_release")

    def test_r23_01_all_exact_callers_are_present_and_tagged(self):
        """Every caller in EXACT_PACER_CALLERS matches its expected kind attribute."""
        import ui
        from ui.main_window import MainWindow, MasterProfileWorker
        from ui.frame_pacer_mini_widget import FramePacerMiniWidget
        from ui.frame_pacer_widget import FramePacerWidget
        from core.poka_yoke_guardian import PokaYokeGuardian
        from core import optimizer, power_modes

        owner_map = {
            "MainWindow": MainWindow,
            "MasterProfileWorker": MasterProfileWorker,
            "FramePacerMiniWidget": FramePacerMiniWidget,
            "FramePacerWidget": FramePacerWidget,
            "PokaYokeGuardian": PokaYokeGuardian,
            "optimizer": optimizer,
            "power_modes": power_modes,
        }

        for reg_key, (owner_name, method_name, expected_kind) in EXACT_PACER_CALLERS.items():
            owner = owner_map.get(owner_name)
            self.assertIsNotNone(owner, f"Missing owner for {owner_name}")
            target_method = getattr(owner, method_name, None)
            self.assertIsNotNone(target_method, f"Missing method {method_name} on {owner_name}")
            self.assertEqual(
                getattr(target_method, "__pacer_kind__", None),
                expected_kind,
                f"Mismatch on {reg_key}: expected {expected_kind}"
            )

    # =========================================================================
    # R23-02: Permanent _rb_app_process marker & unblocked release operations
    # =========================================================================

    def test_r23_02_mutation_gate_allows_release_when_mutex_none(self):
        """Release/uncap operations (target_fps <= 0) must bypass mutation gate even if _rb_mutex is None."""
        sys._rb_mutex = None
        sys._rb_app_process = False

        # Mock winreg writes and test env check
        with patch("core._env.is_test_environment", return_value=False), \
             patch("winreg.OpenKey", create=True) as mock_open, \
             patch("winreg.SetValueEx", create=True) as mock_set:
            mock_key = MagicMock()
            mock_open.return_value.__enter__.return_value = mock_key

            res = frame_pacer.set_amd_hardware_pacing(0)
            self.assertFalse(res.get("blocked", False), "Release operation (target_fps=0) must not be blocked!")

    def test_r23_02_mutation_gate_blocks_apply_outside_app_process(self):
        """Apply operations (target_fps > 0) must be blocked if neither mutex, app marker, nor authorization is present."""
        sys._rb_mutex = None
        sys._rb_app_process = False

        with patch("core._env.is_test_environment", return_value=False), \
             patch("core.mutation_gate.is_mutation_authorized", return_value=False):
            res = frame_pacer.set_amd_hardware_pacing(117)
            self.assertTrue(res.get("blocked", False), "Apply operation (target_fps=117) outside app process must be blocked!")
            self.assertFalse(res.get("success", False))

    def test_r23_02_app_process_marker_allows_mutations_after_mutex_closed(self):
        """Permanent sys._rb_app_process marker allows production mutations after _rb_mutex is closed."""
        sys._rb_mutex = None
        sys._rb_app_process = True

        with patch("core._env.is_test_environment", return_value=False):
            self.assertTrue(mutation_gate.production_mutation_allowed(), "_rb_app_process=True must permit mutations")

    def test_r23_02_main_initializes_app_process_marker(self):
        """main.py must set sys._rb_app_process = True during application startup."""
        main_py_path = os.path.join(self.root_dir, "main.py")
        with open(main_py_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("sys._rb_app_process = True", content)

    # =========================================================================
    # R23-03: Doctor .bat self-elevation & warning message
    # =========================================================================

    def test_r23_03_doctor_bat_contains_uac_and_close_app_notice(self):
        """run_diagnostic_doctor.bat must check admin, self-elevate via PowerShell, and instruct user to close Sokara."""
        bat_path = os.path.join(self.root_dir, "run_diagnostic_doctor.bat")
        with open(bat_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        self.assertIn("net session", content)
        self.assertIn("Start-Process", content)
        self.assertIn("Verb RunAs", content)
        self.assertIn("Harap tutup aplikasi Sokara Boost Radeon terlebih dahulu", content)


if __name__ == "__main__":
    unittest.main()
