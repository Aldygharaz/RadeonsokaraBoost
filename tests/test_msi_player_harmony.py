"""
tests/test_msi_player_harmony.py
Unit tests for MSI App Player (BlueStacks 5 Pie64 Vulkan 120 FPS) First-Class Adaptation.
Verifies discovery, config inspection, immutability, CCX0 pinning, and non-interference.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from core import mumu_scrcpy_optimizer
from core import streamer_optimizer
from core import frame_pacer
from core import process_api_detector


class TestMsiPlayerHarmony(unittest.TestCase):

    def test_msi_player_executables_discovery(self):
        """Memverifikasi bahwa find_msi_player_executables menemukan HD-Player.exe dan binary service."""
        exes = mumu_scrcpy_optimizer.find_msi_player_executables()
        self.assertIsInstance(exes, list)
        if not exes:
            self.skipTest("Binary MSI App Player belum terpasang di instalasi Windows ini.")
        self.assertGreater(len(exes), 0, "Binary MSI App Player harus terdeteksi di sistem.")
        
        # Harus mencakup HD-Player.exe
        hd_player_found = any("hd-player.exe" in e.lower() for e in exes)
        self.assertTrue(hd_player_found, "HD-Player.exe tidak ditemukan dalam daftar binary MSI Player!")

    def test_msi_player_config_reading(self):
        """Memverifikasi pembacaan konfigurasi bluestacks.conf pengguna (Pie64, Vulkan, 120 FPS)."""
        conf_path = mumu_scrcpy_optimizer.find_msi_player_config()
        if not conf_path:
            self.skipTest("bluestacks.conf belum terpasang di instalasi Windows ini.")
        self.assertIsNotNone(conf_path, "bluestacks.conf tidak ditemukan!")
        self.assertTrue(os.path.isfile(conf_path), f"Path config tidak valid: {conf_path}")

        conf_data = mumu_scrcpy_optimizer.read_msi_player_config()
        self.assertTrue(conf_data.get("found", False))
        self.assertIn(conf_data.get("renderer"), ("Vulkan", "DirectX", "OpenGL"), "Renderer MSI Player harus valid!")
        self.assertIn(conf_data.get("max_fps"), (60, 90, 120, 144, 240), "Max FPS MSI Player harus valid!")
        self.assertEqual(conf_data.get("cpus"), 4, "Alokasi CPU VM harus 4 vCPU!")
        self.assertIn(conf_data.get("ram"), (4096, 6144, 8192), "Alokasi RAM VM harus valid (4096, 6144, 8192 MB)!")
        self.assertIn(conf_data.get("astc"), ("hardware", "software", "disabled"), "ASTC decoding mode harus valid!")

    def test_msi_player_immutability_safeguard(self):
        """Invariant: Konfigurasi pengguna pada bluestacks.conf harus dilindungi 100% (Immutable)."""
        self.assertTrue(
            getattr(mumu_scrcpy_optimizer, "MSI_CONFIG_IMMUTABLE", False),
            "MSI_CONFIG_IMMUTABLE harus bernilai True untuk melindungi konfigurasi pengguna!"
        )

    def test_msi_player_core_partitioning_disjointness(self):
        """Memverifikasi bahwa alokasi CPU untuk MSI Player (CCX0) strictly disjoint dari seluruh zona CCX1."""
        ccx0 = set(mumu_scrcpy_optimizer.CCX0_CORES)
        enc = set(streamer_optimizer.CCX1_ENCODER_CORES)
        cam = set(streamer_optimizer.CCX1_CAMERA_CORES)
        browser = set(streamer_optimizer.CCX1_BROWSER_CORES)
        audio = set(streamer_optimizer.CCX1_AUDIO_CORES)

        # Invariant 1: CCX0 vs CCX1 Encoders
        self.assertTrue(ccx0.isdisjoint(enc), "MSI Player (CCX0) bertabrakan dengan Streaming Encoders (CCX1)!")
        # Invariant 2: CCX0 vs OBSBOT Camera Sanctuary
        self.assertTrue(ccx0.isdisjoint(cam), "MSI Player (CCX0) bertabrakan dengan OBSBOT Camera Sanctuary (CCX1)!")
        # Invariant 3: CCX0 vs Browser & Discord
        self.assertTrue(ccx0.isdisjoint(browser), "MSI Player (CCX0) bertabrakan dengan Browser / Discord (CCX1)!")
        # Invariant 4: CCX0 vs Audio Sanctuary
        self.assertTrue(ccx0.isdisjoint(audio), "MSI Player (CCX0) bertabrakan dengan Audio Sanctuary (CCX1)!")

    def test_msi_player_in_process_api_detector(self):
        """Memverifikasi bahwa process_api_detector memetakan HD-Player ke 'MSI App Player'."""
        self.assertIn("hd-player.exe", process_api_detector.EMULATOR_EXES_MAP)
        self.assertEqual(process_api_detector.EMULATOR_EXES_MAP["hd-player.exe"], "MSI App Player")

        # Dynamic fallback check
        detected, cat, api, name = process_api_detector.is_gpu_workload_process(999999, "hd-player.exe")
        self.assertTrue(detected)
        self.assertEqual(cat, "EMULATOR")
        self.assertIn("MSI App Player", name)

    def test_msi_player_in_frame_pacer_known_games(self):
        """Memverifikasi bahwa frame_pacer mengidentifikasi HD-Player sebagai MSI App Player 120 FPS."""
        self.assertIn("hd-player.exe", frame_pacer.KNOWN_TARGETS_MAP)
        info = frame_pacer.KNOWN_TARGETS_MAP["hd-player.exe"]
        self.assertEqual(info["name"], "MSI App Player")
        self.assertEqual(info["cat"], "EMULATOR")
        self.assertIn(info["preset"], ("60fps", "120fps"))

    def test_detect_active_emulator_structure(self):
        """Memverifikasi fungsi detect_active_emulator mengembalikan struktur yang valid."""
        res = mumu_scrcpy_optimizer.detect_active_emulator()
        self.assertIsInstance(res, dict)
        self.assertIn("type", res)
        self.assertIn("name", res)
        self.assertIn("pids", res)
        self.assertIn("primary_pid", res)
        self.assertIn("renderer", res)
        self.assertIn("max_fps", res)
        self.assertIn("instance", res)
        self.assertIn(res["type"], ("MSI_PLAYER", "MUMU", "NONE"))

    def test_sound_feedback_size_invariant(self):
        """Strict invariant: core/sound_feedback.py harus tepat 335 bytes."""
        sf_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "core", "sound_feedback.py"))
        self.assertTrue(os.path.isfile(sf_path))
        self.assertEqual(os.path.getsize(sf_path), 335, "core/sound_feedback.py size changed!")


if __name__ == "__main__":
    unittest.main()
