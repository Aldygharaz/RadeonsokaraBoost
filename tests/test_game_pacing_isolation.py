"""
tests/test_game_pacing_isolation.py
Unit tests verifying game core isolation, CCX partitioning, and Audio Sanctuary affinity.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import streamer_optimizer


class TestGamePacingIsolation(unittest.TestCase):

    def test_ccx0_game_cores(self):
        self.assertEqual(streamer_optimizer.CCX0_GAME_CORES, [0, 1, 2, 3, 4, 5, 6, 7])

    def test_audio_sanctuary_cores(self):
        self.assertEqual(streamer_optimizer.CCX1_AUDIO_CORES, [14, 15])

    def test_cores_disjointness(self):
        game_set = set(streamer_optimizer.CCX0_GAME_CORES)
        audio_set = set(streamer_optimizer.CCX1_AUDIO_CORES)
        encoder_set = set(streamer_optimizer.CCX1_ENCODER_CORES)
        browser_set = set(streamer_optimizer.CCX1_BROWSER_CORES)

        self.assertTrue(game_set.isdisjoint(audio_set))
        self.assertTrue(game_set.isdisjoint(encoder_set))
        self.assertTrue(game_set.isdisjoint(browser_set))
        self.assertTrue(audio_set.isdisjoint(encoder_set))


if __name__ == "__main__":
    unittest.main()