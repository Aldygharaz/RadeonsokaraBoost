"""
core/session_journal.py
Crash-Resilient Session Journal, Write-Ahead Logging (WAL), and Startup Reconcile Engine.
Guarantees zero orphaned states (stopped services, deprioritized processes,
locked GPU floors, stale registry flags) even after unhandled OS/process termination or BSOD.

Features:
- Write-Ahead Logging (WAL) for fail-closed service pausing and GPU locking.
- CRC32 verification and atomic write-through with .bak fallback and corruption quarantine.
- Boot ID and PID creation time tracking to prevent PID recycling issues across reboots.
- Automatic test isolation (does not touch production APPDATA during unit testing).
"""
import os
import sys
import copy
import json
import time
import zlib
import shutil
import ctypes
import tempfile
import threading
from datetime import datetime
from typing import Dict, Any, List, Optional
import psutil

_JOURNAL_LOCK = threading.RLock()
_SEQ_COUNTER = 0
RECOVERY_DONE_EVENT = threading.Event()
RECOVERY_DONE_EVENT.set()


def wait_for_recovery_done(timeout: float = 3.0) -> bool:
    """Waits for startup recovery to finish before appliers write WAL or apply modifications (R12-05)."""
    return RECOVERY_DONE_EVENT.wait(timeout=timeout)

_CURRENT_SESSION_ID: str = f"sess_{os.getpid()}_{int(time.time() * 1000)}"


def get_current_session_id() -> str:
    return _CURRENT_SESSION_ID


def set_current_session_id(s_id: str) -> None:
    global _CURRENT_SESSION_ID
    _CURRENT_SESSION_ID = s_id


DEFAULT_JOURNAL: Dict[str, Any] = {
    "schema_version": 2,
    "dirty": False,
    "since": None,
    "session_id": None,
    "boot_id": None,
    "seq": 0,
    "pending_services": [],
    "services_stopped": [],
    "service_metadata": {},
    "pending_gpu_lock": False,
    "gpu_floor_locked": False,
    "deprioritized_processes": [],
    "timer_locked": False,
    "powercfg": {
        "active": False,
        "scheme": None,
        "intent": None,
    },
    "rtss": {
        "limit_active": False,
        "launched_pid": None,
        "launched_create_time": None,
        "bin_dir": None,
        "touched_profiles": [],
        "vk_layer_added": [],
    },
    "directflip_touched_exes": [],
    "crc32": 0,
}

# Windows MoveFileEx flags
MOVEFILE_REPLACE_EXISTING = 0x1
MOVEFILE_WRITE_THROUGH = 0x8


def _get_current_boot_id() -> float:
    try:
        return float(psutil.boot_time())
    except Exception:
        return 0.0


from core._env import is_test_environment


def get_journal_path() -> str:
    """Retrieve absolute path to session_journal.json with test sandboxing."""
    if is_test_environment():
        test_dir = os.path.join(tempfile.gettempdir(), f"sokara_test_journal_{os.getpid()}")
        os.makedirs(test_dir, exist_ok=True)
        return os.path.join(test_dir, "session_journal.json")

    appdata = os.environ.get("APPDATA", "")
    if appdata:
        target_dir = os.path.join(appdata, "FPSBooster")
    else:
        target_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs")
    os.makedirs(target_dir, exist_ok=True)
    return os.path.join(target_dir, "session_journal.json")


def _compute_crc32(data: dict) -> int:
    """Compute CRC32 checksum for journal dictionary excluding the crc32 field itself."""
    clean_dict = {k: v for k, v in data.items() if k != "crc32"}
    payload = json.dumps(clean_dict, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return zlib.crc32(payload) & 0xFFFFFFFF


def _atomic_write_json(path: str, data: dict) -> bool:
    """
    Atomic write-through using single .tmp file, fsync, and MoveFileExW / os.replace.
    Automatically maintains .bak file.
    """
    global _SEQ_COUNTER
    _SEQ_COUNTER += 1
    data["seq"] = _SEQ_COUNTER
    data["session_id"] = _CURRENT_SESSION_ID
    data["crc32"] = _compute_crc32(data)

    try:
        payload = json.dumps(data, indent=2, ensure_ascii=False)
    except Exception:
        return False

    folder = os.path.dirname(path)
    if folder:
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception:
            pass

    tmp_path = path + ".tmp"
    bak_tmp_path = path + ".bak.tmp"
    bak_path = path + ".bak"

    for _ in range(5):
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except Exception:
                    pass

            # Update .bak atomically if main file exists and is valid
            if os.path.exists(path) and os.path.getsize(path) > 0:
                try:
                    shutil.copyfile(path, bak_tmp_path)
                    os.replace(bak_tmp_path, bak_path)
                except Exception:
                    pass

            # Atomic move with write-through if on Windows
            moved = False
            if sys.platform == "win32":
                try:
                    from ctypes import wintypes
                    k32 = ctypes.windll.kernel32
                    k32.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
                    k32.MoveFileExW.restype = wintypes.BOOL
                    res = k32.MoveFileExW(
                        tmp_path,
                        path,
                        MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH
                    )
                    moved = bool(res)
                except Exception:
                    moved = False

            if not moved:
                os.replace(tmp_path, path)

            return True
        except Exception:
            time.sleep(0.05)

    return False


def _parse_and_validate_journal(file_path: str) -> Optional[Dict[str, Any]]:
    """Reads and validates CRC32 on journal file. Returns None if invalid or corrupted."""
    if not os.path.exists(file_path):
        return None
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        stored_crc = data.get("crc32")
        if stored_crc is None or _compute_crc32(data) != stored_crc:
            return None
        return data
    except Exception:
        return None


def read_journal() -> Dict[str, Any]:
    """
    Reads journal with CRC validation and .bak fallback.
    If both primary and backup are corrupt, quarantines file and returns UNKNOWN_DIRTY state.
    """
    with _JOURNAL_LOCK:
        p = get_journal_path()
        if not os.path.exists(p):
            res = copy.deepcopy(DEFAULT_JOURNAL)
            res["boot_id"] = _get_current_boot_id()
            return res

        # 1. Try reading primary journal
        primary_data = _parse_and_validate_journal(p)
        if primary_data is not None:
            for k, v in DEFAULT_JOURNAL.items():
                if k not in primary_data:
                    primary_data[k] = copy.deepcopy(v)
            return primary_data

        # 2. Try fallback to .bak
        bak_p = p + ".bak"
        bak_data = _parse_and_validate_journal(bak_p)
        if bak_data is not None:
            try:
                from core import flight_recorder
                flight_recorder.record_event("JOURNAL", "RESTORED_FROM_BAK", "Session journal restored from valid .bak file", level="WARN")
            except Exception:
                pass
            for k, v in DEFAULT_JOURNAL.items():
                if k not in bak_data:
                    bak_data[k] = copy.deepcopy(v)
            return bak_data

        # 3. Both failed: Quarantine corrupted journal and mark UNKNOWN_DIRTY
        try:
            corrupt_target = p + f".corrupt_{int(time.time())}"
            shutil.copyfile(p, corrupt_target)
        except Exception:
            pass

        try:
            from core import flight_recorder
            flight_recorder.record_event("JOURNAL", "CORRUPT_QUARANTINE", "Journal corrupted; entering UNKNOWN_DIRTY recovery mode", level="CRITICAL")
        except Exception:
            pass

        dirty_fallback = copy.deepcopy(DEFAULT_JOURNAL)
        dirty_fallback["dirty"] = True
        dirty_fallback["status"] = "UNKNOWN_DIRTY"
        dirty_fallback["boot_id"] = _get_current_boot_id()
        dirty_fallback["since"] = datetime.now().isoformat()
        return dirty_fallback


def write_journal(data: Dict[str, Any]) -> bool:
    with _JOURNAL_LOCK:
        p = get_journal_path()
        if "boot_id" not in data or data["boot_id"] is None:
            data["boot_id"] = _get_current_boot_id()
        if "session_id" not in data or data["session_id"] is None:
            data["session_id"] = _CURRENT_SESSION_ID
        return _atomic_write_json(p, data)


# =========================================================================
# WRITE-AHEAD LOGGING (WAL) API & DIRTY STATE RECOMPUTATION
# =========================================================================

def _recompute_dirty(cur: Dict[str, Any]) -> bool:
    """
    R20-P3-02: Returns True only if there are pending or un-restored system states.
    Prevents false CRASH_RECONCILE loops on normal shutdown.
    """
    if not isinstance(cur, dict):
        return False
    if cur.get("services_stopped"):
        return True
    if cur.get("pending_services"):
        return True
    if cur.get("gpu_floor_locked"):
        return True
    if cur.get("pending_gpu_lock"):
        return True
    if cur.get("deprioritized_processes"):
        return True
    if cur.get("directflip_touched_exes"):
        return True
    pcfg = cur.get("powercfg", {})
    if isinstance(pcfg, dict) and pcfg.get("active"):
        return True
    rtss = cur.get("rtss", {})
    if isinstance(rtss, dict) and rtss.get("limit_active"):
        return True
    return False


def prepare_pending_services(services: List[str], metadata: Optional[Dict[str, Any]] = None) -> bool:
    """
    WAL step 1: Write intent to stop services to disk BEFORE invoking sc stop.
    Returns False on write failure (calling code MUST abort sc stop).
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        pending = set(cur.get("pending_services", []))
        pending.update(services)
        cur["pending_services"] = sorted(list(pending))
        if metadata:
            meta = cur.get("service_metadata", {})
            meta.update(metadata)
            cur["service_metadata"] = meta
        cur["dirty"] = _recompute_dirty(cur)
        cur["since"] = datetime.now().isoformat()
        return write_journal(cur)


def confirm_services_stopped(services: List[str]) -> bool:
    """
    WAL step 2: Confirm services have stopped. Move from pending to stopped.
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        pending = set(cur.get("pending_services", []))
        pending.difference_update(services)
        cur["pending_services"] = sorted(list(pending))

        stopped = set(cur.get("services_stopped", []))
        stopped.update(services)
        cur["services_stopped"] = sorted(list(stopped))
        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def record_services_stopped(services: List[str]) -> bool:
    """Direct helper to record confirmed stopped services."""
    return confirm_services_stopped(services)


def record_services_resumed(services: List[str]) -> bool:
    """Remove resumed services from pending and stopped lists."""
    with _JOURNAL_LOCK:
        cur = read_journal()
        pending = set(cur.get("pending_services", []))
        pending.difference_update(services)
        cur["pending_services"] = sorted(list(pending))

        stopped = set(cur.get("services_stopped", []))
        stopped.difference_update(services)
        cur["services_stopped"] = sorted(list(stopped))

        meta = cur.get("service_metadata", {})
        for s in services:
            meta.pop(s, None)
        cur["service_metadata"] = meta

        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def prepare_pending_gpu_lock() -> bool:
    """
    WAL step 1: Write intent to lock GPU floor before registry writes.
    Returns False on write failure.
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        cur["pending_gpu_lock"] = True
        cur["dirty"] = _recompute_dirty(cur)
        cur["since"] = datetime.now().isoformat()
        return write_journal(cur)


def confirm_gpu_lock(locked: bool) -> bool:
    """
    WAL step 2: Confirm GPU lock outcome.
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        cur["pending_gpu_lock"] = False
        cur["gpu_floor_locked"] = bool(locked)
        cur["dirty"] = _recompute_dirty(cur)
        if cur["dirty"]:
            cur["since"] = datetime.now().isoformat()
        return write_journal(cur)


def record_gpu_floor_locked(locked: bool) -> bool:
    return confirm_gpu_lock(locked)


def record_deprioritized_processes_batch(proc_records: List[Dict[str, Any]]) -> bool:
    """
    Record deprioritized processes with create_time and original priorities.
    proc_records: [{"pid": int, "create_time": float, "name": str, "orig_nice": int, "orig_io_prio": int}]
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        existing = {item["pid"]: item for item in cur.get("deprioritized_processes", []) if isinstance(item, dict) and "pid" in item}
        for rec in proc_records:
            if isinstance(rec, dict) and "pid" in rec:
                existing[rec["pid"]] = rec
        cur["deprioritized_processes"] = list(existing.values())
        cur["dirty"] = _recompute_dirty(cur)
        cur["since"] = datetime.now().isoformat()
        return write_journal(cur)


def record_deprioritized_processes_restored(pids: List[int]) -> bool:
    with _JOURNAL_LOCK:
        cur = read_journal()
        pid_set = set(pids)
        cur["deprioritized_processes"] = [
            item for item in cur.get("deprioritized_processes", [])
            if isinstance(item, dict) and item.get("pid") not in pid_set
        ]
        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def record_deprioritized_pids(pids: List[int]) -> bool:
    records = []
    for pid in pids:
        ct = 0.0
        name = ""
        nice = psutil.NORMAL_PRIORITY_CLASS
        try:
            if psutil.pid_exists(pid):
                p = psutil.Process(pid)
                ct = p.create_time()
                name = p.name()
                nice = p.nice()
        except Exception:
            pass
        records.append({
            "pid": pid,
            "create_time": ct,
            "name": name,
            "orig_nice": nice,
            "orig_io_prio": 2,
        })
    return record_deprioritized_processes_batch(records)


def record_deprioritized_pids_restored(pids: List[int]) -> bool:
    return record_deprioritized_processes_restored(pids)


def record_timer_locked(locked: bool) -> bool:
    with _JOURNAL_LOCK:
        cur = read_journal()
        cur["timer_locked"] = bool(locked)
        return write_journal(cur)


def update_rtss(mutator: Optional[Any] = None, *, intent: Optional[str] = None) -> bool:
    """
    Atomic mutator for RTSS metadata in the session journal (R8-06, R20-P3-02).
    Executed entirely under _JOURNAL_LOCK, with dynamic dirty recomputation and atomic persistence.
    Supports write-ahead intent recording.
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        rtss_meta = dict(cur.get("rtss", {}))
        if intent is not None:
            rtss_meta["intent"] = intent
            rtss_meta["intent_time"] = time.time()
        if mutator is not None:
            mutator(rtss_meta)
        cur["rtss"] = rtss_meta
        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def record_rtss_limit_active(
    touched_profiles: Optional[List[str]] = None,
    launched_pid: Optional[int] = None,
    launched_create_time: Optional[float] = None,
    bin_dir: Optional[str] = None,
    pid: Optional[int] = None,
    create_time: Optional[float] = None,
    profiles: Optional[List[str]] = None,
) -> bool:
    def _mutate(meta: Dict[str, Any]):
        meta["limit_active"] = True
        target_profiles = touched_profiles or profiles or []
        existing_touched = set(meta.get("touched_profiles", []))
        existing_touched.update(target_profiles)
        meta["touched_profiles"] = sorted(list(existing_touched))

        final_pid = launched_pid if launched_pid is not None else pid
        if final_pid:
            meta["launched_pid"] = final_pid
            meta["owned_pid"] = final_pid

        final_ct = launched_create_time if launched_create_time is not None else create_time
        if final_ct:
            meta["launched_create_time"] = final_ct
            meta["owned_create_time"] = final_ct

        if bin_dir:
            meta["bin_dir"] = bin_dir

    return update_rtss(_mutate, intent="limit_active")


def record_rtss_limit_released() -> bool:
    def _mutate(meta: Dict[str, Any]):
        meta["limit_active"] = False
        meta["intent"] = "released"

    return update_rtss(_mutate, intent="released")


def update_powercfg(mutator: Optional[Any] = None, *, intent: Optional[str] = None) -> bool:
    """
    Atomic mutator for PowerCFG / C-State metadata in session journal (R9-07, R20-P3-02).
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        pcfg_meta = dict(cur.get("powercfg", {}))
        if intent is not None:
            pcfg_meta["intent"] = intent
            pcfg_meta["intent_time"] = time.time()
        if mutator is not None:
            mutator(pcfg_meta)
        cur["powercfg"] = pcfg_meta
        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def record_powercfg_intent(intent: str, scheme: Optional[str] = None) -> bool:
    def _mutate(meta: Dict[str, Any]):
        if scheme:
            meta["scheme"] = scheme

    return update_powercfg(_mutate, intent=intent)


def record_powercfg_active(active: bool, scheme: Optional[str] = None) -> bool:
    def _mutate(meta: Dict[str, Any]):
        meta["active"] = bool(active)
        if scheme:
            meta["scheme"] = scheme
        if not active:
            meta["intent"] = "released"

    return update_powercfg(_mutate, intent="active" if active else "released")


def record_powercfg_released() -> bool:
    return record_powercfg_active(False)


def record_directflip_touched_exe(exe_path: str) -> bool:
    """Record an executable whose per-app DirectX / AppCompat preferences were touched (R10-06)."""
    if not exe_path:
        return False
    with _JOURNAL_LOCK:
        cur = read_journal()
        exes = set(cur.get("directflip_touched_exes", []))
        exes.add(exe_path)
        cur["directflip_touched_exes"] = sorted(list(exes))
        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def clear_directflip_touched_exes() -> bool:
    with _JOURNAL_LOCK:
        cur = read_journal()
        cur["directflip_touched_exes"] = []
        cur["dirty"] = _recompute_dirty(cur)
        return write_journal(cur)


def mark_clean_shutdown() -> bool:
    """
    R20-P3-02: Mark journal on clean application shutdown.
    Recomputes dirty flag and records clean_exit_at timestamp.
    """
    with _JOURNAL_LOCK:
        cur = read_journal()
        cur["dirty"] = _recompute_dirty(cur)
        cur["clean_exit_at"] = datetime.now().isoformat()
        return write_journal(cur)



def clear_journal() -> bool:
    with _JOURNAL_LOCK:
        fresh = copy.deepcopy(DEFAULT_JOURNAL)
        fresh["boot_id"] = _get_current_boot_id()
        return write_journal(fresh)


# =========================================================================
# STARTUP RECONCILIATION ENGINE
# =========================================================================

def reconcile_startup_recovery() -> Dict[str, Any]:
    """
    Called upon application startup.
    Audits session journal and running system state:
    1. If a known game is already active, postpones service restoration to avoid flip-flop.
    2. Resumes services that were recorded as was_running before pause or pending.
    3. Restores GPU clock floor if locked or pending.
    4. Restores process priorities ONLY if boot_id matches and PID matches original create_time.
    5. Resets stale settings flags.
    """
    report = {
        "needed_recovery": False,
        "services_resumed": [],
        "gpu_floor_restored": False,
        "pids_reprioritized": [],
        "stale_flags_reset": [],
        "postponed_for_active_game": False,
    }

    RECOVERY_DONE_EVENT.clear()
    try:
        with _JOURNAL_LOCK:
            journal = read_journal()
            is_dirty = journal.get("dirty", False)
            is_unknown = journal.get("status") == "UNKNOWN_DIRTY"
            services_stopped = list(journal.get("services_stopped", []))
            pending_services = list(journal.get("pending_services", []))
            service_meta = dict(journal.get("service_metadata", {}))
            gpu_locked = journal.get("gpu_floor_locked", False) or journal.get("pending_gpu_lock", False) or is_unknown
            dep_procs = list(journal.get("deprioritized_processes", []))
            curr_boot = _get_current_boot_id()
            journal_boot = journal.get("boot_id", curr_boot)
            rtss_meta = dict(journal.get("rtss", {}))

        # Check if game is currently active (outside lock)
        from core import safe_exec
        try:
            from core.realtime_game_sentinel import get_active_game_info
            game_info = get_active_game_info()
            if game_info and game_info.get("active"):
                report["postponed_for_active_game"] = True
                return report
        except Exception:
            pass

        # 1. Services to resume: pending + stopped
        services_to_resume = set(services_stopped)
        services_to_resume.update(pending_services)

        # If UNKNOWN_DIRTY (journal was corrupt), query BACKGROUND_GAME_SERVICES as emergency fallback
        if is_unknown:
            from core.anti_stutter import BACKGROUND_GAME_SERVICES
            for svc in BACKGROUND_GAME_SERVICES:
                try:
                    r = safe_exec.run_silent(["sc", "query", svc], timeout=2.0)
                    if r.returncode == 0 and "STOPPED" in (r.stdout or "").upper():
                        services_to_resume.add(svc)
                except Exception:
                    pass

        # Filter services: only resume if was_running was True or not specified
        final_services_to_resume = []
        for svc in services_to_resume:
            meta = service_meta.get(svc)
            if meta is not None and not meta.get("was_running", True):
                continue
            final_services_to_resume.append(svc)

        if final_services_to_resume:
            report["needed_recovery"] = True
            for svc in sorted(final_services_to_resume):
                try:
                    res = safe_exec.run_silent(["net", "start", svc], timeout=3.5)
                    if res.returncode == 0:
                        report["services_resumed"].append(svc)
                except Exception:
                    pass

        # 2. Reconcile GPU floor lock
        from core import settings_store
        stale_gpu_flag = settings_store.get_setting("gpu_floor_locked", False)

        if gpu_locked or stale_gpu_flag:
            report["needed_recovery"] = True
            try:
                from core import gpu_clock_lock
                restored = gpu_clock_lock.restore_gpu_clock_floor(source="recovery")
                if restored:
                    report["gpu_floor_restored"] = True
            except Exception:
                pass
            settings_store.set_setting("gpu_floor_locked", False)
            report["stale_flags_reset"].append("gpu_floor_locked")

        # 3. Reconcile deprioritized processes (with PID recycling protection)
        # Only touch PIDs if we are in the SAME boot session
        import psutil
        if dep_procs and (curr_boot == 0 or journal_boot == 0 or abs(curr_boot - journal_boot) < 60.0):
            report["needed_recovery"] = True
            for proc_rec in dep_procs:
                if not isinstance(proc_rec, dict):
                    continue
                pid = proc_rec.get("pid")
                expected_ct = proc_rec.get("create_time", 0.0)
                expected_name = proc_rec.get("name", "").lower()
                target_nice = proc_rec.get("orig_nice", psutil.NORMAL_PRIORITY_CLASS)
                target_io = proc_rec.get("orig_io_prio", 2)

                try:
                    if psutil.pid_exists(pid):
                        p = psutil.Process(pid)
                        # Verify PID ownership hasn't recycled
                        if (expected_ct == 0.0 or abs(p.create_time() - expected_ct) < 2.0) and \
                           (not expected_name or p.name().lower() == expected_name):
                            p.nice(target_nice)
                            try:
                                from core import advanced_kernel
                                advanced_kernel.set_process_io_priority(pid, priority_level=target_io)
                            except Exception:
                                pass
                            report["pids_reprioritized"].append(pid)
                except Exception:
                    pass

        # 4. Reconcile timer resolution flag
        stale_timer_flag = settings_store.get_setting("timer_resolution_locked", False)
        if stale_timer_flag:
            settings_store.set_setting("timer_resolution_locked", False)
            report["stale_flags_reset"].append("timer_resolution_locked")

        # 5. Reconcile RTSS profiles and process (R8-06, R21-04: in-flight intent, active limits, or living owned PID)
        _IN_FLIGHT_RTSS = {"launch", "running"}
        rtss_intent = str(rtss_meta.get("intent") or "").lower()
        is_rtss_in_flight = rtss_intent in _IN_FLIGHT_RTSS or rtss_intent.startswith("patch:")

        has_living_rtss_pid = False
        l_pid = rtss_meta.get("launched_pid") or rtss_meta.get("owned_pid")
        l_ct = rtss_meta.get("launched_create_time") or rtss_meta.get("owned_create_time")
        if l_pid:
            try:
                import psutil
                if psutil.pid_exists(l_pid):
                    p = psutil.Process(l_pid)
                    if p.is_running() and p.name().lower().startswith("rtss"):
                        if not l_ct or abs(p.create_time() - float(l_ct)) < 2.0:
                            has_living_rtss_pid = True
            except Exception:
                has_living_rtss_pid = False

        if rtss_meta.get("limit_active") or has_living_rtss_pid or is_rtss_in_flight:
            report["needed_recovery"] = True
            try:
                from core import rtss_pacer_engine
                touched = rtss_meta.get("touched_profiles", [])
                active_info = rtss_pacer_engine.resolve_active_rtss()
                prof_dir = active_info.get("profiles_dir", "")
                for p_name in touched:
                    rtss_pacer_engine.restore_profile(prof_dir, p_name)

                # Graceful stop if PID matches or if owned
                if l_pid:
                    rtss_pacer_engine.stop_rtss(expected_pid=l_pid, expected_create_time=l_ct)
                else:
                    rtss_pacer_engine.stop_rtss()
                report["rtss_recovered"] = True
            except Exception:
                pass

        # 6. Reconcile powercfg / C-State inhibitor (R9-07, R10-05, R21-04)
        with _JOURNAL_LOCK:
            pcfg_meta = dict(journal.get("powercfg", {}))
        # R21-04: recovery only if active=True or intent="cstate_inhibit"
        if pcfg_meta.get("active") or pcfg_meta.get("intent") == "cstate_inhibit":
            report["needed_recovery"] = True
            try:
                from core import cstate_inhibitor
                pcfg_res = cstate_inhibitor.restore_cstate_sleep_inhibitor()
                if isinstance(pcfg_res, dict) and pcfg_res.get("success"):
                    report["powercfg_restored"] = True
            except Exception:
                pass

        # 7. Reconcile touched per-app DirectFlip preferences (R10-06)
        touched_df_exes = list(journal.get("directflip_touched_exes", []))
        if touched_df_exes:
            report["needed_recovery"] = True
            restored_count = 0
            try:
                from core import hardware_present_engine
                for e_path in touched_df_exes:
                    res_df = hardware_present_engine.restore_process_directflip_preferences(e_path)
                    if isinstance(res_df, dict) and res_df.get("success"):
                        restored_count += 1
                if restored_count == len(touched_df_exes):
                    report["directflip_exes_restored"] = touched_df_exes
            except Exception:
                pass

        report["recovered"] = report["needed_recovery"]

        # 8. Reset journal if dirty or repaired, preserving un-restored states fail-closed (R10-05, R12-05)
        if is_dirty or report["needed_recovery"] or is_unknown:
            with _JOURNAL_LOCK:
                latest_journal = read_journal()
                fresh = copy.deepcopy(DEFAULT_JOURNAL)
                fresh["boot_id"] = _get_current_boot_id()
                fresh["session_id"] = _CURRENT_SESSION_ID
                # R12-05 & R16-P3-05: Preserve and merge ALL entries written by a concurrent new session during recovery
                old_sess = journal.get("session_id")
                new_sess = latest_journal.get("session_id")
                if new_sess and old_sess and new_sess != old_sess:
                    fresh["session_id"] = new_sess
                    for k, val in latest_journal.items():
                        if k in ("session_id", "created_at", "schema_version"):
                            fresh[k] = val
                        elif k in ("pending_services", "services_stopped", "deprioritized_processes", "directflip_touched_exes"):
                            if val:
                                fresh[k] = list(val)
                        elif isinstance(val, dict):
                            if k not in fresh or not isinstance(fresh[k], dict):
                                fresh[k] = {}
                            fresh[k].update(val)
                        elif val is not None:
                            fresh[k] = val
                    if latest_journal.get("dirty"):
                        fresh["dirty"] = True

                # Exclude services that were successfully resumed by recovery
                if report.get("services_resumed"):
                    resumed_set = set(report["services_resumed"])
                    fresh["services_stopped"] = [s for s in fresh.get("services_stopped", []) if s not in resumed_set]
                    fresh["pending_services"] = [s for s in fresh.get("pending_services", []) if s not in resumed_set]

                # If powercfg restore was needed but unconfirmed, preserve powercfg entry if new session didn't configure it
                if pcfg_meta.get("active") and not report.get("powercfg_restored"):
                    if "powercfg" not in fresh or not fresh.get("powercfg", {}).get("active"):
                        fresh["powercfg"] = pcfg_meta
                        fresh["dirty"] = True
                # If RTSS restore was needed but failed, preserve RTSS entry if new session didn't configure it
                if rtss_meta.get("limit_active") and not report.get("rtss_recovered"):
                    if "rtss" not in fresh or not fresh.get("rtss", {}).get("limit_active"):
                        fresh["rtss"] = rtss_meta
                        fresh["dirty"] = True
                # If DirectFlip per-app restore was incomplete, preserve touched exes!
                if touched_df_exes and "directflip_exes_restored" not in report:
                    fresh["directflip_touched_exes"] = [e for e in touched_df_exes if e not in report.get("directflip_exes_restored", [])]
                    if fresh["directflip_touched_exes"]:
                        fresh["dirty"] = True

                # If all components are clean, mark dirty=False
                if not fresh["services_stopped"] and not fresh["pending_services"] and not fresh["gpu_floor_locked"] and not fresh["deprioritized_processes"] and not fresh.get("powercfg", {}).get("active") and not fresh.get("rtss", {}).get("limit_active") and not fresh["directflip_touched_exes"]:
                    fresh["dirty"] = False

                write_journal(fresh)

            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="RECOVERY",
                    event_type="CRASH_RECONCILE",
                    message="Session crash recovery reconciled orphaned system states.",
                    level="WARN",
                    data=report
                )
            except Exception:
                pass
    finally:
        RECOVERY_DONE_EVENT.set()

    return report
