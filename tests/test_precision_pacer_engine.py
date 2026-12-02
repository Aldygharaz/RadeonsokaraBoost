"""
tests/test_precision_pacer_engine.py
Unit tests for PrecisionPacerEngine singleton, metric telemetry, and cadence calculations.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core.precision_pacer_engine import PrecisionPacerEngine, HARMONIC_CADENCE_TIERS, is_esports_game_process


class TestPrecisionPacerEngine(unittest.TestCase):

    def setUp(self):
        self.engine = PrecisionPacerEngine.get_instance()

    def test_singleton_identity(self):
        engine2 = PrecisionPacerEngine.get_instance()
        self.assertIs(self.engine, engine2)

    def test_harmonic_cadence_tiers_definition(self):
        self.assertIsInstance(HARMONIC_CADENCE_TIERS, (dict, list, tuple))

    def test_is_esports_game_process(self):
        self.assertTrue(is_esports_game_process("cs2.exe"))
        self.assertTrue(is_esports_game_process("valorant.exe") or is_esports_game_process("valorant-win64-shipping.exe"))
        self.assertFalse(is_esports_game_process("notepad.exe"))

    def test_get_metrics_structure(self):
        metrics = self.engine.get_metrics()
        self.assertIsInstance(metrics, dict)
        for field in ["stability_percent", "jitter_ms", "avg_ms"]:
            self.assertIn(field, metrics)

    def test_cadence_transition(self):
        res = self.engine.apply_cadence_transition(60)
        self.assertIsInstance(res, dict)
        self.assertEqual(self.engine.target_fps, 60.0)


if __name__ == "__main__":
    unittest.main()