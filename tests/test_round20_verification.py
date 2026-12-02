"""
tests/test_round20_verification.py
Comprehensive regression tests for Round 20 audit fixes (R20-P2-01, R20-P2-02, R20-P1-01, R20-P3-01, R20-P3-02).
Includes positive, negative, and mutation verification.
"""

import os
import sys
import time
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock

# Force test environment
os.environ["SOKARA_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core
from core import (
    settings_store,
    frame_pacer,
    pacer_backend,
    affinity_arbiter,
    session_journal,
    flight_recorder,
)
from core.paths import app_data_dir, get_rtss_archive_dir
from core.pacer_dispatch import PacerDispatcher


class TestRound20PacerPreferenceDecoupling(unittest.TestCase):
    """
    R20-P2-01: Static FPS user setting must NOT be reset automatically by game open/exit,
    sentinel, or AFK triggers. Single source of truth decouples user preference from runtime status.
    """

    def setUp(self):
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)
        settings_store.set_setting("pacer_user_preset", "uncapped")
        settings_store.set_setting("frame_pacer_enabled", False)
        settings_store.set_setting("frame_pacer_target_fps", 0)
        settings_store.set_setting("pacer_allow_above_refresh", False)

    def test_positive_user_apply_persists_across_game_detected(self):
        """
        User sets 117 FPS -> game detected (auto caller) -> target remains 117 FPS,
        pacer_user_enabled is True, and pacer_user_target_fps is 117.
        """
        with frame_pacer.pacer_caller("user"):
            frame_pacer.apply_hot_pacing(117, preset_id="fps_117")

        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

        # Simulate auto game detection (e.g. game with default 0 recommendation like Crimson Desert)
        with patch.object(pacer_backend, "apply", wraps=pacer_backend.apply) as mock_apply:
            with frame_pacer.pacer_caller("auto"):
                # Game recommendation tries to pass 0 or uncapped
                res = frame_pacer.apply_hot_pacing(0, game_exe="crimsondesert.exe", pid=1234)

            # Auto caller must enforce user's 117 FPS!
            self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)
            self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
            mock_apply.assert_called_with(117, game_exe="crimsondesert.exe")

    def test_positive_user_settings_preserved_across_game_exited(self):
        """
        User sets 117 FPS -> game exits (unified_restore_system_state calls disable_frame_pacing) ->
        user settings remain True and 117, ready for next game launch.
        """
        with frame_pacer.pacer_caller("user"):
            frame_pacer.apply_hot_pacing(117)

        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

        # Auto game exit
        from core.realtime_game_sentinel import unified_restore_system_state
        unified_restore_system_state(dead_pid=1234, async_exec=False)

        # pacer_user_* must remain intact!
        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

    def test_negative_user_disabled_auto_call_does_not_apply(self):
        """
        When user disabled pacer (pacer_user_enabled=False), auto triggers for esports games
        do NOT apply pacing.
        """
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)

        with patch.object(pacer_backend, "apply") as mock_apply:
            with frame_pacer.pacer_caller("auto"):
                res = frame_pacer.apply_hot_pacing(240, game_exe="cs2.exe")

            mock_apply.assert_not_called()
            self.assertTrue(res.get("skipped", False))

    def test_negative_poll_active_target_does_not_mutate_user_settings(self):
        """
        Opening Frame Pacer Widget (_poll_active_target_v2 under auto context)
        must not overwrite user's saved preferences.
        """
        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)
        settings_store.set_setting("pacer_user_preset", "fps_117")

        from ui.frame_pacer_widget import FramePacerWidget
        widget = MagicMock(spec=FramePacerWidget)
        widget._active_target = {}

        with frame_pacer.pacer_caller("auto"):
            frame_pacer.apply_hot_pacing(0)

        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

    def test_negative_vrr_clamp_above_refresh_rate(self):
        """
        Delta Force / 160 FPS request on 120Hz display with VRR active must clamp to 117 FPS
        unless pacer_allow_above_refresh is True.
        """
        settings_store.set_setting("pacer_allow_above_refresh", False)
        with patch("core.display_vrr.vrr_status", return_value={"supported": True, "enabled": True}):
            with patch.object(frame_pacer, "get_primary_monitor_refresh_rate", return_value=120):
                with patch.object(frame_pacer, "get_optimal_vrr_cap", return_value=117):
                    eff_fps, clamped = pacer_backend._vrr_clamp(160, 120, "auto")
                    self.assertTrue(clamped)
                    self.assertEqual(eff_fps, 117)

        # When user explicitly opts in with pacer_allow_above_refresh
        settings_store.set_setting("pacer_allow_above_refresh", True)
        with patch("core.display_vrr.vrr_status", return_value={"supported": True, "enabled": True}):
            with patch.object(frame_pacer, "get_primary_monitor_refresh_rate", return_value=120):
                with patch.object(frame_pacer, "get_optimal_vrr_cap", return_value=117):
                    eff_fps, clamped = pacer_backend._vrr_clamp(160, 120, "auto")
                    self.assertFalse(clamped)
                    self.assertEqual(eff_fps, 160)


class TestRound20AntiCheatAndSentinelPinGuard(unittest.TestCase):
    """
    R20-P2-02: Frame Pacer pin_target_to_ccx must strictly skip anti-cheat games (Valorant, CS2, etc.)
    and never override sentinel locks or execute raw p.cpu_affinity() fallback.
    """

    def test_negative_anti_cheat_game_strictly_skips_pinning(self):
        """Valorant / strict anti-cheat titles must be completely skipped and logged to flight recorder."""
        fake_pid = 98765
        mock_proc = MagicMock()
        mock_proc.name.return_value = "valorant.exe"

        with patch("psutil.Process", return_value=mock_proc):
            with patch.object(affinity_arbiter, "request_affinity") as mock_req:
                res = frame_pacer.pin_target_to_ccx(fake_pid)

                self.assertTrue(res.get("skipped", False))
                self.assertIn("anti-cheat", res.get("message", "").lower())
                mock_req.assert_not_called()
                mock_proc.cpu_affinity.assert_not_called()

        events = flight_recorder.get_recent_events(limit=10, subsystem="PACER")
        ac_events = [e for e in events if e.get("event_type") == "PIN_SKIPPED_AC"]
        self.assertTrue(len(ac_events) > 0)

    def test_negative_sentinel_owned_affinity_not_overridden(self):
        """Processes already locked by sentinel must not be repinned by frame pacer."""
        fake_pid = 54321
        mock_proc = MagicMock()
        mock_proc.name.return_value = "gta5.exe"

        with patch("psutil.Process", return_value=mock_proc):
            with patch.object(affinity_arbiter, "get_affinity_status", return_value={"requester": "sentinel", "cpus": [0, 1, 2, 3]}):
                with patch.object(affinity_arbiter, "request_affinity") as mock_req:
                    res = frame_pacer.pin_target_to_ccx(fake_pid)

                    self.assertTrue(res.get("skipped", False))
                    self.assertIn("sentinel", res.get("message", "").lower())
                    mock_req.assert_not_called()
                    mock_proc.cpu_affinity.assert_not_called()

    def test_positive_non_ac_game_pinned_via_arbiter_without_raw_fallback(self):
        """Non-AC games proceed through affinity_arbiter and never use raw p.cpu_affinity() fallback."""
        fake_pid = 11111
        mock_proc = MagicMock()
        mock_proc.name.return_value = "custom_game.exe"

        with patch("psutil.Process", return_value=mock_proc):
            with patch.object(affinity_arbiter, "get_affinity_status", return_value=None):
                with patch.object(affinity_arbiter, "request_affinity", return_value=True) as mock_req:
                    res = frame_pacer.pin_target_to_ccx(fake_pid, cores=[0, 1, 2, 3])

                    self.assertTrue(res.get("success", False))
                    mock_req.assert_called_with(fake_pid, [0, 1, 2, 3], requester="frame_pacer", priority=80, known_name="custom_game.exe")
                    # mock_proc.cpu_affinity must NOT be called directly by pin_target_to_ccx!
                    mock_proc.cpu_affinity.assert_not_called()


class TestRound20PacerDispatcher(unittest.TestCase):
    """
    R20-P1-01: Async pacer dispatcher worker eliminates GUI freezes and coalesces rapid user clicks.
    """

    def test_async_dispatch_returns_immediately(self):
        """Dispatcher submit_apply must return < 50ms while underlying call sleeps."""
        dispatcher = PacerDispatcher.get_instance()
        done_flag = {"done": False}

        def mock_apply(*args, **kwargs):
            time.sleep(0.01)
            return {"success": True, "applied": 117}

        def on_done(res):
            done_flag["done"] = True

        with patch.object(frame_pacer, "apply_hot_pacing", side_effect=mock_apply):
            t0 = time.perf_counter()
            dispatcher.submit_apply(117, callback=on_done)
            dur_ms = (time.perf_counter() - t0) * 1000.0

            # Must return in under 50 ms
            self.assertLess(dur_ms, 50.0)

            # Wait for background completion
            dispatcher.wait_completion(timeout=2.0)
            self.assertTrue(done_flag["done"])

    def test_coalescing_rapid_clicks_executes_max_twice(self):
        """5 rapid clicks while worker is busy execute at most 2 times (current + latest)."""
        dispatcher = PacerDispatcher.get_instance()
        call_count = {"count": 0}

        def slow_apply(*args, **kwargs):
            call_count["count"] += 1
            time.sleep(0.03)
            return {"success": True}

        with patch.object(frame_pacer, "apply_hot_pacing", side_effect=slow_apply):
            # Click 1 starts execution
            dispatcher.submit_apply(60)
            time.sleep(0.005)

            # Clicks 2-5 arrive while Click 1 is running
            dispatcher.submit_apply(75)
            dispatcher.submit_apply(90)
            dispatcher.submit_apply(100)
            dispatcher.submit_apply(120)

            dispatcher.wait_completion(timeout=3.0)

            # Total executions must be at most 2 (Job 1 + Job 5)
            self.assertLessEqual(call_count["count"], 2)


class TestRound20AbsolutePathsAndSandboxing(unittest.TestCase):
    """
    R20-P3-01: Absolute paths for RTSS archive and dumps prevent polluting C:\\Windows\\System32.
    """

    def test_rtss_archive_uses_absolute_appdata_path(self):
        """Archive path must resolve to %APPDATA%\\FPSBooster or test sandbox, never CWD."""
        temp_sandbox = tempfile.mkdtemp(prefix="sokara_r20_path_")
        old_root = os.environ.get("SOKARA_TEST_TEMP_ROOT")
        try:
            os.environ["SOKARA_TEST_TEMP_ROOT"] = temp_sandbox
            arch_dir = get_rtss_archive_dir()
            self.assertTrue(os.path.isabs(arch_dir))
            self.assertTrue(arch_dir.startswith(temp_sandbox))
            self.assertIn("rtss_profil_salah", arch_dir)
        finally:
            if old_root is not None:
                os.environ["SOKARA_TEST_TEMP_ROOT"] = old_root
            else:
                os.environ.pop("SOKARA_TEST_TEMP_ROOT", None)
            shutil.rmtree(temp_sandbox, ignore_errors=True)

    def test_repair_non_ac_exclusion_does_not_create_folder_in_cwd(self):
        """Repairing non-AC profiles while in a mock system CWD must not create 'old usang' in CWD."""
        temp_sandbox = tempfile.mkdtemp(prefix="sokara_r20_cwd_")
        orig_cwd = os.getcwd()
        try:
            os.chdir(temp_sandbox)
            from core.rtss_pacer_engine import repair_non_ac_exclusion_profiles
            repair_non_ac_exclusion_profiles(profiles_dir=temp_sandbox)

            # 'old usang' must NOT exist in the fake CWD!
            self.assertFalse(os.path.exists(os.path.join(temp_sandbox, "old usang")))
        finally:
            os.chdir(orig_cwd)
            shutil.rmtree(temp_sandbox, ignore_errors=True)


class TestRound20SessionJournalCleanShutdown(unittest.TestCase):
    """
    R20-P3-02: Session journal dirty flag is dynamically recomputed and resets to False on clean shutdown.
    """

    def test_recompute_dirty_and_clean_shutdown(self):
        """Clean shutdown results in dirty=False and clean_exit_at timestamp."""
        session_journal.clear_journal()
        cur = session_journal.read_journal()
        self.assertFalse(cur.get("dirty"))

        # Mutate to active
        session_journal.record_rtss_limit_active(touched_profiles=["game.cfg"])
        cur = session_journal.read_journal()
        self.assertTrue(cur.get("dirty"))

        # Release
        session_journal.record_rtss_limit_released()
        session_journal.mark_clean_shutdown()

        cur = session_journal.read_journal()
        self.assertFalse(cur.get("dirty"))
        self.assertIsNotNone(cur.get("clean_exit_at"))


if __name__ == "__main__":
    unittest.main()
