"""
core/affinity_arbiter.py
Centralized CPU Affinity Arbiter & Conflict Prevention Subsystem.
Menyediakan mekanisme Single Source of Truth untuk alokasi CPU affinity Ryzen Dual-CCX.
Mencegah multi-writer race condition antar daemon, sentinel, frame pacer,
streamer optimizer, dan dynamic scheduler yang dapat memicu cache trashing & stutter.
"""

import threading
import psutil
from typing import Sequence, Any, Optional, Set, List, Dict, Union

_ARBITER_LOCK = threading.RLock()

# Hierarki Prioritas Arbiter (Prioritas lebih tinggi berhak mengunci proses dan menolak overwrite prioritas rendah)
PRIORITY_MAP = {
    "audio_sanctuary": 100,    # Absolut: audiodg dan rnnoise tidak boleh diinterupsi proses game/streaming
    "streamer_optimizer": 100,  # Tertinggi: Dual-CCX split saat live streaming tidak boleh diganggu
    "master_profile": 95,      # Eksplisit preset user switch (AAA, Esports, Streamer, 160FPS)
    "manual": 90,              # Manual user target process boost
    "camera_zone": 85,         # OBSBOT Virtual Camera & AI Vision hardware capture feeder
    "frame_pacer": 80,         # Frame Pacer Pro hardware lock
    "daemon": 70,              # AutoBoost daemon on game launch
    "sentinel": 60,            # Foreground window sentinel
    "dynamic_scheduler": 50,   # Dynamic thread scheduling
    "mumu_optimizer": 40,      # Emulator bootstrap
    "probalance": 35,          # Background CPU spike restrainer
}

# State: pid -> {"cpus": list[int], "requester": str, "priority": int}
_ACTIVE_AFFINITY_STATE: dict[int, dict] = {}
_PROTECTED_PIDS: dict[int, float] = {}
_PROTECTED_CTIME: dict[int, float] = {}
_PROTECTED_LOGGED: set[tuple[int, float]] = set()


def is_pid_protected(pid: int) -> bool:
    """
    Checks if a PID is flagged as protected/anti-cheat.
    Protection lasts for the entire lifetime of the process instance (R30-02).
    Thread-safe with dead PID pruning and PID recycle detection.
    """
    import time
    now = time.time()
    with _ARBITER_LOCK:
        # 1. Prune expired entries older than 3600s if process is dead
        expired = []
        for p, ts in list(_PROTECTED_PIDS.items()):
            if (now - ts) > 3600.0:
                is_alive = False
                try:
                    if psutil.pid_exists(p):
                        c = _PROTECTED_CTIME.get(p)
                        if c is None or c <= 0 or abs(float(psutil.Process(p).create_time()) - c) <= 0.1:
                            is_alive = True
                            _PROTECTED_PIDS[p] = now
                except Exception:
                    pass
                if not is_alive:
                    expired.append(p)
        for p in expired:
            c_old = _PROTECTED_CTIME.pop(p, None)
            _PROTECTED_PIDS.pop(p, None)
            _PROTECTED_LOGGED.discard((p, c_old if c_old is not None else 0.0))
        if len(_PROTECTED_LOGGED) > 512:
            active_keys = {(p, _PROTECTED_CTIME.get(p, 0.0)) for p in _PROTECTED_PIDS}
            _PROTECTED_LOGGED.intersection_update(active_keys)

        if pid not in _PROTECTED_PIDS:
            return False

        stored_ctime = _PROTECTED_CTIME.get(pid)

    # 2. Check if process is still running with matching create_time
    try:
        if psutil.pid_exists(pid):
            try:
                proc = psutil.Process(pid)
                curr_ctime = float(proc.create_time())
                if stored_ctime is not None and stored_ctime > 0:
                    if abs(curr_ctime - stored_ctime) > 0.1:
                        # PID was recycled by Windows kernel
                        with _ARBITER_LOCK:
                            _PROTECTED_PIDS.pop(pid, None)
                            _PROTECTED_CTIME.pop(pid, None)
                        return False
                else:
                    # Lazily associate create_time
                    with _ARBITER_LOCK:
                        _PROTECTED_CTIME[pid] = curr_ctime
                with _ARBITER_LOCK:
                    _PROTECTED_PIDS[pid] = now
                return True
            except (psutil.NoSuchProcess,):
                with _ARBITER_LOCK:
                    _PROTECTED_PIDS.pop(pid, None)
                    _PROTECTED_CTIME.pop(pid, None)
                return False
            except (psutil.AccessDenied,):
                # Access denied getting process info -> protected and running
                with _ARBITER_LOCK:
                    _PROTECTED_PIDS[pid] = now
                return True
        else:
            # Process terminated
            if stored_ctime is not None and stored_ctime > 0:
                with _ARBITER_LOCK:
                    _PROTECTED_PIDS.pop(pid, None)
                    _PROTECTED_CTIME.pop(pid, None)
                return False
            # Synthetic PID (e.g. from unit test harness) retained while in _PROTECTED_PIDS
            return True
    except Exception:
        return True


def mark_pid_protected(pid: int, reason: str = "AccessDenied"):
    """
    Marks a PID as protected for its process lifetime and emits ACCESS_DENIED_PROTECTED
    exactly ONCE per process lifetime (R30-02).
    """
    import time
    now = time.time()
    ctime = None
    try:
        if psutil.pid_exists(pid):
            proc = psutil.Process(pid)
            ctime = float(proc.create_time())
    except Exception:
        ctime = None

    should_log = False
    with _ARBITER_LOCK:
        _PROTECTED_PIDS[pid] = now
        if ctime is not None:
            _PROTECTED_CTIME[pid] = ctime
        log_key = (pid, ctime if ctime is not None else 0.0)
        if log_key not in _PROTECTED_LOGGED:
            _PROTECTED_LOGGED.add(log_key)
            should_log = True

    if should_log:
        try:
            from core import flight_recorder
            flight_recorder.record_event(
                subsystem="ARBITER",
                event_type="ACCESS_DENIED_PROTECTED",
                message=f"Process PID {pid} protected against affinity changes ({reason}). Lifetime protection active.",
                level="WARN",
                data={"pid": pid, "reason": reason}
            )
        except Exception:
            pass


def request_affinity(
    pid: int,
    cpus: Sequence[int],
    requester: str = "daemon",
    force: bool = False,
    priority: int | None = None,
    known_name: str | None = None
) -> bool:
    """
    Meminta alokasi affinity untuk PID tertentu.
    Hanya berhasil jika prioritas requester >= prioritas pengunci saat ini, atau jika force=True.
    """
    if pid <= 4 or not cpus or is_pid_protected(pid):
        return False

    if known_name:
        k_lower = str(known_name).lower()
        if (k_lower == "audiodg.exe" or "rnnoise" in k_lower) and requester != "audio_sanctuary":
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="ARBITER",
                    event_type="SANCTUARY_OVERRIDE_REJECTED",
                    message=f"Proses '{k_lower}' (PID {pid}) dilindungi Audio Sanctuary; permintaan '{requester}' ditolak.",
                    level="WARNING",
                    data={"pid": pid, "requester": requester, "p_name": k_lower}
                )
            except Exception:
                pass
            return False

        try:
            from core import ac_policy
            if ac_policy.is_anti_cheat_protected(k_lower):
                ac_policy.mark_ac_pid(pid, k_lower)
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="ARBITER",
                        event_type="AC_HANDLE_BLOCKED",
                        message=f"Permintaan PID {pid} ('{k_lower}') oleh '{requester}' diblokir karena merupakan proses Anti-Cheat (Zero Handle Open).",
                        level="INFO",
                        data={"pid": pid, "requester": requester, "known_name": k_lower}
                    )
                except Exception:
                    pass
                return False
        except Exception:
            pass

    try:
        from core import ac_policy
        if ac_policy.is_ac_pid(pid):
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="ARBITER",
                    event_type="AC_HANDLE_BLOCKED",
                    message=f"Permintaan PID {pid} oleh '{requester}' diblokir karena merupakan proses Anti-Cheat (Zero Handle Open).",
                    level="INFO",
                    data={"pid": pid, "requester": requester}
                )
            except Exception:
                pass
            return False
    except Exception:
        pass

    req_prio = priority if priority is not None else PRIORITY_MAP.get(requester, 30)
    target_cpus = sorted(list(set(cpus)))

    # Audio Sanctuary Protection Guard:
    # Cores 14 & 15 (pada sistem >= 8 core / 16 threads) secara absolut dialokasikan eksklusif
    # untuk audio_sanctuary (audiodg.exe, rnnoise).
    # Requester selain audio_sanctuary dilarang keras mengalokasikan core sanctuary!
    try:
        total_cpus = psutil.cpu_count(logical=True) or 16
        if total_cpus >= 8 and requester != "audio_sanctuary":
            sanctuary_cores = {total_cpus - 2, total_cpus - 1}
            filtered_cpus = [c for c in target_cpus if c not in sanctuary_cores]
            if not filtered_cpus:
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="ARBITER",
                        event_type="SANCTUARY_VIOLATION_REJECTED",
                        message=f"Permintaan PID {pid} oleh '{requester}' ditolak karena hanya menargetkan core audio sanctuary {sanctuary_cores}.",
                        level="WARNING",
                        data={"pid": pid, "requester": requester, "target_cpus": target_cpus}
                    )
                except Exception:
                    pass
                return False
            target_cpus = filtered_cpus
    except Exception:
        pass

    with _ARBITER_LOCK:
        current = _ACTIVE_AFFINITY_STATE.get(pid)
        if current and current.get("requester") == "audio_sanctuary" and requester != "audio_sanctuary":
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="ARBITER",
                    event_type="SANCTUARY_OVERRIDE_REJECTED",
                    message=f"PID {pid} milik audio_sanctuary; permintaan '{requester}' (force={force}) ditolak.",
                    level="WARNING",
                    data={"pid": pid, "requester": requester, "force": force}
                )
            except Exception:
                pass
            return False

        try:
            proc = psutil.Process(pid)
            p_name = (proc.name() or "").lower()
            if (p_name == "audiodg.exe" or "rnnoise" in p_name) and requester != "audio_sanctuary":
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="ARBITER",
                        event_type="SANCTUARY_OVERRIDE_REJECTED",
                        message=f"Proses '{p_name}' (PID {pid}) dilindungi Audio Sanctuary; permintaan '{requester}' ditolak.",
                        level="WARNING",
                        data={"pid": pid, "requester": requester, "p_name": p_name}
                    )
                except Exception:
                    pass
                return False

            try:
                from core import ac_policy
                if ac_policy.is_anti_cheat_protected(p_name):
                    ac_policy.mark_ac_pid(pid, p_name)
                    return False
            except Exception:
                pass

            ctime = proc.create_time()
        except psutil.NoSuchProcess:
            _ACTIVE_AFFINITY_STATE.pop(pid, None)
            return False
        except psutil.AccessDenied:
            mark_pid_protected(pid, "request_affinity_create_time")
            _ACTIVE_AFFINITY_STATE.pop(pid, None)
            return False

        # Tangani potensi daur ulang PID oleh kernel Windows
        orig_cpus = None
        orig_nice = None
        if pid in _ACTIVE_AFFINITY_STATE:
            current = _ACTIVE_AFFINITY_STATE[pid]
            if current.get("create_time") != ctime:
                _ACTIVE_AFFINITY_STATE.pop(pid, None)
            else:
                orig_cpus = current.get("orig_cpus")
                orig_nice = current.get("orig_nice")
                if not force and req_prio < current.get("priority", 0):
                    # Permintaan ditolak karena proses sedang dikunci oleh modul berprioritas lebih tinggi
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="ARBITER",
                            event_type="LOCK_REJECTED",
                            message=f"Permintaan PID {pid} oleh '{requester}' ditolak (sedang dikunci oleh '{current.get('requester')}' prio {current.get('priority')})",
                            level="WARNING",
                            data={"pid": pid, "requester": requester, "current_requester": current.get("requester")},
                        )
                    except Exception:
                        pass
                    return False

        if orig_cpus is None:
            try:
                orig_cpus = sorted(list(proc.cpu_affinity()))
                orig_nice = proc.nice()
            except Exception:
                pass

        try:
            proc.cpu_affinity(target_cpus)
            _ACTIVE_AFFINITY_STATE[pid] = {
                "cpus": target_cpus,
                "requester": requester,
                "priority": req_prio,
                "create_time": ctime,
                "orig_cpus": orig_cpus,
                "orig_nice": orig_nice,
            }
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="ARBITER",
                    event_type="LOCK_ACQUIRED",
                    message=f"PID {pid} ({proc.name()}) dikunci ke Cores {target_cpus} oleh '{requester}' (Prio {req_prio})",
                    level="INFO",
                    data={"pid": pid, "cpus": target_cpus, "requester": requester, "priority": req_prio},
                )
            except Exception:
                pass
            return True
        except psutil.NoSuchProcess:
            _ACTIVE_AFFINITY_STATE.pop(pid, None)
            return False
        except psutil.AccessDenied:
            mark_pid_protected(pid, "request_affinity_cpu_affinity")
            _ACTIVE_AFFINITY_STATE.pop(pid, None)
            return False
        except Exception:
            return False


def release_affinity(
    pid: int,
    requester: str | None = None,
    force: bool = False,
    restore_original: bool = True
) -> bool:
    """
    Melepaskan lock affinity PID tertentu oleh requester dan memulihkan affinity serta prioritas asli (R11-06).
    """
    with _ARBITER_LOCK:
        if pid in _ACTIVE_AFFINITY_STATE:
            st = _ACTIVE_AFFINITY_STATE[pid]
            if force or requester is None or st.get("requester") == requester:
                popped = _ACTIVE_AFFINITY_STATE.pop(pid)
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="ARBITER",
                        event_type="LOCK_RELEASED",
                        message=f"Lock PID {pid} dilepaskan oleh '{requester or 'ALL'}'",
                        level="INFO",
                        data={"pid": pid, "requester": requester},
                    )
                except Exception:
                    pass

                if restore_original:
                    orig_cpus = popped.get("orig_cpus")
                    orig_nice = popped.get("orig_nice")
                    ctime = popped.get("create_time")
                    if orig_cpus:
                        try:
                            proc = psutil.Process(pid)
                            if not ctime or abs(proc.create_time() - ctime) <= 0.05:
                                proc.cpu_affinity(orig_cpus)
                                if orig_nice is not None:
                                    proc.nice(orig_nice)
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                        except Exception:
                            pass
                return True
        return False


request_affinity_lock = request_affinity
release_affinity_lock = release_affinity


def reset_all_affinity_locks(
    keep_audio_sanctuary: bool = True,
    requester_filter: Any = None,
    restore_original: bool = True
) -> list[int]:
    """
    Melepaskan lock affinity untuk proses yang tercatat,
    mengembalikan affinity dan priority ke nilai aslinya (R11-06).
    Jika requester_filter ditentukan, hanya proses yang dikunci oleh requester tersebut yang dilepas.
    """
    total_cpus = psutil.cpu_count(logical=True) or 16
    sanctuary_cores = {total_cpus - 2, total_cpus - 1} if total_cpus >= 8 else set()
    allowed_cores = [c for c in range(total_cpus) if c not in sanctuary_cores]
    released_pids = []

    filter_set = None
    if requester_filter is not None:
        if isinstance(requester_filter, (set, list, tuple)):
            filter_set = set(requester_filter)
        else:
            filter_set = {str(requester_filter)}

    with _ARBITER_LOCK:
        pids_to_clear = []
        for pid, state in list(_ACTIVE_AFFINITY_STATE.items()):
            req = state.get("requester")
            if keep_audio_sanctuary and req == "audio_sanctuary":
                continue
            if filter_set is not None and req not in filter_set:
                continue
            pids_to_clear.append((pid, state))

        for pid, _ in pids_to_clear:
            _ACTIVE_AFFINITY_STATE.pop(pid, None)
            released_pids.append(pid)

    for pid, state in pids_to_clear:
        ctime = state.get("create_time")
        requester = state.get("requester")
        orig_cpus = state.get("orig_cpus")
        orig_nice = state.get("orig_nice")
        try:
            p = psutil.Process(pid)
            if ctime and abs(p.create_time() - ctime) > 0.05:
                # PID has been recycled by Windows OS
                continue
            if restore_original and orig_cpus:
                p.cpu_affinity(orig_cpus)
                if orig_nice is not None:
                    p.nice(orig_nice)
            else:
                target_reset = list(range(total_cpus)) if requester == "audio_sanctuary" else allowed_cores
                p.cpu_affinity(target_reset)
                p.nice(psutil.NORMAL_PRIORITY_CLASS)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        except Exception:
            pass

    return released_pids


def get_affinity_status(pid: int | None = None) -> dict | None:
    """
    Mendapatkan pemilik lock affinity saat ini untuk PID tertentu.
    Jika pid is None, mengembalikan salinan seluruh status aktif {pid: state}.
    """
    with _ARBITER_LOCK:
        if pid is None:
            return dict(_ACTIVE_AFFINITY_STATE)
        return _ACTIVE_AFFINITY_STATE.get(pid)


def get_arbiter_summary() -> str:
    """
    Mengembalikan ringkasan status CPU affinity untuk UI/HUD (R18-05, R19-07).
    Memprioritaskan core aktual game yang di-pin oleh sentinel jika ada.
    """
    with _ARBITER_LOCK:
        if not _ACTIVE_AFFINITY_STATE:
            return "DEFAULT"

        # 1. Prioritize active game pinned by sentinel / frame pacer
        for pid, st in _ACTIVE_AFFINITY_STATE.items():
            if st.get("requester") in ("sentinel", "frame_pacer", "manual"):
                cpus = sorted(list(st.get("cpus", [])))
                if cpus:
                    if len(cpus) > 1 and cpus == list(range(cpus[0], cpus[-1] + 1)):
                        return f"GAME: core {cpus[0]}-{cpus[-1]}"
                    return f"GAME: core {','.join(map(str, cpus[:4]))}"

        requesters = {st.get("requester") for st in _ACTIVE_AFFINITY_STATE.values() if st.get("requester")}
        if "streamer_optimizer" in requesters or "dynamic_scheduler" in requesters:
            return "CCX SPLIT"
        if "frame_pacer" in requesters:
            return "PACER LOCK"
        if "audio_sanctuary" in requesters:
            return "AUDIO SANCTUARY"
        return "MANAGED"


def clear_stale_pids():
    """
    Membersihkan PID usang yang sudah di-terminate oleh sistem.
    """
    with _ARBITER_LOCK:
        stale = [p for p in _ACTIVE_AFFINITY_STATE if not psutil.pid_exists(p)]
        for p in stale:
            _ACTIVE_AFFINITY_STATE.pop(p, None)


def check_and_correct_affinity_drift() -> list[dict]:
    """
    Membandingkan alokasi affinity aktual di OS dengan state yang tercatat di arbiter.
    Jika terjadi penyimpangan (drift) akibat intervensi eksternal atau Windows power policy,
    lakukan penegakan ulang (re-enforce) secara deterministik.
    """
    clear_stale_pids()
    corrections = []

    with _ARBITER_LOCK:
        items = list(_ACTIVE_AFFINITY_STATE.items())

    for pid, state in items:
        target_cpus = state.get("cpus")
        if not target_cpus:
            continue
        try:
            from core import ac_policy
            if ac_policy.is_ac_pid(pid) or is_pid_protected(pid):
                with _ARBITER_LOCK:
                    _ACTIVE_AFFINITY_STATE.pop(pid, None)
                continue
        except Exception:
            pass
        try:
            proc = psutil.Process(pid)
            if proc.create_time() != state.get("create_time"):
                with _ARBITER_LOCK:
                    _ACTIVE_AFFINITY_STATE.pop(pid, None)
                continue

            actual_aff = set(proc.cpu_affinity())
            expected_set = set(target_cpus)
            if actual_aff != expected_set:
                pname = proc.name().lower()
                is_audio = pname in ("audiodg.exe", "sokara_rnnoise_pro.exe", "rnnoise.exe") or "sokara_rnnoise" in pname
                prio = state.get("priority", 0)

                # Koreksi drift jika prioritas >= 40 (mumu_optimizer, dynamic_scheduler, sentinel, ke atas) atau proses audio sanctuary
                if is_audio or prio >= 40:
                    with _ARBITER_LOCK:
                        cur_state = _ACTIVE_AFFINITY_STATE.get(pid)
                        if not cur_state or cur_state.get("priority", 0) > prio or cur_state.get("cpus") != target_cpus:
                            continue
                        proc.cpu_affinity(target_cpus)

                    corrections.append({
                        "pid": pid,
                        "name": proc.name(),
                        "expected": target_cpus,
                        "actual": sorted(list(actual_aff)),
                        "corrected": True
                    })
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="ARBITER",
                            event_type="DRIFT_CORRECTED",
                            message=f"Drift CPU affinity PID {pid} ({proc.name()}) dikoreksi ke Cores {target_cpus}",
                            level="WARNING",
                            data={"pid": pid, "name": proc.name(), "expected": target_cpus, "actual": sorted(list(actual_aff))},
                        )
                    except Exception:
                        pass
        except psutil.NoSuchProcess:
            with _ARBITER_LOCK:
                _ACTIVE_AFFINITY_STATE.pop(pid, None)
        except psutil.AccessDenied:
            mark_pid_protected(pid, "drift_check_access_denied")
            with _ARBITER_LOCK:
                _ACTIVE_AFFINITY_STATE.pop(pid, None)
        except Exception:
            continue

    return corrections


_DRIFT_MONITOR_RUNNING = False
_DRIFT_MONITOR_THREAD = None
_DRIFT_STOP_EVENT = threading.Event()


def start_drift_monitor(interval_s: float = 15.0):
    """
    Menjalankan background watchdog thread untuk memantau drift CPU affinity secara periodik.
    """
    global _DRIFT_MONITOR_RUNNING, _DRIFT_MONITOR_THREAD, _DRIFT_STOP_EVENT

    if _DRIFT_MONITOR_THREAD and _DRIFT_MONITOR_THREAD.is_alive():
        return

    _DRIFT_STOP_EVENT.clear()
    _DRIFT_MONITOR_RUNNING = True

    def _monitor_loop():
        while _DRIFT_MONITOR_RUNNING:
            if _DRIFT_STOP_EVENT.wait(timeout=interval_s):
                break
            try:
                check_and_correct_affinity_drift()
            except Exception:
                pass

    _DRIFT_MONITOR_THREAD = threading.Thread(target=_monitor_loop, daemon=True, name="AffinityDriftMonitor")
    _DRIFT_MONITOR_THREAD.start()


def stop_drift_monitor():
    """Menghentikan background drift monitor secara instan via event."""
    global _DRIFT_MONITOR_RUNNING, _DRIFT_STOP_EVENT, _DRIFT_MONITOR_THREAD
    _DRIFT_MONITOR_RUNNING = False
    _DRIFT_STOP_EVENT.set()
    if _DRIFT_MONITOR_THREAD and _DRIFT_MONITOR_THREAD.is_alive():
        try:
            _DRIFT_MONITOR_THREAD.join(timeout=0.20)
        except Exception:
            pass
    _DRIFT_MONITOR_THREAD = None

