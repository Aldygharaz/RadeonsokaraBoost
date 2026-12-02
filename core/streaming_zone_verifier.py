"""
core/streaming_zone_verifier.py
Streaming CCX Zone Verifier & Non-Interference Multi-App Enforcer (Round 11 Hardened).
Memastikan kepatuhan partisi Dual-CCX (Ryzen 7 3700X / Multi-Core):
- CCX0 (Cores 0-7): 100% Eksklusif untuk Game & MuMu Player (L3 Cache 16MB)
- CCX1 (Cores 8-13): Eksklusif untuk TikTok LIVE Studio, OBS Studio, Streamlabs, dan seluruh sub-proses encoder (Cores 8-13)
- Cores 14-15: Perlindungan mutlak Audio Sanctuary (audiodg.exe & sokara_rnnoise_pro.exe)

Invariants (R11-01, R11-02, R11-03, R11-07):
1. Exact lowercase matching for streaming root exes (zero substring false positives: obsidian.exe & ColorPicker strictly immune).
2. Elimination of 2-thread micro-zoning: all streaming apps receive full CCX1 non-sanctuary zone (Cores 8-13 on 16T).
3. Game affinity decisions strictly delegate to core.affinity_policy.decide_game_cpus (never hardcode 0-7 for heavy AAA games).
4. All handle operations on games are gated through core.ac_policy.allow_handle_ops.
"""

import os
import psutil
import logging
import threading
import time
from typing import List, Dict, Any, Set

from core.affinity_policy import (
    EXACT_STREAMING_ROOT_APPS,
    EXACT_STREAMING_CHILD_EXES,
    OBSBOT_CAMERA_EXES,
    AUDIO_SANCTUARY_EXES,
    NON_STREAMING_WHITELIST,
    get_topology_info,
    decide_game_cpus,
    decide_streaming_cpus,
)
from core import ac_policy

# Retain backward-compatible alias sets for external callers/tests
STREAMING_TARGET_KEYWORDS = set(EXACT_STREAMING_ROOT_APPS) | set(EXACT_STREAMING_CHILD_EXES)
OBSBOT_CAMERA_TARGETS = set(OBSBOT_CAMERA_EXES)
AUDIO_SANCTUARY_NAMES = set(AUDIO_SANCTUARY_EXES)


def _get_system_zones() -> Dict[str, Any]:
    """
    R11-03: Derives system CCX zones without 2-thread micro-zoning.
    Streaming processes receive the full CCX1 non-sanctuary zone (Cores 8-13 on 16T).
    """
    topo = get_topology_info()
    total = topo["total"]
    half = topo["half"]
    game_zone = set(topo["ccx0_cores"])
    sanctuary_cores = set(topo["sanctuary_cores"])
    stream_cores = list(topo["ccx1_stream_cores"])

    return {
        "total": total,
        "game_zone": game_zone,
        "encoder_zone": stream_cores,       # Full CCX1 non-sanctuary zone (e.g. [8, 9, 10, 11, 12, 13])
        "camera_zone": stream_cores,        # Full CCX1 non-sanctuary zone
        "browser_zone": stream_cores,       # Full CCX1 non-sanctuary zone
        "stream_aux_zone": stream_cores,    # Full CCX1 non-sanctuary zone
        "sanctuary_cores": sanctuary_cores,
    }


def get_active_streaming_pids() -> Dict[int, Dict[str, Any]]:
    """
    R11-02: Menemukan seluruh proses streaming aktif (TikTok LIVE Studio, OBS, Streamlabs, OBSBOT)
    dengan pencocokan nama file eksak (exact match).
    Substrings seperti 'obs' TIDAK AKAN mencocokkan 'obsidian.exe', dan 'colorpicker' tidak mencocokkan PowerToys.
    """
    found: Dict[int, Dict[str, Any]] = {}
    candidate_roots: List[psutil.Process] = []

    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if not pname or pname in AUDIO_SANCTUARY_NAMES or "sokara_rnnoise" in pname:
                continue

            # Immunity whitelist check (R11-02 negative guarantee)
            if pname in NON_STREAMING_WHITELIST or "obsidian" in pname or "colorpicker" in pname:
                continue

            is_camera = pname in OBSBOT_CAMERA_TARGETS
            is_root_stream = pname in EXACT_STREAMING_ROOT_APPS

            if is_camera or is_root_stream:
                pid = proc.info["pid"]
                found[pid] = {
                    "pid": pid,
                    "name": proc.info["name"],
                    "is_child": False,
                    "is_camera": is_camera,
                }
                candidate_roots.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        except Exception:
            continue

    # Inspect children of legitimate root streaming processes
    for rproc in candidate_roots:
        try:
            children = rproc.children(recursive=True)
            for child in children:
                try:
                    cpname = (child.name() or "").lower()
                    if cpname in AUDIO_SANCTUARY_NAMES or "sokara_rnnoise" in cpname:
                        continue
                    if cpname in NON_STREAMING_WHITELIST or "obsidian" in cpname or "colorpicker" in cpname:
                        continue
                    is_c_cam = cpname in OBSBOT_CAMERA_TARGETS or found.get(rproc.pid, {}).get("is_camera", False)
                    found[child.pid] = {
                        "pid": child.pid,
                        "name": child.name(),
                        "is_child": True,
                        "parent_pid": rproc.pid,
                        "is_camera": is_c_cam,
                    }
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            pass

    return found


def verify_streaming_zone_assignments() -> List[Dict[str, Any]]:
    """
    Memeriksa kepatuhan alokasi core streaming dan game aktif.
    R11-01: Verifikasi game mengacu pada decide_game_cpus (bukan hardcoded 0-7).
    """
    zones = _get_system_zones()
    streaming_procs = get_active_streaming_pids()
    mismatches = []

    for pid, info in streaming_procs.items():
        try:
            proc = psutil.Process(pid)
            curr_aff = set(proc.cpu_affinity())
            is_camera = info.get("is_camera", False)

            # Pelanggaran CCX0 atau Audio Sanctuary
            overlap_with_game = curr_aff.intersection(zones["game_zone"])
            overlap_with_audio = curr_aff.intersection(zones["sanctuary_cores"])

            if overlap_with_game or overlap_with_audio:
                mismatches.append({
                    "pid": pid,
                    "name": info["name"],
                    "is_child": info.get("is_child", False),
                    "is_camera": is_camera,
                    "current_affinity": sorted(list(curr_aff)),
                    "overlap_game": sorted(list(overlap_with_game)),
                    "overlap_audio": sorted(list(overlap_with_audio)),
                    "overlap_encoder": [],
                })
        except Exception:
            continue

    # Pemeriksaan proses game aktif jika streaming sedang berlangsung (R11-01)
    if streaming_procs:
        try:
            from core import realtime_game_sentinel
            inst = getattr(realtime_game_sentinel, "_SENTINEL_INSTANCE", None)
            game_pid = getattr(inst, "active_pid", 0) if inst else 0
            if game_pid > 0 and psutil.pid_exists(game_pid):
                gproc = psutil.Process(game_pid)
                gname = gproc.name().lower()

                # R11-07: Anti-cheat gate check
                if ac_policy.allow_handle_ops(gname, pid=game_pid):
                    gaff = set(gproc.cpu_affinity())
                    expected_cpus = set(decide_game_cpus(gname, context={"streaming": True}))
                    if expected_cpus and gaff != expected_cpus:
                        mismatches.append({
                            "pid": game_pid,
                            "name": gproc.name(),
                            "is_child": False,
                            "is_camera": False,
                            "is_game": True,
                            "current_affinity": sorted(list(gaff)),
                            "expected_affinity": sorted(list(expected_cpus)),
                            "overlap_game": [],
                            "overlap_audio": sorted(list(gaff.intersection(zones["sanctuary_cores"]))),
                            "overlap_encoder": sorted(list(gaff - expected_cpus)),
                        })
        except Exception:
            pass

    return mismatches


def enforce_streaming_zone_assignments(streaming_procs: Dict[int, Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
    """
    R11-01 & R11-03: Menertibkan kembali alokasi CPU untuk streaming dan game:
    - Seluruh proses streaming dipindahkan ke full CCX1 non-sanctuary zone (Cores 8-13 on 16T).
    - Game aktif dipindahkan sesuai hasil Single Source of Truth decide_game_cpus.
    - Anti-cheat dicek sebelum menyentuh handle proses game.
    """
    zones = _get_system_zones()
    if streaming_procs is None:
        streaming_procs = get_active_streaming_pids()
    remediated = []

    try:
        from core import affinity_arbiter
    except ImportError:
        affinity_arbiter = None

    # 1. Enforce streaming processes to full CCX1 non-sanctuary zone
    target_stream_cpus = zones["encoder_zone"]  # e.g. [8, 9, 10, 11, 12, 13]

    for pid, info in streaming_procs.items():
        try:
            proc = psutil.Process(pid)
            curr_aff = set(proc.cpu_affinity())
            overlap_with_game = curr_aff.intersection(zones["game_zone"])
            overlap_with_audio = curr_aff.intersection(zones["sanctuary_cores"])
            is_camera = info.get("is_camera", False)

            needs_remediation = (
                bool(overlap_with_game) or
                bool(overlap_with_audio) or
                len(curr_aff) == zones["total"] or
                curr_aff != set(target_stream_cpus)
            )

            if needs_remediation:
                requester = "camera_zone" if is_camera else "streamer_optimizer"
                if affinity_arbiter:
                    affinity_arbiter.request_affinity(
                        pid=pid,
                        cpus=target_stream_cpus,
                        requester=requester,
                        force=False,
                        known_name=info.get("name"),
                    )
                else:
                    proc.cpu_affinity(target_stream_cpus)

                try:
                    proc.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                except Exception:
                    pass

                remediated.append({
                    "pid": pid,
                    "name": info["name"],
                    "enforced_cpus": target_stream_cpus,
                    "is_camera": is_camera,
                })
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            try:
                from core.affinity_arbiter import mark_pid_protected
                mark_pid_protected(pid, "streaming_zone_access_denied")
            except Exception:
                pass
            continue
        except Exception:
            continue

    # 2. Enforce active game process according to single policy (R11-01 & R11-07)
    if streaming_procs:
        try:
            from core import realtime_game_sentinel
            inst = getattr(realtime_game_sentinel, "_SENTINEL_INSTANCE", None)
            game_pid = getattr(inst, "active_pid", 0) if inst else 0
            if game_pid > 0 and not ac_policy.is_ac_pid(game_pid) and (getattr(inst, "_active_is_ac", False) is not True) and psutil.pid_exists(game_pid):
                raw_gname = getattr(inst, "active_proc_name", "")
                sentinel_gname = raw_gname.strip().lower() if isinstance(raw_gname, str) else ""
                if sentinel_gname and not ac_policy.allow_handle_ops(sentinel_gname, pid=game_pid):
                    return remediated
                gproc = psutil.Process(game_pid)
                gname = sentinel_gname or gproc.name().lower()

                # Anti-cheat check: do not intervene if protected (R11-07)
                if ac_policy.allow_handle_ops(gname, pid=game_pid):
                    target_game_cpus = decide_game_cpus(gname, context={"streaming": True})
                    if target_game_cpus:
                        gaff = set(gproc.cpu_affinity())
                        if gaff != set(target_game_cpus):
                            if affinity_arbiter:
                                affinity_arbiter.request_affinity(
                                    pid=game_pid,
                                    cpus=target_game_cpus,
                                    requester="streamer_optimizer",
                                    force=False,
                                    known_name=gname,
                                )
                            else:
                                gproc.cpu_affinity(target_game_cpus)
                            remediated.append({
                                "pid": game_pid,
                                "name": gproc.name(),
                                "enforced_cpus": target_game_cpus,
                                "is_camera": False,
                                "is_game": True,
                            })
        except Exception:
            pass

    return remediated


_VERIFIER_RUNNING = False
_VERIFIER_THREAD = None
_VERIFIER_STOP_EVENT = threading.Event()


def trigger_immediate_enforce() -> List[Dict[str, Any]]:
    """Memicu penertiban zonasi CCX streaming secara instan tanpa menunggu siklus watchdog."""
    try:
        return enforce_streaming_zone_assignments()
    except Exception:
        return []


def start_streaming_zone_verifier(interval_s: float = 15.0):
    """
    Background watchdog yang menjaga kedisiplinan zonasi CCX saat livestream aktif.
    """
    global _VERIFIER_RUNNING, _VERIFIER_THREAD
    if _VERIFIER_THREAD and _VERIFIER_THREAD.is_alive():
        return

    _VERIFIER_STOP_EVENT.clear()
    _VERIFIER_RUNNING = True

    def _loop():
        while _VERIFIER_RUNNING:
            sleep_time = interval_s
            try:
                active_procs = get_active_streaming_pids()
                if active_procs:
                    enforce_streaming_zone_assignments(streaming_procs=active_procs)
                    sleep_time = min(5.0, interval_s)
                else:
                    sleep_time = interval_s
            except Exception:
                pass

            if _VERIFIER_STOP_EVENT.wait(timeout=sleep_time):
                break

    _VERIFIER_THREAD = threading.Thread(target=_loop, daemon=True, name="StreamingZoneVerifier")
    _VERIFIER_THREAD.start()


def stop_streaming_zone_verifier():
    """Menghentikan streaming zone verifier."""
    global _VERIFIER_RUNNING, _VERIFIER_STOP_EVENT, _VERIFIER_THREAD
    _VERIFIER_RUNNING = False
    _VERIFIER_STOP_EVENT.set()
    if _VERIFIER_THREAD and _VERIFIER_THREAD.is_alive():
        try:
            _VERIFIER_THREAD.join(timeout=0.20)
        except Exception:
            pass
    _VERIFIER_THREAD = None


class StreamingZoneVerifier:
    """Class wrapper for Streaming Zone Verifier operations."""

    @staticmethod
    def get_system_zones():
        return _get_system_zones()

    @staticmethod
    def get_active_streaming_pids():
        return get_active_streaming_pids()

    @staticmethod
    def verify_streaming_zone_assignments():
        return verify_streaming_zone_assignments()

    @staticmethod
    def enforce_streaming_zone_assignments():
        return enforce_streaming_zone_assignments()

    @classmethod
    def verify_active_streaming_zones(cls, auto_heal: bool = False):
        mismatches = verify_streaming_zone_assignments()
        remediated = []
        if auto_heal and mismatches:
            remediated = enforce_streaming_zone_assignments()
        return {
            "healthy": len(mismatches) == 0,
            "violations": mismatches,
            "remediated": remediated,
        }
