"""
main.py
Entry point aplikasi Radeon Boost (10x Performance Edition).
Target: AMD Ryzen 7 3700X + Radeon RX 6700XT + 16GB DDR4.
"""
import sys
import os
import ctypes
import traceback
import atexit
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QIcon


import threading
import time

_CRASH_RATE_LIMIT_LOCK = threading.Lock()
_CRASH_SIGNATURE_CACHE = {}  # signature -> (last_timestamp, suppressed_count)
_MAX_CRASH_DUMP_FILES = 10
_TEARDOWN_LOCK = threading.Lock()
_TEARDOWN_DONE = False
_FAULT_LOG_LOCK = threading.Lock()


def dump_blackbox_crash(exc_type, exc_value, exc_traceback, output_dir=None) -> str:
    """
    Pillar 3: Automated Crash Blackbox Dump.
    Dumps a comprehensive Blackbox JSON bundle (logs/blackbox_crash_*.json) with:
    - 200 flight_recorder ring buffer events
    - Foreground window state (title, hwnd, pid, process name)
    - Thread affinity states (current process, arbiter locks, audiodg)
    - Memory metrics (virtual memory, process memory)
    - Full traceback and exception details
    Alongside crash.log.
    Hardened for R17-01: Rate-limits identical exception signatures to 1 dump per 60s.
    Rotates older dump files safely via os.replace without deletion.
    """
    import json
    import platform
    from datetime import datetime
    import psutil

    # R17-01: Rate-limit identical crash signatures (max 1 dump per 60s)
    tb_file = "unknown"
    tb_line = 0
    if exc_traceback:
        tb_cur = exc_traceback
        while tb_cur.tb_next:
            tb_cur = tb_cur.tb_next
        tb_file = tb_cur.tb_frame.f_code.co_filename
        tb_line = tb_cur.tb_lineno
    sig = (getattr(exc_type, "__name__", str(exc_type)), os.path.basename(tb_file), tb_line)

    now = time.time()
    with _CRASH_RATE_LIMIT_LOCK:
        last_time, count = _CRASH_SIGNATURE_CACHE.get(sig, (0.0, 0))
        if (now - last_time) < 60.0:
            _CRASH_SIGNATURE_CACHE[sig] = (last_time, count + 1)
            return ""
        _CRASH_SIGNATURE_CACHE[sig] = (now, 0)

    err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))

    # Determine persistent logs directory (avoid ephemeral _MEIPASS)
    appdata = os.environ.get("APPDATA", "")
    if output_dir:
        logs_dir = output_dir
    elif appdata:
        logs_dir = os.path.join(appdata, "FPSBooster", "logs")
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(base_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)

    try:
        with open(os.path.join(logs_dir, "crash.log"), "a", encoding="utf-8") as f:
            f.write(f"\n--- CRASH LOG [{datetime.now().isoformat()}] ---\n{err_msg}\n")
    except Exception:
        pass

    # 2. Retrieve 200 flight recorder ring buffer events
    recent_events = []
    try:
        from core import flight_recorder
        recent_events = flight_recorder.get_recent_events(limit=200)
    except Exception as e:
        recent_events = [{"error": f"Failed to retrieve flight recorder events: {e}"}]

    # 3. Collect foreground window info
    fg_info = {"hwnd": 0, "title": "", "pid": 0, "process_name": ""}
    if sys.platform == "win32":
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if hwnd:
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                buff = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                pid = ctypes.c_ulong()
                ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                pname = ""
                try:
                    pname = psutil.Process(pid.value).name()
                except Exception:
                    pass
                fg_info = {
                    "hwnd": int(hwnd),
                    "title": buff.value,
                    "pid": int(pid.value),
                    "process_name": pname,
                }
        except Exception as e:
            fg_info["error"] = str(e)

    # 4. Collect thread affinity states
    affinity_states = {}
    try:
        cur_proc = psutil.Process()
        affinity_states["self_process"] = {
            "pid": cur_proc.pid,
            "cpu_affinity": cur_proc.cpu_affinity(),
            "priority": cur_proc.nice(),
        }
    except Exception as e:
        affinity_states["self_process"] = {"error": str(e)}

    try:
        from core import affinity_arbiter
        if affinity_arbiter._ARBITER_LOCK.acquire(timeout=0.5):
            try:
                affinity_states["arbiter_active_locks"] = dict(affinity_arbiter._ACTIVE_AFFINITY_STATE)
            finally:
                affinity_arbiter._ARBITER_LOCK.release()
        else:
            affinity_states["arbiter_active_locks"] = {"warning": "arbiter lock unavailable (timed out)"}
    except Exception as e:
        affinity_states["arbiter_active_locks"] = {"error": str(e)}

    try:
        for p in psutil.process_iter(["name", "pid"]):
            if (p.info["name"] or "").lower() == "audiodg.exe":
                affinity_states["audiodg"] = {
                    "pid": p.info["pid"],
                    "cpu_affinity": p.cpu_affinity(),
                }
                break
    except Exception:
        pass

    # 5. Collect memory metrics
    mem_metrics = {}
    try:
        vm = psutil.virtual_memory()
        mem_metrics["virtual_memory"] = {
            "total_gb": round(vm.total / (1024**3), 2),
            "available_gb": round(vm.available / (1024**3), 2),
            "used_gb": round(vm.used / (1024**3), 2),
            "percent": vm.percent,
        }
        pm = psutil.Process().memory_info()
        mem_metrics["process_memory_mb"] = {
            "rss": round(pm.rss / (1024 * 1024), 2),
            "vms": round(pm.vms / (1024 * 1024), 2),
        }
    except Exception as e:
        mem_metrics["error"] = str(e)

    # 6. Rotate older blackbox crash dumps to logs/arsip_crash via os.replace (max _MAX_CRASH_DUMP_FILES) (R18-08)
    try:
        arsip_dir = os.path.join(logs_dir, "arsip_crash")
        os.makedirs(arsip_dir, exist_ok=True)
        existing_dumps = sorted([
            os.path.join(logs_dir, f) for f in os.listdir(logs_dir)
            if f.startswith("blackbox_crash_") and f.endswith(".json") and os.path.isfile(os.path.join(logs_dir, f))
        ], key=os.path.getmtime)
        while len(existing_dumps) >= _MAX_CRASH_DUMP_FILES:
            oldest = existing_dumps.pop(0)
            target_dest = os.path.join(arsip_dir, os.path.basename(oldest))
            os.replace(oldest, target_dest)
    except Exception:
        pass

    # Build and dump Blackbox JSON bundle with millisecond and signature hash (R18-08)
    now_dt = datetime.now()
    ts_str = now_dt.strftime("%Y%m%d_%H%M%S")
    ms_val = int(now_dt.microsecond / 1000)
    sig_str = f"{getattr(exc_type, '__name__', str(exc_type))}_{str(exc_value)}_{err_msg}"
    h_val = hash(sig_str) & 0xffff
    blackbox_filename = f"blackbox_crash_{ts_str}_{ms_val:03d}_{h_val:04x}.json"
    blackbox_path = os.path.join(logs_dir, blackbox_filename)

    blackbox_data = {
        "blackbox_version": "1.0.0",
        "dump_timestamp": datetime.now().isoformat(),
        "crash_exception": {
            "type": getattr(exc_type, "__name__", str(exc_type)),
            "message": str(exc_value),
            "traceback": err_msg,
        },
        "target_hardware": {
            "cpu": "AMD Ryzen 7 3700X (8C/16T, Zen 2)",
            "gpu": "AMD Radeon RX 6700 XT (12GB GDDR6)",
            "platform": platform.platform(),
            "python_version": sys.version,
        },
        "foreground_window": fg_info,
        "thread_affinity_states": affinity_states,
        "memory_metrics": mem_metrics,
        "flight_recorder_event_count": len(recent_events),
        "flight_recorder_events": recent_events,
    }

    try:
        with open(blackbox_path, "w", encoding="utf-8") as f:
            json.dump(blackbox_data, f, indent=2, default=str)
    except Exception as e:
        print(f"Warning: Failed to write blackbox crash bundle: {e}", file=sys.stderr)

    # Record event to flight recorder
    try:
        from core import flight_recorder
        flight_recorder.record_event(
            subsystem="BLACKBOX",
            event_type="UNHANDLED_CRASH_DUMPED",
            message=f"Unhandled crash dumped to {blackbox_filename}",
            level="CRITICAL",
            data={"exception": str(exc_value), "file": blackbox_path},
        )
    except Exception:
        pass

    return blackbox_path


def setup_exception_hook():
    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        dump_path = dump_blackbox_crash(exc_type, exc_value, exc_traceback)
        err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        print(f"Unhandled Exception (Blackbox Dumped: {dump_path}):\n{err_msg}", file=sys.stderr)

    sys.excepthook = handle_exception

    # Also capture unhandled background thread exceptions in Python 3.8+
    import threading
    def handle_thread_exception(args):
        if issubclass(args.exc_type, (KeyboardInterrupt, SystemExit)):
            return
        dump_path = dump_blackbox_crash(args.exc_type, args.exc_value, args.exc_traceback)
        err_msg = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        print(f"Unhandled Thread Exception (Blackbox Dumped: {dump_path}):\n{err_msg}", file=sys.stderr)

    threading.excepthook = handle_thread_exception


def fast_teardown(*args, **kwargs):
    """Central fast application teardown (<2-3s) for shutdown / quit (R12-06, R20-P3-02, R22-01)."""
    try:
        from core import pacer_backend, affinity_arbiter, timer_irq_lock, session_journal, cstate_inhibitor, precision_pacer_engine
        pacer_backend.shutdown()
        try:
            from core import pacer_dispatch
            pacer_dispatch.PacerDispatcher.get_instance().shutdown()
        except Exception:
            pass
        timer_irq_lock.release_persistent_high_precision_timer()
        affinity_arbiter.reset_all_affinity_locks(keep_audio_sanctuary=False, restore_original=True)
        for mod_path, fn_name in (
            ("core.gpu_clock_governor", "stop_dpm_stability_monitor"),
            ("core.audio_latency", "stop_audio_sanctuary_watchdog"),
            ("core.affinity_arbiter", "stop_drift_monitor"),
            ("core.streaming_zone_verifier", "stop_streaming_zone_verifier"),
            ("core.esports_tuning", "stop_amd_registry_watchdog"),
            ("core.gpu_telemetry", "close_gpu_telemetry"),
        ):
            try:
                import importlib
                mod = importlib.import_module(mod_path)
                fn = getattr(mod, fn_name, None)
                if callable(fn):
                    fn()
            except Exception:
                pass
        try:
            cstate_inhibitor.restore_cstate_sleep_inhibitor()
        except Exception:
            pass
        try:
            precision_pacer_engine.PrecisionPacerEngine.get_instance().stop()
        except Exception:
            pass
        session_journal.mark_clean_shutdown()
        # OPT-02: Export flight recorder dump upon clean exit
        try:
            import threading
            from core import flight_recorder
            def _safe_dump():
                try:
                    flight_recorder.dump_to_file()
                except Exception:
                    pass
            dump_th = threading.Thread(target=_safe_dump, daemon=True)
            dump_th.start()
            dump_th.join(timeout=0.5)
        except Exception:
            pass
        # Close fault.log cleanly under lock
        try:
            import faulthandler
            with _FAULT_LOG_LOCK:
                if getattr(sys, "_rb_fault_file", None) and not sys._rb_fault_file.closed:
                    try:
                        faulthandler.disable()
                    except Exception:
                        pass
                    sys._rb_fault_file.flush()
                    sys._rb_fault_file.close()
                    sys._rb_fault_file = None
        except Exception:
            pass
    except Exception:
        pass


def _fast_teardown_once(*args, **kwargs):
    """Idempotent wrapper for Qt aboutToQuit / atexit hooks so teardown never executes twice on exit."""
    global _TEARDOWN_DONE
    with _TEARDOWN_LOCK:
        if _TEARDOWN_DONE:
            return
        _TEARDOWN_DONE = True
    fast_teardown(*args, **kwargs)


def main():
    # 1. Elevate to Administrator if not already elevated
    if hasattr(ctypes, 'windll') and hasattr(ctypes.windll, 'shell32'):
        if hasattr(ctypes.windll.shell32, 'IsUserAnAdmin') and not ctypes.windll.shell32.IsUserAnAdmin():
            if '--no-elevate' not in sys.argv:
                try:
                    params = ' '.join([f'"{arg}"' for arg in sys.argv])
                    ret = ctypes.windll.shell32.ShellExecuteW(None, 'runas', sys.executable, params, None, 1)
                    if ret > 32:
                        sys.exit(0)
                except Exception:
                    pass

    # Enforce predictable working directory (R20-P3-01: kebal C:\Windows\System32 start)
    try:
        target_cwd = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
        if target_cwd and os.path.isdir(target_cwd):
            os.chdir(target_cwd)
    except Exception:
        pass

    # 2. Single instance mutex with robust use_last_error and 64-bit HANDLE restype (R12-15)
    from ctypes import wintypes
    mutex_name = 'Sokara_RadeonBoost_GodTier_Mutex'
    kernel32_dll = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32_dll.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32_dll.CreateMutexW.restype = wintypes.HANDLE
    mutex = kernel32_dll.CreateMutexW(None, False, mutex_name)
    last_err = ctypes.get_last_error()
    if last_err == 183:  # ERROR_ALREADY_EXISTS
        ctypes.windll.user32.MessageBoxW(
            0,
            "Aplikasi Sokara Radeon Boost sudah berjalan!\n\nSilakan cek di System Tray (sudut kanan bawah layar) atau tutup paksa dari Task Manager jika terjadi error.",
            "Radeon Boost - Instance Active",
            48
        )
        sys.exit(0)
    sys._rb_mutex = mutex
    sys._rb_app_process = True  # R23-02: Permanent app process marker surviving mutex close

    # 3. UTF-8 console streams
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    setup_exception_hook()

    # 4. Process Priority: Run at NORMAL to avoid competing with game threads (R12-13)
    try:
        import psutil
        psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)
    except Exception:
        pass

    # 4b. Native Crash Guard (faulthandler) and Qt Message Handler
    import faulthandler
    from datetime import datetime
    from PyQt6.QtCore import qInstallMessageHandler, QtMsgType
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        logs_dir = os.path.join(appdata, "FPSBooster", "logs")
    else:
        logs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(logs_dir, exist_ok=True)
    fault_log_path = os.path.join(logs_dir, "fault.log")

    # Rotate fault.log if exceeding 2 MB at startup (keep up to 3 archives)
    try:
        if os.path.exists(fault_log_path) and os.path.getsize(fault_log_path) > 2 * 1024 * 1024:
            for rot_idx in (2, 1):
                src = f"{fault_log_path}.{rot_idx}"
                dst = f"{fault_log_path}.{rot_idx + 1}"
                if os.path.exists(src):
                    try:
                        os.replace(src, dst)
                    except Exception:
                        pass
            try:
                os.replace(fault_log_path, f"{fault_log_path}.1")
            except Exception:
                pass
    except Exception:
        pass

    try:
        sys._rb_fault_file = open(fault_log_path, "a", encoding="utf-8")
        faulthandler.enable(file=sys._rb_fault_file, all_threads=True)
    except Exception:
        try:
            faulthandler.enable(all_threads=True)
        except Exception:
            pass

    def _qt_message_handler(mode, context, message):
        prefix = {
            QtMsgType.QtDebugMsg: "DEBUG",
            QtMsgType.QtInfoMsg: "INFO",
            QtMsgType.QtWarningMsg: "WARNING",
            QtMsgType.QtCriticalMsg: "CRITICAL",
            QtMsgType.QtFatalMsg: "FATAL",
        }.get(mode, "QT")
        with _FAULT_LOG_LOCK:
            try:
                if hasattr(sys, "_rb_fault_file") and sys._rb_fault_file and not sys._rb_fault_file.closed:
                    sys._rb_fault_file.write(f"[{datetime.now().isoformat()}] [{prefix}] {message}\n")
                    if "engine == 0" in message and not getattr(sys, "_logged_engine_zero_trace", False):
                        sys._logged_engine_zero_trace = True
                        sys._rb_fault_file.write(f"[{datetime.now().isoformat()}] [QPAINTER_0X0_TRACE]\n{''.join(traceback.format_stack())}\n")
                    sys._rb_fault_file.flush()
            except Exception:
                pass
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            try:
                from core import flight_recorder
                flight_recorder.record_event("QT", f"QT_{prefix}", message, level=prefix)
            except Exception:
                pass
    qInstallMessageHandler(_qt_message_handler)

    # 5. Initialize Qt App
    app = QApplication(sys.argv)
    app.setApplicationName("Sokara Boost")
    app.setApplicationDisplayName("Sokara Boost")
    app.setQuitOnLastWindowClosed(False)

    # 6. Icons
    base_dir = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    icon_candidates = [
        os.path.join(base_dir, 'assets', 'icon.ico'),
        os.path.join(base_dir, 'assets', 'android-chrome-192x192.png'),
        os.path.join(base_dir, 'assets', 'sokara-logomark-dark.png'),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'icon.ico'),
        os.path.join(os.getcwd(), 'assets', 'icon.ico'),
    ]
    app_icon = None
    for cand in icon_candidates:
        if os.path.exists(cand):
            app_icon = QIcon(cand)
            break

    if app_icon:
        app.setWindowIcon(app_icon)

    from ui import theme
    app.setStyleSheet(theme.build_stylesheet())

    # 4c. Crash Recovery & Session State Reconcile (Non-blocking background thread)
    from core import session_journal
    # R16-P3-05: Atomically clear recovery done event before starting thread so appliers wait
    session_journal.RECOVERY_DONE_EVENT.clear()

    def _async_startup_recovery():
        try:
            recovery_report = session_journal.reconcile_startup_recovery()
            if recovery_report.get("needed_recovery"):
                print(f"[RECOVERY] Reconciled orphaned system states: {recovery_report}")
            try:
                from core.sokara_doctor import repair_rtss_vk_layers
                repair_rtss_vk_layers()
            except Exception:
                pass
            try:
                from core.rtss_pacer_engine import repair_non_ac_exclusion_profiles
                repaired_ac = repair_non_ac_exclusion_profiles()
                if repaired_ac:
                    print(f"[RECOVERY] Repaired non-AC RTSS exclusion profiles: {repaired_ac}")
            except Exception:
                pass
            try:
                from core import _migrate_pacer_user_settings
                _migrate_pacer_user_settings()
            except Exception:
                pass
        except Exception as e:
            print(f"[RECOVERY] Warning: Session reconcile error: {e}", file=sys.stderr)

    import threading
    threading.Thread(target=_async_startup_recovery, name="StartupRecoveryWorker", daemon=True).start()

    # Register pacer_backend shutdown and fast Qt application teardown (R12-06)
    try:
        atexit.register(_fast_teardown_once)
        app.aboutToQuit.connect(_fast_teardown_once)
        if hasattr(app, "commitDataRequest"):
            app.commitDataRequest.connect(lambda session: _fast_teardown_once())
    except Exception:
        pass

    from ui.main_window import MainWindow
    window = MainWindow()

    if app_icon:
        window.setWindowIcon(app_icon)

    start_minimized = '--minimized' in sys.argv or '-m' in sys.argv
    if start_minimized:
        window.hide()
        if hasattr(window, 'telemetry_worker') and window.telemetry_worker:
            window.telemetry_worker.set_throttled(True)
        from core.self_trimmer import trim_self_process_memory
        trim_self_process_memory()
        if hasattr(window, 'tray_icon') and window.tray_icon:
            from PyQt6.QtWidgets import QSystemTrayIcon
            window.tray_icon.showMessage(
                "Radeon Boost",
                "Berjalan di latar belakang (Mode Hemat Daya & Auto-Boost Aktif).",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
    else:
        window.setWindowOpacity(0.0)
        if sys.platform == 'win32':
            try:
                hwnd = int(window.winId())
                disable = ctypes.c_int(1)
                dwmapi = ctypes.windll.dwmapi
                dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
                dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
                dwmapi.DwmSetWindowAttribute(
                    hwnd, 3, ctypes.byref(disable), ctypes.sizeof(disable)
                )
            except Exception:
                pass
        window.show()

        from PyQt6.QtCore import QPropertyAnimation, QEasingCurve
        anim = QPropertyAnimation(window, b'windowOpacity', window)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        window._entrance_anim = anim

    sys.exit(app.exec())


if __name__ == '__main__':
    main()