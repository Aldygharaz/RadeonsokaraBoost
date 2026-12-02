"""
tests/test_round30_verification.py
Comprehensive Verification Test Suite for Round 30 Audit Fixes (R30-01 through R30-08).

Rules & Invariants Enforced:
- R30-01: Sentinel heal_system_drift must check ac_policy.allow_handle_ops & affinity_arbiter.is_pid_protected
          BEFORE querying cpu_affinity or requesting affinity.
- R30-02: Arbiter protection must be lifetime-based (keyed by PID & create_time) rather than 60s cooldown,
          and ACCESS_DENIED_PROTECTED event logged exactly once per lifetime.
- R30-03: Frame pacer release skips writing registry when no pending backups exist; AntiLag included in HKCU snap.
- R30-04: Battlefield 6 profile description honest disclosure ("AC-Safe: penjadwalan diserahkan ke Windows").
- R30-05: Roblox & optimizer reject installer, updater, setup, crashhandler, and AC targets from kill list.
- R30-06: Sentinel fallback search excludes service processes (*svc.exe, *service.exe).
- R30-07: Pacer backend release_all deduplication when already idle/unpaced.
- R30-08: Lucide icon 'shield-off' presence and validity.
"""

import os
import time
import unittest
from unittest.mock import patch, MagicMock
import psutil

from core import affinity_arbiter
from core import ac_policy
from core import pacer_backend
from core import settings_store
from core import frame_pacer
from core import realtime_game_sentinel
from core import optimizer
from core import profiles
from ui import lucide_icons


class TestR30_01_SentinelAntiCheatGuard(unittest.TestCase):
    """R30-01: Sentinel heal_system_drift anti-cheat guard before handle operations."""

    def test_r30_01_positive_ac_protected_game_affinity_heal_skipped(self):
        """Positive: When target PID is AC-protected, heal_system_drift skips affinity handle operations."""
        mock_proc = MagicMock()
        mock_proc.name.return_value = "bf6.exe"
        mock_proc.create_time.return_value = 123456.0

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc), \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"), \
             patch("core.ac_policy.allow_handle_ops", return_value=False), \
             patch("core.affinity_arbiter.request_affinity") as mock_req:

            report = realtime_game_sentinel.heal_system_drift(active_pid=21088, only_if_game_active=True)

            mock_proc.cpu_affinity.assert_not_called()
            mock_req.assert_not_called()
            self.assertFalse(report.get("game_affinity_healed", False))
            self.assertTrue(any("AC-protected" in d for d in report.get("details", [])))

    def test_r30_01_negative_normal_game_affinity_heal_allowed(self):
        """Negative: When target PID is a normal unprotected game, heal_system_drift re-pins drifted cores."""
        mock_proc = MagicMock()
        mock_proc.name.return_value = "unprotected_game.exe"
        mock_proc.create_time.return_value = 654321.0
        mock_proc.cpu_affinity.return_value = [8, 9, 10, 11]  # drifted

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc), \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"), \
             patch("core.ac_policy.allow_handle_ops", return_value=True), \
             patch("core.affinity_arbiter.is_pid_protected", return_value=False), \
             patch("core.affinity_arbiter.request_affinity", return_value=True) as mock_req:

            report = realtime_game_sentinel.heal_system_drift(active_pid=5555, only_if_game_active=True)

            mock_proc.cpu_affinity.assert_called_once()
            mock_req.assert_called_once_with(5555, list(range(8)), requester="sentinel", force=False, known_name="unprotected_game.exe")
            self.assertTrue(report.get("game_affinity_healed", False))


class TestR30_02_ArbiterLifetimeProtection(unittest.TestCase):
    """R30-02: Arbiter process-lifetime protection and single ACCESS_DENIED_PROTECTED log."""

    def setUp(self):
        with affinity_arbiter._ARBITER_LOCK:
            affinity_arbiter._PROTECTED_PIDS.clear()
            affinity_arbiter._PROTECTED_CTIME.clear()
            affinity_arbiter._PROTECTED_LOGGED.clear()

    def test_r30_02_positive_lifetime_protection_survives_past_60s(self):
        """Positive: Protection persists for process lifetime even after 120+ seconds."""
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 5000.0

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc):

            affinity_arbiter.mark_pid_protected(1111, "test_lifetime")
            self.assertTrue(affinity_arbiter.is_pid_protected(1111))

            # Simulate passage of 120 seconds
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._PROTECTED_PIDS[1111] -= 120.0

            # Still protected because process is alive with matching create_time
            self.assertTrue(affinity_arbiter.is_pid_protected(1111))

    def test_r30_02_positive_lifetime_protection_survives_past_1hour_for_active_process(self):
        """Positive: Active process remains protected even after >3600 seconds due to keepalive."""
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 5000.0

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc):

            affinity_arbiter.mark_pid_protected(4444, "test_1hour")
            self.assertTrue(affinity_arbiter.is_pid_protected(4444))

            # Simulate passage of 4000 seconds
            with affinity_arbiter._ARBITER_LOCK:
                affinity_arbiter._PROTECTED_PIDS[4444] -= 4000.0

            # Still protected because process is alive with matching create_time
            self.assertTrue(affinity_arbiter.is_pid_protected(4444))
            # And keepalive timestamp was refreshed
            with affinity_arbiter._ARBITER_LOCK:
                self.assertIn(4444, affinity_arbiter._PROTECTED_PIDS)

    def test_r30_02_positive_access_denied_logged_only_once(self):
        """Positive: Repeated mark_pid_protected calls emit flight recorder log exactly once."""
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 8888.0

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc), \
             patch("core.flight_recorder.record_event") as mock_record:

            for _ in range(5):
                affinity_arbiter.mark_pid_protected(2222, "repeated_check")

            self.assertEqual(mock_record.call_count, 1)

    def test_r30_02_negative_dead_process_or_recycled_pid_pruned(self):
        """Negative: When process terminates or PID is recycled with different create_time, protection clears."""
        mock_proc = MagicMock()
        mock_proc.create_time.return_value = 7777.0

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc):
            affinity_arbiter.mark_pid_protected(3333, "recycled_test")
            self.assertTrue(affinity_arbiter.is_pid_protected(3333))

        # Process terminates
        with patch("psutil.pid_exists", return_value=False):
            self.assertFalse(affinity_arbiter.is_pid_protected(3333))


class TestR30_03_FRTCReleaseGuardAndAntiLag(unittest.TestCase):
    """R30-03: Frame pacer release skips writing registry when no pending backups exist; AntiLag included."""

    def test_r30_03_positive_release_skipped_when_no_backup(self):
        """Positive: Calling set_amd_hardware_pacing(0) when no backup exists skips driver write."""
        for k in list(settings_store.load_settings().keys()):
            if k.lower().startswith("backup_"):
                settings_store.set_setting(k, None)

        with patch("winreg.SetValueEx") as mock_set:
            res = frame_pacer.set_amd_hardware_pacing(0)
            mock_set.assert_not_called()
            self.assertTrue(res.get("skipped", False))

    def test_r30_03_positive_antilag_present_in_hkcu_keys(self):
        """Positive: AntiLag is included in hkcu_keys_to_snap in _hardened_set_amd_hardware_pacing."""
        import inspect
        source = inspect.getsource(frame_pacer.set_amd_hardware_pacing)
        self.assertIn('"AntiLag"', source)


class TestR30_04_BattlefieldProfileDisclosure(unittest.TestCase):
    """R30-04: Battlefield 6 profile description honest disclosure."""

    def test_r30_04_positive_bf6_description_updated(self):
        """Positive: Battlefield 6 / 2042 profile description reflects AC-Safe scheduling."""
        bf6_prof = profiles.DEFAULT_PROFILES.get("Battlefield 6 / 2042", {})
        self.assertIn("AC-Safe: penjadwalan diserahkan ke Windows", bf6_prof.get("description", ""))


class TestR30_05_RobloxKillTargetsGuard(unittest.TestCase):
    """R30-05: Roblox profile and optimizer reject installer/updater/setup/crashhandler/AC targets."""

    def test_r30_05_positive_roblox_default_profile_clean(self):
        """Positive: Roblox DEFAULT_PROFILES has no installer or crashhandler in extra_kill_targets."""
        r_prof = profiles.DEFAULT_PROFILES.get("Roblox", {})
        kills = r_prof.get("extra_kill_targets", [])
        for k in kills:
            self.assertNotIn("installer", k.lower())
            self.assertNotIn("crashhandler", k.lower())

    def test_r30_05_positive_get_non_essential_filters_installer_and_crashhandler(self):
        """Positive: get_running_non_essential_processes strips installer, updater, setup, crashhandler."""
        p_installer = MagicMock()
        p_installer.info = {"pid": 100, "name": "RobloxPlayerInstaller.exe", "memory_info": MagicMock(rss=1000)}
        p_crash = MagicMock()
        p_crash.info = {"pid": 101, "name": "RobloxCrashHandler.exe", "memory_info": MagicMock(rss=1000)}
        p_updater = MagicMock()
        p_updater.info = {"pid": 102, "name": "EpicGamesUpdater.exe", "memory_info": MagicMock(rss=1000)}
        p_setup = MagicMock()
        p_setup.info = {"pid": 103, "name": "setup.exe", "memory_info": MagicMock(rss=1000)}
        p_valid = MagicMock()
        p_valid.info = {"pid": 104, "name": "cortana.exe", "memory_info": MagicMock(rss=1000)}

        with patch("psutil.process_iter", return_value=[p_installer, p_crash, p_updater, p_setup, p_valid]):
            filtered = optimizer.get_running_non_essential_processes()
            filtered_names = [p["name"] for p in filtered]
            self.assertNotIn("RobloxPlayerInstaller.exe", filtered_names)
            self.assertNotIn("RobloxCrashHandler.exe", filtered_names)
            self.assertNotIn("EpicGamesUpdater.exe", filtered_names)
            self.assertNotIn("setup.exe", filtered_names)

    def test_r30_05_positive_kill_processes_by_pid_rejects_dangerous_targets(self):
        """Positive: kill_processes_by_pid rejects PIDs associated with installer/updater/setup/crashhandler."""
        mock_p = MagicMock()
        mock_p.name.return_value = "GameUpdater.exe"
        mock_p.terminate = MagicMock()
        mock_p.kill = MagicMock()
        with patch("psutil.Process", return_value=mock_p):
            res = optimizer.kill_processes_by_pid([999])
            mock_p.terminate.assert_not_called()
            mock_p.kill.assert_not_called()
            failed = res.get("detail", {}).get("failed", [])
            self.assertTrue(any(f["pid"] == 999 for f in failed))


class TestR30_06_SentinelServiceExclusion(unittest.TestCase):
    """R30-06: Sentinel fallback search excludes service processes (*svc.exe, *service.exe)."""

    def test_r30_06_positive_services_skipped_in_sentinel(self):
        """Positive: heal_system_drift skips service processes like BstkSVC.exe."""
        mock_proc = MagicMock()
        mock_proc.name.return_value = "BstkSVC.exe"

        with patch("psutil.pid_exists", return_value=True), \
             patch("psutil.Process", return_value=mock_proc), \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"):

            report = realtime_game_sentinel.heal_system_drift(active_pid=777, only_if_game_active=True)
            mock_proc.cpu_affinity.assert_not_called()
            self.assertTrue(any("service process" in d for d in report.get("details", [])))


class TestR30_07_PacerBackendReleaseDeduplication(unittest.TestCase):
    """R30-07: Pacer backend release_all deduplication."""

    def test_r30_07_positive_duplicate_release_skipped(self):
        """Positive: Successive release_all calls when already idle return skipped_duplicate."""
        with pacer_backend._ROUTER_LOCK:
            pacer_backend._CURRENT_DECISION = {
                "engine": "amd",
                "game_exe": "game.exe",
                "target_fps": 117,
                "requested_fps": 117,
                "ts": time.time(),
            }

        with patch("core.rtss_pacer_engine.is_rtss_running", return_value=False), \
             patch("core.pacer_backend._frtc_off") as mock_frtc:

            res1 = pacer_backend.release_all()
            self.assertTrue(res1.get("released", False))
            self.assertFalse(res1.get("skipped_duplicate", False))
            self.assertEqual(mock_frtc.call_count, 1)

            res2 = pacer_backend.release_all()
            self.assertTrue(res2.get("skipped_duplicate", False))
            self.assertEqual(mock_frtc.call_count, 1)


class TestR30_08_LucideShieldOffIcon(unittest.TestCase):
    """R30-08: Lucide icon shield-off presence and validity."""

    def test_r30_08_positive_shield_off_path_present(self):
        """Positive: LUCIDE_PATHS contains shield-off with valid SVG path."""
        self.assertIn("shield-off", lucide_icons.LUCIDE_PATHS)
        path = lucide_icons.LUCIDE_PATHS["shield-off"]
        self.assertTrue(path.startswith("<path") or path.startswith("<svg"))
        self.assertIn("m2 2 20 20", path)


if __name__ == "__main__":
    unittest.main()
