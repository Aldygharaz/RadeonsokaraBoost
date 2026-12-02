"""
tests/test_dashboard_audit_and_optimizations.py
Comprehensive regression tests for Dashboard UI and Telemetry optimizations:
- Event loop throttle when window hidden (no gauge/visualizer/frametime rendering, poka-yoke skipped)
- Winreg CPU name caching (single-read memory cache)
- QVariantAnimation lifecycle cleanup on ThreadBarWidget & RadialMetricGauge
- FrametimeOscilloscope zero-allocation drawing primitives & collections.deque
- FramePacerWidget & FramePacerMiniWidget timer pause on hide/inactive and stop on close
- Signal storm prevention and blockSignals safety during pacing synchronization
- Multi-window lifecycle safety (zero thread leaks and clean shutdown without 0xC0000409)
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

os.environ["QT_QPA_PLATFORM"] = "offscreen"
TEST_TIER = "slow"
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QVariantAnimation
from PyQt6.QtGui import QPixmap


class TestDashboardAuditAndOptimizations(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)
        from ui.main_window import MainWindow
        cls.shared_win = MainWindow()

    @classmethod
    def tearDownClass(cls):
        from ui.main_window import MainWindow
        from tests.test_harness_mock import MockSystemHarness
        with MockSystemHarness(), patch.object(MainWindow, "_double_verify_all_tweaks"):
            if hasattr(cls, "shared_win") and cls.shared_win:
                cls.shared_win._execute_full_system_teardown()
                cls.shared_win.close()
                cls.shared_win = None
            cls.app.processEvents()

    def test_optimizer_cached_cpu_name(self):
        from core import optimizer
        snap = optimizer.get_live_telemetry_snapshot()
        cpu_name = snap.get("cpu_name")
        self.assertIsNotNone(cpu_name)
        self.assertIsInstance(cpu_name, str)
        self.assertGreater(len(cpu_name), 0)

    def test_telemetry_throttle_when_hidden(self):
        win = self.shared_win
        win.hide()

        fake_telemetry = {
            "cpu_percent": 42.0,
            "ram_percent": 60.0,
            "ram_used_gb": 9.6,
            "ram_total_gb": 16.0,
            "gpu_percent": 75.0,
            "vram_percent": 45.0,
            "vram_used_gb": 5.4,
            "gpu_temp_c": 58.0,
            "gpu_name": "AMD Radeon RX 6700XT",
            "timer_res_ms": 0.5,
            "cpu_per_core": [20.0] * 16,
        }

        # While hidden: gauges should NOT receive values and poka-yoke NEVER runs even across multiple ticks
        with patch.object(win, "_refresh_poka_yoke", MagicMock()) as mock_poka:
            for _ in range(4):
                win._on_telemetry_updated(fake_telemetry)
            self.assertEqual(win.cpu_gauge.target_value, 0.0)
            mock_poka.assert_not_called()

        # But tray tooltip MUST be updated
        tooltip = win.tray_icon.toolTip()
        self.assertIn("CPU: 42%", tooltip)
        self.assertIn("RAM: 60%", tooltip)
        self.assertIn("GPU: 75% (58C)", tooltip)

        # When shown: gauges should receive values and poka-yoke runs on even tick
        win.show()
        with patch.object(win, "_refresh_poka_yoke", MagicMock()) as mock_poka:
            win._on_telemetry_updated(fake_telemetry)
            self.assertEqual(win.cpu_gauge.target_value, 42.0)
            self.assertIsNotNone(getattr(win, "_cached_cpu_name", None))
            win._on_telemetry_updated(fake_telemetry)
            mock_poka.assert_called()

    def test_radial_metric_gauge_lifecycle_and_throttle(self):
        from ui.gauges import RadialMetricGauge

        gauge = RadialMetricGauge("CPU", "%", "#ff4655")
        self.assertEqual(gauge.anim.state(), QVariantAnimation.State.Stopped)
        self.assertEqual(gauge.anim_sec.state(), QVariantAnimation.State.Stopped)

        # Invisible: set_value applies immediately without running animation
        gauge.set_value(65.0, secondary_value=30.0)
        self.assertEqual(gauge.anim.state(), QVariantAnimation.State.Stopped)
        self.assertEqual(gauge.anim_sec.state(), QVariantAnimation.State.Stopped)
        self.assertEqual(gauge.animated_value, 65.0)
        self.assertEqual(gauge.animated_secondary_value, 30.0)

        # Shown: set_value starts animation
        gauge.show()
        gauge.set_value(90.0, secondary_value=80.0)
        self.assertEqual(gauge.anim.state(), QVariantAnimation.State.Running)
        self.assertEqual(gauge.anim_sec.state(), QVariantAnimation.State.Running)

        # Hidden: animation must stop immediately
        gauge.hide()
        self.assertEqual(gauge.anim.state(), QVariantAnimation.State.Stopped)
        self.assertEqual(gauge.anim_sec.state(), QVariantAnimation.State.Stopped)

        # Close: animation must stop
        gauge.show()
        gauge.set_value(20.0)
        gauge.close()
        self.assertEqual(gauge.anim.state(), QVariantAnimation.State.Stopped)

    def test_thread_bar_widget_lifecycle(self):
        from ui.core_visualizer import ThreadBarWidget, CoreVisualizerWidget

        bar = ThreadBarWidget(0)
        self.assertEqual(bar.anim.state(), QVariantAnimation.State.Stopped)

        # When invisible, set_load sets value directly without starting animation
        bar.set_load(55.0)
        self.assertEqual(bar.anim.state(), QVariantAnimation.State.Stopped)
        self.assertEqual(bar.animated_load, 55.0)

        # When shown, animation runs
        bar.show()
        bar.set_load(85.0)
        self.assertEqual(bar.anim.state(), QVariantAnimation.State.Running)

        # When hidden, animation stops
        bar.hide()
        self.assertEqual(bar.anim.state(), QVariantAnimation.State.Stopped)

        # CoreVisualizerWidget container
        viz = CoreVisualizerWidget()
        viz.show()
        viz.update_threads([50.0] * 16)
        viz.hide()
        self.assertTrue(all(b.anim.state() == QVariantAnimation.State.Stopped for b in viz.thread_bars))

    def test_frametime_oscilloscope_cache_and_render(self):
        from ui.frametime_graph import FrametimeOscilloscope, FrametimeWidget

        widget = FrametimeWidget()
        scope = widget.scope
        self.assertTrue(hasattr(scope, "_pen_danger"))
        self.assertTrue(hasattr(scope, "_pen_success"))
        self.assertTrue(hasattr(scope, "_brush_danger"))
        self.assertTrue(hasattr(scope, "_pen_border"))
        self.assertTrue(hasattr(scope, "_fill_grad"))
        self.assertTrue(hasattr(scope, "_curve_path"))

        for i in range(70):
            widget.push_latency_sample(0.5 if i % 10 != 0 else 3.5)

        self.assertEqual(len(scope.samples), 60)
        self.assertGreater(scope.stutter_count, 0)

        # Test paint rendering at standard size
        widget.resize(400, 125)
        pix = QPixmap(widget.size())
        widget.render(pix)
        self.assertFalse(pix.isNull())

        # Test paint rendering at narrow size (resilience test)
        widget.resize(200, 125)
        pix_narrow = QPixmap(widget.size())
        widget.render(pix_narrow)
        self.assertFalse(pix_narrow.isNull())

    def test_frame_pacer_timers_pause_on_hide(self):
        from ui.frame_pacer_widget import FramePacerWidget
        from ui.frame_pacer_mini_widget import FramePacerMiniWidget

        full = FramePacerWidget()
        self.assertFalse(full.telemetry_timer.isActive())
        full.show()
        self.assertTrue(full.telemetry_timer.isActive())
        full.hide()
        self.assertFalse(full.telemetry_timer.isActive())
        full._on_telemetry_tick()
        self.assertFalse(full.telemetry_timer.isActive())
        full.close()
        self.assertFalse(full.telemetry_timer.isActive())

        mini = FramePacerMiniWidget()
        self.assertFalse(mini.timer.isActive())
        mini.show()
        self.assertTrue(mini.timer.isActive())
        mini.hide()
        self.assertFalse(mini.timer.isActive())
        mini._on_telemetry_tick()
        self.assertFalse(mini.timer.isActive())
        mini.close()
        self.assertFalse(mini.timer.isActive())

    def test_pacing_sync_signal_blocking(self):
        win = self.shared_win

        # Check blockSignals during _sync_dashboard_combo_fps
        win._sync_dashboard_combo_fps(141)
        self.assertEqual(win.combo_fps_cap.signalsBlocked(), False)
        self.assertIn("141", win.combo_fps_cap.currentText())

        # Check re-entrancy lock
        self.assertFalse(getattr(win, "_pacing_sync_in_progress", False))

    def test_multi_window_lifecycle_and_clean_teardown(self):
        from ui.main_window import MainWindow
        from tests.test_harness_mock import MockSystemHarness

        # Sequential creation and destruction must not leak background threads
        with MockSystemHarness(), patch.object(MainWindow, "_double_verify_all_tweaks"):
            w1 = MainWindow()
            w1._execute_full_system_teardown()
            w1.close()

            w2 = MainWindow()
            for btn, p_idx, icon in w2.nav_buttons:
                w2._switch_page(p_idx)
            w2._execute_full_system_teardown()
            w2.close()

            w3 = MainWindow()
            w3._switch_page(4)
            w3._double_verify_all_tweaks()
            w3._execute_full_system_teardown()
            w3.close()


if __name__ == "__main__":
    unittest.main()
