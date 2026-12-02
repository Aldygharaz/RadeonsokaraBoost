"""
tests/test_rtss_ac_e2e.py
End-to-end negative test for Anti-Cheat routing under Round 8 Audit (R8-01, R8-04, R8-15).
Ensures that running frame_pacer.apply_hot_pacing() while an anti-cheat protected game is active:
1. Resolves game executable from sentinel.
2. Automatically routes pacing decision to native AMD driver FRTC (never RTSS).
3. Zero RTSS profile files are modified on disk.
4. RTSS process launch is NEVER triggered.
5. If sentinel get_active_game_info is reverted/broken, this test strictly FAILS.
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
from core import rtss_pacer_engine
from core import settings_store


class TestRTSSAntiCheatE2E(unittest.TestCase):
    """E2E Negative test for AC protected games."""

    def setUp(self):
        settings_store.set_setting("frame_pacer_engine", "rtss")
        settings_store.set_setting("frame_pacer_enabled", True)

    def tearDown(self):
        pacer_backend.release_all()

    @patch("core.rtss_pacer_engine.ensure_ac_exclusion_profiles")
    @patch("core.realtime_game_sentinel.get_active_game_info")
    @patch("core.rtss_pacer_engine.ensure_rtss_running")
    @patch("core.rtss_pacer_engine.patch_profile_file")
    @patch("core.registry_backup.safe_registry_apply")
    def test_ac_game_active_forces_frtc_e2e(
        self, mock_reg_apply, mock_patch_prof, mock_ensure_rtss, mock_sentinel, mock_ensure_ac
    ):
        """When Valorant is active, apply_hot_pacing(144) MUST route to FRTC and NOT touch RTSS (R8-01, R8-02, R8-04)."""
        mock_sentinel.return_value = {
            "active": True,
            "pid": 9876,
            "proc_name": "VALORANT-Win64-Shipping.exe",
            "title": "VALORANT",
            "create_time": 1000.0,
        }

        # Call high-level entry point
        with frame_pacer.pacer_caller("user"):
            res = frame_pacer.apply_hot_pacing(144)

        # 1. Routing verification: must be AMD
        self.assertEqual(res.get("engine"), "amd")
        self.assertEqual(res.get("engine_effective"), "amd")

        # 2. FRTC registry writes MUST enable FRTC with target 144
        applied_names = {call.args[2]: call.args[3] for call in mock_reg_apply.call_args_list}
        self.assertEqual(applied_names.get("FRTC_Enable"), 1)
        self.assertEqual(applied_names.get("FRTC_TargetFPS"), 144)

        # 3. RTSS profile patch MUST NOT be called
        mock_patch_prof.assert_not_called()

        # 4. RTSS launch MUST NOT be called
        mock_ensure_rtss.assert_not_called()

    @patch("core.realtime_game_sentinel.get_active_game_info")
    @patch("core.rtss_pacer_engine.ensure_rtss_running")
    @patch("core.rtss_pacer_engine.patch_profile_file")
    @patch("core.registry_backup.safe_registry_apply")
    def test_non_ac_game_allows_rtss(
        self, mock_reg_apply, mock_patch_prof, mock_ensure_rtss, mock_sentinel
    ):
        """When Cyberpunk 2077 is active, apply_hot_pacing(60) uses RTSS and zeroes FRTC."""
        mock_sentinel.return_value = {
            "active": True,
            "pid": 1234,
            "proc_name": "Cyberpunk2077.exe",
            "title": "Cyberpunk 2077",
            "create_time": 2000.0,
        }
        mock_ensure_rtss.return_value = True
        mock_patch_prof.return_value = True

        with frame_pacer.pacer_caller("user"):
            res = frame_pacer.apply_hot_pacing(60)

        # Should use rtss
        self.assertEqual(res.get("engine"), "rtss")

        # FRTC must be explicitly written to 0 in registry
        applied_names = {call.args[2]: call.args[3] for call in mock_reg_apply.call_args_list}
        self.assertEqual(applied_names.get("FRTC_Enable"), 0)
        self.assertEqual(applied_names.get("FRTC_TargetFPS"), 0)

        # RTSS profile was patched
        mock_patch_prof.assert_called()


if __name__ == "__main__":
    unittest.main()
