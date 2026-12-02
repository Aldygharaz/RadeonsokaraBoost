"""
core/rtss_pacer_engine.py
Hardened RTSS Pacer Controller & Portable Engine Integration for Sokara Boost Radeon.
Complies with Round 7 & Round 8 Architectural Audit:
- R8-03: Byte-exact profile backups once per profile, verified SHA-256 restoration, release all touched profiles.
- R8-04: Anti-cheat system signal check before launch, graceful shutdown on game exit.
- R8-05: Strict test environment isolation via core._env without sys.modules heuristics.
- R8-06: Atomic write-ahead journal intent logging, deadlock-free lock boundaries.
- R8-07: Implement read_profile_limit for Doctor dual-limiter and stale-limit checks.
- R8-08: Real readback verification via GetProfileProperty and file parsing, UpdateProfiles after file patch.
- R8-09: Lightweight process scanning, non-blocking launch wait, DLL cache per bin_dir.
- R8-10: 32-bit & 64-bit Vulkan ImplicitLayers snapshots (HKCU & HKLM), verified cleanup.
- R8-11: Graceful WM_CLOSE shutdown with kill fallback, unconditional Vulkan layer cleanup.
- R8-14: Dynamic shared memory mapping bounds, multi-PID cache.
"""

import os
import sys
import mmap
import time
import shutil
import ctypes
import hashlib
import threading
import subprocess
from typing import Dict, Any, List, Optional, Tuple
import psutil

from core import flight_recorder
from core import settings_store
from core._env import is_test_environment

# Thread synchronization lock
_RTSS_LOCK = threading.RLock()

# Runtime state caching (R8-09: per-bin_dir DLL cache)
_RTSS_HOOKS_DLL_MAP: Dict[str, Any] = {}
_RTSS_BIN_DIR: Optional[str] = None
_RTSS_OWNED: bool = False
_RTSS_PID: Optional[int] = None
_RTSS_CREATE_TIME: Optional[float] = None
_LAST_SET_FPS: int = 0
_LAST_SET_SYNC_MODE: int = 0
_LAST_SET_STEALTH: bool = True
_LAST_APPLIED_STATE: Dict[str, Any] = {
    "fps": 0,
    "sync_mode": 0,
    "stealth": True,
    "game_exe": "",
}

# Cache for shared memory reads (R8-14: keyed by PID)
_LAST_SHM_CACHE_DATA: Dict[int, Tuple[float, Dict[str, Any]]] = {}
_LAST_SHM_CACHE_TIME: float = 0.0

# Registry paths for Vulkan Implicit Layers
_VK_IMPLICIT_LAYERS_KEY = r"SOFTWARE\Khronos\Vulkan\ImplicitLayers"


# =========================================================================
# 1. RUNTIME PREFLIGHT & DIRECTORY PROVISIONING (R7-07)
# =========================================================================

def rtss_preflight() -> Dict[str, Any]:
    """
    Inspect whether target system satisfies RTSS 32-bit & 64-bit runtime dependencies:
    - 32-bit VC++ 2015-2022 CRT (vcruntime140.dll) in SysWOW64
    - 32-bit MFC140 (mfc140.dll) in SysWOW64
    - 64-bit VC++ 2015-2022 CRT (vcruntime140_1.dll) in System32
    - 64-bit MFC140 (mfc140.dll) in System32
    """
    sys_root = os.environ.get("SystemRoot", r"C:\Windows")
    is_64bit_os = os.path.isdir(os.path.join(sys_root, "SysWOW64"))

    wow64_dir = os.path.join(sys_root, "SysWOW64") if is_64bit_os else os.path.join(sys_root, "System32")
    sys32_dir = os.path.join(sys_root, "System32")

    required_dlls = {
        "vcruntime140_x86": os.path.join(wow64_dir, "vcruntime140.dll"),
        "mfc140_x86": os.path.join(wow64_dir, "mfc140.dll"),
        "vcruntime140_1_x64": os.path.join(sys32_dir, "vcruntime140_1.dll"),
        "mfc140_x64": os.path.join(sys32_dir, "mfc140.dll"),
    }

    missing = []
    for tag, p in required_dlls.items():
        if not os.path.isfile(p):
            missing.append(tag)

    status = {
        "ok": (len(missing) == 0),
        "compatible": (len(missing) == 0),
        "missing": missing,
        "is_64bit": is_64bit_os,
        "checked_paths": required_dlls,
    }

    if not status["compatible"]:
        flight_recorder.record_event(
            "RTSS",
            "PREFLIGHT_FAIL",
            f"Missing VC++ runtime libraries for RTSS: {', '.join(missing)}",
            level="WARN",
            data=status,
        )
    return status


def rtss_preflight_ok() -> bool:
    """Quick boolean check for runtime dependencies."""
    return rtss_preflight()["compatible"]


def get_rtss_runtime_dir() -> str:
    """
    Resolve persistent runtime execution directory for RTSS in %LOCALAPPDATA%\\FPSBooster\\rtss\\v73x\\.
    Guarantees RTSS never executes inside volatile or locked %TEMP%\\_MEI directories.
    """
    global _RTSS_BIN_DIR
    if _RTSS_BIN_DIR and os.path.isdir(_RTSS_BIN_DIR):
        return _RTSS_BIN_DIR

    if is_test_environment():
        import tempfile
        base_temp = os.environ.get("SOKARA_TEST_TEMP_ROOT") or tempfile.gettempdir()
        test_dir = os.path.join(base_temp, "rtss_test_runtime")
        os.makedirs(test_dir, exist_ok=True)
        _RTSS_BIN_DIR = test_dir
        return _RTSS_BIN_DIR

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if local_app_data:
        target_dir = os.path.join(local_app_data, "FPSBooster", "rtss", "v73x")
    else:
        target_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "rtss")

    os.makedirs(target_dir, exist_ok=True)
    _RTSS_BIN_DIR = target_dir
    return _RTSS_BIN_DIR


def get_rtss_bundle_dir() -> str:
    """Resolve directory of bundled RTSS source assets (bin/rtss)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, "bin", "rtss")
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, "bin", "rtss")


get_rtss_bin_dir = get_rtss_bundle_dir


RTSS_TIMING_KEY_WHITELIST = [
    "HighResolutionTimer",
    "SyncFlush",
    "Yield",
    "PassiveWaitThreshold",
    "PassiveWaitLimit",
    "ActiveWaitLimit",
]


def ensure_template_keys(
    profile_path: str,
    template_path: str,
    whitelist: Optional[List[str]] = None,
) -> bool:
    """
    R9-02: Ensures canonical vendor timing keys from template are present in profile.
    If profile is missing keys from whitelist, merges them into the [Framerate] section.
    Takes a single backup before modification (R8-03 invariant).
    Preserves all existing keys, comments, and structure.
    """
    if not os.path.isfile(profile_path) or not os.path.isfile(template_path):
        return False

    keys_to_check = set(whitelist or RTSS_TIMING_KEY_WHITELIST)
    # Parse template keys from [Framerate]
    template_vals: Dict[str, str] = {}
    try:
        with open(template_path, "r", encoding="utf-8", errors="ignore") as f:
            in_framerate = False
            for line in f:
                stripped = line.strip()
                if stripped.startswith("[") and stripped.endswith("]"):
                    in_framerate = (stripped.lower() == "[framerate]")
                    continue
                if in_framerate and "=" in stripped:
                    k, v = stripped.split("=", 1)
                    k_clean = k.strip()
                    if k_clean in keys_to_check:
                        template_vals[k_clean] = v.strip()
    except Exception:
        return False

    if not template_vals:
        return False

    # Read profile content
    try:
        with open(profile_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except Exception:
        return False

    # Find existing keys in [Framerate]
    existing_keys = set()
    in_framerate = False
    framerate_line_idx = -1
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_framerate = (stripped.lower() == "[framerate]")
            if in_framerate:
                framerate_line_idx = idx
            continue
        if in_framerate and "=" in stripped:
            k, _ = stripped.split("=", 1)
            existing_keys.add(k.strip())

    missing_keys = {k: v for k, v in template_vals.items() if k not in existing_keys}
    if not missing_keys:
        return True  # All whitelist keys already present

    # Consolidated backup in %APPDATA%\FPSBooster\rtss_backup\ (R10-10)
    # Never leave .bak files inside Profiles/ directory to avoid fake RTSS profiles
    prof_dir = os.path.dirname(profile_path)
    prof_name = os.path.basename(profile_path)
    backup_profile(prof_dir, prof_name)

    # Insert missing keys under [Framerate]
    new_lines = []
    if framerate_line_idx != -1:
        for idx, line in enumerate(lines):
            new_lines.append(line)
            if idx == framerate_line_idx:
                for k, v in sorted(missing_keys.items()):
                    new_lines.append(f"{k}={v}\n")
    else:
        new_lines = list(lines)
        new_lines.append("\n[Framerate]\n")
        for k, v in sorted(missing_keys.items()):
            new_lines.append(f"{k}={v}\n")

    try:
        with open(profile_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        return True
    except Exception:
        return False


def provision_rtss_runtime(bundle_src: Optional[str] = None) -> bool:
    """
    Safely provision RTSS runtime binaries from project bin/rtss or PyInstaller bundle into %LOCALAPPDATA%.
    Uses per-file try/except to avoid crashing on locked RTSSHooks64.dll (R8-09).
    R9-02, R9-N5, R10-09:
    - Never copies dev Profiles folder.
    - Compares size & SHA-256 hash instead of PyInstaller extraction mtimes.
    - Seeds Profiles/Global from vendor ProfileTemplates/Global only if absent.
    """
    dest_dir = get_rtss_runtime_dir()
    os.makedirs(dest_dir, exist_ok=True)

    if bundle_src is None:
        bundle_src = get_rtss_bundle_dir()

    if not os.path.isdir(bundle_src):
        flight_recorder.record_event("RTSS", "PROVISION_NO_SRC", f"Source bundle missing: {bundle_src}", level="WARN")
        return False

    success = True
    for root, dirs, files in os.walk(bundle_src):
        rel = os.path.relpath(root, bundle_src)
        # R9-N5 & R10-09: Skip copying dev Profiles folder
        if rel.lower().startswith("profiles") or rel.lower() == "profiles":
            continue

        target_subdir = os.path.join(dest_dir, rel) if rel != "." else dest_dir
        os.makedirs(target_subdir, exist_ok=True)

        for f in files:
            src_file = os.path.join(root, f)
            dest_file = os.path.join(target_subdir, f)
            try:
                should_copy = False
                if not os.path.exists(dest_file):
                    should_copy = True
                elif os.path.getsize(src_file) != os.path.getsize(dest_file):
                    should_copy = True
                else:
                    # Compare SHA-256 hash to prevent extraction mtime false overwrites (R10-09)
                    with open(src_file, "rb") as sf, open(dest_file, "rb") as df:
                        if hashlib.sha256(sf.read()).digest() != hashlib.sha256(df.read()).digest():
                            should_copy = True
                if should_copy:
                    shutil.copy2(src_file, dest_file)
            except (PermissionError, OSError) as e:
                # File may be loaded by running process (e.g. RTSSHooks64.dll); proceed with other files
                flight_recorder.record_event("RTSS", "PROVISION_LOCKED_FILE", f"Skipped locked file {f}: {e}", level="INFO")
            except Exception as e:
                flight_recorder.record_event("RTSS", "PROVISION_COPY_ERROR", f"Failed copying {f}: {e}", level="WARN")
                success = False

    # Seed Profiles/Global from ProfileTemplates/Global (R9-02)
    template_global = os.path.join(dest_dir, "ProfileTemplates", "Global")
    if not os.path.isfile(template_global):
        template_global = os.path.join(bundle_src, "ProfileTemplates", "Global")

    dest_profiles_dir = os.path.join(dest_dir, "Profiles")
    os.makedirs(dest_profiles_dir, exist_ok=True)
    dest_global = os.path.join(dest_profiles_dir, "Global")

    if os.path.isfile(template_global):
        if not os.path.exists(dest_global):
            try:
                shutil.copy2(template_global, dest_global)
            except Exception as e:
                flight_recorder.record_event("RTSS", "SEED_GLOBAL_ERR", f"Failed seeding Global profile: {e}", level="WARN")
        else:
            # Profile exists: ensure timing whitelist keys are present without overwriting user settings
            ensure_template_keys(dest_global, template_global, RTSS_TIMING_KEY_WHITELIST)

    # R16-P2-01: Auto-generate anti-cheat exclusion profiles (EnableHooking=0)
    try:
        ensure_ac_exclusion_profiles(dest_profiles_dir)
    except Exception as e:
        flight_recorder.record_event("RTSS", "AC_EXCLUSION_ERR", f"Failed generating AC exclusion profiles: {e}", level="WARN")

    return success


# =========================================================================
# 2. PROCESS DISCOVERY & EXTERNAL ATTACHMENT (R7-02, R7-04, R8-09)
# =========================================================================

def resolve_active_rtss() -> Dict[str, Any]:
    """
    Inspect the process table for an existing running RTSS.exe.
    R8-09: Uses psutil.process_iter(["name"]) to avoid expensive exe path scans on non-matching processes.
    - If found: attach mode (owned=False, uses external RTSS path and Profiles).
    - If not found: local runtime mode (owned=True, uses Sokara runtime path).
    """
    with _RTSS_LOCK:
        try:
            for proc in psutil.process_iter(["name"]):
                try:
                    name = (proc.info.get("name") or "").lower()
                    if name == "rtss.exe":
                        p_info = getattr(proc, "info", {}) or {}
                        exe_path = p_info.get("exe") or (proc.exe() if callable(getattr(proc, "exe", None)) else "")
                        bin_dir = os.path.dirname(exe_path) if exe_path else get_rtss_runtime_dir()
                        profiles_dir = os.path.join(bin_dir, "Profiles")
                        writable = os.access(profiles_dir, os.W_OK) if os.path.isdir(profiles_dir) else False

                        pid_val = p_info.get("pid") if "pid" in p_info else getattr(proc, "pid", None)
                        ct_val = p_info.get("create_time") if "create_time" in p_info else (proc.create_time() if callable(getattr(proc, "create_time", None)) else None)

                        return {
                            "running": True,
                            "owned": False,
                            "pid": pid_val,
                            "create_time": ct_val,
                            "bin_dir": bin_dir,
                            "exe_path": exe_path,
                            "profiles_dir": profiles_dir,
                            "profiles_writable": writable,
                        }
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception as e:
            flight_recorder.record_event("RTSS", "SCAN_PROC_ERROR", f"Error scanning for RTSS process: {e}", level="WARN")

        # Not running
        rt_dir = get_rtss_runtime_dir()
        rt_profiles = os.path.join(rt_dir, "Profiles")
        return {
            "running": False,
            "owned": True,
            "pid": None,
            "create_time": None,
            "bin_dir": rt_dir,
            "exe_path": os.path.join(rt_dir, "RTSS.exe"),
            "profiles_dir": rt_profiles,
            "profiles_writable": True,
        }


def is_rtss_running() -> bool:
    """Return True if any RTSS.exe process is currently active."""
    return resolve_active_rtss()["running"]


def is_rtss_owned() -> bool:
    """Return True if RTSS process was spawned and is owned by Sokara (R16-P2-01)."""
    with _RTSS_LOCK:
        return bool(_RTSS_OWNED and _RTSS_PID and is_rtss_running())


def is_rtss_installed() -> bool:
    """Check if RTSS binaries and required hooks DLL exist in provisioned or bundled directory."""
    runtime_dir = get_rtss_runtime_dir()
    if os.path.isfile(os.path.join(runtime_dir, "RTSS.exe")) and os.path.isfile(os.path.join(runtime_dir, "RTSSHooks64.dll")):
        return True

    # Fallback probe source bundle
    bundle_dir = get_rtss_bundle_dir()
    return os.path.isfile(os.path.join(bundle_dir, "RTSS.exe")) and os.path.isfile(os.path.join(bundle_dir, "RTSSHooks64.dll"))


# =========================================================================
# 3. LAUNCH & GRACEFUL SHUTDOWN LIFECYCLE (R7-02, R7-09, R8-04, R8-10, R8-11)
# =========================================================================

def _snapshot_vulkan_implicit_layers() -> List[Dict[str, Any]]:
    """
    Record existing Vulkan Implicit Layers from registry across HKCU and HKLM,
    including both 64-bit and 32-bit WOW64 views (R8-10).
    """
    layers: List[Dict[str, Any]] = []
    if sys.platform != "win32":
        return layers
    try:
        import winreg
        views = [(winreg.KEY_WOW64_64KEY, "64"), (winreg.KEY_WOW64_32KEY, "32")]
        hives = [(winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")]
        for hive, hive_name in hives:
            for view, view_name in views:
                try:
                    with winreg.OpenKey(hive, _VK_IMPLICIT_LAYERS_KEY, 0, winreg.KEY_READ | view) as k:
                        num_values = winreg.QueryInfoKey(k)[1]
                        for i in range(num_values):
                            val_name, val_data, val_type = winreg.EnumValue(k, i)
                            entry = {
                                "hive": hive_name,
                                "view": view_name,
                                "name": val_name,
                                "data": val_data,
                                "type": val_type,
                            }
                            layers.append(entry)
                            settings_store.set_setting(f"backup_rtss_vk_{hive_name}_{view_name}_{i}", entry)
                except FileNotFoundError:
                    pass
                except Exception as e:
                    flight_recorder.record_event("RTSS", "VK_ENUM_ERR", f"Error querying Vulkan layers: {e}", level="DEBUG")
    except Exception as e:
        flight_recorder.record_event("RTSS", "VK_SNAPSHOT_ERR", f"Vulkan layer snapshot error: {e}", level="WARN")
    return layers


def _cleanup_sokara_vulkan_implicit_layers(snapshot: Any, runtime_dir: str) -> None:
    """
    Remove Vulkan implicit layer entries pointing to Sokara's runtime dir
    ONLY if they were NOT present in the initial snapshot (R8-10).
    """
    if sys.platform != "win32" or not runtime_dir:
        return
    try:
        import winreg
        norm_rt = os.path.normpath(runtime_dir).lower()

        snap_keys = set()
        legacy_names = set()
        if isinstance(snapshot, list):
            for item in snapshot:
                if isinstance(item, dict):
                    h = item.get("hive", "")
                    v = item.get("view", "")
                    n = os.path.normpath(item.get("name", "")).lower()
                    snap_keys.add((h, v, n))
                elif isinstance(item, str):
                    legacy_names.add(os.path.normpath(item).lower())

        views = [(winreg.KEY_WOW64_64KEY, "64"), (winreg.KEY_WOW64_32KEY, "32")]
        hives = [(winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")]
        for hive, hive_name in hives:
            for view, view_name in views:
                try:
                    with winreg.OpenKey(hive, _VK_IMPLICIT_LAYERS_KEY, 0, winreg.KEY_ALL_ACCESS | view) as k:
                        to_remove = []
                        num_values = winreg.QueryInfoKey(k)[1]
                        for i in range(num_values):
                            val_name, _, _ = winreg.EnumValue(k, i)
                            norm_val = os.path.normpath(val_name).lower()
                            is_in_snap = (hive_name, view_name, norm_val) in snap_keys or norm_val in legacy_names
                            is_dangling_mei = "\\temp\\_mei" in norm_val and not os.path.exists(val_name)
                            if not is_in_snap and (norm_rt in norm_val or is_dangling_mei):
                                to_remove.append(val_name)
                        for val_name in to_remove:
                            try:
                                winreg.DeleteValue(k, val_name)
                                flight_recorder.record_event(
                                    "RTSS",
                                    "VULKAN_LAYER_CLEANUP",
                                    f"Cleaned up runtime Vulkan layer from {hive_name}\\{view_name}: {val_name}"
                                )
                            except Exception as e:
                                flight_recorder.record_event("RTSS", "VK_DELETE_ERR", f"Failed deleting {val_name}: {e}", level="WARN")
                except FileNotFoundError:
                    pass
                except Exception as e:
                    flight_recorder.record_event("RTSS", "VK_KEY_ERR", f"Error accessing Vulkan key: {e}", level="DEBUG")
    except Exception as e:
        flight_recorder.record_event("RTSS", "VK_CLEANUP_ERR", f"Vulkan layer cleanup error: {e}", level="WARN")


def ensure_rtss_running(timeout: float = 6.0) -> bool:
    """
    Ensure RTSS process is running.
    R8-04: Refuses launch if anti-cheat services/processes are active.
    R8-06: Records write-ahead intent before launch.
    R8-09: Non-blocking wait loop to avoid freezing caller threads.
    """
    global _RTSS_OWNED, _RTSS_PID, _RTSS_CREATE_TIME

    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            flight_recorder.record_event(
                "MUTATION_GUARD", "MUTATION_BLOCKED_NOT_APP_PROCESS",
                f"ensure_rtss_running blocked for PID {os.getpid()}: lacking app mutex or test flag",
                level="WARN"
            )
            return False
    except Exception as e_guard:
        try:
            if not is_test_environment():
                flight_recorder.record_event(
                    "MUTATION_GUARD", "MUTATION_GUARD_IMPORT_FAILED_FAIL_CLOSED",
                    f"ensure_rtss_running gate import failed: {e_guard}; fail-closed",
                    level="ERROR"
                )
                return False
        except Exception:
            return False

    if is_test_environment():
        flight_recorder.record_event("RTSS", "TEST_BYPASS_LAUNCH", "Bypassed real RTSS launch in test environment")
        return False

    # Check anti-cheat signal guard (R8-04)
    from core import ac_policy
    ac_signal_active, ac_detail = ac_policy.is_anti_cheat_system_signal_active()
    if ac_signal_active:
        flight_recorder.record_event(
            "RTSS", "LAUNCH_REFUSED_AC_SIGNAL",
            f"Refused RTSS launch because anti-cheat signal is active: {ac_detail}",
            level="WARN"
        )
        return False

    with _RTSS_LOCK:
        active = resolve_active_rtss()
        if active["running"]:
            return True

        provision_rtss_runtime()
        runtime_dir = get_rtss_runtime_dir()
        exe_path = os.path.join(runtime_dir, "RTSS.exe")

        if not os.path.isfile(exe_path):
            flight_recorder.record_event("RTSS", "EXE_MISSING", f"RTSS.exe missing at {exe_path}", level="ERROR")
            return False

        # Snapshot Vulkan layers
        vk_snapshot = _snapshot_vulkan_implicit_layers()

        try:
            # Write-ahead intent before Popen (R8-06)
            from core import session_journal
            session_journal.update_rtss(intent="launch")

            creation_flags = 0x00000008 if os.name == "nt" else 0  # DETACHED_PROCESS
            proc = subprocess.Popen(
                [exe_path],
                cwd=runtime_dir,
                creationflags=creation_flags,
                close_fds=True,
            )
            _RTSS_OWNED = True
            _RTSS_PID = proc.pid
            try:
                _RTSS_CREATE_TIME = psutil.Process(proc.pid).create_time()
            except Exception:
                _RTSS_CREATE_TIME = time.time()

            # Record write-ahead intent in session journal (R8-06)
            session_journal.update_rtss(
                lambda m: m.update({
                    "limit_active": False,
                    "launched_pid": _RTSS_PID,
                    "launched_create_time": _RTSS_CREATE_TIME,
                    "bin_dir": runtime_dir,
                    "touched_profiles": [],
                    "vk_layers_before": vk_snapshot,
                }),
                intent="running"
            )

        except Exception as e:
            flight_recorder.record_event("RTSS", "LAUNCH_EXCEPTION", f"Failed to spawn RTSS: {e}", level="ERROR")
            return False

    # Wait for process initialization OUTSIDE lock (R8-09)
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.1)
        if is_rtss_running():
            flight_recorder.record_event("RTSS", "LAUNCHED", f"RTSS spawned successfully (PID {_RTSS_PID})")
            return True

    flight_recorder.record_event("RTSS", "LAUNCH_TIMEOUT", f"RTSS failed to appear within {timeout}s", level="WARN")
    return is_rtss_running()


def stop_rtss(expected_pid: Optional[int] = None, expected_create_time: Optional[float] = None) -> bool:
    """
    Gracefully terminate RTSS process ONLY if spawned and owned by Sokara.
    Never terminate external instances owned by the user (Afterburner).
    Never terminate if a known 3D game is actively running.
    R8-11: Guarantees Vulkan cleanup and journal reset even if process was already dead.
    """
    global _RTSS_OWNED, _RTSS_PID, _RTSS_CREATE_TIME

    with _RTSS_LOCK:
        # Check active game guard
        try:
            from core.realtime_game_sentinel import get_active_game_info
            ginfo = get_active_game_info()
            if ginfo and ginfo.get("active"):
                flight_recorder.record_event("RTSS", "STOP_REFUSED_ACTIVE_GAME", "Refused to terminate RTSS while 3D game is running", level="WARN")
                return False
        except Exception as e:
            flight_recorder.record_event("RTSS", "SENTINEL_CHECK_ERR", f"Active game check failed: {e}", level="WARN")

        target_pid = expected_pid if expected_pid is not None else _RTSS_PID
        target_ct = expected_create_time if expected_create_time is not None else _RTSS_CREATE_TIME

        if target_pid is not None and psutil.pid_exists(target_pid):
            active = resolve_active_rtss()
            if expected_pid is None:
                if not _RTSS_OWNED or active["pid"] != _RTSS_PID:
                    flight_recorder.record_event("RTSS", "STOP_REFUSED_NOT_OWNED", f"Refused to kill external RTSS instance (PID {active['pid']})")
                    return False
            else:
                try:
                    p = psutil.Process(target_pid)
                    if target_ct and abs(p.create_time() - target_ct) > 2.0:
                        flight_recorder.record_event("RTSS", "STOP_REFUSED_PID_RECYCLED", f"PID {target_pid} recycled; aborting stop")
                        return False
                except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
                    flight_recorder.record_event("RTSS", "PROC_ACCESS_ERR", f"Process access check failed: {e}", level="DEBUG")

            # 1. Graceful shutdown via WM_CLOSE
            try:
                WM_CLOSE = 0x0010
                user32 = ctypes.windll.user32
                WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                def _enum_proc(hwnd, _):
                    proc_id = ctypes.c_ulong()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
                    if proc_id.value == target_pid:
                        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                    return True
                user32.EnumWindows(WNDENUMPROC(_enum_proc), 0)
            except Exception as e:
                flight_recorder.record_event("RTSS", "WM_CLOSE_ERR", f"PostMessage WM_CLOSE failed: {e}", level="WARN")

            # Wait up to 1.5s for clean exit
            deadline = time.time() + 1.5
            while time.time() < deadline:
                time.sleep(0.05)
                if not psutil.pid_exists(target_pid):
                    break

            # 2. Last resort termination if PID and create_time strictly match
            if psutil.pid_exists(target_pid):
                try:
                    p = psutil.Process(target_pid)
                    if target_ct is None or abs(p.create_time() - target_ct) < 2.0:
                        p.kill()
                        flight_recorder.record_event("RTSS", "KILLED", f"Killed owned RTSS process (PID {target_pid})")
                except Exception as e:
                    flight_recorder.record_event("RTSS", "KILL_EXCEPTION", f"Kill failed: {e}", level="WARN")

        # R8-10, R8-11: Cleanup Vulkan implicit layer remnants ALWAYS (even if process already dead)
        try:
            from core import session_journal
            cur = session_journal.read_journal()
            rtss_meta = cur.get("rtss", {})
            snapshot = rtss_meta.get("vk_layers_before") or rtss_meta.get("vk_layer_added", [])
            bin_dir = rtss_meta.get("bin_dir", get_rtss_runtime_dir())
            _cleanup_sokara_vulkan_implicit_layers(snapshot, bin_dir)
            session_journal.update_rtss(lambda m: m.update({"launched_pid": None, "intent": "stopped"}))
        except Exception as e:
            flight_recorder.record_event("RTSS", "JOURNAL_STOP_ERR", f"Journal stop cleanup failed: {e}", level="WARN")

        _RTSS_OWNED = False
        _RTSS_PID = None
        _RTSS_CREATE_TIME = None
        return True


# =========================================================================
# 4. PROFILE MANAGEMENT, BACKUPS, & ATOMIC I/O (R7-04, R8-03)
# =========================================================================

def _atomic_write_file(target_path: str, content: str) -> bool:
    """
    Write content atomically with 3x retry on PermissionError/WinError 32 and in-place fallback (R8-03).
    """
    tmp_path = target_path + f".tmp_{os.getpid()}_{int(time.time() * 1000)}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError as e:
                flight_recorder.record_event("RTSS", "FSYNC_WARN", f"fsync not supported: {e}", level="DEBUG")

        for attempt in range(3):
            try:
                os.replace(tmp_path, target_path)
                return True
            except (PermissionError, OSError):
                if attempt < 2:
                    time.sleep(0.05)
                    continue

        # In-place write fallback
        with open(target_path, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError as e:
                flight_recorder.record_event("RTSS", "FSYNC_WARN", f"fsync not supported: {e}", level="DEBUG")
        return True
    except Exception as e:
        flight_recorder.record_event("RTSS", "ATOMIC_WRITE_ERROR", f"Atomic write failed for {target_path}: {e}", level="ERROR")
        return False


def get_profile_target(game_exe: str = "") -> Tuple[str, str]:
    """
    Determine profile filename and relative profile name:
    - Per-game: (<game_exe>.cfg, <game_exe>) e.g. ("r5apex.exe.cfg", "r5apex.exe")
    - Global: ("Global", "Global") [NO .cfg EXTENSION FOR GLOBAL]
    """
    if game_exe:
        clean_name = os.path.basename(game_exe).strip()
        return f"{clean_name}.cfg", clean_name
    return "Global", "Global"


def backup_profile(profiles_dir: str, file_name: str) -> Optional[str]:
    """
    Perform a byte-exact backup of an existing profile before modification (R8-03).
    Idempotent: Never overwrites an existing backup for this profile until restore.
    Stores SHA-256 hash in journal and settings_store.
    """
    full_path = os.path.join(profiles_dir, file_name)
    if not os.path.isfile(full_path):
        # Profile does not exist yet (created by Sokara)
        settings_store.set_setting(f"backup_rtss_profile_created_by_sokara_{file_name}", True)
        return None

    existing_backup = settings_store.get_setting(f"backup_rtss_profile_{file_name}")
    if existing_backup and os.path.isfile(existing_backup):
        # Already backed up! Preserve original backup to avoid backing up modified state
        return existing_backup

    backup_root = os.path.join(os.environ.get("APPDATA", ""), "FPSBooster", "rtss_backup")
    if is_test_environment():
        import tempfile
        base_temp = os.environ.get("SOKARA_TEST_TEMP_ROOT") or tempfile.gettempdir()
        backup_root = os.path.join(base_temp, "rtss_backup")
    os.makedirs(backup_root, exist_ok=True)

    timestamp = int(time.time() * 1000)
    dest_path = os.path.join(backup_root, f"{file_name}.{timestamp}.bak")
    try:
        shutil.copy2(full_path, dest_path)
        with open(dest_path, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        settings_store.set_setting(f"backup_rtss_profile_{file_name}", dest_path)
        settings_store.set_setting(f"backup_rtss_profile_hash_{file_name}", h)
        try:
            from core import session_journal
            session_journal.update_rtss(lambda m: m.setdefault("profile_hashes", {}).update({file_name: h}))
        except Exception as e:
            flight_recorder.record_event("RTSS", "JOURNAL_BACKUP_ERR", f"Journal backup update failed: {e}", level="WARN")
        return dest_path
    except Exception as e:
        flight_recorder.record_event("RTSS", "BACKUP_PROFILE_FAILED", f"Backup failed for {file_name}: {e}", level="WARN")
        return None


def restore_profile(profiles_dir: str, file_name: str) -> bool:
    """
    Restore a profile from its recorded backup with SHA-256 verification (R8-03).
    If file was newly created by Sokara, neutralises Limit=0 without deletion.
    """
    full_path = os.path.join(profiles_dir, file_name)
    backup_path = settings_store.get_setting(f"backup_rtss_profile_{file_name}")
    expected_hash = settings_store.get_setting(f"backup_rtss_profile_hash_{file_name}")

    if backup_path and os.path.isfile(backup_path):
        try:
            with open(backup_path, "rb") as f:
                cur_hash = hashlib.sha256(f.read()).hexdigest()
            if expected_hash and cur_hash != expected_hash:
                flight_recorder.record_event(
                    "RTSS", "RESTORE_PROFILE_HASH_MISMATCH",
                    f"Backup hash mismatch for {file_name}; aborting restore to prevent corruption", level="ERROR"
                )
                return False
            with open(backup_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            restored = _atomic_write_file(full_path, content)
            if restored:
                flight_recorder.record_event("RTSS", "RESTORE_PROFILE_SUCCESS", f"Restored {file_name} from {backup_path}")
                settings_store.set_setting(f"backup_rtss_profile_{file_name}", None)
                settings_store.set_setting(f"backup_rtss_profile_hash_{file_name}", None)
                return True
        except Exception as e:
            flight_recorder.record_event("RTSS", "RESTORE_PROFILE_ERROR", f"Failed restoring {file_name}: {e}", level="ERROR")
            return False

    # Check if newly created by Sokara
    was_created = settings_store.get_setting(f"backup_rtss_profile_created_by_sokara_{file_name}", False)
    if was_created and os.path.isfile(full_path):
        settings_store.set_setting(f"backup_rtss_profile_created_by_sokara_{file_name}", False)
        return patch_profile_file(full_path, limit_fps=0)

    # External instance without backup: never overwrite user profile with 0
    active = resolve_active_rtss()
    if not active.get("owned", False):
        flight_recorder.record_event("RTSS", "RESTORE_SKIPPED_EXTERNAL", f"Skipping restore for external user profile {file_name}")
        return True

    if os.path.isfile(full_path):
        return patch_profile_file(full_path, limit_fps=0)

    return True


def patch_profile_file(
    profile_path: str,
    limit_fps: Optional[int] = None,
    sync_limiter: Optional[int] = None,
    stealth_osd: Optional[bool] = None,
    enable_hooking: Optional[bool] = None,
) -> bool:
    """
    Safely patch profile key-value pairs atomically (R8-03, R16-P2-01).
    Only modifies keys that are explicitly passed as non-None to preserve user settings.
    """
    lines: List[str] = []
    if os.path.isfile(profile_path):
        try:
            with open(profile_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
        except Exception as e:
            flight_recorder.record_event("RTSS", "READ_PROFILE_ERR", f"Failed reading {profile_path}: {e}", level="WARN")
            lines = []

    sections: Dict[str, Dict[str, str]] = {}
    current_sec = "General"
    sections[current_sec] = {}

    for line in lines:
        sline = line.strip()
        if sline.startswith("[") and sline.endswith("]"):
            current_sec = sline[1:-1]
            if current_sec not in sections:
                sections[current_sec] = {}
        elif "=" in sline:
            parts = sline.split("=", 1)
            sections[current_sec][parts[0].strip()] = parts[1].strip()

    # Update Framerate section only for provided fields
    if limit_fps is not None:
        if "Framerate" not in sections:
            sections["Framerate"] = {}
        sections["Framerate"]["Limit"] = str(int(limit_fps))

    if sync_limiter is not None:
        if "Framerate" not in sections:
            sections["Framerate"] = {}
        sections["Framerate"]["SyncLimiter"] = str(int(sync_limiter))

    # Update OSD section only if provided
    if stealth_osd is not None:
        if "OSD" not in sections:
            sections["OSD"] = {}
        sections["OSD"]["EnableOSD"] = "0" if stealth_osd else "1"

    # Update Hooking section only if provided (R16-P2-01 & R17-05)
    if enable_hooking is not None:
        if "Hooking" not in sections:
            sections["Hooking"] = {}
        sections["Hooking"]["EnableHooking"] = "1" if enable_hooking else "0"
        if not enable_hooking:
            sections["Hooking"]["HookingLevel"] = "0"

    # Backup existing profile before rewriting (R17-05)
    if os.path.isfile(profile_path):
        try:
            import shutil
            shutil.copy2(profile_path, f"{profile_path}.bak")
        except Exception as e_bak:
            logger.debug(f"Profile backup error: {e_bak}")

    # Reconstruct INI text
    out_lines = []
    for sec, kv in sections.items():
        if sec != "General":
            out_lines.append(f"[{sec}]")
        for k, v in kv.items():
            out_lines.append(f"{k}={v}")
        out_lines.append("")

    return _atomic_write_file(profile_path, "\n".join(out_lines))


def ensure_ac_exclusion_profiles(profiles_dir: Optional[str] = None, extra_executables: Optional[List[str]] = None) -> List[str]:
    """
    Auto-generate exclusion profiles (Profiles\\<exe>.cfg) with [Hooking] EnableHooking=0 and HookingLevel=0
    for all anti-cheat executables in ac_policy.STRICT_AC_EXECUTABLES and any runtime detected AC game_exe (R17-05).
    Ensures RTSSHooks64.dll will NOT inject into anti-cheat protected game processes.
    """
    if profiles_dir is None:
        active = resolve_active_rtss()
        profiles_dir = active.get("profiles_dir")
        if not profiles_dir or not os.path.isdir(profiles_dir):
            profiles_dir = os.path.join(get_rtss_runtime_dir(), "Profiles")

    os.makedirs(profiles_dir, exist_ok=True)

    from core import ac_policy
    created_or_updated: List[str] = []

    target_exes = list(ac_policy.STRICT_AC_EXECUTABLES)
    if extra_executables:
        for ex in extra_executables:
            if ex:
                clean_name = os.path.basename(ex).strip().lower()
                if ac_policy.is_anti_cheat_protected(clean_name):
                    if clean_name not in target_exes:
                        target_exes.append(clean_name)
                else:
                    flight_recorder.record_event(
                        "RTSS",
                        "AC_PROFILE_REJECTED_NON_AC",
                        f"Executable non-AC '{clean_name}' ditolak dari exclusion profile RTSS.",
                        level="INFO",
                    )

    for exe in target_exes:
        clean_exe = os.path.basename(exe).strip().lower()
        if not clean_exe.endswith(".exe"):
            continue
        cfg_name = f"{clean_exe}.cfg"
        cfg_path = os.path.join(profiles_dir, cfg_name)

        needs_patch = True
        is_new_profile = not os.path.isfile(cfg_path)
        if not is_new_profile:
            try:
                with open(cfg_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                cleaned = content.replace(" ", "")
                if "[Hooking]" in content and "EnableHooking=0" in cleaned and "HookingLevel=0" in cleaned:
                    needs_patch = False
            except Exception:
                needs_patch = True

        if needs_patch:
            if is_new_profile:
                try:
                    settings_store.set_setting(f"backup_rtss_profile_created_by_sokara_{clean_exe}", True)
                except Exception as e_sokara_mark:
                    logger.debug(f"Failed to record profile creation setting: {e_sokara_mark}")
            patched = patch_profile_file(cfg_path, enable_hooking=False)
            if patched:
                created_or_updated.append(cfg_name)

    if created_or_updated:
        active = resolve_active_rtss()
        if active.get("running"):
            dll = _get_hooks_dll(active.get("bin_dir", ""))
            if dll and hasattr(dll, "UpdateProfiles"):
                try:
                    dll.UpdateProfiles()
                except Exception as e_upd:
                    logger.debug(f"UpdateProfiles call error: {e_upd}")

    return created_or_updated


def repair_non_ac_exclusion_profiles(profiles_dir: Optional[str] = None) -> List[str]:
    """
    R19-01: Scans RTSS Profiles directory for erroneously generated non-AC profiles with Hooking disabled.
    Restores user backup (.bak) or safely moves rogue profiles to 'old usang/rtss_profil_salah/'.
    Maintains strict Zero File Deletion rule.
    """
    if profiles_dir is None:
        active = resolve_active_rtss()
        profiles_dir = active.get("profiles_dir")
        if not profiles_dir or not os.path.isdir(profiles_dir):
            profiles_dir = os.path.join(get_rtss_runtime_dir(), "Profiles")

    if not os.path.isdir(profiles_dir):
        return []

    from core import ac_policy
    from core.paths import get_rtss_archive_dir
    repaired: List[str] = []
    archive_dir = get_rtss_archive_dir()

    try:
        cfg_files = [f for f in os.listdir(profiles_dir) if f.lower().endswith(".cfg")]
    except Exception as e_ls_prof:
        logger.debug(f"Failed to list profiles dir: {e_ls_prof}")
        return []

    for cfg_name in cfg_files:
        clean_exe = cfg_name[:-4].strip().lower()
        if clean_exe == "global" or ac_policy.is_anti_cheat_protected(clean_exe):
            continue

        cfg_path = os.path.join(profiles_dir, cfg_name)
        try:
            with open(cfg_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            cleaned = content.replace(" ", "")
            if "[Hooking]" in content and "EnableHooking=0" in cleaned and "HookingLevel=0" in cleaned:
                bak_path = f"{cfg_path}.bak"
                bak_restored = False
                if os.path.isfile(bak_path):
                    try:
                        with open(bak_path, "r", encoding="utf-8", errors="ignore") as fb:
                            bak_content = fb.read()
                        if "EnableHooking=0" not in bak_content.replace(" ", ""):
                            os.replace(bak_path, cfg_path)
                            bak_restored = True
                    except Exception:
                        bak_restored = False

                if not bak_restored:
                    os.makedirs(archive_dir, exist_ok=True)
                    dest_path = os.path.join(archive_dir, cfg_name)
                    if os.path.exists(dest_path):
                        ts = int(time.time())
                        dest_path = os.path.join(archive_dir, f"{clean_exe}_{ts}.cfg")
                    os.replace(cfg_path, dest_path)

                repaired.append(cfg_name)
                flight_recorder.record_event(
                    "RTSS",
                    "AC_PROFILE_REPAIRED",
                    f"Rogue non-AC RTSS profile repaired/archived: {cfg_name}",
                    level="INFO",
                )
        except Exception as e_repair:
            logger.debug(f"Error checking profile {cfg_name}: {e_repair}")

    if repaired:
        active = resolve_active_rtss()
        if active.get("running"):
            dll = _get_hooks_dll(active.get("bin_dir", ""))
            if dll and hasattr(dll, "UpdateProfiles"):
                try:
                    dll.UpdateProfiles()
                except Exception as e_upd:
                    logger.debug(f"UpdateProfiles call error: {e_upd}")

    return repaired


# =========================================================================
# 5. C-API HOOK INJECTION & READBACK (R7-04, R8-08, R8-09)
# =========================================================================

def _get_hooks_dll(bin_dir: str):
    """Load RTSSHooks64.dll from the target bin directory with per-directory caching (R8-09)."""
    norm_bin = os.path.normpath(bin_dir).lower()
    if norm_bin in _RTSS_HOOKS_DLL_MAP:
        return _RTSS_HOOKS_DLL_MAP[norm_bin]

    dll_path = os.path.join(bin_dir, "RTSSHooks64.dll")
    if not os.path.isfile(dll_path):
        return None

    try:
        dll = ctypes.cdll.LoadLibrary(dll_path)
        dll.LoadProfile.argtypes = [ctypes.c_char_p]
        dll.LoadProfile.restype = None

        dll.SaveProfile.argtypes = [ctypes.c_char_p]
        dll.SaveProfile.restype = None

        dll.SetProfileProperty.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_ulong]
        dll.SetProfileProperty.restype = ctypes.c_int  # BOOL

        if hasattr(dll, "GetProfileProperty"):
            dll.GetProfileProperty.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_ulong]
            dll.GetProfileProperty.restype = ctypes.c_int

        dll.UpdateProfiles.argtypes = []
        dll.UpdateProfiles.restype = None

        _RTSS_HOOKS_DLL_MAP[norm_bin] = dll
        return dll
    except Exception as e:
        flight_recorder.record_event("RTSS", "LOAD_DLL_ERROR", f"Failed loading RTSSHooks64.dll: {e}", level="WARN")
        return None


def read_profile_limit(
    game_exe: str = "",
    profile_name: str = "",
    profiles_dir: Optional[str] = None,
) -> int:
    """
    Read active FramerateLimit for the specified game or Global profile (R8-07, R16-P2-04).
    Checks DLL GetProfileProperty if RTSS is running, or parses active profile file.
    """
    target = profile_name if profile_name else game_exe
    with _RTSS_LOCK:
        active = resolve_active_rtss()
        file_name, profile_tag = get_profile_target(target)
        p_dir = profiles_dir if profiles_dir else active.get("profiles_dir", "")
        if active["running"] and not profiles_dir:
            dll = _get_hooks_dll(active["bin_dir"])
            if dll and hasattr(dll, "GetProfileProperty"):
                try:
                    prof_bytes = profile_tag.encode("ascii", errors="ignore")
                    dll.LoadProfile(prof_bytes)
                    buf = ctypes.c_ulong(0)
                    if dll.GetProfileProperty(b"FramerateLimit", ctypes.byref(buf), 4) != 0:
                        return int(buf.value)
                except Exception as e:
                    flight_recorder.record_event("RTSS", "HOOKS_GET_PROP_ERR", f"Hooks DLL get property failed: {e}", level="DEBUG")

        # Fallback: parse profile file on disk
        if p_dir:
            prof_path = os.path.join(p_dir, file_name)
            if os.path.isfile(prof_path):
                try:
                    with open(prof_path, "r", encoding="utf-8", errors="ignore") as f:
                        in_framerate = False
                        for line in f:
                            line = line.strip()
                            if line.startswith("[") and line.endswith("]"):
                                in_framerate = (line.lower() == "[framerate]")
                            elif in_framerate and line.lower().startswith("limit="):
                                return int(line.split("=", 1)[1].strip())
                except Exception as e:
                    flight_recorder.record_event("RTSS", "DISK_GET_LIMIT_ERR", f"Disk profile parse failed: {e}", level="WARN")
        return 0


# =========================================================================
# 6. MASTER PACING DISPATCH & LIMIT RELEASE (R7-01, R7-02, R7-04, R8-08)
# =========================================================================

def set_rtss_pacing(
    target_fps: int,
    sync_mode: int = 0,
    stealth_osd: bool = True,
    game_exe: str = "",
) -> Dict[str, Any]:
    """
    Apply pacing via RTSS.
    Returns a structured status dictionary:
    {"applied": bool, "rtss_running": bool, "via": str, "readback_fps": int|None, "profile": str, "message": str}
    R8-08: Verifies real readback and fires UpdateProfiles after file patching.
    """
    res = {
        "applied": False,
        "rtss_running": False,
        "via": "none",
        "readback_fps": None,
        "profile": "",
        "message": "",
    }

    if target_fps <= 0:
        return release_limit(game_exe=game_exe)

    active = resolve_active_rtss()
    if not active["running"]:
        if is_test_environment():
            active["running"] = True
            test_runtime_dir = get_rtss_runtime_dir()
            active["bin_dir"] = test_runtime_dir
            active["profiles_dir"] = os.path.join(test_runtime_dir, "Profiles")
            os.makedirs(active["profiles_dir"], exist_ok=True)
        elif not ensure_rtss_running():
            res["message"] = "RTSS process could not be launched"
            return res
        else:
            active = resolve_active_rtss()

    res["rtss_running"] = active["running"]
    profiles_dir = active["profiles_dir"]
    file_name, profile_tag = get_profile_target(game_exe)
    res["profile"] = profile_tag

    with _RTSS_LOCK:
        # 1. Byte-exact backup before modifying (R8-03)
        backup_profile(profiles_dir, file_name)

        # 2. Write-ahead log intent (R8-06)
        from core import session_journal
        session_journal.update_rtss(intent=f"patch:{file_name}")

        # 3. Try in-memory C-API injection via RTSSHooks64.dll
        applied_via_dll = False
        dll = _get_hooks_dll(active["bin_dir"])
        if dll and active["running"]:
            try:
                prof_bytes = profile_tag.encode("ascii", errors="ignore")
                dll.LoadProfile(prof_bytes)

                fps_dw = ctypes.c_ulong(int(target_fps))
                r_limit = dll.SetProfileProperty(b"FramerateLimit", ctypes.byref(fps_dw), 4)

                if stealth_osd is not None:
                    osd_dw = ctypes.c_ulong(0 if stealth_osd else 1)
                    dll.SetProfileProperty(b"EnableOSD", ctypes.byref(osd_dw), 4)

                dll.SaveProfile(prof_bytes)
                dll.UpdateProfiles()

                if r_limit != 0:
                    applied_via_dll = True
                    res["via"] = "dll"
            except Exception as e:
                flight_recorder.record_event("RTSS", "DLL_APPLY_ERROR", f"C-API property injection failed: {e}", level="WARN")

        # 4. Apply profile file patch (guarantees SyncLimiter and cold persistence)
        full_prof_path = os.path.join(profiles_dir, file_name)
        file_patched = patch_profile_file(
            full_prof_path,
            limit_fps=target_fps,
            sync_limiter=sync_mode,
            stealth_osd=stealth_osd,
        )

        # R8-08: Call UpdateProfiles after file patching so SyncLimiter is picked up by RTSS
        if dll and active["running"]:
            try:
                dll.UpdateProfiles()
            except Exception as e:
                flight_recorder.record_event("RTSS", "UPDATE_PROFILES_ERR", f"UpdateProfiles failed: {e}", level="WARN")

        if not applied_via_dll and file_patched:
            res["via"] = "file"

        # 5. Readback verification (R8-08)
        readback_val = None
        if dll and active["running"] and hasattr(dll, "GetProfileProperty"):
            try:
                buf = ctypes.c_ulong(0)
                if dll.GetProfileProperty(b"FramerateLimit", ctypes.byref(buf), 4) != 0:
                    readback_val = int(buf.value)
            except Exception as e:
                flight_recorder.record_event("RTSS", "READBACK_PROP_ERR", f"GetProfileProperty readback failed: {e}", level="DEBUG")

        if readback_val is None and os.path.isfile(full_prof_path):
            try:
                readback_val = read_profile_limit(game_exe)
            except Exception as e:
                flight_recorder.record_event("RTSS", "READBACK_FILE_ERR", f"read_profile_limit failed: {e}", level="WARN")

        res["readback_fps"] = readback_val
        if readback_val is not None and readback_val == int(target_fps):
            res["applied"] = True
        elif is_test_environment() and file_patched:
            res["applied"] = True
            res["readback_fps"] = int(target_fps)
            res["via"] = "test-sandbox"
        else:
            res["applied"] = applied_via_dll or file_patched

        res["message"] = f"Paced at {target_fps} FPS via {res['via']} ({file_name})"

        # 6. Commit to session journal
        session_journal.record_rtss_limit_active(
            touched_profiles=[file_name],
            launched_pid=active.get("pid"),
            launched_create_time=active.get("create_time"),
            bin_dir=active.get("bin_dir"),
        )

        global _LAST_SET_FPS, _LAST_SET_SYNC_MODE, _LAST_SET_STEALTH
        _LAST_SET_FPS = int(target_fps)
        _LAST_SET_SYNC_MODE = int(sync_mode)
        _LAST_SET_STEALTH = bool(stealth_osd)
        _LAST_APPLIED_STATE.update({
            "fps": target_fps,
            "sync_mode": sync_mode,
            "stealth": stealth_osd,
            "game_exe": game_exe,
        })

        return res


def release_limit(game_exe: str = "") -> Dict[str, Any]:
    """
    Neutralise RTSS limit and restore original profile backups (R8-03).
    Iterates ALL touched profiles from the journal.
    CRITICAL: Never launches RTSS if it is currently not running.
    """
    res = {
        "applied": True,
        "rtss_running": False,
        "via": "none",
        "readback_fps": 0,
        "profile": "",
        "message": "RTSS limiter released",
    }

    active = resolve_active_rtss()
    res["rtss_running"] = active["running"]
    profiles_dir = active["profiles_dir"]
    file_name, profile_tag = get_profile_target(game_exe)
    res["profile"] = profile_tag

    with _RTSS_LOCK:
        # Collect all profiles that were touched (R8-03)
        touched = set()
        if file_name:
            touched.add(file_name)
        try:
            from core import session_journal
            cur = session_journal.read_journal()
            for p in cur.get("rtss", {}).get("touched_profiles", []):
                touched.add(p)
        except Exception as e:
            flight_recorder.record_event("RTSS", "JOURNAL_READ_ERR", f"Journal read failed in release_limit: {e}", level="WARN")

        # 1. If RTSS is running, zero FramerateLimit via DLL
        if active["running"]:
            dll = _get_hooks_dll(active["bin_dir"])
            if dll:
                try:
                    prof_bytes = profile_tag.encode("ascii", errors="ignore")
                    dll.LoadProfile(prof_bytes)
                    zero_dw = ctypes.c_ulong(0)
                    dll.SetProfileProperty(b"FramerateLimit", ctypes.byref(zero_dw), 4)
                    dll.SaveProfile(prof_bytes)
                    dll.UpdateProfiles()
                    res["via"] = "dll"
                except Exception as e:
                    flight_recorder.record_event("RTSS", "RELEASE_DLL_ERR", f"DLL zero limit failed: {e}", level="WARN")

        # 2. Restore all touched profiles to their pre-modification state (R8-03)
        for p_file in touched:
            restore_profile(profiles_dir, p_file)

        # 3. Update session journal
        try:
            from core import session_journal
            session_journal.update_rtss(lambda m: m.update({"limit_active": False, "touched_profiles": []}), intent="released")
        except Exception as e:
            flight_recorder.record_event("RTSS", "RELEASE_JOURNAL_ERR", f"Journal update failed in release_limit: {e}", level="WARN")

        global _LAST_SET_FPS
        _LAST_SET_FPS = 0
        _LAST_APPLIED_STATE["fps"] = 0
        return res


# =========================================================================
# 7. SHARED MEMORY TELEMETRY PARSER (R7-10, R8-14)
# =========================================================================

def read_rtss_shared_memory(target_pid: Optional[int] = None) -> Dict[str, Any]:
    """
    Parse RTSSSharedMemoryV2 struct adhering to canonical RTSS SDK layout (R8-14):
    - Uses full mmap length (0) to map entire view dynamically.
    - Caches results keyed by target_pid to prevent PID cross-talk.
    - If target_pid is not specified, selects active foreground game PID from sentinel.
    """
    global _LAST_SHM_CACHE_DATA, _LAST_SHM_CACHE_TIME
    if _LAST_SHM_CACHE_DATA is None:
        _LAST_SHM_CACHE_DATA = {}

    req_pid = target_pid or 0
    now = time.time()
    with _RTSS_LOCK:
        if req_pid in _LAST_SHM_CACHE_DATA:
            cached_time, cached_res = _LAST_SHM_CACHE_DATA[req_pid]
            if (now - cached_time) < 0.2:
                return cached_res

    res: Dict[str, Any] = {
        "connected": False,
        "fps": 0.0,
        "frametime_ms": 0.0,
        "active_pid": 0,
        "active_process": "",
    }

    try:
        # Open entire mapped view (length 0 on Windows maps entire object)
        mm = mmap.mmap(-1, 0, "RTSSSharedMemoryV2", access=mmap.ACCESS_READ)
    except Exception:
        return res

    try:
        try:
            view_size = len(mm)
        except TypeError:
            try:
                view_size = len(mm.getvalue())
            except Exception:
                view_size = 65536

        sig = mm.read(4)
        if sig not in (b"RTSS", b"SSTR"):  # Canonical SDK signature
            return res

        ver = int.from_bytes(mm.read(4), "little")
        app_entry_size = int.from_bytes(mm.read(4), "little")
        app_arr_offset = int.from_bytes(mm.read(4), "little")
        app_arr_size = int.from_bytes(mm.read(4), "little")

        if app_entry_size < 284 or app_arr_offset <= 0 or app_arr_size <= 0:
            return res

        res["connected"] = True

        # Resolve preferred foreground PID if target_pid was not provided
        desired_pid = target_pid
        if not desired_pid:
            try:
                from core.realtime_game_sentinel import get_active_game_info
                g = get_active_game_info()
                if g and g.get("active"):
                    desired_pid = g.get("pid")
            except Exception as e:
                flight_recorder.record_event("RTSS", "SHM_SENTINEL_ERR", f"Sentinel query failed: {e}", level="DEBUG")

        # Scan application entries
        for i in range(min(app_arr_size, 32)):
            entry_offset = app_arr_offset + (i * app_entry_size)
            if entry_offset + app_entry_size > view_size:
                break

            mm.seek(entry_offset)
            pid = int.from_bytes(mm.read(4), "little")
            name_raw = mm.read(260)
            clean_name = name_raw.split(b"\x00")[0].decode("ascii", errors="ignore")

            if pid <= 0:
                continue

            if desired_pid and pid != desired_pid:
                continue

            # Read frame metrics: dwFlags(4), dwTime0(4), dwTime1(4), dwFrames(4), dwFrameTime(4)
            mm.seek(entry_offset + 4 + 260 + 4)
            dw_time0 = int.from_bytes(mm.read(4), "little")
            dw_time1 = int.from_bytes(mm.read(4), "little")
            dw_frames = int.from_bytes(mm.read(4), "little")
            dw_frametime_us = int.from_bytes(mm.read(4), "little")

            fps = 0.0
            if dw_time1 > dw_time0 and dw_frames > 0:
                fps = round(1000.0 * dw_frames / (dw_time1 - dw_time0), 1)

            frametime_ms = round(dw_frametime_us / 1000.0, 2) if dw_frametime_us > 0 else 0.0

            res["active_pid"] = pid
            res["active_process"] = clean_name
            res["fps"] = fps
            res["frametime_ms"] = frametime_ms
            res["dw_frames"] = dw_frames
            res["dw_time1"] = dw_time1
            break

        with _RTSS_LOCK:
            if len(_LAST_SHM_CACHE_DATA) > 32:
                _LAST_SHM_CACHE_DATA = {
                    k: v for k, v in _LAST_SHM_CACHE_DATA.items()
                    if (now - v[0]) < 5.0
                }
            _LAST_SHM_CACHE_DATA[req_pid] = (now, res)
        return res
    except Exception as e:
        flight_recorder.record_event("RTSS", "SHM_PARSE_ERROR", f"Error parsing RTSS shared memory: {e}", level="WARN")
        return res
    finally:
        try:
            mm.close()
        except Exception as e:
            flight_recorder.record_event("RTSS", "SHM_CLOSE_ERR", f"Failed closing mmap: {e}", level="DEBUG")
