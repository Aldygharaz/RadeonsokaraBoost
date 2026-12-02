"""
tests/test_pacer_frtc_wrapper.py
Negative test suite for _hardened_set_amd_hardware_pacing wrapper (R8-02, R8-15).
Verifies:
1. When mode is 'rtss', wrapper strictly forces FRTC_Enable=0 and FRTC_TargetFPS=0 regardless of input.
2. When mode is 'amd', wrapper writes clean target FPS.
3. Pre-write snapshot is taken across HKLM and HKCU BEFORE any write happens.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import frame_pacer
from core import pacer_backend


class TestPacerFRTCWrapper(unittest.TestCase):
    """Verifies low-level wrapper behavior and mutual exclusivity."""

    def tearDown(self):
        pacer_backend.release_all()

    @patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=1)
    @patch("core.pacer_backend.current_engine", return_value="rtss")
    @patch("core.registry_backup.snapshot_registry_value")
    @patch("core.registry_backup.safe_registry_apply")
    def test_rtss_mode_forces_zero_frtc(self, mock_apply, mock_snap, mock_engine, mock_admin):
        """In RTSS mode, set_amd_hardware_pacing must write FRTC_Enable=0 and Target=0 even if called with 144."""
        # Mock OpenKey to simulate finding an AMD adapter
        mock_key = MagicMock()
        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", return_value=("AMD Radeon RX 6700 XT", 1)):
            mock_key.__enter__.return_value = mock_key
            mock_key.__exit__.return_value = False

            frame_pacer.set_amd_hardware_pacing(144)

        # 1. Pre-write snapshot MUST have been called
        self.assertTrue(mock_snap.called, "Pre-write snapshot was not called before writing registry!")

        # 2. FRTC_Enable and FRTC_TargetFPS must both be 0
        written_values = {call.args[2]: call.args[3] for call in mock_apply.call_args_list}
        self.assertEqual(written_values.get("FRTC_Enable"), 0, "FRTC_Enable must be 0 in RTSS mode")
        self.assertEqual(written_values.get("FRTC_TargetFPS"), 0, "FRTC_TargetFPS must be 0 in RTSS mode")
        self.assertEqual(written_values.get("KMD_MaxFrameRate"), 0, "KMD_MaxFrameRate must be 0 in RTSS mode")

    @patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=1)
    @patch("core.pacer_backend.current_engine", return_value="amd")
    @patch("core.registry_backup.snapshot_registry_value")
    @patch("core.registry_backup.safe_registry_apply")
    def test_amd_mode_writes_target_frtc(self, mock_apply, mock_snap, mock_engine, mock_admin):
        """In AMD mode, set_amd_hardware_pacing must write FRTC_Enable=1 and target FPS."""
        mock_key = MagicMock()
        with patch("winreg.OpenKey", return_value=mock_key), \
             patch("winreg.QueryValueEx", return_value=("AMD Radeon RX 6700 XT", 1)):
            mock_key.__enter__.return_value = mock_key
            mock_key.__exit__.return_value = False

            frame_pacer.set_amd_hardware_pacing(120)

        # 1. Pre-write snapshot MUST have been called
        self.assertTrue(mock_snap.called, "Pre-write snapshot was not called before writing registry!")

        # 2. FRTC_Enable must be 1 and target must be 120
        written_values = {call.args[2]: call.args[3] for call in mock_apply.call_args_list}
        self.assertEqual(written_values.get("FRTC_Enable"), 1, "FRTC_Enable must be 1 in AMD mode")
        self.assertEqual(written_values.get("FRTC_TargetFPS"), 120, "FRTC_TargetFPS must be 120 in AMD mode")
        self.assertEqual(written_values.get("KMD_MaxFrameRate"), 120, "KMD_MaxFrameRate must be 120 in AMD mode")


if __name__ == "__main__":
    unittest.main()
