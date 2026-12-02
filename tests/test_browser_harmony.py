"""
tests/test_browser_harmony.py
Unit tests for Browser and background communication harmony on Zen 2 CCX1.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import streamer_optimizer


class TestBrowserHarmony(unittest.TestCase):

    def test_browser_targets_configured(self):
        targets = streamer_optimizer.STREAMER_BROWSER_TARGETS
        self.assertIn("chrome.exe", targets)
        self.assertIn("msedge.exe", targets)
        self.assertIn("discord.exe", targets)

    def test_browser_cores_isolated_to_ccx1(self):
        cores = streamer_optimizer.CCX1_BROWSER_CORES
        self.assertEqual(cores, [12, 13])
        # Ensure disjoint from CCX0 gaming cores [0..7]
        for c in cores:
            self.assertGreaterEqual(c, 8, f"Browser core {c} leaks into CCX0 gaming cores!")


if __name__ == "__main__":
    unittest.main()