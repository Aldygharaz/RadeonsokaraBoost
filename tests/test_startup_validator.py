"""
tests/test_startup_validator.py
Unit tests for Startup Validation Gate (P2-Domain 1).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core.startup_validator import StartupValidator, StartupIssue


class TestStartupValidator(unittest.TestCase):

    def setUp(self):
        self.validator = StartupValidator()

    def test_validator_instantiation(self):
        self.assertGreaterEqual(self.validator.total_threads, 1)
        self.assertIsInstance(self.validator.sanctuary_cores, list)

    def test_run_all_returns_list_of_issues(self):
        issues = self.validator.run_all()
        self.assertIsInstance(issues, list)
        for issue in issues:
            self.assertIsInstance(issue, StartupIssue)
            self.assertIn(issue.severity, ("CRITICAL", "HIGH", "MEDIUM", "LOW"))
            self.assertTrue(len(issue.domain) > 0)

    def test_gamedvr_check(self):
        issues = self.validator.check_gamedvr()
        self.assertIsInstance(issues, list)

    def test_amd_delag_check(self):
        issues = self.validator.check_amd_delag()
        self.assertIsInstance(issues, list)

    def test_amd_chill_check(self):
        issues = self.validator.check_amd_chill()
        self.assertIsInstance(issues, list)

    def test_vrr_global_check(self):
        issues = self.validator.check_vrr_global()
        self.assertIsInstance(issues, list)

    def test_audio_sanctuary_check(self):
        issues = self.validator.check_audio_sanctuary()
        self.assertIsInstance(issues, list)

    def test_gpu_clock_floor_check(self):
        issues = self.validator.check_gpu_clock_floor()
        self.assertIsInstance(issues, list)

    def test_wallpaper_engine_compatibility_check(self):
        issues = self.validator.check_wallpaper_engine_compatibility()
        self.assertIsInstance(issues, list)


if __name__ == "__main__":
    unittest.main()
