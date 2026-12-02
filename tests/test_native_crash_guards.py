"""
tests/test_native_crash_guards.py
Unit tests verifying native crash prevention, absence of QThread.terminate(),
ArtWorker cooperative stopping, and faulthandler integration.
"""
import os
import sys
import re
import unittest

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QCoreApplication

class TestNativeCrashGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not QCoreApplication.instance():
            cls.app = QApplication([])
        else:
            cls.app = QCoreApplication.instance()

    def test_no_qthread_terminate_in_codebase(self):
        """Verify that QThread.terminate() is completely eliminated from ui/ and core/."""
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for subdir in ["ui", "core"]:
            target_path = os.path.join(root_dir, subdir)
            for root, _, files in os.walk(target_path):
                for f in files:
                    if f.endswith(".py"):
                        full_path = os.path.join(root, f)
                        with open(full_path, "r", encoding="utf-8", errors="ignore") as pyf:
                            content = pyf.read()
                            # Check for any .terminate() call
                            matches = re.findall(r"\.terminate\(", content)
                            self.assertEqual(
                                len(matches), 0,
                                f"Found forbidden .terminate() in {full_path}: {matches}"
                            )

    def test_art_worker_has_stop_and_cooperative_flags(self):
        """Verify ArtWorker implements stop() and respects cooperative flags."""
        from core.game_art_fetcher import ArtWorker
        worker = ArtWorker("Test Game")
        self.assertTrue(hasattr(worker, "stop"), "ArtWorker must have a stop() method")
        self.assertTrue(worker._running, "ArtWorker must be initialized with _running = True")
        worker.stop()
        self.assertFalse(worker._running, "ArtWorker.stop() must set _running to False")

    def test_art_worker_instant_stop_execution(self):
        """Verify ArtWorker exits immediately if stopped prior to run."""
        from core.game_art_fetcher import ArtWorker
        worker = ArtWorker("Test Game 2")
        worker.stop()
        worker.start()
        finished = worker.wait(1000)
        self.assertTrue(finished, "Stopped ArtWorker must finish quickly without blocking")

    def test_faulthandler_functional(self):
        """Verify faulthandler can be enabled and queried."""
        import faulthandler
        self.assertTrue(hasattr(faulthandler, "enable"))
        self.assertTrue(hasattr(faulthandler, "is_enabled"))
        faulthandler.enable()
        self.assertTrue(faulthandler.is_enabled())


if __name__ == "__main__":
    unittest.main()
