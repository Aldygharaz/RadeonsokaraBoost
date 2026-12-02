"""
tests/test_round21_verification.py
Comprehensive regression tests for Round 21 audit fixes:
- R21-01: Auto caller decoupling (auto_start, auto_release, auto_skip)
- R21-02: Qt QueuedConnection signal bridge for pacer callbacks and 15s watchdog
- R21-03: Production mutation gate (_production_mutation_allowed)
- R21-04: Session journal startup recovery only for in-flight intents
- R21-05: Unified test environment detection (core._env.is_test_environment)
"""

import os
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# Force test environment
os.environ["SOKARA_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core
from core import (
    settings_store,
    frame_pacer,
    pacer_backend,
    flight_recorder,
    session_journal,
    paths,
    _env,
)
from core.pacer_dispatch import PacerDispatcher, get_pacer_callback_bridge


class TestR21PacerCallerDecoupling(unittest.TestCase):
    """
    R21-01: Decouple auto callers into auto_start, auto_release, and auto_skip.
    Unset caller defaults to auto_skip and logs PACER_CALLER_UNSET.
    """

    def setUp(self):
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)
        settings_store.set_setting("pacer_user_preset", "uncapped")
        settings_store.set_setting("frame_pacer_enabled", False)
        settings_store.set_setting("frame_pacer_target_fps", 0)

    def test_positive_game_exited_calls_release_without_touching_user_settings(self):
        """
        Positif: User 117 aktif -> game exited (auto_release) ->
        pacer_backend.apply TIDAK dipanggil dengan fps > 0,
        release_all dipanggil, pacer_user_enabled tetap True, pacer_user_target_fps tetap 117.
        """
        with frame_pacer.pacer_caller("user"):
            frame_pacer.apply_hot_pacing(117, preset_id="fps_117")

        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

        from ui.main_window import MainWindow
        dummy_win = MagicMock(spec=MainWindow)
        dummy_win._r12_auto_hidden_mini_overlay = False
        dummy_win._r12_auto_hidden_pacer_mini = False
        dummy_win._r12_auto_hidden_debug_pill = False

        with patch.object(pacer_backend, "apply") as mock_apply, \
             patch.object(pacer_backend, "release_all") as mock_release:
            # Call hardened _on_game_exited
            MainWindow._on_game_exited(dummy_win, "testgame.exe")

            # Must NOT apply any FPS cap
            for call in mock_apply.call_args_list:
                fps_arg = call[0][0] if call[0] else call[1].get("target_fps", 0)
                self.assertLessEqual(fps_arg, 0, f"apply should not be called with fps > 0, got {fps_arg}")

            # release_all must have been invoked
            mock_release.assert_called()

        # User preferences remain intact for subsequent launches
        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

    def test_positive_afk_15m_does_not_start_rtss_or_cstate(self):
        """
        Positif: _on_global_afk_15m -> auto_release -> tidak ada ensure_rtss_running,
        tidak ada apply_cstate_sleep_inhibitor.
        """
        from ui.main_window import MainWindow
        dummy_win = MagicMock(spec=MainWindow)
        dummy_win.active_game_current = ""
        dummy_win._check_game_running_status.return_value = (False, "")
        dummy_win.toast = MagicMock()
        dummy_win._sync_preset_ui = MagicMock()

        with patch("core.rtss_pacer_engine.ensure_rtss_running") as mock_rtss, \
             patch("core.cstate_inhibitor.apply_cstate_sleep_inhibitor") as mock_cstate:
            MainWindow._on_global_afk_15m(dummy_win)
            mock_rtss.assert_not_called()
            mock_cstate.assert_not_called()

    def test_negative_gui_game_detected_skips_pacer_apply(self):
        """
        Negatif: _on_game_detected versi GUI dibungkus auto_skip,
        sehingga pacer_backend.apply tidak dipanggil sama sekali (sentinel yang menerapkan).
        """
        with frame_pacer.pacer_caller("user"):
            frame_pacer.apply_hot_pacing(117)

        from ui.main_window import MainWindow
        dummy_win = MagicMock(spec=MainWindow)
        dummy_win._r12_auto_hidden_mini_overlay = False
        dummy_win._r12_auto_hidden_pacer_mini = False
        dummy_win._r12_auto_hidden_debug_pill = False
        dummy_win.hud_status_label = None

        with patch.object(pacer_backend, "apply") as mock_apply:
            MainWindow._on_game_detected(dummy_win, "Apex Legends", "r5apex.exe", 9999)
            mock_apply.assert_not_called()

    def test_negative_unset_caller_defaults_to_auto_skip_and_logs_warning(self):
        """
        Negatif: Panggilan apply_hot_pacing tanpa pacer_caller context:
        - Default ke auto_skip
        - Tidak mengubah pacer_user_*
        - Mencatat log PACER_CALLER_UNSET di flight recorder (level WARNING)
        """
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)

        with patch.object(flight_recorder, "record_event") as mock_flight:
            res = frame_pacer.apply_hot_pacing(60)

            # Returned skipped
            self.assertTrue(res.get("skipped", False))

            # Did not mutate user settings
            self.assertFalse(settings_store.get_setting("pacer_user_enabled"))
            self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 0)

            # Flight recorder recorded PACER_CALLER_UNSET
            found_event = any(
                call[1].get("event_type") == "PACER_CALLER_UNSET" or
                (len(call[0]) >= 2 and call[0][1] == "PACER_CALLER_UNSET")
                for call in mock_flight.call_args_list
            )
            self.assertTrue(found_event, "PACER_CALLER_UNSET was not recorded in flight recorder")


class TestR21QtQueuedConnectionBridge(unittest.TestCase):
    """
    R21-02: Qt QueuedConnection signal bridge ensures thread-safe callback delivery
    from worker thread to main GUI thread, preventing UI button freeze.
    """

    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance()
        if cls.app is None:
            cls.app = QApplication(sys.argv)

    def test_bridge_delivers_callback_across_threads_safely(self):
        """
        Worker thread emits deliver signal via _PacerCallbackBridge;
        GUI event loop processes it and executes callback on main thread.
        """
        bridge = get_pacer_callback_bridge()
        self.assertIsNotNone(bridge)

        received_results = []
        def _my_callback(res):
            received_results.append(res)

        # Emit from a background thread
        import threading
        def _worker():
            bridge.deliver.emit(_my_callback, {"status": "ok", "fps": 117})

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=2.0)

        # Process Qt events (allow brief queued delivery under parallel load)
        import time
        for _ in range(30):
            self.app.processEvents()
            if received_results:
                break
            time.sleep(0.01)

        self.assertEqual(len(received_results), 1)
        self.assertEqual(received_results[0].get("fps"), 117)

    def test_quick_apply_re_enables_button_via_async_dispatcher(self):
        """
        Test FramePacerWidget._on_quick_apply_clicked with SOKARA_TEST_FORCE_ASYNC_DISPATCH=1
        ensures button is re-enabled upon callback arrival.
        """
        from PyQt6.QtWidgets import QPushButton, QSpinBox
        from ui.frame_pacer_widget import FramePacerWidget

        widget = MagicMock(spec=FramePacerWidget)
        btn = QPushButton("Apply")
        btn.setEnabled(True)
        widget.btn_quick_apply = btn
        spin = QSpinBox()
        spin.setValue(117)
        widget.spin_quick_fps = spin
        widget._last_detected_pid = 0
        widget._last_detected_exe = ""

        os.environ["SOKARA_TEST_FORCE_ASYNC_DISPATCH"] = "1"
        try:
            # Trigger click
            FramePacerWidget._on_quick_apply_clicked(widget)
            # Button should be disabled during dispatch
            # Wait for dispatcher worker to finish and deliver callback
            for _ in range(50):
                self.app.processEvents()
                if btn.isEnabled():
                    break
                import time
                time.sleep(0.05)

            self.assertTrue(btn.isEnabled(), "Button was not re-enabled by dispatcher callback")
        finally:
            os.environ.pop("SOKARA_TEST_FORCE_ASYNC_DISPATCH", None)


class TestR21ProductionMutationGate(unittest.TestCase):
    """
    R21-03: Production mutation gate blocks hardware/system modifications
    unless running inside main app with sys._rb_mutex or in test environment.
    """

    def test_production_mutation_allowed_in_test_env(self):
        """When SOKARA_TEST=1, mutations are permitted."""
        from core import _production_mutation_allowed
        self.assertTrue(_production_mutation_allowed())

    def test_mutation_blocked_when_not_in_test_env_and_no_mutex(self):
        """Simulate ad-hoc script execution (no mutex, not test env) -> blocked."""
        from core import _production_mutation_allowed
        with patch.object(_env, "is_test_environment", return_value=False), \
             patch.object(sys, "_rb_mutex", None, create=True):
            self.assertFalse(_production_mutation_allowed())

            # ensure_rtss_running must return False without launching Popen
            from core import rtss_pacer_engine
            with patch("subprocess.Popen") as mock_popen:
                res = rtss_pacer_engine.ensure_rtss_running()
                self.assertFalse(res)
                mock_popen.assert_not_called()

            # apply_cstate_sleep_inhibitor must return blocked
            from core import cstate_inhibitor
            res_cstate = cstate_inhibitor.apply_cstate_sleep_inhibitor()
            self.assertTrue(res_cstate.get("blocked", False))

            # safe_registry_apply must return False (blocked)
            from core import registry_backup
            res_reg = registry_backup.safe_registry_apply(0x80000001, "Software\\Test", "Val", 1, 4, "test_backup")
            self.assertFalse(res_reg)


class TestR21SessionJournalRecoveryReconciliation(unittest.TestCase):
    """
    R21-04: Startup recovery only reconciles in-flight intents ('launch', 'running', 'patch:*')
    and active limits, preventing clean shutdown from triggering CRASH_RECONCILE.
    """

    def test_clean_stopped_rtss_does_not_trigger_recovery(self):
        """Journal with rtss.intent='stopped' and limit_active=False -> needed_recovery=False."""
        mock_journal = dict(session_journal.DEFAULT_JOURNAL)
        mock_journal["dirty"] = False
        mock_journal["rtss"] = {
            "intent": "stopped",
            "limit_active": False,
            "launched_pid": None,
            "owned_pid": None,
        }
        mock_journal["powercfg"] = {
            "intent": "normal",
            "active": False,
        }

        with patch.object(session_journal, "read_journal", return_value=mock_journal), \
             patch.object(session_journal, "write_journal") as mock_write, \
             patch.object(flight_recorder, "record_event") as mock_flight:
            report = session_journal.reconcile_startup_recovery()
            self.assertFalse(report.get("needed_recovery", False))

            # CRASH_RECONCILE should NOT have been recorded
            for call in mock_flight.call_args_list:
                event_type = call[1].get("event_type") if "event_type" in call[1] else (call[0][1] if len(call[0]) > 1 else "")
                self.assertNotEqual(event_type, "CRASH_RECONCILE")

    def test_inflight_rtss_intent_triggers_recovery(self):
        """Journal with rtss.intent='launch' -> needed_recovery=True."""
        mock_journal = dict(session_journal.DEFAULT_JOURNAL)
        mock_journal["dirty"] = True
        mock_journal["rtss"] = {
            "intent": "launch",
            "limit_active": False,
        }

        with patch.object(session_journal, "read_journal", return_value=mock_journal), \
             patch.object(session_journal, "write_journal"), \
             patch("core.rtss_pacer_engine.stop_rtss"):
            report = session_journal.reconcile_startup_recovery()
            self.assertTrue(report.get("needed_recovery", False))


class TestR21UnifiedTestEnvironment(unittest.TestCase):
    """
    R21-05: Remove sys.modules['unittest'] heuristic from paths.py and flight_recorder.py.
    Only core._env.is_test_environment() determines test environment.
    """

    def test_unittest_in_sys_modules_without_sokara_test_keeps_production_path(self):
        """
        When 'unittest' is in sys.modules but SOKARA_TEST is not '1':
        paths.is_test_environment() returns False, and app_data_dir() points to %APPDATA%\\FPSBooster.
        """
        self.assertIn("unittest", sys.modules)

        code = (
            "import os, sys, unittest\n"
            "from core import paths, flight_recorder\n"
            "assert not paths.is_test_environment(), 'paths should not be in test mode'\n"
            "assert not flight_recorder.is_test_environment(), 'flight_recorder should not be in test mode'\n"
            "prod_dir = paths.app_data_dir()\n"
            "assert prod_dir.lower().endswith('fpsbooster'), f'unexpected prod_dir {prod_dir}'\n"
            "print('SUBPROCESS_PASS')\n"
        )
        temp_appdata = tempfile.mkdtemp(prefix="sokara_r21_appdata_")
        fake_env = {
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
            "APPDATA": temp_appdata,
            "PYTHONPATH": os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
        }
        try:
            res = subprocess.run([sys.executable, "-c", code], env=fake_env, capture_output=True, text=True, timeout=5.0)
            self.assertEqual(res.returncode, 0, f"Subprocess failed: {res.stderr}")
            self.assertIn("SUBPROCESS_PASS", res.stdout)
        finally:
            import shutil
            shutil.rmtree(temp_appdata, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
