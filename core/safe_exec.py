"""
core/safe_exec.py
Centralized Silent & Zero-Window Subprocess Execution Engine.
Menjamin 100% TIDAK ADA jendela CMD hitam (conhost.exe) yang muncul, berkedip,
atau nyangkut saat aplikasi mengeksekusi perintah sistem Windows.
"""

import sys
import subprocess
import platform

IS_WINDOWS = platform.system() == "Windows"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


def run_silent(cmd, timeout: float = 3.0, check: bool = False, encoding: str = "oem") -> subprocess.CompletedProcess:
    """
    Eksekusi command list/string secara 100% silent tanpa console host / jendela CMD.
    Otomatis menambahkan CREATE_NO_WINDOW, stdin=DEVNULL, capture_output=True, timeout ketat,
    dan decoding OEM/replace (R16-P4-02) untuk mencegah UnicodeDecodeError pada console OEM Windows.
    """
    try:
        kwargs = {
            "capture_output": True,
            "text": True,
            "encoding": encoding if IS_WINDOWS else "utf-8",
            "errors": "replace",
            "stdin": subprocess.DEVNULL,
        }
        if isinstance(cmd, str):
            kwargs["shell"] = True
            
        if IS_WINDOWS:
            kwargs["creationflags"] = CREATE_NO_WINDOW
            su = subprocess.STARTUPINFO()
            su.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            su.wShowWindow = 0
            kwargs["startupinfo"] = su

        return subprocess.run(cmd, timeout=timeout, **kwargs)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args=cmd, returncode=-1, stdout="", stderr="Timeout expired")
    except Exception as e:
        return subprocess.CompletedProcess(args=cmd, returncode=-1, stdout="", stderr=str(e))


def run_powershell_silent(ps_script: str, timeout: float = 5.0) -> subprocess.CompletedProcess:
    """
    Eksekusi skrip PowerShell secara silent tanpa window dan tanpa profile overhead.
    Memaksa OutputEncoding UTF-8 untuk stabilitas parsing output multibyte (R16-P4-02).
    """
    wrapped_script = f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; {ps_script}"
    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle", "Hidden",
        "-ExecutionPolicy", "Bypass",
        "-Command", wrapped_script
    ]
    return run_silent(cmd, timeout=timeout, encoding="utf-8")
