"""
tests/test_doctor_crash_triage.py
Unit tests verifying Sokara Doctor crash triage:
- Accurate classification of QtCore.pyd crashes (Qt hint vs GPU driver hint)
- Grouping of identical crash events
- Inclusion of fault.log tail
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

class TestDoctorCrashTriage(unittest.TestCase):
    def test_qtcore_crash_classified_as_qt_native_and_grouped(self):
        """Verify Event 1000 with QtCore.pyd produces Qt-specific triage and groups duplicates."""
        from core.sokara_doctor import SokaraDoctor

        event_sample = (
            "Faulting application name: python.exe, version: 3.11.9150.1013, time stamp: 0x660bd2e6\r\n"
            "Faulting module name: QtCore.pyd, version: 6.7.0.0, time stamp: 0x661e56b4\r\n"
            "Exception code: 0xc0000005\r\n"
            "Fault offset: 0x0000000000156d6a\r\n"
            "Faulting process id: 0x3678"
        )

        # 3 identical crash events
        mock_events = [
            {"Id": 1000, "TimeCreated": "2026-10-06T18:33:52", "Message": event_sample},
            {"Id": 1000, "TimeCreated": "2026-10-06T18:40:17", "Message": event_sample},
            {"Id": 1000, "TimeCreated": "2026-10-06T18:50:27", "Message": event_sample},
        ]

        import json
        mock_res = MagicMock()
        mock_res.returncode = 0
        mock_res.stdout = json.dumps(mock_events)

        with tempfile.TemporaryDirectory() as tmp_logs:
            # Write dummy fault.log
            fault_path = os.path.join(tmp_logs, "fault.log")
            with open(fault_path, "w", encoding="utf-8") as f:
                f.write("Thread 0x1234:\n  File 'test.py', line 10 in worker\n")

            doc = SokaraDoctor()
            doc.logs_dir = tmp_logs

            with patch("core.safe_exec.run_powershell_silent", return_value=mock_res):
                triage = doc.triage_errors()

                causes = [c for c in triage.get("actionable_root_causes", []) if c.get("source") == "windows_event_log"]
                self.assertEqual(len(causes), 1, "Duplicate identical crashes must be grouped into 1 actionable cause")

                c = causes[0]
                self.assertIn("Native Qt Runtime Crash", c["defect"])
                self.assertIn("3x", c["defect"])
                self.assertIn("QtCore.pyd", c["defect"])
                self.assertIn("0x0000000000156d6a", c["defect"])
                # Must NOT tell user to update GPU driver for a QtCore crash!
                self.assertNotIn("Radeon GPU driver", c["root_cause"])
                self.assertIn("cooperative stopping", c["remedy"])

                # Check fault.log tail included
                tail = triage.get("fault_log_tail", [])
                self.assertTrue(len(tail) > 0)
                self.assertIn("Thread 0x1234:", tail[0])

    def test_gpu_driver_crash_classified_as_gpu_driver(self):
        """Verify Event 1000 with amdxx64.dll produces GPU driver triage."""
        from core.sokara_doctor import SokaraDoctor

        event_sample = (
            "Faulting application name: radeonboost.exe\r\n"
            "Faulting module name: amdxx64.dll\r\n"
            "Exception code: 0xc0000005\r\n"
            "Fault offset: 0x00000000000abcde"
        )

        mock_events = [{"Id": 1000, "TimeCreated": "2026-10-06T19:00:00", "Message": event_sample}]
        import json
        mock_res = MagicMock()
        mock_res.returncode = 0
        mock_res.stdout = json.dumps(mock_events)

        doc = SokaraDoctor()
        with patch("core.safe_exec.run_powershell_silent", return_value=mock_res):
            triage = doc.triage_errors()
            causes = [c for c in triage.get("actionable_root_causes", []) if c.get("source") == "windows_event_log"]
            self.assertEqual(len(causes), 1)
            self.assertIn("GPU / DirectX Driver Crash", causes[0]["defect"])


if __name__ == "__main__":
    unittest.main()
