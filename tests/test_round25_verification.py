"""
tests/test_round25_verification.py
Comprehensive verification test suite for Round 25 (R25-01 through R25-06).
Validates engine deduplication, UI emoji sanitization, Lucide icon completeness,
timer lock flag reset, delayed game-detected FPS sync, and _call_compat single-execution guard.
"""

import os
import ast
import dis
import glob
import marshal
import unittest
from unittest.mock import MagicMock, patch

import core.pacer_backend as pacer_backend
import core.settings_store as settings_store
import core.optimizer as optimizer
import core.power_modes as power_modes
import ui.lucide_icons as lucide_icons
from ui import _call_compat, _strip_ui_emoji

from PyQt6.QtWidgets import QApplication
_QAPP = QApplication.instance() or QApplication(["", "-platform", "offscreen"])


class TestR25PollDedup(unittest.TestCase):
    """R25-01: Verify requested_fps in _CURRENT_DECISION and poll deduplication across path/AC/VRR."""

    def test_r25_01_pacer_backend_records_requested_fps(self):
        """pacer_backend.apply and release_all store requested_fps in current_decision()."""
        with patch.dict("os.environ", {"SOKARA_TEST_VRR_CLAMP": "1"}), \
             patch("core.pacer_backend.effective_engine", return_value="amd"), \
             patch("core.pacer_backend._frtc_on", return_value=True), \
             patch("core.rtss_pacer_engine.release_limit"), \
             patch("core.pacer_backend._vrr_clamp", return_value=(117, True)):
            res = pacer_backend.apply(144, game_exe=r"C:\Games\Apex\r5apex.exe")
            self.assertEqual(res["requested_fps"], 144)
            self.assertEqual(res["target_fps"], 117)
            dec = pacer_backend.current_decision()
            self.assertEqual(dec.get("requested_fps"), 144)
            self.assertEqual(dec.get("target_fps"), 117)

        with patch("core.rtss_pacer_engine.release_limit"), \
             patch("core.pacer_backend._frtc_off", return_value=True):
            pacer_backend.release_all(game_exe="r5apex.exe")
            dec_rel = pacer_backend.current_decision()
            self.assertEqual(dec_rel.get("requested_fps"), 0)
            self.assertEqual(dec_rel.get("target_fps"), 0)

    def test_r25_01_positive_full_path_vs_basename_skips_reapply(self):
        """Positive (a): Full path in decision vs basename in widget runs poll under auto_skip."""
        from ui.frame_pacer_widget import FramePacerWidget
        from core import frame_pacer

        fake_fpw = MagicMock()
        fake_fpw._last_detected_exe = "game.exe"

        dec = {
            "engine": "rtss",
            "game_exe": r"C:\Program Files\Games\SubDir\Game.exe",
            "target_fps": 117,
            "requested_fps": 117,
        }
        captured = []
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (117 if k == "pacer_user_target_fps" else d)), \
             patch("core.pacer_backend.current_decision", return_value=dec), \
             patch("ui._orig_poll_v2", side_effect=lambda inst: captured.append(frame_pacer._current_pacer_caller())) as mock_orig:
            FramePacerWidget._poll_active_target_v2(fake_fpw)
            mock_orig.assert_called_once()
            self.assertEqual(captured, ["auto_skip"])

    def test_r25_01_positive_protected_ac_game_skips_reapply(self):
        """Positive (b): protected_ac_game.exe in decision matches active AC game and runs poll under auto_skip."""
        from ui.frame_pacer_widget import FramePacerWidget
        from core import frame_pacer

        fake_fpw = MagicMock()
        fake_fpw._last_detected_exe = "VALORANT-Win64-Shipping.exe"

        dec = {
            "engine": "amd",
            "game_exe": "protected_ac_game.exe",
            "target_fps": 144,
            "requested_fps": 144,
        }
        captured = []
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (144 if k == "pacer_user_target_fps" else d)), \
             patch("core.pacer_backend.current_decision", return_value=dec), \
             patch("ui._orig_poll_v2", side_effect=lambda inst: captured.append(frame_pacer._current_pacer_caller())) as mock_orig:
            FramePacerWidget._poll_active_target_v2(fake_fpw)
            mock_orig.assert_called_once()
            self.assertEqual(captured, ["auto_skip"])

    def test_r25_01_positive_vrr_clamped_fps_skips_reapply(self):
        """Positive (c): User requested 144, VRR clamped target_fps to 117 -> runs poll under auto_skip."""
        from ui.frame_pacer_widget import FramePacerWidget
        from core import frame_pacer

        fake_fpw = MagicMock()
        fake_fpw._last_detected_exe = "cyberpunk2077.exe"

        dec = {
            "engine": "rtss",
            "game_exe": r"D:\SteamLibrary\Cyberpunk 2077\bin\x64\Cyberpunk2077.exe",
            "target_fps": 117,
            "requested_fps": 144,
        }
        captured = []
        with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (144 if k == "pacer_user_target_fps" else d)), \
             patch("core.pacer_backend.current_decision", return_value=dec), \
             patch("ui._orig_poll_v2", side_effect=lambda inst: captured.append(frame_pacer._current_pacer_caller())) as mock_orig:
            FramePacerWidget._poll_active_target_v2(fake_fpw)
            mock_orig.assert_called_once()
            self.assertEqual(captured, ["auto_skip"])

    def test_r25_01_negative_cases_trigger_reapply(self):
        """Negative (a, b, c): User FPS changed, game changed, or target_fps==0 must call underlying poll under auto_start."""
        from ui.frame_pacer_widget import FramePacerWidget
        from core import frame_pacer

        called = []
        with patch("ui._orig_poll_v2", side_effect=lambda inst: called.append(frame_pacer._current_pacer_caller())):
            fake_fpw = MagicMock()
            fake_fpw._last_detected_exe = "game.exe"

            # (a) User FPS changed from 117 to 90
            dec_a = {"engine": "rtss", "game_exe": "game.exe", "target_fps": 117, "requested_fps": 117}
            with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (90 if k == "pacer_user_target_fps" else d)), \
                 patch("core.pacer_backend.current_decision", return_value=dec_a):
                FramePacerWidget._poll_active_target_v2(fake_fpw)
            self.assertEqual(called, ["auto_start"], "Must run poll under auto_start when user FPS changes")

            # (b) Game changed: a.exe vs b.exe
            fake_fpw._last_detected_exe = "b.exe"
            dec_b = {"engine": "rtss", "game_exe": r"C:\Games\a.exe", "target_fps": 117, "requested_fps": 117}
            with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (117 if k == "pacer_user_target_fps" else d)), \
                 patch("core.pacer_backend.current_decision", return_value=dec_b):
                FramePacerWidget._poll_active_target_v2(fake_fpw)
            self.assertEqual(called, ["auto_start", "auto_start"], "Must run poll under auto_start when active game differs")

            # (c) target_fps == 0 (already released)
            fake_fpw._last_detected_exe = "game.exe"
            dec_c = {"engine": "none", "game_exe": "game.exe", "target_fps": 0, "requested_fps": 0}
            with patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (117 if k == "pacer_user_target_fps" else d)), \
                 patch("core.pacer_backend.current_decision", return_value=dec_c):
                FramePacerWidget._poll_active_target_v2(fake_fpw)
            self.assertEqual(called, ["auto_start", "auto_start", "auto_start"], "Must run poll under auto_start when target_fps is 0")


class TestR25EmojiStripAndStaticScan(unittest.TestCase):
    """R25-02: Verify U+26A1 stripping in tray/pacer buttons and static scan of ui/*.py and ui/*.pyc."""

    def test_r25_02_strip_ui_emoji_helper(self):
        """Positive & Negative: _strip_ui_emoji removes U+26A1 and preserves normal text."""
        self.assertEqual(_strip_ui_emoji(" \u26a1 AKTIFKAN PACER"), "AKTIFKAN PACER")
        self.assertEqual(_strip_ui_emoji("\u26a1 MODE: NORMAL"), "MODE: NORMAL")
        self.assertEqual(_strip_ui_emoji("\u26a1 [GAME] VALORANT"), "[GAME] VALORANT")
        # Negative: text without emoji is untouched
        self.assertEqual(_strip_ui_emoji("AKTIFKAN PACER"), "AKTIFKAN PACER")
        self.assertEqual(_strip_ui_emoji("MODE: NORMAL"), "MODE: NORMAL")

    def test_r25_02_tray_and_pacer_button_emoji_stripped(self):
        """Positive: _refresh_tray_menu, sync_target_fps, and _load_status strip U+26A1."""
        from ui.main_window import MainWindow
        from ui.frame_pacer_widget import FramePacerWidget

        class DummyAction:
            def __init__(self, t=""):
                self._t = t
            def text(self):
                return self._t
            def setText(self, t):
                self._t = t

        fake_mw = MagicMock()
        fake_mw.active_game_current = "valorant.exe"
        fake_mw.tray_status_action = DummyAction("\u26a1 MODE: ESPORTS")
        fake_mw.tray_menu = None

        with patch("ui._call_compat", side_effect=lambda fn, inst, *a, **k: inst.tray_status_action.setText("\u26a1 MODE: ESPORTS")):
            MainWindow._refresh_tray_menu(fake_mw)
            self.assertNotIn("\u26a1", fake_mw.tray_status_action.text())
            self.assertEqual(fake_mw.tray_status_action.text(), "MODE: ESPORTS")

        fake_fpw = MagicMock()
        fake_fpw.btn_master_toggle = DummyAction(" \u26a1 AKTIFKAN PACER")
        fake_fpw.btn_toggle_pacer = DummyAction(" \u26a1 AKTIFKAN PACER")

        with patch("ui._call_compat", side_effect=lambda fn, inst, *a, **k: inst.btn_master_toggle.setText(" \u26a1 AKTIFKAN PACER")):
            FramePacerWidget.sync_target_fps(fake_fpw, 117)
            self.assertNotIn("\u26a1", fake_fpw.btn_master_toggle.text())
            self.assertEqual(fake_fpw.btn_master_toggle.text(), "AKTIFKAN PACER")

            FramePacerWidget.sync_target_fps(fake_fpw, 0)
            self.assertNotIn("\u26a1", fake_fpw.btn_master_toggle.text())

            FramePacerWidget._load_status(fake_fpw)
            self.assertNotIn("\u26a1", fake_fpw.btn_master_toggle.text())

    def test_r25_02_static_scan_no_lightning_emoji_in_ui_py_and_pyc(self):
        """Static scan: no string constant in ui/*.py or ui/*.pyc may contain U+26A1 (except token Tuple)."""
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ui_dir = os.path.join(root_dir, "ui")

        # 1. Scan ui/*.py AST
        from tests import _code_index
        for py_path in _code_index.files("ui/*.py"):
            tree = _code_index.py_ast(py_path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
                    if "_EMOJI_TOKENS" in targets:
                        continue
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if "\u26a1" in node.value and node.value not in ("\u26a1 ", "\u26a1"):
                        self.fail(f"Found prohibited U+26A1 in {py_path}: {ascii(node.value)}")

        # 2. Scan ui/*.pyc bytecode constants
        def scan_co(co, src):
            for c in co.co_consts:
                if isinstance(c, str) and "\u26a1" in c:
                    self.fail(f"Found prohibited U+26A1 in {src} ({co.co_name}): {ascii(c)}")
                elif hasattr(c, "co_consts"):
                    scan_co(c, src)

        for pyc_path in _code_index.files("ui/*.pyc"):
            co = _code_index.pyc_code(pyc_path)
            scan_co(co, pyc_path)


class TestR25LucideIconsCompleteness(unittest.TestCase):
    """R25-03: Verify all literal Lucide icon names in UI exist and missing icon logs ICON_MISSING once."""

    def test_r25_03_all_literal_icon_names_in_ui_exist_in_lucide_paths(self):
        """Positive: Scan all literal icon names in ui/*.py and ui/*.pyc; all must be in LUCIDE_PATHS."""
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ui_dir = os.path.join(root_dir, "ui")
        found_icons = set()

        # Scan .py files
        from tests import _code_index
        for py_path in _code_index.files("ui/*.py"):
            tree = _code_index.py_ast(py_path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fn = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                    if fn in ("get_lucide_icon", "get_lucide_pixmap", "get_lucide_svg"):
                        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                            found_icons.add((os.path.basename(py_path), node.args[0].value))

        # Scan .pyc files
        def scan_pyc_icons(co, src):
            ins = list(dis.get_instructions(co))
            for i, inst in enumerate(ins):
                if inst.opname in ("LOAD_GLOBAL", "LOAD_ATTR", "LOAD_METHOD", "LOAD_DEREF", "LOAD_FAST") and \
                   inst.argval in ("get_lucide_icon", "get_lucide_pixmap", "get_lucide_svg"):
                    k = i + 1
                    if k < len(ins) and ins[k].opname == "PUSH_NULL":
                        k += 1
                    if k < len(ins) and ins[k].opname == "LOAD_CONST" and isinstance(ins[k].argval, str) and not ins[k].argval.startswith("#"):
                        found_icons.add((os.path.basename(src), ins[k].argval))
            for c in co.co_consts:
                if hasattr(c, "co_code"):
                    scan_pyc_icons(c, src)

        for pyc_path in _code_index.files("ui/*.pyc"):
            co = _code_index.pyc_code(pyc_path)
            scan_pyc_icons(co, pyc_path)

        self.assertGreaterEqual(len(found_icons), 30, "Should discover literal icon calls across UI")
        missing = [(src, name) for src, name in sorted(found_icons) if name not in lucide_icons.LUCIDE_PATHS]
        self.assertEqual(missing, [], f"Missing icons in LUCIDE_PATHS: {missing}")

        # Explicitly verify the 9 icons from R25-03 produce distinct SVG paths from 'activity'
        activity_svg = lucide_icons.get_lucide_svg("activity")
        for req_icon in ("chevron-up", "chevron-down", "rotate-ccw", "minus", "maximize", "minimize-2", "layers", "wrench", "lightbulb"):
            self.assertIn(req_icon, lucide_icons.LUCIDE_PATHS)
            self.assertNotEqual(lucide_icons.get_lucide_svg(req_icon), activity_svg)

    def test_r25_03_negative_missing_icon_fallback_and_warn_once(self):
        """Negative: Unknown icon name 'tidak-ada' returns non-null pixmap and logs ICON_MISSING once."""
        lucide_icons._MISSING_ICONS_LOGGED.discard("tidak-ada")
        lucide_icons._PIXMAP_CACHE.clear()

        with patch("core.flight_recorder.record_event") as mock_rec:
            pix1 = lucide_icons.get_lucide_pixmap("tidak-ada", color="#FFFFFF", size=18)
            pix2 = lucide_icons.get_lucide_pixmap("tidak-ada", color="#000000", size=20)
            self.assertFalse(pix1.isNull())
            self.assertFalse(pix2.isNull())

            icon_missing_calls = [
                c for c in mock_rec.call_args_list
                if len(c.args) >= 2 and c.args[1] == "ICON_MISSING"
            ]
            self.assertEqual(len(icon_missing_calls), 1, "ICON_MISSING must be logged exactly once per unknown icon name")
            self.assertEqual(icon_missing_calls[0].kwargs.get("level"), "WARN")


class TestR25TimerResolutionLockReset(unittest.TestCase):
    """R25-04: Verify timer_resolution_locked is reset on successful restore and preserved on failure."""

    def test_r25_04_positive_reset_clears_timer_flag_and_syncs_label(self):
        """Positive: apply_manual_system_reset clears timer_resolution_locked and _sync_lock_buttons sets DEFAULT label."""
        from ui.main_window import MainWindow

        settings_store.set_setting("timer_resolution_locked", True)
        with patch("core.native_api.restore_timer_resolution", return_value={"success": True}), \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor", return_value={"success": True}), \
             patch("core.deep_ram_optimizer.purge_all_memory_native", return_value={"success": True}), \
             patch("core.windows_service_suspender.restore_heavy_windows_services", return_value=[]), \
             patch("core.frame_pacer.disable_frame_pacing", return_value={"success": True}):
            res = optimizer.apply_manual_system_reset()
            self.assertTrue(res.get("success", True))
            self.assertFalse(settings_store.get_setting("timer_resolution_locked", False))

        fake_mw = MagicMock()
        fake_mw.btn_lock_timer = MagicMock()
        fake_mw.btn_lock_gpu = MagicMock()
        with patch("core.session_journal.read_journal", return_value={"gpu_floor_locked": False, "timer_locked": False}):
            MainWindow._sync_lock_buttons(fake_mw)
            timer_label = fake_mw.btn_lock_timer.setText.call_args[0][0]
            self.assertIn("[15.6ms DEFAULT]", timer_label)

    def test_r25_04_negative_failed_restore_preserves_timer_flag(self):
        """Negative: If restore_timer_resolution returns False or raises, timer_resolution_locked stays True."""
        settings_store.set_setting("timer_resolution_locked", True)
        with patch("core.native_api.restore_timer_resolution", return_value={"success": False}), \
             patch("core.gpu_clock_lock.restore_gpu_clock_floor", return_value={"success": True}), \
             patch("core.deep_ram_optimizer.purge_all_memory_native", return_value={"success": True}), \
             patch("core.windows_service_suspender.restore_heavy_windows_services", return_value=[]), \
             patch("core.frame_pacer.disable_frame_pacing", return_value={"success": True}):
            optimizer.apply_manual_system_reset()
            self.assertTrue(settings_store.get_setting("timer_resolution_locked", False))

        settings_store.set_setting("timer_resolution_locked", True)
        with patch("core.native_api.restore_timer_resolution", side_effect=RuntimeError("NTDLL failure")):
            with self.assertRaises(RuntimeError):
                optimizer.apply_manual_system_reset()
            self.assertTrue(settings_store.get_setting("timer_resolution_locked", False))


class TestR25GameDetectedDelayedSyncAndToast(unittest.TestCase):
    """R25-05: Verify 2s delayed decision sync and toast without ': DEFAULT'."""

    def test_r25_05_positive_delayed_sync_updates_to_sentinel_decision(self):
        """Positive: Empty decision on first call (144), 117 on second call -> sync_target_fps ends at 117."""
        from ui.main_window import MainWindow

        fake_mw = MagicMock()
        fake_mw.frame_pacer_page = MagicMock()
        fake_mw.frame_pacer_mini_widget = MagicMock()
        fake_mw._sync_dashboard_combo_fps = MagicMock()
        fake_mw.toast = MagicMock()

        decisions = [
            {"target_fps": 0, "game_exe": ""},
            {"target_fps": 117, "requested_fps": 144, "game_exe": "valorant.exe"},
        ]
        scheduled_callbacks = []

        with patch("core.pacer_backend.current_decision", side_effect=lambda: decisions[0]), \
             patch("core.settings_store.get_setting", side_effect=lambda k, d=None: True if k == "pacer_user_enabled" else (144 if k == "pacer_user_target_fps" else d)), \
             patch("core.affinity_arbiter.get_arbiter_summary", return_value="DEFAULT"), \
             patch("core.memory_policy.mark_game_active"), \
             patch("PyQt6.QtCore.QTimer.singleShot", side_effect=lambda ms, cb: scheduled_callbacks.append((ms, cb))):

            MainWindow._on_game_detected(fake_mw, "Valorant", "valorant.exe", 4321)

            # First call used raw user setting 144 because decision was empty
            fake_mw.frame_pacer_page.sync_target_fps.assert_called_with(144)
            # Toast must not include ': DEFAULT'
            toast_msg = fake_mw.toast.show_message.call_args[0][0]
            self.assertEqual(toast_msg, "Valorant terdeteksi")
            self.assertNotIn("DEFAULT", toast_msg)

            # Now sentinel finishes and updates decision to 117
            decisions[0] = decisions[1]
            self.assertEqual(len(scheduled_callbacks), 1)
            self.assertEqual(scheduled_callbacks[0][0], 2000)
            scheduled_callbacks[0][1]()

            # Second sync must update widgets to 117
            fake_mw.frame_pacer_page.sync_target_fps.assert_called_with(117)
            fake_mw.frame_pacer_mini_widget.sync_target_fps.assert_called_with(117)
            fake_mw._sync_dashboard_combo_fps.assert_called_with(117)

    def test_r25_05_negative_game_exited_before_timer_skips_second_sync(self):
        """Negative: If game exited or changed before 2s timer fires, second sync does not overwrite."""
        from ui.main_window import MainWindow

        fake_mw = MagicMock()
        fake_mw.frame_pacer_page = MagicMock()
        fake_mw.frame_pacer_mini_widget = MagicMock()
        fake_mw._sync_dashboard_combo_fps = MagicMock()
        fake_mw._last_detected_exe = ""

        with patch("core.pacer_backend.current_decision", return_value={"target_fps": 117, "game_exe": "valorant.exe"}):
            MainWindow._sync_fps_from_decision(fake_mw, "valorant.exe")
            fake_mw.frame_pacer_page.sync_target_fps.assert_not_called()

        fake_mw._last_detected_exe = "other_game.exe"
        with patch("core.pacer_backend.current_decision", return_value={"target_fps": 117, "game_exe": "valorant.exe"}):
            MainWindow._sync_fps_from_decision(fake_mw, "valorant.exe")
            fake_mw.frame_pacer_page.sync_target_fps.assert_not_called()


class TestR25CallCompatSingleExecution(unittest.TestCase):
    """R25-06: Verify _call_compat only retries on call-site binding TypeError, never internal TypeError."""

    def test_r25_06_positive_zero_arg_slot_runs_once(self):
        """Positive: 0-arg method called with (self, True) executes once."""
        calls = []

        def slot(inst):
            calls.append(1)
            return "done"

        res = _call_compat(slot, object(), True)
        self.assertEqual(res, "done")
        self.assertEqual(len(calls), 1)

    def test_r25_06_negative_internal_typeerror_not_retried(self):
        """Negative: Function raising TypeError('... positional argument ...') inside body runs ONLY ONCE."""
        calls = []

        def buggy_slot(inst):
            calls.append(1)
            raise TypeError("inner function takes 1 positional argument but 2 were given")

        with self.assertRaises(TypeError):
            _call_compat(buggy_slot, object(), True)

        self.assertEqual(len(calls), 1, "buggy_slot must not be executed a second time")


if __name__ == "__main__":
    unittest.main()
