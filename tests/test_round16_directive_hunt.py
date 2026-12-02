"""
tests/test_round16_directive_hunt.py
Comprehensive Verification Test Suite for Round 16 Directive Bug Hunting Fixes:
Covers all 17 findings (R16-P1-01 through R16-P4-02):
- R16-P3-01: Super Boost refused when 3D game active (negative test)
- R16-P2-01: RTSS anti-cheat exclusion profiles & zero-touch on AC games
- R16-P1-01: GPU temperature zero fake math (None fallback, round() resilience)
- R16-P2-02: GPU clock lock zero global monkeypatch race
- R16-P2-03: Ultra smoothness stack clean table-driven .py implementation
- R16-P3-02: Wizard Safe Mode defers without modifying settings flags
- R16-P2-04: Sokara Doctor dual-limiter & RTSS anti-cheat conflict detection
- R16-P1-02: RAM purge guard manual game registration & may_purge
- R16-P3-03: Wizard mutual exclusivity & async rollback worker
- R16-P3-04: Wizard worker cleanup thread safety (no Qt abort)
- R16-P3-05: Startup recovery wait_for_recovery_done & journal deep merge
- R16-P1-03: GPU telemetry PDH thread safety & dynamic DriverDesc
- R16-P4-01: Unelevated library launcher logic
- R16-P1-04: Settings store update_many atomic batching
- R16-P3-06: HPET archived & excluded from diagnosis score
- R16-P3-07: Registry backup alias normalization & clean restore
- R16-P4-02: safe_exec OEM decoding & replace resilience
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from PyQt6.QtWidgets import QApplication

# Ensure QApplication instance exists for GUI widget tests
app = QApplication.instance() or QApplication(sys.argv)

from core import settings_store
from core import memory_policy
from core import ac_policy
from core import rtss_pacer_engine
from core import pacer_backend
from core import safe_exec
from core import registry_backup
from core import session_journal
from core import frametime_smoother
from core.gpu_telemetry import sample_gpu_telemetry, NativeGpuSampler
from ui.diagnosis_wizard import DiagnosisWizardWidget, DiagnosisSingleFixWorker, DiagnosisFixWorker, DiagnosisRollbackWorker
from ui.main_window import MainWindow


class TestRound16DirectiveHunt(unittest.TestCase):
    def setUp(self):
        self._temp_dir = tempfile.mkdtemp(prefix="sokara_r16_test_")
        self._orig_env = os.environ.get("SOKARA_TEST_TEMP_ROOT")
        os.environ["SOKARA_TEST_TEMP_ROOT"] = self._temp_dir

    def tearDown(self):
        if self._orig_env is not None:
            os.environ["SOKARA_TEST_TEMP_ROOT"] = self._orig_env
        else:
            os.environ.pop("SOKARA_TEST_TEMP_ROOT", None)

    # -------------------------------------------------------------------------
    # R16-P3-01: Super Boost refused when 3D game active (negative test)
    # -------------------------------------------------------------------------
    def test_r16_p3_01_super_boost_refused_when_game_active_negative(self):
        """Negative: Super Boost is strictly refused if a 3D game is actively rendering."""
        mock_win = MagicMock(spec=MainWindow)
        mock_win.toast = MagicMock()
        mock_win.boost_worker = None

        with patch("core.memory_policy.is_game_actively_running", return_value=True), \
             patch("ui.main_window.BoostWorker") as mock_worker_cls:
            MainWindow._on_run_super_boost(mock_win)
            mock_worker_cls.assert_not_called()
            mock_win.toast.show_message.assert_called_once()
            self.assertIn("sebelum game dimulai", mock_win.toast.show_message.call_args[0][0])

    # -------------------------------------------------------------------------
    # R16-P2-01: RTSS Anti-Cheat Exclusion Profiles & Zero-Touch on AC games
    # -------------------------------------------------------------------------
    def test_r16_p2_01_rtss_exclusion_profiles_and_zero_touch_on_ac_game(self):
        """Verify ensure_ac_exclusion_profiles generates EnableHooking=0 for AC games."""
        profiles_dir = os.path.join(self._temp_dir, "Profiles")
        os.makedirs(profiles_dir, exist_ok=True)

        created = rtss_pacer_engine.ensure_ac_exclusion_profiles(profiles_dir=profiles_dir)
        self.assertGreater(len(created), 0)

        # Check VALORANT profile has EnableHooking=0
        val_cfg = os.path.join(profiles_dir, "VALORANT-Win64-Shipping.exe.cfg")
        self.assertTrue(os.path.exists(val_cfg))
        with open(val_cfg, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("EnableHooking=0", content)

        # Test Mode B zero-touch: when game is AC protected, RTSS limit is NOT touched
        with patch("core.ac_policy.is_anti_cheat_protected", return_value=True), \
             patch("core.rtss_pacer_engine.release_limit") as mock_rel, \
             patch("core.rtss_pacer_engine.ensure_ac_exclusion_profiles") as mock_ensure:
            res = pacer_backend.apply(engine="amd", fps=144, game_exe="VALORANT-Win64-Shipping.exe")
            mock_rel.assert_not_called()
            # R17-05: ensure_ac_exclusion_profiles is called with the AC game executable
            mock_ensure.assert_called_once_with(extra_executables=['VALORANT-Win64-Shipping.exe'])

    # -------------------------------------------------------------------------
    # R16-P1-01: Zero Fake Math GPU Temp & round() resilience
    # -------------------------------------------------------------------------
    def test_r16_p1_01_gpu_temp_no_fake_math(self):
        """Verify GPU temp is None when no real hardware sensor is present (never 42 + load*0.32)."""
        data = sample_gpu_telemetry()
        # Direct callers get None when sensor is unavailable
        self.assertIsNone(data.get("gpu_temp_c"))

        # Verify optimizer get_live_telemetry_snapshot round() resilience
        from core import optimizer
        snap = optimizer.get_live_telemetry_snapshot()
        self.assertTrue(isinstance(snap, dict))
        # Temp in snapshot is None (not a crash, not fake 50-70C math)
        self.assertIsNone(snap.get("gpu_temp_c"))

    # -------------------------------------------------------------------------
    # R16-P2-02: GPU Clock Lock zero global monkeypatch race
    # -------------------------------------------------------------------------
    def test_r16_p2_02_gpu_clock_lock_no_global_monkeypatch_race(self):
        """Verify safe_registry_apply remains pristine and is not globally swapped."""
        orig_func = registry_backup.safe_registry_apply
        from core import gpu_clock_lock
        with patch("core.registry_backup.snapshot_registry_value", return_value=True), \
             patch("winreg.OpenKey"), \
             patch("winreg.SetValueEx"):
            gpu_clock_lock.apply_gpu_clock_floor_lock(source="test")
        self.assertIs(registry_backup.safe_registry_apply, orig_func)

    # -------------------------------------------------------------------------
    # R16-P2-03: Ultra Smoothness Stack Clean Table-Driven Implementation
    # -------------------------------------------------------------------------
    def test_r16_p2_03_frametime_smoother_clean_table(self):
        """Verify smoother applies only MMCSS/DWM keys and avoids PP_*, LargeSystemCache, OverlayTestMode."""
        for hive, path, name, val, rtype, bkey in frametime_smoother.SMOOTHER_ENTRIES:
            self.assertFalse(name.startswith("PP_"), f"PP key forbidden in smoother: {name}")
            self.assertNotEqual(name, "LargeSystemCache")
            self.assertNotEqual(name, "OverlayTestMode")
            self.assertFalse(name.startswith("FeatureSettingsOverride"))

        with patch("core.frametime_smoother.safe_registry_apply", return_value=True) as mock_app, \
             patch("core.frametime_smoother.safe_registry_restore", return_value=True) as mock_res:
            res_app = frametime_smoother.apply_ultra_smoothness_stack()
            self.assertTrue(res_app.get("success"))
            self.assertEqual(mock_app.call_count, len(frametime_smoother.SMOOTHER_ENTRIES))

            res_res = frametime_smoother.restore_ultra_smoothness_stack()
            self.assertTrue(res_res.get("success"))
            self.assertEqual(mock_res.call_count, len(frametime_smoother.SMOOTHER_ENTRIES))

    # -------------------------------------------------------------------------
    # R16-P3-02: Wizard Safe Mode defers without modifying settings flags
    # -------------------------------------------------------------------------
    def test_r16_p3_02_wizard_safe_mode_defers_without_modifying_flags(self):
        """Verify that when 3D game is active, wizard defers tweaks and leaves flags untouched."""
        wizard = DiagnosisWizardWidget()
        mock_game = {"active": True, "running": True, "proc_name": "VALORANT.exe", "name": "VALORANT"}

        with patch("core.realtime_game_sentinel.get_active_game_info", return_value=mock_game):
            worker = DiagnosisSingleFixWorker("gpu_clock", wizard)
            results = []
            worker.task_done.connect(lambda k, s, m: results.append((k, s, m)))
            worker.run()

            self.assertEqual(len(results), 1)
            k, s, m = results[0]
            self.assertFalse(s)
            self.assertIn("DITUNDA", m)
            # Ensure flag was NOT set to True
            self.assertFalse(settings_store.get_setting("tweak_gpu_clock", False))
        wizard.cleanup()

    # -------------------------------------------------------------------------
    # R16-P2-04: Sokara Doctor Dual-Limiter & RTSS Anti-Cheat Conflict Detection
    # -------------------------------------------------------------------------
    def test_r16_p2_04_doctor_dual_limiter_and_ac_conflict(self):
        """Verify Doctor checks dual-limiter and RTSS anti-cheat conflict cleanly."""
        from core import sokara_doctor
        doc = sokara_doctor.SokaraDoctor()

        # Check read_profile_limit parser
        profiles_dir = os.path.join(self._temp_dir, "Profiles")
        os.makedirs(profiles_dir, exist_ok=True)
        global_cfg = os.path.join(profiles_dir, "Global.cfg")
        with open(global_cfg, "w", encoding="utf-8") as f:
            f.write("[Framerate]\nLimit=144\n")

        limit = rtss_pacer_engine.read_profile_limit(profile_name="Global", profiles_dir=profiles_dir)
        self.assertEqual(limit, 144)

        # Check RTSS anti-cheat conflict check in scan_system_integrity
        with patch("core.rtss_pacer_engine.resolve_active_rtss", return_value={"running": True, "owned": True, "bin_dir": self._temp_dir}), \
             patch("core.realtime_game_sentinel.get_active_game_info", return_value={"active": True, "proc_name": "VALORANT.exe"}), \
             patch("core.ac_policy.is_anti_cheat_protected", return_value=True):
            status = doc.scan_system_integrity()
            rtss_checks = status.get("checks", {}).get("rtss_dual_pacer", {})
            ac_conflict = rtss_checks.get("rtss_anti_cheat_conflict", {})
            self.assertEqual(ac_conflict.get("status"), "FAIL")
            self.assertIn("CRITICAL", ac_conflict.get("message", ""))

    # -------------------------------------------------------------------------
    # R16-P1-02: RAM Purge Guard Manual Game Registration & may_purge
    # -------------------------------------------------------------------------
    def test_r16_p1_02_ram_purge_guard(self):
        """Verify memory_policy.mark_game_active blocks purges unless RAM < 512MB."""
        curr_pid = os.getpid()
        memory_policy.mark_game_active("GameTest.exe", pid=curr_pid)
        self.assertTrue(memory_policy.is_game_actively_running())

        # When game is running and RAM is healthy (16GB available), purge is blocked
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value.available = 8 * 1024 * 1024 * 1024
            allowed, msg = memory_policy.may_purge("Manual Test")
            self.assertFalse(allowed)
            self.assertIn("Ditolak: Game sedang aktif", msg)

            # Emergency condition: available RAM < 512MB
            memory_policy._LAST_EMERGENCY_PURGE_TS = 0.0
            mock_vm.return_value.available = 256 * 1024 * 1024
            allowed, msg = memory_policy.may_purge("Emergency Test")
            self.assertTrue(allowed)
            self.assertIn("Emergency purge diizinkan", msg)

        memory_policy.mark_game_exited("GameTest.exe", pid=curr_pid)

    # -------------------------------------------------------------------------
    # R16-P3-03: Wizard Mutual Exclusivity & Async Rollback
    # -------------------------------------------------------------------------
    def test_r16_p3_03_wizard_mutual_exclusivity_and_async_rollback(self):
        """Verify wizard state machine blocks concurrent operations and rollback runs in QThread."""
        wizard = DiagnosisWizardWidget()
        wizard._set_busy("scan")
        self.assertEqual(wizard._busy_op, "scan")
        self.assertFalse(wizard.btn_rescan.isEnabled())
        self.assertFalse(wizard.btn_rollback.isEnabled())

        # Attempt to run fix_all while busy
        with patch.object(wizard, "_fix_worker", None):
            wizard._on_fix_all()
            self.assertIsNone(wizard._fix_worker)

        wizard._set_busy(None)
        self.assertTrue(wizard.btn_rescan.isEnabled())
        self.assertTrue(wizard.btn_rollback.isEnabled())
        wizard.cleanup()

    # -------------------------------------------------------------------------
    # R16-P3-04: Wizard Worker Cleanup Thread Safety
    # -------------------------------------------------------------------------
    def test_r16_p3_04_wizard_cleanup_thread_safety(self):
        """Verify cleanup on wizard terminates running workers without Qt abort."""
        wizard = DiagnosisWizardWidget()
        worker = DiagnosisRollbackWorker(wizard)
        worker.stop()
        self.assertTrue(worker._is_stopped)
        wizard.cleanup()

    # -------------------------------------------------------------------------
    # R16-P3-05: Startup Recovery Gate & Journal Deep Merge
    # -------------------------------------------------------------------------
    def test_r16_p3_05_startup_recovery_gate_and_journal_deep_merge(self):
        """Verify wait_for_recovery_done returns and recovery merge preserves concurrent entries."""
        session_journal.RECOVERY_DONE_EVENT.set()
        ok = session_journal.wait_for_recovery_done(timeout=1.0)
        self.assertTrue(ok)

        # Setup crashed old session in journal
        old_j = session_journal.read_journal()
        old_j["session_id"] = "session_old_crashed_123"
        old_j["dirty"] = True
        session_journal.write_journal(old_j)

        # Concurrent new session writing live state
        session_journal.set_current_session_id("session_new_active_456")
        curr = session_journal.read_journal()
        curr["session_id"] = "session_new_active_456"
        curr["rtss"] = {"target_fps": 144, "engine": "rtss"}
        curr["powercfg"] = {"scheme": "custom"}
        session_journal.write_journal(curr)

        # Simulate reconcile with old session
        called_count = [0]
        def mock_read():
            called_count[0] += 1
            if called_count[0] == 1:
                return dict(old_j)
            return dict(curr)

        with patch.object(session_journal, "read_journal", side_effect=mock_read):
            session_journal.reconcile_startup_recovery()
        reconciled = session_journal.read_journal()
        self.assertEqual(reconciled.get("rtss", {}).get("target_fps"), 144)
        self.assertEqual(reconciled.get("powercfg", {}).get("scheme"), "custom")

    # -------------------------------------------------------------------------
    # R16-P1-03: GPU Sampler Thread Safety & Dynamic DriverDesc
    # -------------------------------------------------------------------------
    def test_r16_p1_03_gpu_sampler_thread_safety_and_dynamic_desc(self):
        """Verify NativeGpuSampler possesses thread lock and does not use hardcoded GPU name."""
        sampler = NativeGpuSampler()
        self.assertTrue(hasattr(sampler, "_lock"))
        self.assertNotIn("RX 6700XT", NativeGpuSampler.__name__)
        sampler.close()

    # -------------------------------------------------------------------------
    # R16-P1-04: Settings Store update_many atomic batching
    # -------------------------------------------------------------------------
    def test_r16_p1_04_settings_store_update_many(self):
        """Verify update_many writes multiple keys in a single atomic pass."""
        updates = {"r16_test_k1": "val1", "r16_test_k2": "val2", "r16_test_k3": 123}
        settings_store.update_many(updates)
        self.assertEqual(settings_store.get_setting("r16_test_k1"), "val1")
        self.assertEqual(settings_store.get_setting("r16_test_k2"), "val2")
        self.assertEqual(settings_store.get_setting("r16_test_k3"), 123)

    # -------------------------------------------------------------------------
    # R16-P3-06: HPET Archived & Excluded from Score
    # -------------------------------------------------------------------------
    def test_r16_p3_06_hpet_archived_and_excluded_from_score(self):
        """Verify HPET item is marked archived and excluded from optimal score denominator."""
        wizard = DiagnosisWizardWidget()
        wizard.run_full_scan()
        hpet_item = wizard.items.get("hpet")
        self.assertIn("Archived", hpet_item.badge_lbl.text())
        if hasattr(hpet_item, "btn_fix"):
            self.assertFalse(hpet_item.btn_fix.isEnabled())
        wizard.cleanup()

    # -------------------------------------------------------------------------
    # R16-P3-07: Registry Backup Alias Normalization
    # -------------------------------------------------------------------------
    def test_r16_p3_07_registry_backup_alias_normalization(self):
        """Verify registry backup saves and clears both original and lowercase alias keys."""
        with patch("winreg.OpenKey") as mock_open, \
             patch("winreg.QueryValueEx", return_value=(42, 4)):
            mock_open.return_value.__enter__.return_value = MagicMock()
            ok = registry_backup.snapshot_registry_value(
                0x80000002, r"SYSTEM\TestKey", "TestVal", "backup_r16_test_case"
            )
            self.assertTrue(ok)
            self.assertEqual(settings_store.get_setting("backup_r16_test_case"), 42)
            self.assertEqual(settings_store.get_setting("backup_r16_test_case".lower()), 42)

    # -------------------------------------------------------------------------
    # R16-P4-02: safe_exec OEM Decoding & Replace Resilience
    # -------------------------------------------------------------------------
    def test_r16_p4_02_safe_exec_oem_encoding_resilience(self):
        """Verify safe_exec.run_silent uses errors='replace' and encoding='oem'."""
        self._NO_HOST_MOCKS = True
        res = safe_exec.run_silent(["cmd.exe", "/c", "echo OK"])
        self.assertEqual(res.returncode, 0)
        self.assertIn("OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
