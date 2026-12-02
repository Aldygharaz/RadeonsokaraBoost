"""
core/memory_policy.py
Single Source of Truth Memory Purge & Working Set Protection Policy (Round 12 Hardened).
Prevents memory purge actions (RAMMap full flush, EmptyWorkingSet, standby list purge, AutoISLC)
from executing during active gameplay sessions, eliminating asset page-fault storms,
disk queue spikes, and micro-stutters.
"""

import time
import psutil
import threading
from typing import Tuple, Optional, Set
from core import flight_recorder

_POLICY_LOCK = threading.Lock()
_ACTIVE_BY_PID: dict[int, str] = {}
_ACTIVE_BY_NAME: dict[str, float] = {}
_MANUAL_ACTIVE_GAMES: dict = _ACTIVE_BY_PID  # Backward-compatibility alias

_PROC_CACHE_LOCK = threading.Lock()
_PROC_CACHE_TS: float = 0.0
_PROC_CACHE_NAMES: Set[str] = set()
_PROC_CACHE_TTL: float = 2.0
_NAME_GRACE_PERIOD_SEC: float = 15.0

_MIN_EMERGENCY_RAM_BYTES: int = 512 * 1024 * 1024
_LAST_EMERGENCY_PURGE_TS: float = 0.0
_EMERGENCY_COOLDOWN_SEC: float = 60.0


def _get_running_process_names() -> Set[str]:
    """Returns cached set of running process names (lowercase) with 2-second TTL."""
    global _PROC_CACHE_TS, _PROC_CACHE_NAMES
    now = time.time()
    with _PROC_CACHE_LOCK:
        if now - _PROC_CACHE_TS < _PROC_CACHE_TTL:
            return set(_PROC_CACHE_NAMES)
        try:
            names = set()
            skipped_count = 0
            for p in psutil.process_iter(["name"]):
                try:
                    pname = p.info.get("name")
                    if pname:
                        names.add(pname.lower())
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    skipped_count += 1
                    continue
            _PROC_CACHE_NAMES = names
            _PROC_CACHE_TS = now
            if skipped_count:
                flight_recorder.record_event(
                    subsystem="MEMORY_POLICY",
                    event_type="PROCESS_ITER_DENIED",
                    message=f"Skipped {skipped_count} protected/exited processes during name snapshot",
                    level="DEBUG",
                )
            return set(_PROC_CACHE_NAMES)
        except Exception as e_proc:
            flight_recorder.record_event(
                subsystem="MEMORY_POLICY",
                event_type="PROCESS_CACHE_ERROR",
                message=f"Gagal memuat cache proses: {e_proc}",
                level="DEBUG",
            )
            return set(_PROC_CACHE_NAMES)


def mark_game_active(name: str, pid: int = 0):
    """
    Registers an active game from Sentinel or external launcher (R17-03, R18-06).
    Separates PID tracking from Name tracking with thread safety, recording create_time
    to prevent Windows PID reuse aliasing.
    """
    if not name:
        return
    clean_name = str(name).strip()
    ctime = 0.0
    real_name = ""
    if pid > 0:
        try:
            p = psutil.Process(int(pid))
            ctime = p.create_time()
            real_name = p.name()
        except Exception:
            ctime = 0.0
    with _POLICY_LOCK:
        if pid > 0:
            _ACTIVE_BY_PID[int(pid)] = (clean_name, ctime, real_name)
        else:
            _ACTIVE_BY_NAME[clean_name.lower()] = time.time()


def mark_game_exited(name: str = "", pid: int = 0):
    """
    Unregisters an exited game (R17-03, R18-06).
    Cleans up PID tracking and Name tracking case-insensitively.
    """
    with _POLICY_LOCK:
        if pid > 0:
            _ACTIVE_BY_PID.pop(int(pid), None)

        if name:
            clean_name = str(name).strip().lower()
            _ACTIVE_BY_NAME.pop(clean_name, None)
            base = clean_name[:-4] if clean_name.endswith(".exe") else clean_name
            _ACTIVE_BY_NAME.pop(base, None)
            _ACTIVE_BY_NAME.pop(f"{base}.exe", None)

            # Evict matching entries in _ACTIVE_BY_PID as well
            to_remove = []
            for p, val in _ACTIVE_BY_PID.items():
                p_str = val[0] if isinstance(val, (tuple, list)) else str(val)
                p_lower = p_str.lower()
                p_base = p_lower[:-4] if p_lower.endswith(".exe") else p_lower
                if p_lower == clean_name or p_base == base:
                    to_remove.append(p)
            for p in to_remove:
                _ACTIVE_BY_PID.pop(p, None)


def get_active_game_names() -> list[str]:
    """Thread-safe snapshot of tracked active game executable/title names."""
    names: list[str] = []
    with _POLICY_LOCK:
        for val in _ACTIVE_BY_PID.values():
            nm = val[0] if isinstance(val, (tuple, list)) and val else str(val)
            if nm and nm not in names:
                names.append(nm)
        for nm in _ACTIVE_BY_NAME.keys():
            if nm and nm not in names:
                names.append(nm)
    return names


def get_active_game_name() -> str:
    """Returns primary tracked active game name or empty string."""
    names = get_active_game_names()
    return names[0] if names else ""


def clear_active_games():
    """Resets all tracked active games (for testing and session resets)."""
    with _POLICY_LOCK:
        _ACTIVE_BY_PID.clear()
        _ACTIVE_BY_NAME.clear()

reset_active_games = clear_active_games
clear_active_game = clear_active_games


def is_game_actively_running() -> bool:
    """
    Checks whether a game process is actively focused or tracked by Sentinel or manual tracker (R17-03, R18-06).
    Verifies process existence, create_time, and name via psutil and evicts stale entries.
    Snapshots process names outside the lock to avoid holding the lock during process iterations.
    """
    now = time.time()

    # R19-06: Snapshot running process names ONLY if name-based tracking is active
    with _POLICY_LOCK:
        has_name_entries = bool(_ACTIVE_BY_NAME)

    running_names = _get_running_process_names() if has_name_entries else set()

    with _POLICY_LOCK:
        # 1. Check PID entries with create_time and name verification (R18-06, R19-06)
        dead_pids = []
        for p_id, val in list(_ACTIVE_BY_PID.items()):
            if not psutil.pid_exists(p_id):
                dead_pids.append(p_id)
                continue

            exp_name = val[0] if isinstance(val, (tuple, list)) else str(val)
            exp_ctime = val[1] if isinstance(val, (tuple, list)) and len(val) > 1 else 0.0
            exp_real = val[2] if isinstance(val, (tuple, list)) and len(val) > 2 else ""

            try:
                from core import ac_policy
                if ac_policy.is_ac_pid(p_id) or (exp_name and ac_policy.is_anti_cheat_protected(exp_name)):
                    return True
            except Exception:
                pass

            try:
                proc = psutil.Process(p_id)
                curr_ctime = proc.create_time()
                curr_name = proc.name()

                # Check create_time (tolerance 0.5s) if recorded
                if exp_ctime > 0 and abs(curr_ctime - exp_ctime) > 0.5:
                    dead_pids.append(p_id)
                    continue

                # Check name if recorded: match against either registered name or verified process name
                if exp_name:
                    b_curr = curr_name.lower()[:-4] if curr_name.lower().endswith(".exe") else curr_name.lower()
                    b_exp = exp_name.lower()[:-4] if exp_name.lower().endswith(".exe") else exp_name.lower()
                    b_real = exp_real.lower()[:-4] if exp_real.lower().endswith(".exe") else exp_real.lower()
                    if b_curr != b_exp and (not b_real or b_curr != b_real):
                        dead_pids.append(p_id)
                        continue

                return True
            except psutil.NoSuchProcess:
                # Process died between pid_exists and Process inspection; clean it up
                dead_pids.append(p_id)
            except psutil.AccessDenied:
                # Elevated/kernel protected process still running
                return True
            except Exception:
                dead_pids.append(p_id)

        for p_id in dead_pids:
            _ACTIVE_BY_PID.pop(p_id, None)

        # 2. Check Name entries
        if _ACTIVE_BY_NAME:
            stale_names = []
            name_active = False

            for g_name, ts in list(_ACTIVE_BY_NAME.items()):
                base_name = g_name if g_name.endswith(".exe") else f"{g_name}.exe"
                if (g_name in running_names) or (base_name in running_names):
                    name_active = True
                else:
                    if (now - ts) > _NAME_GRACE_PERIOD_SEC:
                        stale_names.append(g_name)
                    else:
                        # Still within grace period for game launch
                        name_active = True

            for s_name in stale_names:
                _ACTIVE_BY_NAME.pop(s_name, None)
                flight_recorder.record_event(
                    subsystem="MEMORY_POLICY",
                    event_type="GAME_ACTIVE_STALE_CLEARED",
                    message=f"Game active entry '{s_name}' tanpa PID telah kedaluwarsa (>15s tanpa proses hidup).",
                    level="INFO",
                    data={"name": s_name}
                )

            if name_active:
                return True

    # 3. Sentinel engine probe
    try:
        from core import realtime_game_sentinel
        if hasattr(realtime_game_sentinel, "_SESSION_ACTIVE") and realtime_game_sentinel._SESSION_ACTIVE:
            return True
        inst = getattr(realtime_game_sentinel, "_SENTINEL_INSTANCE", None)
        if inst and getattr(inst, "active_pid", 0) > 0:
            if psutil.pid_exists(inst.active_pid):
                return True
    except Exception as e:
        flight_recorder.record_event(
            subsystem="MEMORY_POLICY",
            event_type="SENTINEL_CHECK_PROBE_ERROR",
            message=f"Gagal memeriksa status sentinel: {e}",
            level="DEBUG"
        )
    return False


def may_purge(reason: str = "manual") -> Tuple[bool, str]:
    """
    Decides whether a system memory purge is safe to execute.

    Invariants (R12-02):
    1. If a game is actively running, REJECT all purge actions to protect game file caches,
       audiodg buffers, and DWM composition working sets.
    2. Exception: Emergency RAM starvation (available RAM < 512 MB) is permitted once
       every 60 seconds to prevent hard Out-Of-Memory crashes.
    3. Standalone desktop / idle states are permitted.

    Returns:
        (allowed: bool, reason_message: str)
    """
    global _LAST_EMERGENCY_PURGE_TS

    game_running = is_game_actively_running()
    if not game_running:
        return True, "Sistem dalam kondisi idle / non-gaming; pembersihan RAM diizinkan."

    # Game is active: check available memory
    try:
        mem = psutil.virtual_memory()
        available_bytes = mem.available
    except Exception:
        available_bytes = 1024 * 1024 * 1024  # Default fallback 1 GB

    now = time.time()
    if available_bytes < _MIN_EMERGENCY_RAM_BYTES:
        allowed_emergency = False
        with _POLICY_LOCK:
            if (now - _LAST_EMERGENCY_PURGE_TS) >= _EMERGENCY_COOLDOWN_SEC:
                _LAST_EMERGENCY_PURGE_TS = now
                allowed_emergency = True
        if allowed_emergency:
            flight_recorder.record_event(
                subsystem="MEMORY_POLICY",
                event_type="EMERGENCY_PURGE_ALLOWED",
                message=f"Pembersihan RAM darurat diizinkan saat game aktif: RAM tersedia < 512MB ({available_bytes // (1024*1024)} MB).",
                level="WARNING",
                data={"available_mb": available_bytes // (1024*1024), "reason": reason}
            )
            return True, f"Emergency purge diizinkan (RAM kritis < 512MB: {available_bytes // (1024*1024)} MB)."
        else:
            return False, f"Emergency purge ditolak (dalam masa cooldown {_EMERGENCY_COOLDOWN_SEC}s)."

    msg = f"Ditolak: Game sedang aktif. Pembersihan RAM dicegah untuk menghindari micro-stutter dan page-fault storm ({reason})."
    flight_recorder.record_event(
        subsystem="MEMORY_POLICY",
        event_type="PURGE_BLOCKED_BY_GAME",
        message=msg,
        level="INFO",
        data={"reason": reason, "available_mb": available_bytes // (1024*1024)}
    )
    return False, msg
