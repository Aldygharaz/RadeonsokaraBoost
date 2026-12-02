"""
tests/test_debug_enhancements.py
Comprehensive test suite verifying all 5 Debugging Tooling Enhancements:
1. Pillar 1: One-Click "Copy AI Debug Prompt" to Clipboard & CLI (--clipboard)
2. Pillar 2: In-Game Mini Debug OSD / Floating Pill (Qt6 frameless, click-through, telemetry)
3. Pillar 3: Automated Crash Blackbox Dump (JSON bundle with 200 events, affinities, memory)
4. Pillar 4: Real-Time Self-Healing & Drift Watchdog (audiodg, game CCX0, 0.5ms timer)
5. Pillar 5: System Tray Quick-Debug Menu (5 debug actions in tray icon context menu)
"""

import os
import sys
import json
import tempfile
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtWidgets import QApplication
_app = QApplication.instance() or QApplication([])

from core.sokara_doctor import SokaraDoctor, copy_to_clipboard
from core import realtime_game_sentinel, affinity_arbiter, flight_recorder
from ui.in_game_debug_pill import InGameDebugPill, get_debug_pill_instance
from main import dump_blackbox_crash, setup_exception_hook


class TestPillar1AIDebugPrompt(unittest.TestCase):
    """Pillar 1: One-Click AI Debug Prompt & Clipboard Verification."""

    def setUp(self):
        self.doctor = SokaraDoctor(project_root=root_dir)

    def test_generate_ai_debug_prompt_contains_all_specs(self):
        prompt = self.doctor.generate_ai_debug_prompt(extra_context={"TestKey": "TestValue"})
        self.assertIsInstance(prompt, str)
        self.assertGreater(len(prompt), 200)

        # Hardware specification invariants
        self.assertIn("Ryzen 7 3700X", prompt)
        self.assertIn("RX 6700 XT", prompt)
        self.assertIn("Dual-CCX", prompt)

        # Active partitioning and latency
        self.assertIn("CCX0", prompt)
        self.assertIn("Audio Sanctuary", prompt)
        self.assertIn("Timer Resolution", prompt)
        self.assertIn("Active System Tweaks", prompt)

        # Additional context
        self.assertIn("TestKey", prompt)
        self.assertIn("TestValue", prompt)

    def test_copy_ai_debug_prompt_to_clipboard(self):
        success, prompt = self.doctor.copy_ai_debug_prompt_to_clipboard()
        self.assertIsInstance(success, bool)
        self.assertIsInstance(prompt, str)
        self.assertIn("Sokara Boost Radeon", prompt)

    def test_copy_to_clipboard_win32_fallback(self):
        # Force fallback to Win32 by mocking pyperclip to None
        with patch.dict("sys.modules", {"pyperclip": None}):
            res = copy_to_clipboard("Test Sokara Win32 Clipboard Fallback")
            if sys.platform == "win32":
                self.assertTrue(res)


class TestPillar2InGameDebugPill(unittest.TestCase):
    """Pillar 2: In-Game Mini Debug OSD / Floating Pill Verification."""

    def setUp(self):
        self.pill = InGameDebugPill()

    def tearDown(self):
        if hasattr(self, "pill") and self.pill:
            self.pill.stop()
            self.pill.close()
            self.pill.deleteLater()

    def test_pill_initialization_and_window_flags(self):
        from PyQt6.QtCore import Qt
        flags = self.pill.windowFlags()
        self.assertTrue(bool(flags & Qt.WindowType.FramelessWindowHint))
        self.assertTrue(bool(flags & Qt.WindowType.WindowStaysOnTopHint))
        # Ensure it is a standalone Tool window, NOT a SubWindow
        self.assertEqual(self.pill.windowType(), Qt.WindowType.Tool)
        self.assertNotEqual(self.pill.windowType(), Qt.WindowType.SubWindow)

        # Check that all 5 segment badges exist
        self.assertIsNotNone(self.pill.lbl_game)
        self.assertIsNotNone(self.pill.lbl_audio)
        self.assertIsNotNone(self.pill.lbl_timer)
        self.assertIsNotNone(self.pill.lbl_gpu)
        self.assertIsNotNone(self.pill.lbl_drift)

    def test_pill_visibility_toggle(self):
        initial_state = self.pill.isVisible()
        self.pill.toggle_visibility()
        self.assertEqual(self.pill.isVisible(), not initial_state)
        self.pill.toggle_visibility()
        self.assertEqual(self.pill.isVisible(), initial_state)

    def test_pill_click_through_toggle(self):
        self.assertFalse(self.pill.is_click_through())
        self.pill.set_click_through(True)
        self.assertTrue(self.pill.is_click_through())
        self.pill.set_click_through(False)
        self.assertFalse(self.pill.is_click_through())

    def test_pill_telemetry_update(self):
        # Must execute cleanly without unhandled exceptions
        self.pill.update_telemetry()
        self.assertTrue(len(self.pill.lbl_game.text()) > 0)
        self.assertTrue(len(self.pill.lbl_audio.text()) > 0)
        self.assertTrue(len(self.pill.lbl_timer.text()) > 0)
        self.assertTrue(len(self.pill.lbl_gpu.text()) > 0)
        self.assertTrue(len(self.pill.lbl_drift.text()) > 0)

    def test_pill_audio_sanctuary_telemetry_no_attribute_error(self):
        # Verify audio badge updates cleanly when query_wasapi_audio_status returns bool
        with patch("core.audio_latency.query_wasapi_audio_status", return_value=True):
            self.pill.update_telemetry()
            self.assertIn("Audio:", self.pill.lbl_audio.text())

    def test_pill_gpu_clock_floor_telemetry(self):
        with patch("core.gpu_clock_lock.get_gpu_clock_lock_status", return_value=True):
            self.pill.update_telemetry()
            self.assertIn("Locked", self.pill.lbl_gpu.text())

    def test_pill_drift_telemetry_detects_drift(self):
        curr_pid = os.getpid()
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._ACTIVE_AFFINITY_STATE[curr_pid] = {
                "cpus": [999],  # Impossible affinity triggers drift detection
                "requester": "daemon",
                "priority": 70,
            }
        try:
            self.pill.update_telemetry()
            self.assertIn("Drift:", self.pill.lbl_drift.text())
        finally:
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._ACTIVE_AFFINITY_STATE.pop(curr_pid, None)

    def test_singleton_getter(self):
        pill1 = get_debug_pill_instance()
        self.assertIsNotNone(pill1)
        self.assertIsInstance(pill1, InGameDebugPill)
        # Verify parent is None so it is independent of MainWindow lifecycle
        self.assertIsNone(pill1.parent())


class TestPillar3CrashBlackboxDump(unittest.TestCase):
    """Pillar 3: Automated Crash Blackbox Dump Verification."""

    def test_dump_blackbox_crash_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            try:
                1 / 0
            except ZeroDivisionError:
                exc_type, exc_val, exc_tb = sys.exc_info()

            dump_path = dump_blackbox_crash(exc_type, exc_val, exc_tb, output_dir=td)
            self.assertTrue(os.path.exists(dump_path))
            self.assertTrue(os.path.basename(dump_path).startswith("blackbox_crash_"))
            self.assertTrue(dump_path.endswith(".json"))

            # Verify contents of JSON bundle
            with open(dump_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.assertIn("dump_timestamp", data)
            self.assertEqual(data["crash_exception"]["type"], "ZeroDivisionError")
            self.assertIn("target_hardware", data)
            self.assertIn("foreground_window", data)
            self.assertIn("thread_affinity_states", data)
            self.assertIn("memory_metrics", data)
            self.assertIn("flight_recorder_events", data)

            # Verify crash.log was written
            crash_log = os.path.join(td, "crash.log")
            self.assertTrue(os.path.exists(crash_log))
            with open(crash_log, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("ZeroDivisionError", content)

    def test_dump_blackbox_handles_non_serializable_data(self):
        with tempfile.TemporaryDirectory() as td:
            # Record an event with a non-JSON-serializable object
            class NonSerializable:
                def __repr__(self):
                    return "<NonSerializable Object>"

            flight_recorder.record_event(
                subsystem="TEST",
                event_type="UNSERIALIZABLE",
                message="Testing serialization robustness",
                data={"custom_obj": NonSerializable(), "set_obj": {1, 2, 3}},
            )

            try:
                raise ValueError("Crash with complex context")
            except ValueError:
                exc_type, exc_val, exc_tb = sys.exc_info()

            dump_path = dump_blackbox_crash(exc_type, exc_val, exc_tb, output_dir=td)
            self.assertTrue(os.path.exists(dump_path))
            with open(dump_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["crash_exception"]["type"], "ValueError")

    def test_exception_hook_setup(self):
        orig_hook = sys.excepthook
        orig_thread_hook = getattr(sys, "threading", None)
        import threading
        orig_thread_hook = getattr(threading, "excepthook", None)
        try:
            setup_exception_hook()
            self.assertNotEqual(sys.excepthook, orig_hook)
            self.assertNotEqual(threading.excepthook, orig_thread_hook)
        finally:
            sys.excepthook = orig_hook
            if orig_thread_hook:
                threading.excepthook = orig_thread_hook


class TestPillar4SelfHealingAndDriftWatchdog(unittest.TestCase):
    """Pillar 4: Real-Time Self-Healing & Drift Watchdog Verification."""

    def setUp(self):
        sys._rb_last_timer_heal_ts = 0.0
        self.doctor = SokaraDoctor(project_root=root_dir)

    def tearDown(self):
        sys._rb_last_timer_heal_ts = 0.0

    def test_heal_system_drift_structure(self):
        res = realtime_game_sentinel.heal_system_drift()
        self.assertIsInstance(res, dict)
        self.assertIn("audiodg_healed", res)
        self.assertIn("game_affinity_healed", res)
        self.assertIn("timer_healed", res)
        self.assertIn("arbiter_corrections", res)
        self.assertIn("details", res)

    def test_heal_system_drift_game_repin(self):
        # Simulate active game PID with drifted affinity
        curr_pid = os.getpid()
        import psutil
        proc = psutil.Process(curr_pid)
        orig_aff = proc.cpu_affinity()

        try:
            # Set target cores and drift
            target_cores = [0, 1] if len(orig_aff) >= 2 else [0]
            drift_cores = [2, 3] if len(orig_aff) >= 4 else orig_aff
            proc.cpu_affinity(drift_cores)

            res = realtime_game_sentinel.heal_system_drift(active_pid=curr_pid, target_cores=target_cores)
            self.assertTrue(res["game_affinity_healed"])
            self.assertEqual(set(proc.cpu_affinity()), set(target_cores))
        finally:
            affinity_arbiter.release_affinity(curr_pid, requester=None)
            try:
                proc.cpu_affinity(orig_aff)
            except Exception:
                pass

    def test_heal_system_drift_autodetects_game(self):
        # Register simulated game lock in affinity arbiter and verify auto-detection
        curr_pid = os.getpid()
        import psutil
        proc = psutil.Process(curr_pid)
        orig_aff = proc.cpu_affinity()
        target_cores = [0, 1] if len(orig_aff) >= 2 else [0]
        drift_cores = [2, 3] if len(orig_aff) >= 4 else orig_aff

        saved_arbiter = {}
        try:
            with affinity_arbiter._ARBITER_LOCK:
                saved_arbiter = dict(affinity_arbiter._ACTIVE_AFFINITY_STATE)
                affinity_arbiter._ACTIVE_AFFINITY_STATE.clear()
                affinity_arbiter._ACTIVE_AFFINITY_STATE[curr_pid] = {
                    "cpus": target_cores,
                    "requester": "sentinel",
                    "priority": 60,
                }
            proc.cpu_affinity(drift_cores)

            # Call with active_pid=0 (simulating tray or doctor invoke)
            res = realtime_game_sentinel.heal_system_drift(active_pid=0, target_cores=target_cores)
            self.assertTrue(res["game_affinity_healed"])
            self.assertEqual(set(proc.cpu_affinity()), set(target_cores))
        finally:
            affinity_arbiter.release_affinity(curr_pid, requester=None)
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._ACTIVE_AFFINITY_STATE.update(saved_arbiter)
            try:
                proc.cpu_affinity(orig_aff)
            except Exception:
                pass

    def test_heal_system_drift_relaxed_timer(self):
        with patch("core.native_api.query_timer_resolution", return_value={"current_ms": 1.0}), \
             patch("core.native_api.set_timer_resolution") as mock_set_timer, \
             patch("core.timer_irq_lock.lock_persistent_high_precision_timer") as mock_lock:

            res = realtime_game_sentinel.heal_system_drift()
            self.assertTrue(res["timer_healed"])
            mock_set_timer.assert_called_with(0.5)
            mock_lock.assert_called()

    def test_doctor_heal_all_drift(self):
        res = self.doctor.heal_all_drift()
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success"))
        self.assertIn("healed_items_count", res)
        self.assertIn("sentinel_heal", res)


class TestPillar5SystemTrayQuickDebugMenu(unittest.TestCase):
    """Pillar 5: System Tray Quick-Debug Menu Verification."""

    def setUp(self):
        from PyQt6.QtWidgets import QWidget, QMenu
        from ui import attach_diagnostics_tray_menu

        self.win = QWidget()
        self.win.tray_menu = QMenu()
        self.win.tray_icon = None
        self.win.toast = None
        attach_diagnostics_tray_menu(self.win)

    def tearDown(self):
        if hasattr(self, "win") and self.win:
            self.win.deleteLater()

    def test_tray_menu_contains_diagnostics_submenu(self):
        from ui.main_window import MainWindow

        # Verify MainWindow class hook is armed
        self.assertTrue(getattr(MainWindow, "_diagnostics_tray_patched", False))

        self.assertTrue(hasattr(self.win, "tray_menu"))
        self.assertTrue(getattr(self.win, "_diagnostics_menu_attached", False))
        self.assertTrue(hasattr(self.win, "diagnostics_debug_menu"))

        menu_title = self.win.diagnostics_debug_menu.title()
        self.assertIn("Diagnostics & Debug", menu_title)

        # Verify all 5 actions exist in submenu
        action_texts = [a.text() for a in self.win.diagnostics_debug_menu.actions()]
        self.assertTrue(any("Copy AI Debug Info" in t for t in action_texts), "Must contain Copy AI Debug Info")
        self.assertTrue(any("Toggle In-Game Debug Pill" in t for t in action_texts), "Must contain Toggle In-Game Debug Pill")
        self.assertTrue(any("Quick Health Check Toast" in t for t in action_texts), "Must contain Quick Health Check Toast")
        self.assertTrue(any("Force Re-pin All" in t for t in action_texts), "Must contain Force Re-pin All")
        self.assertTrue(any("Open Crash & Logs Folder" in t for t in action_texts), "Must contain Open Crash & Logs Folder")

    def test_tray_menu_handlers_callable(self):
        # Check handler methods attached
        self.assertTrue(callable(getattr(self.win, "_on_tray_copy_ai_debug_info", None)))
        self.assertTrue(callable(getattr(self.win, "_on_tray_toggle_debug_pill", None)))
        self.assertTrue(callable(getattr(self.win, "_on_tray_quick_health_check", None)))
        self.assertTrue(callable(getattr(self.win, "_on_tray_force_repin_all", None)))
        self.assertTrue(callable(getattr(self.win, "_on_tray_open_logs_folder", None)))

        # Run safe handlers
        self.win._on_tray_quick_health_check()
        self.win._on_tray_force_repin_all()
        self.win._on_tray_copy_ai_debug_info()
        if hasattr(self.win, "_on_tray_toggle_clickthrough"):
            self.win._on_tray_toggle_clickthrough()


class TestEdgeCaseHardening(unittest.TestCase):
    """Auditing and verifying UI edge cases, multi-monitor safety, and thread destruction."""

    def test_pill_multi_monitor_screen_boundary_fallback(self):
        pill = InGameDebugPill()
        try:
            # Simulate corrupted or disconnected monitor coordinates
            with patch("core.settings_store.get_setting", return_value=[99999, 99999]):
                pill._load_position()
                # Must not be placed at impossible coordinates (99999, 99999)
                self.assertNotEqual(pill.x(), 99999)
                self.assertNotEqual(pill.y(), 99999)
        finally:
            pill.stop()
            pill.close()
            pill.deleteLater()

    def test_pill_hide_and_show_events_manage_timer(self):
        pill = InGameDebugPill(start_timer=True)
        try:
            pill.show()
            self.assertTrue(pill._telemetry_timer.isActive())
            pill.hide()
            self.assertFalse(pill._telemetry_timer.isActive())
            pill.show()
            self.assertTrue(pill._telemetry_timer.isActive())
        finally:
            pill.stop()
            pill.close()
            pill.deleteLater()

    def test_doctor_widget_close_event_waits_for_worker(self):
        from ui.sokara_doctor_widget import SokaraDoctorWidget
        from PyQt6.QtGui import QCloseEvent
        widget = SokaraDoctorWidget()
        try:
            # Start a diagnostic worker
            widget._run_diagnostic_async()
            self.assertIsNotNone(widget.worker)
            evt = QCloseEvent()
            # closeEvent must execute cleanly and wait for worker without throwing
            widget.closeEvent(evt)
        finally:
            if widget.worker and widget.worker.isRunning():
                widget.worker.wait(2000)
            widget.deleteLater()


if __name__ == "__main__":
    unittest.main()
