"""
tests/test_guidebook_and_dashboard_ui.py
Unit tests verifying GuidebookDialog and MainWindow dashboard pages and tabs.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from PyQt6.QtWidgets import QApplication

os.environ["QT_QPA_PLATFORM"] = "offscreen"


class TestGuidebookAndDashboardUI(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_guidebook_dialog_initialization(self):
        from ui.guidebook_dialog import GuidebookDialog
        dlg = GuidebookDialog()
        self.assertIsNotNone(dlg)
        self.assertTrue(hasattr(dlg, "search_input") or hasattr(dlg, "topics_list"))

    def test_main_window_pages_and_nav(self):
        from ui.main_window import MainWindow
        win = MainWindow()
        self.assertIsNotNone(win)
        self.assertIsNotNone(win.pages)
        self.assertEqual(win.pages.count(), 9)
        win.close()


if __name__ == "__main__":
    unittest.main()