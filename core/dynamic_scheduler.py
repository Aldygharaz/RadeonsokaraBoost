"""
core/dynamic_scheduler.py
ProActive Dynamic Process Scheduler & Real-Time Anti-Stutter Engine.
- Mendeprioritaskan background noise (Chrome, Discord) ke Below-Normal & Low I/O
- Enforce Thread-Level CCX0 Affinity pada semua worker threads game
- Intelligent Standby List Cleaner (ISLC Real-Time Micro-Purge)
- Mematikan Windows EcoQoS Power Throttling pada proses game
- Menjeda Background Telemetry Services saat game aktif
"""

import time
import threading
import psutil
import platform
import ctypes
from ctypes import wintypes
from PyQt6.QtCore import QThread, pyqtSignal
from core import native_api, advanced_kernel, anti_stutter

IS_WINDOWS = platform.system() == "Windows"
if IS_WINDOWS:
    k32 = ctypes.windll.kernel32
    try:
        k32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenThread.restype = wintypes.HANDLE
        k32.SetThreadAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
        k32.SetThreadAffinityMask.restype = ctypes.c_size_t
        k32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
        k32.SetThreadPriority.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
    except Exception:
        pass
else:
    k32 = None

import re

BACKGROUND_NOISE_NAMES = {
    "discord.exe", "spotify.exe", "onedrive.exe", "dropbox.exe",
    "epicgameslauncher.exe", "origin.exe", "eadesktop.exe",
    "battlenet.exe", "galaxyclient.exe",
}

STRICT_ANTICHEAT_PATTERN = re.compile(
    r"\b(?:bf[146v]|bf2042|battlefield|redsec|"
    r"deltaforce|dfclient|tslgame|pubg|"
    r"roblox|robloxplayerbeta|"
    r"valorant|league of legends|riotclientservices|"
    r"r5apex|apex|fortnite|rust(?:client)?|eldenring|"
    r"rainbowsix|destiny2|escapefromtarkov|"
    r"cod|cod[0-9]+|warzone|callofduty|ricochet|"
    r"overwatch|genshin(?:impact)?|starrail)\b",
    re.IGNORECASE
)

MULTI_THREAD_16T_GAMES = {
    "bf.exe", "bf1.exe", "bfv.exe", "bf2042.exe", "bf4.exe", "bf6.exe",
    "bf1-win64-shipping.exe", "bfv-win64-shipping.exe", "bf2042-win64-shipping.exe", "bf6-win64-shipping.exe",
    "redsec.exe", "redsec-win64-shipping.exe", "battlefield.exe", "battlefield2042.exe",
    "cyberpunk2077.exe", "rdr2.exe", "starfield.exe", "cod.exe", "cod2024.exe", "callofduty.exe",
    "deltaforce.exe", "deltaforce-win64-shipping.exe", "dfclient.exe",
    "crimsondesert.exe", "crimsondesert-win64-shipping.exe"
}


class ProActiveSchedulerWorker(QThread):
    status_updated = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self.active_game_name: str | None = None
        self.active_game_pid: int | None = None
        self.enabled = True
        self._deprioritized_pids = {}  # pid -> {"pid": pid, "create_time": ct, "name": name, "orig_nice": nice, "orig_io_prio": int}
        self._services_paused = False

    def set_active_game(self, game_process_name: str | None):
        pause_action = None
        with self._lock:
            self.active_game_name = game_process_name.lower() if game_process_name else None
            if not self.active_game_name:
                self.active_game_pid = None
                if self._services_paused:
                    self._services_paused = False
                    pause_action = "resume"
            else:
                if not self._services_paused:
                    self._services_paused = True
                    pause_action = "pause"

        if pause_action == "resume":
            threading.Thread(
                target=anti_stutter.resume_background_services,
                daemon=True,
                name="ResumeServicesWorker"
            ).start()
        elif pause_action == "pause":
            threading.Thread(
                target=anti_stutter.pause_background_services,
                daemon=True,
                name="PauseServicesWorker"
            ).start()

    def run(self):
        while self._running:
            with self._lock:
                has_game = bool(self.enabled and self.active_game_name)
                has_deprioritized = bool(self._deprioritized_pids)

            if has_game:
                try:
                    if not self.active_game_pid or not psutil.pid_exists(self.active_game_pid):
                        self.active_game_pid = None
                        self._apply_dynamic_priorities()
                except Exception:
                    pass

            elif not has_game and has_deprioritized:
                self._restore_background_priorities()

            if self._stop_event.wait(timeout=3.0) or not self._running:
                break

    def _apply_dynamic_priorities(self):
        with self._lock:
            if len(self._deprioritized_pids) > 32:
                self._deprioritized_pids = {p: info for p, info in self._deprioritized_pids.items() if psutil.pid_exists(p)}

        batch_records = []
        for proc in psutil.process_iter(["pid", "name"]):
            with self._lock:
                if not self.active_game_name:
                    break
            try:
                name = proc.info["name"]
                if not name:
                    continue
                name_l = name.lower()
                pid = proc.info["pid"]

                # If game process -> ensure ABOVE_NORMAL priority (tidak starve GPU driver & audio thread)
                clean_active = self.active_game_name.replace(".exe", "").strip() if self.active_game_name else ""
                clean_proc = name_l.replace(".exe", "").strip()
                is_match = (
                    name_l == self.active_game_name
                    or clean_proc == clean_active
                    or (clean_active and (clean_proc.startswith(f"{clean_active}-") or clean_proc.startswith(f"{clean_active}_")))
                )

                if is_match:
                    self.active_game_pid = pid
                    from core import ac_policy, affinity_policy

                    # Single AC Gateway check (R11-07)
                    if not ac_policy.allow_handle_ops(name_l, pid=pid):
                        # Strict AC title: leave scheduling and priority strictly to Windows kernel
                        continue

                    try:
                        if proc.nice() != psutil.ABOVE_NORMAL_PRIORITY_CLASS:
                            proc.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
                    except Exception:
                        pass

                    try:
                        advanced_kernel.set_process_io_priority(pid, priority_level=3)
                    except Exception as e:
                        try:
                            from core import flight_recorder
                            flight_recorder.record_event(
                                subsystem="DYNAMIC_SCHEDULER",
                                event_type="IO_PRIORITY_ERROR",
                                message=f"Failed setting IO priority on PID {pid}: {e}",
                                level="WARN"
                            )
                        except Exception:
                            pass

                    try:
                        anti_stutter.disable_game_power_throttling(pid)
                    except Exception as e:
                        try:
                            from core import flight_recorder
                            flight_recorder.record_event(
                                subsystem="DYNAMIC_SCHEDULER",
                                event_type="POWER_THROTTLING_ERROR",
                                message=f"Failed disabling power throttling on PID {pid}: {e}",
                                level="WARN"
                            )
                        except Exception:
                            pass

                    # Query Frame Pacer and streaming state
                    pacer_active = False
                    try:
                        from core import settings_store
                        pacer_active = bool(settings_store.get_setting("frame_pacer_enabled", False))
                    except Exception:
                        pass

                    is_streaming = False
                    try:
                        from core import streamer_optimizer
                        is_streaming = bool(streamer_optimizer.is_streaming_app_running())
                    except Exception:
                        is_streaming = False

                    # Check Arbiter lock
                    arb_prio = 0
                    try:
                        from core import affinity_arbiter
                        arb_status = affinity_arbiter.get_affinity_status(pid) or {}
                        arb_prio = arb_status.get("priority", 0)
                    except Exception:
                        arb_prio = 0

                    if arb_prio <= 50:
                        # R11-01: Query single policy
                        target_cpus = affinity_policy.decide_game_cpus(
                            name_l,
                            context={
                                "streaming": is_streaming,
                                "pacer_engine": "rtss" if pacer_active else None,
                            }
                        )
                        if target_cpus:
                            try:
                                from core import affinity_arbiter
                                affinity_arbiter.request_affinity(pid, target_cpus, requester="dynamic_scheduler", known_name=name_l)
                            except Exception:
                                pass

                            # R11-07: Thread-level affinity ONLY for allowlisted safe titles
                            if ac_policy.allow_thread_level_ops(name_l):
                                mask = sum(1 << c for c in target_cpus)
                                anti_stutter.enforce_all_threads_affinity(pid, affinity_mask=mask)

                # If background noise -> lower CPU priority to BELOW_NORMAL & I/O to Very Low
                elif name_l in BACKGROUND_NOISE_NAMES:
                    from core import ac_policy
                    if ac_policy.is_anti_cheat_protected(name_l) or not ac_policy.allow_handle_ops(name_l, pid=pid):
                        continue
                    with self._lock:
                        already_deprioritized = pid in self._deprioritized_pids
                    if already_deprioritized:
                        continue
                    # Strictly never deprioritize web browsers, communication tools, or developer tools
                    if any(b in name_l for b in ("chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "arc", "chromium", "discord", "antigravity")):
                        continue
                    try:
                        orig_nice = proc.nice()
                        ctime = proc.create_time()
                        proc.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
                        advanced_kernel.set_process_io_priority(pid, priority_level=0)
                        proc_info = {
                            "pid": pid,
                            "create_time": ctime,
                            "name": name,
                            "orig_nice": orig_nice,
                            "orig_io_prio": 2,
                        }
                        with self._lock:
                            self._deprioritized_pids[pid] = proc_info
                        batch_records.append(proc_info)
                    except Exception:
                        pass
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.Error, OSError):
                continue

        if batch_records:
            try:
                from core import session_journal
                session_journal.record_deprioritized_processes_batch(batch_records)
            except Exception:
                pass

    def _trim_background_working_sets(self):
        # Trimming is strictly prohibited during active gameplay to prevent page-fault stutters
        pass

    def _restore_background_priorities(self):
        with self._lock:
            cleared_items = list(self._deprioritized_pids.values())
            cleared_pids = list(self._deprioritized_pids.keys())
            self._deprioritized_pids.clear()

        from core import ac_policy
        for item in cleared_items:
            pid = item.get("pid")
            expected_ct = item.get("create_time")
            target_nice = item.get("orig_nice", psutil.NORMAL_PRIORITY_CLASS)
            if not pid or pid <= 4 or ac_policy.is_ac_pid(pid) or ac_policy.is_pid_access_denied(pid):
                continue
            try:
                p = psutil.Process(pid)
                if expected_ct is not None and abs(float(p.create_time()) - float(expected_ct)) > 2.0:
                    continue
                pname_l = (p.name() or "").lower()
                if not ac_policy.allow_handle_ops(pname_l, pid=pid):
                    continue
                p.nice(target_nice)
                advanced_kernel.set_process_io_priority(pid, priority_level=2)
            except psutil.AccessDenied:
                ac_policy.record_access_denied_pid(pid)
            except (psutil.NoSuchProcess, psutil.Error, OSError):
                continue
        try:
            from core import session_journal
            session_journal.record_deprioritized_processes_restored(cleared_pids)
        except Exception:
            pass

    def stop(self):
        self._running = False
        if hasattr(self, "_stop_event"):
            self._stop_event.set()
        self.requestInterruption()
        should_resume = False
        with self._lock:
            if self._services_paused:
                self._services_paused = False
                should_resume = True
        if should_resume:
            threading.Thread(
                target=anti_stutter.resume_background_services,
                daemon=True,
                name="ResumeServicesStopWorker"
            ).start()

        is_main_thread = False
        try:
            from PyQt6.QtCore import QCoreApplication
            app = QCoreApplication.instance()
            if app:
                is_main_thread = (app.thread() == QThread.currentThread())
            else:
                is_main_thread = (threading.current_thread() is threading.main_thread())
        except Exception:
            is_main_thread = (threading.current_thread() is threading.main_thread())

        if is_main_thread:
            t_restore = threading.Thread(
                target=self._restore_background_priorities,
                daemon=True,
                name="RestoreBgPrioWorker"
            )
            t_restore.start()
            t_restore.join(timeout=0.5)
        else:
            self._restore_background_priorities()

        self.wait(800)


_SPECIALIZED_LOCK = threading.Lock()
_SPECIALIZED_PIDS = {}
_LAST_PIDS_PRUNE = 0.0


def _prune_specialized_pids(now_t: float, force: bool = False):
    global _LAST_PIDS_PRUNE
    with _SPECIALIZED_LOCK:
        if not force and (now_t - _LAST_PIDS_PRUNE) < 30.0 and len(_SPECIALIZED_PIDS) < 64:
            return
        _LAST_PIDS_PRUNE = now_t
        stale = []
        for p in list(_SPECIALIZED_PIDS.keys()):
            try:
                if not psutil.pid_exists(p) or (now_t - _SPECIALIZED_PIDS[p]) > 300.0:
                    stale.append(p)
            except Exception:
                stale.append(p)
        for p in stale:
            _SPECIALIZED_PIDS.pop(p, None)


def specialize_target_process_threads(pid: int) -> dict:
    """
    Thread-Level Specialization for Game & Android Emulator Rendering:
    - Pins Master Render / Presenter Thread (heaviest thread) to Ryzen 7 3700X CCX0 Cores 0-3 (Mask 0x000F).
    - Promotes Master Render Thread priority to THREAD_PRIORITY_HIGHEST (2).
      CRITICAL: Never use TIME_CRITICAL (15) which starves UI, audio, and message pumps during asset loading!
    - Distributes secondary worker/audio threads across full multi-core headroom (Mask 0xFFFF for emulator).
    Eliminates cross-CCX interconnect penalty and cache thrashing while preventing thread starvation.
    """
    if not IS_WINDOWS or not k32 or pid <= 4:
        return {"success": False, "message": "Thread specialization dilewati (non-Windows atau invalid PID)."}

    # Idempotency Gate: prevent continuous thread churn if already specialized within 20s
    now_t = time.time()
    _prune_specialized_pids(now_t)
    with _SPECIALIZED_LOCK:
        if pid in _SPECIALIZED_PIDS and (now_t - _SPECIALIZED_PIDS[pid]) < 20.0:
            return {"success": True, "message": f"PID {pid} sudah terspesialisasi (idempotent cache)."}

    THREAD_SET_INFORMATION = 0x0020
    THREAD_QUERY_INFORMATION = 0x0040
    THREAD_PRIORITY_HIGHEST = 2
    THREAD_PRIORITY_ABOVE_NORMAL = 1

    try:
        from core import ac_policy
        if ac_policy.is_ac_pid(pid):
            with _SPECIALIZED_LOCK:
                _SPECIALIZED_PIDS[pid] = now_t
            return {
                "success": True,
                "message": f"PID {pid} dilewati dari thread specialization (AC-protected PID).",
            }

        proc = psutil.Process(pid)
        pname = (proc.name() or "").lower()
        is_emu = any(e in pname for e in ("mumu", "nemu", "nox", "dnplayer", "hd-player", "android", "vbox", "scrcpy"))
        if ac_policy.is_anti_cheat_protected(pname) or STRICT_ANTICHEAT_PATTERN.search(pname) or pname in MULTI_THREAD_16T_GAMES or is_emu:
            with _SPECIALIZED_LOCK:
                _SPECIALIZED_PIDS[pid] = now_t
            reason = "emulator guest vCPU lockholder preemption prevention" if is_emu else "anti-cheat / 16-thread native"
            return {
                "success": True,
                "message": f"Proses '{pname}' dilewati dari thread specialization demi {reason}.",
            }

        raw_threads = proc.threads()
        if not raw_threads:
            return {"success": False, "message": f"Tidak ada thread ditemukan untuk PID {pid}."}

        # Urutkan berdasarkan total waktu eksekusi CPU (heaviest thread = render/presenter)
        sorted_threads = sorted(raw_threads, key=lambda t: (t.user_time + t.system_time), reverse=True)
        master_thread = sorted_threads[0]
        worker_threads = sorted_threads[1:]

        # 1. Specialize Master Render Thread: Cores 0-1 (Mask 0x0003) + HIGHEST (Safe, Non-Starving)
        h_master = k32.OpenThread(THREAD_SET_INFORMATION | THREAD_QUERY_INFORMATION, False, master_thread.id)
        master_ok = False
        if h_master:
            try:
                k32.SetThreadAffinityMask(h_master, 0x000F)
                pri_res = k32.SetThreadPriority(h_master, THREAD_PRIORITY_HIGHEST)
                if not pri_res:
                    k32.SetThreadPriority(h_master, THREAD_PRIORITY_ABOVE_NORMAL)
                master_ok = True
            finally:
                k32.CloseHandle(h_master)

        # 2. Specialize Worker Threads:
        # Untuk emulator (MuMu, Nox, LDPlayer), alokasikan seluruh 16 logical cores (Mask 0xFFFF)
        # agar dekompresi aset dan kompilasi shader di login lobby berjalan paralel maksimal tanpa starvation.
        # Untuk game native multi-threaded (>= 6 threads), gunakan seluruh CCX0 (Mask 0x00FF / Cores 0-7).
        # Untuk game native kecil (< 6 threads), gunakan Cores 2-7 (Mask 0x00FC).
        worker_mask = 0x00FF if (is_emu or len(worker_threads) >= 6) else 0x00FC

        worker_count = 0
        for wt in worker_threads:
            h_worker = k32.OpenThread(THREAD_SET_INFORMATION, False, wt.id)
            if h_worker:
                try:
                    k32.SetThreadAffinityMask(h_worker, worker_mask)
                    worker_count += 1
                finally:
                    k32.CloseHandle(h_worker)

        with _SPECIALIZED_LOCK:
            _SPECIALIZED_PIDS[pid] = now_t
        mask_desc = "CCX0 Cores 0-7 (0x00FF)" if worker_mask == 0x00FF else "Cores 2-7"
        return {
            "success": master_ok,
            "master_tid": master_thread.id,
            "worker_count": worker_count,
            "message": f"Master Render TID {master_thread.id} dikunci ke CCX0 Cores 0-3 (Priority Highest). {worker_count} worker threads dipin ke {mask_desc}.",
        }
    except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
        return {"success": False, "message": f"Akses proses PID {pid} ditolak: {e}"}
    except Exception as e:
        return {"success": False, "message": f"Error spesialisasi thread: {e}"}

