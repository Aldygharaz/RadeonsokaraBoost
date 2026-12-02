"""
tests/test_full_app_audit_fixes.py
Unit tests for full app audit fixes.
"""
import os
import sys
import time
import unittest

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

from core import advanced_kernel


class TestFullAppAuditFixes(unittest.TestCase):

    def test_gpu_device_instance_id_format(self):
        fn = getattr(advanced_kernel, "get_gpu_device_instance_id", None) or getattr(advanced_kernel, "_get_gpu_pci_instance_id", None)
        inst = fn() if fn else None
        if inst is not None:
            self.assertIsInstance(inst, str)
            if inst:
                self.assertTrue(inst.upper().startswith("PCI\\"), f"Expected PCI instance ID, got {inst}")

    def test_gpu_irq_pinning_query_speed(self):
        t0 = time.perf_counter()
        res = advanced_kernel.query_gpu_irq_pinning_status()
        duration_ms = (time.perf_counter() - t0) * 1000.0
        self.assertLess(duration_ms, 50.0, f"Query took too long: {duration_ms:.2f}ms")
        self.assertIsInstance(res, bool)

    def test_game_watcher_worker_grace_period_initialization(self):
        from ui.main_window import GameWatcherWorker
        worker = GameWatcherWorker("deltaforce.exe", pid=0)
        self.assertEqual(worker.proc_name, "deltaforce.exe")
        self.assertEqual(worker.pid, 0)
        self.assertEqual(worker.grace_period_s, 30.0)
        self.assertFalse(worker._has_ever_been_alive)

    def test_sound_feedback_strict_invariant(self):
        path = os.path.join(root_dir, "core", "sound_feedback.py")
        self.assertTrue(os.path.exists(path))
        self.assertEqual(os.path.getsize(path), 335)


if __name__ == "__main__":
    unittest.main()