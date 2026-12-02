"""
tests/conftest_guard.py
Comprehensive Zero-Drift Protection Guard for Sokara Test Suite (R18-04, R19-03).
Guarantees zero real host mutations across:
- winreg.SetValueEx, DeleteValue, CreateKeyEx
- psutil.Process.cpu_affinity (set mode), Process.nice (set mode)
- core.safe_exec.run / run_silent for mutating system commands (powercfg, sc, reg, bcdedit)
- File writes targeting RivaTuner Statistics Server (RTSS) Profiles
"""

import os
import sys

BLOCKED_ATTEMPTS = []
_EXPECT_BLOCK = [0]

import traceback

def _record_block(kind, argv):
    if _EXPECT_BLOCK[0] == 0:
        stack = traceback.extract_stack()
        # Find the frame outside of conftest_guard
        callers = [f"{os.path.basename(f.filename)}:{f.name}:{f.lineno}" for f in stack if "conftest_guard" not in f.filename][-3:]
        BLOCKED_ATTEMPTS.append({
            "kind": kind,
            "argv": [str(a) for a in list(argv)[:6]],
            "caller": " -> ".join(callers)
        })

class expect_block:
    """Dipakai HANYA oleh test yang memang menguji guard."""
    def __enter__(self):
        _EXPECT_BLOCK[0] += 1
        return self
    def __exit__(self, *a):
        _EXPECT_BLOCK[0] = max(0, _EXPECT_BLOCK[0] - 1)

if os.environ.get("SOKARA_TEST") == "1":
    # 1. Guard winreg writes and mutations
    try:
        import winreg

        _orig_set_value_ex = getattr(winreg, "SetValueEx", None)
        if _orig_set_value_ex and not hasattr(winreg, "_ORIG_SET_VALUE_EX"):
            def _guarded_set_value_ex(key, value_name, reserved, type_, value):
                if getattr(winreg, "_ALLOW_REAL_REGISTRY_TEST_WRITE", False):
                    return _orig_set_value_ex(key, value_name, reserved, type_, value)
                raise RuntimeError(
                    f"UNGUARDED REGISTRY WRITE IN TEST: winreg.SetValueEx called for '{value_name}' without mock!"
                )
            winreg.SetValueEx = _guarded_set_value_ex
            winreg._ORIG_SET_VALUE_EX = _orig_set_value_ex

        _orig_delete_value = getattr(winreg, "DeleteValue", None)
        if _orig_delete_value and not hasattr(winreg, "_ORIG_DELETE_VALUE"):
            def _guarded_delete_value(key, value_name):
                if getattr(winreg, "_ALLOW_REAL_REGISTRY_TEST_WRITE", False):
                    return _orig_delete_value(key, value_name)
                raise RuntimeError(
                    f"UNGUARDED REGISTRY DELETE IN TEST: winreg.DeleteValue called for '{value_name}' without mock!"
                )
            winreg.DeleteValue = _guarded_delete_value
            winreg._ORIG_DELETE_VALUE = _orig_delete_value

        _orig_create_key_ex = getattr(winreg, "CreateKeyEx", None)
        if _orig_create_key_ex and not hasattr(winreg, "_ORIG_CREATE_KEY_EX"):
            def _guarded_create_key_ex(key, sub_key, reserved=0, access=0):
                if getattr(winreg, "_ALLOW_REAL_REGISTRY_TEST_WRITE", False):
                    return _orig_create_key_ex(key, sub_key, reserved, access)
                if access & (winreg.KEY_SET_VALUE | winreg.KEY_CREATE_SUB_KEY | winreg.KEY_WRITE):
                    raise RuntimeError(
                        f"UNGUARDED REGISTRY CREATE KEY IN TEST: winreg.CreateKeyEx called for '{sub_key}' without mock!"
                    )
                return _orig_create_key_ex(key, sub_key, reserved, access)
            winreg.CreateKeyEx = _guarded_create_key_ex
            winreg._ORIG_CREATE_KEY_EX = _orig_create_key_ex
    except Exception:
        pass

    # 2. Guard psutil process priority and CPU affinity mutations
    try:
        import psutil

        _orig_affinity = getattr(psutil.Process, "cpu_affinity", None)
        if _orig_affinity and not hasattr(psutil.Process, "_ORIG_CPU_AFFINITY"):
            def _guarded_affinity(self, *args, **kwargs):
                if args or kwargs:
                    if getattr(psutil, "_ALLOW_REAL_SYSTEM_TEST_MUTATION", False) or getattr(self, "pid", None) == os.getpid():
                        return _orig_affinity(self, *args, **kwargs)
                    raise RuntimeError(
                        f"UNGUARDED CPU AFFINITY MUTATION IN TEST: Process.cpu_affinity called with {args} on PID {getattr(self, 'pid', None)} without mock!"
                    )
                return _orig_affinity(self)
            psutil.Process.cpu_affinity = _guarded_affinity
            psutil.Process._ORIG_CPU_AFFINITY = _orig_affinity

        _orig_nice = getattr(psutil.Process, "nice", None)
        if _orig_nice and not hasattr(psutil.Process, "_ORIG_NICE"):
            def _guarded_nice(self, *args, **kwargs):
                if args or kwargs:
                    if getattr(psutil, "_ALLOW_REAL_SYSTEM_TEST_MUTATION", False) or getattr(self, "pid", None) == os.getpid():
                        return _orig_nice(self, *args, **kwargs)
                    raise RuntimeError(
                        f"UNGUARDED PROCESS PRIORITY MUTATION IN TEST: Process.nice called with {args} on PID {getattr(self, 'pid', None)} without mock!"
                    )
                return _orig_nice(self)
            psutil.Process.nice = _guarded_nice
            psutil.Process._ORIG_NICE = _orig_nice
    except Exception:
        pass

    # 3. Guard subprocess execution and safe_exec for mutating host commands (powercfg, sc, reg, bcdedit, etc.)
    try:
        import subprocess
        _orig_popen_init = subprocess.Popen.__init__
        _BLOCKED_SUBPROCESS = (
            "powercfg", "sc", "reg", "bcdedit", "net", "netsh",
            "schtasks", "wmic", "powershell", "pwsh", "taskkill", "rtss"
        )
        if not hasattr(subprocess.Popen, "_ORIG_INIT"):
            def _guarded_popen_init(self, args, *a, **k):
                if not getattr(subprocess, "_ALLOW_REAL_SUBPROCESS_TEST", False):
                    argv = args if isinstance(args, (list, tuple)) else str(args).split()
                    if argv:
                        tokens = [os.path.basename(str(t)).lower().replace(".exe", "") for t in argv]
                        blocked = (tokens[0] in _BLOCKED_SUBPROCESS) or (
                            tokens[0] in ("cmd",) and any(t in _BLOCKED_SUBPROCESS for t in tokens[1:])
                        )
                        if blocked:
                            _record_block("subprocess.Popen", argv)
                            raise RuntimeError(
                                f"UNGUARDED SUBPROCESS IN TEST: subprocess called for '{tokens[0]}' with args {argv[:6]} without mock!"
                            )
                return _orig_popen_init(self, args, *a, **k)
            subprocess.Popen.__init__ = _guarded_popen_init
            subprocess.Popen._ORIG_INIT = _orig_popen_init

        _orig_os_system = getattr(os, "system", None)
        if _orig_os_system and not hasattr(os, "_ORIG_OS_SYSTEM"):
            def _guarded_os_system(cmd):
                if not getattr(os, "_ALLOW_REAL_SYSTEM_CMD_TEST", False):
                    _record_block("os.system", [cmd])
                    raise RuntimeError(f"UNGUARDED OS.SYSTEM IN TEST: os.system called with '{cmd}' without mock!")
                return _orig_os_system(cmd)
            os.system = _guarded_os_system
            os._ORIG_OS_SYSTEM = _orig_os_system

        _orig_os_startfile = getattr(os, "startfile", None)
        if _orig_os_startfile and not hasattr(os, "_ORIG_OS_STARTFILE"):
            def _guarded_os_startfile(path, *args, **kwargs):
                if not getattr(os, "_ALLOW_REAL_STARTFILE_TEST", False):
                    _record_block("os.startfile", [path])
                    raise RuntimeError(f"UNGUARDED OS.STARTFILE IN TEST: os.startfile called with '{path}' without mock!")
                return _orig_os_startfile(path, *args, **kwargs)
            os.startfile = _guarded_os_startfile
            os._ORIG_OS_STARTFILE = _orig_os_startfile
    except Exception:
        pass

    try:
        from core import safe_exec

        _orig_safe_exec_run = getattr(safe_exec, "run", None)
        if _orig_safe_exec_run and not hasattr(safe_exec, "_ORIG_RUN"):
            def _guarded_safe_exec_run(cmd, *args, **kwargs):
                if getattr(safe_exec, "_ALLOW_REAL_EXEC_TEST", False):
                    return _orig_safe_exec_run(cmd, *args, **kwargs)
                cmd_str = " ".join(cmd).lower() if isinstance(cmd, (list, tuple)) else str(cmd).lower()
                dangerous_tokens = ("powercfg", "sc ", "sc.exe", "net stop", "bcdedit", "reg add", "reg delete")
                if any(tok in cmd_str for tok in dangerous_tokens):
                    _record_block("safe_exec.run", [cmd_str])
                    raise RuntimeError(
                        f"UNGUARDED SYSTEM MUTATION IN TEST: safe_exec.run called with command '{cmd_str}' without mock!"
                    )
                return _orig_safe_exec_run(cmd, *args, **kwargs)
            safe_exec.run = _guarded_safe_exec_run
            safe_exec._ORIG_RUN = _orig_safe_exec_run

        _orig_safe_exec_run_silent = getattr(safe_exec, "run_silent", None)
        if _orig_safe_exec_run_silent and not hasattr(safe_exec, "_ORIG_RUN_SILENT"):
            def _guarded_safe_exec_run_silent(cmd, *args, **kwargs):
                if getattr(safe_exec, "_ALLOW_REAL_EXEC_TEST", False):
                    return _orig_safe_exec_run_silent(cmd, *args, **kwargs)
                cmd_str = " ".join(cmd).lower() if isinstance(cmd, (list, tuple)) else str(cmd).lower()
                dangerous_tokens = ("powercfg", "sc ", "sc.exe", "net stop", "bcdedit", "reg add", "reg delete")
                if any(tok in cmd_str for tok in dangerous_tokens):
                    _record_block("safe_exec.run_silent", [cmd_str])
                    raise RuntimeError(
                        f"UNGUARDED SYSTEM MUTATION IN TEST: safe_exec.run_silent called with command '{cmd_str}' without mock!"
                    )
                return _orig_safe_exec_run_silent(cmd, *args, **kwargs)
            safe_exec.run_silent = _guarded_safe_exec_run_silent
            safe_exec._ORIG_RUN_SILENT = _orig_safe_exec_run_silent
    except Exception:
        pass

    # 4. Guard writes to RTSS Profiles directory
    try:
        import builtins
        _orig_builtin_open = builtins.open
        if not hasattr(builtins, "_ORIG_BUILTIN_OPEN"):
            def _guarded_open(file, *args, **kwargs):
                mode = args[0] if args else kwargs.get("mode", "r")
                if any(m in str(mode) for m in ("w", "a", "+")):
                    f_str = str(file).lower()
                    if "rivatuner statistics server" in f_str and "profiles" in f_str:
                        import tempfile
                        tmp_dir = tempfile.gettempdir().lower()
                        if not f_str.startswith(tmp_dir) and "temp" not in f_str and "tmp" not in f_str:
                            if not getattr(builtins, "_ALLOW_REAL_RTSS_PROFILE_WRITE", False):
                                raise RuntimeError(
                                    f"UNGUARDED RTSS PROFILE WRITE IN TEST: writing to '{file}' without mock!"
                                )
                return _orig_builtin_open(file, *args, **kwargs)
            builtins.open = _guarded_open
            builtins._ORIG_BUILTIN_OPEN = _orig_builtin_open
    except Exception:
        pass

    # 5. Fast Disk I/O in test mode (R32 T3)
    try:
        _orig_fsync = os.fsync
        if not hasattr(os, "_ORIG_FSYNC"):
            def _test_fsync(fd):
                if os.environ.get("SOKARA_TEST_DURABLE_IO") == "1":
                    return _orig_fsync(fd)
                return None
            os.fsync = _test_fsync
            os._ORIG_FSYNC = _orig_fsync
    except Exception:
        pass

    # 6. Mock process scan by default in test mode (R32 T4)
    try:
        import psutil
        _orig_iter = psutil.process_iter
        if not hasattr(psutil, "_ORIG_PROCESS_ITER"):
            def _test_process_iter(attrs=None, ad_value=None):
                if getattr(psutil, "_ALLOW_REAL_PROCESS_SCAN", False):
                    return _orig_iter(attrs, ad_value)
                try:
                    me = psutil.Process(os.getpid())
                    if attrs:
                        me.info = me.as_dict(attrs=attrs, ad_value=ad_value)
                    else:
                        me.info = {"pid": me.pid, "name": me.name()}
                    return iter([me])
                except Exception:
                    return iter([])
            psutil.process_iter = _test_process_iter
            psutil._ORIG_PROCESS_ITER = _orig_iter
    except Exception:
        pass

    # 7. Unblock startup recovery gate by default in test mode (R33 T9)
    try:
        from core import session_journal
        session_journal.RECOVERY_DONE_EVENT.set()
    except Exception:
        pass

