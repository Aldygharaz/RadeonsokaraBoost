"""
core/pacer_backend.py
Single Source of Truth & Mutual Exclusivity Router for Sokara FramePacer.
Enforces Round 7 & Round 8 Audit Rules:
- R8-02: Single Source of Truth Router storing current_engine() for all layers to read.
- R8-04: Graceful shutdown and liveness management (stops owned RTSS when no game is active).
- R8-08: Real success/limiter_active readback verification and warning reporting.
- R8-13: Pure effective_engine() with TTL cached preflight and zero polling spam logging.
"""

import os
import sys
import time
import threading
import logging
from typing import Dict, Any, Optional, List, Tuple

logger = logging.getLogger("core.pacer_backend")

from core import flight_recorder
from core import settings_store
from core import ac_policy
from core import rtss_pacer_engine
from core._env import is_test_environment

_ROUTER_LOCK = threading.RLock()

# R8-02: Single source of truth decision state
_CURRENT_DECISION: Dict[str, Any] = {
    "engine": "none",
    "game_exe": "",
    "target_fps": 0,
    "requested_fps": 0,
    "ts": 0.0,
}

# R8-13: Preflight cache with 60s TTL
_LAST_PREFLIGHT_CHECK = 0.0
_CACHED_PREFLIGHT_OK = True
_CACHED_PREFLIGHT_INFO: Dict[str, Any] = {}


def _check_preflight_cached() -> Tuple[bool, Dict[str, Any]]:
    global _LAST_PREFLIGHT_CHECK, _CACHED_PREFLIGHT_OK, _CACHED_PREFLIGHT_INFO
    if is_test_environment():
        ok = rtss_pacer_engine.rtss_preflight_ok()
        return ok, {"compatible": ok}

    now = time.time()
    if (now - _LAST_PREFLIGHT_CHECK) > 60.0 or not _CACHED_PREFLIGHT_INFO:
        _CACHED_PREFLIGHT_INFO = rtss_pacer_engine.rtss_preflight()
        _CACHED_PREFLIGHT_OK = _CACHED_PREFLIGHT_INFO.get("compatible", False)
        _LAST_PREFLIGHT_CHECK = now
    return _CACHED_PREFLIGHT_OK, _CACHED_PREFLIGHT_INFO


def current_engine() -> str:
    """
    Return the actively decided pacing engine ('rtss' | 'amd' | 'none') (R8-02).
    Read by all wrappers, watchdogs, and status checks without recomputing.
    """
    with _ROUTER_LOCK:
        eng = _CURRENT_DECISION.get("engine", "none")
        if eng and eng != "none":
            return eng

    # If uninitialized, fallback to effective_engine using active game from sentinel
    active_exe = ""
    try:
        from core.realtime_game_sentinel import get_active_game_info
        g = get_active_game_info()
        if g and g.get("active"):
            active_exe = g.get("proc_name", "")
    except Exception as e:
        flight_recorder.record_event("PACER_BACKEND", "SENTINEL_PROBE_ERR", f"Failed fetching sentinel info: {e}", level="DEBUG")
    return effective_engine(game_exe=active_exe)


def effective_engine(
    game_exe: str = "",
    force_profile_optin: bool = False,
    engine: Optional[str] = None,
) -> str:
    """
    Determine the effective pacing engine: 'rtss' | 'amd' | 'none'.
    R8-13: Pure function without polling log spam.
    Evaluates:
    1. Anti-cheat policy -> 'amd'
    2. Missing VC++ runtime dependencies -> 'amd'
    3. User configured engine setting -> 'rtss' or 'amd'
    """
    # 1. Anti-cheat policy
    if game_exe and ac_policy.is_anti_cheat_protected(game_exe, profile_override=force_profile_optin):
        return "amd"

    # 2. VC++ / MFC preflight
    preflight_ok, _ = _check_preflight_cached()
    if not preflight_ok:
        return "amd"

    # 3. Engine override or user configured preference
    user_choice = engine if engine else settings_store.get_setting("frame_pacer_engine", "rtss")
    if str(user_choice).lower() == "amd":
        return "amd"

    return "rtss"


def _frtc_neutralize() -> bool:
    """Neutralize AMD Driver FRTC registry limits during RTSS limiting (writes 0, preserves backup)."""
    return _frtc_off(neutralize=True)


def _frtc_off(neutralize: bool = False) -> bool:
    """Release or neutralize AMD Driver FRTC registry limits (restores backup when neutralize=False)."""
    try:
        from core import frame_pacer
        if hasattr(frame_pacer, "set_amd_hardware_pacing"):
            frame_pacer.set_amd_hardware_pacing(0, neutralize=neutralize)
            return True
    except Exception as e:
        err_tag = "FRTC_NEUTRALIZE_ERROR" if neutralize else "FRTC_OFF_ERROR"
        flight_recorder.record_event("PACER_BACKEND", err_tag, f"Failed to zero/neutralize AMD FRTC: {e}", level="WARN")
    return False


def _frtc_on(fps: int) -> bool:
    """Enable AMD Driver FRTC registry limits."""
    try:
        from core import frame_pacer
        if hasattr(frame_pacer, "set_amd_hardware_pacing"):
            frame_pacer.set_amd_hardware_pacing(fps)
            return True
    except Exception as e:
        flight_recorder.record_event("PACER_BACKEND", "FRTC_ON_ERROR", f"Failed to set AMD FRTC: {e}", level="WARN")
    return False


def current_decision() -> Dict[str, Any]:
    """Return a copy of the single source of truth decision state."""
    with _ROUTER_LOCK:
        return dict(_CURRENT_DECISION)


def _vrr_clamp(fps: int, hz: int, mode: str) -> Tuple[int, bool]:
    """
    R9-01, R20-P2-01: SSOT VRR / FreeSync ceiling clamp.
    mode: 'auto' | 'on' | 'off'
    """
    if fps <= 0 or hz <= 0 or mode == "off":
        return fps, False
    from core.display_vrr import vrr_status
    if mode == "auto" and vrr_status().get("supported") is not True:
        return fps, False
    from core import frame_pacer
    cap = frame_pacer.get_optimal_vrr_cap(hz)
    if cap > 0 and fps > cap:
        if fps > hz:
            allow_above = bool(settings_store.get_setting("pacer_allow_above_refresh", False))
            if allow_above:
                return fps, False
            flight_recorder.record_event(
                "PACER_BACKEND",
                "VRR_CLAMP_ABOVE_REFRESH",
                f"Clamped requested {fps} FPS above refresh rate ({hz}Hz) to {cap} FPS VRR ceiling",
                level="INFO",
                data={"requested": fps, "effective": cap, "hz": hz, "mode": mode}
            )
            return cap, True
        return cap, True
    return fps, False


def apply(
    fps: int,
    game_exe: str = "",
    sync_mode: int = 0,
    stealth_osd: Optional[bool] = None,
    force_profile_optin: bool = False,
    engine: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Apply pacing with strict mutual exclusivity:
    - If RTSS is chosen: AMD FRTC is zeroed first, then RTSS is paced.
    - If AMD FRTC is chosen: RTSS limit is released first, then AMD FRTC is set.
    R8-08: Returns true limiter_active and success reflecting verified readback.
    R9-01: Symmetrically applies _vrr_clamp for Auto and manual FPS caps.
    """
    global _CURRENT_DECISION
    with _ROUTER_LOCK:
        raw_fps = max(0, min(int(fps), 1000))
        warnings: List[str] = []

        # R16-P3-05: Synchronize with startup crash recovery reconcile before writing live state
        try:
            from core.session_journal import wait_for_recovery_done
            wait_for_recovery_done(timeout=5.0)
        except Exception as e_wait:
            logger.debug(f"Recovery wait error: {e_wait}")

        if raw_fps <= 0:
            return release_all(game_exe=game_exe)

        # R9-01: SSOT VRR ceiling clamping
        hz = 0
        try:
            from core import frame_pacer
            hz = frame_pacer.get_primary_monitor_refresh_rate()
        except Exception:
            hz = 0
        vrr_mode = str(settings_store.get_setting("display_vrr_mode", "auto")).lower()
        if is_test_environment() and vrr_mode == "auto" and os.environ.get("SOKARA_TEST_VRR_CLAMP") != "1":
            effective_fps, vrr_clamped = raw_fps, False
        else:
            effective_fps, vrr_clamped = _vrr_clamp(raw_fps, hz, vrr_mode)
        clean_fps = effective_fps

        eng = effective_engine(game_exe=game_exe, force_profile_optin=force_profile_optin, engine=engine)

        # R8-13: Log event only when decision or target changes
        prev_eng = _CURRENT_DECISION.get("engine")
        prev_fps = _CURRENT_DECISION.get("target_fps")
        if eng != prev_eng or clean_fps != prev_fps:
            if vrr_clamped:
                flight_recorder.record_event(
                    "PACER_BACKEND", "VRR_CLAMP",
                    f"Clamped requested {raw_fps} FPS to {clean_fps} FPS for {hz}Hz VRR display",
                    level="INFO",
                    data={"requested": raw_fps, "effective": clean_fps, "hz": hz, "mode": vrr_mode}
                )
            if eng == "amd" and game_exe and ac_policy.is_anti_cheat_protected(game_exe, profile_override=force_profile_optin):
                provider = ac_policy.get_anti_cheat_provider(game_exe) or "Kernel Anti-Cheat"
                flight_recorder.record_event(
                    "PACER_BACKEND", "AC_ENFORCE_AMD",
                    f"Protected title ({os.path.basename(game_exe)}) detected under {provider}; routing to native AMD FRTC",
                    level="INFO"
                )
            elif eng == "amd" and not _check_preflight_cached()[0]:
                missing = _check_preflight_cached()[1].get("missing", [])
                flight_recorder.record_event(
                    "PACER_BACKEND", "PREFLIGHT_FAIL_AMD",
                    f"RTSS runtimes missing ({', '.join(missing)}); routing to native AMD FRTC",
                    level="WARN"
                )

        # MODE A: RTSS ASYNC LIMITER
        if eng == "rtss":
            # 1. Turn off opponent limiter first (zero FRTC / neutralize)
            _frtc_neutralize()

            # 2. Apply RTSS pacing
            stealth = stealth_osd if stealth_osd is not None else bool(settings_store.get_setting("rtss_stealth_osd", True))
            try:
                r = rtss_pacer_engine.set_rtss_pacing(
                    clean_fps,
                    sync_mode=sync_mode,
                    stealth_osd=stealth,
                    game_exe=game_exe,
                )
            except Exception as e_rtss:
                flight_recorder.record_event(
                    "PACER_BACKEND",
                    "RTSS_EXCEPTION_FALLBACK",
                    f"rtss_pacer_engine.set_rtss_pacing raised exception: {e_rtss}; falling back to AMD FRTC",
                    level="ERROR",
                )
                r = {"applied": False, "message": str(e_rtss), "error": str(e_rtss)}

            limiter_active = bool(r.get("applied", False))

            # 3. Fallback to AMD FRTC if RTSS failed to apply
            if not limiter_active:
                flight_recorder.record_event(
                    "PACER_BACKEND",
                    "RTSS_FAIL_FALLBACK",
                    f"RTSS failed to apply ({r.get('message')}); falling back to native AMD FRTC",
                    level="WARN",
                )
                warnings.append(f"RTSS failed: {r.get('message')}; fallback to AMD FRTC")
                eng = "amd"
                limiter_active = _frtc_on(clean_fps)
                r["fallback_to_amd"] = True

            _CURRENT_DECISION = {
                "engine": eng,
                "game_exe": game_exe,
                "target_fps": clean_fps,
                "requested_fps": raw_fps,
                "ts": time.time(),
            }

            return {
                "engine": eng,
                "engine_effective": eng,
                "requested_fps": raw_fps,
                "effective_fps": clean_fps,
                "target_fps": clean_fps,
                "vrr_clamped": vrr_clamped,
                "limiter_active": limiter_active,
                "rtss_result": r,
                "fallback_to_amd": bool(r.get("fallback_to_amd", False)),
                "warnings": warnings,
                "success": limiter_active,
            }

        # MODE B: AMD DRIVER FRTC
        if eng == "amd":
            # 1. Release RTSS limit first (never touches AC protected games - R8-01, R16-P2-01)
            is_ac = ac_policy.is_anti_cheat_protected(game_exe) if game_exe else False
            if not is_ac:
                rtss_pacer_engine.release_limit(game_exe=game_exe)

            # R17-05: Auto-generate exclusion profiles for anti-cheat games including active game_exe
            try:
                extra = [game_exe] if (is_ac and game_exe) else None
                rtss_pacer_engine.ensure_ac_exclusion_profiles(extra_executables=extra)
            except Exception as e_ac:
                logger.debug(f"ensure_ac_exclusion_profiles error: {e_ac}")

            # R16-P2-01: If RTSS is owned by Sokara and running, stop it if no 3D game active
            try:
                if hasattr(rtss_pacer_engine, "is_rtss_owned") and rtss_pacer_engine.is_rtss_owned():
                    from core.realtime_game_sentinel import get_active_game_info
                    ginfo = get_active_game_info()
                    if not ginfo.get("active"):
                        rtss_pacer_engine.stop_rtss()
            except Exception as e_stop:
                logger.debug(f"RTSS stop check error: {e_stop}")

            # 2. Turn on AMD FRTC
            limiter_active = _frtc_on(clean_fps)

            _CURRENT_DECISION = {
                "engine": "amd",
                "game_exe": game_exe,
                "target_fps": clean_fps,
                "requested_fps": raw_fps,
                "ts": time.time(),
            }

            return {
                "engine": "amd",
                "engine_effective": "amd",
                "requested_fps": raw_fps,
                "effective_fps": clean_fps,
                "target_fps": clean_fps,
                "vrr_clamped": vrr_clamped,
                "limiter_active": limiter_active,
                "rtss_result": {"applied": False, "via": "none"},
                "warnings": warnings,
                "success": limiter_active,
            }

        return {
            "engine": "none",
            "engine_effective": "none",
            "requested_fps": raw_fps,
            "effective_fps": 0,
            "target_fps": 0,
            "vrr_clamped": False,
            "limiter_active": False,
            "warnings": ["Engine none chosen"],
            "success": False,
        }


def has_pending_frtc_backup() -> bool:
    """
    Checks if there are any active/pending FRTC registry backups in settings_store.
    Covers both HKCU (DVR) and HKLM subkeys (0000..0015) (R30-03, R31-01).
    """
    try:
        from core import settings_store
        hkcu_keys = ["ChillEnabled", "FRTC_Enable", "FRTC_TargetFPS", "TurboSync", "AntiLag"]
        for kname in hkcu_keys:
            if settings_store.get_setting(f"backup_HKCU_DVR_{kname}", None) is not None:
                return True
        hklm_keys = [
            "KMD_EnableChill", "ChillEnabled",
            "FRTC_Enable", "FRTC_TargetFPS", "KMD_MaxFrameRate",
            "ChillMinFPS", "ChillMaxFPS",
            "FlipQueueSize", "KMD_EnableFlipQueue",
            "AntiLag", "KMD_EnableAntiLag", "TurboSync"
        ]
        for i in range(16):
            subkey = f"{i:04d}"
            for kname in hklm_keys:
                if settings_store.get_setting(f"backup_{kname}_{subkey}", None) is not None:
                    return True
    except Exception as e:
        logger.debug(f"has_pending_frtc_backup error: {e}")
    return False


def release_all(game_exe: str = "", force: bool = False) -> Dict[str, Any]:
    """
    Release both limiters clean to guarantee uncapped performance.
    R8-04: If no game is active, stops owned RTSS to detach hooks.
    R30-07 / R31-01: Deduplicate rapid successive release calls when already idle and unpaced,
    unless force=True or pending FRTC backups exist in settings_store.
    """
    global _CURRENT_DECISION
    with _ROUTER_LOCK:
        # R30-07 / R31-01: If NOT forced, memory decision is already idle (target_fps == 0, engine none),
        # RTSS is not running, AND no pending FRTC registry backups remain, return early.
        if not force and _CURRENT_DECISION.get("target_fps", 0) <= 0 and _CURRENT_DECISION.get("engine", "none") == "none":
            rtss_alive = False
            try:
                rtss_alive = rtss_pacer_engine.is_rtss_running()
            except Exception:
                rtss_alive = False

            pending_backup = False
            try:
                pending_backup = has_pending_frtc_backup()
            except Exception:
                pending_backup = False

            if not rtss_alive and not pending_backup:
                return {
                    "engine": "none",
                    "engine_effective": "none",
                    "requested_fps": 0,
                    "target_fps": 0,
                    "limiter_active": False,
                    "released": True,
                    "success": True,
                    "skipped_duplicate": True,
                }

        # 1. Release RTSS limit (never launches RTSS)
        rtss_pacer_engine.release_limit(game_exe=game_exe)

        # 2. Release AMD FRTC
        _frtc_off()

        # R8-04: If no game is running, terminate owned RTSS to avoid hook pollution
        try:
            from core.realtime_game_sentinel import get_active_game_info
            ginfo = get_active_game_info()
            if not ginfo.get("active"):
                rtss_pacer_engine.stop_rtss()
        except Exception as e:
            flight_recorder.record_event("PACER_BACKEND", "STOP_RTSS_PROBE_ERR", f"Failed checking sentinel on release: {e}", level="DEBUG")

        _CURRENT_DECISION = {
            "engine": "none",
            "game_exe": game_exe,
            "target_fps": 0,
            "requested_fps": 0,
            "ts": time.time(),
        }

        flight_recorder.record_event("PACER_BACKEND", "RELEASE_ALL", f"Released all pacing limits for game='{game_exe}'")
        return {
            "engine": "none",
            "engine_effective": "none",
            "requested_fps": 0,
            "target_fps": 0,
            "limiter_active": False,
            "released": True,
            "success": True,
        }


def shutdown() -> None:
    """Shutdown routine upon application close or system teardown (R8-04)."""
    with _ROUTER_LOCK:
        release_all()
        rtss_pacer_engine.stop_rtss()


def reset_decision() -> None:
    """Reset the decision state cleanly for test isolation (R33)."""
    global _CURRENT_DECISION
    with _ROUTER_LOCK:
        _CURRENT_DECISION = {
            "engine": "none",
            "game_exe": "",
            "target_fps": 0,
            "requested_fps": 0,
            "ts": 0.0,
        }


release_all_pacing = release_all
