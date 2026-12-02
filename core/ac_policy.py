"""
core/ac_policy.py
Anti-Cheat Protection & Enforcement Policy for Sokara Boost Radeon.
Enforces Round 8 Audit Rules (R8-01, R8-04, R8-15):
- Automatically identifies protected game titles with kernel-level or strict anti-cheat drivers
  (Vanguard, Easy Anti-Cheat, BattlEye, EA Javelin, Tencent ACE, Ricochet, GameGuard, VAC)
- Mandates driver-level AMD FRTC fallback to eliminate hook injection risks.
- Provides heuristic directory/parent inspection for anti-cheat markers.
- System service and driver signal liveness detection before any RTSS launch attempt.
- Exact-match mapping to avoid substring false positives (e.g., vscode.exe, rustdesk.exe).
"""

import os
import re
import sys
from typing import Dict, Any, List, Set, Optional, Tuple
import psutil
from core import flight_recorder

# Strict Anti-Cheat Executables and Protected Process Signatures (exact lowercase filenames)
STRICT_AC_EXECUTABLES: Set[str] = {
    # Riot Vanguard
    "valorant.exe",
    "valorant-win64-shipping.exe",
    "vgc.exe",
    "vgtray.exe",
    "leagueclient.exe",
    "leagueclientux.exe",
    "league of legends.exe",

    # Easy Anti-Cheat (EAC)
    "easyanticheat.exe",
    "easyanticheat_eos.exe",
    "easyanticheat_x64.exe",
    "easyanticheat_setup.exe",
    "eac_server.exe",
    "fortniteclient-win64-shipping.exe",
    "apex.exe",
    "r5apex.exe",
    "rustclient.exe",
    "deadbydaylight-win64-shipping.exe",
    "warframe.x64.exe",
    "huntgame.exe",
    "eldenring.exe",
    "armoredcore6.exe",

    # BattlEye
    "battleye.exe",
    "beservice.exe",
    "beservice_x64.exe",
    "bedaisy.sys",
    "rainbowsix.exe",
    "rainbowsix_vulkan.exe",
    "destiny2.exe",
    "dayz_x64.exe",
    "tarkov.exe",
    "escapefromtarkov.exe",
    "pubg.exe",
    "tslgame.exe",
    "arma3_x64.exe",

    # EA Anti-Cheat (Javelin)
    "eaanticheat.gameservice.exe",
    "eaanticheat.gameservice.launcher.exe",
    "bf2042.exe",
    "bf2042-win64-shipping.exe",
    "bf6.exe",
    "bf6-win64-shipping.exe",
    "fc24.exe",
    "fc25.exe",
    "fifa23.exe",

    # Activision Ricochet
    "cod.exe",
    "cod2024.exe",
    "callofduty.exe",
    "warzone.exe",

    # Tencent ACE / Anti-Cheat Expert
    "deltaforce.exe",
    "deltaforceclient-win64-shipping.exe",
    "dfclient.exe",
    "ace-base.exe",
    "ace-guard.exe",
    "anticheat_expert.exe",
    "sguard.exe",
    "sguard64.exe",

    # nProtect GameGuard
    "helldivers2.exe",
    "gameguard.des",
    "gamemon.des",
    "gamemon64.des",

    # Valve Anti-Cheat (VAC)
    "cs2.exe",
    "dota2.exe",
    "tf_win64.exe",

    # Additional Modern Competitive Titles (R11-07 Hardened)
    "thefinals.exe",
    "discovery.exe",
    "naraka.exe",
    "narakabladepoint.exe",
    "deadbydaylight.exe",
    "marvelrivals.exe",
    "marvelrivals-win64-shipping.exe",
    "arenabreakoutinfinite.exe",
    "abi.exe",

    # Roblox Byfron / Hyperion
    "robloxplayerbeta.exe",
    "roblox.exe",
}

# Substring triggers for detecting anti-cheat wrappers
STRICT_AC_PATTERNS = [
    re.compile(r"^easyanticheat.*\.exe$", re.IGNORECASE),
    re.compile(r"^battleye.*\.exe$", re.IGNORECASE),
    re.compile(r"^eaanticheat.*\.exe$", re.IGNORECASE),
    re.compile(r"^bedaisy.*$", re.IGNORECASE),
]

# Exact mapping for known game executables to provider name (avoids substring hazards)
EXACT_PROVIDER_MAP: Dict[str, str] = {
    "valorant.exe": "Riot Vanguard",
    "valorant-win64-shipping.exe": "Riot Vanguard",
    "vgc.exe": "Riot Vanguard",
    "vgtray.exe": "Riot Vanguard",
    "leagueclient.exe": "Riot Vanguard",
    "leagueclientux.exe": "Riot Vanguard",
    "league of legends.exe": "Riot Vanguard",

    "easyanticheat.exe": "Easy Anti-Cheat",
    "easyanticheat_eos.exe": "Easy Anti-Cheat",
    "easyanticheat_x64.exe": "Easy Anti-Cheat",
    "easyanticheat_setup.exe": "Easy Anti-Cheat",
    "fortniteclient-win64-shipping.exe": "Easy Anti-Cheat",
    "apex.exe": "Easy Anti-Cheat",
    "r5apex.exe": "Easy Anti-Cheat",
    "rustclient.exe": "Easy Anti-Cheat",
    "deadbydaylight-win64-shipping.exe": "Easy Anti-Cheat",
    "thefinalsc-win64-shipping.exe": "Easy Anti-Cheat",
    "warframe.x64.exe": "Easy Anti-Cheat",
    "huntgame.exe": "Easy Anti-Cheat",
    "eldenring.exe": "Easy Anti-Cheat",
    "armoredcore6.exe": "Easy Anti-Cheat",

    "battleye.exe": "BattlEye",
    "beservice.exe": "BattlEye",
    "beservice_x64.exe": "BattlEye",
    "rainbowsix.exe": "BattlEye",
    "rainbowsix_vulkan.exe": "BattlEye",
    "destiny2.exe": "BattlEye",
    "dayz_x64.exe": "BattlEye",
    "tarkov.exe": "BattlEye",
    "escapefromtarkov.exe": "BattlEye",
    "pubg.exe": "BattlEye",
    "tslgame.exe": "BattlEye",
    "arma3_x64.exe": "BattlEye",

    "eaanticheat.gameservice.exe": "EA Anti-Cheat (Javelin)",
    "eaanticheat.gameservice.launcher.exe": "EA Anti-Cheat (Javelin)",
    "bf2042.exe": "EA Anti-Cheat (Javelin)",
    "bf2042-win64-shipping.exe": "EA Anti-Cheat (Javelin)",
    "bf6.exe": "EA Anti-Cheat (Javelin)",
    "bf6-win64-shipping.exe": "EA Anti-Cheat (Javelin)",
    "fc24.exe": "EA Anti-Cheat (Javelin)",
    "fc25.exe": "EA Anti-Cheat (Javelin)",
    "fifa23.exe": "EA Anti-Cheat (Javelin)",

    "cod.exe": "Activision Ricochet",
    "cod2024.exe": "Activision Ricochet",
    "callofduty.exe": "Activision Ricochet",
    "warzone.exe": "Activision Ricochet",

    "deltaforce.exe": "Anti-Cheat Expert (ACE)",
    "deltaforceclient-win64-shipping.exe": "Anti-Cheat Expert (ACE)",
    "dfclient.exe": "Anti-Cheat Expert (ACE)",
    "ace-base.exe": "Anti-Cheat Expert (ACE)",
    "ace-guard.exe": "Anti-Cheat Expert (ACE)",
    "anticheat_expert.exe": "Anti-Cheat Expert (ACE)",

    "helldivers2.exe": "nProtect GameGuard",
    "gameguard.des": "nProtect GameGuard",

    "cs2.exe": "Valve Anti-Cheat (VAC)",
    "dota2.exe": "Valve Anti-Cheat (VAC)",
    "tf_win64.exe": "Valve Anti-Cheat (VAC)",

    "robloxplayerbeta.exe": "Byfron (Hyperion)",
    "roblox.exe": "Byfron (Hyperion)",
    "thefinals.exe": "Easy Anti-Cheat",
    "thefinalsc-win64-shipping.exe": "Easy Anti-Cheat",
    "discovery.exe": "Easy Anti-Cheat",
    "naraka.exe": "Anti-Cheat Expert (ACE)",
    "narakabladepoint.exe": "Anti-Cheat Expert (ACE)",
    "marvelrivals.exe": "Anti-Cheat Expert (ACE)",
    "marvelrivals-win64-shipping.exe": "Anti-Cheat Expert (ACE)",
    "arenabreakoutinfinite.exe": "Anti-Cheat Expert (ACE)",
    "abi.exe": "Anti-Cheat Expert (ACE)",
}

# Known anti-cheat services and background process names
AC_SERVICES = {"vgc", "vgk", "easyanticheat", "easyanticheat_eos", "beservice", "eaanticheatservice"}
AC_PROCESS_NAMES = {
    "vgc.exe", "vgtray.exe", "easyanticheat.exe", "easyanticheat_eos.exe",
    "beservice.exe", "beservice_x64.exe", "eaanticheat.gameservice.exe",
    "ace-base.exe", "ace-guard.exe",
}


def check_directory_ac_markers(executable_path: str) -> bool:
    """
    Inspect executable's parent and grandparent directory for anti-cheat marker files or directories.
    Catches unknown Shipping binaries or third-party launchers (R8-04).
    """
    if not executable_path or not os.path.isabs(executable_path):
        return False

    markers = {
        "easyanticheat", "easyanticheat_eos.exe", "easyanticheat_x64.dll",
        "battleye", "beservice.exe", "beservice_x64.exe", "bedaisy.sys",
        "vgc", "vgk.sys", "eaanticheat", "eaanticheat.gameservice.exe",
        "anticheat", "anti-cheat", "ace", "gameguard"
    }

    try:
        cur_dir = os.path.dirname(executable_path)
        for _ in range(2):  # check dir and parent dir
            if not cur_dir or not os.path.isdir(cur_dir):
                break
            try:
                entries = [e.lower() for e in os.listdir(cur_dir)]
                for marker in markers:
                    if marker in entries or any(marker in e for e in entries):
                        return True
            except (OSError, PermissionError) as e:
                flight_recorder.record_event("AC_POLICY", "DIR_SCAN_ACCESS", f"Skipping {cur_dir}: {e}", level="DEBUG")
            parent = os.path.dirname(cur_dir)
            if parent == cur_dir:
                break
            cur_dir = parent
    except Exception as e:
        flight_recorder.record_event("AC_POLICY", "DIR_MARKER_ERR", f"Directory scan error: {e}", level="WARN")
    return False


def is_anti_cheat_protected(game_exe: str, profile_override: bool = False) -> bool:
    """
    Check if a given executable is governed by a strict anti-cheat policy.
    Returns True if the title requires native driver limiting (AMD FRTC)
    to prevent hook injection risks, unless explicitly overridden by user.
    """
    if profile_override:
        return False

    if not game_exe:
        return False

    clean_name = os.path.basename(game_exe).strip().lower()

    # Exact filename match
    if clean_name in STRICT_AC_EXECUTABLES:
        return True

    # Regex patterns
    for pat in STRICT_AC_PATTERNS:
        if pat.match(clean_name):
            return True

    # Heuristic directory marker check if absolute path provided
    if os.path.isabs(game_exe) and check_directory_ac_markers(game_exe):
        return True

    return False


def get_anti_cheat_provider(game_exe: str) -> Optional[str]:
    """
    Identify the specific anti-cheat suite governing this executable.
    Uses exact lookup to avoid substring hazards (e.g. vscode.exe matching cod).
    """
    if not game_exe:
        return None

    clean_name = os.path.basename(game_exe).strip().lower()

    if clean_name in EXACT_PROVIDER_MAP:
        return EXACT_PROVIDER_MAP[clean_name]

    for pat in STRICT_AC_PATTERNS:
        if pat.match(clean_name):
            return "Kernel Anti-Cheat Wrapper"

    if os.path.isabs(game_exe) and check_directory_ac_markers(game_exe):
        return "Heuristic Anti-Cheat Marker"

    return None


def is_anti_cheat_system_signal_active() -> Tuple[bool, str]:
    """
    Inspect active Windows services and processes to detect running anti-cheat drivers or services.
    Returns (True, detail_reason) if any kernel anti-cheat is currently active on the host (R8-04).
    """
    # 1. Check running processes
    try:
        for proc in psutil.process_iter(["name"]):
            try:
                pname = (proc.info.get("name") or "").lower()
                if pname in AC_PROCESS_NAMES:
                    return True, f"Anti-cheat process running: {pname}"
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception as e:
        flight_recorder.record_event("AC_POLICY", "PROC_SCAN_ERR", f"Process scan error: {e}", level="WARN")

    # 2. Check Windows Services if platform supports win_service_get
    if hasattr(psutil, "win_service_get"):
        for svc_name in AC_SERVICES:
            try:
                svc = psutil.win_service_get(svc_name)
                status = svc.status()
                if status in ("running", "start_pending"):
                    return True, f"Anti-cheat service active: {svc_name} ({status})"
            except Exception as e:
                flight_recorder.record_event("AC_POLICY", "SVC_QUERY", f"Service query {svc_name}: {e}", level="DEBUG")
                continue

    return False, ""


# Safe allowlist for thread-level operations (R11-07: Allowlist-only, never broad denylist)
THREAD_LEVEL_SAFE_ALLOWLIST: Set[str] = {
    "mumuplayer.exe",
    "nemuplayer.exe",
    "darksouls3.exe",
    "witcher3.exe",
    "gtav.exe",
    "cyberpunk2077.exe",
}

import threading
_PERMANENT_DENIED_PIDS: Dict[int, float] = {}  # pid -> create_time (bounded & PID-reuse safe)
_AC_PIDS: Dict[int, str] = {}
_AC_PIDS_LOCK = threading.Lock()


def mark_ac_pid(pid: int, name: str = ""):
    """Register an active PID as anti-cheat protected (R33-02)."""
    if pid and pid > 0:
        with _AC_PIDS_LOCK:
            if len(_AC_PIDS) > 256:
                stale = [p for p in _AC_PIDS if not psutil.pid_exists(p)]
                for p in stale:
                    _AC_PIDS.pop(p, None)
            _AC_PIDS[int(pid)] = (name or "").lower()


def clear_ac_pid(pid: int):
    """Unregister an anti-cheat protected PID on process termination (R33-02)."""
    if pid:
        with _AC_PIDS_LOCK:
            _AC_PIDS.pop(int(pid), None)
            _PERMANENT_DENIED_PIDS.pop(int(pid), None)


def clear_all_ac_pids():
    """Clear all registered AC PIDs and permanent denied PIDs (for teardown/test isolation)."""
    with _AC_PIDS_LOCK:
        _AC_PIDS.clear()
        _PERMANENT_DENIED_PIDS.clear()


def is_ac_pid(pid: int) -> bool:
    """Return True if the PID belongs to an active anti-cheat protected process (R33-02)."""
    if not pid or pid <= 0:
        return False
    with _AC_PIDS_LOCK:
        return int(pid) in _AC_PIDS


def record_access_denied_pid(pid: int):
    """Marks a PID as AccessDenied for its process lifetime (bound & PID-reuse safe)."""
    if pid and pid > 4:
        ctime = 0.0
        try:
            if psutil.pid_exists(pid):
                ctime = float(psutil.Process(pid).create_time())
        except Exception:
            ctime = 0.0
        with _AC_PIDS_LOCK:
            if len(_PERMANENT_DENIED_PIDS) > 256:
                dead = [p for p in _PERMANENT_DENIED_PIDS if not psutil.pid_exists(p)]
                for p in dead:
                    _PERMANENT_DENIED_PIDS.pop(p, None)
            _PERMANENT_DENIED_PIDS[int(pid)] = ctime
        try:
            from core.affinity_arbiter import mark_pid_protected
            mark_pid_protected(pid, "ac_policy_access_denied")
        except Exception:
            pass


def is_pid_access_denied(pid: int) -> bool:
    """Checks if PID has previously raised AccessDenied or is registered as AC (R33-02)."""
    if not pid or pid <= 4:
        return True
    if is_ac_pid(pid):
        return True
    stored_ctime = None
    with _AC_PIDS_LOCK:
        if pid in _PERMANENT_DENIED_PIDS:
            stored_ctime = _PERMANENT_DENIED_PIDS[pid]
    if stored_ctime is not None:
        if stored_ctime > 0.0:
            try:
                if not psutil.pid_exists(pid) or abs(float(psutil.Process(pid).create_time()) - stored_ctime) > 0.5:
                    with _AC_PIDS_LOCK:
                        _PERMANENT_DENIED_PIDS.pop(pid, None)
                else:
                    return True
            except psutil.AccessDenied:
                return True
            except Exception:
                with _AC_PIDS_LOCK:
                    _PERMANENT_DENIED_PIDS.pop(pid, None)
        else:
            return True
    try:
        from core.affinity_arbiter import is_pid_protected
        return is_pid_protected(pid)
    except Exception:
        return False


def allow_handle_ops(game_exe: str, pid: Optional[int] = None) -> bool:
    """
    R11-07 / R31-02 / R33-02 Single Gateway: Decides whether handle operations (OpenProcess, affinity, priority)
    are permitted on a game executable.
    Returns False if the title is protected by kernel anti-cheat or if PID is registered as AC / triggered AccessDenied.
    Evaluates anti-cheat name rules BEFORE inspecting PID to guarantee zero handle access to protected titles.
    """
    clean_name = os.path.basename(game_exe or "").strip().lower()
    if not clean_name:
        return False

    if is_anti_cheat_protected(clean_name):
        return False

    if pid and is_pid_access_denied(pid):
        return False

    return True


def allow_thread_level_ops(game_exe: str) -> bool:
    """
    R11-07 Thread-Level Gateway: Decides whether OpenThread + SetThreadAffinityMask is allowed.
    Strict allowlist only; all unknown or competitive titles are denied to avoid auditing/bans.
    """
    clean_name = os.path.basename(game_exe or "").strip().lower()
    if not clean_name:
        return False

    if is_anti_cheat_protected(clean_name):
        return False

    return clean_name in THREAD_LEVEL_SAFE_ALLOWLIST

