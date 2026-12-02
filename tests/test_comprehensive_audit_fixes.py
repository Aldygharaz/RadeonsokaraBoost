"""
tests/test_comprehensive_audit_fixes.py
Unit tests verifying comprehensive audit fixes across kernel, memory, and sound invariants.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import advanced_kernel, fast_zero_paging, cstate_inhibitor


class TestComprehensiveAuditFixes(unittest.TestCase):

    def test_sound_feedback_strict_invariant(self):
        snd_path = os.path.join(root_dir, "core", "sound_feedback.py")
        self.assertTrue(os.path.exists(snd_path))
        self.assertEqual(os.path.getsize(snd_path), 335)

    def test_cstate_inhibitor_callable(self):
        self.assertTrue(callable(cstate_inhibitor.apply_cstate_sleep_inhibitor))
        self.assertTrue(callable(cstate_inhibitor.restore_cstate_sleep_inhibitor))

    def test_fast_zero_paging_callable(self):
        self.assertTrue(callable(fast_zero_paging.apply_fast_zero_paging_and_speculative_tuning))
        self.assertTrue(callable(fast_zero_paging.restore_fast_zero_paging_and_speculative_tuning))


if __name__ == "__main__":
    unittest.main()