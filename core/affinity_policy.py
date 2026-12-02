"""
core/affinity_policy.py
Single Source of Truth CPU Affinity & Zone Allocation Policy (Round 11 Hardened).
Consolidates CPU core allocations across Dynamic Scheduler, Streamer Optimizer,
Streaming Zone Verifier, Realtime Game Sentinel, and Frame Pacer.

Invariants:
1. Audio Sanctuary (Cores 14 & 15 on >=12T CPUs) is inviolable and never allocated to games or streamers.
2. Full CCX1 non-sanctuary zone (Cores 8-13 on 16T CPUs) is granted to streaming processes without 2-thread micro-zoning.
3. Heavy multi-threaded AAA games (Battlefield, Cyberpunk, Delta Force, Starfield, etc.) receive 14T (0-13)
   to prevent 8T saturation choke, even during live streaming.
4. Single-CCX / esports titles (CS2, Valorant) are allocated CCX0 (Cores 0-7) for maximum L3 cache locality.
5. All anti-cheat protected titles are gated through ac_policy.allow_handle_ops.
"""

import os
import time
import threading
import logging
import psutil
from typing import List, Set, Dict, Any, Optional

_logger = logging.getLogger(__name__)
_TOPO_LOCK = threading.Lock()
_CACHED_TOPO_BY_THREADS: Dict[int, Dict[str, Any]] = {}
_STREAM_CACHE_LOCK = threading.Lock()
_STREAM_CACHE_TS: float = 0.0
_STREAM_CACHE_VAL: bool = False

# Multi-threaded elastic engines that require >8 threads to avoid frame drops
MULTI_THREAD_16T_GAMES: Set[str] = {
    "bf.exe", "bf1.exe", "bfv.exe", "bf2042.exe", "bf4.exe", "bf6.exe",
    "bf1-win64-shipping.exe", "bfv-win64-shipping.exe", "bf2042-win64-shipping.exe", "bf6-win64-shipping.exe",
    "redsec.exe", "redsec-win64-shipping.exe", "battlefield.exe", "battlefield2042.exe",
    "cyberpunk2077.exe", "rdr2.exe", "starfield.exe", "cod.exe", "cod2024.exe", "callofduty.exe",
    "deltaforce.exe", "deltaforceclient-win64-shipping.exe", "dfclient.exe",
    "crimsondesert.exe", "crimsondesert-win64-shipping.exe"
}

# Exact lowercase executable names for streaming applications (R11-02: Zero substring hazards)
EXACT_STREAMING_ROOT_APPS: Set[str] = {
    "obs64.exe",
    "obs32.exe",
    "obs.exe",
    "streamlabs obs.exe",
    "streamlabs desktop.exe",
    "streamlabs.exe",
    "tiktok live studio.exe",
    "live_studio.exe",
    "ttlive.exe",
    "prism live studio.exe",
    "prismlivestudio.exe",
    "xsplit.exe",
    "xsplit.core.exe",
    "twitchstudio.exe",
}

# Subprocesses legitimately spawned by streaming suites
EXACT_STREAMING_CHILD_EXES: Set[str] = {
    "obs-browser-page.exe",
    "obs-browser.exe",
    "obs-ffmpeg-mux.exe",
    "ffmpeg-mux.exe",
    "mediasdk_server.exe",
    "dshow_server.exe",
    "game_helper_64.exe",
    "game_helper_32.exe",
    "aisdk_server.exe",
    "slobs-node.exe",
    "inject-helper64.exe",
    "inject-helper32.exe",
    "get-graphics-offsets64.exe",
    "get-graphics-offsets32.exe",
}

OBSBOT_CAMERA_EXES: Set[str] = {
    "obsbot_main.exe", "obsbot_center.exe", "obsbotcenter.exe", "obsbot.exe",
    "obsbot_webcam.exe", "obsbot webcam.exe", "obsbot_virtual_camera.exe", "obsbotvirtualcamera.exe",
    "rm-amf.exe", "ffmpeg-tool.exe"
}

AUDIO_SANCTUARY_EXES: Set[str] = {
    "audiodg.exe", "sokara_rnnoise_pro.exe", "rnnoise.exe", "rnnnoise.exe"
}

# Known non-streaming applications that must NEVER be treated as streaming apps
NON_STREAMING_WHITELIST: Set[str] = {
    "obsidian.exe",
    "powertoys.colorpickerui.exe",
    "colorpicker.exe",
    "code.exe",
    "antigravity.exe",
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
}


def get_topology_info() -> Dict[str, Any]:
    """
    Derives CPU topology, CCX boundaries, and Audio Sanctuary configuration.
    R11-08: On CPUs with < 12 logical threads, Audio Sanctuary is automatically disabled
    to prevent allocating 25%+ of the CPU to audio.
    """
    total = psutil.cpu_count(logical=True) or 8
    with _TOPO_LOCK:
        cached = _CACHED_TOPO_BY_THREADS.get(total)
        if cached is not None:
            return {
                "total": cached["total"],
                "half": cached["half"],
                "ccx0_cores": list(cached["ccx0_cores"]),
                "sanctuary_enabled": cached["sanctuary_enabled"],
                "sanctuary_cores": list(cached["sanctuary_cores"]),
                "all_non_sanctuary": list(cached["all_non_sanctuary"]),
                "ccx1_stream_cores": list(cached["ccx1_stream_cores"]),
            }

    half = max(1, total // 2)

    # Cores 0..half-1 are CCX0 (Gaming Die on Dual-CCX)
    ccx0_cores = list(range(half))

    # Audio Sanctuary: Cores total-2 and total-1 only if total >= 12
    sanctuary_enabled = (total >= 12)
    sanctuary_cores = [total - 2, total - 1] if sanctuary_enabled else []

    # Non-sanctuary cores available for workload
    all_non_sanctuary = [c for c in range(total) if c not in sanctuary_cores]

    # CCX1 non-sanctuary cores (for streaming, encoders, background)
    ccx1_stream_cores = [c for c in range(half, total) if c not in sanctuary_cores]
    if not ccx1_stream_cores:
        ccx1_stream_cores = list(range(half, total))

    topo = {
        "total": total,
        "half": half,
        "ccx0_cores": ccx0_cores,
        "sanctuary_enabled": sanctuary_enabled,
        "sanctuary_cores": sanctuary_cores,
        "all_non_sanctuary": all_non_sanctuary,
        "ccx1_stream_cores": ccx1_stream_cores,
    }
    with _TOPO_LOCK:
        _CACHED_TOPO_BY_THREADS[total] = topo
    return {
        "total": total,
        "half": half,
        "ccx0_cores": list(ccx0_cores),
        "sanctuary_enabled": sanctuary_enabled,
        "sanctuary_cores": list(sanctuary_cores),
        "all_non_sanctuary": list(all_non_sanctuary),
        "ccx1_stream_cores": list(ccx1_stream_cores),
    }


def is_streaming_active() -> bool:
    """Checks if any verified streaming application root process is running (2s TTL cached fallback)."""
    try:
        from core import streamer_optimizer
        if hasattr(streamer_optimizer, "is_streaming_app_running"):
            return bool(streamer_optimizer.is_streaming_app_running())
    except Exception as e_st:
        _logger.debug(f"streamer_optimizer check skipped: {e_st}")

    global _STREAM_CACHE_TS, _STREAM_CACHE_VAL
    now_m = time.monotonic()
    with _STREAM_CACHE_LOCK:
        if (now_m - _STREAM_CACHE_TS) < 2.0 and _STREAM_CACHE_TS > 0.0:
            return _STREAM_CACHE_VAL

    found = False
    for proc in psutil.process_iter(["name"]):
        try:
            pn = (proc.info.get("name") or "").lower()
            if pn in NON_STREAMING_WHITELIST:
                continue
            if pn in EXACT_STREAMING_ROOT_APPS:
                found = True
                break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    with _STREAM_CACHE_LOCK:
        _STREAM_CACHE_TS = time.monotonic()
        _STREAM_CACHE_VAL = found
    return found


def decide_game_cpus(game_exe: str, context: Optional[Dict[str, Any]] = None) -> List[int]:
    """
    Single Source of Truth for Game CPU Affinity Policy (R11-01).
    All subsystems (dynamic_scheduler, streamer_optimizer, streaming_zone_verifier,
    realtime_game_sentinel, frame_pacer) must query this function.

    Args:
        game_exe: Name of the game binary (e.g. 'bf6.exe', 'cs2.exe').
        context: Optional dict with keys:
            - 'streaming': bool (is livestreaming active)
            - 'pacer_engine': str ('rtss', 'precision', etc.)
            - 'ac_protected': bool (anti-cheat status)
            - 'topology': dict (from get_topology_info())
            - 'force_all_threads': bool

    Returns:
        List of integer CPU logical core indices.
        Guaranteed to NEVER include Audio Sanctuary cores (Cores 14 & 15).
    """
    topo = (context.get("topology") if context and "topology" in context else None) or get_topology_info()
    gname = os.path.basename(game_exe or "").strip().lower()

    if not gname:
        return list(topo["all_non_sanctuary"])

    # 1. Anti-Cheat bypass check if explicitly flagged in context
    if context and context.get("ac_protected") is True:
        return []

    # 2. Determine streaming state
    streaming = context.get("streaming") if context and "streaming" in context else is_streaming_active()

    # 3. Determine if game is an elastic multi-threaded engine
    is_multi_thread = (
        gname in MULTI_THREAD_16T_GAMES
        or any(k in gname for k in ("battlefield", "bf6", "bf2042", "deltaforce", "cyberpunk", "starfield"))
    )

    # 4. Check explicit user profile override (e.g. ALL_THREADS vs CCX0_ALL)
    force_all = context.get("force_all_threads", False) if context else False
    if force_all or is_multi_thread:
        # R11-01 / R11-03: Heavy AAA games receive ALL non-sanctuary threads (0..13 on 16T)
        # Even during live streaming, do NOT choke AAA games to 8T!
        return list(topo["all_non_sanctuary"])

    # 5. Esports / Single-CCX titles (CS2, Valorant, Overwatch, etc.)
    # Single-CCX gives highest cache locality and 0 cross-CCX cache invalidation
    if streaming:
        # When streaming is active and game is NOT multi-thread, confine game to CCX0
        return list(topo["ccx0_cores"])

    # Standalone gameplay: check if frame pacer is active
    pacer_engine = context.get("pacer_engine") if context else None
    if pacer_engine:
        # Pacing active on non-heavy game: CCX0 dedicated gaming die
        return list(topo["ccx0_cores"])

    # Default standalone: all non-sanctuary cores
    return list(topo["all_non_sanctuary"])


def decide_streaming_cpus(proc_name: str, is_camera: bool = False, topology: Optional[Dict[str, Any]] = None) -> List[int]:
    """
    R11-03: Single Source of Truth for Streaming Process Affinity.
    ELIMINATES the 2-thread micro-zoning that starved OBS compositing and audio mixing.
    Grants the full CCX1 non-sanctuary zone (Cores 8-13 on 16T CPUs).
    """
    topo = topology or get_topology_info()
    # Entire CCX1 non-sanctuary zone (Cores 8 to 13 on 16T CPUs)
    return list(topo["ccx1_stream_cores"])
