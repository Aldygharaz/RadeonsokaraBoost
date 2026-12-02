"""
core/anti_stutter.py
Competition-Grade Anti-Freeze, Anti-Stutter & Maximum Frametime Stability Engine for:
- AMD Ryzen 7 3700X (Thread-Level CCX0 Pinning, Inter-CCX Cache Thrashing Elimination)
- AMD Radeon RX 6700XT (TDR Delay Protection, MaxFrameLatency = 1, VRAM Paging Shield)
- Intelligent Standby List Cleaner (ISLC Real-Time Micro-Purge Algorithm)
- Background Telemetry & Diagnostic Service Pauser (DiagTrack, WSearch, SysMain)
- Windows Power Throttling (EcoQoS) Disabler
"""

import subprocess
import platform
import os
import threading
import ctypes
from ctypes import wintypes
import psutil
from core import native_api

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import winreg
    kernel32 = ctypes.windll.kernel32
    advapi32 = ctypes.windll.advapi32
    try:
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        kernel32.Thread32First.restype = wintypes.BOOL
        kernel32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        kernel32.Thread32Next.restype = wintypes.BOOL
        kernel32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenThread.restype = wintypes.HANDLE
        kernel32.SetThreadAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
        kernel32.SetThreadAffinityMask.restype = ctypes.c_size_t
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
    except Exception:
        pass
else:
    winreg = None
    kernel32 = None
    advapi32 = None

# Services to pause during gameplay (wuauserv strictly excluded to protect Windows Update integrity)
BACKGROUND_GAME_SERVICES = ["DiagTrack", "WSearch", "SysMain"]


# ---------------------------------------------------------------------------
# 1. HARD THREAD-LEVEL CCX0 AFFINITY ENFORCER
# ---------------------------------------------------------------------------
def enforce_all_threads_affinity(pid: int, affinity_mask: int = 0) -> dict:
    """
    Kunci seluruh thread individu di dalam proses game ke CPU affinity mask (Bounded ke CPU host).
    Mencegah worker thread DirectX / audio / physics buatan game engine
    melompat tidak beraturan dan terkena penalti thread migration.
    """
    if not IS_WINDOWS or not kernel32:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    try:
        from core import native_api
        native_api.elevate_gaming_privileges()
    except Exception:
        pass

    # Universal Anti-Cheat Failsafe Guard:
    # DILARANG membuka handle thread (OpenThread) pada proses yang dilindungi anti-cheat
    # (Roblox Byfron/Hyperion, Tencent ACE, EA Anti-Cheat, Riot Vanguard, Easy Anti-Cheat, dll.)
    # Membuka thread handle pada Byfron/ACE memicu deteksi injeksi dan crash ke desktop (CTD).
    try:
        from core import ac_policy
        from core.dynamic_scheduler import STRICT_ANTICHEAT_PATTERN
        if ac_policy.is_ac_pid(pid):
            return {
                "success": True,
                "message": f"Thread affinity bypass untuk AC PID {pid} (Zero Handle Open)",
                "locked_threads": 0,
                "bypassed": True,
            }
        p_obj = psutil.Process(pid)
        p_name = (p_obj.name() or "").lower()
        if ac_policy.is_anti_cheat_protected(p_name) or STRICT_ANTICHEAT_PATTERN.search(p_name):
            ac_policy.mark_ac_pid(pid, p_name)
            return {
                "success": True,
                "message": f"Thread affinity bypass untuk game anti-cheat '{p_name}' (Safe Anti-Cheat)",
                "locked_threads": 0,
                "bypassed": True,
            }
    except psutil.AccessDenied:
        try:
            from core.affinity_arbiter import mark_pid_protected
            mark_pid_protected(pid, "anti_stutter.enforce_all_threads_affinity")
        except Exception:
            pass
        return {
            "success": True,
            "message": f"Thread affinity bypass untuk protected game PID {pid} (AccessDenied)",
            "locked_threads": 0,
            "bypassed": True,
        }
    except Exception:
        return {
            "success": False,
            "message": f"Gagal memverifikasi keamanan proses PID {pid} sebelum OpenThread.",
            "locked_threads": 0,
            "bypassed": True,
        }

    cpu_cnt = psutil.cpu_count(logical=True) or 16
    safe_cores_cnt = max(4, cpu_cnt - 2) if cpu_cnt >= 8 else cpu_cnt
    safe_max_mask = (1 << safe_cores_cnt) - 1
    system_max_mask = (1 << cpu_cnt) - 1

    if not affinity_mask or affinity_mask <= 0:
        affinity_mask = safe_max_mask
    else:
        affinity_mask = affinity_mask & system_max_mask
        # Mask out sanctuary cores (Cores 14 & 15 pada 16T) jika ada opsi lain
        if cpu_cnt >= 8:
            sanctuary_bits = (1 << (cpu_cnt - 1)) | (1 << (cpu_cnt - 2))
            clean_mask = affinity_mask & (~sanctuary_bits)
            if clean_mask > 0:
                affinity_mask = clean_mask
        if affinity_mask == 0:
            affinity_mask = safe_max_mask

    THREAD_SET_INFORMATION = 0x0020
    THREAD_QUERY_INFORMATION = 0x0040
    TH32CS_SNAPTHREAD = 0x00000004
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    class THREADENTRY32(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ThreadID", wintypes.DWORD),
            ("th32OwnerProcessID", wintypes.DWORD),
            ("tpBasePri", wintypes.LONG),
            ("tpDeltaPri", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
        ]

    locked_threads = 0
    h_snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if h_snapshot in (None, 0, -1, INVALID_HANDLE_VALUE):
        return {"success": False, "message": "Gagal buat thread snapshot.", "detail": ""}

    try:
        te = THREADENTRY32()
        te.dwSize = ctypes.sizeof(THREADENTRY32)

        if kernel32.Thread32First(h_snapshot, ctypes.byref(te)):
            while True:
                if te.th32OwnerProcessID == pid:
                    h_thread = kernel32.OpenThread(THREAD_SET_INFORMATION | THREAD_QUERY_INFORMATION, False, te.th32ThreadID)
                    if h_thread and h_thread != INVALID_HANDLE_VALUE:
                        try:
                            mask_val = ctypes.c_size_t(affinity_mask)
                            res = kernel32.SetThreadAffinityMask(h_thread, mask_val)
                            if res != 0:
                                locked_threads += 1
                        except Exception:
                            pass
                        finally:
                            kernel32.CloseHandle(h_thread)

                if not kernel32.Thread32Next(h_snapshot, ctypes.byref(te)):
                    break

        return {
            "success": True,
            "message": f"{locked_threads} thread game berhasil disinkronkan ke CPU Affinity mask {hex(affinity_mask)}.",
            "detail": f"PID: {pid}",
            "locked_threads": locked_threads,
        }
    except Exception as e:
        return {"success": False, "message": "Gagal enforce thread affinity.", "detail": str(e)}
    finally:
        if h_snapshot and h_snapshot not in (-1, INVALID_HANDLE_VALUE):
            kernel32.CloseHandle(h_snapshot)


# ---------------------------------------------------------------------------
# 2. INTELLIGENT STANDBY LIST CLEANER (ISLC REAL-TIME MICRO-PURGE)
# ---------------------------------------------------------------------------
_ISLC_LOCK = threading.Lock()
_LAST_STANDBY_PURGE_TIME = 0.0
_LAST_DISK_IO_TIME = 0.0
_LAST_DISK_READ_BYTES = None

def check_and_auto_purge_standby(min_free_ram_mb: int = 2048, max_standby_mb: int = 3500) -> dict:
    """
    Evaluasi kapasitas Free RAM dan Standby List secara real-time.
    Memiliki 60-detik cooldown guard dan perlindungan cache aktif gameplay:
    - Tidak pernah purge saat gameplay aktif kecuali available_mb < 512 MB (emergency memory starvation).
    - Memvalidasi pembacaan standby list agar tidak bogus (> total RAM).
    """
    global _LAST_STANDBY_PURGE_TIME, _LAST_DISK_IO_TIME, _LAST_DISK_READ_BYTES
    if not IS_WINDOWS:
        return {"purged": False, "free_mb": 0, "reason": "Not Windows"}

    import time
    now = time.perf_counter()
    with _ISLC_LOCK:
        if (now - _LAST_STANDBY_PURGE_TIME) < 60.0:
            return {"purged": False, "reason": "cooldown_active"}

    try:
        mem = psutil.virtual_memory()
        free_mb = mem.free / (1024 * 1024)
        available_mb = mem.available / (1024 * 1024)
        total_ram_mb = mem.total / (1024 * 1024)

        # Query Standby List via auto_islc
        standby_est_mb = 0.0
        try:
            from core import auto_islc
            standby_est_mb = auto_islc.get_standby_list_mb()
        except Exception:
            pass

        # Sanity check: clamp against impossible values (> total RAM or negative)
        if standby_est_mb > total_ram_mb or standby_est_mb <= 0.0:
            standby_est_mb = max(0.0, available_mb - free_mb)

        # Gameplay protection guard:
        # Never purge standby list during active gameplay unless critical starvation (< 512MB available)
        # because purging purges disk-cached game assets and causes hard faults / micro-stutters.
        is_game_active = False
        try:
            from core.realtime_game_sentinel import _SENTINEL_INSTANCE
            if _SENTINEL_INSTANCE and getattr(_SENTINEL_INSTANCE, "active_pid", 0) > 0:
                is_game_active = True
        except Exception:
            pass

        if is_game_active and available_mb >= 512.0:
            return {
                "purged": False,
                "free_mb": round(free_mb, 1),
                "standby_mb": round(standby_est_mb, 1),
                "reason": "game_active_cache_protected"
            }

        # CACAT-FP2-10: Disk I/O Throughput Guard during loading screens / asset streaming
        # Purging standby pages while game is heavily reading from NVMe causes immediate hard faults and 30-80ms micro-freezes.
        try:
            disk_io = psutil.disk_io_counters()
            if disk_io:
                cur_read_bytes = disk_io.read_bytes
                disk_busy = False
                with _ISLC_LOCK:
                    if _LAST_DISK_IO_TIME > 0 and _LAST_DISK_READ_BYTES is not None:
                        dt = now - _LAST_DISK_IO_TIME
                        if dt > 0.05:
                            read_bytes_per_sec = (cur_read_bytes - _LAST_DISK_READ_BYTES) / dt
                            _LAST_DISK_IO_TIME = now
                            _LAST_DISK_READ_BYTES = cur_read_bytes
                            if read_bytes_per_sec > 5 * 1024 * 1024:  # > 5 MB/s
                                disk_busy = True
                    else:
                        _LAST_DISK_IO_TIME = now
                        _LAST_DISK_READ_BYTES = cur_read_bytes
                if disk_busy:
                    return {
                        "purged": False,
                        "free_mb": round(free_mb, 1),
                        "standby_mb": round(standby_est_mb, 1),
                        "reason": "disk_io_busy_loading_assets",
                    }
        except Exception:
            pass

        # ISLC Wagnardsoft Standard: Only purge Standby List when Free RAM is genuinely scarce
        # AND Standby memory is bloated. Never purge on arbitrary percentage alone.
        if free_mb < min_free_ram_mb and standby_est_mb > max_standby_mb:
            native_api.native_purge_standby_memory()
            with _ISLC_LOCK:
                _LAST_STANDBY_PURGE_TIME = now
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="ISLC",
                    event_type="STANDBY_PURGED",
                    message=f"ISLC Standby Purge executed: {free_mb:.0f} MB Free RAM, {standby_est_mb:.0f} MB Standby",
                    level="INFO",
                    data={"free_mb": round(free_mb, 1), "standby_mb": round(standby_est_mb, 1), "available_mb": round(available_mb, 1)}
                )
            except Exception:
                pass

            return {
                "purged": True,
                "free_mb": round(free_mb, 1),
                "standby_mb": round(standby_est_mb, 1),
                "ram_percent": mem.percent,
                "message": f"ISLC Micro-Purge aktif: {free_mb:.0f}MB Free RAM direclaim.",
            }
        return {"purged": False, "free_mb": round(free_mb, 1), "standby_mb": round(standby_est_mb, 1)}
    except Exception as e:
        return {"purged": False, "free_mb": 0, "error": str(e)}


# ---------------------------------------------------------------------------
# 3. TDR TIMEOUT & GPU GRAPHICS STABILITY SHIELD
# ---------------------------------------------------------------------------
def apply_gpu_tdr_and_stability_shield() -> dict:
    """
    Konfigurasi TDR (Timeout Detection and Recovery) Windows:
    - Adaptive TdrDelay: 8s pada Windows 11 (WDDM 3.x), 4s pada Windows 10
    - TdrDdiDelay: disesuaikan dengan TdrDelay
    - TdrLevel = 3 (Recover on timeout)
    - MaxFrameLatency = 1 (DXGI ultra-responsive presentation)
    - Backup otomatis nilai sebelum ditimpa untuk safe rollback
    """
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    try:
        import sys
        is_win11 = False
        if hasattr(sys, "getwindowsversion"):
            is_win11 = sys.getwindowsversion().build >= 22000

        target_tdr = 8 if is_win11 else 4
        from core.registry_backup import safe_registry_apply, safe_registry_restore

        gfx_path = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            gfx_path,
            "TdrDelay",
            target_tdr,
            winreg.REG_DWORD,
            "backup_tdr_delay",
            subsystem="CORE.ANTI_STUTTER"
        )
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            gfx_path,
            "TdrDdiDelay",
            target_tdr,
            winreg.REG_DWORD,
            "backup_tdr_ddi_delay",
            subsystem="CORE.ANTI_STUTTER"
        )
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            gfx_path,
            "TdrLevel",
            3,
            winreg.REG_DWORD,
            "backup_tdr_level",
            subsystem="CORE.ANTI_STUTTER"
        )

        # DirectX Frame Latency
        dx_path = r"SOFTWARE\Microsoft\Direct3D"
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            dx_path,
            "MaxFrameLatency",
            1,
            winreg.REG_DWORD,
            "backup_max_frame_latency",
            subsystem="CORE.ANTI_STUTTER"
        )

        os_label = "Windows 11 WDDM 3.x" if is_win11 else "Windows 10"
        return {
            "success": True,
            "message": f"GPU TDR & Stability Shield aktif ({os_label}: TdrDelay={target_tdr}s, MaxFrameLatency=1).",
            "detail": "Eliminasi crash driver GPU saat rendering spike & shader compiling.",
        }
    except Exception as e:
        return {"success": False, "message": "Gagal pasang GPU TDR shield.", "detail": str(e)}


def restore_gpu_tdr_and_stability_shield() -> dict:
    """
    Pulihkan konfigurasi TDR dan Frame Latency ke nilai backup atau default OS secara simetris.
    """
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    results = []
    try:
        from core.registry_backup import safe_registry_restore
        gfx_path = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"
        safe_registry_restore(
            "backup_tdr_delay",
            winreg.HKEY_LOCAL_MACHINE,
            gfx_path,
            "TdrDelay",
            subsystem="CORE.ANTI_STUTTER"
        )
        safe_registry_restore(
            "backup_tdr_ddi_delay",
            winreg.HKEY_LOCAL_MACHINE,
            gfx_path,
            "TdrDdiDelay",
            subsystem="CORE.ANTI_STUTTER"
        )
        safe_registry_restore(
            "backup_tdr_level",
            winreg.HKEY_LOCAL_MACHINE,
            gfx_path,
            "TdrLevel",
            subsystem="CORE.ANTI_STUTTER"
        )

        dx_path = r"SOFTWARE\Microsoft\Direct3D"
        safe_registry_restore(
            "backup_max_frame_latency",
            winreg.HKEY_LOCAL_MACHINE,
            dx_path,
            "MaxFrameLatency",
            subsystem="CORE.ANTI_STUTTER"
        )

        results.append("TdrDelay, TdrDdiDelay, TdrLevel, dan MaxFrameLatency dipulihkan persis dari backup.")
        return {
            "success": True,
            "message": "GPU TDR & Stability Shield dipulihkan ke default OS.",
            "detail": "; ".join(results),
        }
    except Exception as e:
        return {"success": False, "message": f"Gagal memulihkan GPU TDR shield: {e}"}


# ---------------------------------------------------------------------------
# 4. BACKGROUND TELEMETRY & DIAGNOSTIC SERVICE PAUSER (ServiceController)
# ---------------------------------------------------------------------------
_SERVICE_LOCK = threading.RLock()


def get_service_status(svc: str) -> dict:
    """Query service running state and start type via psutil.win_service_get (<1ms) with sc fallback."""
    from core import safe_exec
    from core._env import is_test_environment

    if IS_WINDOWS and not is_test_environment() and hasattr(psutil, "win_service_get"):
        try:
            s_obj = psutil.win_service_get(svc)
            info = s_obj.as_dict()
            st = str(info.get("status", "")).lower()
            start_type = str(info.get("start_type", "")).lower()
            return {
                "name": svc,
                "was_running": st == "running",
                "is_disabled": start_type == "disabled",
            }
        except Exception:
            pass

    was_running = False
    is_disabled = False
    try:
        q = safe_exec.run_silent(["sc", "query", svc], timeout=2.0)
        if q.returncode == 0 and "RUNNING" in (q.stdout or "").upper():
            was_running = True
    except Exception:
        pass
    try:
        qc = safe_exec.run_silent(["sc", "qc", svc], timeout=2.0)
        if qc.returncode == 0 and "DISABLED" in (qc.stdout or "").upper():
            is_disabled = True
    except Exception:
        pass
    return {"name": svc, "was_running": was_running, "is_disabled": is_disabled}


def pause_background_services() -> dict:
    """
    Jeda service Windows yang sering memicu spike CPU/Disk saat gameplay (DiagTrack, WSearch, SysMain).
    Mencatat service yang berhasil dijeda ke session journal secara fail-closed via WAL.
    Hanya menghentikan service yang memang sedang RUNNING dan tidak DISABLED.
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    with _SERVICE_LOCK:
        from core import safe_exec, session_journal

        # 1. Query status for each service in BACKGROUND_GAME_SERVICES
        candidates = {}
        for svc in BACKGROUND_GAME_SERVICES:
            st = get_service_status(svc)
            if st["was_running"] and not st["is_disabled"]:
                candidates[svc] = st

        if not candidates:
            return {"success": True, "message": "Tidak ada background service aktif yang perlu dijeda.", "detail": ""}

        # 2. WAL write intention to disk
        if not session_journal.prepare_pending_services(list(candidates.keys()), candidates):
            return {"success": False, "message": "WAL journal write failed; pembatalan jeda service demi keamanan sistem.", "detail": ""}

        # 3. Stop only verified running candidates
        paused = []
        for svc in candidates:
            try:
                r = safe_exec.run_silent(["sc", "stop", svc], timeout=2.5)
                if r.returncode == 0:
                    paused.append(svc)
            except Exception:
                continue

        # 4. Confirm stopped
        if paused:
            session_journal.confirm_services_stopped(paused)

        return {
            "success": True,
            "message": f"Background services dijeda saat gameplay ({', '.join(paused) if paused else 'None'}).",
            "detail": f"{len(paused)} services paused.",
        }


def pause_telemetry_services() -> dict:
    return pause_background_services()


def resume_background_services() -> dict:
    """
    Lanjutkan kembali service Windows saat game ditutup.
    HANYA memulihkan service yang tercatat was_running oleh sesi ini.
    Tidak ada fallback ke konstanta agar pilihan debloat user tetap terjaga.
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    with _SERVICE_LOCK:
        from core import safe_exec, session_journal
        journal = session_journal.read_journal()
        target_svcs = set(journal.get("services_stopped", []))
        target_svcs.update(journal.get("pending_services", []))
        meta = journal.get("service_metadata", {})

        svcs_to_resume = []
        for svc in target_svcs:
            svc_meta = meta.get(svc)
            if svc_meta is not None and not svc_meta.get("was_running", True):
                continue
            svcs_to_resume.append(svc)

        resumed = []
        for svc in sorted(svcs_to_resume):
            try:
                r = safe_exec.run_silent(["net", "start", svc], timeout=3.0)
                if r.returncode == 0:
                    resumed.append(svc)
            except Exception:
                continue

        if resumed:
            session_journal.record_services_resumed(resumed)

        return {
            "success": True,
            "message": f"Background services dipulihkan ({', '.join(resumed) if resumed else 'None'}).",
            "detail": f"{len(resumed)} services resumed.",
        }


# ---------------------------------------------------------------------------
# 5. WINDOWS POWER THROTTLING (EcoQoS) DISABLER PER PROSES
# ---------------------------------------------------------------------------
def disable_game_power_throttling(pid: int) -> bool:
    """
    Matikan Windows 10/11 EcoQoS Power Throttling pada proses game dan seluruh child thread-nya.
    """
    return native_api.disable_process_power_throttling(pid)
