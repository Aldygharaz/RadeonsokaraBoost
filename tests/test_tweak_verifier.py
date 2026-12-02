"""
tests/test_tweak_verifier.py
Unit tests verifying all tweak states in tweak_verifier.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import tweak_verifier


class TestTweakVerifier(unittest.TestCase):

    def test_verification_registry_count(self):
        self.assertGreaterEqual(len(tweak_verifier.VERIFICATION_REGISTRY), 20)

    def test_verify_all_tweak_states_execution(self):
        from unittest.mock import patch, MagicMock
        mock_proc = MagicMock(returncode=0, stdout="test_output", stderr="")
        with patch("core.safe_exec.run_silent", return_value=mock_proc), \
             patch("core.safe_exec.run_powershell_silent", return_value=mock_proc):
            res = tweak_verifier.verify_all_tweak_states()
        self.assertIsInstance(res, dict)
        self.assertGreaterEqual(len(res), 20)
        for key, info in res.items():
            self.assertIn("active", info, f"Key {key} missing 'active'")
            self.assertIn("detail", info, f"Key {key} missing 'detail'")


if __name__ == "__main__":
    unittest.main()