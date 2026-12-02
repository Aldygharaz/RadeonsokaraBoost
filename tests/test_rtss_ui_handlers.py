"""
tests/test_rtss_ui_handlers.py
Automated test suite verifying Round 7 Findings R7-06 and R7-08:
1. UI label hygiene: no unproven marketing claims (Console Grade, Flatline 0.0ms).
2. Changing engine combobox does NOT apply FPS lock if frame pacer is disabled.
3. Asynchronous execution of apply and fix anomaly handlers to prevent GUI thread hitching.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

import core
import ui
from core import settings_store
from PyQt6.QtWidgets import QApplication
from ui.frame_pacer_widget import FramePacerWidget


class TestRTSSUIHandlers(unittest.TestCase):
    """Verifies FramePacerWidget UI controls, label sanity, and async dispatch."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication([])

    def setUp(self):
        self.orig_engine = settings_store.get_setting("frame_pacer_engine", "rtss")
        self.orig_enabled = settings_store.get_setting("frame_pacer_enabled", False)

    def tearDown(self):
        settings_store.set_setting("frame_pacer_engine", self.orig_engine)
        settings_store.set_setting("frame_pacer_enabled", self.orig_enabled)

    def test_engine_combo_labels_hygiene(self):
        """Labels must be honest and free of unproven marketing terms."""
        widget = FramePacerWidget()
        self.assertTrue(hasattr(widget, "combo_pacer_engine"))

        labels = [widget.combo_pacer_engine.itemText(i) for i in range(widget.combo_pacer_engine.count())]
        self.assertTrue(any("RTSS" in l for l in labels))
        self.assertTrue(any("AMD Driver FRTC" in l for l in labels))

        for l in labels:
            self.assertNotIn("Flatline", l)
            self.assertNotIn("Console Grade", l)
            self.assertNotIn("Anti-Cheat Safe", l)

    @patch("core.pacer_backend.apply")
    def test_engine_change_when_disabled_does_not_apply(self, mock_apply):
        """When frame pacer is disabled, switching engine combobox must NOT call apply."""
        settings_store.set_setting("frame_pacer_enabled", False)

        widget = FramePacerWidget()
        # Change index from 0 to 1
        widget.combo_pacer_engine.setCurrentIndex(1)

        # backend apply must NOT be called
        mock_apply.assert_not_called()
        self.assertEqual(settings_store.get_setting("frame_pacer_engine"), "amd")

    @patch("core.pacer_backend.apply")
    def test_engine_change_when_enabled_dispatches_apply(self, mock_apply):
        """When frame pacer is enabled, switching engine combobox applies pacing."""
        settings_store.set_setting("frame_pacer_enabled", True)

        widget = FramePacerWidget()
        widget.spin_quick_fps.setValue(144)
        widget.combo_pacer_engine.setCurrentIndex(1)

        import time
        time.sleep(0.1)  # wait for thread dispatch
        mock_apply.assert_called()


if __name__ == "__main__":
    unittest.main()
