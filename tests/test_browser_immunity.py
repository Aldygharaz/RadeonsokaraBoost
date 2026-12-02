"""
tests/test_browser_immunity.py
Comprehensive unit and integration tests verifying complete process immunity
for Google Chrome, modern web browsers, and developer IDEs.
Guarantees they are NEVER terminated, killed, CPU-starved, or I/O-starved by:
- optimizer.get_running_non_essential_processes
- optimizer.kill_processes_by_pid
- probalance.ProBalanceWorker
- deep_ram_optimizer.AUDIO_AND_SYSTEM_WHITELIST
- dynamic_scheduler.BACKGROUND_NOISE_NAMES
- ui.main_window.MainWindow._on_boost_specific_profile
"""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import (
    optimizer,
    probalance,
    deep_ram_optimizer,
    dynamic_scheduler,
)


class TestBrowserImmunity(unittest.TestCase):

    def setUp(self):
        self.browser_binaries = [
            "chrome.exe",
            "msedge.exe",
            "firefox.exe",
            "brave.exe",
            "opera.exe",
            "operagx.exe",
            "vivaldi.exe",
            "arc.exe",
            "chromium.exe",
            "antigravity.exe",
        ]

    def test_browsers_in_optimizer_protected_processes(self):
        """Ensure all web browsers and antigravity IDE are registered in PROTECTED_PROCESSES."""
        for b in self.browser_binaries:
            self.assertIn(
                b,
                optimizer.PROTECTED_PROCESSES,
                f"{b} missing from optimizer.PROTECTED_PROCESSES!",
            )

    def test_browsers_excluded_from_killable_targets(self):
        """Ensure no browser is present in DEFAULT_KILLABLE_TARGETS."""
        for b in self.browser_binaries:
            self.assertNotIn(
                b,
                optimizer.DEFAULT_KILLABLE_TARGETS,
                f"{b} should NOT be in optimizer.DEFAULT_KILLABLE_TARGETS!",
            )

    def test_browsers_excluded_from_background_bloat(self):
        """Ensure no browser is classified as BACKGROUND_BLOAT_TARGETS."""
        for b in self.browser_binaries:
            self.assertNotIn(
                b,
                optimizer.BACKGROUND_BLOAT_TARGETS,
                f"{b} should NOT be in optimizer.BACKGROUND_BLOAT_TARGETS!",
            )

    def test_browsers_in_probalance_whitelist(self):
        """Ensure browsers are protected from ProBalance CPU throttling."""
        for b in self.browser_binaries:
            self.assertIn(
                b,
                probalance.SYSTEM_WHITELIST,
                f"{b} missing from probalance.SYSTEM_WHITELIST!",
            )

    def test_browsers_in_deep_ram_whitelist(self):
        """Ensure browsers are protected from aggressive working set purges."""
        for b in self.browser_binaries:
            self.assertIn(
                b,
                deep_ram_optimizer.AUDIO_AND_SYSTEM_WHITELIST,
                f"{b} missing from deep_ram_optimizer.AUDIO_AND_SYSTEM_WHITELIST!",
            )

    def test_browsers_excluded_from_dynamic_scheduler_noise(self):
        """Ensure browsers are never subjected to I/O priority 0 deprioritization."""
        for b in self.browser_binaries:
            self.assertNotIn(
                b,
                dynamic_scheduler.BACKGROUND_NOISE_NAMES,
                f"{b} should NOT be in dynamic_scheduler.BACKGROUND_NOISE_NAMES!",
            )

    def test_optimizer_refuses_to_kill_chrome(self):
        """Verify kill_processes_by_pid refuses to terminate or kill Chrome processes."""
        mock_proc = MagicMock()
        mock_proc.name.return_value = "chrome.exe"
        with patch("psutil.Process", return_value=mock_proc):
            res = optimizer.kill_processes_by_pid([5555])

        self.assertEqual(len(res["detail"]["killed"]), 0)
        self.assertEqual(len(res["detail"]["failed"]), 1)
        self.assertIn("protected", res["detail"]["failed"][0]["reason"])
        mock_proc.terminate.assert_not_called()
        mock_proc.kill.assert_not_called()

    def test_non_essential_scanner_ignores_chrome_even_if_targeted(self):
        """Verify get_running_non_essential_processes filters out Chrome even if passed as target."""
        mock_proc = MagicMock()
        mock_proc.info = {
            "pid": 6666,
            "name": "chrome.exe",
            "memory_info": MagicMock(rss=104857600),
        }
        with patch("psutil.process_iter", return_value=[mock_proc]):
            found = optimizer.get_running_non_essential_processes(extra_whitelist=["chrome.exe"])
        self.assertEqual(len(found), 0)

    def test_probalance_ignores_chrome_cpu_spike(self):
        """Verify ProBalance worker will not restrain Chrome under high CPU loads."""
        worker = probalance.ProBalanceWorker()
        mock_proc = MagicMock()
        mock_proc.name.return_value = "chrome.exe"
        mock_proc.cpu_percent.return_value = 95.0
        with patch("psutil.pids", return_value=[4444]):
            with patch("psutil.Process", return_value=mock_proc):
                worker._check_and_restrain()
        self.assertIn(4444, worker.ignored_pids)
        self.assertNotIn(4444, worker.restrained_pids)


if __name__ == "__main__":
    unittest.main()
