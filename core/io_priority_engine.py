"""
core/io_priority_engine.py
Game Process I/O Priority & NVMe Bandwidth Isolator via ntdll.dll!NtSetInformationProcess.
Mengunci antrean I/O SSD/NVMe proses game ke level HIGH dan memori ke level VERY_HIGH:
- ProcessIoPriority = 3 (High) vs Background = 0 (Very Low)
- ProcessPagePriority = 5 (Very High)
- Mengeliminasi texture pop-in dan asset streaming hitch pada game extraction shooter (Delta Force, Warzone).
"""

import ctypes
from ctypes import wintypes
import platform
import psutil

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    ntdll = ctypes.windll.ntdll
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    ntdll.NtSetInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong]
    ntdll.NtSetInformationProcess.restype = wintypes.LONG
    PROCESS_SET_INFORMATION = 0x0200
    ProcessIoPriority = 33
    ProcessPagePriority = 39
else:
    ntdll = None
    kernel32 = None


def set_process_high_io_and_memory_priority(pid: int) -> bool:
    """
    Set IO Priority = High (3) and Page Priority = Very High (5) for the given process PID.
    """
    if not IS_WINDOWS or not ntdll or not kernel32:
        return False

    try:
        from core import ac_policy
        if ac_policy.is_ac_pid(pid):
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    "IO_PRIORITY",
                    "AC_HANDLE_BLOCKED",
                    f"set_process_high_io_and_memory_priority untuk AC PID {pid} diblokir (Zero Handle Open).",
                    level="INFO",
                    data={"pid": pid}
                )
            except Exception:
                pass
            return False
    except Exception:
        pass

    h_proc = kernel32.OpenProcess(PROCESS_SET_INFORMATION, False, pid)
    if not h_proc:
        return False

    try:
        # 1. Set IO Priority to High (3)
        io_priority = ctypes.c_ulong(3) # High = 3, Normal = 2, Low = 1, Very Low = 0
        status_io = ntdll.NtSetInformationProcess(
            h_proc,
            ProcessIoPriority,
            ctypes.byref(io_priority),
            ctypes.sizeof(io_priority)
        )

        # 2. Set Memory Page Priority to Very High (5)
        page_priority = ctypes.c_ulong(5) # Very High = 5
        status_page = ntdll.NtSetInformationProcess(
            h_proc,
            ProcessPagePriority,
            ctypes.byref(page_priority),
            ctypes.sizeof(page_priority)
        )

        return status_io == 0 and status_page == 0
    except Exception:
        return False
    finally:
        kernel32.CloseHandle(h_proc)


# Alias untuk interoperabilitas seluruh modul
boost_process_io_priority = set_process_high_io_and_memory_priority


def boost_active_game_io_priority(game_process_name: str) -> dict:
    """
    Cari proses game yang sedang berjalan dan terapkan High I/O & Memory Priority.
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Hanya didukung di Windows."}

    if not game_process_name:
        return {"success": False, "message": "Nama proses game belum ditentukan."}

    found = 0
    g_lower = game_process_name.strip().lower()
    g_base = g_lower[:-4] if g_lower.endswith(".exe") else g_lower
    from core import ac_policy
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info["name"] or "").lower()
            p_base = pname[:-4] if pname.endswith(".exe") else pname
            if pname == g_lower or p_base == g_base or (g_base and (p_base.startswith(f"{g_base}-") or p_base.startswith(f"{g_base}_"))):
                pid = proc.info["pid"]
                if not ac_policy.allow_handle_ops(pname, pid=pid):
                    continue
                if set_process_high_io_and_memory_priority(pid):
                    found += 1
        except Exception:
            continue

    if found > 0:
        return {
            "success": True,
            "message": f"I/O Priority HIGH & Memory Page Priority 5 di-lock pada {found} proses '{game_process_name}' (Zero NVMe Stutter).",
            "detail": f"Target: {game_process_name}",
        }
    return {
        "success": False,
        "message": f"Proses '{game_process_name}' belum berjalan.",
        "detail": "Buka game atau biarkan daemon mengunci saat game dibuka.",
    }
