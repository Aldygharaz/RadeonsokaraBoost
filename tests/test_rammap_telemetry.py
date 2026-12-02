"""
tests/test_rammap_telemetry.py
Comprehensive unit and integration tests verifying RAMMap telemetry, standby list queries,
full flushes, process scanner, streamer_browsers immunity, privilege error handling,
and MainWindow safety confirmation dialogs (Yes/No impact notice).
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import deep_ram_optimizer, auto_islc, optimizer, advanced_kernel


class TestRamMapTelemetry(unittest.TestCase):

    def test_get_system_memory_breakdown(self):
        """Verify get_system_memory_breakdown returns all required Apple HIG metrics."""
        data = deep_ram_optimizer.get_system_memory_breakdown()
        for k in [
            'total_bytes', 'total_gb', 'used_bytes', 'used_gb', 'used_pct',
            'standby_bytes', 'standby_mb', 'modified_bytes', 'modified_mb',
            'in_use_bytes', 'in_use_gb', 'free_zero_bytes', 'commit_total_bytes',
            'commit_limit_bytes', 'pressure_level', 'standby_priorities_mb'
        ]:
            self.assertIn(k, data)

        self.assertGreater(data['total_gb'], 0.0)
        self.assertGreaterEqual(data['used_gb'], 0.0)
        self.assertIn(data['pressure_level'], ['NORMAL', 'WARNING', 'CRITICAL'])
        self.assertEqual(len(data['standby_priorities_mb']), 8)

    def test_get_system_memory_breakdown_fallbacks(self):
        """Verify get_system_memory_breakdown falls back gracefully on kernel exceptions."""
        with patch('core.deep_ram_optimizer.ntdll.NtQuerySystemInformation', side_effect=Exception('Mock NtQuery Fail')):
            data = deep_ram_optimizer.get_system_memory_breakdown()
            self.assertIsInstance(data, dict)
            self.assertEqual(data.get('standby_mb'), 0.0)

        with patch('core.deep_ram_optimizer.psapi.GetPerformanceInfo', side_effect=Exception('Mock PerfInfo Fail')):
            data = deep_ram_optimizer.get_system_memory_breakdown()
            self.assertIsInstance(data, dict)
            self.assertEqual(data.get('commit_total_bytes'), 0)

    def test_auto_islc_get_standby_list_mb(self):
        """Verify 176-byte buffer query works and returns standby list MB."""
        standby_mb = auto_islc.get_standby_list_mb()
        self.assertIsInstance(standby_mb, float)
        self.assertGreaterEqual(standby_mb, 0.0)

    @patch('core.deep_ram_optimizer.ntdll')
    def test_rammap_standby_command(self, mock_ntdll):
        """Verify Empty Standby List kernel command execution."""
        mock_ntdll.NtSetSystemInformation.return_value = 0
        res = deep_ram_optimizer.execute_rammap_command('Empty Standby List', 4)
        self.assertIsInstance(res, dict)
        self.assertIn('success', res)
        self.assertIn('message', res)

    @patch('core.deep_ram_optimizer.execute_rammap_command')
    def test_rammap_full_flush(self, mock_cmd):
        """Verify RAMMap full 4-tier flush execution without wiping OS working sets."""
        mock_cmd.side_effect = lambda name, code: {'success': True, 'message': f'{name} flushed'}
        res = deep_ram_optimizer.execute_rammap_full_flush()
        self.assertIsInstance(res, dict)
        self.assertTrue(res.get('success'))
        self.assertIn('detail', res)
        self.assertEqual(len(res['detail']), 4)
        self.assertEqual(mock_cmd.call_count, 4)

    def test_rammap_privilege_error_translation(self):
        """Verify STATUS_PRIVILEGE_NOT_HELD (0xc0000061) translates to helpful Administrator message."""
        with patch('core.deep_ram_optimizer.ntdll') as mock_ntdll:
            mock_ntdll.NtSetSystemInformation.return_value = 0xC0000061
            res = deep_ram_optimizer.execute_rammap_command('Empty Working Sets', 2)
            self.assertFalse(res.get('success'))
            self.assertIn('Memerlukan hak Administrator', res.get('message', ''))

    def test_streamer_browsers_defined_and_compact_works(self):
        """Verify streamer_browsers global is defined and compact_all_background_processes_ram runs with zero NameError."""
        self.assertTrue(hasattr(deep_ram_optimizer, 'streamer_browsers'))
        self.assertIsInstance(deep_ram_optimizer.streamer_browsers, (set, list, tuple))
        self.assertIn('chrome.exe', deep_ram_optimizer.streamer_browsers)

        # Run compaction with mock process list
        with patch('psutil.process_iter') as mock_iter:
            mock_proc = MagicMock()
            mock_proc.info = {'pid': 8888, 'name': 'OneDrive.exe'}
            mock_iter.return_value = [mock_proc]

            res = deep_ram_optimizer.compact_all_background_processes_ram(active_game_process='test_game.exe')
            self.assertIsInstance(res, dict)
            self.assertTrue(res.get('success'))
            self.assertIn('trimmed_processes', res)

    def test_whitelist_protection(self):
        """Verify audio, browsers, and Cloudflare WARP VPN are in whitelist."""
        wl = deep_ram_optimizer.AUDIO_AND_SYSTEM_WHITELIST
        self.assertIn('audiodg.exe', wl)
        self.assertIn('voicemeeter.exe', wl)
        self.assertIn('warp-svc.exe', wl)
        self.assertIn('cloudflare warp.exe', wl)
        self.assertIn('obs64.exe', wl)
        self.assertIn('chrome.exe', wl)
        self.assertIn('msedge.exe', wl)
        self.assertIn('antigravity.exe', wl)

    def test_guarded_trim_process_working_set_by_pid(self):
        """Verify guarded trim refuses to trim protected audio, browser, or streaming processes."""
        with patch('psutil.Process') as mock_proc_cls:
            mock_p = MagicMock()
            mock_proc_cls.return_value = mock_p

            for protected_name in ['chrome.exe', 'audiodg.exe', 'antigravity.exe', 'obsbot.exe', 'warp-svc.exe']:
                mock_p.name.return_value = protected_name
                res = advanced_kernel.trim_process_working_set_by_pid(9999)
                self.assertFalse(res, f"trim_process_working_set_by_pid should have rejected {protected_name}")

    def test_auto_islc_worker_lifecycle(self):
        """Verify AutoISLCWorker initializes, respects cooldown, and stops cleanly."""
        worker = auto_islc.AutoISLCWorker(threshold_mb=2048)
        self.assertTrue(worker._running)
        self.assertEqual(worker.threshold_mb, 2048)
        worker.stop()
        self.assertFalse(worker._running)

    def test_rammap_safety_confirmation_dialog_in_mainwindow(self):
        """Verify MainWindow prompts Yes/No safety dialog for risky RAMMap actions (Codes 2, 3, Ultimate)."""
        from PyQt6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        from ui.main_window import MainWindow

        # Create window offscreen without full background startup
        with patch.object(MainWindow, '_start_threads'), \
             patch.object(MainWindow, '_setup_tray_icon'):
            win = MainWindow()
            win._skip_rammap_confirm = False
            win._log = MagicMock()
            win.toast = MagicMock()

            # 1. Safe action (Code 4: Empty Standby List) should execute immediately without modal prompt
            with patch('core.optimizer.apply_rammap_command') as mock_apply:
                mock_apply.return_value = {'success': True, 'message': 'Standby flushed'}
                win._on_rammap_action('Empty Standby List', 4)
                mock_apply.assert_called_once_with('Empty Standby List', 4)

            # 2. Risky action (Code 2: Empty Working Sets) with user clicking NO should abort
            with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.No):
                with patch('core.optimizer.apply_rammap_command') as mock_apply:
                    win._on_rammap_action('Empty Working Sets', 2)
                    mock_apply.assert_not_called()

            # 3. Risky action (Code 2: Empty Working Sets) with user clicking YES should proceed
            with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Yes):
                with patch('core.optimizer.apply_rammap_command') as mock_apply:
                    mock_apply.return_value = {'success': True, 'message': 'Working Sets flushed'}
                    win._on_rammap_action('Empty Working Sets', 2)
                    mock_apply.assert_called_once_with('Empty Working Sets', 2)

            # 4. RAMMap Ultimate Flush with user clicking NO should abort
            with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.No):
                with patch('core.optimizer.apply_rammap_full_flush') as mock_flush:
                    win._on_rammap_ultimate()
                    mock_flush.assert_not_called()

            # 5. RAMMap Ultimate Flush with user clicking YES should proceed
            with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Yes):
                with patch('core.optimizer.apply_rammap_full_flush') as mock_flush:
                    mock_flush.return_value = {'success': True, 'message': 'Ultimate Flush done', 'detail': []}
                    win._on_rammap_ultimate()
                    mock_flush.assert_called_once()

    def test_rammap_full_flush_failure_reporting(self):
        """Verify execute_rammap_full_flush returns success: False when subcommands fail due to privileges."""
        with patch('core.deep_ram_optimizer._orig_execute_full_flush') as mock_orig:
            mock_orig.return_value = {
                'success': True,
                'message': 'RAMMAP Ultimate Flush Selesai.',
                'detail': [
                    'Gagal mengeksekusi Empty Working Sets (Memerlukan hak Administrator / Run as Administrator).',
                    'Gagal mengeksekusi Empty Modified Page List (Memerlukan hak Administrator / Run as Administrator).',
                    'Gagal mengeksekusi Empty Standby List (Memerlukan hak Administrator / Run as Administrator).',
                    'Gagal mengeksekusi Empty Low Priority Standby List (Memerlukan hak Administrator / Run as Administrator).'
                ]
            }
            res = deep_ram_optimizer.execute_rammap_full_flush()
            self.assertFalse(res['success'], "Full flush should report failure when all subcommands fail")
            self.assertIn("Administrator", res['message'])

    def test_purge_all_system_memory_lists_failure_reporting(self):
        """Verify purge_all_system_memory_lists returns success: False when detail is empty on Windows."""
        with patch('core.deep_ram_optimizer._orig_purge_all_sys') as mock_orig:
            mock_orig.return_value = {
                'success': True,
                'message': 'Standby RAM Cache berhasil dibersihkan (<1ms, 0 Disk Stall).',
                'detail': ''
            }
            res = deep_ram_optimizer.purge_all_system_memory_lists()
            self.assertFalse(res['success'], "Purge standby should report failure when no lists were cleared")
            self.assertIn("Administrator", res['message'])

    def test_rammap_safety_dialog_exception_and_bad_cmd_resilience(self):
        """Verify RAMMap safety confirmation survives invalid cmd_id and exec exceptions cleanly."""
        from PyQt6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        from ui.main_window import MainWindow

        with patch.object(MainWindow, '_start_threads'), \
             patch.object(MainWindow, '_setup_tray_icon'):
            win = MainWindow()
            win._skip_rammap_confirm = False
            win._log = MagicMock()
            win.toast = MagicMock()

            # Non-integer cmd_id should not crash
            with patch('core.optimizer.apply_rammap_command') as mock_apply:
                mock_apply.return_value = {'success': True, 'message': 'Ok'}
                win._on_rammap_action('Unknown Action', 'invalid_id')
                mock_apply.assert_called_once_with('Unknown Action', 'invalid_id')

            # exec() raising exception should safely abort (treated as No)
            with patch.object(QMessageBox, 'exec', side_effect=RuntimeError("GUI error")):
                with patch('core.optimizer.apply_rammap_command') as mock_apply:
                    win._on_rammap_action('Empty Working Sets', 2)
                    mock_apply.assert_not_called()

            # Ultimate flush with exec() exception should also abort cleanly
            with patch.object(QMessageBox, 'exec', side_effect=RuntimeError("GUI error")):
                with patch('core.optimizer.apply_rammap_full_flush') as mock_flush:
                    win._on_rammap_ultimate()
                    mock_flush.assert_not_called()


if __name__ == '__main__':
    unittest.main()