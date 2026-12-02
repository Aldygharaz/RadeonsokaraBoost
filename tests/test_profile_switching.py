"""
tests/test_profile_switching.py
Unit tests for game/app profile management, loading, switching, and defaults.
"""
import os
import sys
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import profiles


class TestProfileSwitching(unittest.TestCase):

    def test_default_profiles_integrity(self):
        self.assertEqual(len(profiles.DEFAULT_PROFILES), 17)
        self.assertIn("Delta Force: Hawk Ops", profiles.DEFAULT_PROFILES)
        self.assertIn("MSI App Player (Android Emulator)", profiles.DEFAULT_PROFILES)

    def test_load_profiles(self):
        loaded = profiles.load_profiles()
        self.assertIsInstance(loaded, dict)
        self.assertGreaterEqual(len(loaded), 17)

    def test_profile_fields(self):
        for name, p in profiles.DEFAULT_PROFILES.items():
            self.assertIn("process_name", p, f"Profile {name} missing process_name")
            self.assertIn("affinity_mode", p, f"Profile {name} missing affinity_mode")
            self.assertIn("auto_boost", p, f"Profile {name} missing auto_boost")
            self.assertIn("description", p, f"Profile {name} missing description")


    def test_delta_force_target_fps_configured(self):
        df_prof = profiles.DEFAULT_PROFILES.get("Delta Force: Hawk Ops")
        self.assertIsNotNone(df_prof)
        self.assertEqual(df_prof.get("target_fps"), 160)

    def test_add_or_update_and_delete_profile_lifecycle(self):
        test_name = "__UnitTest_TempGame__"
        res = profiles.add_or_update_profile(
            test_name,
            process_name="temp_game.exe",
            affinity_mode="CCX0_ALL",
            extra_kill_targets=[],
            auto_boost=True,
            description="Unit test profile"
        )
        self.assertTrue(res.get("success", False))

        loaded = profiles.load_profiles()
        self.assertIn(test_name, loaded)
        self.assertEqual(loaded[test_name]["process_name"], "temp_game.exe")

        del_res = profiles.delete_profile(test_name)
        self.assertTrue(del_res.get("success", False))

        loaded_after = profiles.load_profiles()
        self.assertNotIn(test_name, loaded_after)


if __name__ == "__main__":
    unittest.main()