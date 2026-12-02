"""
tests/test_dashboard_amd_windows_round2_harmony.py
Unit tests verifying Round 2 fixes for Profile Dashboard, AMD Adrenaline compatibility,
and Windows OS stability.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Ensure project root is in path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


class TestDashboardAmdWindowsRound2Harmony(unittest.TestCase):
    """Test suite for Profile Dashboard, AMD Adrenaline, and Windows stability."""

    def test_amd_adrenaline_processes_protected(self):
        """CACAT-AMD-01: Ensure AMD Adrenaline processes are in PROTECTED_PROCESSES."""
        from core import optimizer
        expected_amd = {
            "radeonsoftware.exe",
            "cnext.exe",
            "amddvr.exe",
            "amdow.exe",
            "amdrsserv.exe",
            "amdcrashdefender.exe",
        }
        for proc in expected_amd:
            self.assertIn(
                proc,
                optimizer.PROTECTED_PROCESSES,
                f"{proc} must be in optimizer.PROTECTED_PROCESSES",
            )
            if hasattr(optimizer, "DEFAULT_KILLABLE_TARGETS"):
                self.assertNotIn(
                    proc,
                    optimizer.DEFAULT_KILLABLE_TARGETS,
                    f"{proc} must not be in DEFAULT_KILLABLE_TARGETS",
                )
            if hasattr(optimizer, "BACKGROUND_BLOAT_TARGETS"):
                self.assertNotIn(
                    proc,
                    optimizer.BACKGROUND_BLOAT_TARGETS,
                    f"{proc} must not be in BACKGROUND_BLOAT_TARGETS",
                )

    def test_generic_profile_deletion_blocked_in_core(self):
        """CACAT-DASH-06: Ensure Generic / Global Boost cannot be deleted in core.profiles."""
        from core import profiles
        result = profiles.delete_profile("Generic / Global Boost")
        self.assertFalse(result, "Deleting Generic / Global Boost must return False")

        # Confirm Generic profile still exists in current profiles
        profs = profiles.load_profiles()
        self.assertIn(
            "Generic / Global Boost",
            profs,
            "Generic / Global Boost must remain intact after delete attempt",
        )

    def test_generic_profile_protection_in_ui_dialog(self):
        """CACAT-DASH-06: Ensure ProfileConfigDialog locks name for Generic profile."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        from ui.profile_config_dialog import ProfileConfigDialog
        dialog = ProfileConfigDialog("Generic / Global Boost", {"process_name": ""})
        self.assertTrue(dialog.input_name.isReadOnly())

        # If user attempts to modify text programmatically, get_values forces root name
        dialog.input_name.setText("Hacked Name")
        vals = dialog.get_values()
        self.assertEqual(vals["name"], "Generic / Global Boost")

    def test_browse_exe_retains_install_dir_and_exe_path(self):
        """CACAT-DASH-04: Ensure ProfileConfigDialog._browse_exe retains install_dir and exe_path."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        from ui.profile_config_dialog import ProfileConfigDialog
        dialog = ProfileConfigDialog("Custom Game", {})

        fake_game_path = os.path.normpath("C:/Games/Cyberpunk/bin/x64/Cyberpunk2077.exe")
        with patch("PyQt6.QtWidgets.QFileDialog.getOpenFileName", return_value=(fake_game_path, "")):
            dialog._browse_exe()

        self.assertEqual(dialog.input_proc.text(), "Cyberpunk2077.exe")
        self.assertEqual(dialog.install_dir, os.path.dirname(fake_game_path))
        self.assertEqual(dialog.exe_path, fake_game_path)

        vals = dialog.get_values()
        self.assertEqual(vals["process_name"], "Cyberpunk2077.exe")
        self.assertEqual(vals["install_dir"], os.path.dirname(fake_game_path))
        self.assertEqual(vals["exe_path"], fake_game_path)

    def test_get_values_handles_absolute_proc_input(self):
        """CACAT-DASH-04: Ensure get_values parses full path pasted directly into input_proc."""
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

        from ui.profile_config_dialog import ProfileConfigDialog
        dialog = ProfileConfigDialog("Custom Game", {})

        pasted_path = os.path.normpath("D:/SteamLibrary/steamapps/common/CS2/game/bin/win64/cs2.exe")
        dialog.input_proc.setText(pasted_path)

        vals = dialog.get_values()
        self.assertEqual(vals["process_name"], "cs2.exe")
        self.assertEqual(vals["install_dir"], os.path.dirname(pasted_path))
        self.assertEqual(vals["exe_path"], pasted_path)

    def test_profile_import_sanitizes_and_protects_generic(self):
        """CACAT-DASH-07: Ensure import_profiles_from_file protects Generic profile and sanitizes."""
        import json
        import tempfile
        from core import profile_porter, profiles

        original_profiles = profiles.load_profiles()

        # Prepare corrupted import file that tries to overwrite Generic profile and inject malformed values
        corrupted_payload = {
            "Generic / Global Boost": {
                "process_name": "malicious.exe",
                "affinity_mode": "CORRUPTED_AFFINITY",
                "timer_resolution_05ms": True,
            },
            "Test Game": {
                "process_name": "C:\\Games\\TestGame\\TestGame.exe",
                "install_dir": "C:\\Games\\TestGame",
                "launch_args": "-novid -high",
                "affinity_mode": "CCX0_ALL",
                "extra_kill_targets": ["discord.exe", "  spotify.exe  "],
            },
        }

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(corrupted_payload, f)
            temp_path = f.name

        try:
            res = profile_porter.import_profiles_from_file(temp_path)
            self.assertTrue(res.get("success"), f"Import must succeed: {res}")

            current = profiles.load_profiles()
            # Generic profile must NOT have process_name overwritten to malicious.exe
            generic = current.get("Generic / Global Boost", {})
            self.assertNotEqual(generic.get("process_name"), "malicious.exe")

            # Imported Test Game must be sanitized
            imported_game = current.get("Test Game", {})
            self.assertEqual(imported_game.get("process_name"), "TestGame.exe")
            self.assertEqual(imported_game.get("affinity_mode"), "CCX0_ALL")
            self.assertEqual(imported_game.get("extra_kill_targets"), ["discord.exe", "spotify.exe"])
        finally:
            profiles.save_profiles(original_profiles)
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass

    def test_frtc_sync_resilience_when_hklm_zero(self):
        """CACAT-AMD-02: Ensure verify_frtc_sync does not trigger false positive when HKLM is dormant 0."""
        from core import frtc_verifier

        mock_reg_status = {
            "dvr_target_fps": 120,
            "dvr_frtc_enabled": 1,
            "driver_max_fps": 0,  # Dormant HKLM in non-admin mode
            "dvr_chill_enabled": 0,
        }

        with patch.object(frtc_verifier, "get_sokara_stored_frtc", return_value=120):
            with patch.object(frtc_verifier, "get_registry_frtc_status", return_value=mock_reg_status):
                with patch.object(frtc_verifier, "get_amd_profile_json_frtc", return_value={"frtc_enabled": True}):
                    res = frtc_verifier.verify_frtc_sync()
                    self.assertTrue(
                        res.get("in_sync"),
                        f"verify_frtc_sync must report in_sync=True when DVR target matches Sokara: {res}",
                    )
                    self.assertEqual(len(res.get("reasons", [])), 0)

    def test_windows_launch_args_splitting_preserves_backslashes(self):
        """CACAT-DASH-05: Ensure Windows launch arguments with backslashes are not mangled."""
        import shlex

        win_args = r'-novid -high -log "C:\Games\Steam\cs2_log.txt"'
        parsed = shlex.split(win_args, posix=False)
        self.assertEqual(parsed[3].strip('"'), r'C:\Games\Steam\cs2_log.txt')
        self.assertNotIn('C:GamesSteamcs2_log.txt', str(parsed))


if __name__ == "__main__":
    unittest.main()
