"""
tests/test_defender_control.py
Unit tests for Windows Defender Real-Time Protection Control Engine.
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import defender_control


class TestDefenderControl(unittest.TestCase):

    def test_functions_callable(self):
        self.assertTrue(callable(defender_control.disable_realtime_protection))
        self.assertTrue(callable(defender_control.enable_realtime_protection))
        self.assertTrue(callable(defender_control.is_realtime_protection_disabled))

    @patch("core.safe_exec.run_powershell_silent")
    def test_disable_realtime_protection_success(self, mock_ps):
        mock_res = MagicMock()
        mock_res.returncode = 0
        mock_ps.return_value = mock_res

        res = defender_control.disable_realtime_protection()
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success"))

    @patch("core.safe_exec.run_powershell_silent")
    def test_enable_realtime_protection_success(self, mock_ps):
        mock_res = MagicMock()
        mock_res.returncode = 0
        mock_ps.return_value = mock_res

        res = defender_control.enable_realtime_protection()
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success"))

    @patch("core.safe_exec.run_powershell_silent")
    def test_is_realtime_protection_disabled_query(self, mock_ps):
        mock_res = MagicMock()
        mock_res.returncode = 0
        mock_res.stdout = "True\n"
        mock_ps.return_value = mock_res

        val = defender_control.is_realtime_protection_disabled()
        self.assertTrue(val)


if __name__ == "__main__":
    unittest.main()