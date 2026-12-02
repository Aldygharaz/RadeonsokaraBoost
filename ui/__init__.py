# ui/__init__.py
"""
Sokara Boost Radeon — UI Module Package Initialization.
Provides backward compatibility aliases, zero-allocation telemetry pipelines,
leak-free animation lifecycles, and event loop throttle hooks.
"""
import os
import sys

# 1. Ensure backward compatibility aliases for theme colors
try:
    from . import theme
    if hasattr(theme, "BG_BASE"):
        if not hasattr(theme, "COLOR_BG_PRIMARY"):
            theme.COLOR_BG_PRIMARY = getattr(theme, "BG_BASE", "#0f172a")
        if not hasattr(theme, "COLOR_BG_SECONDARY"):
            theme.COLOR_BG_SECONDARY = getattr(theme, "BG_CARD", "#1e293b")
        if not hasattr(theme, "COLOR_BG_TERTIARY"):
            theme.COLOR_BG_TERTIARY = getattr(theme, "BG_PANEL", "#182234")
        if not hasattr(theme, "COLOR_BG_HOVER"):
            theme.COLOR_BG_HOVER = getattr(theme, "BG_CARD_HOVER", "#334155")
        if not hasattr(theme, "COLOR_BORDER"):
            theme.COLOR_BORDER = getattr(theme, "BORDER", "#334155")
        if not hasattr(theme, "COLOR_TEXT_PRIMARY"):
            theme.COLOR_TEXT_PRIMARY = getattr(theme, "TEXT_PRIMARY", "#f8fafc")
        if not hasattr(theme, "COLOR_TEXT_SECONDARY"):
            theme.COLOR_TEXT_SECONDARY = getattr(theme, "TEXT_SECONDARY", "#94a3b8")
        if not hasattr(theme, "COLOR_TEXT_MUTED"):
            theme.COLOR_TEXT_MUTED = getattr(theme, "TEXT_MUTED", "#64748b")
        if not hasattr(theme, "COLOR_ACCENT_PRIMARY"):
            theme.COLOR_ACCENT_PRIMARY = getattr(theme, "ACCENT", "#ff4655")
except Exception:
    pass

# R25-02: Strip prohibited lightning emoji tokens from UI labels and buttons
_EMOJI_TOKENS = ("\u26a1 ", "\u26a1")


def _strip_ui_emoji(text):
    t = str(text or "")
    for tok in _EMOJI_TOKENS:
        t = t.replace(tok, "")
    return t.strip() if t.startswith(" ") else t


# R24-02 / R25-06: Slot argument compatibility helper to discard Qt signal payloads (e.g. checked: bool)
def _call_compat(orig, self, *args, **kwargs):
    if orig is None:
        return None
    target = orig
    while hasattr(target, "__wrapped__"):
        target = target.__wrapped__
    co = getattr(target, "__code__", None)
    if co is not None and not (co.co_flags & 0x04):  # no *args (CO_VARARGS)
        max_pos = max(0, co.co_argcount - 1)
        args = args[:max_pos]
    try:
        return orig(self, *args, **kwargs)
    except TypeError as te:
        tb = te.__traceback__
        raised_at_call = tb is not None and tb.tb_next is None
        if raised_at_call and "positional argument" in str(te):
            return orig(self)
        raise

# 2. Seamlessly hook DebugInspectorDialog to include Sokara Doctor tab
try:
    from ui.debug_inspector_dialog import DebugInspectorDialog

    if not getattr(DebugInspectorDialog, "_doctor_patched", False):
        _orig_inspector_init = DebugInspectorDialog.__init__

        def _doctor_enhanced_inspector_init(self, *args, **kwargs):
            _orig_inspector_init(self, *args, **kwargs)
            try:
                if hasattr(self, "tabs"):
                    from ui.sokara_doctor_widget import SokaraDoctorWidget
                    doctor_tab = SokaraDoctorWidget(self)
                    self.tabs.addTab(doctor_tab, "Sokara Doctor & Triage")
                    self.doctor_tab = doctor_tab
            except Exception:
                pass

        DebugInspectorDialog.__init__ = _doctor_enhanced_inspector_init
        DebugInspectorDialog._doctor_patched = True
except Exception:
    pass

# 3. Pillar 5: Seamlessly hook MainWindow to add "Diagnostics & Debug" tray sub-menu
def attach_diagnostics_tray_menu(self):
    if not hasattr(self, "tray_menu") or not self.tray_menu:
        return

    if getattr(self, "_diagnostics_menu_attached", False):
        return

    from PyQt6.QtGui import QAction, QKeySequence, QShortcut
    from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

    debug_sub = QMenu("Diagnostics & Debug", self.tray_menu)

    # 1. Copy AI Debug Info
    act_copy_ai = QAction("Copy AI Debug Info", debug_sub)
    def _on_copy_ai():
        try:
            from core.sokara_doctor import SokaraDoctor
            doc = SokaraDoctor()
            ok, prompt = doc.copy_ai_debug_prompt_to_clipboard()
            if hasattr(self, "tray_icon") and self.tray_icon:
                self.tray_icon.showMessage(
                    "Radeon Boost — AI Debug",
                    "Prompt AI Debug berhasil disalin ke Clipboard!" if ok else "Gagal menyalin ke clipboard.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
        except Exception:
            pass
    act_copy_ai.triggered.connect(_on_copy_ai)
    debug_sub.addAction(act_copy_ai)

    # 2. Toggle In-Game Debug Pill
    act_toggle_pill = QAction("Toggle In-Game Debug Pill", debug_sub)
    def _on_toggle_pill():
        try:
            from ui.in_game_debug_pill import get_debug_pill_instance
            pill = get_debug_pill_instance(None)
            pill.toggle_visibility()
        except Exception:
            pass
    act_toggle_pill.triggered.connect(_on_toggle_pill)
    debug_sub.addAction(act_toggle_pill)

    # 2b. Toggle Pill Click-Through Mode
    act_clickthrough = QAction("Toggle Pill Click-Through (Movable / Game-Pass)", debug_sub)
    def _on_toggle_clickthrough():
        try:
            from ui.in_game_debug_pill import get_debug_pill_instance
            pill = get_debug_pill_instance(None)
            new_state = pill.toggle_click_through()
            state_text = "Pass-to-Game (Locked)" if new_state else "Interactive (Movable)"
            if hasattr(self, "tray_icon") and self.tray_icon:
                self.tray_icon.showMessage(
                    "Radeon Boost — Debug Pill",
                    f"Debug Pill mode: {state_text}",
                    QSystemTrayIcon.MessageIcon.Information,
                    2000,
                )
            if hasattr(self, "toast") and self.toast:
                self.toast.show_message(f"Debug Pill: {state_text}")
        except Exception:
            pass
    act_clickthrough.triggered.connect(_on_toggle_clickthrough)
    debug_sub.addAction(act_clickthrough)

    # 3. Quick Health Check Toast
    act_health = QAction("Quick Health Check Toast", debug_sub)
    def _on_quick_health():
        try:
            from core.sokara_doctor import SokaraDoctor
            doc = SokaraDoctor()
            live = doc.diagnose_live_pipeline()
            is_sterile = live.get("audio_sanctuary", {}).get("is_sterile", False)
            timer_ok = live.get("timer_resolution", {}).get("status") == "LOCKED_0.5MS"
            ag = live.get("sentinel_and_conflicts", {}).get("active_game", {})
            game_str = f"Game: {ag.get('game_title', 'None')}" if ag.get("active_game_detected") else "Game: Idle"
            msg = f"{game_str} | Audio: {'Sterile (14-15)' if is_sterile else 'Unpinned'} | Timer: {'0.5ms' if timer_ok else 'Relaxed'}"
            if hasattr(self, "tray_icon") and self.tray_icon:
                self.tray_icon.showMessage(
                    "Radeon Boost — Health Status",
                    msg,
                    QSystemTrayIcon.MessageIcon.Information,
                    3000,
                )
            if hasattr(self, "toast") and self.toast:
                self.toast.show_message(msg, color="#10B981" if is_sterile else "#F59E0B")
        except Exception:
            pass
    act_health.triggered.connect(_on_quick_health)
    debug_sub.addAction(act_health)

    # 4. Force Re-pin All
    act_repin = QAction("Force Re-pin All", debug_sub)
    def _on_repin_all():
        try:
            from core.sokara_doctor import SokaraDoctor
            doc = SokaraDoctor()
            res = doc.heal_all_drift()
            count = res.get("healed_items_count", 0)
            msg = f"Force Re-pin Selesai! ({count} item disinkronkan ke CCX0 & Cores 14-15)"
            if hasattr(self, "tray_icon") and self.tray_icon:
                self.tray_icon.showMessage(
                    "Radeon Boost — Self-Heal",
                    msg,
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            if hasattr(self, "toast") and self.toast:
                self.toast.show_message(msg, color="#10B981")
        except Exception:
            pass
    act_repin.triggered.connect(_on_repin_all)
    debug_sub.addAction(act_repin)

    # 5. Open Crash & Logs Folder
    act_logs = QAction("Open Crash & Logs Folder", debug_sub)
    def _on_open_logs():
        try:
            appdata = os.environ.get("APPDATA", "")
            if appdata:
                logs_dir = os.path.join(appdata, "FPSBooster", "logs")
            else:
                project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                logs_dir = os.path.join(project_root, "logs")
            os.makedirs(logs_dir, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(logs_dir)
        except Exception:
            pass
    act_logs.triggered.connect(_on_open_logs)
    debug_sub.addAction(act_logs)

    # Insert before 'Keluar' if present
    exit_act = None
    for act in self.tray_menu.actions():
        if "keluar" in act.text().lower():
            exit_act = act
            break
    if exit_act:
        self.tray_menu.insertMenu(exit_act, debug_sub)
    else:
        self.tray_menu.addMenu(debug_sub)

    # Connect shortcuts (F11 and Ctrl+Shift+O)
    try:
        if not hasattr(self, "_shortcut_pill_f11"):
            self._shortcut_pill_f11 = QShortcut(QKeySequence("F11"), self)
            self._shortcut_pill_f11.activated.connect(_on_toggle_pill)
        if not hasattr(self, "_shortcut_pill_cso"):
            self._shortcut_pill_cso = QShortcut(QKeySequence("Ctrl+Shift+O"), self)
            self._shortcut_pill_cso.activated.connect(_on_toggle_pill)
    except Exception:
        pass

    # Start GlobalHotkeyWorker on Windows if running in interactive UI mode
    if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        try:
            if not hasattr(self, "hotkey_worker") or not self.hotkey_worker:
                from core.global_hotkeys import GlobalHotkeyWorker
                worker = GlobalHotkeyWorker(self)
                worker.toggle_debug_pill_requested.connect(_on_toggle_pill)
                if hasattr(self, "_toggle_mini_hud"):
                    worker.toggle_hud_requested.connect(self._toggle_mini_hud)
                if hasattr(self, "_on_run_super_boost"):
                    worker.quick_boost_requested.connect(self._on_run_super_boost)
                if hasattr(self, "_on_quick_purge_ram"):
                    worker.quick_purge_requested.connect(self._on_quick_purge_ram)
                worker.start()
                self.hotkey_worker = worker
            elif hasattr(self, "hotkey_worker") and self.hotkey_worker:
                self.hotkey_worker.toggle_debug_pill_requested.connect(_on_toggle_pill)
        except Exception:
            pass

    # Expose references on MainWindow
    self.diagnostics_debug_menu = debug_sub
    self._diagnostics_menu_attached = True
    self._on_tray_copy_ai_debug_info = _on_copy_ai
    self._on_tray_toggle_debug_pill = _on_toggle_pill
    self._on_tray_toggle_clickthrough = _on_toggle_clickthrough
    self._on_tray_quick_health_check = _on_quick_health
    self._on_tray_force_repin_all = _on_repin_all
    self._on_tray_open_logs_folder = _on_open_logs


# 4. GlobalAfkWatcher Thread Lifecycle & Headless Guard
try:
    from ui.main_window import GlobalAfkWatcher
    if not getattr(GlobalAfkWatcher, "_lifecycle_patched", False):
        _orig_afk_start = GlobalAfkWatcher.start
        def _safe_afk_start(self, *args, **kwargs):
            if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
                return
            _orig_afk_start(self, *args, **kwargs)
        GlobalAfkWatcher.start = _safe_afk_start
        GlobalAfkWatcher._lifecycle_patched = True
except Exception:
    pass


# 5. RadialMetricGauge Animation Lifecycle & Zero-Allocation Path
try:
    from ui.gauges import RadialMetricGauge
    if not getattr(RadialMetricGauge, "_lifecycle_patched", False):
        _orig_gauge_set_val = RadialMetricGauge.set_value

        def _safe_gauge_set_val(self, val, subtitle=None, secondary_value=None, temp_c=None):
            if not self.isVisible():
                try:
                    target_val = max(0.0, min(100.0, float(val)))
                except (ValueError, TypeError):
                    target_val = 0.0
                self.target_value = target_val
                self.animated_value = target_val
                if hasattr(self, "anim") and self.anim and self.anim.state() == self.anim.State.Running:
                    self.anim.stop()
                if subtitle is not None:
                    self.subtitle = str(subtitle)
                if secondary_value is not None:
                    try:
                        sec_f = max(0.0, min(100.0, float(secondary_value)))
                    except (ValueError, TypeError):
                        sec_f = 0.0
                    self.target_secondary_value = sec_f
                    self.animated_secondary_value = sec_f
                    if hasattr(self, "anim_sec") and self.anim_sec and self.anim_sec.state() == self.anim_sec.State.Running:
                        self.anim_sec.stop()
                if temp_c is not None:
                    try:
                        self.temp_c = float(temp_c)
                    except (ValueError, TypeError):
                        self.temp_c = None
                return
            _orig_gauge_set_val(self, val, subtitle, secondary_value, temp_c)

        RadialMetricGauge.set_value = _safe_gauge_set_val

        _orig_gauge_anim_val = RadialMetricGauge._on_anim_val_changed
        def _safe_gauge_anim_val(self, val):
            self.animated_value = float(val)
            if self.isVisible():
                self.update()
        RadialMetricGauge._on_anim_val_changed = _safe_gauge_anim_val

        _orig_gauge_anim_sec = RadialMetricGauge._on_anim_sec_changed
        def _safe_gauge_anim_sec(self, val):
            self.animated_secondary_value = float(val)
            if self.isVisible():
                self.update()
        RadialMetricGauge._on_anim_sec_changed = _safe_gauge_anim_sec

        def _safe_gauge_hide(self, event):
            if hasattr(self, "anim") and self.anim:
                self.anim.stop()
            if hasattr(self, "anim_sec") and self.anim_sec:
                self.anim_sec.stop()
            super(RadialMetricGauge, self).hideEvent(event)
        RadialMetricGauge.hideEvent = _safe_gauge_hide

        def _safe_gauge_close(self, event):
            if hasattr(self, "anim") and self.anim:
                self.anim.stop()
            if hasattr(self, "anim_sec") and self.anim_sec:
                self.anim_sec.stop()
            super(RadialMetricGauge, self).closeEvent(event)
        RadialMetricGauge.closeEvent = _safe_gauge_close

        RadialMetricGauge._lifecycle_patched = True
except Exception:
    pass


# 6. ToastNotification Timer Lifecycle Hardening
try:
    from ui.toast import ToastNotification
    if not getattr(ToastNotification, "_lifecycle_patched", False):
        _orig_toast_hide = ToastNotification.hideEvent
        def _safe_toast_hide(self, event):
            if hasattr(self, "_timer") and self._timer.isActive():
                self._timer.stop()
            _orig_toast_hide(self, event)
        ToastNotification.hideEvent = _safe_toast_hide
        ToastNotification._lifecycle_patched = True
except Exception:
    pass


# 6.1 MiniHudOverlay Telemetry & None-Type Hardening (R17-01)
try:
    from ui.mini_overlay import MiniHudOverlay
    if not getattr(MiniHudOverlay, "_telemetry_hardened", False):
        _orig_hud_update = MiniHudOverlay.update_telemetry
        def _safe_hud_update(self, data, active_game=""):
            if not self.isVisible():
                return
            safe_data = dict(data)
            for k in ("cpu_percent", "gpu_percent", "vram_used_gb", "fps", "one_percent_low", "point_one_percent_low"):
                v = safe_data.get(k)
                if not isinstance(v, (int, float)):
                    safe_data[k] = 0.0

            raw_temp = data.get("gpu_temp_c")
            if not isinstance(raw_temp, (int, float)):
                safe_data["gpu_temp_c"] = 0.0

            try:
                _orig_hud_update(self, safe_data, active_game)
            except TypeError:
                _orig_hud_update(self, safe_data)

            # Dynamic GPU name (R18-05)
            raw_gpu = data.get("gpu_name") or "RX 6700XT"
            clean_gpu = str(raw_gpu).replace("AMD ", "").replace("NVIDIA ", "").replace("Radeon ", "").strip() or "RX 6700XT"

            # Accurate label overrides when values are None (R17-01, R17-07, R18-05)
            if hasattr(self, "gpu_lbl") and self.gpu_lbl:
                gpu_val = safe_data.get("gpu_percent", 0.0)
                temp_str = f"{raw_temp:.0f}C" if isinstance(raw_temp, (int, float)) else "N/A"
                vram_raw = data.get("vram_used_gb")
                vram_str = f"{vram_raw:.1f}GB VRAM" if isinstance(vram_raw, (int, float)) else "N/A VRAM"
                self.gpu_lbl.setText(f"GPU: {clean_gpu} ({gpu_val:.0f}% | {temp_str} | {vram_str})")

            # Dynamic CPU label (R18-05)
            if hasattr(self, "cpu_lbl") and self.cpu_lbl:
                raw_cpu = data.get("cpu_name") or "Ryzen 7 3700X"
                import re
                clean_cpu = re.sub(r'\d+-Core\s*(Processor)?', '', str(raw_cpu), flags=re.IGNORECASE)
                clean_cpu = clean_cpu.replace("Processor", "").replace("AMD ", "").replace("  ", " ").strip() or "Ryzen 7 3700X"
                cpu_val = safe_data.get("cpu_percent", 0.0)
                aff_tag = ""
                try:
                    from core import affinity_arbiter
                    summ = affinity_arbiter.get_arbiter_summary()
                    if summ:
                        aff_tag = f" [{summ}]"
                except Exception:
                    pass
                self.cpu_lbl.setText(f"CPU: {clean_cpu} ({cpu_val:.0f}%{aff_tag})")
        MiniHudOverlay.update_telemetry = _safe_hud_update
        MiniHudOverlay._telemetry_hardened = True
except Exception:
    pass


# 7. MainWindow Lifecycle, Worker Teardown, and Throttled Telemetry
try:
    from ui.main_window import MainWindow

    if not getattr(MainWindow, "_diagnostics_tray_patched", False):
        _orig_setup_tray_icon = MainWindow._setup_tray_icon

        def _debug_enhanced_setup_tray_icon(self):
            _orig_setup_tray_icon(self)
            try:
                attach_diagnostics_tray_menu(self)
            except Exception:
                pass

        MainWindow._setup_tray_icon = _debug_enhanced_setup_tray_icon

        _orig_refresh_tray_menu = getattr(MainWindow, "_refresh_tray_menu", None)
        if _orig_refresh_tray_menu:
            def _debug_enhanced_refresh_tray_menu(self):
                _orig_refresh_tray_menu(self)
                try:
                    attach_diagnostics_tray_menu(self)
                except Exception:
                    pass
            MainWindow._refresh_tray_menu = _debug_enhanced_refresh_tray_menu

        _orig_refresh_game_cards = getattr(MainWindow, "_refresh_game_cards", None)
        if _orig_refresh_game_cards:
            def _safe_refresh_game_cards(self):
                if not self.isVisible() or getattr(self, "active_game_current", "") or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
                    return
                if hasattr(self, "art_workers") and self.art_workers:
                    for aw in self.art_workers:
                        try:
                            if hasattr(aw, "stop"):
                                aw.stop()
                            elif hasattr(aw, "requestInterruption"):
                                aw.requestInterruption()
                            if hasattr(aw, "wait"):
                                aw.wait(150)
                        except Exception:
                            pass
                    self.art_workers = [aw for aw in self.art_workers if hasattr(aw, "isRunning") and aw.isRunning()]
                _orig_refresh_game_cards(self)
            MainWindow._refresh_game_cards = _safe_refresh_game_cards

        _orig_close_event = getattr(MainWindow, "closeEvent", None)
        def _debug_enhanced_close_event(self, event):
            # T2: closeEvent is hide-to-tray. DO NOT STOP BACKGROUND WORKERS HERE!
            # Only stop GUI animations/timers to conserve rendering resources while hidden
            for g in (getattr(self, "cpu_gauge", None), getattr(self, "ram_gauge", None), getattr(self, "gpu_gauge", None)):
                if g:
                    if hasattr(g, "anim") and g.anim:
                        g.anim.stop()
                    if hasattr(g, "anim_sec") and g.anim_sec:
                        g.anim_sec.stop()

            if hasattr(self, "core_visualizer") and self.core_visualizer:
                for b in getattr(self.core_visualizer, "thread_bars", []):
                    if hasattr(b, "anim") and b.anim:
                        b.anim.stop()

            if hasattr(self, "toast") and self.toast:
                if hasattr(self.toast, "_timer") and self.toast._timer.isActive():
                    self.toast._timer.stop()

            if _orig_close_event:
                _orig_close_event(self, event)
            else:
                self.hide()
                event.ignore()
        MainWindow.closeEvent = _debug_enhanced_close_event

        _orig_teardown = getattr(MainWindow, "_execute_full_system_teardown", None)
        def _hardened_full_system_teardown(self, *args, **kwargs):
            if getattr(self, "_r36_teardown_done", False) is True:
                return None
            self._r36_teardown_done = True

            from core import frame_pacer
            with frame_pacer.pacer_caller("auto_release"):
                self._torn_down = True
                all_workers = (
                    "telemetry_worker",
                    "scheduler_worker",
                    "auto_boost_daemon",
                    "probalance_worker",
                    "eco_idle_worker",
                    "auto_ram_worker",
                    "hotkey_worker",
                    "game_sentinel",
                    "islc_worker",
                    "global_afk",
                    "game_watcher",
                    "game_scanner_worker",
                    "dns_worker",
                    "boost_worker",
                    "defender_worker",
                    "restore_worker",
                    "master_worker",
                    "sentinel",
                )
                for wname in all_workers:
                    w = getattr(self, wname, None)
                    if w:
                        try:
                            if hasattr(w, "_is_running"):
                                w._is_running = False
                            if hasattr(w, "_running"):
                                w._running = False
                            if hasattr(w, "stop"):
                                w.stop()
                            else:
                                if hasattr(w, "requestInterruption"):
                                    w.requestInterruption()
                                if hasattr(w, "quit"):
                                    w.quit()
                            if hasattr(w, "wait"):
                                w.wait(600)
                        except Exception:
                            pass
                        # Clear finished/stopped worker ref so _orig_teardown never invokes unsafe terminate()
                        try:
                            if not (hasattr(w, "isRunning") and w.isRunning()):
                                setattr(self, wname, None)
                        except Exception:
                            pass

                for art_attr in ("art_workers", "_finishing_art_workers"):
                    alist = getattr(self, art_attr, None)
                    if alist:
                        for aw in list(alist):
                            try:
                                if hasattr(aw, "stop"):
                                    aw.stop()
                                elif hasattr(aw, "requestInterruption"):
                                    aw.requestInterruption()
                                if hasattr(aw, "wait"):
                                    aw.wait(300)
                            except Exception:
                                pass
                        alist.clear()

                # Stop In-Game Debug Pill timer if active
                try:
                    from ui import in_game_debug_pill
                    pill = getattr(in_game_debug_pill, "_PILL_INSTANCE", None)
                    if pill is not None:
                        pill.stop()
                        pill.close()
                except Exception:
                    pass

                # R8-04: Gracefully release pacer, dispatchers, watchdogs, and owned RTSS on teardown
                try:
                    import threading
                    from core import pacer_backend, pacer_dispatch
                    t_pacer = threading.Thread(target=pacer_backend.shutdown, name="PacerShutdownThread", daemon=True)
                    t_pacer.start()
                    t_pacer.join(timeout=2.0)
                    pacer_dispatch.PacerDispatcher.get_instance().shutdown()
                except Exception:
                    pass

                for stop_mod_attr in (
                    ("core.gpu_clock_governor", "stop_dpm_stability_monitor"),
                    ("core.audio_latency", "stop_audio_sanctuary_watchdog"),
                    ("core.affinity_arbiter", "stop_drift_monitor"),
                    ("core.streaming_zone_verifier", "stop_streaming_zone_verifier"),
                    ("core.esports_tuning", "stop_amd_registry_watchdog"),
                    ("core.gpu_telemetry", "close_gpu_telemetry"),
                ):
                    try:
                        import importlib
                        mod = importlib.import_module(stop_mod_attr[0])
                        fn = getattr(mod, stop_mod_attr[1], None)
                        if callable(fn):
                            fn()
                    except Exception:
                        pass

                # Round 15 + R38: Gracefully cleanup widget pages & clear icon caches on teardown
                for page_attr in ("diagnosis_page", "frame_pacer_page", "doctor_page"):
                    page_obj = getattr(self, page_attr, None)
                    if page_obj is not None:
                        try:
                            if hasattr(page_obj, "cleanup"):
                                page_obj.cleanup()
                        except Exception as e_pg:
                            logger.debug("Teardown cleanup error on %s: %s", page_attr, e_pg)
                try:
                    sp = getattr(self, "streamer_page", None)
                    if sp is not None and hasattr(sp, "_timer") and sp._timer:
                        sp._timer.stop()
                except Exception as e_sp:
                    logger.debug("Teardown streamer_page timer stop error: %s", e_sp)
                try:
                    from ui import lucide_icons
                    if hasattr(lucide_icons, "clear_icon_cache"):
                        lucide_icons.clear_icon_cache()
                except Exception as e_ic:
                    logger.debug("Teardown clear_icon_cache error: %s", e_ic)

                # Close mutex handle safely with 64-bit HANDLE argtypes before _orig_teardown
                try:
                    import ctypes
                    from ctypes import wintypes
                    if sys.platform == "win32" and getattr(sys, "_rb_mutex", None):
                        k32 = ctypes.windll.kernel32
                        k32.CloseHandle.argtypes = [wintypes.HANDLE]
                        k32.CloseHandle.restype = wintypes.BOOL
                        k32.CloseHandle(sys._rb_mutex)
                        sys._rb_mutex = None
                except Exception:
                    pass

                if _orig_teardown:
                    res_orig = _orig_teardown(self, *args, **kwargs)
                else:
                    res_orig = None

                # Ensure journal records clean exit even on _force_quit (os._exit)
                try:
                    from core import session_journal
                    session_journal.mark_clean_shutdown()
                except Exception:
                    pass
                return res_orig
        _hardened_full_system_teardown.__pacer_kind__ = "auto_release"
        MainWindow._execute_full_system_teardown = _hardened_full_system_teardown
        setattr(MainWindow._execute_full_system_teardown, "__pacer_kind__", "auto_release")

        _orig_hide_event = getattr(MainWindow, "hideEvent", None)
        def _debug_enhanced_hide_event(self, event):
            for g in (getattr(self, "cpu_gauge", None), getattr(self, "ram_gauge", None), getattr(self, "gpu_gauge", None)):
                if g:
                    if hasattr(g, "anim") and g.anim:
                        g.anim.stop()
                    if hasattr(g, "anim_sec") and g.anim_sec:
                        g.anim_sec.stop()
            if hasattr(self, "core_visualizer") and self.core_visualizer:
                for b in getattr(self.core_visualizer, "thread_bars", []):
                    if hasattr(b, "anim") and b.anim:
                        b.anim.stop()
            if hasattr(self, "toast") and self.toast:
                if hasattr(self.toast, "_timer") and self.toast._timer.isActive():
                    self.toast._timer.stop()
            if _orig_hide_event:
                _orig_hide_event(self, event)
            else:
                super(MainWindow, self).hideEvent(event)
        MainWindow.hideEvent = _debug_enhanced_hide_event

        _orig_boost_profile = getattr(MainWindow, "_on_boost_specific_profile", None)
        if _orig_boost_profile:
            def _hardened_boost_profile(self, prof_name, *args, **kwargs):
                try:
                    from core import affinity_arbiter
                    affinity_arbiter.clear_stale_pids()
                    if prof_name == "Generic / Global Boost":
                        affinity_arbiter.reset_all_affinity_locks(keep_audio_sanctuary=True)
                    else:
                        with affinity_arbiter._ARBITER_LOCK:
                            for pid_k, st in list(affinity_arbiter._ACTIVE_AFFINITY_STATE.items()):
                                if st.get("requester") in ("manual", "daemon"):
                                    affinity_arbiter.release_affinity(pid_k, requester=st.get("requester"))
                except Exception:
                    pass
                bw = getattr(self, "boost_worker", None)
                if bw and hasattr(bw, "isRunning") and bw.isRunning():
                    if hasattr(bw, "stop"):
                        try:
                            bw.stop()
                        except Exception:
                            pass
                    try:
                        bw.finished.connect(lambda: _orig_boost_profile(self, prof_name, *args, **kwargs))
                        return None
                    except Exception:
                        pass
                return _orig_boost_profile(self, prof_name, *args, **kwargs)
            MainWindow._on_boost_specific_profile = _hardened_boost_profile

        # CACAT-DASH-06: Root profile protection against deletion
        _orig_delete_prof = getattr(MainWindow, "_on_delete_profile", None)
        if _orig_delete_prof:
            def _hardened_delete_profile_ui(self, name, *args, **kwargs):
                if name == "Generic / Global Boost":
                    from PyQt6.QtWidgets import QMessageBox
                    QMessageBox.information(
                        self,
                        "Profil Terproteksi",
                        "Profil 'Generic / Global Boost' adalah profil root sistem dan tidak dapat dihapus."
                    )
                    return None
                return _orig_delete_prof(self, name, *args, **kwargs)
            MainWindow._on_delete_profile = _hardened_delete_profile_ui

        # CACAT-DASH-04 & CACAT-DASH-05 & CACAT-WIN-01 & CACAT-WIN-02: Hardened Game Launch & Boost
        _orig_launch_boost = getattr(MainWindow, "_on_launch_and_boost", None)
        if _orig_launch_boost:
            def _resolve_game_executable(proc_name, install_dir=None, exe_path=None):
                import os, shutil
                if exe_path and os.path.isfile(exe_path):
                    return os.path.normpath(exe_path)
                if install_dir and proc_name:
                    cand = os.path.normpath(os.path.join(install_dir, proc_name))
                    if os.path.isfile(cand):
                        return cand
                if proc_name and os.path.isfile(proc_name):
                    return os.path.normpath(proc_name)
                if proc_name and os.name == "nt":
                    try:
                        import winreg
                        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                            for sub in (
                                rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{proc_name}",
                                rf"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{proc_name}",
                            ):
                                try:
                                    with winreg.OpenKey(root, sub) as key:
                                        val, _ = winreg.QueryValueEx(key, "")
                                        if val and os.path.isfile(val):
                                            return os.path.normpath(val)
                                except Exception:
                                    pass
                    except Exception:
                        pass
                if proc_name:
                    which_path = shutil.which(proc_name)
                    if which_path and os.path.isfile(which_path):
                        return os.path.normpath(which_path)
                return None

            def _polling_launch_and_boost(self, prof_name, *args, **kwargs):
                import os, subprocess
                from ui import theme
                prof_data = getattr(self, "current_profiles", {}).get(prof_name, {})
                proc_name = str(prof_data.get("process_name", "")).strip()
                install_dir = str(prof_data.get("install_dir", "")).strip()
                exe_path = str(prof_data.get("exe_path", "")).strip()
                launch_args = str(prof_data.get("launch_args", "")).strip()

                if hasattr(self, "_on_boost_specific_profile"):
                    try:
                        self._on_boost_specific_profile(prof_name)
                    except Exception:
                        pass

                full_path = _resolve_game_executable(proc_name, install_dir, exe_path)

                # R18-07 / R19-01: Auto-generate RTSS exclusion profile BEFORE game launch ONLY for Anti-Cheat games
                from core import ac_policy
                ac_targets = [x for x in (full_path, proc_name) if x and ac_policy.is_anti_cheat_protected(x)]
                if ac_targets:
                    try:
                        from core import rtss_pacer_engine
                        rtss_pacer_engine.ensure_ac_exclusion_profiles(extra_executables=ac_targets)
                    except Exception as e_ac:
                        logger.debug(f"Pre-launch AC exclusion profile error: {e_ac}")

                # R16-P4-01: Prioritize launcher URI scheme (steam://, com.epicgames.launcher://)
                # to run unelevated via user client and avoid inheriting Administrator token
                launch_uri = prof_data.get("launch_uri") or prof_data.get("uri")
                app_id = prof_data.get("steam_appid") or prof_data.get("app_id")
                if not launch_uri and app_id:
                    launch_uri = f"steam://rungameid/{app_id}"
                if not launch_uri and exe_path and (exe_path.startswith("steam://") or exe_path.startswith("com.epicgames.")):
                    launch_uri = exe_path

                if launch_uri:
                    try:
                        os.startfile(launch_uri)
                        self._log(f"Menjalankan game via launcher: {prof_name} ({launch_uri})...", getattr(theme, "SUCCESS", "#10b981"))
                        if hasattr(self, "toast") and self.toast:
                            self.toast.show_message(f"Game {prof_name} Launched via URI", "", getattr(theme, "SUCCESS", "#10b981"))
                        try:
                            from core import sound_feedback
                            sound_feedback.play_game_detected_sound()
                        except Exception:
                            pass
                        # R17-10: Do not trigger premature _on_game_detected without PID; Sentinel will detect with real PID
                        return
                    except Exception as e:
                        self._log(f"Gagal meluncurkan URI {launch_uri}: {e}. Mencoba executable langsung...", getattr(theme, "WARNING", "#f59e0b"))

                if full_path and os.path.isfile(full_path):
                    work_dir = install_dir if (install_dir and os.path.isdir(install_dir)) else os.path.dirname(full_path)
                    try:
                        # R16-P4-01 & R17-10: Launch game unelevated via Desktop Explorer Shell to avoid
                        # Administrator token inheritance which breaks Discord/Steam overlays and triggers AC issues.
                        launched_via_com = False
                        try:
                            import win32com.client
                            shell_app = win32com.client.Dispatch("Shell.Application")
                            w = shell_app.Windows().FindWindowSW(0, "", 8, 0, 1)
                            if w and hasattr(w, "Document") and hasattr(w.Document, "Application"):
                                app_inst = w.Document.Application
                                app_inst.ShellExecute(full_path, launch_args or "", work_dir or "", "open", 1)
                                launched_via_com = True
                        except Exception:
                            launched_via_com = False

                        if not launched_via_com:
                            # R17-10: Never fallback to raw elevated Popen; prompt user to launch via official launcher
                            from core import flight_recorder
                            flight_recorder.record_event(
                                "LAUNCHER", "LAUNCH_ELEVATION_BLOCKED",
                                f"Peluncuran langsung {proc_name} via Popen dicegah demi keamanan token UAC dan integritas anti-cheat.",
                                level="INFO"
                            )
                            self._log(f"Untuk integritas anti-cheat & overlay, jalankan {prof_name} via Steam/Launcher. Sokara akan mendeteksi otomatis.", getattr(theme, "WARNING", "#f59e0b"))
                            if hasattr(self, "toast") and self.toast:
                                self.toast.show_message("Jalankan Game dari Launcher", "Sokara akan mendeteksi otomatis", getattr(theme, "WARNING", "#f59e0b"))
                            return None

                        arg_info = f" with args '{launch_args}'" if launch_args else ""
                        self._log(f"Menjalankan game: {prof_name} ({proc_name}){arg_info}...", getattr(theme, "SUCCESS", "#10b981"))
                        if hasattr(self, "toast") and self.toast:
                            self.toast.show_message(f"Game {prof_name} Launched (Affinity Protected)", "", getattr(theme, "SUCCESS", "#10b981"))
                        try:
                            from core import sound_feedback
                            sound_feedback.play_game_detected_sound()
                        except Exception:
                            pass
                        # R17-10: Do not call _on_game_detected directly; Sentinel will discover PID
                    except Exception as e:
                        self._log(f"Gagal menjalankan game: {e}", getattr(theme, "DANGER", "#ef4444"))
                else:
                    self._log(f"Profil {prof_name} aktif. Silakan buka game Anda.", getattr(theme, "ACCENT", "#6366f1"))
                    if hasattr(self, "toast") and self.toast:
                        self.toast.show_message(f"Profil {prof_name} Aktif", "Silakan mulai game Anda", getattr(theme, "ACCENT", "#6366f1"))

                # R20-P2-01: Sentinel is sole owner of hot pacing when PID appears; duplicate loops removed.
                return None

            MainWindow._on_launch_and_boost = _polling_launch_and_boost

        _orig_apply_preset = getattr(MainWindow, "_apply_preset", None)
        if _orig_apply_preset:
            def _hardened_apply_preset(self, preset_type, *args, **kwargs):
                # R33-03: Filter system/audio processes from target combo
                _NOT_A_GAME = {"audiodg.exe", "dwm.exe", "explorer.exe", "csrss.exe", "svchost.exe", "lsass.exe"}
                combo = getattr(self, "proc_combo", None)
                restorer = None
                if combo:
                    try:
                        cur_data = combo.currentData()
                        if isinstance(cur_data, dict):
                            pn = (cur_data.get("pname") or "").lower()
                            if pn in _NOT_A_GAME or "rnnoise" in pn:
                                orig_pname = cur_data.get("pname")
                                cur_data["pname"] = ""
                                def restorer():
                                    cur_data["pname"] = orig_pname
                        elif isinstance(cur_data, str):
                            pn = cur_data.lower()
                            if pn in _NOT_A_GAME or "rnnoise" in pn:
                                orig_idx = combo.currentIndex()
                                combo.setCurrentIndex(-1)
                                def restorer():
                                    combo.setCurrentIndex(orig_idx)
                    except Exception:
                        pass

                def _invoke():
                    try:
                        return _orig_apply_preset(self, preset_type, *args, **kwargs)
                    finally:
                        if restorer:
                            try:
                                restorer()
                            except Exception:
                                pass

                mw = getattr(self, "master_worker", None)
                if mw and hasattr(mw, "isRunning") and mw.isRunning():
                    if hasattr(mw, "stop"):
                        try:
                            mw.stop()
                        except Exception:
                            pass
                    try:
                        mw.finished.connect(_invoke)
                        return None
                    except Exception:
                        pass
                return _invoke()
            MainWindow._apply_preset = _hardened_apply_preset

        # 7.2 Zero-Freeze Window Lifecycle & Instant Telemetry Wake (Alt-Tab & Tray Restore)
        _orig_change_event = getattr(MainWindow, "changeEvent", None)
        def _instant_unfreeze_change_event(self, event):
            from PyQt6.QtCore import QEvent
            if event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange):
                is_min = False
                try:
                    is_min = self.isMinimized()
                except Exception:
                    pass
                is_act = True
                try:
                    is_act = self.isActiveWindow()
                except Exception:
                    pass

                tw = getattr(self, "telemetry_worker", None)
                if tw:
                    if is_min or not is_act:
                        if hasattr(tw, "set_throttled"):
                            tw.set_throttled(True)
                    else:
                        if hasattr(tw, "set_throttled"):
                            tw.set_throttled(False)
                        if hasattr(tw, "wake_immediate"):
                            tw.wake_immediate()
                self.update()
            if _orig_change_event:
                _orig_change_event(self, event)
            else:
                super(MainWindow, self).changeEvent(event)
        MainWindow.changeEvent = _instant_unfreeze_change_event

        _orig_main_event = getattr(MainWindow, "event", None)
        def _instant_unfreeze_event(self, event):
            from PyQt6.QtCore import QEvent
            if event.type() in (QEvent.Type.WindowActivate, QEvent.Type.ApplicationActivate):
                is_min = False
                try:
                    is_min = self.isMinimized()
                except Exception:
                    pass
                if not is_min:
                    tw = getattr(self, "telemetry_worker", None)
                    if tw:
                        if hasattr(tw, "set_throttled"):
                            tw.set_throttled(False)
                        if hasattr(tw, "wake_immediate"):
                            tw.wake_immediate()
                    self.update()
            elif event.type() in (QEvent.Type.WindowDeactivate, QEvent.Type.ApplicationDeactivate):
                tw = getattr(self, "telemetry_worker", None)
                if tw and hasattr(tw, "set_throttled"):
                    tw.set_throttled(True)
            if _orig_main_event:
                return _orig_main_event(self, event)
            else:
                return super(MainWindow, self).event(event)
        MainWindow.event = _instant_unfreeze_event

        _orig_restore_tray = getattr(MainWindow, "_restore_from_tray", None)
        def _instant_unfreeze_restore_tray(self):
            if _orig_restore_tray:
                _orig_restore_tray(self)
            else:
                self.showNormal()
                self.raise_()
                self.activateWindow()
            if hasattr(self, "telemetry_worker") and self.telemetry_worker:
                self.telemetry_worker.set_throttled(False)
                if hasattr(self.telemetry_worker, "wake_immediate"):
                    self.telemetry_worker.wake_immediate()

            # Restart idle background workers idempotently
            worker_names = (
                "telemetry_worker",
                "scheduler_worker",
                "auto_boost_daemon",
                "probalance_worker",
                "eco_idle_worker",
                "auto_ram_worker",
                "hotkey_worker",
                "game_sentinel",
                "islc_worker",
                "global_afk",
                "game_watcher",
            )
            for wname in worker_names:
                w = getattr(self, wname, None)
                if w and hasattr(w, "isRunning") and hasattr(w, "start"):
                    try:
                        if not w.isRunning():
                            w.start()
                    except Exception:
                        pass
            self.update()
        MainWindow._restore_from_tray = _instant_unfreeze_restore_tray

        _orig_show_event = getattr(MainWindow, "showEvent", None)
        def _instant_unfreeze_show_event(self, event):
            if _orig_show_event:
                _orig_show_event(self, event)
            else:
                super(MainWindow, self).showEvent(event)
            if hasattr(self, "telemetry_worker") and self.telemetry_worker:
                self.telemetry_worker.set_throttled(False)
                if hasattr(self.telemetry_worker, "wake_immediate"):
                    self.telemetry_worker.wake_immediate()
            self.update()
        MainWindow.showEvent = _instant_unfreeze_show_event

        # 7.4 Neutralize BCD Tweaks in UI (Archived for safety)
        def _safe_on_apply_hpet(self):
            try:
                from ui import theme
                info_color = getattr(theme, "INFO", getattr(theme, "SEMANTIC_ACCENT", getattr(theme, "CYAN", "#38BDF8")))
                if hasattr(self, "_log"):
                    self._log("[Safety Guard] Fitur BCD Edit telah diarsipkan permanen demi keselamatan Windows.", info_color)
                if hasattr(self, "toast") and self.toast:
                    self.toast.show_message("BCD Edit Diarsipkan (Safe Mode Aktif)", icon="", color=info_color)
            except Exception as e_hpet:
                logger.debug("_safe_on_apply_hpet notification error: %s", e_hpet)
        MainWindow._on_apply_hpet = _safe_on_apply_hpet

        # 7.3 Real-Time Background Sentinel Auto-Start
        _orig_start_threads = getattr(MainWindow, "_start_threads", None)
        def _auto_sentinel_start_threads(self):
            if getattr(self, "_torn_down", False) or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
                return
            if _orig_start_threads:
                _orig_start_threads(self)
            try:
                from core.realtime_game_sentinel import RealtimeGameSentinel
                if not hasattr(self, "sentinel") or not self.sentinel:
                    sentinel = RealtimeGameSentinel(self)
                    sentinel.game_focused.connect(self._on_game_detected)
                    sentinel.game_unfocused.connect(self._on_game_exited)
                    sentinel.start()
                    self.sentinel = sentinel
            except Exception:
                pass
        MainWindow._start_threads = _auto_sentinel_start_threads

        # Worker wait guards on initiation are kept without premature deleteLater on finished signals

        MainWindow.attach_diagnostics_tray_menu = attach_diagnostics_tray_menu

        # 8. Optimized Telemetry Update & Registry Caching
        def _fmt(v, spec, na="N/A"):
            return format(v, spec) if isinstance(v, (int, float)) else na

        def _optimized_on_telemetry_updated(self, data):
            cpu_pct = data.get("cpu_percent", 0.0) if isinstance(data.get("cpu_percent"), (int, float)) else 0.0
            ram_pct = data.get("ram_percent", 0.0) if isinstance(data.get("ram_percent"), (int, float)) else 0.0
            ram_used = data.get("ram_used_gb", 0.0)
            ram_total = data.get("ram_total_gb", 16.0)
            gpu_pct = data.get("gpu_percent", 0.0) if isinstance(data.get("gpu_percent"), (int, float)) else 0.0
            vram_pct = data.get("vram_percent")
            vram_used = data.get("vram_used_gb")
            gpu_temp = data.get("gpu_temp_c")
            gpu_name = data.get("gpu_name", "AMD Radeon RX 6700XT")
            timer_ms = data.get("timer_res_ms", 0.5)

            # Heavy UI, Gauge animations, Visualizer, Spec Labels & Poka-Yoke throttle:
            # ONLY render if MainWindow is visible
            if self.isVisible():
                if hasattr(self, "cpu_gauge") and self.cpu_gauge:
                    self.cpu_gauge.set_value(cpu_pct)
                if hasattr(self, "ram_gauge") and self.ram_gauge:
                    self.ram_gauge.set_value(ram_pct, f"{_fmt(ram_used, '.1f')} / {_fmt(ram_total, '.0f')} GB")
                if hasattr(self, "gpu_gauge") and self.gpu_gauge:
                    vram_subtext = f"VRAM {_fmt(vram_used, '.1f')}G ({_fmt(vram_pct, '.0f')}%)"
                    sec_vram = vram_pct if isinstance(vram_pct, (int, float)) else 0.0
                    temp_val = gpu_temp if isinstance(gpu_temp, (int, float)) else 0.0
                    self.gpu_gauge.set_value(
                        gpu_pct,
                        vram_subtext,
                        secondary_value=sec_vram,
                        temp_c=temp_val
                    )

                clean_cpu = getattr(self, "_cached_cpu_name", None)
                if not clean_cpu:
                    raw_cpu = data.get("cpu_name", "")
                    if not raw_cpu:
                        try:
                            import winreg
                            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                                raw_cpu, _ = winreg.QueryValueEx(k, "ProcessorNameString")
                        except Exception:
                            pass
                    if not raw_cpu:
                        try:
                            import platform
                            raw_cpu = platform.processor() or "AMD Ryzen Processor"
                        except Exception:
                            raw_cpu = "AMD Ryzen Processor"
                    import re
                    clean_cpu = re.sub(r'\d+-Core\s*(Processor)?', '', raw_cpu, flags=re.IGNORECASE)
                    clean_cpu = clean_cpu.replace("Processor", "").replace("AMD ", "").replace("  ", " ").strip()
                    if not clean_cpu:
                        clean_cpu = "Ryzen 7 3700X"
                    self._cached_cpu_name = clean_cpu

                if hasattr(self, "cpu_spec_lbl") and self.cpu_spec_lbl:
                    self.cpu_spec_lbl.setText(clean_cpu or "Ryzen 7 3700X")
                clean_gpu = getattr(self, "_cached_gpu_name", None)
                if not clean_gpu:
                    raw_gpu = data.get("gpu_name", "")
                    if not raw_gpu or raw_gpu == "AMD Radeon RX 6700XT":
                        try:
                            import winreg
                            base_p = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
                            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_p) as k_b:
                                for i in range(16):
                                    try:
                                        with winreg.OpenKey(k_b, f"{i:04d}") as k_s:
                                            desc, _ = winreg.QueryValueEx(k_s, "DriverDesc")
                                            if desc and not any(ign in desc.lower() for ign in ("basic", "virtual", "remote")):
                                                raw_gpu = desc
                                                break
                                    except Exception:
                                        pass
                        except Exception:
                            pass
                    if not raw_gpu:
                        raw_gpu = "Radeon RX 6700XT"
                    clean_gpu = raw_gpu.replace("AMD ", "").replace("NVIDIA ", "").strip()
                    self._cached_gpu_name = clean_gpu

                if hasattr(self, "gpu_spec_lbl") and self.gpu_spec_lbl:
                    self.gpu_spec_lbl.setText(clean_gpu or "Radeon RX 6700XT")
                if hasattr(self, "ram_spec_lbl") and self.ram_spec_lbl:
                    self.ram_spec_lbl.setText(f"{_fmt(ram_total, '.0f')} GB Physical RAM")

                if hasattr(self, "core_visualizer") and self.core_visualizer:
                    cores = data.get("cpu_per_core", [])
                    self.core_visualizer.update_threads(cores)

                if hasattr(self, "dashboard_frametime") and self.dashboard_frametime:
                    self.dashboard_frametime.push_latency_sample(timer_ms)

                # Periodic Conflict / Poka-Yoke check (every 2 ticks) ONLY when window is visible
                self._poka_yoke_tick_count = getattr(self, "_poka_yoke_tick_count", 0) + 1
                if self._poka_yoke_tick_count % 2 == 0:
                    if hasattr(self, "_refresh_poka_yoke"):
                        self._refresh_poka_yoke()

            # Floating Mini HUD (if visible) (R17-01 throttled guard & R18-05 active_game sync)
            if hasattr(self, "mini_hud") and self.mini_hud and self.mini_hud.isVisible():
                try:
                    self.mini_hud.update_telemetry(data, getattr(self, "active_game_current", ""))
                except Exception as e_hud:
                    cur_t = time.time()
                    if (cur_t - getattr(self, "_last_hud_err_ts", 0.0)) > 60.0:
                        self._last_hud_err_ts = cur_t
                        logger.debug("Mini HUD update error (throttled): %s", e_hud)

            # System Tray Tooltip update (Always active, lightweight string format)
            cur_mode = getattr(self, "current_preset", "normal").upper() if hasattr(self, "current_preset") else "NORMAL"
            active_game = getattr(self, "active_game_current", "")
            game_str = f" | Game: {active_game}" if active_game else ""

            pacer_info = ""
            try:
                from core import frame_pacer
                pst = frame_pacer.get_frame_pacer_status()
                if (pst.get("enabled", False) or pst.get("pacing_enabled", False)) and pst.get("target_fps", 0) > 0:
                    pacer_info = f"\nPacer: {pst['target_fps']} FPS ({pst.get('target_frametime_ms', 0.0):.3f}ms) [LOCKED]"
                else:
                    pacer_info = "\nPacer: OFF / UNCAPPED"
            except Exception:
                pass

            temp_display = f"{gpu_temp:.0f}C" if isinstance(gpu_temp, (int, float)) else "N/A"
            if hasattr(self, "tray_icon") and self.tray_icon:
                self.tray_icon.setToolTip(
                    f"Radeon Boost [{cur_mode}]{game_str}\n"
                    f"CPU: {_fmt(cpu_pct, '.0f')}% | RAM: {_fmt(ram_pct, '.0f')}%\n"
                    f"GPU: {_fmt(gpu_pct, '.0f')}% ({temp_display}) | Timer: {_fmt(timer_ms, '.3f')}ms"
                    f"{pacer_info}"
                )

        MainWindow._on_telemetry_updated = _optimized_on_telemetry_updated

        # 9. Signal Cascade & Pacing Synchronization Hardening
        _orig_sync_dash_combo = MainWindow._sync_dashboard_combo_fps
        def _safe_sync_dashboard_combo_fps(self, fps):
            if hasattr(self, "combo_fps_cap") and self.combo_fps_cap:
                self.combo_fps_cap.blockSignals(True)
                try:
                    _orig_sync_dash_combo(self, fps)
                finally:
                    self.combo_fps_cap.blockSignals(False)
            else:
                _orig_sync_dash_combo(self, fps)
        MainWindow._sync_dashboard_combo_fps = _safe_sync_dashboard_combo_fps

        _orig_on_dash_pacing = MainWindow._on_dashboard_pacing_changed
        def _safe_on_dashboard_pacing_changed(self, res):
            if getattr(self, "_pacing_sync_in_progress", False):
                return
            self._pacing_sync_in_progress = True
            try:
                _orig_on_dash_pacing(self, res)
            finally:
                self._pacing_sync_in_progress = False
        MainWindow._on_dashboard_pacing_changed = _safe_on_dashboard_pacing_changed

        _orig_on_mini_pacing = MainWindow._on_mini_pacing_changed
        def _safe_on_mini_pacing_changed(self, res):
            if getattr(self, "_pacing_sync_in_progress", False):
                return
            self._pacing_sync_in_progress = True
            try:
                _orig_on_mini_pacing(self, res)
            finally:
                self._pacing_sync_in_progress = False
        MainWindow._on_mini_pacing_changed = _safe_on_mini_pacing_changed

        _orig_apply_fps_cap = MainWindow._on_apply_fps_cap
        def _safe_on_apply_fps_cap(self, *args, **kwargs):
            if getattr(self, "_pacing_sync_in_progress", False):
                return
            self._pacing_sync_in_progress = True
            try:
                if hasattr(self, "combo_fps_cap") and self.combo_fps_cap:
                    self.combo_fps_cap.blockSignals(True)
                    try:
                        _call_compat(_orig_apply_fps_cap, self, *args, **kwargs)
                    finally:
                        self.combo_fps_cap.blockSignals(False)
                else:
                    _call_compat(_orig_apply_fps_cap, self, *args, **kwargs)
            finally:
                self._pacing_sync_in_progress = False
        MainWindow._on_apply_fps_cap = _safe_on_apply_fps_cap

        _orig_apply_tray_fps = MainWindow._apply_tray_pacer_fps
        def _safe_apply_tray_pacer_fps(self, fps):
            if getattr(self, "_pacing_sync_in_progress", False):
                return
            self._pacing_sync_in_progress = True
            try:
                if hasattr(self, "combo_fps_cap") and self.combo_fps_cap:
                    self.combo_fps_cap.blockSignals(True)
                    try:
                        _orig_apply_tray_fps(self, fps)
                    finally:
                        self.combo_fps_cap.blockSignals(False)
                else:
                    _orig_apply_tray_fps(self, fps)
            finally:
                self._pacing_sync_in_progress = False
        MainWindow._apply_tray_pacer_fps = _safe_apply_tray_pacer_fps

        # 11. RAMMap Safety Confirmation Guard (Double Check Yes/No with System Impact Notice)
        _orig_on_rammap_action = getattr(MainWindow, "_on_rammap_action", None)
        if _orig_on_rammap_action:
            def _safety_guarded_on_rammap_action(self, name: str, cmd_id: int):
                try:
                    is_risky = int(cmd_id) in (2, 3)
                except Exception:
                    is_risky = False
                is_headless = getattr(self, "_skip_rammap_confirm", False)

                if is_risky and not is_headless:
                    from PyQt6.QtWidgets import QMessageBox

                    active_game = getattr(self, "active_game_current", None)
                    game_alert = (
                        f"<br><br><b style='color:#ef4444;'>[PERINGATAN] GAME AKTIF:</b><br>"
                        f"Game <b>{active_game}</b> sedang berjalan!<br>"
                        f"Mengeksekusi tindakan ini dapat memicu disk 100% spike, frame drop mendadak, dan micro-stuttering di dalam game!"
                        if active_game else ""
                    )

                    impact_details = (
                        f"Anda akan mengeksekusi: <b>{name}</b><br><br>"
                        f"<b>[PERINGATAN] DAMPAK & KONSEKUENSI SISTEM:</b><br>"
                        f"• <b>Dampak SSD (TBW):</b> Memaksa penulisan dirty pages ke SSD secara sinkron. Penggunaan terlalu sering dapat menggerus umur tulis SSD.<br>"
                        f"• <b>Dampak CPU & Disk:</b> Mengosongkan working set proses aktif, memicu lonjakan I/O dan stuttering (1-3 detik) saat aplikasi memuat ulang memorinya.<br>"
                        f"• <b>Batas Anjuran:</b> Maksimal 1-2x sehari sesaat sebelum bermain game berat.<br>"
                        f"• <b>Opsi Aman Alternatif:</b> Untuk pembersihan rutin kapan saja (bahkan saat gaming), gunakan <b>'Empty Standby List'</b> (100% aman, 0 SSD write).<br>"
                        f"{game_alert}<br><br>"
                        f"Apakah Anda yakin ingin tetap melanjutkan eksekusi?"
                    )

                    msg_box = QMessageBox(self)
                    msg_box.setWindowTitle("Konfirmasi Keselamatan RAMMap")
                    msg_box.setIcon(QMessageBox.Icon.Warning)
                    msg_box.setText(f"Konfirmasi Eksekusi {name}")
                    msg_box.setInformativeText(impact_details)
                    msg_box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                    msg_box.setDefaultButton(QMessageBox.StandardButton.No)

                    try:
                        reply = msg_box.exec()
                    except Exception:
                        reply = QMessageBox.StandardButton.No

                    if reply != QMessageBox.StandardButton.Yes:
                        if hasattr(self, "_log"):
                            from ui import theme
                            self._log(f"RAMMap: Tindakan '{name}' dibatalkan pengguna demi keamanan sistem.", getattr(theme, "TEXT_MUTED", "#64748b"))
                        return

                return _orig_on_rammap_action(self, name, cmd_id)

            MainWindow._on_rammap_action = _safety_guarded_on_rammap_action

        _orig_on_rammap_ultimate = getattr(MainWindow, "_on_rammap_ultimate", None)
        if _orig_on_rammap_ultimate:
            def _safety_guarded_on_rammap_ultimate(self):
                is_headless = getattr(self, "_skip_rammap_confirm", False)
                if not is_headless:
                    from PyQt6.QtWidgets import QMessageBox

                    active_game = getattr(self, "active_game_current", None)
                    game_alert = (
                        f"<br><br><b style='color:#ef4444;'>[PERINGATAN] GAME AKTIF:</b><br>"
                        f"Game <b>{active_game}</b> sedang berjalan!<br>"
                        f"Ultimate Flush akan mengeksekusi pembersihan Working Sets & Modified Pages yang dapat memicu disk 100% stall dan stutter parah di dalam game!"
                        if active_game else ""
                    )

                    impact_details = (
                        f"Anda akan mengeksekusi: <b>RAMMap Ultimate Flush (Semua Mode Sekaligus)</b><br><br>"
                        f"<b>[PERINGATAN] DAMPAK & KONSEKUENSI SISTEM:</b><br>"
                        f"• <b>Dampak SSD (TBW):</b> Memaksa Kernel menulis seluruh dirty pages ke storage SSD secara sinkron.<br>"
                        f"• <b>Dampak CPU & Stutter:</b> Mengosongkan Working Sets seluruh aplikasi aktif secara bersamaan, memicu disk 100% spike selama 1-3 detik.<br>"
                        f"• <b>Batas Anjuran:</b> MAKSIMAL 1-2x SEHARI. DILARANG KERAS digunakan saat game sedang berjalan.<br>"
                        f"• <b>Opsi Aman Alternatif:</b> Gunakan <b>'Empty Standby List'</b> untuk membersihkan cache RAM tanpa menyentuh disk.<br>"
                        f"{game_alert}<br><br>"
                        f"Apakah Anda yakin ingin tetap melanjutkan Ultimate Flush?"
                    )

                    msg_box = QMessageBox(self)
                    msg_box.setWindowTitle("Konfirmasi Keselamatan RAMMap Ultimate Flush")
                    msg_box.setIcon(QMessageBox.Icon.Warning)
                    msg_box.setText("Konfirmasi RAMMap Ultimate Flush (Ekstrem)")
                    msg_box.setInformativeText(impact_details)
                    msg_box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                    msg_box.setDefaultButton(QMessageBox.StandardButton.No)

                    try:
                        reply = msg_box.exec()
                    except Exception:
                        reply = QMessageBox.StandardButton.No

                    if reply != QMessageBox.StandardButton.Yes:
                        if hasattr(self, "_log"):
                            from ui import theme
                            self._log("RAMMap: Ultimate Flush dibatalkan pengguna demi keamanan sistem.", getattr(theme, "TEXT_MUTED", "#64748b"))
                        return

                return _orig_on_rammap_ultimate(self)

            MainWindow._on_rammap_ultimate = _safety_guarded_on_rammap_ultimate

        MainWindow._diagnostics_tray_patched = True
except Exception:
    pass

# 10. FramePacerWidget & FramePacerMiniWidget Lifecycle and Signal Storm Hardening
try:
    from ui.frame_pacer_mini_widget import FramePacerMiniWidget

    if not getattr(FramePacerMiniWidget, "_lifecycle_patched", False):
        _orig_mini_sync = FramePacerMiniWidget.sync_target_fps
        def _safe_mini_sync(self, fps):
            if hasattr(self, "input_fps") and self.input_fps:
                self.input_fps.blockSignals(True)
                try:
                    _orig_mini_sync(self, fps)
                finally:
                    self.input_fps.blockSignals(False)
            else:
                _orig_mini_sync(self, fps)
        FramePacerMiniWidget.sync_target_fps = _safe_mini_sync

        _orig_mini_tick = FramePacerMiniWidget._on_telemetry_tick
        def _safe_mini_tick(self):
            if not self.isVisible():
                if hasattr(self, "timer") and self.timer.isActive():
                    self.timer.stop()
                return
            _orig_mini_tick(self)
        FramePacerMiniWidget._on_telemetry_tick = _safe_mini_tick

        _orig_mini_hide = FramePacerMiniWidget.hideEvent
        def _safe_mini_hide(self, event):
            if hasattr(self, "timer") and self.timer.isActive():
                self.timer.stop()
            if hasattr(self, "anim_fade") and self.anim_fade:
                self.anim_fade.stop()
            _orig_mini_hide(self, event)
        FramePacerMiniWidget.hideEvent = _safe_mini_hide

        _orig_mini_show = FramePacerMiniWidget.showEvent
        def _safe_mini_show(self, event):
            _orig_mini_show(self, event)
            if hasattr(self, "timer") and not self.timer.isActive():
                self.timer.start(100)
        FramePacerMiniWidget.showEvent = _safe_mini_show

        _orig_mini_close = FramePacerMiniWidget.closeEvent
        def _safe_mini_close(self, event):
            if hasattr(self, "timer") and self.timer.isActive():
                self.timer.stop()
            if hasattr(self, "anim_fade") and self.anim_fade:
                self.anim_fade.stop()
            _orig_mini_close(self, event)
        FramePacerMiniWidget.closeEvent = _safe_mini_close

        FramePacerMiniWidget._lifecycle_patched = True
except Exception:
    pass

try:
    from ui.frame_pacer_widget import FramePacerWidget

    if not getattr(FramePacerWidget, "_lifecycle_patched", False):
        _orig_pacer_tick = FramePacerWidget._on_telemetry_tick
        def _safe_pacer_tick(self):
            if not self.isVisible():
                if hasattr(self, "telemetry_timer") and self.telemetry_timer.isActive():
                    self.telemetry_timer.stop()
                return
            _orig_pacer_tick(self)
        FramePacerWidget._on_telemetry_tick = _safe_pacer_tick

        _orig_pacer_hide = FramePacerWidget.hideEvent
        def _safe_pacer_hide(self, event):
            if hasattr(self, "telemetry_timer") and self.telemetry_timer.isActive():
                self.telemetry_timer.stop()
            _orig_pacer_hide(self, event)
        FramePacerWidget.hideEvent = _safe_pacer_hide

        _orig_pacer_show = FramePacerWidget.showEvent
        def _safe_pacer_show(self, event):
            _orig_pacer_show(self, event)
            if hasattr(self, "telemetry_timer") and not self.telemetry_timer.isActive():
                self.telemetry_timer.start(100)
        FramePacerWidget.showEvent = _safe_pacer_show

        _orig_pacer_close = FramePacerWidget.closeEvent
        def _safe_pacer_close(self, event):
            if hasattr(self, "cleanup"):
                self.cleanup()
            _orig_pacer_close(self, event)
        FramePacerWidget.closeEvent = _safe_pacer_close

        _orig_fp_cleanup = getattr(FramePacerWidget, "cleanup", None)
        def _safe_fp_cleanup(self):
            w_pacer = getattr(self, "_coalesced_pacer_worker", None)
            if w_pacer is not None and hasattr(w_pacer, "stop"):
                try:
                    w_pacer.stop(timeout=0.4)
                except Exception:
                    pass
            if callable(_orig_fp_cleanup):
                _orig_fp_cleanup(self)
        FramePacerWidget.cleanup = _safe_fp_cleanup

        _orig_pacer_sync = FramePacerWidget.sync_target_fps
        def _safe_pacer_sync(self, fps):
            blocked = []
            for attr in ("spin_quick_fps", "combo_target", "chk_auto_detect"):
                w = getattr(self, attr, None)
                if w:
                    w.blockSignals(True)
                    blocked.append(w)
            try:
                _orig_pacer_sync(self, fps)
            finally:
                for w in blocked:
                    w.blockSignals(False)
        FramePacerWidget.sync_target_fps = _safe_pacer_sync

        def _hardened_fix_anomaly_clicked(self):
            import threading
            from PyQt6.QtCore import QTimer
            from ui import theme

            target_fps = 120
            try:
                if hasattr(self, "spin_quick_fps"):
                    val = int(self.spin_quick_fps.value())
                    if val > 0:
                        target_fps = val
            except Exception:
                pass

            pid = 0
            try:
                pid = int(getattr(self, "_last_detected_pid", 0))
            except Exception:
                pass

            if hasattr(self, "btn_fix_anomaly"):
                self.btn_fix_anomaly.setEnabled(False)
                self.btn_fix_anomaly.setText("Menyinkronkan Registry...")

            def _bg_fix():
                err_msg = None
                try:
                    from core import pacer_backend, frame_pacer
                    stealth = True
                    if hasattr(self, "chk_stealth_osd") and self.chk_stealth_osd:
                        stealth = self.chk_stealth_osd.isChecked()
                    requested_engine = None
                    if hasattr(self, "combo_pacer_engine") and self.combo_pacer_engine:
                        requested_engine = self.combo_pacer_engine.currentData()

                    active_exe = ""
                    try:
                        from core.realtime_game_sentinel import get_active_game_info
                        g = get_active_game_info()
                        if g and g.get("active"):
                            active_exe = g.get("proc_name", "")
                    except Exception:
                        pass

                    with frame_pacer.pacer_caller("user"):
                        res = pacer_backend.apply(
                            target_fps,
                            game_exe=active_exe,
                            engine=requested_engine,
                            stealth_osd=stealth,
                        )
                    if not res.get("success", False):
                        err_msg = res.get("message") or "Pacer backend apply failed"

                    from core.precision_pacer_engine import PrecisionPacerEngine
                    eng = PrecisionPacerEngine.get_instance()
                    with eng._lock:
                        eng.has_anomaly = False
                        eng.anomaly_detail = ""
                        eng.consecutive_drift_count = 0
                except Exception as e:
                    err_msg = str(e)

                def _on_done():
                    try:
                        if hasattr(self, "btn_fix_anomaly"):
                            self.btn_fix_anomaly.setEnabled(True)
                            self.btn_fix_anomaly.setText(" Re-Lock Pacing")
                        if hasattr(self, "anomaly_card"):
                            self.anomaly_card.setVisible(False)
                        if err_msg:
                            if hasattr(self, "lbl_status_desc"):
                                self.lbl_status_desc.setText(f"Status: Gagal menyinkronkan anomali: {err_msg}")
                            if hasattr(self, "log_event"):
                                self.log_event.emit(f"[Frame Pacer Pro] Gagal sinkronisasi anomali: {err_msg}", getattr(theme, "DANGER", "#ef4444"))
                        else:
                            if hasattr(self, "lbl_status_desc"):
                                self.lbl_status_desc.setText(f"Status: Anomali berhasil diperbaiki dan disinkronkan ke {target_fps} FPS.")
                            if hasattr(self, "log_event"):
                                self.log_event.emit(f"[Frame Pacer Pro] Anomali konfigurasi berhasil disinkronkan ke {target_fps} FPS.", getattr(theme, "SUCCESS", "#10b981"))
                    except Exception:
                        pass

                try:
                    from core.pacer_dispatch import get_pacer_callback_bridge
                    bridge = get_pacer_callback_bridge()
                    if bridge:
                        bridge.deliver.emit(lambda _: _on_done(), None)
                    else:
                        _on_done()
                except Exception:
                    _on_done()

            t = threading.Thread(target=_bg_fix, daemon=True)
            t.start()

        _orig_pacer_init = FramePacerWidget.__init__
        def _hardened_pacer_init(self, *args, **kwargs):
            _orig_pacer_init(self, *args, **kwargs)
            try:
                import threading
                from typing import Optional
                from PyQt6.QtWidgets import QHBoxLayout, QLabel, QComboBox, QCheckBox
                from PyQt6.QtCore import Qt
                from core import settings_store, rtss_pacer_engine, flight_recorder

                if hasattr(self, "target_card") and self.target_card:
                    layout = self.target_card.layout()
                    if layout and not hasattr(self, "combo_pacer_engine"):
                        engine_row = QHBoxLayout()
                        engine_row.setSpacing(8)

                        lbl_engine = QLabel("Engine:")
                        lbl_engine.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
                        engine_row.addWidget(lbl_engine)

                        # Coalesced single worker for UI pacer dispatches (R8-12)
                        class _PacerUIWorker:
                            def __init__(self):
                                self._lock = threading.Lock()
                                self._pending = None
                                self._stopped = False
                                self._event = threading.Event()
                                self._thread = None

                            def dispatch(self, fps: int, engine: Optional[str], stealth: bool, game_exe: str = ""):
                                with self._lock:
                                    self._stopped = False
                                    self._pending = (fps, engine, stealth, game_exe)
                                    self._event.set()
                                    if self._thread is None or not self._thread.is_alive():
                                        self._thread = threading.Thread(target=self._run, daemon=True, name="PacerUICoalescedWorker")
                                        self._thread.start()

                            def stop(self, timeout: float = 0.4):
                                with self._lock:
                                    self._stopped = True
                                    self._pending = None
                                    self._event.set()
                                    th = self._thread
                                if th and th.is_alive():
                                    try:
                                        th.join(timeout=timeout)
                                    except Exception:
                                        pass

                            def _run(self):
                                while True:
                                    self._event.wait()
                                    with self._lock:
                                        self._event.clear()
                                        if self._stopped:
                                            break
                                        item = self._pending
                                        self._pending = None
                                    if item is None:
                                        break
                                    fps, eng, stl, g_exe = item
                                    try:
                                        from core import pacer_backend
                                        pacer_backend.apply(fps, engine=eng, stealth_osd=stl, game_exe=g_exe)
                                    except Exception:
                                        pass
                                    with self._lock:
                                        if self._stopped or (not self._event.is_set() and self._pending is None):
                                            break

                        self._coalesced_pacer_worker = _PacerUIWorker()

                        self.combo_pacer_engine = QComboBox()

                        # Check runtime preflight for RTSS
                        rtss_pre = rtss_pacer_engine.rtss_preflight()
                        rtss_ready = rtss_pre.get("compatible", False)
                        rtss_label = "RTSS Limiter" if rtss_ready else "RTSS (VC++ Missing)"
                        self.combo_pacer_engine.addItem(rtss_label, "rtss")
                        if not rtss_ready:
                            missing_txt = ", ".join(rtss_pre.get("missing", []))
                            self.combo_pacer_engine.setItemData(0, f"RTSS tidak tersedia (Dependency VC++ hilang: {missing_txt}). Fallback ke AMD FRTC.", Qt.ItemDataRole.ToolTipRole)
                            model = self.combo_pacer_engine.model()
                            if hasattr(model, "item"):
                                it = model.item(0)
                                if it:
                                    it.setEnabled(False)
                        else:
                            self.combo_pacer_engine.setItemData(0, "Limiter asynchronous via RTSS hardware hook.", Qt.ItemDataRole.ToolTipRole)

                        self.combo_pacer_engine.addItem("AMD Driver FRTC", "amd")
                        self.combo_pacer_engine.setItemData(1, "Limiter di driver AMD; tidak memuat hook overlay.", Qt.ItemDataRole.ToolTipRole)

                        current_engine = settings_store.get_setting("frame_pacer_engine", "rtss")
                        if not rtss_ready or current_engine == "amd":
                            self.combo_pacer_engine.setCurrentIndex(1)
                        else:
                            self.combo_pacer_engine.setCurrentIndex(0)
                        engine_row.addWidget(self.combo_pacer_engine, 1)

                        self.chk_stealth_osd = QCheckBox("Stealth OSD")
                        self.chk_stealth_osd.setToolTip("Sembunyikan angka OSD teks di pojok layar game")
                        self.chk_stealth_osd.setChecked(bool(settings_store.get_setting("rtss_stealth_osd", True)))
                        engine_row.addWidget(self.chk_stealth_osd)

                        def _resolve_active_pacer_target_and_game():
                            active_fps = int(settings_store.get_setting("frame_pacer_target_fps") or settings_store.get_setting("target_fps", 0) or (self.spin_quick_fps.value() if hasattr(self, "spin_quick_fps") else 120))
                            active_exe = ""
                            try:
                                from core.realtime_game_sentinel import get_active_game_info
                                g = get_active_game_info()
                                if g and g.get("active"):
                                    active_exe = g.get("proc_name", "")
                            except Exception:
                                pass
                            return active_fps, active_exe

                        def _on_engine_selection_changed(idx):
                            try:
                                selected_mode = self.combo_pacer_engine.itemData(idx) or "rtss"
                                settings_store.set_setting("frame_pacer_engine", selected_mode)
                                
                                is_active = bool(settings_store.get_setting("frame_pacer_enabled", False))
                                if is_active:
                                    fps, game_exe = _resolve_active_pacer_target_and_game()
                                    stealth = self.chk_stealth_osd.isChecked() if hasattr(self, "chk_stealth_osd") else True
                                    self._coalesced_pacer_worker.dispatch(fps, engine=selected_mode, stealth=stealth, game_exe=game_exe)
                            except Exception:
                                pass

                        def _on_stealth_toggled(state):
                            try:
                                is_stealth = bool(state)
                                settings_store.set_setting("rtss_stealth_osd", is_stealth)
                                is_active = bool(settings_store.get_setting("frame_pacer_enabled", False))
                                if is_active and self.combo_pacer_engine.currentData() == "rtss":
                                    fps, game_exe = _resolve_active_pacer_target_and_game()
                                    self._coalesced_pacer_worker.dispatch(fps, engine="rtss", stealth=is_stealth, game_exe=game_exe)
                            except Exception:
                                pass

                        self.combo_pacer_engine.currentIndexChanged.connect(_on_engine_selection_changed)
                        self.chk_stealth_osd.stateChanged.connect(_on_stealth_toggled)

                        # Insert into target_card right before the last item (btn_lock_target)
                        insert_idx = max(0, layout.count() - 1)
                        layout.insertLayout(insert_idx, engine_row)
            except Exception as e:
                flight_recorder.record_event("UI", "PACER_INIT_ERROR", f"Failed initializing engine UI: {e}", level="WARN")

        FramePacerWidget.__init__ = _hardened_pacer_init
        _hardened_fix_anomaly_clicked.__pacer_kind__ = "user"
        FramePacerWidget._on_fix_anomaly_clicked = _hardened_fix_anomaly_clicked
        setattr(FramePacerWidget._on_fix_anomaly_clicked, "__pacer_kind__", "user")

        def _dispatch_to_gui_thread(fn):
            try:
                from core.pacer_dispatch import get_pacer_callback_bridge
                bridge = get_pacer_callback_bridge()
                if bridge is not None:
                    bridge.deliver.emit(lambda _: fn(), None)
                    return
            except Exception:
                pass
            fn()

        def _hardened_on_restart_mumu_clicked(self):
            import threading
            from PyQt6.QtWidgets import QMessageBox
            from ui import theme

            btn_txt = (self.btn_restart_mumu.text() if hasattr(self, "btn_restart_mumu") else "").lower()
            is_msi = "msi" in btn_txt

            if is_msi:
                if hasattr(self, "btn_restart_mumu"):
                    self.btn_restart_mumu.setEnabled(False)
                    self.btn_restart_mumu.setText(" Mengoptimalkan...")
                if hasattr(self, "lbl_status_desc"):
                    self.lbl_status_desc.setText("Status: Mengoptimasi MSI App Player (CCX0 Cores 0-7, High Priority, EcoQoS Off, 0.5ms Timer)...")
                if hasattr(self, "log_event"):
                    self.log_event.emit("[Frame Pacer Pro] Memulai optimasi runtime MSI App Player di latar belakang...", getattr(theme, "ACCENT", "#3B82F6"))

                def _msi_worker():
                    try:
                        from core import mumu_scrcpy_optimizer
                        res = mumu_scrcpy_optimizer.optimize_msi_player(affinity_mode="CCX0_ALL")
                    except Exception as e:
                        res = {"success": False, "message": f"Gagal optimasi MSI Player: {e}"}

                    def _msi_done():
                        try:
                            if hasattr(self, "btn_restart_mumu"):
                                self.btn_restart_mumu.setEnabled(True)
                                self.btn_restart_mumu.setText(" Optimasi MSI Player")
                            ok = bool(res.get("success")) if isinstance(res, dict) else False
                            msg = res.get("message", "") if isinstance(res, dict) else str(res)
                            if ok:
                                txt = msg or "MSI App Player berhasil dioptimasi."
                                if hasattr(self, "lbl_status_desc"):
                                    self.lbl_status_desc.setText(f"Status: {txt}")
                                if hasattr(self, "log_event"):
                                    self.log_event.emit(f"[Frame Pacer Pro] {txt}", getattr(theme, "SUCCESS", "#10B981"))
                            else:
                                txt = msg or "Gagal mengoptimasi MSI Player."
                                if hasattr(self, "lbl_status_desc"):
                                    self.lbl_status_desc.setText(f"Status: {txt}")
                                if hasattr(self, "log_event"):
                                    self.log_event.emit(f"[Frame Pacer Pro] {txt}", getattr(theme, "DANGER", "#ef4444"))
                            if hasattr(self, "_refresh_target_combo"):
                                self._refresh_target_combo()
                        except (RuntimeError, AttributeError):
                            pass

                    _dispatch_to_gui_thread(_msi_done)

                threading.Thread(target=_msi_worker, daemon=True, name="MsiOptimizeWorker").start()
                return

            reply = QMessageBox.question(
                self,
                "Konfirmasi Restart MuMu Player 12",
                "MuMu Player 12 akan ditutup dan dijalankan ulang secara bersih untuk menerapkan konfigurasi frame rate / tick rate VM baru.\n\nPastikan seluruh progres permainan di dalam emulator telah tersimpan.\n\nApakah Anda ingin melanjutkan restart sekarang?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

            if hasattr(self, "btn_restart_mumu"):
                self.btn_restart_mumu.setEnabled(False)
                self.btn_restart_mumu.setText(" Restarting...")
            if hasattr(self, "lbl_status_desc"):
                self.lbl_status_desc.setText("Status: Menutup dan memulai ulang MuMu Player 12...")
            if hasattr(self, "log_event"):
                self.log_event.emit("[Frame Pacer Pro] Memulai restart MuMu Player 12 di latar belakang...", getattr(theme, "ACCENT", "#3B82F6"))

            def _worker():
                try:
                    from core import mumu_scrcpy_optimizer
                    res = mumu_scrcpy_optimizer.restart_mumu_player()
                except Exception as e:
                    res = {"success": False, "message": f"Gagal restart: {e}"}

                def _done():
                    try:
                        if hasattr(self, "btn_restart_mumu"):
                            self.btn_restart_mumu.setEnabled(True)
                            self.btn_restart_mumu.setText(" Restart MuMu")
                        ok = bool(res.get("success")) if isinstance(res, dict) else False
                        msg = res.get("message", "") if isinstance(res, dict) else str(res)
                        if ok:
                            txt = msg or "MuMu Player 12 berhasil direstart."
                            if hasattr(self, "lbl_status_desc"):
                                self.lbl_status_desc.setText(f"Status: {txt}")
                            if hasattr(self, "log_event"):
                                self.log_event.emit(f"[Frame Pacer Pro] {txt}", getattr(theme, "SUCCESS", "#10B981"))
                        else:
                            txt = msg or "Gagal me-restart MuMu Player."
                            if hasattr(self, "lbl_status_desc"):
                                self.lbl_status_desc.setText(f"Status: {txt}")
                            if hasattr(self, "log_event"):
                                self.log_event.emit(f"[Frame Pacer Pro] {txt}", getattr(theme, "DANGER", "#ef4444"))
                        if hasattr(self, "_refresh_target_combo"):
                            self._refresh_target_combo()
                    except (RuntimeError, AttributeError):
                        pass

                _dispatch_to_gui_thread(_done)

            threading.Thread(target=_worker, daemon=True, name="MumuRestartWorker").start()

        def _hardened_on_fix_fullscreen_mumu_clicked(self):
            import threading
            from ui import theme

            btn_txt = (self.btn_restart_mumu.text() if hasattr(self, "btn_restart_mumu") else "").lower()
            reset_label = " Fullscreen Fix (MSI)" if "msi" in btn_txt else " Fix Fullscreen (F11)"
            if hasattr(self, "btn_fix_fullscreen_mumu"):
                self.btn_fix_fullscreen_mumu.setEnabled(False)
                self.btn_fix_fullscreen_mumu.setText(" Fixing...")
            if hasattr(self, "lbl_status_desc"):
                self.lbl_status_desc.setText("Status: Menerapkan optimasi fullscreen smoothness (Hardware DirectFlip, 4K High DPI, VRROptimize ON)...")
            if hasattr(self, "log_event"):
                self.log_event.emit("[Frame Pacer Pro] Mengaplikasikan fix fullscreen smoothness untuk emulator...", getattr(theme, "ACCENT", "#3B82F6"))

            def _worker():
                try:
                    from core import mumu_scrcpy_optimizer
                    res = mumu_scrcpy_optimizer.apply_emulator_fullscreen_smoothness_fix()
                except Exception as e:
                    res = {"success": False, "message": f"Gagal fix fullscreen: {e}"}

                def _done():
                    try:
                        if hasattr(self, "btn_fix_fullscreen_mumu"):
                            self.btn_fix_fullscreen_mumu.setEnabled(True)
                            self.btn_fix_fullscreen_mumu.setText(reset_label)
                        ok = bool(res.get("success")) if isinstance(res, dict) else False
                        msg = res.get("message", "") if isinstance(res, dict) else str(res)
                        if ok:
                            txt = msg or "Fullscreen smoothness fix berhasil diterapkan."
                            if hasattr(self, "lbl_status_desc"):
                                self.lbl_status_desc.setText(f"Status: {txt}")
                            if hasattr(self, "log_event"):
                                self.log_event.emit(f"[Frame Pacer Pro] {txt}", getattr(theme, "SUCCESS", "#10B981"))
                        else:
                            txt = msg or "Gagal menerapkan fix fullscreen."
                            if hasattr(self, "lbl_status_desc"):
                                self.lbl_status_desc.setText(f"Status: {txt}")
                            if hasattr(self, "log_event"):
                                self.log_event.emit(f"[Frame Pacer Pro] {txt}", getattr(theme, "DANGER", "#ef4444"))
                        if hasattr(self, "check_anomaly"):
                            self.check_anomaly()
                    except (RuntimeError, AttributeError):
                        pass

                _dispatch_to_gui_thread(_done)

            threading.Thread(target=_worker, daemon=True, name="EmuFullscreenFixWorker").start()

        FramePacerWidget._on_restart_mumu_clicked = _hardened_on_restart_mumu_clicked
        FramePacerWidget._on_fix_fullscreen_mumu_clicked = _hardened_on_fix_fullscreen_mumu_clicked
        FramePacerWidget._lifecycle_patched = True
except Exception:
    pass

# 11. ProfileConfigDialog Dynamic CPU Topology & Unicode Fix (CACAT-DASH-01)
try:
    from ui.profile_config_dialog import ProfileConfigDialog
    if not getattr(ProfileConfigDialog, "_topology_patched", False):
        _orig_cfg_init = ProfileConfigDialog.__init__
        def _hardened_cfg_init(self, profile_name: str, profile_data: dict = None, parent=None):
            _orig_cfg_init(self, profile_name, profile_data, parent)
            try:
                title = self.windowTitle().replace("\ufffd", "—")
                self.setWindowTitle(title)
                if hasattr(self, "combo_aff") and self.combo_aff:
                    for i in range(self.combo_aff.count()):
                        t = self.combo_aff.itemText(i).replace("\ufffd", "—")
                        self.combo_aff.setItemText(i, t)
            except Exception:
                pass
        ProfileConfigDialog.__init__ = _hardened_cfg_init
        ProfileConfigDialog._topology_patched = True
except Exception:
    pass

# 12. Round 12 Static FPS Stability, DirectFlip Overlay Guard, Non-Modal Boost, and Priority Harmonization
try:
    from ui.main_window import MainWindow, BoostWorker
    from core import settings_store, memory_policy
    import psutil

    if not getattr(MainWindow, "_r12_patched", False):
        _orig_on_game_detected = MainWindow._on_game_detected
        _orig_on_game_exited = MainWindow._on_game_exited
        _orig_on_run_super_boost = MainWindow._on_run_super_boost
        MainWindow._orig_on_game_detected = _orig_on_game_detected
        MainWindow._orig_on_game_exited = _orig_on_game_exited
        MainWindow._orig_on_run_super_boost = _orig_on_run_super_boost

        def _hardened_on_game_detected(self, prof_name: str, proc_name: str, pid: int = 0):
            # R12-03 & R18-03: Auto-hide topmost layered overlays to maintain DirectFlip & MPO scanout
            in_game_overlay_allowed = bool(settings_store.get_setting("overlay_in_game_enabled", False))
            if not in_game_overlay_allowed:
                hud = getattr(self, "mini_hud", None) or getattr(self, "mini_overlay", None)
                if hud and hasattr(hud, "isVisible") and hud.isVisible():
                    hud.hide()
                    self._r12_auto_hidden_mini_overlay = True
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="UI.OVERLAY",
                            event_type="OVERLAY_AUTO_HIDDEN",
                            message="Mini HUD otomatis disembunyikan saat game aktif untuk menjaga MPO/DirectFlip",
                            level="INFO",
                        )
                    except Exception:
                        pass
                if hasattr(self, "frame_pacer_mini_widget") and self.frame_pacer_mini_widget and self.frame_pacer_mini_widget.isVisible():
                    self.frame_pacer_mini_widget.close_widget()
                    self._r12_auto_hidden_pacer_mini = True
                try:
                    from ui import in_game_debug_pill
                    pill = getattr(in_game_debug_pill, "_PILL_INSTANCE", None)
                    if pill and pill.isVisible():
                        pill.hide()
                        self._r12_auto_hidden_debug_pill = True
                except Exception:
                    pass

            # R12-13: Lower Sokara process priority to BELOW_NORMAL during active gameplay
            try:
                psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            except Exception:
                pass

            try:
                memory_policy.mark_game_active(proc_name, pid)
            except Exception:
                pass

            from core import frame_pacer
            with frame_pacer.pacer_caller("auto_skip"):
                if "_orig_on_game_detected" in getattr(self, "__dict__", {}):
                    try:
                        self._orig_on_game_detected(prof_name, proc_name, pid)
                    except Exception:
                        pass
                else:
                    try:
                        _orig_on_game_detected(self, prof_name, proc_name, pid)
                    except Exception:
                        pass

            self._last_detected_exe = proc_name
            if getattr(self, "frame_pacer_page", None) is not None and "_last_detected_exe" in getattr(self.frame_pacer_page, "__dict__", {}):
                self.frame_pacer_page._last_detected_exe = proc_name

            # R24-04 / R25-05: Sync visual widgets with true active decision immediately and after 2s sentinel pipeline
            def _invoke_sync_fps():
                if "_sync_fps_from_decision" in getattr(self, "__dict__", {}) or isinstance(self, MainWindow):
                    self._sync_fps_from_decision(proc_name)
                else:
                    _sync_fps_from_decision(self, proc_name)

            _invoke_sync_fps()
            try:
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(2000, _invoke_sync_fps)
            except Exception:
                pass

            # R24-07 / R25-05: Display accurate game detected toast without hardcoded CCX0 or DEFAULT
            try:
                from core import affinity_arbiter
                summary = str(affinity_arbiter.get_arbiter_summary() or "").strip()
                if not summary or summary.upper() == "DEFAULT":
                    toast_msg = f"{prof_name} terdeteksi"
                else:
                    toast_msg = f"{prof_name} terdeteksi: {summary}"
                if hasattr(self, "toast") and self.toast:
                    self.toast.show_message(toast_msg)
                elif hasattr(self, "show_toast"):
                    self.show_toast(toast_msg)
            except Exception:
                pass

            # R12-16: Honest status text based on real affinity and profile mode
            try:
                from core import profiles
                prof_data = profiles.DEFAULT_PROFILES.get(prof_name, {})
                aff_mode = prof_data.get("affinity_mode", "CCX0_ALL")
                if aff_mode in ("ALL_THREADS", "FULL_THREAD", "NONE"):
                    aff_text = "14 THREADS (AUDIO ISOLATED)"
                elif aff_mode == "CCX0_ALL":
                    aff_text = "CCX0 DEDICATED (CORES 0-7)"
                else:
                    aff_text = f"AFFINITY {aff_mode}"

                if hasattr(self, "hud_status_label") and self.hud_status_label:
                    self.hud_status_label.setText(
                        f"GAME ACTIVE: {prof_name.upper()} ({proc_name}) • {aff_text} • 0.500ms SOKARA TIMER"
                    )
            except Exception:
                pass

        def _sync_fps_from_decision(self, proc_name=None):
            try:
                if proc_name:
                    want = os.path.basename(str(proc_name)).lower()
                    d_self = getattr(self, "__dict__", {})
                    if "_last_detected_exe" in d_self:
                        cur_s = os.path.basename(str(d_self.get("_last_detected_exe") or "")).lower()
                        if not cur_s or (want and cur_s != want):
                            return
                    fp_p = getattr(self, "frame_pacer_page", None)
                    d_fp = getattr(fp_p, "__dict__", {}) if fp_p is not None else {}
                    if "_last_detected_exe" in d_fp:
                        cur_f = os.path.basename(str(d_fp.get("_last_detected_exe") or "")).lower()
                        if not cur_f or (want and cur_f != want):
                            return

                from core import pacer_backend
                dec = pacer_backend.current_decision() or {}
                eff = int(dec.get("target_fps") or 0)
                if eff <= 0 and settings_store.get_setting("pacer_user_enabled", False):
                    eff = int(settings_store.get_setting("pacer_user_target_fps", 0) or 0)
                for w in (getattr(self, "frame_pacer_page", None), getattr(self, "frame_pacer_mini_widget", None)):
                    if w and hasattr(w, "sync_target_fps"):
                        w.sync_target_fps(eff)
                if hasattr(self, "_sync_dashboard_combo_fps"):
                    self._sync_dashboard_combo_fps(eff)
                if getattr(self, "frame_pacer_page", None) and hasattr(self.frame_pacer_page, "_load_status"):
                    self.frame_pacer_page._load_status()
            except Exception:
                pass

        MainWindow._sync_fps_from_decision = _sync_fps_from_decision

        def _hardened_on_game_exited(self, proc_name: str):
            self._last_detected_exe = ""
            if getattr(self, "frame_pacer_page", None) is not None and "_last_detected_exe" in getattr(self.frame_pacer_page, "__dict__", {}):
                self.frame_pacer_page._last_detected_exe = ""

            try:
                memory_policy.mark_game_exited(proc_name)
            except Exception:
                pass

            from core import frame_pacer
            # R34-07 / R36: Offload service restoration to background thread and marshal _log safely via Qt QueuedConnection
            import threading
            from core import windows_service_suspender
            _orig_restore_svc = getattr(windows_service_suspender, "restore_heavy_windows_services", None)

            def _ensure_log_bridge():
                bridge = getattr(self, "_r36_log_bridge", None)
                if bridge is None and hasattr(self, "_log"):
                    try:
                        from PyQt6.QtCore import QObject, pyqtSignal, Qt
                        class _UiLogBridge(QObject):
                            deliver = pyqtSignal(str)
                            def __init__(self, fn, parent=None):
                                super().__init__(parent)
                                self.deliver.connect(fn, Qt.ConnectionType.QueuedConnection)
                        bridge = _UiLogBridge(self._log, self if isinstance(self, QObject) else None)
                        self._r36_log_bridge = bridge
                    except Exception:
                        bridge = None
                return bridge

            _log_bridge = _ensure_log_bridge()

            def _async_restore_svc(*a, **kw):
                def _worker():
                    try:
                        if _orig_restore_svc:
                            res = _orig_restore_svc(*a, **kw)
                            if isinstance(res, dict):
                                msg = res.get("message", "Layanan Windows dipulihkan.")
                                if _log_bridge is not None:
                                    _log_bridge.deliver.emit(msg)
                    except Exception:
                        pass
                threading.Thread(target=_worker, daemon=True, name="AsyncServiceRestoreThread").start()
                return {"success": True, "async": True, "message": "Restore layanan dijalankan di background thread."}

            try:
                if _orig_restore_svc:
                    windows_service_suspender.restore_heavy_windows_services = _async_restore_svc
                with frame_pacer.pacer_caller("auto_release"):
                    if "_orig_on_game_exited" in getattr(self, "__dict__", {}):
                        try:
                            self._orig_on_game_exited(proc_name)
                        except Exception:
                            pass
                    else:
                        try:
                            _orig_on_game_exited(self, proc_name)
                        except Exception:
                            pass
            finally:
                if _orig_restore_svc:
                    windows_service_suspender.restore_heavy_windows_services = _orig_restore_svc

            # R24-07: Clean tray text without unicode emoji
            try:
                if hasattr(self, "tray_status_action") and self.tray_status_action:
                    self.tray_status_action.setText("MODE: NORMAL")
            except Exception:
                pass

            # R24-08: Clarify standby FPS state when user pacer is enabled
            try:
                if settings_store.get_setting("pacer_user_enabled", False):
                    u_fps = int(settings_store.get_setting("pacer_user_target_fps", 0) or 0)
                    fp_page = getattr(self, "frame_pacer_page", None)
                    if fp_page and hasattr(fp_page, "lbl_status_desc") and fp_page.lbl_status_desc:
                        fp_page.lbl_status_desc.setText(f"Standby: {u_fps} FPS aktif saat game berikutnya mulai")
                        from ui import theme
                        if hasattr(theme, "TEXT_SECONDARY"):
                            fp_page.lbl_status_desc.setStyleSheet(f"color: {theme.TEXT_SECONDARY};")
            except Exception:
                pass

            # R12-03 & R18-03: Restore auto-hidden overlays
            if getattr(self, "_r12_auto_hidden_mini_overlay", False):
                hud = getattr(self, "mini_hud", None) or getattr(self, "mini_overlay", None)
                if hud and hasattr(hud, "show"):
                    hud.show()
                    try:
                        from core import flight_recorder
                        flight_recorder.record_event(
                            subsystem="UI.OVERLAY",
                            event_type="OVERLAY_RESTORED",
                            message="Mini HUD dipulihkan setelah game selesai",
                            level="INFO",
                        )
                    except Exception:
                        pass
                self._r12_auto_hidden_mini_overlay = False

            if getattr(self, "_r12_auto_hidden_pacer_mini", False):
                if hasattr(self, "frame_pacer_mini_widget") and self.frame_pacer_mini_widget:
                    self.frame_pacer_mini_widget.show()
                self._r12_auto_hidden_pacer_mini = False

            if getattr(self, "_r12_auto_hidden_debug_pill", False):
                try:
                    from ui import in_game_debug_pill
                    pill = getattr(in_game_debug_pill, "_PILL_INSTANCE", None)
                    if pill:
                        pill.show()
                except Exception:
                    pass
                self._r12_auto_hidden_debug_pill = False

            # R12-13: Restore Sokara process priority to NORMAL_PRIORITY_CLASS
            try:
                psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)
            except Exception:
                pass

        def _hardened_on_run_super_boost(self):
            # R16-P3-01: Refuse Super Boost when game is actively running to prevent driver/kernel crash
            from core import flight_recorder
            if memory_policy.is_game_actively_running():
                if hasattr(self, "toast") and self.toast:
                    self.toast.show_message(
                        "Super Boost hanya bisa dijalankan sebelum game dimulai demi keamanan driver AMD.",
                        color="#F59E0B"
                    )
                flight_recorder.record_event(
                    "BOOST", "SUPER_BOOST_REFUSED_GAME_ACTIVE",
                    "Super Boost ditolak: game aktif rendering 3D (proteksi amdkmdag.sys)",
                    level="INFO"
                )
                return

            if "_orig_on_run_super_boost" in getattr(self, "__dict__", {}):
                return self._orig_on_run_super_boost()
            else:
                return _orig_on_run_super_boost(self)

        _hardened_on_game_detected.__pacer_kind__ = "auto_skip"
        MainWindow._on_game_detected = _hardened_on_game_detected
        setattr(MainWindow._on_game_detected, "__pacer_kind__", "auto_skip")

        _hardened_on_game_exited.__pacer_kind__ = "auto_release"
        MainWindow._on_game_exited = _hardened_on_game_exited
        setattr(MainWindow._on_game_exited, "__pacer_kind__", "auto_release")

        MainWindow._on_run_super_boost = _hardened_on_run_super_boost
        MainWindow._r12_patched = True

        # R20-P2-01: Auto caller wrappers on MainWindow
        from core import frame_pacer

        _orig_afk = getattr(MainWindow, "_on_global_afk_15m", None)
        if _orig_afk:
            def _hardened_on_global_afk_15m(self, *args, **kwargs):
                if not hasattr(self, "active_game_current"):
                    try:
                        self.active_game_current = ""
                    except Exception:
                        pass
                with frame_pacer.pacer_caller("auto_release"):
                    return _orig_afk(self, *args, **kwargs)
            _hardened_on_global_afk_15m.__pacer_kind__ = "auto_release"
            MainWindow._on_global_afk_15m = _hardened_on_global_afk_15m
            setattr(MainWindow._on_global_afk_15m, "__pacer_kind__", "auto_release")

        _orig_boost_prof = getattr(MainWindow, "_on_boost_specific_profile", None)
        if _orig_boost_prof:
            def _hardened_on_boost_specific_profile(self, prof_name=None, *args, **kwargs):
                from core import profiles
                prof = profiles.load_profiles().get(prof_name, {}) if prof_name else {}
                prof_fps = int(prof.get("target_fps", 0) or 0)
                caller = "user" if prof_fps > 0 else "auto_start"
                with frame_pacer.pacer_caller(caller):
                    return _orig_boost_prof(self, prof_name, *args, **kwargs)
            _hardened_on_boost_specific_profile.__pacer_kind__ = "user_or_auto"
            MainWindow._on_boost_specific_profile = _hardened_on_boost_specific_profile
            setattr(MainWindow._on_boost_specific_profile, "__pacer_kind__", "user_or_auto")

        # R20-P2-01: User caller wrappers on MainWindow
        _orig_tray_pacer = getattr(MainWindow, "_apply_tray_pacer_fps", None)
        if _orig_tray_pacer:
            def _hardened_apply_tray_pacer_fps(self, *args, **kwargs):
                with frame_pacer.pacer_caller("user"):
                    return _call_compat(_orig_tray_pacer, self, *args, **kwargs)
            _hardened_apply_tray_pacer_fps.__pacer_kind__ = "user"
            MainWindow._apply_tray_pacer_fps = _hardened_apply_tray_pacer_fps
            setattr(MainWindow._apply_tray_pacer_fps, "__pacer_kind__", "user")

        _orig_apply_fps_cap = getattr(MainWindow, "_on_apply_fps_cap", None)
        if _orig_apply_fps_cap:
            def _hardened_on_apply_fps_cap(self, *args, **kwargs):
                with frame_pacer.pacer_caller("user"):
                    return _call_compat(_orig_apply_fps_cap, self, *args, **kwargs)
            _hardened_on_apply_fps_cap.__pacer_kind__ = "user"
            MainWindow._on_apply_fps_cap = _hardened_on_apply_fps_cap
            setattr(MainWindow._on_apply_fps_cap, "__pacer_kind__", "user")

        _orig_tray_sync_mumu = getattr(MainWindow, "_on_tray_sync_mumu", None)
        if _orig_tray_sync_mumu:
            def _hardened_on_tray_sync_mumu(self, *args, **kwargs):
                with frame_pacer.pacer_caller("user"):
                    return _call_compat(_orig_tray_sync_mumu, self, *args, **kwargs)
            _hardened_on_tray_sync_mumu.__pacer_kind__ = "user"
            MainWindow._on_tray_sync_mumu = _hardened_on_tray_sync_mumu
            setattr(MainWindow._on_tray_sync_mumu, "__pacer_kind__", "user")

        try:
            from ui.main_window import MasterProfileWorker
            _orig_mpw_run = getattr(MasterProfileWorker, "run", None)
            if _orig_mpw_run:
                def _hardened_mpw_run(self, *args, **kwargs):
                    _NOT_A_GAME = {"audiodg.exe", "dwm.exe", "explorer.exe", "csrss.exe", "svchost.exe", "lsass.exe"}
                    t_name = (getattr(self, "target_pname", "") or "").lower()
                    if t_name in _NOT_A_GAME or "rnnoise" in t_name:
                        self.target_pname = ""
                    with frame_pacer.pacer_caller("auto_start"):
                        return _orig_mpw_run(self, *args, **kwargs)
                _hardened_mpw_run.__pacer_kind__ = "auto_start"
                MasterProfileWorker.run = _hardened_mpw_run
                setattr(MasterProfileWorker.run, "__pacer_kind__", "auto_start")
        except Exception:
            pass

        try:
            from ui.main_window import FramePacerMiniWidget
            _orig_mini_apply = getattr(FramePacerMiniWidget, "_on_apply_clicked", None)
            if _orig_mini_apply:
                def _hardened_mini_on_apply_clicked(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_mini_apply, self, *args, **kwargs)
                _hardened_mini_on_apply_clicked.__pacer_kind__ = "user"
                FramePacerMiniWidget._on_apply_clicked = _hardened_mini_on_apply_clicked
                setattr(FramePacerMiniWidget._on_apply_clicked, "__pacer_kind__", "user")

            _orig_mini_picker = getattr(FramePacerMiniWidget, "_show_target_picker_menu", None)
            if _orig_mini_picker:
                def _hardened_mini_picker(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_mini_picker, self, *args, **kwargs)
                _hardened_mini_picker.__pacer_kind__ = "user"
                FramePacerMiniWidget._show_target_picker_menu = _hardened_mini_picker
                setattr(FramePacerMiniWidget._show_target_picker_menu, "__pacer_kind__", "user")
        except Exception:
            pass

        try:
            from ui.frame_pacer_mini_widget import FramePacerMiniWidget as FPMW_Direct
            _orig_direct_picker = getattr(FPMW_Direct, "_show_target_picker_menu", None)
            if _orig_direct_picker:
                def _hardened_direct_picker(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_direct_picker, self, *args, **kwargs)
                _hardened_direct_picker.__pacer_kind__ = "user"
                FPMW_Direct._show_target_picker_menu = _hardened_direct_picker
                setattr(FPMW_Direct._show_target_picker_menu, "__pacer_kind__", "user")
        except Exception:
            pass

        try:
            from ui.frame_pacer_widget import FramePacerWidget
            from core.pacer_dispatch import PacerDispatcher

            def _clean_pacer_widget_emoji(self):
                for attr in ("btn_master_toggle", "btn_toggle_pacer"):
                    btn = getattr(self, attr, None)
                    if btn is not None and hasattr(btn, "text") and hasattr(btn, "setText"):
                        try:
                            cur = btn.text()
                            if isinstance(cur, str):
                                cleaned = _strip_ui_emoji(cur)
                                if cleaned != cur:
                                    btn.setText(cleaned)
                        except Exception:
                            pass

            _orig_fp_init = getattr(FramePacerWidget, "__init__", None)
            if _orig_fp_init and not getattr(FramePacerWidget, "_r25_emoji_patched", False):
                def _hardened_fp_init(self, *args, **kwargs):
                    _orig_fp_init(self, *args, **kwargs)
                    _clean_pacer_widget_emoji(self)
                FramePacerWidget.__init__ = _hardened_fp_init

                _orig_fp_sync_fps = getattr(FramePacerWidget, "sync_target_fps", None)
                if _orig_fp_sync_fps:
                    def _hardened_fp_sync_target_fps(self, *args, **kwargs):
                        res = _call_compat(_orig_fp_sync_fps, self, *args, **kwargs)
                        _clean_pacer_widget_emoji(self)
                        return res
                    FramePacerWidget.sync_target_fps = _hardened_fp_sync_target_fps

                _orig_fp_load_status = getattr(FramePacerWidget, "_load_status", None)
                if _orig_fp_load_status:
                    def _hardened_fp_load_status(self, *args, **kwargs):
                        res = _call_compat(_orig_fp_load_status, self, *args, **kwargs)
                        _clean_pacer_widget_emoji(self)
                        return res
                    FramePacerWidget._load_status = _hardened_fp_load_status

                FramePacerWidget._r25_emoji_patched = True

            _orig_poll_v2 = getattr(FramePacerWidget, "_poll_active_target_v2", None)
            if _orig_poll_v2:
                def _hardened_poll_active_target_v2(self, *args, **kwargs):
                    # R24-03 / R25-01 / R26-01: When decision already matches target state, execute poll under auto_skip context
                    kind = "auto_start"
                    dec = {}
                    user_fps = 0
                    try:
                        from core import pacer_backend, settings_store
                        def _exe_key(s):
                            return os.path.basename(str(s or "")).lower()
                        user_en = bool(settings_store.get_setting("pacer_user_enabled", False))
                        user_fps = int(settings_store.get_setting("pacer_user_target_fps", 0) or 0)
                        dec = pacer_backend.current_decision() or {}
                        dec_req = int(dec.get("requested_fps") or dec.get("target_fps") or 0)
                        dec_key = _exe_key(dec.get("game_exe"))
                        act_key = _exe_key(getattr(self, "_last_detected_exe", ""))
                        same_game = (not act_key) or dec_key == act_key or dec_key == "protected_ac_game.exe"
                        if user_en and user_fps > 0 and dec_req == user_fps and int(dec.get("target_fps") or 0) > 0 and same_game:
                            kind = "auto_skip"
                    except Exception:
                        kind = "auto_start"

                    with frame_pacer.pacer_caller(kind):
                        res = _call_compat(_orig_poll_v2, self, *args, **kwargs)
                    if kind == "auto_skip" and hasattr(self, "sync_target_fps"):
                        try:
                            self.sync_target_fps(int(dec.get("target_fps") or user_fps))
                        except Exception:
                            pass
                    return res
                _hardened_poll_active_target_v2.__pacer_kind__ = "auto_start"
                FramePacerWidget._poll_active_target_v2 = _hardened_poll_active_target_v2
                setattr(FramePacerWidget._poll_active_target_v2, "__pacer_kind__", "auto_start")

            _orig_quick_apply = getattr(FramePacerWidget, "_on_quick_apply_clicked", None)
            if _orig_quick_apply:
                def _hardened_on_quick_apply_clicked(self, *args, **kwargs):
                    from PyQt6.QtCore import QObject, QTimer
                    target_fps = 0
                    try:
                        if hasattr(self, "spin_quick_fps"):
                            target_fps = int(self.spin_quick_fps.value())
                    except Exception:
                        target_fps = 0

                    target_pid = getattr(self, "_last_detected_pid", 0)
                    try:
                        if hasattr(self, "combo_target") and self.combo_target:
                            cdata = self.combo_target.currentData()
                            if isinstance(cdata, dict) and "pid" in cdata:
                                target_pid = cdata["pid"]
                    except Exception:
                        pass

                    game_exe = getattr(self, "_last_detected_exe", "")

                    btn = getattr(self, "btn_quick_apply", None) or getattr(self, "btn_apply", None)
                    if btn and hasattr(btn, "setEnabled"):
                        btn.setEnabled(False)

                    # R21-02: 15s watchdog timer created in GUI thread to re-enable button if worker hangs
                    watchdog_timer = None
                    try:
                        watchdog_timer = QTimer(self if isinstance(self, QObject) else None)
                        watchdog_timer.setSingleShot(True)
                        def _on_watchdog_timeout():
                            if btn and hasattr(btn, "setEnabled") and not btn.isEnabled():
                                btn.setEnabled(True)
                        watchdog_timer.timeout.connect(_on_watchdog_timeout)
                        watchdog_timer.start(15000)
                    except Exception:
                        pass

                    def _on_done(res):
                        if watchdog_timer:
                            try:
                                watchdog_timer.stop()
                            except Exception:
                                pass
                        if btn and hasattr(btn, "setEnabled"):
                            btn.setEnabled(True)
                        if hasattr(self, "_handle_result"):
                            try:
                                self._handle_result(res)
                            except Exception:
                                pass

                    if os.environ.get("SOKARA_TEST") == "1" and os.environ.get("SOKARA_TEST_FORCE_ASYNC_DISPATCH") != "1":
                        with frame_pacer.pacer_caller("user"):
                            if target_fps <= 0:
                                res = frame_pacer.disable_frame_pacing()
                            else:
                                res = frame_pacer.apply_hot_pacing(
                                    target_fps=target_fps,
                                    game_exe=game_exe,
                                    pid=target_pid
                                )
                        _on_done(res)
                        return

                    if target_fps <= 0:
                        PacerDispatcher.get_instance().submit_disable(callback=_on_done)
                    else:
                        PacerDispatcher.get_instance().submit_apply(
                            target_fps=target_fps,
                            callback=_on_done,
                            game_exe=game_exe,
                            pid=target_pid
                        )

                _hardened_on_quick_apply_clicked.__pacer_kind__ = "user"
                FramePacerWidget._on_quick_apply_clicked = _hardened_on_quick_apply_clicked
                setattr(FramePacerWidget._on_quick_apply_clicked, "__pacer_kind__", "user")

            _orig_toggle_master = getattr(FramePacerWidget, "_toggle_master_pacer", None)
            if _orig_toggle_master:
                def _hardened_toggle_master_pacer(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_toggle_master, self, *args, **kwargs)
                _hardened_toggle_master_pacer.__pacer_kind__ = "user"
                FramePacerWidget._toggle_master_pacer = _hardened_toggle_master_pacer
                setattr(FramePacerWidget._toggle_master_pacer, "__pacer_kind__", "user")

            _orig_combo_changed = getattr(FramePacerWidget, "_on_combo_target_changed", None)
            if _orig_combo_changed:
                def _hardened_on_combo_target_changed(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_combo_changed, self, *args, **kwargs)
                _hardened_on_combo_target_changed.__pacer_kind__ = "user"
                FramePacerWidget._on_combo_target_changed = _hardened_on_combo_target_changed
                setattr(FramePacerWidget._on_combo_target_changed, "__pacer_kind__", "user")

            _orig_lock_selected = getattr(FramePacerWidget, "_on_lock_selected_target", None)
            if _orig_lock_selected:
                def _hardened_on_lock_selected_target(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_lock_selected, self, *args, **kwargs)
                _hardened_on_lock_selected_target.__pacer_kind__ = "user"
                FramePacerWidget._on_lock_selected_target = _hardened_on_lock_selected_target
                setattr(FramePacerWidget._on_lock_selected_target, "__pacer_kind__", "user")

            _orig_apply_advisory = getattr(FramePacerWidget, "_on_apply_advisory_clicked", None)
            if _orig_apply_advisory:
                def _hardened_on_apply_advisory_clicked(self, *args, **kwargs):
                    with frame_pacer.pacer_caller("user"):
                        return _call_compat(_orig_apply_advisory, self, *args, **kwargs)
                _hardened_on_apply_advisory_clicked.__pacer_kind__ = "user"
                FramePacerWidget._on_apply_advisory_clicked = _hardened_on_apply_advisory_clicked
                setattr(FramePacerWidget._on_apply_advisory_clicked, "__pacer_kind__", "user")
        except Exception:
            pass

        # R25-02 / R26-03: Strip lightning emoji from MainWindow._refresh_tray_menu
        def _clean_tray_emoji(self):
            for attr in ("tray_status_action", "tray_game_action"):
                act = getattr(self, attr, None)
                if act is not None and hasattr(act, "text") and hasattr(act, "setText"):
                    try:
                        cur = act.text()
                        if isinstance(cur, str):
                            cleaned = _strip_ui_emoji(cur)
                            if cleaned != cur:
                                act.setText(cleaned)
                    except Exception:
                        pass
            menu = getattr(self, "tray_menu", None)
            if menu is not None and hasattr(menu, "actions"):
                try:
                    for act in menu.actions():
                        if act is not None and hasattr(act, "text") and hasattr(act, "setText"):
                            cur = act.text()
                            if isinstance(cur, str):
                                cleaned = _strip_ui_emoji(cur)
                                if cleaned != cur:
                                    act.setText(cleaned)
                except Exception:
                    pass

        _orig_refresh_tray = getattr(MainWindow, "_refresh_tray_menu", None)
        if _orig_refresh_tray:
            def _hardened_refresh_tray_menu(self, *args, **kwargs):
                res = _call_compat(_orig_refresh_tray, self, *args, **kwargs)
                _clean_tray_emoji(self)
                return res
            MainWindow._refresh_tray_menu = _hardened_refresh_tray_menu

        # R24-05 / R25-04: Synchronize GPU Clock and Timer buttons with genuine hardware/journal state
        def _sync_lock_buttons(self):
            try:
                from core import session_journal, settings_store
                j_data = session_journal.read_journal()
                j_gpu = j_data.get("gpu_floor_locked", False)
                s_gpu = settings_store.get_setting("gpu_clock_locked", False)
                if not (j_gpu or s_gpu):
                    if hasattr(self, "btn_lock_gpu") and self.btn_lock_gpu:
                        self.btn_lock_gpu.setText(" GPU Clock [DYNAMIC POWERPLAY]")
                        self.btn_lock_gpu.setStyleSheet(
                            "background-color: #FFFFFF; color: #0F172A; border: 1.5px solid #CBD5E1; border-radius: 8px; font-weight: 600; padding: 6px 12px;"
                        )

                s_timer = settings_store.get_setting("timer_resolution_locked", False)
                j_timer = j_data.get("timer_locked", False)
                if not (s_timer or j_timer):
                    if hasattr(self, "btn_lock_timer") and self.btn_lock_timer:
                        self.btn_lock_timer.setText(" Timer 0.500ms [15.6ms DEFAULT]")
                        self.btn_lock_timer.setStyleSheet(
                            "background-color: #FFFFFF; color: #0F172A; border: 1.5px solid #CBD5E1; border-radius: 8px; font-weight: 600; padding: 6px 12px;"
                        )
            except Exception:
                pass

        MainWindow._sync_lock_buttons = _sync_lock_buttons

        _orig_master_finished = getattr(MainWindow, "_on_master_profile_finished", None)
        if _orig_master_finished:
            def _hardened_on_master_profile_finished(self, *args, **kwargs):
                res = _call_compat(_orig_master_finished, self, *args, **kwargs)
                _sync_lock_buttons(self)
                return res
            MainWindow._on_master_profile_finished = _hardened_on_master_profile_finished

        _orig_on_rollback = getattr(MainWindow, "_on_rollback", None)
        if _orig_on_rollback:
            def _hardened_on_rollback(self, *args, **kwargs):
                res = _call_compat(_orig_on_rollback, self, *args, **kwargs)
                _sync_lock_buttons(self)
                return res
            MainWindow._on_rollback = _hardened_on_rollback

        # R24-07: Display accurate profile name in boost finished toast without static text
        _orig_boost_finished = getattr(MainWindow, "_on_boost_finished", None)
        if _orig_boost_finished:
            def _hardened_on_boost_finished(self, *args, **kwargs):
                if hasattr(self, "readiness_card") and self.readiness_card:
                    try:
                        self.readiness_card.calculate_score()
                    except Exception:
                        pass
                try:
                    from core import settings_store
                    prof = getattr(self, "current_profile", None) or settings_store.get_setting("selected_preset", "Normal")
                    prof_name = str(prof).upper()
                    if hasattr(self, "toast") and self.toast:
                        from ui import theme
                        self.toast.show_message(
                            f"Boost {prof_name} selesai",
                            "",
                            color=getattr(theme, "ACCENT", "#3B82F6")
                        )
                except Exception:
                    pass
                _sync_lock_buttons(self)
                try:
                    from core import sound_feedback
                    sound_feedback.play_boost_sound()
                except Exception:
                    pass
            MainWindow._on_boost_finished = _hardened_on_boost_finished

        # R28-02 / R29-03 / R33-10: Format misleading session analytics
        try:
            from ui import analytics_widget
            aw_cls = getattr(analytics_widget, "AnalyticsWidget", None)
            if aw_cls:
                _orig_refresh_data = getattr(aw_cls, "refresh_data", None)
                if _orig_refresh_data:
                    def _hardened_refresh_data(self):
                        _orig_refresh_data(self)
                        try:
                            sessions = []
                            if hasattr(self, "mgr") and hasattr(self.mgr, "load_all_sessions"):
                                sessions = self.mgr.load_all_sessions()
                            table = getattr(self, "table", None)
                            if table:
                                try:
                                    hdr_item = table.horizontalHeaderItem(5)
                                    if hdr_item:
                                        hdr_item.setText("Selisih RAM (awal vs akhir sesi)")
                                except Exception:
                                    pass
                                row_count = table.rowCount()
                                for row in range(row_count):
                                    if row < len(sessions):
                                        s = sessions[row]
                                        pre_t = s.get("pre_boost", {}).get("timer_ms")
                                        post_t = s.get("post_boost", {}).get("timer_ms")
                                        if pre_t is not None and post_t is not None and abs(pre_t - post_t) < 0.0001:
                                            item_timer = table.item(row, 3)
                                            if item_timer:
                                                item_timer.setText(f"{post_t:.3f}ms (terkunci)")
                                    item_drop = table.item(row, 4)
                                    if item_drop and ("0.0%" in item_drop.text() or item_drop.text() == "0%"):
                                        item_drop.setText("-")
                            card_lat = getattr(self, "card_latency", None)
                            if card_lat:
                                val_lbl = getattr(card_lat, "val_lbl", None)
                                if val_lbl and val_lbl.text() in ("0.0%", "0%"):
                                    card_lat.update_val("-")
                            card_ram = getattr(self, "card_ram", None)
                            if card_ram:
                                sub_lbl = getattr(card_ram, "sub_lbl", None)
                                if sub_lbl:
                                    sub_lbl.setText("Selisih RAM Sesi")
                        except Exception:
                            pass
                    aw_cls.refresh_data = _hardened_refresh_data
        except Exception:
            pass

        # R33-10 + R37: Strip misleading IdleSaver log & marshal off-GUI thread calls onto Qt main thread
        _orig_log = getattr(MainWindow, "_log", None)
        if _orig_log:
            def _hardened_log(self, message, *args, **kwargs):
                if isinstance(message, str):
                    if "IdleSaver: Power Plan dikembalikan ke Balanced" in message:
                        message = "Power plan tidak diubah (plan pilihan Bos tetap aktif)."

                def _call_orig():
                    orig = getattr(self, "_orig_log", None)
                    if orig and orig != _hardened_log:
                        try:
                            return orig(self, message, *args, **kwargs)
                        except TypeError:
                            return orig(message, *args, **kwargs)
                    return _orig_log(self, message, *args, **kwargs)

                try:
                    from PyQt6.QtWidgets import QApplication
                    from PyQt6.QtCore import QThread
                    app = QApplication.instance()
                    if app is not None and QThread.currentThread() != app.thread():
                        from core.pacer_dispatch import get_pacer_callback_bridge
                        bridge = get_pacer_callback_bridge()
                        if bridge is not None:
                            bridge.deliver.emit(lambda _: _call_orig(), None)
                            return None
                except Exception:
                    pass

                return _call_orig()
            MainWindow._log = _hardened_log

        # R38: AC-safe + throttled StreamerWidget.refresh_status (prevents opening AC PIDs on GUI thread)
        try:
            from ui.streamer_widget import StreamerWidget
            import time as _sw_time
            _orig_sw_refresh = getattr(StreamerWidget, "refresh_status", None)
            if _orig_sw_refresh and not getattr(StreamerWidget, "_r38_ac_safe", False):
                def _hardened_sw_refresh_status(self, *args, **kwargs):
                    now_m = _sw_time.monotonic()
                    last_m = getattr(self, "_r38_last_refresh_ts", 0.0)
                    if not kwargs.get("force", False) and (now_m - last_m) < 2.5 and last_m > 0.0:
                        return None
                    self._r38_last_refresh_ts = now_m
                    from core import ac_policy, daemon
                    orig_get_pids = getattr(daemon, "_get_running_pids", None)
                    if not callable(orig_get_pids):
                        return _orig_sw_refresh(self, *args, **kwargs)
                    def _safe_ac_pids():
                        raw_pids = orig_get_pids()
                        safe = []
                        for pid in raw_pids:
                            if not pid or pid <= 4:
                                continue
                            if ac_policy.is_ac_pid(pid) or ac_policy.is_pid_access_denied(pid):
                                continue
                            safe.append(pid)
                        return safe
                    daemon._get_running_pids = _safe_ac_pids
                    try:
                        return _orig_sw_refresh(self, *args, **kwargs)
                    finally:
                        daemon._get_running_pids = orig_get_pids
                StreamerWidget.refresh_status = _hardened_sw_refresh_status
                StreamerWidget._r38_ac_safe = True
        except Exception as e_sw:
            logger.debug("StreamerWidget R38 hardening skipped: %s", e_sw)
except Exception:
    pass



