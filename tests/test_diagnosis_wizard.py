"""
tests/test_diagnosis_wizard.py
Unit tests for DiagnosisWizardWidget UI initialization and structure.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from PyQt6.QtWidgets import QApplication

# Headless / offscreen support
os.environ["QT_QPA_PLATFORM"] = "offscreen"


class TestDiagnosisWizard(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_diagnosis_wizard_initialization(self):
        from ui.diagnosis_wizard import DiagnosisWizardWidget
        wizard = DiagnosisWizardWidget()
        self.assertIsNotNone(wizard)
        self.assertTrue(hasattr(wizard, "btn_rescan"))
        self.assertTrue(hasattr(wizard, "run_full_scan"))


if __name__ == "__main__":
    unittest.main()