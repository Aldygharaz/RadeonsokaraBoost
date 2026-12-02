"""
tests/test_round27_verification.py
Comprehensive regression and verification test suite for Round 27 and closing requirements:
- R26-AG-01: _hardened_boost_target_game_process positional vs keyword affinity handling
  under streaming app active (CCX0 enforcement) and streaming inactive (passthrough).
- R26-AG-02: _hardened_on_global_afk_15m defensive fallback for active_game_current.
"""

import unittest
from unittest.mock import MagicMock, patch

import core.game_profiles_master as gpm
import core.streamer_optimizer as streamer_optimizer
from ui.main_window import MainWindow

from PyQt6.QtWidgets import QApplication
_QAPP = QApplication.instance() or QApplication(["", "-platform", "offscreen"])


class TestR26AG01BoostTargetGameProcess(unittest.TestCase):
    """R26-AG-01: Verify _hardened_boost_target_game_process prevents TypeError: multiple values for argument 'affinity_cores'."""

    def test_r26_ag_01_positive_streaming_active_positional_affinity_forwarded_to_orig_with_ccx0_cores(self):
        """
        Positive: When streaming is active and affinity_cores is passed positionally:
        - _orig_boost_game receives affinity_cores == CCX0_GAME_CORES positionally.
        - No kwargs['affinity_cores'] added (avoids multiple values conflict).
        - No TypeError is raised.
        """
        mock_orig = MagicMock(return_value=["game.exe boosted"])
        fn = gpm._boost_target_game_process

        with patch.dict(fn.__globals__, {"_orig_boost_game": mock_orig}), \
             patch("core.streamer_optimizer.is_streaming_app_running", return_value=True):

            all_16_cores = list(range(16))
            res = fn("game.exe", all_16_cores)

            self.assertEqual(res, ["game.exe boosted"])
            mock_orig.assert_called_once_with("game.exe", streamer_optimizer.CCX0_GAME_CORES)

    def test_r26_ag_01_negative_streaming_inactive_positional_affinity_forwarded_as_is(self):
        """
        Negative: When streaming is inactive and affinity_cores is passed positionally:
        - _orig_boost_game receives original positional args intact.
        - No mutation occurs.
        """
        mock_orig = MagicMock(return_value=["game.exe boosted"])
        fn = gpm._boost_target_game_process

        with patch.dict(fn.__globals__, {"_orig_boost_game": mock_orig}), \
             patch("core.streamer_optimizer.is_streaming_app_running", return_value=False):

            all_16_cores = list(range(16))
            res = fn("game.exe", all_16_cores)

            self.assertEqual(res, ["game.exe boosted"])
            mock_orig.assert_called_once_with("game.exe", all_16_cores)

    def test_r26_ag_01_positive_streaming_active_keyword_affinity_forwarded_with_ccx0_cores(self):
        """
        Positive (keyword): When streaming is active and affinity_cores is passed as keyword:
        - _orig_boost_game receives kwargs['affinity_cores'] == CCX0_GAME_CORES.
        - No positional arg injected.
        """
        mock_orig = MagicMock(return_value=["game.exe boosted"])
        fn = gpm._boost_target_game_process

        with patch.dict(fn.__globals__, {"_orig_boost_game": mock_orig}), \
             patch("core.streamer_optimizer.is_streaming_app_running", return_value=True):

            all_16_cores = list(range(16))
            res = fn("game.exe", affinity_cores=all_16_cores)

            self.assertEqual(res, ["game.exe boosted"])
            mock_orig.assert_called_once_with("game.exe", affinity_cores=streamer_optimizer.CCX0_GAME_CORES)

    def test_r26_ag_01_negative_streaming_inactive_keyword_affinity_forwarded_as_is(self):
        """
        Negative (keyword): When streaming is inactive and affinity_cores is passed as keyword:
        - _orig_boost_game receives original keyword args intact.
        """
        mock_orig = MagicMock(return_value=["game.exe boosted"])
        fn = gpm._boost_target_game_process

        with patch.dict(fn.__globals__, {"_orig_boost_game": mock_orig}), \
             patch("core.streamer_optimizer.is_streaming_app_running", return_value=False):

            all_16_cores = list(range(16))
            res = fn("game.exe", affinity_cores=all_16_cores)

            self.assertEqual(res, ["game.exe boosted"])
            mock_orig.assert_called_once_with("game.exe", affinity_cores=all_16_cores)

    def test_r26_ag_01_real_orig_boost_game_executes_without_type_error_under_streaming(self):
        """
        Integration: When calling the actual wrapped _orig_boost_game with positional arguments
        while streaming is running, execution completes cleanly without TypeError.
        """
        with patch("core.streamer_optimizer.is_streaming_app_running", return_value=True):
            # Calling directly with nonexistent process name to exercise argument routing down to psutil loop
            all_16_cores = list(range(16))
            res = gpm._boost_target_game_process("nonexistent_game_process_xyz.exe", all_16_cores)
            self.assertEqual(res, [])


class TestR26AG02DefensiveAfkTargetFallback(unittest.TestCase):
    """R26-AG-02: Verify _hardened_on_global_afk_15m defensive fallback for active_game_current."""

    def test_r26_ag_02_positive_afk_initializes_missing_active_game_current(self):
        """
        Positive: When active_game_current is missing on MainWindow instance,
        _hardened_on_global_afk_15m initializes it to None without AttributeError.
        """
        fake_mw = MagicMock(spec=MainWindow)
        # Remove active_game_current attribute so hasattr returns False
        del fake_mw.active_game_current
        fake_mw._check_game_running_status.return_value = (False, "")
        fake_mw.toast = MagicMock()
        fake_mw._sync_preset_ui = MagicMock()

        MainWindow._on_global_afk_15m(fake_mw)
        self.assertEqual(fake_mw.active_game_current, "")


if __name__ == "__main__":
    unittest.main()
