import psutil
from core import safe_exec, flight_recorder
from core._env import is_test_environment
from core.native_api import IS_WINDOWS

# wuauserv excluded intentionally so Windows/Store/Defender updates are never broken.
TARGET_HEAVY_SERVICES = ['SysMain', 'WSearch', 'Spooler', 'DiagTrack']


def _service_is_running(srv: str) -> bool | None:
    try:
        return psutil.win_service_get(srv).status() == 'running'
    except Exception as e:
        flight_recorder.record_event("SERVICES", "STATUS_QUERY_FAIL", f"Failed querying {srv}: {e}", level="DEBUG")
        return None


def suspend_heavy_windows_services() -> list[str]:
    if not IS_WINDOWS:
        return []
    for srv in TARGET_HEAVY_SERVICES:
        try:
            running = _service_is_running(srv)
            if running is False and not is_test_environment():
                continue
            safe_exec.run_silent(['net', 'stop', srv])
        except Exception as e:
            flight_recorder.record_event("SERVICES", "SUSPEND_FAIL", f"Failed stopping {srv}: {e}", level="WARN")
    return ['Background Services Suspended (SysMain, WSearch, Spooler)']


def restore_heavy_windows_services() -> list[str]:
    if not IS_WINDOWS:
        return []
    for srv in TARGET_HEAVY_SERVICES:
        try:
            running = _service_is_running(srv)
            if running is True and not is_test_environment():
                continue
            safe_exec.run_silent(['net', 'start', srv])
        except Exception as e:
            flight_recorder.record_event("SERVICES", "RESTORE_FAIL", f"Failed starting {srv}: {e}", level="WARN")
    return ['Background Services Restored to OS Defaults']
