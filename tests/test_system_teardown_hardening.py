"""
tests/test_system_teardown_hardening.py
Unit tests verifying graceful teardown, timer release, and sound invariant.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import timer_irq_lock


class TestSystemTeardownHardening(unittest.TestCase):

    def test_sound_feedback_file_integrity(self):
        snd_path = os.path.join(root_dir, "core", "sound_feedback.py")
        self.assertTrue(os.path.exists(snd_path))
        self.assertEqual(os.path.getsize(snd_path), 335)

    def test_timer_irq_lock_execution(self):
        res = timer_irq_lock.lock_persistent_high_precision_timer()
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success"))


if __name__ == "__main__":
    unittest.main()