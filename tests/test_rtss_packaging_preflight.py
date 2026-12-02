"""
tests/test_rtss_packaging_preflight.py
Automated test suite verifying Round 7 Findings R7-07 and R7-09:
1. VC++ CRT and MFC runtime preflight checks (rtss_preflight).
2. Isolated non-volatile runtime directory (%LOCALAPPDATA%\\FPSBooster\\rtss\\v73x).
3. Vulkan ImplicitLayers snapshot and cleanup tracking.
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import rtss_pacer_engine


class TestRTSSPackagingPreflight(unittest.TestCase):
    """Verifies runtime packaging, dependency preflight, and Vulkan layer isolation."""

    def setUp(self):
        self._orig_bin_dir = rtss_pacer_engine._RTSS_BIN_DIR

    def tearDown(self):
        rtss_pacer_engine._RTSS_BIN_DIR = self._orig_bin_dir

    def test_rtss_preflight_structure_and_values(self):
        """rtss_preflight returns required structure and consistent logical values (R8-15)."""
        res = rtss_pacer_engine.rtss_preflight()
        self.assertIn("ok", res)
        self.assertIn("compatible", res)
        self.assertEqual(res["ok"], res["compatible"])
        self.assertIn("missing", res)
        self.assertIn("checked_paths", res)
        self.assertIsInstance(res["missing"], list)
        self.assertIsInstance(res["checked_paths"], dict)
        self.assertIn("vcruntime140_x86", res["checked_paths"])
        self.assertIn("mfc140_x86", res["checked_paths"])
        if not res["missing"]:
            self.assertTrue(res["ok"])
            self.assertTrue(res["compatible"])
        else:
            self.assertFalse(res["ok"])
            self.assertFalse(res["compatible"])

    @patch("core.rtss_pacer_engine.is_test_environment")
    def test_runtime_dir_isolated_from_meipass(self, mock_is_test):
        """Runtime directory must resolve to LOCALAPPDATA, never temporary MEIPASS (R8-15)."""
        mock_is_test.return_value = False
        # Reset cached dir
        rtss_pacer_engine._RTSS_BIN_DIR = None

        with patch.dict(os.environ, {"LOCALAPPDATA": r"C:\MockUsers\Test\AppData\Local"}):
            runtime_dir = rtss_pacer_engine.get_rtss_runtime_dir()
            self.assertIn("FPSBooster", runtime_dir)
            self.assertIn("v73x", runtime_dir)
            self.assertNotIn("_MEI", runtime_dir)

    def test_vulkan_implicit_layer_cleanup_logic(self):
        """Vulkan layer cleanup identifies and strips entries added by Sokara without touching real registry (R8-15)."""
        snapshot = [{"hive": "HKCU", "view": "64", "name": r"C:\Existing\Layer.json"}]
        runtime_dir = r"C:\Users\Test\AppData\Local\FPSBooster\rtss\v73x"
        sokara_entry = r"C:\Users\Test\AppData\Local\FPSBooster\rtss\v73x\Vulkan\RTSSVK64.json"

        deleted_values = []
        mock_key = MagicMock()

        def fake_enum_value(k, idx):
            entries = [
                (r"C:\Existing\Layer.json", 0, 4),
                (sokara_entry, 0, 4),
            ]
            if idx < len(entries):
                return entries[idx]
            raise OSError("No more data")

        with patch("winreg.OpenKey", return_value=mock_key) as mock_open, \
             patch("winreg.QueryInfoKey", return_value=(0, 2, 0)), \
             patch("winreg.EnumValue", side_effect=fake_enum_value), \
             patch("winreg.DeleteValue", side_effect=lambda k, val: deleted_values.append(val)):

            # Mock context manager for OpenKey
            mock_key.__enter__.return_value = mock_key
            mock_key.__exit__.return_value = False

            rtss_pacer_engine._cleanup_sokara_vulkan_implicit_layers(snapshot, runtime_dir)

            # sokara_entry MUST be identified and deleted
            self.assertIn(sokara_entry, deleted_values)
            # existing entry from snapshot MUST NOT be deleted
            self.assertNotIn(r"C:\Existing\Layer.json", deleted_values)


if __name__ == "__main__":
    unittest.main()
