"""
tests/test_emulator_console_cadence_fix.py
Unit tests for Android emulator (MuMu / MSI App Player) cadence and fullscreen smoothness fix.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import mumu_scrcpy_optimizer


class TestEmulatorConsoleCadenceFix(unittest.TestCase):

    def test_constants_and_cores(self):
        self.assertTrue(mumu_scrcpy_optimizer.MSI_CONFIG_IMMUTABLE)
        self.assertTrue(mumu_scrcpy_optimizer.MUMU_CONFIG_IMMUTABLE)
        self.assertIn("hd-player.exe", mumu_scrcpy_optimizer.MSI_PLAYER_CORE_PROCESSES)
        self.assertIn("mumuplayer.exe", mumu_scrcpy_optimizer.MUMU_CORE_PROCESSES)

    def test_detect_active_emulator_when_idle(self):
        res = mumu_scrcpy_optimizer.detect_active_emulator()
        self.assertIsInstance(res, dict)
        self.assertIn("type", res)

    @patch("winreg.CreateKeyEx")
    @patch("winreg.SetValueEx")
    def test_apply_emulator_fullscreen_smoothness_fix(self, mock_set, mock_create):
        mock_key = MagicMock()
        mock_create.return_value.__enter__.return_value = mock_key
        res = mumu_scrcpy_optimizer.apply_emulator_fullscreen_smoothness_fix()
        self.assertIsInstance(res, dict)
        self.assertIn("success", res)


if __name__ == "__main__":
    unittest.main()