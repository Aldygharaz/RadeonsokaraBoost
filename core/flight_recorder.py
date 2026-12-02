"""
core/flight_recorder.py
Zero-Overhead In-Memory "Flight Recorder" Event Bus & Black Box Recorder.

Menyediakan ring buffer sirkular thread-safe (default 1.000 event) yang merekam
event performa, migrasi affinity, drop frametime, dan transisi lifecycle sistem
tanpa beban I/O disk selama game aktif (Zero Latency & Zero Stuttering).

Fitur R6:
- Lokasi logs absolut via %APPDATA%\\FPSBooster\\logs (kebal CWD misconfiguration)
- Asynchronous non-blocking anomaly dump (tidak pernah memblokir thread frame pacer)
- Deduplikasi otomatis (coalescing) untuk event berulang dalam interval 60 detik
- Kebijakan retensi otomatis: maksimal 20 file dump aktif, file lama diarsipkan (tanpa delete)
"""

import os
import sys
import time
import json
import shutil
import tempfile
import threading
import collections
from datetime import datetime
from typing import Optional, List, Dict, Any

_MAX_EVENTS_DEFAULT = 1000
_LOCK = threading.RLock()
_RING_BUFFER: collections.deque = collections.deque(maxlen=_MAX_EVENTS_DEFAULT)
_LAST_ANOMALY_DUMP_TIME = 0.0


def is_test_environment() -> bool:
    """Check if code is running in a test suite (R21-05)."""
    try:
        from core._env import is_test_environment as _core_env_test
        return _core_env_test()
    except Exception:
        return os.environ.get("SOKARA_TEST") == "1"


def get_logs_dir() -> str:
    """Returns absolute path to logs directory, sandboxed for tests (R20-P3-01)."""
    try:
        from core.paths import get_logs_dir as _p_get_logs_dir
        return _p_get_logs_dir()
    except Exception:
        pass
    if is_test_environment():
        test_dir = os.path.join(tempfile.gettempdir(), f"sokara_test_logs_{os.getpid()}")
        os.makedirs(test_dir, exist_ok=True)
        return test_dir

    appdata = os.environ.get("APPDATA", "")
    if appdata:
        logs_dir = os.path.join(appdata, "FPSBooster", "logs")
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        logs_dir = os.path.join(base_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    return logs_dir


def _enforce_dump_retention(logs_dir: str, max_dumps: int = 20) -> None:
    """Enforces retention by moving older dumps into archive/ subfolder without deleting."""
    try:
        if not os.path.exists(logs_dir):
            return
        dump_files = []
        for f in os.listdir(logs_dir):
            if f.startswith("flight_") and f.endswith(".json"):
                fp = os.path.join(logs_dir, f)
                if os.path.isfile(fp):
                    dump_files.append((os.path.getmtime(fp), fp, f))

        if len(dump_files) > max_dumps:
            dump_files.sort(key=lambda x: x[0])  # oldest first
            archive_dir = os.path.join(logs_dir, "archive")
            os.makedirs(archive_dir, exist_ok=True)

            to_archive = dump_files[:len(dump_files) - max_dumps]
            for _, src_path, fname in to_archive:
                dst_path = os.path.join(archive_dir, fname)
                try:
                    shutil.move(src_path, dst_path)
                except Exception as e:
                    sys.stderr.write(f"[FlightRecorder] Archive move failed: {e}\n")
    except Exception as e:
        sys.stderr.write(f"[FlightRecorder] Retention enforcement failed: {e}\n")


def record_event(
    subsystem: str,
    event_type: str,
    message: str,
    level: str = "INFO",
    data: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Merekam event atomik ke ring buffer memori.
    Otomatis menggabungkan (coalesce) event berulang identik dalam jendela 60 detik.
    """
    now_wall = time.time()
    now_mono = time.perf_counter()
    sub_up = str(subsystem).upper()
    etype_up = str(event_type).upper()
    lvl_up = str(level).upper()

    with _LOCK:
        # Check if the last recorded event is identical to coalesce
        if _RING_BUFFER:
            last = _RING_BUFFER[-1]
            if (
                last.get("subsystem") == sub_up and
                last.get("event_type") == etype_up and
                last.get("message") == message and
                last.get("level") == lvl_up
            ):
                first_mono = last.get("_first_mono", last.get("mono_s", now_mono))
                if (now_mono - first_mono) < 60.0:
                    last["count"] = last.get("count", 1) + 1
                    last["mono_s"] = round(now_mono, 4)
                    last["last_time_iso"] = datetime.fromtimestamp(now_wall).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                    return

        event = {
            "time_iso": datetime.fromtimestamp(now_wall).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "mono_s": round(now_mono, 4),
            "_first_mono": round(now_mono, 4),
            "subsystem": sub_up,
            "level": lvl_up,
            "event_type": etype_up,
            "message": message,
            "count": 1,
            "data": data or {},
        }
        _RING_BUFFER.append(event)


def get_recent_events(
    limit: int = 100,
    subsystem: Optional[str] = None,
    min_level: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Mengambil snapshot event terbaru dari memori secara thread-safe.
    """
    level_weights = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "WARN": 30, "ERROR": 40, "CRITICAL": 50}
    min_w = level_weights.get((min_level or "").upper(), 0)
    sub_filter = subsystem.upper() if subsystem else None

    with _LOCK:
        events = list(_RING_BUFFER)

    res = []
    for ev in reversed(events):
        if sub_filter and ev["subsystem"] != sub_filter:
            continue
        if min_w > 0:
            ev_w = level_weights.get(ev["level"], 20)
            if ev_w < min_w:
                continue
        # Strip private tracking fields
        clean_ev = {k: v for k, v in ev.items() if not k.startswith("_")}
        res.append(clean_ev)
        if len(res) >= limit:
            break

    res.reverse()
    return res


def dump_to_file(
    filepath: Optional[str] = None,
    max_events: int = 1000,
    extra_context: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Mengekspor buffer event saat ini ke file JSON terstruktur.
    """
    with _LOCK:
        events = [
            {k: v for k, v in ev.items() if not k.startswith("_")}
            for ev in list(_RING_BUFFER)
        ]

    if max_events > 0 and len(events) > max_events:
        events = events[-max_events:]

    payload = {
        "dump_timestamp": datetime.now().isoformat(),
        "total_recorded_events": len(events),
        "extra_context": extra_context or {},
        "events": events,
    }

    if not filepath:
        logs_dir = get_logs_dir()
        ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(logs_dir, f"flight_recorder_{ts_str}.json")
    else:
        dir_name = os.path.dirname(filepath)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)

    payload_text = json.dumps(payload, indent=2, default=str)
    tmp_path = f"{filepath}.tmp.{threading.get_ident()}"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(payload_text)
    os.replace(tmp_path, filepath)

    _enforce_dump_retention(os.path.dirname(filepath))
    return filepath


def trigger_anomaly_dump(
    reason: str,
    anomaly_data: Optional[Dict[str, Any]] = None,
    min_interval_s: float = 10.0,
    async_exec: bool = True,
) -> Optional[str]:
    """
    Memicu auto-dump ke disk saat terjadi lonjakan frametime/anomali.
    Dijalankan secara asinkron (worker thread) agar tidak memblokir thread gameplay/pacer.
    """
    global _LAST_ANOMALY_DUMP_TIME
    now = time.time()

    with _LOCK:
        if (now - _LAST_ANOMALY_DUMP_TIME) < min_interval_s:
            return None
        _LAST_ANOMALY_DUMP_TIME = now

        events_snapshot = [
            {k: v for k, v in ev.items() if not k.startswith("_")}
            for ev in list(_RING_BUFFER)
        ]

    record_event(
        subsystem="RECORDER",
        event_type="ANOMALY_DUMP_TRIGGERED",
        message=f"Flight recorder auto-dump dipicu: {reason}",
        level="CRITICAL",
        data={"reason": reason, "details": anomaly_data or {}},
    )

    logs_dir = get_logs_dir()
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = os.path.join(logs_dir, f"flight_anomaly_{ts_str}.json")

    def _write_worker():
        try:
            payload = {
                "dump_timestamp": datetime.now().isoformat(),
                "total_recorded_events": len(events_snapshot),
                "extra_context": {"trigger_reason": reason, "anomaly_data": anomaly_data or {}},
                "events": events_snapshot,
            }
            payload_text = json.dumps(payload, default=str)
            tmp_path = f"{filepath}.tmp.{threading.get_ident()}"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(payload_text)
            os.replace(tmp_path, filepath)
            _enforce_dump_retention(logs_dir)
        except Exception as e:
            sys.stderr.write(f"[FlightRecorder] Async dump write failed: {e}\n")

    if async_exec:
        t = threading.Thread(target=_write_worker, name="FlightRecorderAsyncDumpWorker", daemon=True)
        t.start()
        return filepath
    else:
        _write_worker()
        return filepath


def clear() -> None:
    """Membersihkan isi ring buffer."""
    with _LOCK:
        _RING_BUFFER.clear()


def get_buffer_count() -> int:
    """Mendapatkan jumlah event yang tersimpan di ring buffer."""
    with _LOCK:
        return len(_RING_BUFFER)
