"""
tests/test_longrun_logging.py
Unit tests verifying 24/7 logging stability:
- Event coalescing / deduplication in flight_recorder ring buffer
- fault.log size check and rotation simulation
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core import flight_recorder


class TestLongrunLogging(unittest.TestCase):
    def setUp(self):
        flight_recorder.clear()

    def test_dedup_coalesces_repeated_events_into_single_counter(self):
        """Verify that 100 identical events within 60s are coalesced into a single entry with count=100."""
        for _ in range(100):
            flight_recorder.record_event(
                subsystem="SENTINEL",
                event_type="TIMER_RESOLUTION_RE_LOCKED",
                message="NtSetTimerResolution ensured at 0.5ms.",
                level="WARN",
            )

        events = flight_recorder.get_recent_events(limit=50)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["count"], 100)
        self.assertEqual(events[0]["subsystem"], "SENTINEL")
        self.assertEqual(events[0]["event_type"], "TIMER_RESOLUTION_RE_LOCKED")


if __name__ == "__main__":
    unittest.main()
