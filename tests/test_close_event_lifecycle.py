"""
tests/test_close_event_lifecycle.py
Regression tests for T2 & T3:
- closeEvent hide-to-tray does NOT stop workers
- _force_quit / teardown cleanly stops all workers
- Zero GUI thread wait(>0) on profile boost / preset application
- TelemetryWorker.stop immediately sets _wake_event and terminates run loop in < 1s
"""

import time
import threading
import unittest
from unittest.mock import MagicMock, patch

from PyQt6.QtCore import QObject, pyqtSignal, QEvent
from ui import MainWindow
from core.telemetry_worker import TelemetryWorker


class DummySignal(QObject):
    finished = pyqtSignal()


class TestCloseEventLifecycle(unittest.TestCase):

    def test_close_event_does_not_stop_workers(self):
        # Create a mock window instance mimicking MainWindow
        win = MagicMock()
        mock_worker = MagicMock()
        mock_worker._is_running = True
        win.telemetry_worker = mock_worker
        win.global_afk = mock_worker
        win.probalance_worker = mock_worker
        win.islc_worker = mock_worker
        win.sentinel = mock_worker

        event = MagicMock()

        # Call the patched closeEvent
        MainWindow.closeEvent(win, event)

        # Worker stop must NOT be called on hide-to-tray closeEvent
        mock_worker.stop.assert_not_called()
        mock_worker.terminate.assert_not_called()

        # event.ignore() and hide() must be called
        event.ignore.assert_called_once()
        win.hide.assert_called_once()

    def test_force_quit_teardown_stops_all_workers(self):
        win = MagicMock()
        worker_names = [
            "telemetry_worker",
            "scheduler_worker",
            "auto_boost_daemon",
            "probalance_worker",
            "eco_idle_worker",
            "auto_ram_worker",
            "hotkey_worker",
            "game_sentinel",
            "islc_worker",
            "global_afk",
            "game_watcher",
            "game_scanner_worker",
            "dns_worker",
            "boost_worker",
            "defender_worker",
            "restore_worker",
            "master_worker",
            "sentinel",
        ]
        mock_workers = {}
        for name in worker_names:
            w = MagicMock()
            setattr(win, name, w)
            mock_workers[name] = w

        # Call teardown directly
        MainWindow._execute_full_system_teardown(win)

        # All workers must have stop() called
        for name, w in mock_workers.items():
            w.stop.assert_called_once()

    def test_zero_gui_thread_wait_on_boost_and_presets(self):
        win = MagicMock()

        # Boost worker is running
        bw = MagicMock()
        bw.isRunning.return_value = True
        sig_holder = DummySignal()
        bw.finished = sig_holder.finished
        win.boost_worker = bw

        # Call _on_boost_specific_profile; should NOT call wait() with blocking delay > 0
        MainWindow._on_boost_specific_profile(win, "Apex Legends")
        # bw.wait must not be called with > 0 ms delay
        for call in bw.wait.call_args_list:
            if call.args:
                self.assertLessEqual(call.args[0], 0)

        # Master worker is running
        mw = MagicMock()
        mw.isRunning.return_value = True
        mw.finished = sig_holder.finished
        win.master_worker = mw

        # Call _apply_preset; should NOT call wait() with blocking delay > 0
        MainWindow._apply_preset(win, "Ultra Gaming")
        for call in mw.wait.call_args_list:
            if call.args:
                self.assertLessEqual(call.args[0], 0)

    def test_telemetry_worker_stop_wakes_loop_and_exits_rapidly(self):
        tw = TelemetryWorker(interval_ms=5000)
        tw._running = True

        loop_exited = threading.Event()

        def run_thread():
            tw.run()
            loop_exited.set()

        t = threading.Thread(target=run_thread, daemon=True)
        t.start()

        # Give it 50ms to enter wait
        time.sleep(0.05)
        self.assertTrue(tw._running)

        start_time = time.time()
        # Call stop
        tw.stop()
        exited = loop_exited.wait(timeout=1.0)
        elapsed = time.time() - start_time

        self.assertTrue(exited, "TelemetryWorker did not exit within 1.0 second!")
        self.assertLess(elapsed, 1.0)
        self.assertFalse(tw._running)


if __name__ == "__main__":
    unittest.main()
