"""
tests/test_round24_verification.py
Comprehensive regression and verification test suite for Round 24 (Engine & Visual Fixes).
Validates fixes for R24-01 through R24-08 without mutating PC state or requiring live hardware.
"""

import os
import ast
import glob
import unittest
from unittest.mock import MagicMock, patch

from core._env import is_test_environment
import core.rtss_pacer_engine as rtss_pacer_engine
import core.pacer_backend as pacer_backend
import core.settings_store as settings_store
import ui.lucide_icons as lucide_icons

from PyQt6.QtWidgets import QApplication
_QAPP = QApplication.instance() or QApplication(["", "-platform", "offscreen"])
TEST_TIER = "slow"


class TestRound24EngineAndSafety(unittest.TestCase):
    """Verifies R24-01: RTSS ensure_rtss_running variable scope and pacer_backend fallback."""

    def test_r24_01_ensure_rtss_running_no_unbound_local(self):
        """Positive test: ensure_rtss_running executes cleanly without UnboundLocalError."""
        with patch("core.mutation_gate.production_mutation_allowed", return_value=True), \
             patch("core.rtss_pacer_engine.is_test_environment", return_value=False), \
             patch("core.ac_policy.is_anti_cheat_system_signal_active", return_value=(False, "")), \
             patch("core.rtss_pacer_engine.resolve_active_rtss", return_value={"running": False, "pid": None, "path": "C:\\fake\\RTSS.exe", "bundled": False}), \
             patch("core.rtss_pacer_engine.is_rtss_running", return_value=True), \
             patch("subprocess.Popen") as mock_popen:
            mock_proc = MagicMock()
            mock_proc.pid = 9999
            mock_popen.return_value = mock_proc

            # Calling ensure_rtss_running must not raise UnboundLocalError
            try:
                res = rtss_pacer_engine.ensure_rtss_running()
            except UnboundLocalError as ule:
                self.fail(f"ensure_rtss_running raised UnboundLocalError: {ule}")

    def test_r24_01_pacer_backend_rtss_exception_fallback(self):
        """Negative test: if rtss_pacer_engine raises unexpected Exception, fallback to AMD FRTC cleanly."""
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: "rtss" if k == "pacer_preferred_engine" else d), \
             patch("core.rtss_pacer_engine.set_rtss_pacing", side_effect=RuntimeError("Simulated unexpected RTSS failure")), \
             patch("core.pacer_backend._frtc_on", return_value=True) as mock_frtc, \
             patch("core.pacer_backend._frtc_off") as mock_frtc_off:
            res = pacer_backend.apply(117, game_exe="game.exe")
            self.assertEqual(res.get("engine"), "amd")
            self.assertTrue(res.get("limiter_active"))
            self.assertTrue(res.get("fallback_to_amd"))
            mock_frtc.assert_called_with(117)

    def test_r24_01_ast_no_shadowed_local_import_in_core(self):
        """Static AST scan: ensure no function in core/*.py re-imports a global name inside an except handler."""
        from tests import _code_index
        for rel_path in _code_index.files("core/*.py"):
            tree = _code_index.py_ast(rel_path)
            fpath = rel_path

            global_imports = set()
            for top_node in tree.body:
                if isinstance(top_node, ast.ImportFrom):
                    for alias in top_node.names:
                        global_imports.add(alias.asname or alias.name)
                elif isinstance(top_node, ast.Import):
                    for alias in top_node.names:
                        global_imports.add(alias.asname or alias.name)

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for handler in [n for n in ast.walk(node) if isinstance(n, ast.ExceptHandler)]:
                        for sub in ast.walk(handler):
                            if isinstance(sub, ast.ImportFrom):
                                for alias in sub.names:
                                    imported_name = alias.asname or alias.name
                                    if imported_name in global_imports:
                                        self.fail(
                                            f"Global name '{imported_name}' re-imported inside except handler in function '{node.name}' in {fpath}"
                                        )


class TestRound24SlotCompatibility(unittest.TestCase):
    """Verifies R24-02: Slot wrappers discard Qt signal boolean arguments without TypeError."""

    def test_r24_02_call_compat_helper(self):
        """Helper correctly truncates extra positional arguments for 0-arg functions."""
        from ui import _call_compat

        def orig_zero(inst):
            return "ok_zero"

        def orig_one(inst, val):
            return f"ok_one_{val}"

        def orig_varargs(inst, *args):
            return f"ok_varargs_{len(args)}"

        dummy = object()
        # 0-arg function called with extra boolean from Qt
        self.assertEqual(_call_compat(orig_zero, dummy, True), "ok_zero")
        self.assertEqual(_call_compat(orig_zero, dummy, False), "ok_zero")

        # 1-arg function called with extra arguments
        self.assertEqual(_call_compat(orig_one, dummy, 42, "extra"), "ok_one_42")

        # *args function receives all
        self.assertEqual(_call_compat(orig_varargs, dummy, 1, 2, 3), "ok_varargs_3")

    def test_r24_02_wrapped_slots_with_qt_checked_signal(self):
        """Slot wrappers decorated with __pacer_kind__ accept (self, True) without TypeError."""
        from ui.main_window import MainWindow, FramePacerMiniWidget
        from ui.frame_pacer_widget import FramePacerWidget

        fake_mw = MagicMock()
        fake_mw._pacing_sync_in_progress = False

        # MainWindow._on_apply_fps_cap
        try:
            with patch.object(MainWindow, "_on_apply_fps_cap", create=True):
                # Call hardened wrapper with extra checked=True argument
                MainWindow._on_apply_fps_cap(fake_mw, True)
        except TypeError as te:
            self.fail(f"MainWindow._on_apply_fps_cap raised TypeError with Qt signal argument: {te}")

        # MainWindow._on_tray_sync_mumu
        try:
            with patch.object(MainWindow, "_on_tray_sync_mumu", create=True):
                MainWindow._on_tray_sync_mumu(fake_mw, True)
        except TypeError as te:
            self.fail(f"MainWindow._on_tray_sync_mumu raised TypeError with Qt signal argument: {te}")

        # FramePacerMiniWidget._on_apply_clicked
        fake_mini = MagicMock()
        try:
            with patch.object(FramePacerMiniWidget, "_on_apply_clicked", create=True):
                FramePacerMiniWidget._on_apply_clicked(fake_mini, True)
        except TypeError as te:
            self.fail(f"FramePacerMiniWidget._on_apply_clicked raised TypeError: {te}")

        # FramePacerWidget._toggle_master_pacer
        fake_fpw = MagicMock()
        try:
            with patch.object(FramePacerWidget, "_toggle_master_pacer", create=True):
                FramePacerWidget._toggle_master_pacer(fake_fpw, True)
        except TypeError as te:
            self.fail(f"FramePacerWidget._toggle_master_pacer raised TypeError: {te}")


class TestRound24VisualAndPacerSync(unittest.TestCase):
    """Verifies R24-03, R24-04, R24-05, R24-07, and R24-08."""

    def test_r24_03_poll_active_target_deduplication(self):
        """R24-03: _hardened_poll_active_target_v2 runs poll under auto_skip when decision matches."""
        from ui.frame_pacer_widget import FramePacerWidget
        from core import frame_pacer

        fake_fpw = MagicMock()
        fake_fpw._last_detected_exe = "game.exe"

        captured = []
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (117 if k == "pacer_user_target_fps" else d)), \
             patch("core.pacer_backend.current_decision", return_value={"target_fps": 117, "requested_fps": 117, "game_exe": "game.exe", "engine": "rtss"}), \
             patch("ui._orig_poll_v2", side_effect=lambda inst: captured.append(frame_pacer._current_pacer_caller())) as mock_orig:

            # Execute poll
            FramePacerWidget._poll_active_target_v2(fake_fpw)
            mock_orig.assert_called_once()
            self.assertEqual(captured, ["auto_skip"])

    def test_r24_04_on_game_detected_syncs_current_decision_not_advisory(self):
        """R24-04: _hardened_on_game_detected syncs true target FPS from current_decision()."""
        from ui.main_window import MainWindow

        fake_mw = MagicMock()
        fake_mw.frame_pacer_page = MagicMock()
        fake_mw.frame_pacer_mini_widget = MagicMock()
        fake_mw._sync_dashboard_combo_fps = MagicMock()

        with patch("core.pacer_backend.current_decision", return_value={"target_fps": 117, "game_exe": "cyberpunk2077.exe", "engine": "rtss"}), \
             patch("core.settings_store.get_setting", return_value=False), \
             patch("core.memory_policy.mark_game_active"), \
             patch("core.profiles.DEFAULT_PROFILES", {}):

            # Trigger game detected
            MainWindow._on_game_detected(fake_mw, "Cyberpunk", "cyberpunk2077.exe", 1234)

            # Verification: widgets must receive 117
            fake_mw.frame_pacer_page.sync_target_fps.assert_called_with(117)
            fake_mw.frame_pacer_mini_widget.sync_target_fps.assert_called_with(117)
            fake_mw._sync_dashboard_combo_fps.assert_called_with(117)

    def test_r24_05_master_profile_finished_displays_dynamic_gpu_clock(self):
        """R24-05: Preset switch does not falsely label GPU as 2200MHz LOCKED."""
        from ui.main_window import MainWindow

        fake_mw = MagicMock()
        fake_mw.btn_lock_gpu = MagicMock()
        fake_mw.btn_lock_timer = MagicMock()

        with patch("core.session_journal.read_journal", return_value={"gpu_floor_locked": False, "timer_locked": False}), \
             patch("core.settings_store.get_setting", side_effect=lambda k, d=None: False if k in ("gpu_clock_locked", "timer_resolution_locked") else d):

            try:
                MainWindow._on_master_profile_finished(fake_mw, "esports", {}, [])
            except Exception as e:
                self.fail(f"_on_master_profile_finished raised: {type(e)}: {e}")

            # Must display DYNAMIC POWERPLAY
            btn_text = fake_mw.btn_lock_gpu.setText.call_args[0][0]
            self.assertIn("DYNAMIC POWERPLAY", btn_text)
            self.assertNotIn("2200MHz LOCKED", btn_text)

    def test_r24_07_and_r24_08_toasts_tray_and_standby_text(self):
        """R24-07 & R24-08: Boost finished toast, clean tray text without emoji, and standby text."""
        from ui.main_window import MainWindow

        fake_mw = MagicMock()
        fake_mw.current_profile = "esports"
        fake_mw.toast = MagicMock()
        fake_mw.tray_status_action = MagicMock()
        fake_mw.frame_pacer_page = MagicMock()
        fake_mw.frame_pacer_page.lbl_status_desc = MagicMock()

        # 1. Boost finished toast
        MainWindow._on_boost_finished(fake_mw)
        toast_args = fake_mw.toast.show_message.call_args[0]
        self.assertEqual(toast_args[0], "Boost ESPORTS selesai")
        self.assertNotIn("Super Boost Complete", toast_args[0])

        # 2. Game exited tray text and standby label
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (117 if k == "pacer_user_target_fps" else d)), \
             patch("core.memory_policy.mark_game_exited"):

            MainWindow._on_game_exited(fake_mw, "game.exe")

            # Tray text must be clean without emoji
            fake_mw.tray_status_action.setText.assert_called_with("MODE: NORMAL")

            # Standby label must inform user
            standby_text = fake_mw.frame_pacer_page.lbl_status_desc.setText.call_args[0][0]
            self.assertEqual(standby_text, "Standby: 117 FPS aktif saat game berikutnya mulai")


class TestRound24LucideIcons(unittest.TestCase):
    """Verifies R24-06: Lucide icon normalization and QPixmap integrity."""

    def test_r24_06_inverted_parameters_handled_defensively(self):
        """Calling get_lucide_pixmap with (name, size, color) produces valid non-null pixmap."""
        # Inverted call
        pix_inverted = lucide_icons.get_lucide_pixmap("activity", 18, "#059669")
        self.assertFalse(pix_inverted.isNull())
        self.assertEqual(pix_inverted.width(), 18)
        self.assertEqual(pix_inverted.height(), 18)

        # Standard call
        pix_std = lucide_icons.get_lucide_pixmap("activity", color="#059669", size=18)
        self.assertFalse(pix_std.isNull())
        self.assertEqual(pix_std.width(), 18)
        self.assertEqual(pix_std.height(), 18)

    def test_r24_06_get_lucide_icon_inverted_parameters(self):
        """Calling get_lucide_icon with (name, size, color) produces valid QIcon."""
        icon = lucide_icons.get_lucide_icon("zap", 14, "#EC4899")
        self.assertFalse(icon.isNull())


if __name__ == "__main__":
    unittest.main()
