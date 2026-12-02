"""
tests/test_log_path_appdata.py
Regression tests for T6: Persistent log path in %APPDATA% (never ephemeral _MEIPASS).
Verifies:
1. dump_blackbox_crash writes to %APPDATA%\\FPSBooster\\logs when output_dir is None.
2. Even if sys._MEIPASS is simulated, the log path is NOT inside _MEIPASS.
"""

import unittest
from unittest.mock import patch, MagicMock
import os
import sys
import tempfile

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

import main


class TestLogPathAppData(unittest.TestCase):

    def test_dump_blackbox_crash_uses_appdata_not_meipass(self):
        """Crash dumps must go to %APPDATA%\\FPSBooster\\logs, not sys._MEIPASS."""
        with tempfile.TemporaryDirectory() as td_appdata, \
             tempfile.TemporaryDirectory() as td_meipass:

            fake_env = {"APPDATA": td_appdata}
            with patch.dict(os.environ, fake_env), \
                 patch.object(sys, "_MEIPASS", td_meipass, create=True), \
                 patch("core.flight_recorder.get_recent_events", return_value=[]):

                try:
                    raise RuntimeError("Simulated crash for log path test")
                except RuntimeError:
                    exc_type, exc_val, exc_tb = sys.exc_info()
                    dump_path = main.dump_blackbox_crash(exc_type, exc_val, exc_tb)

                # Assert dump path is NOT inside _MEIPASS
                self.assertFalse(
                    dump_path.startswith(td_meipass),
                    f"Dump path {dump_path} was written into ephemeral _MEIPASS {td_meipass}!"
                )

                # Assert dump path is inside APPDATA/FPSBooster/logs
                expected_dir = os.path.normpath(os.path.join(td_appdata, "FPSBooster", "logs"))
                self.assertTrue(
                    os.path.normpath(dump_path).startswith(expected_dir),
                    f"Dump path {dump_path} was not in expected APPDATA dir {expected_dir}!"
                )
                self.assertTrue(os.path.exists(dump_path))


if __name__ == "__main__":
    unittest.main()
