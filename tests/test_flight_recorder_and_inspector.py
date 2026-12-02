"""
tests/test_flight_recorder_and_inspector.py
Comprehensive unit tests for Flight Recorder & Unified Debug Inspector.
"""

import os
import sys
import json
import unittest
import tempfile
import psutil

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core import flight_recorder
from core import debug_inspector
from core import affinity_arbiter


class TestFlightRecorder(unittest.TestCase):

    def setUp(self):
        flight_recorder.clear()

    def tearDown(self):
        flight_recorder.clear()

    def test_record_and_get_events(self):
        flight_recorder.record_event(
            subsystem="ARBITER",
            event_type="TEST_LOCK",
            message="Test lock acquired",
            level="INFO",
            data={"pid": 1234, "cpus": [0, 1]},
        )
        self.assertEqual(flight_recorder.get_buffer_count(), 1)

        events = flight_recorder.get_recent_events(limit=10)
        self.assertEqual(len(events), 1)
        ev = events[0]
        self.assertEqual(ev["subsystem"], "ARBITER")
        self.assertEqual(ev["event_type"], "TEST_LOCK")
        self.assertEqual(ev["level"], "INFO")
        self.assertEqual(ev["data"]["pid"], 1234)

    def test_filter_by_subsystem_and_level(self):
        flight_recorder.record_event("ARBITER", "LOCK", "Arbiter info", level="INFO")
        flight_recorder.record_event("PACER", "DROP", "Pacer drop", level="WARNING")
        flight_recorder.record_event("PACER", "CRASH", "Pacer error", level="CRITICAL")

        # Filter subsystem
        pacer_events = flight_recorder.get_recent_events(subsystem="PACER")
        self.assertEqual(len(pacer_events), 2)

        # Filter level WARNING and above
        warn_events = flight_recorder.get_recent_events(min_level="WARNING")
        self.assertEqual(len(warn_events), 2)

        # Filter level CRITICAL
        crit_events = flight_recorder.get_recent_events(min_level="CRITICAL")
        self.assertEqual(len(crit_events), 1)
        self.assertEqual(crit_events[0]["event_type"], "CRASH")

    def test_dump_to_file(self):
        flight_recorder.record_event("SYSTEM", "INIT", "System init", level="INFO")
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
            temp_path = tf.name

        try:
            saved_path = flight_recorder.dump_to_file(filepath=temp_path)
            self.assertTrue(os.path.exists(saved_path))
            with open(saved_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("dump_timestamp", data)
            self.assertIn("events", data)
            self.assertEqual(len(data["events"]), 1)
            self.assertEqual(data["events"][0]["event_type"], "INIT")
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_trigger_anomaly_dump(self):
        with tempfile.TemporaryDirectory() as td:
            anom_file = os.path.join(td, "anomaly.json")
            flight_recorder.record_event("PACER", "STUTTER", "Severe stutter", level="CRITICAL")
            res = flight_recorder.trigger_anomaly_dump(
                reason="Severe 60ms freeze",
                anomaly_data={"freeze_ms": 60.5},
                min_interval_s=0.0,
                async_exec=False,
            )
            self.assertIsNotNone(res)
            self.assertTrue(os.path.exists(res))
            with open(res, "r", encoding="utf-8") as f:
                content = json.load(f)
            self.assertEqual(content["extra_context"]["trigger_reason"], "Severe 60ms freeze")
            if os.path.exists(res):
                os.remove(res)


class TestDebugInspector(unittest.TestCase):

    def test_get_system_debug_snapshot(self):
        snapshot = debug_inspector.get_system_debug_snapshot()
        self.assertIsInstance(snapshot, dict)
        self.assertIn("timestamp_iso", snapshot)
        self.assertIn("hardware", snapshot)
        self.assertIn("arbiter", snapshot)
        self.assertIn("precision_pacer", snapshot)
        self.assertIn("sentinel", snapshot)
        self.assertIn("audio_sanctuary", snapshot)
        self.assertIn("registry_system", snapshot)
        self.assertIn("poka_yoke", snapshot)
        self.assertIn("flight_recorder", snapshot)

        # Verify hardware structure
        hw = snapshot["hardware"]
        self.assertGreaterEqual(hw["cpu_physical_cores"], 1)
        self.assertGreaterEqual(hw["cpu_logical_threads"], 1)

    def test_format_snapshot_as_table(self):
        snapshot = debug_inspector.get_system_debug_snapshot()
        table_str = debug_inspector.format_snapshot_as_table(snapshot)
        self.assertIsInstance(table_str, str)
        self.assertIn("RADEONBOOST UNIFIED DEBUG INSPECTOR", table_str)
        self.assertIn("CPU AFFINITY ARBITER LOCKS", table_str)
        self.assertIn("PRECISION PACER", table_str)
        self.assertIn("AUDIO SANCTUARY", table_str)

    def test_dump_debug_snapshot(self):
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
            temp_path = tf.name

        try:
            saved_path = debug_inspector.dump_debug_snapshot(filepath=temp_path)
            self.assertTrue(os.path.exists(saved_path))
            with open(saved_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("hardware", data)
            self.assertIn("arbiter", data)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_arbiter_flight_recorder_integration(self):
        flight_recorder.clear()
        curr_pid = os.getpid()
        total_cpus = psutil.cpu_count(logical=True) or 8
        all_cores = list(range(total_cpus))

        # Request affinity via arbiter
        res = affinity_arbiter.request_affinity(curr_pid, all_cores, requester="manual", force=True)
        self.assertTrue(res)

        # Check that event was recorded into flight recorder
        events = flight_recorder.get_recent_events(subsystem="ARBITER", limit=5)
        self.assertGreaterEqual(len(events), 1)
        self.assertEqual(events[-1]["event_type"], "LOCK_ACQUIRED")
        self.assertEqual(events[-1]["data"]["pid"], curr_pid)

        # Release affinity
        rel_res = affinity_arbiter.release_affinity(curr_pid, requester="manual")
        self.assertTrue(rel_res)

        events_after = flight_recorder.get_recent_events(subsystem="ARBITER", limit=5)
        self.assertEqual(events_after[-1]["event_type"], "LOCK_RELEASED")


if __name__ == "__main__":
    unittest.main()
