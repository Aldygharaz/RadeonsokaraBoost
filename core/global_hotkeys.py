"""
core/global_hotkeys.py
Windows Global Keyboard Hook & Hotkey Engine.
Enables Zero Alt-Tab control during gameplay:
- Ctrl + Shift + F11: Toggle Floating In-Game Mini HUD
- Ctrl + Shift + F12: Instant Super Boost & Latency Lock
- Ctrl + Shift + F10: Instant Standby RAM Purge
"""

import ctypes
from ctypes import wintypes
import platform
from PyQt6.QtCore import QThread, pyqtSignal

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    user32 = ctypes.windll.user32
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t
else:
    user32 = None

HOTKEY_ID_HUD = 1001
HOTKEY_ID_BOOST = 1002
HOTKEY_ID_PURGE = 1003
HOTKEY_ID_BENCHMARK = 1004
HOTKEY_ID_DEBUG_PILL = 1005
HOTKEY_ID_DEBUG_PILL_F11 = 1006

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

VK_F9 = 0x78
VK_F10 = 0x79
VK_F11 = 0x7A
VK_F12 = 0x7B
VK_O = 0x4F


def _register_hotkey_safe(hWnd, id_val, fsModifiers, vk, name: str) -> bool:
    """Registers hotkey and logs to flight_recorder on failure."""
    if not user32:
        return False
    res = user32.RegisterHotKey(hWnd, id_val, fsModifiers, vk)
    if not res:
        err = ctypes.get_last_error() or ctypes.windll.kernel32.GetLastError()
        try:
            from core import flight_recorder
            flight_recorder.record_event(
                subsystem="HOTKEYS",
                event_type="REGISTER_FAILED",
                message=f"Failed to register hotkey '{name}' (ID {id_val}): Win32 Error {err}",
                level="WARN",
                data={"id": id_val, "name": name, "error_code": err}
            )
        except Exception:
            pass
    return bool(res)


class GlobalHotkeyWorker(QThread):
    toggle_hud_requested = pyqtSignal()
    quick_boost_requested = pyqtSignal()
    quick_purge_requested = pyqtSignal()
    benchmark_card_requested = pyqtSignal()
    toggle_debug_pill_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True

    def run(self):
        if not IS_WINDOWS or not user32:
            return

        # Register hotkeys with mandatory modifiers to prevent trapping game / browser keys
        _register_hotkey_safe(None, HOTKEY_ID_HUD, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_F11, "Ctrl+Shift+F11 (HUD)")
        _register_hotkey_safe(None, HOTKEY_ID_BOOST, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_F12, "Ctrl+Shift+F12 (Super Boost)")
        _register_hotkey_safe(None, HOTKEY_ID_PURGE, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_F10, "Ctrl+Shift+F10 (RAM Purge)")
        _register_hotkey_safe(None, HOTKEY_ID_BENCHMARK, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_F9, "Ctrl+Shift+F9 (Benchmark)")
        _register_hotkey_safe(None, HOTKEY_ID_DEBUG_PILL, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, VK_O, "Ctrl+Shift+O (Debug Pill)")
        _register_hotkey_safe(None, HOTKEY_ID_DEBUG_PILL_F11, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_F11, "Ctrl+Alt+F11 (Debug Pill)")

        msg = wintypes.MSG()
        WM_HOTKEY = 0x0312

        while self._running:
            # Non-blocking or 100ms timeout message check
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):  # PM_REMOVE = 1
                if msg.message == WM_HOTKEY:
                    if msg.wParam == HOTKEY_ID_HUD:
                        self.toggle_hud_requested.emit()
                    elif msg.wParam == HOTKEY_ID_BOOST:
                        self.quick_boost_requested.emit()
                    elif msg.wParam == HOTKEY_ID_PURGE:
                        self.quick_purge_requested.emit()
                    elif msg.wParam == HOTKEY_ID_BENCHMARK:
                        self.benchmark_card_requested.emit()
                    elif msg.wParam in (HOTKEY_ID_DEBUG_PILL, HOTKEY_ID_DEBUG_PILL_F11):
                        self.toggle_debug_pill_requested.emit()
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            self.msleep(50)

        # Unregister hotkeys on exit
        user32.UnregisterHotKey(None, HOTKEY_ID_HUD)
        user32.UnregisterHotKey(None, HOTKEY_ID_BOOST)
        user32.UnregisterHotKey(None, HOTKEY_ID_PURGE)
        user32.UnregisterHotKey(None, HOTKEY_ID_BENCHMARK)
        user32.UnregisterHotKey(None, HOTKEY_ID_DEBUG_PILL)
        try:
            user32.UnregisterHotKey(None, HOTKEY_ID_DEBUG_PILL_F11)
        except Exception:
            pass

    def stop(self):
        self._running = False
        self.wait(500)
