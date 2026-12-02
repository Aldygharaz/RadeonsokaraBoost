"""
tests/test_poka_yoke_guardian.py
Unit tests for Poka-Yoke Guardian system pre-flight conflict inspection and auto-fixes.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core.poka_yoke_guardian import PokaYokeGuardian, EXTERNAL_LIMITERS, STREAMING_EXES, EMULATOR_EXES


class TestPokaYokeGuardian(unittest.TestCase):

    def setUp(self):
        self.guardian = PokaYokeGuardian()

    def test_constants_definitions(self):
        self.assertGreater(len(EXTERNAL_LIMITERS), 0)
        self.assertGreater(len(STREAMING_EXES), 0)
        self.assertGreater(len(EMULATOR_EXES), 0)

    def test_inspect_system_conflicts_returns_list(self):
        conflicts = self.guardian.inspect_system_conflicts()
        self.assertIsInstance(conflicts, list)


if __name__ == "__main__":
    unittest.main()