"""
tests/test_frtc_verifier.py
Comprehensive verification suite for AMD FRTC Engine & FRTC Verifier.
"""
import os
import sys
import unittest

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root not in sys.path:
    sys.path.insert(0, root)

from core import frtc_engine, frtc_verifier, optimizer


class TestFRTCVerifier(unittest.TestCase):

    def test_imports_and_callables(self):
        """Verify all essential FRTC engine and verifier callables exist."""
        for fn_name in ["set_amd_hardware_fps_cap", "query_amd_hardware_fps_cap", "sync_external_frtc_to_pacer", "detect_conflicting_limiters"]:
            self.assertTrue(callable(getattr(frtc_engine, fn_name, None)), f"Missing frtc_engine.{fn_name}")

        for fn_name in ["get_sokara_stored_frtc", "get_registry_frtc_status", "verify_frtc_sync", "force_sync_frtc"]:
            self.assertTrue(callable(getattr(frtc_verifier, fn_name, None)), f"Missing frtc_verifier.{fn_name}")

    def test_query_amd_hardware_fps_cap(self):
        """Verify driver query returns dictionary with required keys."""
        status = frtc_engine.query_amd_hardware_fps_cap()
        self.assertIsInstance(status, dict)
        self.assertIn("frtc_enabled", status)
        self.assertIn("target_fps", status)

    def test_verify_frtc_sync_structure(self):
        """Verify frtc_verifier.verify_frtc_sync() returns diagnostic structure."""
        verif = frtc_verifier.verify_frtc_sync()
        self.assertIsInstance(verif, dict)
        self.assertIn("in_sync", verif)
        self.assertIn("registry_status", verif)
        self.assertIn("reasons", verif)

    def test_optimizer_set_amd_hardware_fps_cap_120(self):
        """Test setting 120 FPS hardware cap through optimizer pipeline."""
        import ctypes
        if not (hasattr(ctypes, 'windll') and hasattr(ctypes.windll, 'shell32') and hasattr(ctypes.windll.shell32, 'IsUserAnAdmin') and ctypes.windll.shell32.IsUserAnAdmin()):
            self.skipTest("Requires Administrator elevation to modify HKLM AMD driver registry")

        res = optimizer.set_amd_hardware_fps_cap(120)
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success", False))

        status = frtc_engine.query_amd_hardware_fps_cap()
        self.assertTrue(status.get("frtc_enabled"))
        self.assertEqual(status.get("target_fps"), 120)

        sync = frtc_verifier.verify_frtc_sync()
        self.assertTrue(sync.get("in_sync"))
        self.assertEqual(sync.get("sokara_target"), 120)

    def test_detect_conflicting_limiters(self):
        """Verify conflicting limiter detection runs cleanly."""
        conflicts = frtc_engine.detect_conflicting_limiters()
        self.assertIsInstance(conflicts, dict)


if __name__ == "__main__":
    unittest.main()