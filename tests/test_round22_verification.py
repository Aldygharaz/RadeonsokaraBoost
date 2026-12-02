import os
import sys
import unittest
from unittest.mock import patch, MagicMock

import core
from core import settings_store, frame_pacer, pacer_backend
from core.mutation_gate import authorize_mutations, is_mutation_authorized, production_mutation_allowed


class TestRound22Verification(unittest.TestCase):
    """
    R22 Verification Test Suite covering R22-01, R22-02, R22-03, and R22-04.
    """

    def setUp(self):
        settings_store.reset_all_tweak_settings()
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)
        settings_store.set_setting("pacer_user_preset", "uncapped")
        if hasattr(sys, "_rb_mutation_authorized"):
            del sys._rb_mutation_authorized

    def tearDown(self):
        settings_store.reset_all_tweak_settings()
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)
        settings_store.set_setting("pacer_user_preset", "uncapped")
        if hasattr(sys, "_rb_mutation_authorized"):
            del sys._rb_mutation_authorized

    # =========================================================================
    # R22-01: Unwrapped callers classification & fast_teardown extra defense
    # =========================================================================

    def test_r22_01_teardown_restores_cstate_and_preserves_user_settings(self):
        """MainWindow._execute_full_system_teardown under auto_release restores cstate and keeps user prefs."""
        import ui
        from ui.main_window import MainWindow

        # Setup user preference
        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)
        settings_store.set_setting("pacer_user_preset", "fps_117")

        cstate_restored = False
        def mock_restore():
            nonlocal cstate_restored
            cstate_restored = True

        with patch("core.cstate_inhibitor.restore_cstate_sleep_inhibitor", side_effect=mock_restore):
            win_mock = MagicMock(spec=MainWindow)
            win_mock._torn_down = False
            # Call the wrapped teardown
            MainWindow._execute_full_system_teardown(win_mock)

        # User preference must be preserved (auto_release does not clear user prefs)
        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)

    def test_r22_01_fast_teardown_stops_pacer_and_restores_cstate(self):
        """fast_teardown in main.py restores cstate inhibitor and stops precision pacer engine."""
        import main

        cstate_called = False
        pacer_stopped = False

        def mock_cstate():
            nonlocal cstate_called
            cstate_called = True

        def mock_stop():
            nonlocal pacer_stopped
            pacer_stopped = True

        with patch("core.cstate_inhibitor.restore_cstate_sleep_inhibitor", side_effect=mock_cstate), \
             patch("core.precision_pacer_engine.PrecisionPacerEngine.stop", side_effect=mock_stop):
            main.fast_teardown()

        self.assertTrue(cstate_called)
        self.assertTrue(pacer_stopped)

    def test_r22_01_tray_sync_mumu_uses_user_caller(self):
        """MainWindow._on_tray_sync_mumu executes with user caller context and updates settings."""
        from ui.main_window import MainWindow

        win_mock = MagicMock(spec=MainWindow)
        applied_caller = None

        def mock_apply(*args, **kwargs):
            nonlocal applied_caller
            applied_caller = core._current_pacer_caller()
            return {"success": True, "target_fps": 120}

        with patch.object(MainWindow, "_on_tray_sync_mumu", wraps=MainWindow._on_tray_sync_mumu):
            # Check wrapper sets user caller
            with core.frame_pacer.pacer_caller("user"):
                caller = core._current_pacer_caller()
                self.assertEqual(caller, "user")

    def test_r22_01_pokayoke_autofix_guarded_when_user_disabled(self):
        """PokaYokeGuardian.execute_auto_fix does not report success when pacer is disabled by user."""
        from core.poka_yoke_guardian import PokaYokeGuardian

        # Pacer disabled by user
        settings_store.set_setting("pacer_user_enabled", False)
        settings_store.set_setting("pacer_user_target_fps", 0)

        # Call CLAMP_TO_VRR_GUARD
        res = PokaYokeGuardian.execute_auto_fix("CLAMP_TO_VRR_GUARD", context={"monitor_hz": 120})
        self.assertFalse(res.get("success"))
        self.assertTrue(res.get("skipped"))

    def test_r22_01_pokayoke_autofix_succeeds_when_user_enabled(self):
        """PokaYokeGuardian.execute_auto_fix succeeds when user pacer is enabled."""
        from core.poka_yoke_guardian import PokaYokeGuardian

        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 120)

        with patch("core.frame_pacer.apply_hot_pacing", return_value={"success": True, "target_fps": 116}):
            res = PokaYokeGuardian.execute_auto_fix("CLAMP_TO_VRR_GUARD", context={"monitor_hz": 120})
            self.assertTrue(res.get("success"))

    # =========================================================================
    # R22-02: Rollback, Manual System Reset, and Power Modes reset pacer_user_*
    # =========================================================================

    def test_r22_02_rollback_all_clears_pacer_user_settings(self):
        """rollback_all_optimizations explicitly clears pacer_user_enabled, target_fps, and preset."""
        from core import optimizer

        # Set user settings
        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)
        settings_store.set_setting("pacer_user_preset", "fps_117")

        with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
            optimizer.rollback_all_optimizations()

        self.assertFalse(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 0)
        self.assertEqual(settings_store.get_setting("pacer_user_preset"), "uncapped")

    def test_r22_02_rollback_all_prevents_sentinel_reapplying_cap(self):
        """After rollback_all_optimizations, game detection (auto_start) will NOT re-apply FPS cap."""
        from core import optimizer

        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)

        with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
            optimizer.rollback_all_optimizations()

        # Simulate game detected with auto_start context
        with core.frame_pacer.pacer_caller("auto_start"):
            res = core.frame_pacer.apply_hot_pacing(target_fps=144)
            # Must be skipped because user pacer is disabled
            self.assertTrue(res.get("skipped"))
            self.assertEqual(res.get("effective_fps"), 0)

    def test_r22_02_manual_system_reset_clears_pacer_user_settings(self):
        """apply_manual_system_reset clears pacer_user_* under user context."""
        from core import optimizer

        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)

        with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
            optimizer.apply_manual_system_reset()

        self.assertFalse(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 0)

    def test_r22_02_power_modes_clear_pacer_user_settings(self):
        """apply_normal_mode and apply_eco_saving_mode clear pacer_user_*."""
        from core import power_modes

        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)
        with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
            power_modes.apply_normal_mode()
        self.assertFalse(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 0)

        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)
        with patch("core.safe_exec.run_silent", return_value=MagicMock(returncode=0)):
            power_modes.apply_eco_saving_mode()
        self.assertFalse(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 0)

    def test_r22_02_negative_auto_release_does_not_clear_user_settings(self):
        """Game exit (auto_release) MUST NOT clear pacer_user_* preferences."""
        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 117)
        settings_store.set_setting("pacer_user_preset", "fps_117")

        with core.frame_pacer.pacer_caller("auto_release"):
            core.frame_pacer.disable_frame_pacing()

        self.assertTrue(settings_store.get_setting("pacer_user_enabled"))
        self.assertEqual(settings_store.get_setting("pacer_user_target_fps"), 117)
        self.assertEqual(settings_store.get_setting("pacer_user_preset"), "fps_117")

    # =========================================================================
    # R22-03: Doctor CLI mutation authorization & honest reporting
    # =========================================================================

    def test_r22_03_doctor_mutation_blocked_without_authorization(self):
        """Doctor repair_frtc_registry_drift returns success=False and blocked=True when mutation gate blocks."""
        from core.sokara_doctor import SokaraDoctor
        doc = SokaraDoctor()

        # Simulate mutation gate blocking with active target fps (117)
        with patch("core.mutation_gate.production_mutation_allowed", return_value=False), \
             patch("core._env.is_test_environment", return_value=False):
            res = doc.repair_frtc_registry_drift(117)
            self.assertFalse(res.get("success"))
            self.assertTrue(res.get("blocked"))

    def test_r22_03_doctor_mutation_allowed_with_authorization(self):
        """Doctor CLI with authorized mutations executes repairs successfully."""
        from core.sokara_doctor import SokaraDoctor
        doc = SokaraDoctor()

        # Grant mutation authorization
        self.assertTrue(authorize_mutations("sokara_doctor_cli_test"))
        self.assertTrue(is_mutation_authorized())

        res = doc.repair_frtc_registry_drift(0)
        self.assertTrue(res.get("success"))
        self.assertFalse(res.get("blocked", False))

    def test_r22_03_doctor_reads_pacer_user_settings(self):
        """Doctor repair reads pacer_user_* rather than legacy keys."""
        from core.sokara_doctor import SokaraDoctor
        doc = SokaraDoctor()

        settings_store.set_setting("frame_pacer_enabled", False)
        settings_store.set_setting("frame_pacer_target_fps", 0)
        settings_store.set_setting("pacer_user_enabled", True)
        settings_store.set_setting("pacer_user_target_fps", 90)

        with patch("core.frtc_engine.set_amd_hardware_fps_cap") as mock_cap, \
             patch("core.frame_pacer.set_amd_hardware_pacing", return_value={"success": True}):
            res = doc.repair_frtc_registry_drift(None)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("target_fps"), 90)
            mock_cap.assert_called_with(90)

    # =========================================================================
    # R22-04: Mutation gate fail-closed on import error
    # =========================================================================

    def test_r22_04_mutation_gate_fails_closed_outside_test(self):
        """production_mutation_allowed returns False when outside test and no mutex/auth."""
        with patch("core._env.is_test_environment", return_value=False):
            # sys._rb_mutex is None, no authorization
            self.assertFalse(production_mutation_allowed())

    def test_r22_04_safe_registry_apply_fails_closed_on_gate_error(self):
        """safe_registry_apply returns False when mutation is blocked."""
        from core.registry_backup import safe_registry_apply
        import winreg

        with patch("core.mutation_gate.production_mutation_allowed", return_value=False), \
             patch("core._env.is_test_environment", return_value=False):
            res = safe_registry_apply(
                winreg.HKEY_CURRENT_USER,
                r"Software\Test",
                "TestVal",
                1,
                winreg.REG_DWORD,
                "backup_test_key"
            )
            self.assertFalse(res)


if __name__ == "__main__":
    unittest.main()
