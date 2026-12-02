"""
tests/test_harness_mock.py
Mock harness for testing system tweaks and rollbacks safely without elevated registry modifications.
"""
from unittest.mock import patch, MagicMock
import winreg
import psutil

class MockSystemHarness:
    def __init__(self):
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb560e2e6 (Balanced)\n  Current AC Power Setting Index: 0x00000005\n"
        mock_proc.stderr = ""
        self.patches = [
            patch("subprocess.run", return_value=mock_proc),
            patch("subprocess.Popen"),
            patch("core.safe_exec.run_silent", return_value=mock_proc),
            patch("winreg.OpenKey"),
            patch("winreg.CreateKeyEx"),
            patch("winreg.SetValueEx"),
            patch("winreg.DeleteValue"),
            patch("winreg.QueryValueEx", return_value=(0, winreg.REG_DWORD)),
            patch("winreg.EnumKey", side_effect=OSError),
            patch("winreg.EnumValue", side_effect=OSError),
            patch.object(psutil.Process, "nice", create=True),
            patch.object(psutil.Process, "cpu_affinity", create=True),
        ]

    def __enter__(self):
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        for p in reversed(self.patches):
            p.stop()
        return False