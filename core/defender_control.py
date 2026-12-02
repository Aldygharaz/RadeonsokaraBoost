"""
core/defender_control.py
Windows Defender Real-Time Protection Control Engine.
Provides non-blocking, clean execution of Defender suspension & restoration via PowerShell
without spawning interactive conhost or freezing the main UI thread.
"""

import platform
import subprocess
from core import safe_exec

IS_WINDOWS = platform.system() == "Windows"


def disable_realtime_protection() -> dict:
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur khusus Windows."}
    try:
        # Gunakan boolean literal 1 dan run_powershell_silent untuk mencegah shell expansion error dan jendela conhost
        cmd = "Set-MpPreference -DisableRealtimeMonitoring 1"
        res = safe_exec.run_powershell_silent(cmd, timeout=6.0)
        if res.returncode == 0:
            return {"success": True, "message": "Windows Defender Real-Time Protection berhasil dimatikan (Suspended)."}
        else:
            err = res.stderr or res.stdout or ""
            if "Access is denied" in err or "Access denied" in err:
                return {
                    "success": False,
                    "message": "Gagal (Access Denied). Pastikan 'Tamper Protection' dimatikan di Windows Security terlebih dahulu!"
                }
            if "Timeout expired" in err:
                return {
                    "success": False,
                    "message": "Timeout saat menghubungi Windows Defender. Pastikan 'Tamper Protection' tidak mengunci sistem."
                }
            return {"success": False, "message": f"Gagal mematikan Defender: {err.strip()}"}
    except Exception as e:
        return {"success": False, "message": f"Error: {e}"}


def enable_realtime_protection() -> dict:
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur khusus Windows."}
    try:
        # Gunakan boolean literal 0 untuk memulihkan pemantauan real-time
        cmd = "Set-MpPreference -DisableRealtimeMonitoring 0"
        res = safe_exec.run_powershell_silent(cmd, timeout=6.0)
        if res.returncode == 0:
            return {"success": True, "message": "Windows Defender Real-Time Protection berhasil dipulihkan."}
        else:
            err = res.stderr or res.stdout or ""
            return {"success": False, "message": f"Gagal menghidupkan Defender: {err.strip()}"}
    except Exception as e:
        return {"success": False, "message": f"Error: {e}"}


def is_realtime_protection_disabled() -> bool:
    """Mengembalikan True jika Windows Defender Real-Time Monitoring saat ini nonaktif."""
    if not IS_WINDOWS:
        return False
    try:
        res = safe_exec.run_powershell_silent("(Get-MpPreference).DisableRealtimeMonitoring", timeout=4.0)
        if res.returncode == 0:
            return res.stdout.strip().lower() in ("true", "1")
    except Exception:
        pass
    return False
