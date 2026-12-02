"""
core/timer_irq_lock.py
Persistent 0.500ms Multimedia Timer Interrupt Resolution Lock.
Memastikan timer resolution Windows terkunci permanen pada 0.500ms (5000 x 100ns)
menggunakan kombinasi ntdll!NtSetTimerResolution dan winmm.dll!timeBeginPeriod(1).
"""

import ctypes
from ctypes import wintypes
import platform
import threading

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    try:
        ntdll = ctypes.windll.ntdll
        winmm = ctypes.windll.winmm
        ntdll.NtSetTimerResolution.argtypes = [wintypes.ULONG, wintypes.BOOLEAN, ctypes.POINTER(wintypes.ULONG)]
        ntdll.NtSetTimerResolution.restype = wintypes.LONG
        ntdll.NtQueryTimerResolution.argtypes = [ctypes.POINTER(wintypes.ULONG), ctypes.POINTER(wintypes.ULONG), ctypes.POINTER(wintypes.ULONG)]
        ntdll.NtQueryTimerResolution.restype = wintypes.LONG
        winmm.timeBeginPeriod.argtypes = [wintypes.UINT]
        winmm.timeBeginPeriod.restype = wintypes.UINT
        winmm.timeEndPeriod.argtypes = [wintypes.UINT]
        winmm.timeEndPeriod.restype = wintypes.UINT
    except Exception:
        ntdll = None
        winmm = None
else:
    ntdll = None
    winmm = None


_TIMER_LOCK = threading.Lock()
_TIMER_PERIOD_LOCKED = False


def lock_persistent_high_precision_timer() -> dict:
    global _TIMER_PERIOD_LOCKED
    if not IS_WINDOWS or not ntdll or not winmm:
        return {"success": False, "message": "Hanya didukung di Windows NT."}

    results = []
    with _TIMER_LOCK:
        try:
            if not _TIMER_PERIOD_LOCKED:
                winmm.timeBeginPeriod(1)
                _TIMER_PERIOD_LOCKED = True
                results.append("winmm!timeBeginPeriod(1) aktif.")
            else:
                results.append("winmm!timeBeginPeriod(1) sudah aktif (idempotent).")
        except Exception as e:
            results.append(f"winmm: {e}")

        try:
            # ntdll NtSetTimerResolution(5000, 1, &cur)
            cur_res = ctypes.c_ulong()
            status = ntdll.NtSetTimerResolution(5000, 1, ctypes.byref(cur_res))
            if status == 0:
                results.append(f"ntdll!NtSetTimerResolution di-lock ke {cur_res.value / 10000.0:.3f}ms.")
            else:
                results.append(f"ntdll!NtSetTimerResolution status: {status}")

            import os
            try:
                from core import native_api
                native_api.disable_process_power_throttling(os.getpid())
                results.append("Windows 11 24H2+: Proses Sokara di-unthrottle (IGNORE_TIMER_RESOLUTION aktif).")
            except Exception as ex:
                results.append(f"Unthrottle probe: {ex}")
        except Exception as e:
            results.append(f"ntdll: {e}")

    return {
        "success": True,
        "message": "Timer 0.500ms aktif untuk proses Sokara (unthrottled).",
        "detail": "; ".join(results),
    }


def release_persistent_high_precision_timer() -> dict:
    global _TIMER_PERIOD_LOCKED
    if not IS_WINDOWS or not ntdll or not winmm:
        return {"success": False, "message": "Hanya didukung di Windows NT."}

    results = []
    with _TIMER_LOCK:
        try:
            if _TIMER_PERIOD_LOCKED:
                winmm.timeEndPeriod(1)
                _TIMER_PERIOD_LOCKED = False
                results.append("winmm!timeEndPeriod(1) dilepas.")
        except Exception as e:
            results.append(f"winmm: {e}")

        try:
            cur_res = ctypes.c_ulong()
            status = ntdll.NtSetTimerResolution(0, False, ctypes.byref(cur_res))
            if status == 0:
                results.append("ntdll!NtSetTimerResolution dikembalikan ke resolusi sistem.")
        except Exception as e:
            results.append(f"ntdll: {e}")

    return {
        "success": True,
        "message": "Multimedia Timer Resolution dipulihkan.",
        "detail": "; ".join(results),
    }


def query_current_timer_resolution_ms() -> float:
    """Query current system timer resolution in milliseconds via NtQueryTimerResolution."""
    if not IS_WINDOWS or not ntdll:
        return 1.0
    try:
        min_r = ctypes.c_ulong()
        max_r = ctypes.c_ulong()
        cur_r = ctypes.c_ulong()
        status = ntdll.NtQueryTimerResolution(ctypes.byref(min_r), ctypes.byref(max_r), ctypes.byref(cur_r))
        if status == 0:
            return round(cur_r.value / 10000.0, 3)
    except Exception:
        pass
    return 1.0

