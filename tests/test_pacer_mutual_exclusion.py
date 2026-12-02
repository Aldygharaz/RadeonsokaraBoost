"""
tests/test_pacer_mutual_exclusion.py
Automated test suite verifying Round 7 Critical Findings R7-01 and R7-02:
1. True mutual exclusivity between RTSS limiter and AMD Driver FRTC limiter.
2. Mode 'rtss' strictly turns off AMD FRTC in registry (FRTC_TargetFPS=0).
3. Mode 'amd' and target_fps=0 strictly releases RTSS limit without launching RTSS.exe.
4. Pacer backend routes anti-cheat protected titles to AMD native FRTC.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import pacer_backend
from core import rtss_pacer_engine
from core import frame_pacer
from core import settings_store
from core import ac_policy


class TestPacerMutualExclusion(unittest.TestCase):
    """Verifies strict mutual exclusion between pacing engines."""

    def setUp(self):
        self.orig_engine = settings_store.get_setting("frame_pacer_engine", "rtss")
        self.orig_pacer_enabled = settings_store.get_setting("frame_pacer_enabled", False)

    def tearDown(self):
        settings_store.set_setting("frame_pacer_engine", self.orig_engine)
        settings_store.set_setting("frame_pacer_enabled", self.orig_pacer_enabled)
        pacer_backend.release_all()

    @patch("core.pacer_backend._frtc_off")
    @patch("core.pacer_backend._frtc_on")
    @patch("core.rtss_pacer_engine.set_rtss_pacing")
    @patch("core.rtss_pacer_engine.release_limit")
    def test_rtss_mode_zeroes_amd_frtc(self, mock_release_rtss, mock_set_rtss, mock_frtc_on, mock_frtc_off):
        """Mode 'rtss' must call _frtc_off() before applying RTSS pacing."""
        mock_set_rtss.return_value = {"applied": True, "rtss_running": True, "via": "dll"}
        mock_frtc_off.return_value = True

        res = pacer_backend.apply(120, engine="rtss")

        self.assertEqual(res["engine"], "rtss")
        self.assertEqual(res["target_fps"], 120)
        # Assert AMD FRTC was turned off
        mock_frtc_off.assert_called_once()
        # Assert AMD FRTC was NOT enabled
        mock_frtc_on.assert_not_called()
        # Assert RTSS pacing was applied
        mock_set_rtss.assert_called_once_with(120, sync_mode=0, stealth_osd=True, game_exe="")

    @patch("core.pacer_backend._frtc_off")
    @patch("core.pacer_backend._frtc_on")
    @patch("core.rtss_pacer_engine.set_rtss_pacing")
    @patch("core.rtss_pacer_engine.release_limit")
    def test_amd_mode_releases_rtss_and_sets_frtc(self, mock_release_rtss, mock_set_rtss, mock_frtc_on, mock_frtc_off):
        """Mode 'amd' must release RTSS limit before enabling AMD FRTC."""
        mock_release_rtss.return_value = {"applied": True, "rtss_running": False}
        mock_frtc_on.return_value = True

        res = pacer_backend.apply(144, engine="amd")

        self.assertEqual(res["engine"], "amd")
        self.assertEqual(res["target_fps"], 144)
        # Assert RTSS was released
        mock_release_rtss.assert_called_once_with(game_exe="")
        # Assert RTSS pacing was NOT set
        mock_set_rtss.assert_not_called()
        # Assert AMD FRTC was enabled
        mock_frtc_on.assert_called_once_with(144)

    @patch("core.rtss_pacer_engine.ensure_rtss_running")
    @patch("core.rtss_pacer_engine.resolve_active_rtss")
    @patch("core.pacer_backend._frtc_off")
    def test_zero_fps_never_launches_rtss(self, mock_frtc_off, mock_resolve, mock_ensure_rtss):
        """Applying 0 FPS or release_all must NEVER launch RTSS.exe."""
        mock_resolve.return_value = {
            "running": False,
            "owned": False,
            "pid": None,
            "bin_dir": rtss_pacer_engine.get_rtss_runtime_dir(),
            "profiles_dir": os.path.join(rtss_pacer_engine.get_rtss_runtime_dir(), "Profiles"),
        }
        mock_frtc_off.return_value = True

        res = pacer_backend.apply(0)

        self.assertEqual(res["target_fps"], 0)
        self.assertTrue(res["released"])
        # ensure_rtss_running must NEVER be called
        mock_ensure_rtss.assert_not_called()

    @patch("core.rtss_pacer_engine.ensure_rtss_running")
    @patch("core.rtss_pacer_engine.resolve_active_rtss")
    @patch("core.pacer_backend._frtc_on")
    def test_amd_mode_never_launches_rtss(self, mock_frtc_on, mock_resolve, mock_ensure_rtss):
        """Mode 'amd' must NEVER call ensure_rtss_running even if RTSS is dead."""
        mock_resolve.return_value = {
            "running": False,
            "owned": False,
            "pid": None,
            "bin_dir": rtss_pacer_engine.get_rtss_runtime_dir(),
            "profiles_dir": os.path.join(rtss_pacer_engine.get_rtss_runtime_dir(), "Profiles"),
        }
        mock_frtc_on.return_value = True

        res = pacer_backend.apply(90, engine="amd")

        self.assertEqual(res["engine"], "amd")
        mock_ensure_rtss.assert_not_called()

    def test_effective_engine_anti_cheat_fallback(self):
        """Anti-cheat protected titles must automatically fall back to AMD FRTC."""
        engine = pacer_backend.effective_engine(game_exe="Valorant.exe")
        self.assertEqual(engine, "amd")

        engine_eac = pacer_backend.effective_engine(game_exe="r5apex.exe")
        self.assertEqual(engine_eac, "amd")

        engine_be = pacer_backend.effective_engine(game_exe="RainbowSix.exe")
        self.assertEqual(engine_be, "amd")

    @patch("core.rtss_pacer_engine.rtss_preflight_ok")
    def test_effective_engine_preflight_fail_fallback(self, mock_preflight_ok):
        """Missing VC++ / MFC runtimes must automatically fall back to AMD FRTC."""
        mock_preflight_ok.return_value = False

        engine = pacer_backend.effective_engine(game_exe="notepad.exe")
        self.assertEqual(engine, "amd")


if __name__ == "__main__":
    unittest.main()
