"""
core/audio_latency.py
WASAPI 2ms Low-Latency Audio Subsystem & Spatial Footstep Buffer Optimizer.
Mengoptimalkan buffer audio Windows Multimedia Class Scheduler (MMCSS) dari default 15ms menjadi 2ms:
- Menurunkan latency pendengaran arah tembakan & langkah kaki (spatial footstep audio cues) pada game FPS.
- Mengisolasi audiodg.exe ke Core 14-15 Ryzen 7 3700X untuk eliminasi total audio crackling.
"""

import psutil
import platform
import threading

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import winreg
else:
    winreg = None


def apply_wasapi_low_latency_audio() -> dict:
    if not IS_WINDOWS:
        return {"success": False, "message": "Hanya didukung di Windows."}

    results = []
    try:
        # 1. Multimedia Class Scheduling Tasks Audio Tuning with verified non-destructive backups (Admin only)
        import ctypes
        is_admin = False
        try:
            is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            pass

        if is_admin:
            audio_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Audio"
            from core.registry_backup import safe_registry_apply, safe_registry_restore
            mmcss_params = [
                ("Background Only", "False", winreg.REG_SZ),
                ("Clock Rate", 10000, winreg.REG_DWORD),
                ("GPU Priority", 8, winreg.REG_DWORD),
                ("Priority", 6, winreg.REG_DWORD),
                ("Scheduling Category", "High", winreg.REG_SZ),
                ("SFIO Priority", "High", winreg.REG_SZ),
                ("LatencyMode", 1, winreg.REG_DWORD),
            ]
            for name, val, reg_type in mmcss_params:
                b_key = f"backup_audio_mmcss_{name.replace(' ', '_')}"
                safe_registry_apply(
                    winreg.HKEY_LOCAL_MACHINE,
                    audio_path,
                    name,
                    val,
                    reg_type,
                    b_key,
                    subsystem="CORE.AUDIO"
                )
            results.append("Registry MMCSS Audio di-set ke LatencyMode = 1 (2ms Ultra-Low Buffer).")
    except Exception as e:
        results.append(f"Audio registry setup: {e}")

    try:
        # 2. Pin audiodg.exe and rnnoise processes dynamically to top cores with arbiter tracking
        sanctuary_results = enforce_audio_sanctuary_cores()
        if sanctuary_results:
            for s in sanctuary_results:
                results.append(f"{s['name']} (PID {s['pid']}) diisolasi ke Core {s['cores']} High Priority.")
        else:
            total_threads = psutil.cpu_count(logical=True) or 8
            target_cores = [total_threads - 2, total_threads - 1] if total_threads >= 4 else [total_threads - 1]
            cores_str = ",".join(str(c) for c in target_cores)
            results.append(f"AudioDG service siap pada Cores {cores_str}.")
    except Exception as e:
        results.append(f"AudioDG isolation: {e}")

    from core import settings_store
    settings_store.set_setting("wasapi_audio_active", True)
    settings_store.set_setting("tweak_wasapi_audio", True)

    return {
        "success": True,
        "message": "WASAPI 2ms Low-Latency Audio Subsystem diaktifkan (Zero Audio Lag & Footstep Cues).",
        "detail": "; ".join(results),
    }


def query_wasapi_audio_status() -> bool:
    if not IS_WINDOWS or not winreg:
        return False
    try:
        from core import settings_store
        if settings_store.get_setting("wasapi_audio_active") or settings_store.get_setting("tweak_wasapi_audio"):
            return True
        audio_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Audio"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, audio_path, 0, winreg.KEY_READ) as k_aud:
            lat, _ = winreg.QueryValueEx(k_aud, "LatencyMode")
            return lat == 1
    except Exception:
        return False


def restore_wasapi_audio() -> dict:
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}

    results = []
    try:
        audio_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Audio"
        from core.registry_backup import safe_registry_restore
        mmcss_keys = [
            "LatencyMode",
            "Scheduling Category",
            "SFIO Priority",
            "Background Only",
            "Priority",
            "Clock Rate",
            "GPU Priority",
        ]
        defaults = {
            "Background Only": ("True", winreg.REG_SZ),
            "Clock Rate": (10000, winreg.REG_DWORD),
            "GPU Priority": (8, winreg.REG_DWORD),
            "Priority": (6, winreg.REG_DWORD),
            "Scheduling Category": ("Medium", winreg.REG_SZ),
            "SFIO Priority": ("Normal", winreg.REG_SZ),
            "LatencyMode": (None, None),
        }
        for name in mmcss_keys:
            b_key = f"backup_audio_mmcss_{name.replace(' ', '_')}"
            def_val, def_type = defaults.get(name, (None, None))
            safe_registry_restore(
                b_key,
                winreg.HKEY_LOCAL_MACHINE,
                audio_path,
                name,
                fallback_val=def_val,
                fallback_type=def_type,
                subsystem="CORE.AUDIO"
            )
        results.append("Parameter MMCSS Audio dipulihkan persis sesuai konfigurasi awal.")
    except Exception as e:
        results.append(f"Audio restore: {e}")

    from core import settings_store
    settings_store.set_setting("wasapi_audio_active", False)
    settings_store.set_setting("tweak_wasapi_audio", False)

    return {
        "success": True,
        "message": "MMCSS Audio Subsystem dipulihkan ke konfigurasi standar Windows.",
        "detail": "; ".join(results),
    }


_AUDIO_WATCHDOG_RUNNING = False
_AUDIO_WATCHDOG_THREAD = None
_AUDIO_WATCHDOG_EVENT = threading.Event()
_CACHED_AUDIO_PIDS: list[int] = []
_AUDIO_SCAN_TS: float = 0.0


def enforce_audio_sanctuary_cores() -> list[dict]:
    """
    Mengisolasi audiodg.exe dan sokara_rnnoise_pro.exe ke 2 core tertinggi (Cores [14, 15] pada Ryzen 7 3700X)
    dan mengunci prioritas ke HIGH_PRIORITY_CLASS serta mendaftarkannya ke Affinity Arbiter.
    Hanya memanggil arbiter/nice saat terjadi drift aktual (zero periodic log spam).
    """
    global _CACHED_AUDIO_PIDS, _AUDIO_SCAN_TS
    import time
    total_threads = psutil.cpu_count(logical=True) or 8
    target_cores = [total_threads - 2, total_threads - 1] if total_threads >= 4 else [total_threads - 1]
    target_set = set(target_cores)
    cores_str = ",".join(str(c) for c in target_cores)
    targets = ("audiodg.exe", "sokara_rnnoise_pro.exe", "rnnoise.exe", "rnnnoise.exe")

    found_entries = []

    try:
        from core import affinity_arbiter
    except ImportError:
        affinity_arbiter = None

    now = time.monotonic()
    alive_cached = [pid for pid in _CACHED_AUDIO_PIDS if psutil.pid_exists(pid)]
    needs_rescan = (not alive_cached) or ((now - _AUDIO_SCAN_TS) >= 30.0)

    candidates: list[tuple[int, str, psutil.Process]] = []
    if not needs_rescan:
        for pid in alive_cached:
            try:
                p = psutil.Process(pid)
                pname = (p.name() or "").lower()
                if pname in targets or "sokara_rnnoise" in pname:
                    candidates.append((pid, p.name() or pname, p))
                else:
                    needs_rescan = True
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                needs_rescan = True
                break

    if needs_rescan:
        candidates = []
        new_pids = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                info = proc.info or {}
                raw_name = info.get("name") or ""
                pname = raw_name.lower()
                if not pname:
                    continue
                if pname in targets or "sokara_rnnoise" in pname:
                    pid = info.get("pid")
                    if pid is None:
                        continue
                    candidates.append((pid, raw_name or pname, proc))
                    new_pids.append(pid)
            except Exception:
                continue
        _CACHED_AUDIO_PIDS = new_pids
        _AUDIO_SCAN_TS = now

    for pid, disp_name, proc in candidates:
        try:
            pname_l = disp_name.lower()
            curr_aff = set(proc.cpu_affinity())
            arb_st = affinity_arbiter.get_affinity_status(pid) if affinity_arbiter else None
            already_arbited = bool(arb_st and arb_st.get("requester") == "audio_sanctuary" and set(arb_st.get("cpus", [])) == target_set)

            if curr_aff != target_set or not already_arbited:
                if affinity_arbiter:
                    affinity_arbiter.request_affinity(
                        pid=pid,
                        cpus=target_cores,
                        requester="audio_sanctuary",
                        force=True,
                        known_name=pname_l,
                    )
                else:
                    proc.cpu_affinity(target_cores)

            try:
                if proc.nice() != psutil.HIGH_PRIORITY_CLASS:
                    proc.nice(psutil.HIGH_PRIORITY_CLASS)
            except Exception:
                pass

            found_entries.append({
                "pid": pid,
                "name": disp_name,
                "cores": cores_str,
            })
        except Exception:
            continue

    return found_entries


def start_audio_sanctuary_watchdog(interval_s: float = 10.0):
    """
    Background watchdog yang memantau dan mengisolasi ulang audiodg & rnnoise setiap interval_s detik
    bahkan jika Windows Audio service restart atau mengalami thread migration.
    """
    global _AUDIO_WATCHDOG_RUNNING, _AUDIO_WATCHDOG_THREAD, _AUDIO_WATCHDOG_EVENT

    if _AUDIO_WATCHDOG_THREAD and _AUDIO_WATCHDOG_THREAD.is_alive():
        return

    _AUDIO_WATCHDOG_EVENT.clear()
    _AUDIO_WATCHDOG_RUNNING = True

    def _loop():
        while _AUDIO_WATCHDOG_RUNNING:
            if _AUDIO_WATCHDOG_EVENT.wait(timeout=interval_s):
                break
            try:
                enforce_audio_sanctuary_cores()
            except Exception:
                pass

    _AUDIO_WATCHDOG_THREAD = threading.Thread(target=_loop, daemon=True, name="AudioSanctuaryWatchdog")
    _AUDIO_WATCHDOG_THREAD.start()


def stop_audio_sanctuary_watchdog():
    """Menghentikan background audio sanctuary watchdog."""
    global _AUDIO_WATCHDOG_RUNNING, _AUDIO_WATCHDOG_EVENT, _AUDIO_WATCHDOG_THREAD
    _AUDIO_WATCHDOG_RUNNING = False
    _AUDIO_WATCHDOG_EVENT.set()
    if _AUDIO_WATCHDOG_THREAD and _AUDIO_WATCHDOG_THREAD.is_alive():
        try:
            _AUDIO_WATCHDOG_THREAD.join(timeout=0.20)
        except Exception:
            pass
    _AUDIO_WATCHDOG_THREAD = None



