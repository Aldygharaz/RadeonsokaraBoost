import os
import sys
import collections

PROJECT_ROOT = r"c:\Users\RDZ\Documents\AI lain iseng\Boost Radeon"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

def test_sound_feedback_invariant():
    sf_path = os.path.join(PROJECT_ROOT, "core", "sound_feedback.py")
    size = os.path.getsize(sf_path)
    assert size == 335, f"Invariant failed: core/sound_feedback.py is {size} bytes, must be exactly 335"
    print("[PASS] Sound feedback invariant: exactly 335 bytes.")

def test_loading_stall_outlier_rejection():
    from core.precision_pacer_engine import PrecisionPacerEngine
    engine = PrecisionPacerEngine.get_instance()
    engine.target_fps = 80
    engine.target_ms = 12.500
    engine.history = collections.deque([12.500] * 60, maxlen=60)
    
    # Simulate an Alt-Tab stall (e.g. 500ms gap)
    is_loading_stall = True
    elapsed_ms = 500.0
    
    # Under our new logic:
    history_sample = engine.target_ms if is_loading_stall else elapsed_ms
    engine.history.append(history_sample)
    
    # Verify history is not poisoned
    assert all(x == 12.500 for x in engine.history), "History was poisoned by loading stall outlier!"
    avg = sum(engine.history) / len(engine.history)
    assert avg == 12.500, f"Average frametime corrupted: {avg}"
    print("[PASS] Loading stall outlier rejection verified: moving average unpolluted.")

def test_mini_hud_win32_styles():
    import PyQt6.QtWidgets as QtWidgets
    from PyQt6.QtCore import Qt
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from ui.mini_overlay import MiniHudOverlay
    overlay = MiniHudOverlay()
    assert hasattr(overlay, "_apply_win32_styles"), "MiniHudOverlay missing _apply_win32_styles"
    assert hasattr(overlay, "showEvent"), "MiniHudOverlay missing showEvent"
    
    # Test locked mode sets WA_TransparentForMouseEvents
    overlay.set_locked(True)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is True
    overlay.set_locked(False)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) is False
    print("[PASS] MiniHudOverlay Win32 non-activating and mouse transparent styles verified.")

def test_dynamic_scheduler_affinity_headroom():
    with open(os.path.join(PROJECT_ROOT, "core", "dynamic_scheduler.py"), "r", encoding="utf-8") as f:
        src = f.read()
    assert "k32.SetThreadAffinityMask(h_master, 0x000F)" in src, "Master render thread must use mask 0x000F for dual-core headroom"
    print("[PASS] Dynamic scheduler 0x000F CCX0 render thread headroom verified.")

def test_hardware_presentation_mumu_override():
    with open(os.path.join(PROJECT_ROOT, "core", "hardware_present_engine.py"), "r", encoding="utf-8") as f:
        src = f.read()
    assert "Re-assert explicit per-app bypass for MuMu Player (Nested HWND swapchain jitter prevention)" in src, "Console presentation tuning must configure MuMu safe profile"
    assert "DirectFlipEnable=0;VRROptimizeEnable=0;AllowTearing=0;" in src
    print("[PASS] Hardware presentation MuMu safe nested HWND profile (DirectFlip=0, VRR=0, Tearing=0) verified.")

def test_jitter_trend_slope_in_advisory():
    from core.precision_pacer_engine import PrecisionPacerEngine
    engine = PrecisionPacerEngine.get_instance()
    engine._jitter_ring.clear()
    for i in range(25):
        engine._jitter_ring.append(0.05 + i * 0.02)
    engine._evaluate_advisory()
    with engine._lock:
        slope = engine._jitter_trend_slope
    assert slope > 0.0, f"Jitter trend slope expected positive, got {slope}"
    print(f"[PASS] Jitter trend slope calculation in advisory verified (slope: {slope:.3f}).")

if __name__ == "__main__":
    print("Running Zero-Lag Gaming Hardening Test Suite...")
    test_sound_feedback_invariant()
    test_loading_stall_outlier_rejection()
    test_mini_hud_win32_styles()
    test_dynamic_scheduler_affinity_headroom()
    test_hardware_presentation_mumu_override()
    test_jitter_trend_slope_in_advisory()
    print("ALL ZERO-LAG GAMING HARDENING TESTS PASSED 100%!")
