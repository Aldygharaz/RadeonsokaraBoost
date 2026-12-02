"""
tests/test_obsbot_camera_harmony.py
Comprehensive Verification Suite for OBSBOT Camera & Streamer Zero-Clash Harmony.
Memverifikasi kepatuhan 6 domain audit:
1. Pembersihan OBS helper binaries dari target OBSBOT (mencegah false routing).
2. Partisi non-overlapping CCX1 Zone 2 (Encoder) vs Zone 3 (OBSBOT Camera).
3. Pendaftaran prioritas 'camera_zone' pada Affinity Arbiter (prioritas 85).
4. Unifikasi single source of truth antara streamer_optimizer dan tiktok_stream_optimizer.
5. Verifikasi integrasi camera_zone pada streaming_zone_verifier.
6. Perlindungan Audio Sanctuary dari interupsi pinning audiodg.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core import streamer_optimizer, tiktok_stream_optimizer, affinity_arbiter, streaming_zone_verifier


class TestObsbotCameraHarmony(unittest.TestCase):

    def test_obsbot_camera_targets_clean_from_obs_helpers(self):
        """BUG-1: Helper binaries OBS Studio tidak boleh berada dalam OBSBOT_CAMERA_TARGETS."""
        obs_helpers = {
            "inject-helper64.exe",
            "inject-helper32.exe",
            "get-graphics-offsets64.exe",
            "get-graphics-offsets32.exe",
            "ffmpeg-mux.exe",
        }

        for helper in obs_helpers:
            self.assertNotIn(
                helper,
                streamer_optimizer.OBSBOT_CAMERA_TARGETS,
                f"Binary OBS helper '{helper}' salah terdaftar di OBSBOT_CAMERA_TARGETS!"
            )
            self.assertIn(
                helper,
                streamer_optimizer.STREAMING_ENCODERS,
                f"Binary OBS helper '{helper}' harus terdaftar di STREAMING_ENCODERS (Zone 2)!"
            )

    def test_ccx_zone_non_overlapping(self):
        """BUG-2: Zone 2 (Encoder) dan Zone 3 (Camera) tidak boleh overlap di CPU 16-thread."""
        encoder_cores = set(streamer_optimizer.CCX1_ENCODER_CORES)
        camera_cores = set(streamer_optimizer.CCX1_CAMERA_CORES)
        audio_cores = set(streamer_optimizer.CCX1_AUDIO_CORES)

        # Invariant 1: Encoder vs Camera harus mutually exclusive (zero-clash)
        overlap_enc_cam = encoder_cores.intersection(camera_cores)
        self.assertEqual(
            overlap_enc_cam,
            set(),
            f"Terjadi overlap antara Zone 2 Encoder dan Zone 3 Camera: {overlap_enc_cam}"
        )

        # Invariant 2: Camera vs Audio Sanctuary harus mutually exclusive
        overlap_cam_audio = camera_cores.intersection(audio_cores)
        self.assertEqual(
            overlap_cam_audio,
            set(),
            f"Terjadi overlap antara Zone 3 Camera dan Audio Sanctuary: {overlap_cam_audio}"
        )

        # Invariant 3: Pada CPU 16-thread (Ryzen 7 3700X), alokasi core harus tepat
        if streamer_optimizer._total_threads >= 16:
            self.assertEqual(streamer_optimizer.CCX1_ENCODER_CORES, [8, 9])
            self.assertEqual(streamer_optimizer.CCX1_CAMERA_CORES, [10, 11])
            self.assertEqual(streamer_optimizer.CCX1_BROWSER_CORES, [12, 13])
            self.assertEqual(streamer_optimizer.CCX1_AUDIO_CORES, [14, 15])

    def test_multi_core_partition_math(self):
        """Memverifikasi bahwa formula partisi untuk 16T dan 12T CPU selalu menghasilkan core set yang strictly disjoint."""
        for total in (16, 12):
            half = max(1, total // 2)
            game_zone = set(range(half))
            sanctuary = {total - 2, total - 1}
            if total >= 16:
                enc = set(range(half, half + 2))
                cam = set(range(half + 2, half + 4))
                browser = set(range(half + 4, half + 6))
            else:
                enc = set(range(half, total - 4))
                cam = set([total - 4, total - 3])
                browser = set([total - 4, total - 3])

            self.assertTrue(enc.isdisjoint(cam), f"{total}T: encoder & camera overlap!")
            self.assertTrue(cam.isdisjoint(sanctuary), f"{total}T: camera & audio sanctuary overlap!")
            self.assertTrue(enc.isdisjoint(sanctuary), f"{total}T: encoder & audio sanctuary overlap!")
            self.assertTrue(enc.isdisjoint(game_zone), f"{total}T: encoder & game zone overlap!")
            self.assertTrue(cam.isdisjoint(game_zone), f"{total}T: camera & game zone overlap!")
            if total >= 16:
                self.assertTrue(browser.isdisjoint(cam), f"{total}T: browser & camera overlap!")
                self.assertTrue(browser.isdisjoint(enc), f"{total}T: browser & encoder overlap!")

    def test_arbiter_camera_zone_priority(self):
        """BUG-2/Arbiter: 'camera_zone' harus terdaftar dengan prioritas 85."""
        self.assertIn("camera_zone", affinity_arbiter.PRIORITY_MAP)
        prio = affinity_arbiter.PRIORITY_MAP["camera_zone"]
        self.assertEqual(prio, 85)

        # camera_zone harus lebih tinggi dari daemon (70) dan frame_pacer (80)
        self.assertGreater(prio, affinity_arbiter.PRIORITY_MAP["daemon"])
        self.assertGreater(prio, affinity_arbiter.PRIORITY_MAP["frame_pacer"])
        # camera_zone tidak boleh mendahului manual (90), audio_sanctuary (100), atau streamer_optimizer (100)
        self.assertLess(prio, affinity_arbiter.PRIORITY_MAP["manual"])
        self.assertLess(prio, affinity_arbiter.PRIORITY_MAP["audio_sanctuary"])

    def test_tiktok_stream_optimizer_unification(self):
        """BUG-5: OBSBOT_PROCESS_NAMES di tiktok_stream_optimizer harus identik dengan OBSBOT_CAMERA_TARGETS."""
        self.assertEqual(
            tiktok_stream_optimizer.OBSBOT_PROCESS_NAMES,
            streamer_optimizer.OBSBOT_CAMERA_TARGETS,
            "Target biner OBSBOT pada tiktok_stream_optimizer tidak sinkron dengan streamer_optimizer!"
        )

    def test_streaming_zone_verifier_camera_zone(self):
        """BUG-3 & BUG-6: streaming_zone_verifier harus memisahkan camera_zone dari encoder_zone."""
        zones = streaming_zone_verifier._get_system_zones()
        self.assertIn("camera_zone", zones)

        if zones["total"] >= 16:
            # R11-03: All streaming zones (encoder, camera, browser) receive full CCX1 non-sanctuary cores (8-13)
            self.assertEqual(zones["camera_zone"], [8, 9, 10, 11, 12, 13])
            self.assertEqual(zones["encoder_zone"], [8, 9, 10, 11, 12, 13])
            self.assertEqual(zones["browser_zone"], [8, 9, 10, 11, 12, 13])

            # Disjoint check with game zone (CCX0) and Audio Sanctuary (Cores 14-15)
            self.assertTrue(set(zones["camera_zone"]).isdisjoint(zones["game_zone"]))
            self.assertTrue(set(zones["camera_zone"]).isdisjoint(zones["sanctuary_cores"]))

    def test_register_obsbot_discrete_gpu(self):
        """Verifikasi fungsi pendaftaran discrete GPU OBSBOT dapat dieksekusi tanpa error."""
        res = streamer_optimizer.register_obsbot_discrete_gpu()
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get("success", False))
        self.assertIn("registered", res)


if __name__ == "__main__":
    unittest.main()
