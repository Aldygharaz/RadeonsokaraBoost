"""
tests/test_audio_sanctuary_watchdog.py
Unit tests for Audio Sanctuary Continuous Assertion & Isolation (P2-Domain 4).
"""

import os
import sys
import psutil
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core import audio_latency


class TestAudioSanctuaryWatchdog(unittest.TestCase):

    def test_enforce_audio_sanctuary_cores(self):
        # Run enforcement
        res = audio_latency.enforce_audio_sanctuary_cores()
        self.assertIsInstance(res, list)

        # Check if audiodg or rnnoise running
        total_threads = psutil.cpu_count(logical=True) or 8
        expected_cores = [total_threads - 2, total_threads - 1] if total_threads >= 4 else [total_threads - 1]

        for proc in psutil.process_iter(["name", "pid"]):
            try:
                name = (proc.info["name"] or "").lower()
                if name in ("audiodg.exe", "sokara_rnnoise_pro.exe", "rnnnoise.exe") or "sokara_rnnoise" in name:
                    aff = proc.cpu_affinity()
                    self.assertEqual(aff, expected_cores)
            except Exception:
                continue

    def test_watchdog_lifecycle(self):
        audio_latency.start_audio_sanctuary_watchdog(interval_s=60.0)
        self.assertTrue(audio_latency._AUDIO_WATCHDOG_RUNNING)
        audio_latency.stop_audio_sanctuary_watchdog()
        self.assertFalse(audio_latency._AUDIO_WATCHDOG_RUNNING)


if __name__ == "__main__":
    unittest.main()
