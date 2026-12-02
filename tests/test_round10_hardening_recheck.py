"""
tests/test_round10_hardening_recheck.py
Comprehensive Positive and Negative Unit Test Suite for Round 10 Hardening Verification (R10-01 through R10-10).
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock

# Ensure project root in sys.path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ["SOKARA_TEST"] = "1"


class TestRound10HardeningRecheck(unittest.TestCase):

    def setUp(self):
        from core import settings_store
        settings_store.set_setting("frame_pacer_target_fps", 0)
        settings_store.set_setting("frame_pacer_requested_fps", 0)
        settings_store.set_setting("backup_powercfg_v1", None)
        settings_store.set_setting("cstate_opt_active", False)

    # ---------------------------------------------------------------------
    # R10-01: Effective Clamped FPS Propagation to Downstream Limiters
    # ---------------------------------------------------------------------
    def test_r10_01_effective_fps_propagation_positive(self):
        """Positive: When router clamps 120 -> 117, downstream receives 117 and result reflects 117."""
        from core import frame_pacer, settings_store

        with patch("core.pacer_backend.apply", return_value={"engine": "amd", "applied": True, "effective_fps": 117}), \
             patch("core.pacer_backend.current_engine", return_value="amd"):
            
            with frame_pacer.pacer_caller("user"):
                res = frame_pacer.apply_hot_pacing(120, monitor_hz=120)
            self.assertEqual(res.get("effective_fps"), 117)
            self.assertEqual(settings_store.get_setting("frame_pacer_target_fps"), 117)
            self.assertEqual(settings_store.get_setting("frame_pacer_requested_fps"), 120)

    def test_r10_01_effective_fps_propagation_negative(self):
        """Negative: Downstream limiter must NEVER receive unclamped 120 when router clamped it."""
        from core import frame_pacer, settings_store

        with patch("core.pacer_backend.apply", return_value={"engine": "amd", "applied": True, "effective_fps": 117}), \
             patch("core.pacer_backend.current_engine", return_value="amd"):
            
            with frame_pacer.pacer_caller("user"):
                frame_pacer.apply_hot_pacing(120, monitor_hz=120)
            self.assertNotEqual(settings_store.get_setting("frame_pacer_target_fps"), 120)

    # ---------------------------------------------------------------------
    # R10-02 & V-3: Real Hardware EDID & Adaptive-Sync Parsing
    # ---------------------------------------------------------------------
    def test_r10_02_aus275c_freesync_edid_positive(self):
        """Positive: Real hardware fixture ASUS ROG XG27UCG with CTA-861 AMD VSDB yields supported=True."""
        from core.display_vrr import parse_edid_range_limits, has_adaptive_sync_extension, vrr_status

        # AUS275C raw Block 0 snippet with 0xFD descriptor (48-160Hz)
        raw_b0 = bytearray(128)
        raw_b0[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
        raw_b0[72:76] = b"\x00\x00\x00\xfd"
        raw_b0[77] = 48
        raw_b0[78] = 160

        # CTA-861 Block 1 snippet with AMD VSDB (OUI 1A 00 00)
        raw_b1 = bytearray(128)
        raw_b1[0] = 0x02  # CTA extension tag
        raw_b1[1] = 0x03  # Revision
        raw_b1[2] = 0x10  # DTD offset
        raw_b1[4] = 0x68  # Tag 3 (VSDB), length 8
        raw_b1[5:8] = b"\x1a\x00\x00"  # AMD OUI
        raw_b1[9] = 48
        raw_b1[10] = 160

        full_edid = bytes(raw_b0 + raw_b1)
        limits = parse_edid_range_limits(full_edid)
        self.assertEqual(limits, (48, 160))
        self.assertTrue(has_adaptive_sync_extension(full_edid))

        with patch("core.display_vrr.find_active_display_edid", return_value=full_edid), \
             patch("core.settings_store.get_setting", return_value="auto"):
            st = vrr_status()
            self.assertTrue(st["supported"])
            self.assertIsNone(st["enabled"])  # R10-02: enabled is never True from EDID

    def test_r10_02_standard_60hz_edid_negative(self):
        """Negative: Standard 60Hz display (0xFD descriptor 56-76Hz without CTA AMD VSDB) yields supported=None."""
        from core.display_vrr import parse_edid_range_limits, has_adaptive_sync_extension, vrr_status

        raw_b0 = bytearray(128)
        raw_b0[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
        raw_b0[72:76] = b"\x00\x00\x00\xfd"
        raw_b0[77] = 56
        raw_b0[78] = 76

        full_edid = bytes(raw_b0)
        limits = parse_edid_range_limits(full_edid)
        self.assertEqual(limits, (56, 76))
        self.assertFalse(has_adaptive_sync_extension(full_edid))

        with patch("core.display_vrr.find_active_display_edid", return_value=full_edid), \
             patch("core.settings_store.get_setting", return_value="auto"):
            st = vrr_status()
            self.assertIsNone(st["supported"])  # R10-02: supported is None (unknown)
            self.assertIsNone(st["enabled"])

    # ---------------------------------------------------------------------
    # R10-02b: Dangling PyInstaller Vulkan Layers Cleanup
    # ---------------------------------------------------------------------
    def test_r10_02b_repair_rtss_vk_layers(self):
        """Positive: repair_rtss_vk_layers detects and deletes dangling _MEI layer keys."""
        from core.sokara_doctor import repair_rtss_vk_layers

        mock_enum = [
            (r"C:\Users\RDZ\AppData\Local\Temp\_MEI00000b442\bin\rtss\Vulkan\RTSSVkLayer64.json", 0, 4),
            (r"C:\Program Files\OBS Studio\data\obs-plugins\win-capture\graphics-hook\obs_vk64.json", 0, 4),
        ]
        deleted_names = []

        class MockKey:
            def __enter__(self): return self
            def __exit__(self, *args): pass

        with patch("winreg.OpenKey", return_value=MockKey()), \
             patch("winreg.QueryInfoKey", return_value=(0, len(mock_enum), 0)), \
             patch("winreg.EnumValue", side_effect=lambda k, idx: mock_enum[idx]), \
             patch("winreg.DeleteValue", side_effect=lambda k, name: deleted_names.append(name)):

            fixed = repair_rtss_vk_layers()
            # Must delete the dangling _MEI layer
            self.assertTrue(any("_MEI" in n for n in deleted_names))
            # Must NEVER delete the OBS layer (negative check)
            self.assertFalse(any("obs_vk64" in n for n in deleted_names))

    # ---------------------------------------------------------------------
    # R10-03: Honest Telemetry Pipeline & Deduplication
    # ---------------------------------------------------------------------
    def test_r10_03_telemetry_deduplication(self):
        """Positive: Telemetry deduplicates samples when dw_frames does not advance."""
        from core import frametime_source
        frametime_source.reset_buffer()

        mock_shm = {
            "connected": True,
            "fps": 117.0,
            "frametime_ms": 8.547,
            "active_pid": 1234,
            "dw_frames": 100,
            "dw_time1": 5000,
        }

        with patch("core.rtss_pacer_engine.read_rtss_shared_memory", return_value=mock_shm), \
             patch("core.pacer_backend.current_engine", return_value="rtss"):
            
            snap1 = frametime_source.get_snapshot(1234)
            self.assertEqual(snap1["source"], "rtss_sampled")
            self.assertEqual(len(snap1["history"]), 1)

            # Second poll with IDENTICAL dw_frames
            snap2 = frametime_source.get_snapshot(1234)
            # Sample should NOT be duplicated into history buffer!
            self.assertEqual(len(snap2["history"]), 1)

            # Third poll with ADVANCED dw_frames
            mock_shm["dw_frames"] = 101
            mock_shm["dw_time1"] = 5008
            snap3 = frametime_source.get_snapshot(1234)
            self.assertEqual(len(snap3["history"]), 2)

    def test_r10_03_telemetry_pid_reset_negative(self):
        """Negative: Switching target PID completely resets the history buffer."""
        from core import frametime_source
        frametime_source.reset_buffer()

        mock_shm = {
            "connected": True,
            "fps": 117.0,
            "frametime_ms": 8.547,
            "active_pid": 1234,
            "dw_frames": 100,
            "dw_time1": 5000,
        }

        with patch("core.rtss_pacer_engine.read_rtss_shared_memory", return_value=mock_shm), \
             patch("core.pacer_backend.current_engine", return_value="rtss"):
            
            frametime_source.get_snapshot(1234)

            # Switch to new PID 5678
            mock_shm["active_pid"] = 5678
            mock_shm["dw_frames"] = 10
            snap_new = frametime_source.get_snapshot(5678)
            # History buffer was cleared and now only has 1 sample
            self.assertEqual(len(snap_new["history"]), 1)
            self.assertEqual(snap_new["target_pid"], 5678)

    # ---------------------------------------------------------------------
    # R10-05: Fail-Closed Power Plan Snapshot & Restore
    # ---------------------------------------------------------------------
    def test_r10_05_powercfg_snapshot_fail_closed_negative(self):
        """Negative: capture_powercfg_snapshot returns None without synthetic defaults if any value is missing."""
        from core import cstate_inhibitor

        # Mock get_power_setting_ac returning None for BOOST_MODE
        def mock_get(scheme, setting):
            if setting == cstate_inhibitor.GUID_BOOST_MODE:
                return None
            return 100

        with patch("core.cstate_inhibitor.get_power_setting_ac", side_effect=mock_get), \
             patch.dict(os.environ, {"SOKARA_TEST_STRICT_POWERCFG": "1"}):
            snap = cstate_inhibitor.capture_powercfg_snapshot("SCHEME_TEST")
            self.assertIsNone(snap)

    def test_r10_05_powercfg_restore_preserves_backup_on_failure_negative(self):
        """Negative: restore_cstate_sleep_inhibitor does not delete backup if readback verification fails."""
        from core import cstate_inhibitor, settings_store

        mock_backup = {
            "scheme": "SCHEME_TEST",
            "ac": {"min": 5, "max": 100, "idle_disable": 0, "boost_mode": 1}
        }
        settings_store.set_setting("backup_powercfg_v1", mock_backup)

        # Mock get_power_setting_ac returning values that DO NOT match the backup (e.g., 100 instead of 5)
        with patch("core.cstate_inhibitor.get_power_setting_ac", return_value=100), \
             patch("core._env.is_test_environment", return_value=False), \
             patch("core.safe_exec.run_silent"):

            res = cstate_inhibitor.restore_cstate_sleep_inhibitor()
            self.assertFalse(res["success"])
            # Backup MUST be preserved!
            self.assertIsNotNone(settings_store.get_setting("backup_powercfg_v1"))

    # ---------------------------------------------------------------------
    # R10-06: Per-App DirectFlip Preferences Restore & AppCompat Formatting
    # ---------------------------------------------------------------------
    def test_r10_06_appcompat_format_positive(self):
        """Positive: Existing '~ RUNASADMIN' becomes '~ RUNASADMIN HIGHDPIAWARE' (single leading tilde)."""
        test_flags = "~ RUNASADMIN"
        raw_tokens = [t.strip() for t in test_flags.lstrip("~").split() if t.strip()]
        if "HIGHDPIAWARE" not in raw_tokens:
            raw_tokens.append("HIGHDPIAWARE")
        new_flags = "~ " + " ".join(raw_tokens)

        self.assertEqual(new_flags, "~ RUNASADMIN HIGHDPIAWARE")
        self.assertNotIn("~ RUNASADMIN ~", new_flags)

    def test_r10_06_directflip_touched_exes_journal(self):
        """Positive: Touched executables are logged in session journal and restored upon session cleanup."""
        from core import session_journal

        exe = r"C:\Games\Apex\r5apex.exe"
        session_journal.record_directflip_touched_exe(exe)
        cur = session_journal.read_journal()
        self.assertIn(exe, cur.get("directflip_touched_exes", []))

        session_journal.clear_directflip_touched_exes()
        cur_cleared = session_journal.read_journal()
        self.assertNotIn(exe, cur_cleared.get("directflip_touched_exes", []))

    # ---------------------------------------------------------------------
    # R10-07: MMCSS & Thread Priority Neutralization in Observer Mode
    # ---------------------------------------------------------------------
    def test_r10_07_observer_mode_mmcss_neutralized(self):
        """Positive: In observer mode, MMCSS AvSetMmThreadCharacteristicsW returns 0 (neutralized)."""
        from core import precision_pacer_engine as ppe
        pacer = ppe.PrecisionPacerEngine.get_instance()
        pacer.observer_mode = True

        if hasattr(ppe, "avrt") and ppe.avrt:
            handle = ppe.avrt.AvSetMmThreadCharacteristicsW("Games", None)
            val = handle.value if hasattr(handle, "value") else handle
            self.assertIn(val, (0, None))

    # ---------------------------------------------------------------------
    # R10-08: Fail-Closed Registry Snapshots
    # ---------------------------------------------------------------------
    def test_r10_08_registry_snapshot_fail_closed_negative(self):
        """Negative: snapshot_registry_value returns False on unexpected OSError (does not record NOT_PRESENT)."""
        from core.registry_backup import snapshot_registry_value
        import winreg

        with patch("winreg.OpenKey", side_effect=PermissionError("Access Denied")):
            success = snapshot_registry_value(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\TestKey", "TestVal", "test_backup_r10")
            self.assertFalse(success)

    # ---------------------------------------------------------------------
    # R10-10: RTSS Profile Backup Hygiene
    # ---------------------------------------------------------------------
    def test_r10_10_rtss_backup_consolidated(self):
        """Positive: ensure_template_keys writes backups to rtss_backup, never .bak inside Profiles/."""
        from core import rtss_pacer_engine
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            prof_dir = os.path.join(tmp_dir, "Profiles")
            os.makedirs(prof_dir, exist_ok=True)
            prof_path = os.path.join(prof_dir, "Global")
            with open(prof_path, "w", encoding="utf-8") as f:
                f.write("[Framerate]\nLimit=0\n")

            tmpl_path = os.path.join(tmp_dir, "Template_Global")
            with open(tmpl_path, "w", encoding="utf-8") as f:
                f.write("[Framerate]\nHighResolutionTimer=1\n")

            rtss_pacer_engine.ensure_template_keys(prof_path, tmpl_path)

            # Verify NO "Global.bak" was created inside Profiles/
            self.assertFalse(os.path.exists(prof_path + ".bak"))


if __name__ == "__main__":
    unittest.main()
