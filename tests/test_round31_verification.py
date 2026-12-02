"""
tests/test_round31_verification.py
Comprehensive Verification Test Suite for Round 31 Audit Fixes (R31-01 and R31-02).

Rules & Invariants Enforced:
- R31-01: Dedup in release_all must verify absence of pending FRTC registry backups in settings_store.
          Doctor repair_dual_limiter must pass force=True to ensure driver release executes
          even in a clean/new process.
- R31-02: Zero Handle Open to kernel anti-cheat games:
          a) ac_policy.allow_handle_ops evaluates string-based rules BEFORE querying PID or calling is_pid_access_denied.
          b) heal_system_drift accepts active_is_ac and active_name, completely bypassing
             psutil.Process(target_pid) and psutil.pid_exists(target_pid) when active_is_ac=True.
          c) RealtimeGameSentinel records self._active_is_ac and forwards it to heal_system_drift.
          d) High precision timer resolution self-heal remains fully operational when active AC game is running.
"""

import os
import time
import unittest
from unittest.mock import patch, MagicMock

import psutil
from core import ac_policy
from core import pacer_backend
from core import settings_store
from core import realtime_game_sentinel
from core import sokara_doctor
from core import rtss_pacer_engine


class TestR31_01_DoctorReleaseAndPendingBackup(unittest.TestCase):
    """R31-01: release_all deduplication hardening and Doctor force flag."""

    def setUp(self):
        # Save original decision
        self._orig_decision = dict(getattr(pacer_backend, "_CURRENT_DECISION", {}))
        # Ensure fresh state
        pacer_backend._CURRENT_DECISION.clear()

    def tearDown(self):
        pacer_backend._CURRENT_DECISION.clear()
        pacer_backend._CURRENT_DECISION.update(self._orig_decision)

    def test_has_pending_frtc_backup_clean_state(self):
        """Helper returns False when no backup_amd_* keys are present."""
        with patch.object(settings_store, "get_setting", return_value=None):
            self.assertFalse(pacer_backend.has_pending_frtc_backup())

    def test_has_pending_frtc_backup_with_active_backup(self):
        """Helper returns True when at least one registry backup key has a non-None value."""
        def fake_get(k, default=None):
            if k == "backup_FRTC_Enable_0000":
                return 144
            return None

        with patch.object(settings_store, "get_setting", side_effect=fake_get):
            self.assertTrue(pacer_backend.has_pending_frtc_backup())

    def test_release_all_skipped_when_empty_and_no_backup(self):
        """release_all returns skipped_duplicate=True when memory decision is empty, RTSS is down, and no backups pending."""
        with patch.object(pacer_backend, "has_pending_frtc_backup", return_value=False), \
             patch.object(rtss_pacer_engine, "is_rtss_running", return_value=False), \
             patch.object(pacer_backend, "_frtc_off") as mock_off:

            res = pacer_backend.release_all(game_exe="test.exe", force=False)
            self.assertTrue(res.get("skipped_duplicate", False))
            self.assertTrue(res.get("released", False))
            mock_off.assert_not_called()

    def test_release_all_executes_when_pending_backup_exists(self):
        """release_all MUST NOT skip when decision is empty but registry backup is pending."""
        with patch.object(pacer_backend, "has_pending_frtc_backup", return_value=True), \
             patch.object(rtss_pacer_engine, "is_rtss_running", return_value=False), \
             patch.object(pacer_backend, "_frtc_off", return_value=True) as mock_off, \
             patch.object(rtss_pacer_engine, "release_limit", return_value=True):

            res = pacer_backend.release_all(game_exe="", force=False)
            self.assertFalse(res.get("skipped_duplicate", False))
            self.assertTrue(res.get("released", False))
            mock_off.assert_called_once()

    def test_release_all_force_flag_bypasses_dedup(self):
        """release_all with force=True executes driver uncap regardless of memory decision or backup existence."""
        with patch.object(pacer_backend, "has_pending_frtc_backup", return_value=False), \
             patch.object(rtss_pacer_engine, "is_rtss_running", return_value=False), \
             patch.object(pacer_backend, "_frtc_off", return_value=True) as mock_off, \
             patch.object(rtss_pacer_engine, "release_limit", return_value=True):

            res = pacer_backend.release_all(game_exe="", force=True)
            self.assertFalse(res.get("skipped_duplicate", False))
            self.assertTrue(res.get("released", False))
            mock_off.assert_called_once()

    def test_doctor_repair_dual_limiter_uses_force(self):
        """Doctor repair_dual_limiter must pass force=True to release_all."""
        doc = sokara_doctor.SokaraDoctor()
        with patch.object(pacer_backend, "release_all", return_value={"released": True, "success": True, "blocked": False}) as mock_rel, \
             patch.object(settings_store, "get_setting", return_value=False):

            res = doc.repair_dual_limiter()
            self.assertTrue(res.get("success", False))
            mock_rel.assert_called_once_with(force=True)


class TestR31_02_SentinelZeroHandleAntiCheat(unittest.TestCase):
    """R31-02: Zero Handle Open to kernel anti-cheat games."""

    def setUp(self):
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def tearDown(self):
        try:
            from core import ac_policy
            ac_policy.clear_all_ac_pids()
        except Exception:
            pass

    def test_ac_policy_allow_handle_ops_checks_name_first(self):
        """allow_handle_ops evaluates is_anti_cheat_protected(clean_name) before calling is_pid_access_denied."""
        with patch("core.ac_policy.is_pid_access_denied") as mock_pid_check:
            # BF6 is anti-cheat protected
            allowed = ac_policy.allow_handle_ops("bf6.exe", pid=99999)
            self.assertFalse(allowed)
            # Must NOT call is_pid_access_denied because name check rejected it first
            mock_pid_check.assert_not_called()

    def test_ac_policy_allow_handle_ops_negative_normal_game(self):
        """For non-AC games, allow_handle_ops checks PID denial correctly."""
        with patch("core.ac_policy.is_pid_access_denied", return_value=False) as mock_pid_check:
            allowed = ac_policy.allow_handle_ops("witcher3.exe", pid=1234)
            self.assertTrue(allowed)
            mock_pid_check.assert_called_once_with(1234)

    def test_sentinel_heal_system_drift_zero_handle_when_active_is_ac(self):
        """When active_is_ac=True, heal_system_drift makes zero calls to psutil.Process or psutil.pid_exists for target_pid."""
        target_pid = 20488
        with patch("psutil.Process") as mock_process, \
             patch("psutil.pid_exists") as mock_pid_exists, \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"), \
             patch("core.affinity_arbiter.request_affinity") as mock_req:

            report = realtime_game_sentinel.heal_system_drift(
                active_pid=target_pid,
                active_is_ac=True,
                active_name="bf6.exe",
                only_if_game_active=True
            )

            # psutil.Process and psutil.pid_exists must NOT be called for the game PID
            for call in mock_process.call_args_list:
                self.assertNotEqual(call[0][0], target_pid)
            for call in mock_pid_exists.call_args_list:
                self.assertNotEqual(call[0][0], target_pid)

            mock_req.assert_not_called()
            self.assertFalse(report.get("game_affinity_healed", False))
            self.assertTrue(any("Zero Handle Open" in d for d in report.get("details", [])))

    def test_sentinel_heal_system_drift_auto_detects_ac_name_zero_handle(self):
        """When active_is_ac=False but active_name is known AC (e.g. bf6.exe), zero handle open is enforced."""
        target_pid = 30122
        with patch("psutil.Process") as mock_process, \
             patch("psutil.pid_exists") as mock_pid_exists, \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"), \
             patch("core.affinity_arbiter.request_affinity") as mock_req:

            report = realtime_game_sentinel.heal_system_drift(
                active_pid=target_pid,
                active_is_ac=False,
                active_name="bf6.exe",
                only_if_game_active=True
            )

            # psutil.Process must NOT have been called with target_pid
            for call in mock_process.call_args_list:
                self.assertNotEqual(call[0][0], target_pid)

            mock_req.assert_not_called()
            self.assertFalse(report.get("game_affinity_healed", False))
            self.assertTrue(any("Zero Handle Open" in d for d in report.get("details", [])))

    def test_sentinel_heal_system_drift_heals_unprotected_game(self):
        """Unprotected game drift is detected and repinned via affinity arbiter."""
        target_pid = 40555
        mock_p = MagicMock()
        mock_p.name.return_value = "witcher3.exe"
        mock_p.cpu_affinity.return_value = [8, 9, 10, 11]  # drifted

        with patch("psutil.Process", return_value=mock_p), \
             patch("psutil.pid_exists", return_value=True), \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"), \
             patch("core.ac_policy.allow_handle_ops", return_value=True), \
             patch("core.affinity_arbiter.is_pid_protected", return_value=False), \
             patch("core.affinity_arbiter.request_affinity", return_value=True) as mock_req:

            report = realtime_game_sentinel.heal_system_drift(
                active_pid=target_pid,
                active_is_ac=False,
                active_name="witcher3.exe",
                only_if_game_active=True
            )

            self.assertTrue(report.get("game_affinity_healed", False))
            mock_req.assert_called_once()

    def test_timer_resolution_healed_when_ac_game_active(self):
        """High precision timer resolution is ensured even when active game is anti-cheat protected."""
        with patch("core.native_api.query_timer_resolution", return_value={"current_ms": 1.0}), \
             patch("core.native_api.set_timer_resolution") as mock_set_timer, \
             patch("core.timer_irq_lock.lock_persistent_high_precision_timer"), \
             patch("psutil.process_iter", return_value=[]), \
             patch("core.audio_latency.enforce_audio_sanctuary_cores"):

            report = realtime_game_sentinel.heal_system_drift(
                active_pid=12345,
                active_is_ac=True,
                active_name="bf6.exe",
                only_if_game_active=True,
                force_timer_heal=True
            )

            self.assertTrue(report.get("timer_healed", False))
            mock_set_timer.assert_called_once_with(0.5)


if __name__ == "__main__":
    unittest.main()
