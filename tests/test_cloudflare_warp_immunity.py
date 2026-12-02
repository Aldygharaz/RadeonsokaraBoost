"""
tests/test_cloudflare_warp_immunity.py
Unit tests verifying Cloudflare WARP process protection and immunity across optimizer, probalance, and deep RAM.
"""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core.deep_ram_optimizer import AUDIO_AND_SYSTEM_WHITELIST
from core.probalance import SYSTEM_WHITELIST, ProBalanceWorker
from core.optimizer import PROTECTED_PROCESSES, get_running_non_essential_processes, kill_processes_by_pid


class TestCloudflareWarpImmunity(unittest.TestCase):

    def setUp(self):
        self.warp_binaries = [
            'warp-svc.exe',
            'cloudflare warp.exe',
            'warp-taskbar.exe',
            'warp-diag.exe',
            'warp-cli.exe',
            'warp.exe',
        ]

    def test_warp_in_deep_ram_whitelist(self):
        for b in self.warp_binaries:
            self.assertIn(b, AUDIO_AND_SYSTEM_WHITELIST, f"{b} missing from AUDIO_AND_SYSTEM_WHITELIST")

    def test_warp_in_probalance_whitelist(self):
        for b in self.warp_binaries:
            self.assertIn(b, SYSTEM_WHITELIST, f"{b} missing from ProBalance SYSTEM_WHITELIST")

    def test_warp_in_optimizer_protected_processes(self):
        for b in self.warp_binaries:
            self.assertIn(b, PROTECTED_PROCESSES, f"{b} missing from PROTECTED_PROCESSES")

    def test_probalance_ignores_warp(self):
        worker = ProBalanceWorker()
        mock_proc = MagicMock()
        mock_proc.name.return_value = 'warp-svc.exe'
        mock_proc.cpu_percent.return_value = 85.0
        with patch('psutil.pids', return_value=[9999]):
            with patch('psutil.Process', return_value=mock_proc):
                worker._check_and_restrain()
        self.assertIn(9999, worker.ignored_pids)
        self.assertNotIn(9999, worker.restrained_pids)

    def test_optimizer_refuses_to_kill_warp(self):
        mock_proc = MagicMock()
        mock_proc.name.return_value = 'Cloudflare WARP.exe'
        with patch('psutil.Process', return_value=mock_proc):
            res = kill_processes_by_pid([8888])
        self.assertEqual(len(res['detail']['killed']), 0)
        self.assertEqual(len(res['detail']['failed']), 1)
        self.assertEqual(res['detail']['failed'][0]['reason'], 'protected process')
        mock_proc.terminate.assert_not_called()
        mock_proc.kill.assert_not_called()

    def test_non_essential_scanner_ignores_warp(self):
        mock_proc = MagicMock()
        mock_proc.info = {
            'pid': 7777,
            'name': 'warp-svc.exe',
            'memory_info': MagicMock(rss=52428800),
        }
        with patch('psutil.process_iter', return_value=[mock_proc]):
            found = get_running_non_essential_processes(extra_whitelist=['warp-svc.exe'])
        self.assertEqual(len(found), 0)


if __name__ == '__main__':
    unittest.main()