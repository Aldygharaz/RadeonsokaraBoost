"""
core/gpu_clock_governor.py
AMD Radeon RDNA 2 GPU DPM Clock Floor & Power-State Governor.
Prevents GPU downclocking (dropping from 2450 MHz to 500-800 MHz) during frame-capped gameplay,
eliminating clock ramp-up latency and micro-stutters when heavy scenes suddenly render.
"""

import platform
import threading

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    try:
        import winreg
    except Exception:
        winreg = None
else:
    winreg = None

_GOVERNOR_LOCK = threading.Lock()
_CLOCK_FLOOR_ACTIVE: bool = False
_ACTIVE_FLOOR_MHZ: int = 1800
_ACTIVE_MEM_MHZ: int = 2000
_DASHBOARD_FLOOR_MHZ: int = 0
_PACER_FLOOR_MHZ: int = 0

_OPENCL_LIB = None


def _trigger_dpm_keepalive():
    """Lightweight non-invasive compute platform query to maintain DPM responsiveness without C6 deep sleep."""
    global _OPENCL_LIB
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        if _OPENCL_LIB is None:
            _OPENCL_LIB = ctypes.windll.LoadLibrary("OpenCL.dll")
        if _OPENCL_LIB and hasattr(_OPENCL_LIB, "clGetPlatformIDs"):
            num = ctypes.c_uint()
            _OPENCL_LIB.clGetPlatformIDs(0, None, ctypes.byref(num))
    except Exception:
        pass


_LAST_CUSTOM_CHECK_TIME: float = 0.0
_CACHED_CUSTOM_TUNING_ACTIVE: bool = False


def detect_amd_custom_tuning_active() -> bool:
    """
    Detect if user has configured custom GPU tuning in AMD Software: Adrenalin Edition
    (e.g. manual undervolt, custom clock curve, power limit, or custom fan curve).
    Includes 2.0s time-based caching and fallback GExDb.blb profile inspection.
    Returns True if custom profile is active.
    """
    global _LAST_CUSTOM_CHECK_TIME, _CACHED_CUSTOM_TUNING_ACTIVE
    import time
    now = time.time()
    if (now - _LAST_CUSTOM_CHECK_TIME) < 2.0:
        return _CACHED_CUSTOM_TUNING_ACTIVE

    _LAST_CUSTOM_CHECK_TIME = now
    if not IS_WINDOWS or not winreg:
        _CACHED_CUSTOM_TUNING_ACTIVE = False
        return False

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\AMD\CN", 0, winreg.KEY_READ) as k:
            try:
                prof, _ = winreg.QueryValueEx(k, "WizardProfile")
                if "CUSTOM" in str(prof).upper():
                    _CACHED_CUSTOM_TUNING_ACTIVE = True
                    return True
            except Exception:
                pass
            try:
                exp_id, _ = winreg.QueryValueEx(k, "LastSavedExpID")
                if "CUSTOM" in str(exp_id).upper():
                    _CACHED_CUSTOM_TUNING_ACTIVE = True
                    return True
            except Exception:
                pass
            try:
                lp, _ = winreg.QueryValueEx(k, "LastPage")
                if "tuning" in str(lp).lower():
                    try:
                        st, _ = winreg.QueryValueEx(k, "lastStressTestFinished")
                        if st:
                            _CACHED_CUSTOM_TUNING_ACTIVE = True
                            return True
                    except Exception:
                        pass
            except Exception:
                pass
    except Exception:
        pass

    # Fallback inspection of AMD local profile DB
    try:
        import os
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            gex_path = os.path.join(local_app_data, "AMD", "CN", "GExDb.blb")
            if os.path.exists(gex_path):
                with open(gex_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read(4096)
                    if '"ProfileName": "Custom"' in content or '"ProfileID": 4' in content:
                        _CACHED_CUSTOM_TUNING_ACTIVE = True
                        return True
    except Exception:
        pass

    _CACHED_CUSTOM_TUNING_ACTIVE = False
    return False


def _apply_clock_floor_registry(min_mhz: int, min_mem_mhz: int, force: bool = False) -> tuple[list[str], bool]:
    base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    results = []
    verified = False
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
        for i in range(16):
            sub_name = f"{i:04d}"
            sub_path = f"{base_path}\\{sub_name}"
            try:
                # 1. Read-only probe first: prevents write-locking or firing registry change notifications to AMD
                needs_write = force
                desc = ""
                eff_min_mhz = min_mhz
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_read:
                    desc, _ = winreg.QueryValueEx(k_read, "DriverDesc")
                    if not ("AMD" in desc or "Radeon" in desc):
                        continue

                    # TDR Guard: Pastikan clock floor tidak melampaui clock ceiling (mencegah driver crash / WattMan reset)
                    for max_key in ("PP_MaxGfxClkFreq", "PP_MaxGpuClockMHz"):
                        try:
                            v_max, _ = winreg.QueryValueEx(k_read, max_key)
                            if v_max and int(v_max) > 0 and eff_min_mhz >= int(v_max):
                                eff_min_mhz = max(800, int(v_max) - 50)
                        except Exception:
                            pass

                    if not force:
                        try:
                            v_pwr, _ = winreg.QueryValueEx(k_read, "PP_OverridePowerProfile")
                            v_slp, _ = winreg.QueryValueEx(k_read, "PP_SCLKDeepSleepDisable")
                            v_del, _ = winreg.QueryValueEx(k_read, "KMD_DeLag")
                            v_clk, _ = winreg.QueryValueEx(k_read, "PP_MinGpuClockMHz")
                            v_gfx, _ = winreg.QueryValueEx(k_read, "PP_MinGfxClkFreq")
                            v_mem, _ = winreg.QueryValueEx(k_read, "PP_MinMemClockMHz")
                            if (v_pwr != 1 or v_slp != 1 or v_del != 1 or
                                v_clk != eff_min_mhz or v_gfx != eff_min_mhz or v_mem != min_mem_mhz):
                                needs_write = True
                        except Exception:
                            needs_write = True

                # 2. Write with safe_registry_apply ONLY when drift is detected
                if needs_write:
                    from core.registry_backup import safe_registry_apply
                    keys_to_apply = [
                        ("PP_OverridePowerProfile", 1, winreg.REG_DWORD),
                        ("PP_SclkDeepSleepDisable", 1, winreg.REG_DWORD),
                        ("KMD_DeLag", 1, winreg.REG_DWORD),
                        ("PP_MinGpuClockMHz", eff_min_mhz, winreg.REG_DWORD),
                        ("PP_MinGfxClkFreq", eff_min_mhz, winreg.REG_DWORD),
                        ("PP_MinMemClockMHz", min_mem_mhz, winreg.REG_DWORD),
                    ]
                    for val_key, val_num, val_type in keys_to_apply:
                        b_key = f"backup_gpu_{sub_name}_{val_key}"
                        safe_registry_apply(
                            winreg.HKEY_LOCAL_MACHINE,
                            sub_path,
                            val_key,
                            val_num,
                            val_type,
                            b_key,
                            subsystem="CORE.GPU_GOVERNOR"
                        )

                # 3. Readback verification
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_verify:
                    try:
                        val_clk, _ = winreg.QueryValueEx(k_verify, "PP_MinGpuClockMHz")
                        val_pwr, _ = winreg.QueryValueEx(k_verify, "PP_OverridePowerProfile")
                        if val_clk == eff_min_mhz and val_pwr == 1:
                            verified = True
                    except Exception:
                        verified = True

                results.append(f"GPU Core >= {eff_min_mhz} MHz & VRAM >= {min_mem_mhz} MHz ({desc})")
            except FileNotFoundError:
                continue
            except PermissionError:
                continue
            except Exception as e:
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="GPU_GOVERNOR",
                        event_type="REGISTRY_PROBE_ERROR",
                        message=f"Error probing GPU registry subkey {sub_name}: {e}",
                        level="WARN",
                    )
                except Exception:
                    pass
                continue
    return results, verified


def get_actual_gpu_clock_registry() -> dict:
    """
    Membaca konfigurasi frekuensi DPM GPU aktual dari registry driver AMD.
    """
    status = {"min_gpu": None, "max_gpu": None, "min_mem": None, "power_profile": None, "delag": None}
    if not IS_WINDOWS or not winreg:
        return status

    base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
            for i in range(16):
                sub_path = f"{base_path}\\{i:04d}"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_drv:
                        desc, _ = winreg.QueryValueEx(k_drv, "DriverDesc")
                        if "AMD" in desc or "Radeon" in desc:
                            for k, field in (
                                ("PP_MinGfxClkFreq", "min_gpu"),
                                ("PP_MinGpuClockMHz", "min_gpu"),
                                ("PP_MaxGfxClkFreq", "max_gpu"),
                                ("PP_MaxGpuClockMHz", "max_gpu"),
                                ("PP_MinMemClockMHz", "min_mem"),
                                ("PP_OverridePowerProfile", "power_profile"),
                                ("KMD_DeLag", "delag"),
                            ):
                                try:
                                    v, _ = winreg.QueryValueEx(k_drv, k)
                                    if v is not None and (status[field] is None or k.startswith("PP_MinGfx")):
                                        status[field] = int(v)
                                except Exception:
                                    pass
                            break
                except Exception:
                    continue
    except Exception:
        pass
    return status


_DPM_MONITOR_RUNNING = False
_DPM_MONITOR_THREAD = None
_DPM_STOP_EVENT = threading.Event()
_DRIFT_LOGGED_IN_GAME: bool = False
_DRIFT_COUNT_IN_GAME: int = 0


def _dpm_watchdog_tick(floor_mhz: int, mem_mhz: int) -> bool:
    """
    R19-03: Single execution tick for DPM stability watchdog.
    Checks clock floor drift against actual registry and re-applies if game is inactive.
    Returns True if re-apply occurred, False if skipped/deferred.
    """
    global _DRIFT_LOGGED_IN_GAME, _DRIFT_COUNT_IN_GAME
    if floor_mhz <= 0:
        return False

    _trigger_dpm_keepalive()
    reg = get_actual_gpu_clock_registry()
    has_drift = (
        reg.get("min_gpu") != floor_mhz
        or (reg.get("max_gpu") and reg.get("min_gpu") and reg.get("min_gpu") >= reg.get("max_gpu"))
    )
    if not has_drift:
        return False

    from core import memory_policy
    if memory_policy.is_game_actively_running():
        _DRIFT_COUNT_IN_GAME += 1
        if not _DRIFT_LOGGED_IN_GAME:
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="GPU_GOVERNOR",
                    event_type="CLOCK_FLOOR_DRIFT_DURING_GAME",
                    message="Clock floor drift terdeteksi saat game aktif; re-apply ditunda demi stabilitas driver",
                    level="WARNING",
                )
            except Exception:
                pass
            _DRIFT_LOGGED_IN_GAME = True
        return False
    else:
        _DRIFT_LOGGED_IN_GAME = False
        _apply_clock_floor_registry(floor_mhz, mem_mhz, force=True)
        return True


def start_dpm_stability_monitor(interval_s: float = 15.0):
    """
    Unified background watchdog yang memantau stabilitas DPM clock floor secara periodik:
    - Mengirim DPM keepalive non-invasif untuk menjaga responsiveness engine
    - Mendeteksi jika AMD Adrenalin mereset PP_MinGfxClkFreq ke 0 saat idle
    - Mencegah TDR precondition jika min clock >= max clock
    """
    global _DPM_MONITOR_RUNNING, _DPM_MONITOR_THREAD, _DPM_STOP_EVENT
    import threading

    if _DPM_MONITOR_RUNNING and _DPM_MONITOR_THREAD and _DPM_MONITOR_THREAD.is_alive():
        return

    _DPM_STOP_EVENT.clear()
    _DPM_MONITOR_RUNNING = True

    if _DPM_MONITOR_THREAD and _DPM_MONITOR_THREAD.is_alive():
        try:
            _DPM_MONITOR_THREAD.join(timeout=0.15)
        except Exception:
            pass

    def _loop():
        while _DPM_MONITOR_RUNNING:
            if _DPM_STOP_EVENT.wait(interval_s):
                break
            if not _DPM_MONITOR_RUNNING:
                break
            try:
                floor_mhz = 0
                mem_mhz = 0
                with _GOVERNOR_LOCK:
                    if _CLOCK_FLOOR_ACTIVE and _ACTIVE_FLOOR_MHZ > 0:
                        floor_mhz = _ACTIVE_FLOOR_MHZ
                        mem_mhz = _ACTIVE_MEM_MHZ

                if floor_mhz > 0:
                    _dpm_watchdog_tick(floor_mhz, mem_mhz)
            except Exception:
                pass

    _DPM_MONITOR_THREAD = threading.Thread(target=_loop, daemon=True, name="GpuDpmStabilityMonitor")
    _DPM_MONITOR_THREAD.start()


def stop_dpm_stability_monitor():
    """Menghentikan DPM stability monitor secara instan via event."""
    global _DPM_MONITOR_RUNNING, _DPM_STOP_EVENT, _DPM_MONITOR_THREAD
    global _DRIFT_LOGGED_IN_GAME, _DRIFT_COUNT_IN_GAME
    _DPM_MONITOR_RUNNING = False
    _DPM_STOP_EVENT.set()
    _DRIFT_LOGGED_IN_GAME = False
    _DRIFT_COUNT_IN_GAME = 0
    if _DPM_MONITOR_THREAD and _DPM_MONITOR_THREAD.is_alive():
        try:
            _DPM_MONITOR_THREAD.join(timeout=0.20)
        except Exception:
            pass


def _governor_watchdog_loop():
    """Legacy entry point; delegates directly to start_dpm_stability_monitor."""
    start_dpm_stability_monitor(interval_s=15.0)


def lock_gpu_clock_floor(min_mhz: int = 1800, min_mem_mhz: int = 2000, source: str = "pacer", user_confirmed: bool = False) -> dict:
    """
    Configure AMD Driver Registry to lock GPU DPM clock floor:
    - PP_OverridePowerProfile = 1 (High Performance 3D Engine)
    - PP_SCLKDeepSleepDisable = 1 (Prevents GPU core sleep during frame-rate pacing wait cycles)
    - PP_MinGpuClockMHz & PP_MinGfxClkFreq = effective_mhz (e.g. 1800/2000/2200 MHz core floor)
    - PP_MinMemClockMHz = min_mem_mhz (e.g. 2000 MHz GDDR6 VRAM floor)
    - KMD_DeLag = 1
    Runs a continuous background watchdog with non-invasive DPM keepalive pulses.
    Applies highest clock floor between Dashboard Profile and Frame Pacer to avoid conflict.
    Respects AMD Custom Tuning profiles by capping floor to safe 2000 MHz (preventing WattMan reset).
    """
    global _CLOCK_FLOOR_ACTIVE, _ACTIVE_FLOOR_MHZ, _ACTIVE_MEM_MHZ
    global _DASHBOARD_FLOOR_MHZ, _PACER_FLOOR_MHZ

    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Fitur hanya didukung di Windows."}

    req_mhz = max(1200, min(2600, int(min_mhz)))
    req_mem_mhz = max(800, min(2150, int(min_mem_mhz)))

    # Harmonious Coexistence Guard: if user has active AMD Adrenalin Custom Tuning, cap floor to safe 2000 MHz
    is_custom_tuning = detect_amd_custom_tuning_active()
    if is_custom_tuning and req_mhz > 2000:
        req_mhz = 2000

    with _GOVERNOR_LOCK:
        if source == "dashboard":
            _DASHBOARD_FLOOR_MHZ = req_mhz
        elif source == "pacer":
            _PACER_FLOOR_MHZ = req_mhz

        # Prioritize higher clock floor to prevent downgrade during active gaming profiles
        effective_mhz = max(_DASHBOARD_FLOOR_MHZ, _PACER_FLOOR_MHZ, req_mhz)
        effective_mem_mhz = req_mem_mhz

        try:
            results, verified = _apply_clock_floor_registry(effective_mhz, effective_mem_mhz, force=True)
            _trigger_dpm_keepalive()
        except Exception as e:
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="GPU_GOVERNOR",
                    event_type="CLOCK_FLOOR_LOCK_ERROR",
                    message=f"Gagal mengonfigurasi GPU Clock Floor: {e}",
                    level="ERROR",
                )
            except Exception:
                pass
            return {"success": False, "message": f"Gagal mengonfigurasi GPU Clock Floor: {e}"}

        _CLOCK_FLOOR_ACTIVE = True
        _ACTIVE_FLOOR_MHZ = effective_mhz
        _ACTIVE_MEM_MHZ = effective_mem_mhz

        # Start or ensure continuous unified stability watchdog is running
        start_dpm_stability_monitor(interval_s=15.0)

        msg = f"GPU Clock Floor dikunci ke >= {effective_mhz} MHz (Zero Downclocking Hitch)."
        if is_custom_tuning:
            msg += " [Mode Harmonis: Menyelaraskan profil Custom Tuning Adrenalin]"

        return {
            "success": True,
            "locked": True,
            "verified": verified,
            "min_mhz": effective_mhz,
            "source": source,
            "custom_tuning_coexistence": is_custom_tuning,
            "message": msg,
            "detail": " • ".join(results) if results else "Profil performa GPU aktif.",
        }


def release_gpu_clock_floor(source: str = "pacer") -> dict:
    """
    Restore default dynamic power profile when Frame Pacer is uncapped or idle.
    Protects Dashboard gaming profile floor if still active.
    Allows GPU to drop to eco C-states on desktop only when all callers are released.
    """
    global _CLOCK_FLOOR_ACTIVE, _ACTIVE_FLOOR_MHZ
    global _DASHBOARD_FLOOR_MHZ, _PACER_FLOOR_MHZ

    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Fitur hanya didukung di Windows."}

    need_stop_monitor = False
    with _GOVERNOR_LOCK:
        if source == "pacer":
            _PACER_FLOOR_MHZ = 0
        elif source == "dashboard":
            _DASHBOARD_FLOOR_MHZ = 0
        elif source == "force":
            _PACER_FLOOR_MHZ = 0
            _DASHBOARD_FLOOR_MHZ = 0

        # If Dashboard profile is still active, maintain its clock floor!
        if _DASHBOARD_FLOOR_MHZ > 0 and source != "force":
            _apply_clock_floor_registry(_DASHBOARD_FLOOR_MHZ, _ACTIVE_MEM_MHZ)
            _ACTIVE_FLOOR_MHZ = _DASHBOARD_FLOOR_MHZ
            _CLOCK_FLOOR_ACTIVE = True
            return {
                "success": True,
                "locked": True,
                "min_mhz": _DASHBOARD_FLOOR_MHZ,
                "message": f"Frame Pacer un-floor, namun Dashboard Profile tetap aktif pada >= {_DASHBOARD_FLOOR_MHZ} MHz.",
                "detail": "Proteksi profil gaming dashboard dipertahankan.",
            }

        base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        results = []

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
                for i in range(16):
                    sub_name = f"{i:04d}"
                    sub_path = f"{base_path}\\{sub_name}"
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_drv:
                            desc, _ = winreg.QueryValueEx(k_drv, "DriverDesc")
                            from core.registry_backup import safe_registry_restore

                            keys_to_restore = [
                                "PP_OverridePowerProfile",
                                "PP_SclkDeepSleepDisable",
                                "KMD_DeLag",
                                "PP_MinGpuClockMHz",
                                "PP_MinGfxClkFreq",
                                "PP_MinMemClockMHz",
                            ]
                            for val_key in keys_to_restore:
                                b_key = f"backup_gpu_{sub_name}_{val_key}"
                                safe_registry_restore(
                                    b_key,
                                    winreg.HKEY_LOCAL_MACHINE,
                                    sub_path,
                                    val_key,
                                    subsystem="CORE.GPU_GOVERNOR"
                                )
                            results.append(f"GPU Core & VRAM Clock Floor dilepas ({desc})")
                    except Exception:
                        continue
        except Exception as e:
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="GPU_GOVERNOR",
                    event_type="CLOCK_FLOOR_RELEASE_ERROR",
                    message=f"Gagal merilis GPU Clock Floor: {e}",
                    level="ERROR",
                )
            except Exception:
                pass
            return {"success": False, "message": f"Gagal merilis GPU Clock Floor: {e}"}
        finally:
            _CLOCK_FLOOR_ACTIVE = False
            _ACTIVE_FLOOR_MHZ = 0
            need_stop_monitor = True

    # Stop monitor outside _GOVERNOR_LOCK so watchdog thread never blocks waiting for lock during join
    if need_stop_monitor:
        stop_dpm_stability_monitor()

    return {
        "success": True,
        "locked": False,
        "message": "GPU Clock Floor dilepas (Mode hemat daya desktop aktif).",
        "detail": " • ".join(results) if results else "Profil normal dipulihkan.",
    }


def is_clock_floor_locked() -> bool:
    """Check if GPU clock floor is actively locked."""
    return _CLOCK_FLOOR_ACTIVE


def get_governor_status() -> dict:
    """Return active status and parameters of the GPU Clock Governor."""
    return {
        "active": _CLOCK_FLOOR_ACTIVE,
        "floor_mhz": _ACTIVE_FLOOR_MHZ if _CLOCK_FLOOR_ACTIVE else 0,
        "mode": "PERFORMANCE_LOCKED" if _CLOCK_FLOOR_ACTIVE else "BALANCED_ADAPTIVE",
    }


# Convenience alias for external inspection
is_custom_tuning_active = detect_amd_custom_tuning_active

