"""
tests/test_test_isolation.py
Unit tests verifying test environment isolation:
- settings_store does NOT touch real user %APPDATA%\\FPSBooster\\settings.json.
- Doctor filters out test fixture anomaly dumps.
"""
import os
import sys
import hashlib
import unittest
import tempfile

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

class TestTestIsolation(unittest.TestCase):
    def test_settings_store_uses_isolated_path(self):
        """Verify settings_store uses an isolated temporary path under test."""
        from core import settings_store
        s_file = getattr(settings_store, "SETTINGS_FILE", "")
        self.assertTrue(bool(s_file), "SETTINGS_FILE must be defined")
        
        real_user_appdata = os.path.expandvars(r"%USERPROFILE%\AppData\Roaming")
        real_path = os.path.normpath(os.path.join(real_user_appdata, "FPSBooster", "settings.json")).lower()
        
        self.assertNotEqual(
            os.path.normpath(s_file).lower(),
            real_path,
            f"SETTINGS_FILE must not point to real user settings: {s_file}"
        )

    def test_real_user_settings_not_modified_by_test_writes(self):
        """Verify modifying settings in tests does NOT change the real user settings.json."""
        real_user_appdata = os.path.expandvars(r"%USERPROFILE%\AppData\Roaming")
        real_settings_path = os.path.join(real_user_appdata, "FPSBooster", "settings.json")
        
        if os.path.exists(real_settings_path):
            with open(real_settings_path, "rb") as f:
                initial_hash = hashlib.sha256(f.read()).hexdigest()
        else:
            initial_hash = None

        from core import settings_store
        # Write test key
        settings_store.set_setting("test_isolation_key", 999)
        val = settings_store.get_setting("test_isolation_key")
        self.assertEqual(val, 999)

        if initial_hash is not None:
            with open(real_settings_path, "rb") as f:
                current_hash = hashlib.sha256(f.read()).hexdigest()
            self.assertEqual(
                initial_hash, current_hash,
                "Real user settings.json hash must NOT change during unit test execution!"
            )

    def test_doctor_filters_test_fixture_anomalies(self):
        """Verify Sokara Doctor triage filters out synthetic test fixture dumps."""
        from core.sokara_doctor import SokaraDoctor
        import json

        with tempfile.TemporaryDirectory() as tmp_logs:
            # Create a mock test anomaly file
            test_dump = os.path.join(tmp_logs, "flight_anomaly_test_fixture.json")
            with open(test_dump, "w", encoding="utf-8") as f:
                json.dump({
                    "reason": "Synthetic unit test jitter",
                    "source": "test_fixture",
                    "process": "DeltaForceClient",
                    "pid": 1234
                }, f)

            doc = SokaraDoctor()
            doc.logs_dir = tmp_logs
            triage = doc.triage_errors()
            
            # Ensure test fixture is filtered out from actionable root causes
            found_test = any("test_fixture" in str(c).lower() or "1234" in str(c) for c in triage.get("actionable_root_causes", []))
            self.assertFalse(found_test, "Doctor must not include test fixture anomalies in actionable root causes")


if __name__ == "__main__":
    unittest.main()
