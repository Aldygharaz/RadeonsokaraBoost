"""
tests/test_timer_heal_backoff.py
Unit tests verifying 5-minute backoff and rate-limiting on timer resolution heal.
"""
import os
import sys
import time
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.realtime_game_sentinel import heal_system_drift


class TestTimerHealBackoff(unittest.TestCase):
    def tearDown(self):
        sys._rb_last_timer_heal_ts = 0.0

    def test_timer_heal_backoff_enforces_cooldown(self):
        """Verify that heal_system_drift does not spam re-lock when timer is already locked or during cooldown."""
        with patch("core.native_api.query_timer_resolution", return_value={"current_ms": 1.0}), \
             patch("core.native_api.set_timer_resolution") as mock_set_res, \
             patch("core.timer_irq_lock.lock_persistent_high_precision_timer") as mock_lock, \
             patch("core.timer_irq_lock._TIMER_PERIOD_LOCKED", True):

            # Set last heal timestamp to right now (within cooldown)
            sys._rb_last_timer_heal_ts = time.time()

            rep = heal_system_drift(only_if_game_active=False)

            # Re-lock must NOT be triggered during cooldown
            self.assertFalse(rep["timer_healed"])
            mock_set_res.assert_not_called()
            mock_lock.assert_not_called()

            # But when explicitly forced, it must bypass cooldown
            rep_forced = heal_system_drift(only_if_game_active=False, force_timer_heal=True)
            self.assertTrue(rep_forced["timer_healed"])
            mock_set_res.assert_called_with(0.5)
            mock_lock.assert_called()


if __name__ == "__main__":
    unittest.main()
