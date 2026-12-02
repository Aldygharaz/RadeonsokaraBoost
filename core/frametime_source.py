"""
core/frametime_source.py
Unified High-Precision Frametime & Telemetry Pipeline (R10-03 Hardened).
Aggregates real render frametimes across multiple prioritized data sources:
1. RTSS Shared Memory (RTSSSharedMemoryV2) - real in-game render frametime with sample deduplication (rtss_sampled).
2. PrecisionPacer DWM listener fallback (pacer_dwm, fresh=False; not true ETW).
3. PrecisionPacer estimate fallback (pacer_estimate, fresh=False).
"""

import time
import math
import collections
import threading
from typing import Dict, Any, Optional, List

_BUFFER_LOCK = threading.Lock()
_HISTORY_BUFFER = collections.deque(maxlen=120)
_LAST_SAMPLE_TIME = 0.0
_LAST_SAMPLE_FRAMES = 0
_LAST_SAMPLE_TIME1 = 0
_LAST_PID: Optional[int] = None
_LAST_SOURCE = ""
_CACHED_STATS: tuple[float, float, float, float, list] = (0.0, 0.0, 0.0, 0.0, [])


def reset_buffer() -> None:
    """Explicitly clear telemetry buffers across game or process transitions."""
    global _HISTORY_BUFFER, _LAST_SAMPLE_TIME, _LAST_SAMPLE_FRAMES, _LAST_SAMPLE_TIME1, _LAST_PID, _LAST_SOURCE, _CACHED_STATS
    with _BUFFER_LOCK:
        _HISTORY_BUFFER.clear()
        _LAST_SAMPLE_TIME = 0.0
        _LAST_SAMPLE_FRAMES = 0
        _LAST_SAMPLE_TIME1 = 0
        _LAST_PID = None
        _LAST_SOURCE = ""
        _CACHED_STATS = (0.0, 0.0, 0.0, 0.0, [])


def get_snapshot(target_pid: Optional[int] = None) -> Dict[str, Any]:
    """
    R10-03 Hardened: Retrieves current frametime snapshot with honest source attribution.
    - Dedupes RTSS frames using dwFrames / dwTime1.
    - Resets history on PID or source change.
    - Marks data stale (fresh=False) if no new frame arrives in >500ms.
    - Never uses synthetic defaults (no fake 120 FPS or fake 0.02ms jitter).
    - Labels: 'rtss_sampled', 'pacer_dwm', 'pacer_estimate'.
    """
    global _HISTORY_BUFFER, _LAST_SAMPLE_TIME, _LAST_SAMPLE_FRAMES, _LAST_SAMPLE_TIME1, _LAST_PID, _LAST_SOURCE, _CACHED_STATS
    now = time.perf_counter()

    with _BUFFER_LOCK:
        # 1. Try RTSS Shared Memory
        try:
            from core import pacer_backend
            current_eng = pacer_backend.current_engine()
            if current_eng != "amd":
                from core.rtss_pacer_engine import read_rtss_shared_memory
                shm = read_rtss_shared_memory(target_pid)
                if shm.get("connected") and shm.get("fps", 0.0) > 0.0:
                    active_pid = shm.get("active_pid", target_pid or 0)
                    # Reset buffer on PID change or source transition
                    if active_pid != _LAST_PID or _LAST_SOURCE != "rtss_sampled":
                        _HISTORY_BUFFER.clear()
                        _LAST_PID = active_pid
                        _LAST_SOURCE = "rtss_sampled"
                        _LAST_SAMPLE_FRAMES = 0
                        _LAST_SAMPLE_TIME1 = 0
                        _CACHED_STATS = (0.0, 0.0, 0.0, 0.0, [])

                    dw_frames = int(shm.get("dw_frames", 0))
                    dw_time1 = int(shm.get("dw_time1", 0))

                    fps = float(shm["fps"])
                    ft_ms = float(shm.get("frametime_ms") or (1000.0 / fps))

                    # Deduplication: only append sample if dwFrames advanced
                    is_new_sample = False
                    if dw_frames > 0:
                        if dw_frames != _LAST_SAMPLE_FRAMES or dw_time1 != _LAST_SAMPLE_TIME1:
                            _LAST_SAMPLE_FRAMES = dw_frames
                            _LAST_SAMPLE_TIME1 = dw_time1
                            _LAST_SAMPLE_TIME = now
                            _HISTORY_BUFFER.append(ft_ms)
                            is_new_sample = True
                    else:
                        # Fallback when dwFrames is 0 (mock or synthetic test environment)
                        if _LAST_SAMPLE_TIME == 0.0 or (now - _LAST_SAMPLE_TIME) >= 0.005:
                            _LAST_SAMPLE_TIME = now
                            _HISTORY_BUFFER.append(ft_ms)
                            is_new_sample = True

                    # Staleness check: mark not fresh if no new frame sample within 500ms
                    is_fresh = bool(_LAST_SAMPLE_TIME > 0.0 and (now - _LAST_SAMPLE_TIME) <= 0.5 and len(_HISTORY_BUFFER) > 0)

                    if is_new_sample or not _CACHED_STATS[4]:
                        hist = list(_HISTORY_BUFFER) or [ft_ms]
                        avg_ms = sum(hist) / max(1, len(hist))
                        sorted_hist = sorted(hist)
                        p99_idx = min(len(sorted_hist) - 1, int(len(sorted_hist) * 0.99))
                        p1_low_ms = sorted_hist[p99_idx]
                        worst_ms = sorted_hist[-1]
                        var = sum((x - avg_ms) ** 2 for x in hist) / max(1, len(hist))
                        stdev = math.sqrt(var)
                        _CACHED_STATS = (avg_ms, p1_low_ms, worst_ms, stdev, hist[-30:])
                    else:
                        avg_ms, p1_low_ms, worst_ms, stdev, _ = _CACHED_STATS

                    return {
                        "source": "rtss_sampled",
                        "fresh": is_fresh,
                        "fps": round(fps, 1),
                        "fps_avg": round(1000.0 / max(0.1, avg_ms), 1),
                        "frametime_ms": round(ft_ms, 3),
                        "avg_ms": round(avg_ms, 3),
                        "jitter_ms": round(stdev, 3),
                        "p1_low_ms": round(p1_low_ms, 3),
                        "worst_ms": round(worst_ms, 3),
                        "history": list(_CACHED_STATS[4]),
                        "target_pid": active_pid,
                    }
        except Exception:
            pass

        # 2. Try PrecisionPacer DWM / Present telemetry listener fallback
        try:
            from core.present_telemetry_etw import PresentTelemetryListener
            listener = PresentTelemetryListener.get_instance()
            if listener.is_running():
                etw_metrics = listener.get_latest_metrics()
                tot = etw_metrics.get("total_frames", 0)
                if tot > 0:
                    if _LAST_SOURCE != "pacer_dwm" or target_pid != _LAST_PID:
                        _HISTORY_BUFFER.clear()
                        _LAST_PID = target_pid
                        _LAST_SOURCE = "pacer_dwm"

                    ft_ms = float(etw_metrics.get("instant_ms", 0.0))
                    if ft_ms > 0:
                        _HISTORY_BUFFER.append(ft_ms)
                    hist = list(_HISTORY_BUFFER)
                    avg_ms = float(etw_metrics.get("avg_ms", ft_ms))
                    _LAST_SAMPLE_TIME = now
                    return {
                        "source": "pacer_dwm",
                        "fresh": False,  # Not genuine kernel ETW session
                        "fps": float(etw_metrics.get("fps_instant", 0.0)),
                        "fps_avg": float(etw_metrics.get("fps_avg", 0.0)),
                        "frametime_ms": round(ft_ms, 3),
                        "avg_ms": round(avg_ms, 3),
                        "jitter_ms": float(etw_metrics.get("jitter_ms", 0.0)),
                        "p1_low_ms": float(etw_metrics.get("one_percent_low_ms", ft_ms)),
                        "worst_ms": max(hist) if hist else ft_ms,
                        "history": hist[-30:],
                        "target_pid": target_pid or 0,
                    }
        except Exception:
            pass

        # 3. Fallback to precision pacer estimate
        if _LAST_SOURCE != "pacer_estimate":
            _HISTORY_BUFFER.clear()
            _LAST_SOURCE = "pacer_estimate"

        return {
            "source": "pacer_estimate",
            "fresh": False,
            "fps": 0.0,
            "fps_avg": 0.0,
            "frametime_ms": 0.0,
            "avg_ms": 0.0,
            "jitter_ms": 0.0,
            "p1_low_ms": 0.0,
            "worst_ms": 0.0,
            "history": [],
            "target_pid": target_pid or 0,
        }
