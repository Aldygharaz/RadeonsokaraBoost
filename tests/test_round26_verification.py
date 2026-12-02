"""
tests/test_round26_verification.py
Comprehensive verification test suite for Round 26 (R26-01 through R26-05).
Covers auto_skip poll execution, session_journal attribute verification,
pure Qt/fake object emoji cleaning without mock branches, and strict
timer restore called requirement.
"""

import os
import ast
import glob
import unittest
from unittest.mock import MagicMock, patch

import core.frame_pacer as frame_pacer
import core.pacer_backend as pacer_backend
import core.settings_store as settings_store
import core.optimizer as optimizer
import core.session_journal as session_journal
from ui import _call_compat, _strip_ui_emoji
from ui.frame_pacer_widget import FramePacerWidget
from ui.main_window import MainWindow

from PyQt6.QtWidgets import QApplication, QPushButton
from PyQt6.QtGui import QAction
_QAPP = QApplication.instance() or QApplication(["", "-platform", "offscreen"])


class TestR26PollAutoSkip(unittest.TestCase):
    """R26-01: Verify poll runs under auto_skip context when dedup matches, preserving UI updates."""

    def test_r26_01_positive_decision_match_runs_poll_under_auto_skip(self):
        """Positive: When decision matches, _orig_poll_v2 executes under auto_skip context."""
        fake_fpw = MagicMock()
        fake_fpw._last_detected_exe = "valorant.exe"

        dec = {
            "engine": "amd",
            "game_exe": "protected_ac_game.exe",
            "target_fps": 117,
            "requested_fps": 117,
        }
        captured_caller = []

        def fake_orig(inst):
            captured_caller.append(frame_pacer._current_pacer_caller())

        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (117 if k == "pacer_user_target_fps" else d)), \
             patch("core.pacer_backend.current_decision", return_value=dec), \
             patch("ui._orig_poll_v2", side_effect=fake_orig) as mock_orig:

            FramePacerWidget._poll_active_target_v2(fake_fpw)
            mock_orig.assert_called_once()
            self.assertEqual(captured_caller, ["auto_skip"])
            fake_fpw.sync_target_fps.assert_called_with(117)

    def test_r26_01_positive_auto_skip_pacer_call_does_not_mutate_backend(self):
        """Positive: Calling apply_hot_pacing under auto_skip returns skipped and never calls pacer_backend.apply."""
        with frame_pacer.pacer_caller("auto_skip"):
            with patch("core.pacer_backend.apply") as mock_apply:
                res = frame_pacer.apply_hot_pacing(117, game_exe="game.exe")
                self.assertTrue(res.get("skipped", False))
                mock_apply.assert_not_called()

    def test_r26_01_negative_mismatch_runs_poll_under_auto_start(self):
        """Negative: When user FPS or game differs, poll runs under auto_start context."""
        fake_fpw = MagicMock()
        fake_fpw._last_detected_exe = "cyberpunk2077.exe"

        # User wants 144, but decision was for 90
        dec = {
            "engine": "rtss",
            "game_exe": "cyberpunk2077.exe",
            "target_fps": 90,
            "requested_fps": 90,
        }
        captured_caller = []

        def fake_orig(inst):
            captured_caller.append(frame_pacer._current_pacer_caller())

        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (144 if k == "pacer_user_target_fps" else d)), \
             patch("core.pacer_backend.current_decision", return_value=dec), \
             patch("ui._orig_poll_v2", side_effect=fake_orig) as mock_orig:

            FramePacerWidget._poll_active_target_v2(fake_fpw)
            mock_orig.assert_called_once()
            self.assertEqual(captured_caller, ["auto_start"])

    def test_r26_01_pacer_kind_attribute_preserved(self):
        """Contract: Wrapper must retain __pacer_kind__ == 'auto_start' for caller classification."""
        self.assertEqual(getattr(FramePacerWidget._poll_active_target_v2, "__pacer_kind__", None), "auto_start")


class TestR26SessionJournalAttributeScanAndTimerLock(unittest.TestCase):
    """R26-02: Verify record_timer_locked(False) call and static scan of all session_journal attributes."""

    def test_r26_02_positive_record_timer_locked_updates_real_journal(self):
        """Positive: Successful reset calls record_timer_locked(False) on real session_journal without AttributeError."""
        from core import session_journal
        settings_store.set_setting("timer_resolution_locked", True)

        # Do NOT mock session_journal; spy on record_timer_locked
        with patch.object(session_journal, "record_timer_locked", wraps=session_journal.record_timer_locked) as spy_lock, \
             patch("core.native_api.restore_timer_resolution", return_value={"success": True}), \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor", return_value={"success": True}), \
             patch("core.deep_ram_optimizer.purge_all_memory_native", return_value={"success": True}), \
             patch("core.windows_service_suspender.restore_heavy_windows_services", return_value=[]), \
             patch("core.frame_pacer.disable_frame_pacing", return_value={"success": True}):

            res = optimizer.apply_manual_system_reset()
            self.assertTrue(res.get("success", True))
            spy_lock.assert_called_with(False)
            j_data = session_journal.read_journal()
            self.assertFalse(j_data.get("timer_locked", True))

    def test_r26_02_static_scan_all_session_journal_calls_in_core_and_ui(self):
        """Static scan: Every session_journal.<name> call and imported name in core/*.py and ui/*.py must exist in session_journal."""
        import core.session_journal as sj_mod
        sj_attrs = set(dir(sj_mod))

        from tests import _code_index
        for pattern in ("core/*.py", "ui/*.py"):
            for py_path in _code_index.files(pattern):
                tree = _code_index.py_ast(py_path)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                        if node.value.id == "session_journal":
                            self.assertIn(
                                node.attr,
                                sj_attrs,
                                f"Invalid session_journal attribute '{node.attr}' accessed in {py_path}:{node.lineno}"
                            )
                    elif isinstance(node, ast.ImportFrom) and node.module and "session_journal" in node.module:
                        for alias in node.names:
                            self.assertIn(
                                alias.name,
                                sj_attrs,
                                f"Invalid session_journal imported name '{alias.name}' in {py_path}:{node.lineno}"
                            )


class TestR26CleanEmojiProductionHygiene(unittest.TestCase):
    """R26-03: Verify pure Qt widget and fake object emoji cleaning without mock-specific branches."""

    def test_r26_03_static_ast_no_mock_call_args_in_production_ui(self):
        """Static AST scan: ensure ui/*.py contains zero references to 'call_args'."""
        from tests import _code_index
        for py_path in _code_index.files("ui/*.py"):
            tree = _code_index.py_ast(py_path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr == "call_args":
                    self.fail(f"Mock-specific attribute 'call_args' found in production code {py_path}:{node.lineno}")

    def test_r26_03_clean_emoji_with_real_qt_widgets(self):
        """Positive: Clean emoji operates cleanly on real QPushButton and QAction instances."""
        btn = QPushButton(" \u26a1 AKTIFKAN PACER")
        action = QAction(" \u26a1 MODE: ESPORTS")

        fake_fpw = MagicMock()
        fake_fpw.btn_master_toggle = btn
        fake_fpw.btn_toggle_pacer = None

        with patch("ui._call_compat", side_effect=lambda fn, inst, *a, **k: None):
            FramePacerWidget.sync_target_fps(fake_fpw, 117)
            self.assertEqual(btn.text(), "AKTIFKAN PACER")
            self.assertNotIn("\u26a1", btn.text())

        fake_mw = MagicMock()
        fake_mw.tray_status_action = action
        fake_mw.tray_game_action = None
        fake_mw.tray_menu = None

        with patch("ui._call_compat", side_effect=lambda fn, inst, *a, **k: None):
            MainWindow._refresh_tray_menu(fake_mw)
            self.assertEqual(action.text(), "MODE: ESPORTS")
            self.assertNotIn("\u26a1", action.text())

    def test_r26_03_negative_non_string_text_skipped_without_error(self):
        """Negative: When text() returns non-string (e.g. MagicMock), cleaner does not crash or overwrite."""
        fake_btn = MagicMock()
        # fake_btn.text() returns a MagicMock
        fake_fpw = MagicMock()
        fake_fpw.btn_master_toggle = fake_btn

        with patch("ui._call_compat", side_effect=lambda fn, inst, *a, **k: None):
            FramePacerWidget.sync_target_fps(fake_fpw, 117)
            fake_btn.setText.assert_not_called()


class TestR26TimerRestoreCalledStrictness(unittest.TestCase):
    """R26-04: Verify timer resolution flag is only reset when restore_timer_resolution was actually called."""

    def test_r26_04_negative_success_without_calling_restore_preserves_flag(self):
        """Negative: If wrapped operation succeeds but NEVER calls restore_timer_resolution, flag is NOT reset."""
        from core import native_api
        settings_store.set_setting("timer_resolution_locked", True)

        # Simulate a function wrapped with _run_with_timer_restore_check that does not call native_api.restore_timer_resolution
        from core import _run_with_timer_restore_check

        def dummy_op():
            return {"success": True}

        res = _run_with_timer_restore_check(dummy_op)
        self.assertTrue(res.get("success", True))
        self.assertTrue(settings_store.get_setting("timer_resolution_locked", False), "Must retain lock when restore was not called")

    def test_r26_04_rollback_has_no_unconditional_timer_reset(self):
        """Negative: Rollback all optimizations without calling restore does not clear timer lock."""
        settings_store.set_setting("timer_resolution_locked", True)

        with patch("core.optimizer._orig_rollback_all", return_value={"success": True}, create=True), \
             patch("core.native_api.restore_timer_resolution", side_effect=lambda: False):
            optimizer.rollback_all_optimizations()
            self.assertTrue(settings_store.get_setting("timer_resolution_locked", False))


if __name__ == "__main__":
    unittest.main()
