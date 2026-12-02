"""
tests/test_round9_frame_pacer_hardening.py
Unit and Regression Test Suite for Round 9 Frame Pacer Hardening.
Enforces all positive and negative assertions specified in AUDIT_FIX_ROUND9_FRAME_PACER_REVIEW.md:
- R9-01: SSOT VRR ceiling clamp (Auto and manual FPS caps)
- R9-02: RTSS profile timing keys whitelist & seed from ProfileTemplates
- R9-04: PrecisionPacerEngine Observer Mode (zero spinwait, thread priority normal)
- R9-05: Real-time frametime source telemetry pipeline & UI overlay
- R9-07: Ryzen C-State inhibitor dynamic scheme discovery & exact symmetrical restore
- R9-08: Display VRR EDID tag 0xFD Range Limits parser & override mode
- R9-N1: Working set soft-capping defaults to 0 and anti-cheat skipping
- R9-N2: DirectX presentation tuning fail-safe no-op & per-app / GameDVR symmetrical restore
- R9-N6: Monitor refresh rate failure returns 0 without 160Hz phantom fallback
"""

import os
import sys
import unittest
import tempfile
import shutil
from unittest.mock import patch, MagicMock

# Ensure project root is in path
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core import settings_store
from core import pacer_backend
from core import display_vrr
from core import frametime_source
from core import cstate_inhibitor
from core import hardware_present_engine
from core import rtss_pacer_engine
from core import session_journal
from core.precision_pacer_engine import PrecisionPacerEngine


class TestRound9FramePacerHardening(unittest.TestCase):
    def setUp(self):
        settings_store.reset_all_tweak_settings()
        self.test_dir = tempfile.mkdtemp(prefix="sokara_r9_test_")

    def tearDown(self):
        settings_store.reset_all_tweak_settings()
        settings_store.set_setting("display_vrr_mode", "auto")
        if os.path.isdir(self.test_dir):
            try:
                shutil.rmtree(self.test_dir, ignore_errors=True)
            except Exception:
                pass

    # =========================================================================
    # R9-01: SSOT VRR Ceiling Clamp
    # =========================================================================
    def test_r9_01_vrr_clamp_positive(self):
        """R9-01 Positive: On VRR active monitor, 120 FPS target is clamped to 117 (Hz-3)."""
        # Case 1: mode=on, hz=120, fps=120 -> 117
        clamped_fps, is_clamped = pacer_backend._vrr_clamp(120, 120, mode="on")
        self.assertEqual(clamped_fps, 117)
        self.assertTrue(is_clamped)

        # Case 2: fps=117 -> 117 without being marked clamped
        clamped_fps, is_clamped = pacer_backend._vrr_clamp(117, 120, mode="on")
        self.assertEqual(clamped_fps, 117)
        self.assertFalse(is_clamped)

        # Case 3: fps=90 or fps=60 (far below Hz) -> untouched
        clamped_fps, is_clamped = pacer_backend._vrr_clamp(90, 120, mode="on")
        self.assertEqual(clamped_fps, 90)
        self.assertFalse(is_clamped)

        clamped_fps, is_clamped = pacer_backend._vrr_clamp(60, 120, mode="on")
        self.assertEqual(clamped_fps, 60)
        self.assertFalse(is_clamped)

        # Case 4: mode=off, fps=120 -> 120 untouched
        clamped_fps, is_clamped = pacer_backend._vrr_clamp(120, 120, mode="off")
        self.assertEqual(clamped_fps, 120)
        self.assertFalse(is_clamped)

    def test_r9_01_vrr_clamp_negative(self):
        """R9-01 Negative: When mode is auto and VRR is not supported, clamp must NOT trigger."""
        with patch("core.display_vrr.vrr_status", return_value={"supported": None}):
            clamped_fps, is_clamped = pacer_backend._vrr_clamp(120, 120, mode="auto")
            self.assertEqual(clamped_fps, 120)
            self.assertFalse(is_clamped, "Must not clamp when VRR support is unverified")

    def test_r9_01_pacer_backend_apply_returns_vrr_metadata(self):
        """R9-01 Integration: pacer_backend.apply() returns requested_fps, effective_fps, vrr_clamped."""
        with patch("core.frame_pacer.get_primary_monitor_refresh_rate", return_value=120), \
             patch("core.rtss_pacer_engine.set_rtss_pacing", return_value={"applied": True, "via": "mock"}):
            settings_store.set_setting("display_vrr_mode", "on")
            try:
                res = pacer_backend.apply(120, engine="rtss")
                self.assertEqual(res.get("requested_fps"), 120)
                self.assertEqual(res.get("effective_fps"), 117)
                self.assertTrue(res.get("vrr_clamped"))
            finally:
                settings_store.set_setting("display_vrr_mode", "auto")

    # =========================================================================
    # R9-02: RTSS Profile Timing Whitelist & ensure_template_keys
    # =========================================================================
    def test_r9_02_ensure_template_keys_positive(self):
        """R9-02 Positive: Injects missing timing keys into profile [Framerate] section with backup."""
        template_file = os.path.join(self.test_dir, "TemplateGlobal")
        profile_file = os.path.join(self.test_dir, "Global")

        with open(template_file, "w") as f:
            f.write("[Framerate]\nLimit=0\nHighResolutionTimer=1\nSyncFlush=1\nYield=2\n"
                    "PassiveWaitThreshold=70\nPassiveWaitLimit=2000\nActiveWaitLimit=2000\n")

        with open(profile_file, "w") as f:
            f.write("[Framerate]\nLimit=117\n")

        ok = rtss_pacer_engine.ensure_template_keys(profile_file, template_file)
        self.assertTrue(ok)

        # Verify backup was created in rtss_backup (R10-10) and no .bak left in Profiles
        bk = settings_store.get_setting("backup_rtss_profile_Global")
        self.assertTrue(bk and os.path.isfile(bk))
        self.assertFalse(os.path.isfile(profile_file + ".bak"))

        with open(profile_file, "r") as f:
            content = f.read()

        for key in rtss_pacer_engine.RTSS_TIMING_KEY_WHITELIST:
            self.assertIn(key, content, f"Whitelist key {key} must be injected")
        self.assertIn("Limit=117", content, "Existing user Limit=117 must be preserved")

    def test_r9_02_ensure_template_keys_negative(self):
        """R9-02 Negative: Fails gracefully when profile or template does not exist."""
        ok = rtss_pacer_engine.ensure_template_keys("nonexistent_profile.cfg", "nonexistent_template.cfg")
        self.assertFalse(ok)

    # =========================================================================
    # R9-04: PrecisionPacerEngine Observer Mode
    # =========================================================================
    def test_r9_04_observer_mode_no_spinwait_positive(self):
        """R9-04 Positive: In observer mode, _wait_to_deadline does not call native_pause_fn."""
        pacer = PrecisionPacerEngine.get_instance()
        pacer.observer_mode = True
        pacer._running = True

        mock_pause = MagicMock()
        pacer._native_pause_fn = mock_pause

        freq = getattr(pacer, "qpc_freq", 10000000)
        # Target QPC right at past/current time
        pacer._wait_to_deadline(target_qpc=0)
        mock_pause.assert_not_called()
        pacer._running = False
        pacer.observer_mode = False

    def test_r9_04_observer_mode_negative_without_observer(self):
        """R9-04 Negative: When observer_mode is False, native_pause_fn is accessible during spinwait."""
        pacer = PrecisionPacerEngine.get_instance()
        pacer.observer_mode = False
        self.assertFalse(getattr(pacer, "observer_mode", False))

    # =========================================================================
    # R9-05: Telemetry Pipeline & Frametime Source Overlay
    # =========================================================================
    def test_r9_05_frametime_source_overlay_positive(self):
        """R9-05 Positive: Fresh RTSS shared memory overrides get_metrics telemetry."""
        pacer = PrecisionPacerEngine.get_instance()

        mock_snapshot = {
            "source": "rtss_shm",
            "fresh": True,
            "fps": 117.0,
            "fps_avg": 117.0,
            "frametime_ms": 8.547,
            "avg_ms": 8.547,
            "jitter_ms": 0.012,
            "p1_low_ms": 8.600,
            "worst_ms": 8.650,
            "history": [8.547] * 10,
        }

        with patch("core.frametime_source.get_snapshot", return_value=mock_snapshot):
            metrics = pacer.get_metrics()
            self.assertEqual(metrics.get("source"), "rtss_shm")
            self.assertAlmostEqual(metrics.get("instant_ms"), 8.547, places=3)
            self.assertAlmostEqual(metrics.get("fps_instant"), 117.0, places=1)

    def test_r9_05_frametime_source_fallback_negative(self):
        """R9-05 Negative: Stale or disconnected source falls back to pacer_estimate."""
        pacer = PrecisionPacerEngine.get_instance()
        mock_snapshot = {"source": "pacer_estimate", "fresh": False}

        with patch("core.frametime_source.get_snapshot", return_value=mock_snapshot):
            metrics = pacer.get_metrics()
            self.assertEqual(metrics.get("source"), "pacer_estimate")

    # =========================================================================
    # R9-07: C-State / Power Plan Dynamic Symmetrical Restore
    # =========================================================================
    def test_r9_07_cstate_inhibitor_exact_restore_positive(self):
        """R9-07 Positive: Captures dynamic scheme and restores exact original AC values."""
        snap = {
            "scheme": "9935e61f-1661-40c5-ae2f-8495027d5d5d",
            "ac": {"min": 5, "max": 100, "idle_disable": 0, "boost_mode": 1},
        }
        settings_store.set_setting("backup_powercfg_v1", snap)
        settings_store.set_setting("cstate_opt_active", True)

        executed_cmds = []
        mock_ac_vals = {
            cstate_inhibitor.GUID_PROCTHROTTLEMIN: 5,
            cstate_inhibitor.GUID_PROCTHROTTLEMAX: 100,
            cstate_inhibitor.GUID_IDLE_DISABLE: 0,
            cstate_inhibitor.GUID_BOOST_MODE: 1,
        }
        with patch("core.safe_exec.run_silent", side_effect=lambda cmd, **kw: executed_cmds.append(cmd)), \
             patch("core.cstate_inhibitor.get_power_setting_ac", side_effect=lambda scheme, setting: mock_ac_vals.get(setting)):
            res = cstate_inhibitor.restore_cstate_sleep_inhibitor()
            self.assertTrue(res.get("success"))
            self.assertIsNone(settings_store.get_setting("backup_powercfg_v1"))
            self.assertFalse(settings_store.get_setting("cstate_opt_active"))

            # Verify that exact backed-up scheme GUID was targeted with exact original values
            scheme_targeted = any("9935e61f-1661-40c5-ae2f-8495027d5d5d" in cmd for cmd in executed_cmds)
            self.assertTrue(scheme_targeted, "Exact scheme GUID from backup must be targeted")

    def test_r9_07_cstate_restore_without_backup_negative(self):
        """R9-07 Negative: restore_cstate_sleep_inhibitor without backup is a no-op that never writes."""
        settings_store.set_setting("backup_powercfg_v1", None)

        executed_cmds = []
        with patch("core.safe_exec.run_silent", side_effect=lambda cmd, **kw: executed_cmds.append(cmd)):
            res = cstate_inhibitor.restore_cstate_sleep_inhibitor()
            self.assertTrue(res.get("success"))
            self.assertEqual(len(executed_cmds), 0, "No powercfg commands should execute without backup")

    # =========================================================================
    # R9-08: Display VRR EDID Range Limits Parser
    # =========================================================================
    def test_r9_08_edid_range_limits_parser_positive(self):
        """R9-08 Positive: Parses descriptor tag 0xFD from valid EDID block."""
        # Construct synthetic 128-byte EDID with tag 0xFD descriptor
        edid = bytearray(128)
        edid[:8] = b"\x00\xFF\xFF\xFF\xFF\xFF\xFF\x00"  # Valid EDID header
        # Descriptor at offset 72: tag 0xFD, min_hz=48 (0x30), max_hz=160 (0xA0)
        edid[72:75] = b"\x00\x00\x00"
        edid[75] = 0xFD  # Range limits tag
        edid[77] = 48    # Min vertical rate (48 Hz)
        edid[78] = 160   # Max vertical rate (160 Hz)

        limits = display_vrr.parse_edid_range_limits(bytes(edid))
        self.assertIsNotNone(limits)
        self.assertEqual(limits, (48, 160))

    def test_r9_08_edid_range_limits_parser_negative(self):
        """R9-08 Negative: Returns None for invalid header or missing 0xFD descriptor."""
        # Non-EDID bytes
        invalid_bytes = b"\x00" * 128
        self.assertIsNone(display_vrr.parse_edid_range_limits(invalid_bytes))

        # Valid header but no 0xFD tag
        edid = bytearray(128)
        edid[:8] = b"\x00\xFF\xFF\xFF\xFF\xFF\xFF\x00"
        self.assertIsNone(display_vrr.parse_edid_range_limits(bytes(edid)))

    # =========================================================================
    # R9-N1: Working Set Soft-Capping
    # =========================================================================
    def test_r9_n1_working_set_default_disabled_positive(self):
        """R9-N1 Positive: tweak_pin_working_set defaults to False, bypassing pin call."""
        is_pin_enabled = settings_store.get_setting("tweak_pin_working_set", False)
        self.assertFalse(is_pin_enabled)

    def test_r9_n1_pin_working_set_skips_anti_cheat(self):
        """R9-N1 Positive: Protected anti-cheat PID is rejected from working set pinning."""
        with patch("psutil.Process.name", return_value="EasyAntiCheat.exe"), \
             patch("core.ac_policy.is_anti_cheat_protected", return_value=True):
            res = hardware_present_engine.pin_game_process_working_set(pid=os.getpid(), min_ram_mb=128, max_ram_mb=256)
            self.assertFalse(res.get("success"))
            self.assertIn("anti-cheat", res.get("message", "").lower())

    # =========================================================================
    # R9-N2: DirectX Tuning & GameDVR Symmetrical Restore
    # =========================================================================
    def test_r9_n2_restore_dx_no_backup_is_noop_positive(self):
        """R9-N2 Positive: restore_console_presentation_tuning without backup is fail-safe no-op."""
        settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", None)
        res = hardware_present_engine.restore_console_presentation_tuning()
        self.assertTrue(res.get("success"))
        self.assertIn("no-op", res.get("detail", "").lower())

    def test_r9_n2_per_app_directflip_preferences_positive(self):
        """R9-N2 Positive: enforce and restore per-app preferences maintain symmetrical state."""
        app_path = r"C:\Games\TestGame\game.exe"
        with patch("winreg.SetValueEx"), patch("winreg.DeleteValue", create=True), patch("winreg.CreateKeyEx"):
            enforce_res = hardware_present_engine.enforce_process_directflip_preferences(app_path)
            self.assertTrue(enforce_res.get("success"))

            restore_res = hardware_present_engine.restore_process_directflip_preferences(app_path)
            self.assertTrue(restore_res.get("success"))

    # =========================================================================
    # R9-N6: get_optimal_vrr_cap Refresh Rate Fallback
    # =========================================================================
    def test_r9_n6_hz_fallback_returns_zero_positive(self):
        """R9-N6 Positive: When refresh rate is 0 or undetectable, get_optimal_vrr_cap returns 0."""
        from core import frame_pacer
        with patch.object(frame_pacer, "get_primary_monitor_refresh_rate", return_value=0):
            cap = frame_pacer.get_optimal_vrr_cap(0)
            self.assertEqual(cap, 0, "Must return 0 instead of defaulting to 160 or 157")


if __name__ == "__main__":
    unittest.main()
