"""
tests/test_streaming_zone_verifier.py
Unit tests for Streaming CCX Zone Verifier & Non-Interference Enforcer (P2-Domain 7).
Covers TikTok LIVE Studio, OBS Studio, Streamlabs, and Subprocess Encoders.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core import streaming_zone_verifier


class TestStreamingZoneVerifier(unittest.TestCase):

    def test_system_zones_definition(self):
        zones = streaming_zone_verifier._get_system_zones()
        self.assertIn("game_zone", zones)
        self.assertIn("encoder_zone", zones)
        self.assertIn("stream_aux_zone", zones)
        self.assertIn("sanctuary_cores", zones)

        # Ensure game zone (CCX0) and sanctuary cores (top 2 threads) are disjoint
        self.assertTrue(zones["game_zone"].isdisjoint(zones["sanctuary_cores"]))

        # On a 16-thread CPU (like 3700X), game zone is {0..7}, sanctuary is {14, 15}, and streaming zones get full CCX1 non-sanctuary
        if zones["total"] >= 16:
            self.assertEqual(zones["game_zone"], set(range(8)))
            # R11-03: Full CCX1 non-sanctuary zone (8-13) without 2-thread starvation
            self.assertEqual(zones["encoder_zone"], [8, 9, 10, 11, 12, 13])
            self.assertEqual(zones["sanctuary_cores"], {14, 15})
            self.assertTrue(set(zones["stream_aux_zone"]).isdisjoint(zones["game_zone"]))
            self.assertTrue(set(zones["stream_aux_zone"]).isdisjoint(zones["sanctuary_cores"]))

    def test_get_active_streaming_pids(self):
        pids = streaming_zone_verifier.get_active_streaming_pids()
        self.assertIsInstance(pids, dict)

    def test_verify_streaming_zone_assignments(self):
        mismatches = streaming_zone_verifier.verify_streaming_zone_assignments()
        self.assertIsInstance(mismatches, list)

    def test_enforce_streaming_zone_assignments(self):
        remediated = streaming_zone_verifier.enforce_streaming_zone_assignments()
        self.assertIsInstance(remediated, list)

    def test_watchdog_lifecycle(self):
        streaming_zone_verifier.start_streaming_zone_verifier(interval_s=60.0)
        self.assertTrue(streaming_zone_verifier._VERIFIER_RUNNING)
        streaming_zone_verifier.stop_streaming_zone_verifier()
        self.assertFalse(streaming_zone_verifier._VERIFIER_RUNNING)


if __name__ == "__main__":
    unittest.main()
