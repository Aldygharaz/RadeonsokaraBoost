"""
core/realtime_game_sentinel.py
Zero-Latency Real-Time Game Sentinel & Win32 Foreground Event Hook.
Mendeteksi proses game secara instan, mengunci affinity & priority sekali (idempotent),
dan otomatis masuk ke DORMANT MODE saat game aktif agar CPU usage 0.00% (Zero Lag & Zero Stutter).
"""

import ctypes
from ctypes import wintypes
import time
import threading
import platform
import sys
import psutil
from typing import Dict, Any, Optional, Tuple
from PyQt6.QtCore import pyqtSignal, QThread
from core import native_api, io_priority_engine

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    try:
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    except Exception:
        pass
else:
    user32 = None
    kernel32 = None

KNOWN_GAMES_DICT = {
    "robloxplayerbeta": "Roblox",
    "roblox": "Roblox",
    "dfclient": "Delta Force",
    "dfclient-win64-shipping": "Delta Force",
    "deltaforce-win64-shipping": "Delta Force",
    "deltaforceclient-win64-shipping": "Delta Force",
    "deltaforce": "Delta Force",
    "cs2": "Counter-Strike 2",
    "csgo": "CS:GO",
    "valorant-win64-shipping": "VALORANT",
    "valorant": "VALORANT",
    "r5apex": "Apex Legends",
    "apex": "Apex Legends",
    "tslgame": "PUBG: BATTLEGROUNDS",
    "pubg": "PUBG",
    "overwatch": "Overwatch 2",
    "cod": "Call of Duty / Warzone",
    "warzone": "Warzone",
    "modernwarfare": "Call of Duty",
    "crimsondesert": "Crimson Desert",
    "crimsondesert-win64-shipping": "Crimson Desert",
    "crimsondesert_dx12": "Crimson Desert",
    "blackspace": "Crimson Desert",
    "cyberpunk2077": "Cyberpunk 2077",
    "b1-win64-shipping": "Black Myth: Wukong",
    "blackmythwukong": "Black Myth: Wukong",
    "rdr2": "Red Dead Redemption 2",
    "hogwartslegacy": "Hogwarts Legacy",
    "starfield": "Starfield",
    "witcher3": "The Witcher 3",
    "fortniteclient-win64-shipping": "Fortnite",
    "fortnite": "Fortnite",
    "rainbowsix": "Rainbow Six Siege",
    "rainbowsix_vulkan": "Rainbow Six Siege",
    "dota2": "Dota 2",
    "leagueclientux": "League of Legends",
    "league of legends": "League of Legends",
    "gta5": "Grand Theft Auto V",
    "genshinimpact": "Genshin Impact",
    "deadlock": "Deadlock",
    "naraka": "Naraka: Bladepoint",
    "rustclient": "Rust",
    "rust": "Rust",
    "escapefromtarkov": "Escape from Tarkov",
    "javaw": "Minecraft",
    "minecraft": "Minecraft",
    "eldenring": "Elden Ring",
    "helldivers2": "Helldivers 2",
    "thefinals": "THE FINALS",
    "marvelrivals": "Marvel Rivals",
    # --- Battlefield / EA Frostbite Engine (tambahan BF6 fix) ---
    "bf6": "Battlefield 6",
    "bf6-win64-shipping": "Battlefield 6",
    "redsec": "Battlefield 6 (Red Section)",
    "redsec-win64-shipping": "Battlefield 6 (Red Section)",
    "battlefield": "Battlefield",
    "bf2042": "Battlefield 2042",
    "bf2042-win64-shipping": "Battlefield 2042",
    "bfv": "Battlefield V",
    "bfv-win64-shipping": "Battlefield V",
    "bf1": "Battlefield 1",
    "bf1-win64-shipping": "Battlefield 1",
    "bf4": "Battlefield 4",
    "bf4-win64-shipping": "Battlefield 4",
    "bfh-win64-shipping": "Battlefield Hardline",
    "bfbc2game": "Bad Company 2",
    # --- EA & Other Frostbite Games ---
    "fe_release": "Fe (EA)",
    "nfsunbound": "Need for Speed Unbound",
    "nfsheat_x64": "NFS Heat",
    "nfsmw": "NFS: Most Wanted",
    "fifasoccer": "EA FC / FIFA",
    "fifa23": "FIFA 23",
    "fc24": "EA SPORTS FC 24",
    "fc25": "EA SPORTS FC 25",
    "nhl": "NHL (EA Sports)",
    "starwarsjedisurvivorgameplaypc": "Star Wars Jedi: Survivor",
    "thecrewmotorfest": "The Crew Motorfest",
    "palworld-win64-shipping": "Palworld",
    "palworld": "Palworld",
    "seaofstars": "Sea of Stars",
    "squadgame-win64-shipping": "Squad",
    "insurgency": "Insurgency: Sandstorm",
    # --- Android Emulators & Screen Mirroring ---
    "mumunxdevice": "MuMu Player 12",
    "mumunxmain": "MuMu Player 12",
    "mumunxheadless": "MuMu Player 12",
    "mumuvmmheadless": "MuMu Player 12",
    "mumuplayer": "MuMu Player",
    "nemuheadless": "MuMu Player",
    "scrcpy": "Scrcpy Mobile Mirror",
    "scrcpy-noconsole": "Scrcpy Mobile Mirror",
    "dnplayer": "LDPlayer",
    "ldplayer": "LDPlayer",
    "hd-player": "MSI App Player",
    "bstksvc": "MSI App Player Service",
    "nox": "NoxPlayer",
}


NON_GAME_EXECUTABLES = {
    # System & Windows Shell
    "explorer.exe", "taskhostw.exe", "shellexperiencehost.exe", "searchhost.exe",
    "startmenuexperiencehost.exe", "radeonboost.exe", "radeonboost_manual.exe", "fps-booster.exe",
    "python.exe", "pythonw.exe", "code.exe", "devenv.exe", "cmd.exe", "powershell.exe",
    "conhost.exe", "taskmgr.exe", "audiodg.exe", "svchost.exe", "dwm.exe", "csrss.exe",
    "winlogon.exe", "services.exe", "lsass.exe", "fontdrvhost.exe",
    # Browsers & Communication
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "discord.exe",
    "spotify.exe", "onedrive.exe", "dropbox.exe",
    # Game Launchers & Store Services
    "steam.exe", "steamwebhelper.exe", "steamservice.exe",
    "epicgameslauncher.exe", "epicwebhelper.exe",
    "origin.exe", "originthinsetupinternal.exe",
    "eadesktop.exe", "eadm.exe", "eaconnect_microsoft.exe", "link2ea.exe", "eabackgroundservice.exe",
    "riotclientservices.exe", "riotclientux.exe",
    "upc.exe", "uplay.exe", "ubisoftconnect.exe", "ubisoftgamelauncher.exe",
    "gog.galaxy.client.exe", "galaxyclient.exe", "battlenet.exe", "agent.exe",
    "levelinfinite.exe", "levelinfinitelauncher.exe", "li_launcher.exe", "lilauncher.exe",
    "df_launcher.exe", "deltaforcelauncher.exe",
    # Anti-Cheats & Integrity Guardians (NEVER treat as games)
    "eaanticheat.gameservice.exe", "eaanticheat.exe", "eaanticheat.gameservice.launcher.exe",
    "easyanticheat.exe", "easyanticheat_eos.exe", "easyanticheat_setup.exe",
    "battleye.exe", "bedaisy.sys", "vgc.exe", "vgtray.exe",
    "ace-base.exe", "ace-guard.exe", "anticheat_expert.exe", "sguard.exe", "sguard64.exe",
    "sguardupdate.exe", "tp3helper.exe", "tensafe.exe", "tesvc.exe",
    "blackcipher.aes", "blackcall.aes", "byfron.dll", "hyperion.dll",
}


_SENTINEL_STATE_LOCK = threading.RLock()
_SENTINEL_INSTANCE = None


def get_active_game_info() -> Dict[str, Any]:
    """
    Retrieve currently detected active foreground game info (R8-01).
    Thread-safe, non-blocking atomic copy of sentinel tracking state.
    """
    with _SENTINEL_STATE_LOCK:
        inst = _SENTINEL_INSTANCE
        if inst is None or not getattr(inst, "active_pid", 0):
            return {
                "active": False,
                "pid": 0,
                "proc_name": "",
                "title": "",
                "create_time": 0.0,
            }
        return {
            "active": True,
            "pid": int(getattr(inst, "active_pid", 0)),
            "proc_name": str(getattr(inst, "active_proc_name", "")),
            "title": str(getattr(inst, "active_game_title", "")),
            "create_time": float(getattr(inst, "active_create_time", 0.0)),
        }


_RESTORE_LOCK = threading.RLock()
_SESSION_GEN = 0
_SESSION_ACTIVE = False


def mark_session_active(source: str = "sentinel") -> int:
    """Marks system optimization session active and increments generation counter under lock."""
    global _SESSION_GEN, _SESSION_ACTIVE
    with _RESTORE_LOCK:
        _SESSION_GEN += 1
        _SESSION_ACTIVE = True
        return _SESSION_GEN


def is_session_active() -> bool:
    with _RESTORE_LOCK:
        return _SESSION_ACTIVE


def unified_restore_system_state(source: str = "sentinel", dead_pid: int = 0, async_exec: bool = True) -> bool:
    """
    Unified idempotent system state restore with generation lock.
    Executes in a short-lived background worker thread if async_exec=True so it never blocks sentinel loop.
    Cancels gracefully if a new game session starts mid-restore (generation mismatch).
    """
    global _SESSION_ACTIVE, _SESSION_GEN
    with _RESTORE_LOCK:
        if not _SESSION_ACTIVE:
            return False
        _SESSION_ACTIVE = False
        target_gen = _SESSION_GEN

    def _do_restore():
        with _RESTORE_LOCK:
            if _SESSION_GEN != target_gen:
                return False

        try:
            from core import optimizer, gpu_clock_lock, affinity_arbiter, anti_stutter

            # Step 1: restore background processes
            optimizer.restore_isolated_background_processes()

            with _RESTORE_LOCK:
                if _SESSION_GEN != target_gen:
                    return False

            # Step 2: restore GPU clock floor
            gpu_clock_lock.restore_gpu_clock_floor(source=source)

            with _RESTORE_LOCK:
                if _SESSION_GEN != target_gen:
                    return False

            # Step 3: release affinity for dead PID
            if dead_pid > 0:
                try:
                    affinity_arbiter.release_affinity(dead_pid, requester=None)
                except Exception:
                    pass
                try:
                    from core import ac_policy
                    ac_policy.clear_ac_pid(dead_pid)
                except Exception:
                    pass
            affinity_arbiter.clear_stale_pids()

            # Step 4: restore background services
            with _RESTORE_LOCK:
                if _SESSION_GEN != target_gen:
                    return False
            anti_stutter.resume_background_services()

            # Step 5: restore presentation tuning and frame pacer cadence lock
            with _RESTORE_LOCK:
                if _SESSION_GEN != target_gen:
                    return False
            try:
                from core import hardware_present_engine, frame_pacer, session_journal
                with frame_pacer.pacer_caller("auto_release"):
                    frame_pacer.disable_frame_pacing()
                hardware_present_engine.restore_console_presentation_tuning()
                # Symmetrically restore per-app DirectFlip and AppCompat preferences (R10-06)
                cur_j = session_journal.read_journal()
                touched_exes = cur_j.get("directflip_touched_exes", [])
                for e_path in touched_exes:
                    hardware_present_engine.restore_process_directflip_preferences(e_path)
                session_journal.clear_directflip_touched_exes()
            except Exception:
                pass

            return True
        except Exception:
            return False

    if async_exec:
        worker = threading.Thread(target=_do_restore, name="AsyncSystemRestoreWorker", daemon=True)
        worker.start()
        return True
    else:
        return _do_restore()


class RealtimeGameSentinel(QThread):
    """
    Sub-millisecond Real-Time Game Sentinel.
    Idempotent: hanya mengunci kernel sekali saat game terdeteksi, lalu tidur tanpa beban CPU.
    """
    game_focused = pyqtSignal(str, str, int)  # game_title, proc_name, pid
    game_unfocused = pyqtSignal(str)          # proc_name

    def __init__(self, parent=None):
        super().__init__(parent)
        global _SENTINEL_INSTANCE
        _SENTINEL_INSTANCE = self
        self._running = True
        self._stop_event = threading.Event()
        self.active_pid = 0
        self.active_proc_name = ""
        self.active_game_title = ""
        self.active_create_time = 0.0
        self._locked_pid = 0
        self._locked_target_cores = []
        self._pending_unfocus = None
        self._active_is_ac = False

    def run(self):
        try:
            from core import session_journal
            t_wait_start = time.perf_counter()
            while not getattr(self, "_stop_event", threading.Event()).is_set() and (time.perf_counter() - t_wait_start < 5.0):
                if hasattr(session_journal, "RECOVERY_DONE_EVENT") and session_journal.RECOVERY_DONE_EVENT.is_set():
                    break
                time.sleep(0.02)
        except Exception:
            pass

        if getattr(self, "_stop_event", threading.Event()).is_set() or not self._running:
            return

        last_scan = 0.0
        last_heal = time.perf_counter()
        while self._running:
            try:
                now = time.perf_counter()

                # 1. Fast Foreground Window Check (Super lightweight Win32 API)
                if IS_WINDOWS and user32:
                    hwnd = user32.GetForegroundWindow()
                    if hwnd:
                        pid = wintypes.DWORD()
                        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                        curr_pid = pid.value

                        if curr_pid > 4 and curr_pid != self.active_pid:
                            self._check_and_boost_pid(curr_pid)

                # 1b. Check pending unfocus grace period (8.0s) to prevent exit/relaunch flapping
                if self._pending_unfocus and self.active_pid == 0:
                    if (now - self._pending_unfocus["time"]) >= 8.0:
                        pending = self._pending_unfocus
                        self._pending_unfocus = None
                        self.game_unfocused.emit(pending["proc_name"])
                        try:
                            from core import flight_recorder
                            flight_recorder.record_event(
                                subsystem="SENTINEL",
                                event_type="GAME_UNFOCUSED",
                                message=f"Game '{pending['proc_name']}' (PID {pending['pid']}) ditutup. Memulihkan status sistem setelah grace period.",
                                level="INFO",
                                data={"proc_name": pending["proc_name"], "pid": pending["pid"]},
                            )
                        except Exception:
                            pass
                        unified_restore_system_state(source="sentinel", dead_pid=pending["pid"])

                # 2. Check active game process liveness (every 2.5s)
                if self.active_pid > 0:
                    dead_pid = self.active_pid
                    if not psutil.pid_exists(dead_pid):
                        old_proc = self.active_proc_name
                        self.active_pid = 0
                        self.active_proc_name = ""
                        self.active_game_title = ""
                        self.active_create_time = 0.0
                        self._locked_pid = 0
                        self._active_is_ac = False
                        # Schedule unfocus with 8-second grace period
                        self._pending_unfocus = {
                            "pid": dead_pid,
                            "proc_name": old_proc,
                            "time": now
                        }

                # 3. Fallback scan only when NO game is active (every 5.0s)
                elif (now - last_scan) > 5.0 and not self._pending_unfocus:
                    last_scan = now
                    self._scan_running_processes()

                # 4. Periodic Real-Time Self-Healing & Drift Watchdog (5s when game active, 15s when idle)
                heal_interval = 5.0 if self.active_pid > 0 else 15.0
                if (now - last_heal) > heal_interval:
                    last_heal = now
                    self.heal_system_drift(_from_loop=True)

            except Exception as e:
                now_err = time.perf_counter()
                if not hasattr(self, "_last_loop_err") or (now_err - self._last_loop_err) > 10.0:
                    self._last_loop_err = now_err
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="SENTINEL",
                            event_type="LOOP_EXCEPTION",
                            message=f"Exception in sentinel run loop: {e}",
                            level="WARN",
                        )
                    except Exception:
                        pass

            # When game is active, sleep longer (1000ms) to ensure 0.00% CPU overhead & Zero Anticheat Trapping
            sleep_sec = 1.0 if self.active_pid > 0 else 0.5
            if self._stop_event.wait(timeout=sleep_sec) or not self._running:
                break


    def _match_game_title(self, pname: str) -> str:
        if not pname:
            return ""
        pname_l = pname.lower()
        if pname_l in NON_GAME_EXECUTABLES:
            return ""
        if any(term in pname_l for term in [
            "anticheat", "launcher", "updater", "service", "crash", "handler",
            "helper", "overlay", "installer", "setup", "eaconnect", "eadesktop",
            "steamservice", "riotclient", "battlenet"
        ]):
            return ""

        pname_base = pname_l.replace(".exe", "")

        # 1. Exact match with dictionary
        if pname_base in KNOWN_GAMES_DICT:
            return KNOWN_GAMES_DICT[pname_base]

        # 2. Strict Prefix / sanitized word matching
        for k, title in KNOWN_GAMES_DICT.items():
            if not title:
                continue
            if pname_base == k or pname_base.startswith(f"{k}-") or pname_base.startswith(f"{k}_"):
                return title

        return ""

    def _check_and_boost_pid(self, pid: int):
        try:
            proc = psutil.Process(pid)
            pname = (proc.name() or "").lower()
            detected_title = self._match_game_title(pname)

            if detected_title:
                try:
                    uptime = time.time() - proc.create_time()
                except Exception:
                    uptime = 0.0

                # Debounce check: process must be alive >= 3.0s to avoid flapping on transient launcher stubs
                if uptime < 3.0:
                    return

                # Cancel pending unfocus grace period if new/same game is running
                if self._pending_unfocus:
                    self._pending_unfocus = None

                if self.active_pid > 0 and self.active_pid != pid and self.active_proc_name:
                    self.game_unfocused.emit(self.active_proc_name)

                self.active_pid = pid
                self.active_proc_name = proc.name()
                self.active_game_title = detected_title
                try:
                    self.active_create_time = float(proc.create_time())
                except Exception:
                    self.active_create_time = float(time.time())

                if self._locked_pid != pid:
                    self._locked_pid = pid
                    mark_session_active(source="sentinel")
                    self._apply_instant_game_lock(pid)
                    self.game_focused.emit(detected_title, proc.name(), pid)
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="SENTINEL",
                            event_type="GAME_FOCUSED",
                            message=f"Game '{detected_title}' (PID {pid}, {proc.name()}) terdeteksi di foreground",
                            level="INFO",
                            data={"pid": pid, "proc_name": proc.name(), "game_title": detected_title, "uptime": round(uptime, 2)},
                        )
                    except Exception:
                        pass
        except Exception:
            pass

    def _scan_running_processes(self):
        try:
            from core.daemon import _get_running_pids
            pids = _get_running_pids()
            for pid in pids:
                if pid <= 4:
                    continue
                try:
                    p = psutil.Process(pid)
                    pname = (p.name() or "").lower()
                    detected_title = self._match_game_title(pname)
                    if detected_title:
                        try:
                            uptime = time.time() - p.create_time()
                        except Exception:
                            uptime = 0.0
                        if uptime < 3.0:
                            continue

                        if self._pending_unfocus:
                            self._pending_unfocus = None

                        self.active_pid = pid
                        self.active_proc_name = p.name()
                        self.active_game_title = detected_title
                        try:
                            self.active_create_time = float(p.create_time())
                        except Exception:
                            self.active_create_time = float(time.time())

                        if self._locked_pid != pid:
                            self._locked_pid = pid
                            mark_session_active(source="sentinel")
                            self._apply_instant_game_lock(pid)
                            self.game_focused.emit(detected_title, p.name(), pid)
                        return
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
                except Exception:
                    pass
        except Exception:
            pass

    def _apply_instant_game_lock(self, pid: int):
        t_start = time.perf_counter()
        try:
            p = psutil.Process(pid)
            pname = (p.name() or "").lower()
            cpu_cnt = psutil.cpu_count(logical=True) or 16

            # Frostbite, Unreal Engine 5, Call of Duty, Delta Force, Cyberpunk require full 16-thread headroom
            pname_base = pname[:-4] if pname.endswith(".exe") else pname
            is_16t_game = (
                pname_base in {
                    "bf", "bf1", "bf4", "bfv", "bf6", "bf2042", "battlefield", "redsec",
                    "cod", "cod2024", "callofduty", "warzone", "modernwarfare",
                    "deltaforce", "dfclient", "cyberpunk2077", "starfield", "rdr2",
                }
                or any(
                    pname_base.startswith(f"{pfx}-") or pname_base.startswith(f"{pfx}_")
                    for pfx in ("bf1", "bf4", "bfv", "bf6", "bf2042", "battlefield", "redsec", "deltaforce", "dfclient", "cod", "cyberpunk")
                )
            )
            is_strict_ac = False
            try:
                from core import ac_policy
                is_strict_ac = bool(ac_policy.is_anti_cheat_protected(pname))
            except Exception:
                is_strict_ac = False
            if not is_strict_ac:
                try:
                    from core.dynamic_scheduler import STRICT_ANTICHEAT_PATTERN
                    is_strict_ac = bool(STRICT_ANTICHEAT_PATTERN.search(pname))
                except Exception:
                    is_strict_ac = any(k in pname for k in ("roblox", "byfron", "hyperion", "battlefield", "redsec", "deltaforce", "dfclient", "pubg", "tslgame", "valorant", "r5apex", "rustclient", "eaanticheat", "easyanticheat", "warzone", "callofduty", "ricochet", "overwatch"))
            self._active_is_ac = is_strict_ac
            if is_strict_ac:
                try:
                    from core import ac_policy
                    ac_policy.mark_ac_pid(pid, pname)
                except Exception:
                    pass

            is_streaming = False
            try:
                from core import streamer_optimizer
                is_streaming = bool(streamer_optimizer.is_streaming_app_running())
            except Exception:
                is_streaming = False

            pacer_active = False
            try:
                from core import settings_store
                pacer_active = bool(settings_store.get_setting("frame_pacer_enabled", False))
            except Exception:
                pacer_active = False

            is_emu = any(k in pname for k in ("mumu", "nemu", "dnplayer", "ldplayer", "nox", "hd-player", "bluestacks", "scrcpy", "bstk"))

            cur_preset = ""
            try:
                from core import settings_store
                cur_preset = str(settings_store.get_setting("selected_preset", "normal")).lower()
            except Exception:
                cur_preset = "normal"

            is_esports_preset = cur_preset in ("esports", "160fps")
            is_aaa_preset = cur_preset == "aaa"

            # Check configured profile in profiles.json first
            configured_affinity = None
            try:
                from core import profiles
                p_dict = profiles.load_profiles()
                for p_name, p_data in p_dict.items():
                    if (p_data.get("process_name") or "").lower() == pname:
                        configured_affinity = p_data.get("affinity_mode")
                        break
            except Exception:
                configured_affinity = None

            if configured_affinity == "CCX0_ALL":
                # Explicit profile isolation: pure CCX0 (Cores 0-7, L3 Cache Locality, 0 Inter-CCX Stutter)
                ccx0_threads = max(1, min(8, cpu_cnt // 2)) if cpu_cnt >= 12 else min(8, cpu_cnt)
                target_cores = list(range(ccx0_threads))
            elif is_16t_game or is_aaa_preset:
                # Modern 16-thread multi-core engines (Battlefield, Delta Force, Cyberpunk):
                # When streaming: 12-thread headroom (Cores 0-11), sharing CCX1 lower with lightweight AMF encoder
                # When non-streaming: 14-thread headroom (Cores 0-13)
                # Strictly reserves Cores 14-15 for audiodg.exe / Audio Sanctuary
                if is_streaming:
                    safe_max = min(12, cpu_cnt - 2) if cpu_cnt >= 12 else cpu_cnt
                else:
                    safe_max = max(8, cpu_cnt - 2) if cpu_cnt >= 8 else cpu_cnt
                target_cores = list(range(safe_max))
            elif is_emu:
                # Android Emulators (MuMu / MSI / BlueStacks) require high-capacity headroom for multi-vCPU VMs
                # When streaming: 12-thread headroom (Cores 0-11)
                # When non-streaming: 14-thread headroom (Cores 0-13)
                if is_streaming:
                    safe_max = min(12, cpu_cnt - 2) if cpu_cnt >= 12 else cpu_cnt
                else:
                    safe_max = max(8, cpu_cnt - 2) if cpu_cnt >= 8 else cpu_cnt
                target_cores = list(range(safe_max))
            elif is_streaming or is_esports_preset or pacer_active:
                # Non-16T esports games / light games: CCX0 (Threads 0-7) pure L3 cache locality
                ccx0_threads = max(1, min(8, cpu_cnt // 2)) if cpu_cnt >= 12 else min(8, cpu_cnt)
                target_cores = list(range(ccx0_threads))
            else:
                from core.precision_pacer_engine import is_esports_game_process
                if is_esports_game_process(pname):
                    ccx0_threads = max(1, min(8, cpu_cnt // 2)) if cpu_cnt >= 12 else min(8, cpu_cnt)
                    target_cores = list(range(ccx0_threads))
                else:
                    safe_max = max(8, cpu_cnt - 2) if cpu_cnt >= 8 else cpu_cnt
                    target_cores = list(range(safe_max))

            self._locked_target_cores = list(target_cores)

            if not is_strict_ac:
                try:
                    from core import affinity_arbiter
                    affinity_arbiter.request_affinity(pid, target_cores, requester="sentinel", known_name=pname)
                except Exception:
                    try:
                        p.cpu_affinity(target_cores)
                    except Exception:
                        pass

                if is_emu:
                    try:
                        from core import anti_stutter
                        emu_mask = sum(1 << c for c in target_cores)
                        anti_stutter.enforce_all_threads_affinity(pid, emu_mask)
                    except Exception:
                        pass

                try:
                    p.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
                except psutil.AccessDenied:
                    try:
                        from core.affinity_arbiter import mark_pid_protected
                        mark_pid_protected(pid, "sentinel_nice_access_denied")
                    except Exception:
                        pass
                except Exception:
                    pass

                native_api.disable_process_power_throttling(pid)
                io_priority_engine.boost_process_io_priority(pid)
            else:
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="SENTINEL",
                        event_type="AC_SAFE_MODE_ACTIVE",
                        message=f"Game '{pname}' (PID {pid}) ber-AntiCheat terdeteksi. Menggunakan AC-Safe Mode (zero handle injection ke proses game).",
                        level="INFO",
                        data={"pid": pid, "proc_name": pname}
                    )
                except Exception:
                    pass

            native_api.set_timer_resolution(0.5)

            # 1. CCX1 Background Bloat Eviction (Clean CCX0 Cores 0-7 exclusively for game)
            try:
                from core import optimizer
                optimizer.isolate_background_processes_to_ccx1([pid])
            except Exception:
                pass

            # 2. Audio Sanctuary & Sokara RNNoise isolation to CCX1 Cores 12-15
            try:
                from core import audio_latency
                audio_latency.apply_wasapi_low_latency_audio()
            except Exception:
                pass

            # 3. AMD Radeon GPU Anti-Downclocking Floor Lock
            # R17-04: Automated GPU clock floor lock removed from sentinel to avoid delayed PP_* writes and driver TDR;
            # GPU floor lock is strictly manual pre-game / dashboard configuration.

            if is_emu:
                try:
                    from core import mumu_scrcpy_optimizer
                    if any(k in pname for k in ("hd-player", "bluestacks", "bstk")):
                        mumu_scrcpy_optimizer.optimize_msi_player(affinity_mode="CCX0_ALL")
                    else:
                        mumu_scrcpy_optimizer.optimize_mumu_player(affinity_mode="CCX0_ALL")
                except Exception:
                    pass
                    
            # 4. Auto-hook Frame Pacer & DirectFlip
            try:
                from core import settings_store
                from core import frame_pacer
                from core import hardware_present_engine
                
                is_pacer_enabled = settings_store.get_setting("pacer_user_enabled")
                if is_pacer_enabled is None:
                    is_pacer_enabled = settings_store.get_setting("frame_pacer_enabled", False)
                if is_pacer_enabled:
                    target_fps = settings_store.get_setting("pacer_user_target_fps")
                    if target_fps is None or int(target_fps or 0) <= 0:
                        target_fps = settings_store.get_setting("frame_pacer_target_fps", 0)
                    target_fps = int(target_fps or 0)
                    if target_fps > 0:
                        exe_path = ""
                        try:
                            exe_path = p.exe()
                        except Exception:
                            exe_path = pname
                        with frame_pacer.pacer_caller("auto_start"):
                            frame_pacer.apply_hot_pacing(target_fps=target_fps, console_mode=True, game_exe=exe_path, pid=pid)
                        ws_mb = 256 if settings_store.get_setting("tweak_pin_working_set", False) else 0
                        hardware_present_engine.enforce_process_directflip_preferences(
                            exe_path=exe_path,
                            pid=pid,
                            working_set_mb=ws_mb,
                            allow_tearing=False
                        )
            except Exception:
                pass
        except Exception:
            pass
        finally:
            dur_ms = (time.perf_counter() - t_start) * 1000.0
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="SENTINEL",
                    event_type="GAME_LOCK_APPLIED",
                    message=f"Game lock pipeline selesai dalam {dur_ms:.1f}ms",
                    level="INFO",
                    data={"pid": pid, "duration_ms": round(dur_ms, 2)}
                )
            except Exception:
                pass

    def heal_system_drift(self, force_timer_heal: bool = False, _from_loop: bool = False) -> dict:
        """
        Pillar 4: Automated liveness & drift self-healing method on Sentinel instance.
        """
        with _SENTINEL_STATE_LOCK:
            act_pid = self.active_pid
            t_cores = list(self._locked_target_cores)
            act_ac = getattr(self, "_active_is_ac", False)
            act_name = getattr(self, "active_proc_name", "")
        t_pid = (0 if (_from_loop and not act_pid) else (act_pid if act_pid else None))
        return heal_system_drift(
            active_pid=act_pid,
            target_cores=t_cores,
            target_pid=t_pid,
            only_if_game_active=True,
            force_timer_heal=force_timer_heal,
            active_is_ac=act_ac,
            active_name=act_name,
        )

    def stop(self):
        global _SENTINEL_INSTANCE
        self._running = False
        if hasattr(self, "_stop_event"):
            self._stop_event.set()
        self.requestInterruption()
        with _SENTINEL_STATE_LOCK:
            if _SENTINEL_INSTANCE is self:
                _SENTINEL_INSTANCE = None

        self.wait(500)


RealtimeGameSentinel._check_and_boost_pid.__pacer_kind__ = "auto_start"
unified_restore_system_state.__pacer_kind__ = "auto_release"

_HEAL_AUDIO_PIDS: list[tuple[int, str, float]] = []
_HEAL_AUDIO_SCAN_TS: float = 0.0


def heal_system_drift(
    active_pid: int = None,
    target_cores: list = None,
    target_pid: int = None,
    only_if_game_active: bool = False,
    force_timer_heal: bool = False,
    active_is_ac: bool = False,
    active_name: str = "",
) -> dict:
    """
    Pillar 4: Automated liveness & drift healer.
    Periodically verifies and:
    - Auto-repins audiodg.exe & RNNoise to Cores 14-15 if reset by Windows audio service.
    - Re-pins active game to CCX0 if reset by anti-cheat/OS.
    - Re-locks 0.500ms timer if relaxed.
    - Purges stale locks and checks arbiter drift.
    """
    global _HEAL_AUDIO_PIDS, _HEAL_AUDIO_SCAN_TS
    healed_report = {
        "audiodg_healed": False,
        "game_affinity_healed": False,
        "timer_healed": False,
        "arbiter_corrections": [],
        "details": [],
    }

    # 1. audiodg.exe & RNNoise self-healing (uses cached PIDs in production to avoid 5s full process_iter)
    try:
        from core import audio_latency
        from core._env import is_test_environment
        total_threads = psutil.cpu_count(logical=True) or 16
        expected_audio_cores = [total_threads - 2, total_threads - 1] if total_threads >= 4 else [total_threads - 1]
        expected_audio_set = set(expected_audio_cores)

        from core import ac_policy
        now_mono = time.monotonic()
        alive_audio = [
            entry for entry in _HEAL_AUDIO_PIDS
            if len(entry) == 3 and psutil.pid_exists(entry[0])
            and not ac_policy.is_ac_pid(entry[0])
            and not ac_policy.is_pid_access_denied(entry[0])
        ]
        needs_scan = is_test_environment() or not alive_audio or (now_mono - _HEAL_AUDIO_SCAN_TS) >= 30.0

        audio_procs = []
        if not needs_scan:
            for apid, aname, actime in alive_audio:
                try:
                    proc_obj = psutil.Process(apid)
                    if actime > 0.0 and abs(float(proc_obj.create_time()) - actime) > 2.0:
                        needs_scan = True
                        break
                    audio_procs.append((apid, aname, proc_obj))
                except psutil.AccessDenied:
                    ac_policy.record_access_denied_pid(apid)
                    needs_scan = True
                    break
                except psutil.NoSuchProcess:
                    needs_scan = True
                    break

        if needs_scan:
            audio_procs = []
            new_cache = []
            for p in psutil.process_iter(["pid", "name"]):
                try:
                    pid_val = p.info["pid"]
                    if ac_policy.is_ac_pid(pid_val) or ac_policy.is_pid_access_denied(pid_val):
                        continue
                    pname = (p.info["name"] or "").lower()
                    if pname in ("audiodg.exe", "sokara_rnnoise_pro.exe", "rnnoise.exe") or "sokara_rnnoise" in pname:
                        try:
                            ctime_val = float(p.create_time() or 0.0)
                        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                            ctime_val = 0.0
                        audio_procs.append((pid_val, pname, p))
                        new_cache.append((pid_val, pname, ctime_val))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            _HEAL_AUDIO_PIDS = new_cache
            _HEAL_AUDIO_SCAN_TS = now_mono

        for pid_val, pname, p in audio_procs:
            try:
                curr_aff = p.cpu_affinity()
                if set(curr_aff) != expected_audio_set:
                    audio_latency.enforce_audio_sanctuary_cores()
                    healed_report["audiodg_healed"] = True
                    healed_report["details"].append(f"audiodg.exe/rnnoise (PID {pid_val}) re-pinned to cores {expected_audio_cores}")
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="SELF_HEAL",
                            event_type="AUDIO_SANCTUARY_DRIFT_HEALED",
                            message=f"Audio service '{pname}' affinity reset by OS. Auto-repinned to cores {expected_audio_cores}.",
                            level="WARNING",
                            data={"pid": pid_val, "previous_affinity": curr_aff, "repaired_affinity": expected_audio_cores},
                        )
                    except Exception:
                        pass
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception as e:
        healed_report["details"].append(f"Audio heal error: {e}")

    # 2. Active Game CCX0 self-healing
    # Check if active_name itself is AC-protected if active_is_ac wasn't explicitly flagged
    if not active_is_ac and active_name:
        try:
            from core import ac_policy
            if ac_policy.is_anti_cheat_protected(active_name):
                active_is_ac = True
        except Exception:
            pass

    if active_is_ac:
        effective_target = target_pid if target_pid is not None else (active_pid or 0)
        healed_report["details"].append(f"Game PID {effective_target} ({active_name or 'AC-Game'}) skipped: AC-protected (Zero Handle Open)")
    else:
        if target_pid is None:
            if active_pid and active_pid > 0:
                target_pid = active_pid
            else:
                # Auto-detect active game if not explicitly supplied
                try:
                    from core import affinity_arbiter
                    with affinity_arbiter._ARBITER_LOCK:
                        for pid, state in affinity_arbiter._ACTIVE_AFFINITY_STATE.items():
                            req = state.get("requester", "")
                            if req in ("sentinel", "master_profile", "daemon") and psutil.pid_exists(pid):
                                target_pid = pid
                                break
                except Exception:
                    pass

                if target_pid is None or target_pid <= 0:
                    try:
                        for p in psutil.process_iter(["pid", "name"]):
                            raw_name = (p.info["name"] or "").lower()
                            # R30-06: Exclude services like *svc.exe and *service.exe
                            if raw_name.endswith("svc.exe") or raw_name.endswith("service.exe"):
                                continue
                            pname = raw_name.replace(".exe", "")
                            if pname in KNOWN_GAMES_DICT:
                                # R30-01 / R30-06: Check AC policy before choosing candidate PID
                                try:
                                    from core import ac_policy
                                    if not ac_policy.allow_handle_ops(raw_name, pid=p.info["pid"]):
                                        continue
                                except Exception:
                                    pass
                                target_pid = p.info["pid"]
                                break
                    except Exception:
                        pass

        if target_pid and target_pid > 0 and psutil.pid_exists(target_pid):
            try:
                tname = (active_name or "").lower()
                if not tname:
                    try:
                        tname = (psutil.Process(target_pid).name() or "").lower()
                    except Exception:
                        pass

                # R30-06: Exclude service processes
                if tname.endswith("svc.exe") or tname.endswith("service.exe"):
                    healed_report["details"].append(f"Game PID {target_pid} ({tname}) skipped: service process")
                else:
                    # R30-01 / R31-02: AC policy (string check first) and arbiter check BEFORE touching handles or cpu_affinity
                    allow_affinity = True
                    try:
                        from core import ac_policy, affinity_arbiter
                        if not ac_policy.allow_handle_ops(tname, pid=target_pid) or affinity_arbiter.is_pid_protected(target_pid):
                            allow_affinity = False
                            healed_report["details"].append(f"Game PID {target_pid} ({tname}) skipped: AC-protected/handle ops disallowed")
                    except Exception:
                        pass

                    if allow_affinity:
                        total_threads = psutil.cpu_count(logical=True) or 16
                        expected_game_cores = target_cores if target_cores else list(range(min(8, total_threads)))
                        game_proc = psutil.Process(target_pid)
                        curr_game_aff = game_proc.cpu_affinity()

                        if set(curr_game_aff) != set(expected_game_cores):
                            should_repin = True
                            try:
                                from core import affinity_arbiter
                                st = affinity_arbiter.get_affinity_status(target_pid) or {}
                                existing_prio = st.get("priority", 0)
                                if existing_prio > 60:
                                    should_repin = False
                            except Exception:
                                pass

                            if should_repin:
                                repinned = False
                                try:
                                    from core import affinity_arbiter
                                    repinned = affinity_arbiter.request_affinity(target_pid, expected_game_cores, requester="sentinel", force=False, known_name=tname)
                                except Exception:
                                    pass
                                if repinned:
                                    healed_report["game_affinity_healed"] = True
                                    healed_report["details"].append(f"Game PID {target_pid} re-pinned to cores {expected_game_cores}")
                                    try:
                                        from core import flight_recorder
                                        flight_recorder.record_event(
                                            subsystem="SELF_HEAL",
                                            event_type="GAME_AFFINITY_DRIFT_HEALED",
                                            message=f"Game PID {target_pid} ({game_proc.name()}) affinity drifted. Auto-repinned to CCX0 cores {expected_game_cores}.",
                                            level="WARNING",
                                            data={"pid": target_pid, "previous_affinity": curr_game_aff, "target_cores": expected_game_cores},
                                        )
                                    except Exception:
                                        pass
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                try:
                    from core.affinity_arbiter import mark_pid_protected
                    mark_pid_protected(target_pid, "sentinel_heal_access_denied")
                except Exception:
                    pass
            except Exception as e:
                healed_report["details"].append(f"Game affinity heal error: {e}")

    # 3. Timer resolution self-healing (only when game is active or general system heal without explicit target_pid=0)
    should_heal_timer = True
    if target_pid == 0:
        should_heal_timer = False
    elif only_if_game_active:
        effective_check_pid = target_pid if target_pid is not None else (active_pid or 0)
        should_heal_timer = bool(effective_check_pid and effective_check_pid > 0)

    if should_heal_timer:
        try:
            from core import native_api, timer_irq_lock
            timer_info = native_api.query_timer_resolution()
            curr_timer = timer_info.get("current_ms", 1.0)
            now_ts = time.time()
            last_heal_ts = getattr(sys, "_rb_last_timer_heal_ts", 0.0)

            # Heal if explicitly forced, our process timer lock was relaxed, or if global relaxed with 5-minute backoff
            if force_timer_heal or not getattr(timer_irq_lock, "_TIMER_PERIOD_LOCKED", True) or (curr_timer > 0.505 and (now_ts - last_heal_ts) >= 300.0):
                sys._rb_last_timer_heal_ts = now_ts
                native_api.set_timer_resolution(0.5)
                timer_irq_lock.lock_persistent_high_precision_timer()
                healed_report["timer_healed"] = True
                healed_report["details"].append(f"Timer resolution adjusted (current: {curr_timer:.3f}ms). Re-locked to 0.500ms.")
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="SELF_HEAL",
                        event_type="TIMER_RESOLUTION_RE_LOCKED",
                        message=f"Timer resolution ensured at 0.500ms (current: {curr_timer:.3f}ms).",
                        level="INFO" if curr_timer <= 0.505 else "WARNING",
                        data={"previous_resolution_ms": curr_timer, "target_resolution_ms": 0.5},
                    )
                except Exception:
                    pass
        except Exception as e:
            healed_report["details"].append(f"Timer heal error: {e}")

    # 4. Arbiter drift check & stale PID cleanup
    try:
        from core import affinity_arbiter
        affinity_arbiter.clear_stale_pids()
        corrections = affinity_arbiter.check_and_correct_affinity_drift()
        healed_report["arbiter_corrections"] = corrections
    except Exception:
        pass

    return healed_report
