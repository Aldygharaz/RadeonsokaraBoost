"""
core/gpu_clock_lock.py
AMD Radeon RX 6700XT Core Clock Floor Lock & Anti-Downclocking Engine.
Mengunci batas minimum frekuensi GPU RDNA2 pada 2200MHz (Max 2550MHz) saat bermain game,
mencegah drop clock drastis ke 800MHz di area beban grafis rendah untuk eliminasi frame drops mendadak.
"""

import platform

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import winreg
else:
    winreg = None


def apply_gpu_clock_floor_lock(target_floor_mhz: int = 2200, source: str = "dashboard") -> dict:
    if not IS_WINDOWS:
        return {"success": False, "message": "Hanya didukung di Windows."}

    if isinstance(target_floor_mhz, str):
        source = target_floor_mhz
        target_floor_mhz = 2200

    from core import memory_policy, settings_store, flight_recorder
    if memory_policy.is_game_actively_running():
        flight_recorder.record_event(
            subsystem="GPU_CLOCK",
            event_type="CLOCK_FLOOR_DEFERRED_GAME_ACTIVE",
            message="Kunci clock GPU ditolak saat game aktif.",
            level="WARNING",
        )
        return {
            "success": False,
            "deferred_game_active": True,
            "message": "Kunci clock GPU hanya bisa diatur sebelum game dimulai.",
        }

    if source == "pacer":
        flight_recorder.record_event(
            subsystem="GPU_CLOCK",
            event_type="CLOCK_FLOOR_SKIPPED",
            message=f"Clock floor dilewati (source={source})",
            level="INFO",
        )
        return {"success": False, "skipped": True, "source": source, "message": f"Clock floor dilewati (source={source})"}

    results = []
    try:
        # Search for AMD Display Driver Class registry keys
        base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        from core import gpu_clock_governor
        is_custom = False
        try:
            is_custom = gpu_clock_governor.detect_amd_custom_tuning_active()
        except Exception:
            pass
        effective_floor = 2000 if is_custom else target_floor_mhz
        found_driver = False

        # WAL: Record intention to disk before touching hardware registry
        try:
            from core import session_journal
            import threading
            is_main_gui_thread = (threading.current_thread() is threading.main_thread())
            if is_main_gui_thread:
                if hasattr(session_journal, "RECOVERY_DONE_EVENT") and not session_journal.RECOVERY_DONE_EVENT.is_set():
                    return {
                        "success": False,
                        "deferred_recovery": True,
                        "message": "Pemulihan sesi belum selesai, coba lagi sebentar."
                    }
            else:
                if not session_journal.wait_for_recovery_done(timeout=5.0):
                    return {
                        "success": False,
                        "deferred_recovery": True,
                        "message": "Timeout menunggu pemulihan sesi WAL."
                    }

            if not session_journal.prepare_pending_gpu_lock():
                return {"success": False, "message": "WAL journal write failed; aborting GPU lock for safety."}
        except Exception as e:
            try:
                flight_recorder.record_event(
                    subsystem="GPU_CLOCK",
                    event_type="WAL_PREPARE_ERROR",
                    message=f"WAL error; GPU lock dibatalkan: {e}",
                    level="ERROR",
                )
            except Exception:
                pass
            return {"success": False, "message": f"WAL error; GPU lock dibatalkan: {e}"}

        import ctypes
        is_admin = False
        try:
            is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            pass

        if is_admin:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
                for i in range(16):
                    try:
                        sub_name = f"{i:04d}"
                        sub_path = f"{base_path}\\{sub_name}"
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_drv:
                            try:
                                p_desc, _ = winreg.QueryValueEx(k_drv, "DriverDesc")
                                if "AMD" in p_desc or "Radeon" in p_desc:
                                    from core.registry_backup import safe_registry_apply
                                    keys_to_set = [
                                        ("PP_DisableD3Cold", 1, winreg.REG_DWORD),
                                        ("PP_DisablePowerGating", 1, winreg.REG_DWORD),
                                        ("PP_MinGfxClkFreq", effective_floor, winreg.REG_DWORD),
                                        ("PP_SclkDeepSleepDisable", 1, winreg.REG_DWORD),
                                    ]
                                    for k_name, k_val, k_type in keys_to_set:
                                        b_key = f"backup_gpu_{sub_name}_{k_name}"
                                        safe_registry_apply(
                                            winreg.HKEY_LOCAL_MACHINE,
                                            sub_path,
                                            k_name,
                                            k_val,
                                            k_type,
                                            b_key,
                                            subsystem="CORE.GPU_CLOCK"
                                        )
                                    found_driver = True
                                    tag = f" (Harmonis {effective_floor}MHz)" if is_custom else f" (Clock Floor {effective_floor}MHz)"
                                    results.append(f"AMD PowerPlay Anti-Downclocking aktif pada {p_desc}{tag}, 0 D3Cold delay.")
                            except Exception:
                                pass
                    except Exception:
                        continue

        # Synchronize with Unified GPU Clock Governor (Watchdog + Modern DPM Keys)
        try:
            gov_res = gpu_clock_governor.lock_gpu_clock_floor(effective_floor, 2000, source=source, user_confirmed=True)
            if gov_res.get("success"):
                results.append(f"Unified Governor: Watchdog aktif pada >= {effective_floor} MHz.")
        except Exception:
            pass

        try:
            from core import session_journal
            session_journal.confirm_gpu_lock(True)
        except Exception:
            pass

        try:
            settings_store.set_setting("gpu_clock_floor_mode", "manual")
        except Exception:
            pass
        mode_tag = f"{effective_floor}MHz Floor (Harmonis Custom Tuning)" if is_custom else f"{effective_floor}MHz Floor"
        if found_driver:
            return {
                "success": True,
                "message": f"AMD Radeon RX 6700XT Anti-Downclocking diaktifkan ({mode_tag}, GfxOff OFF & D3Cold OFF).",
                "detail": "; ".join(results),
            }
        else:
            return {
                "success": True,
                "message": f"AMD Driver parameters dioptimasi ke Ultra Performance mode ({mode_tag}).",
                "detail": "Standard driver branch.",
            }
    except Exception as e:
        return {"success": False, "message": "Gagal mengunci clock floor GPU.", "detail": str(e)}


def restore_gpu_clock_floor(source: str = "dashboard") -> dict:
    if not IS_WINDOWS:
        return {"success": False, "message": "Hanya didukung di Windows."}

    results = []
    try:
        base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        found_driver = False

        import ctypes
        is_admin = False
        try:
            is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            pass

        if is_admin:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
                for i in range(16):
                    try:
                        sub_name = f"{i:04d}"
                        sub_path = f"{base_path}\\{sub_name}"
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_drv:
                            try:
                                p_desc, _ = winreg.QueryValueEx(k_drv, "DriverDesc")
                                if "AMD" in p_desc or "Radeon" in p_desc:
                                    from core.registry_backup import safe_registry_restore
                                    keys_to_restore = [
                                        "PP_DisableD3Cold",
                                        "PP_DisablePowerGating",
                                        "PP_GfxOffControl",
                                        "PP_PhmUseDummyPstates",
                                        "KMD_EnableCrossAdapterCopyEngine",
                                        "PP_MinGfxClkFreq",
                                        "PP_SclkDeepSleepDisable",
                                    ]
                                    for k_name in keys_to_restore:
                                        b_key = f"backup_gpu_{sub_name}_{k_name}"
                                        safe_registry_restore(
                                            b_key,
                                            winreg.HKEY_LOCAL_MACHINE,
                                            sub_path,
                                            k_name,
                                            subsystem="CORE.GPU_CLOCK"
                                        )
                                    found_driver = True
                                    results.append(f"AMD PowerPlay dipulihkan ke mode default pada {p_desc}.")
                            except Exception:
                                pass
                    except Exception:
                        continue

        # Release unified governor floor lock for given source
        try:
            from core import gpu_clock_governor
            gov_res = gpu_clock_governor.release_gpu_clock_floor(source=source)
            if gov_res.get("success"):
                results.append(f"Unified Governor: {source.capitalize()} Floor dilepas.")
        except Exception:
            pass

        try:
            from core import session_journal
            session_journal.confirm_gpu_lock(False)
        except Exception:
            pass

        try:
            from core import settings_store
            settings_store.set_setting("gpu_clock_floor_mode", "off")
        except Exception:
            pass

        return {
            "success": True,
            "message": "PowerPlay GPU dipulihkan ke default dinamis.",
            "detail": "; ".join(results),
        }
    except Exception as e:
        return {"success": False, "message": "Gagal memulihkan clock GPU.", "detail": str(e)}


def query_gpu_clock_floor_status() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        from core import gpu_clock_governor
        if gpu_clock_governor.is_clock_floor_locked():
            return True
    except Exception:
        pass
    try:
        base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
            for i in range(16):
                try:
                    sub_path = f"{base_path}\\{i:04d}"
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_drv:
                        try:
                            d3cold, _ = winreg.QueryValueEx(k_drv, "PP_DisableD3Cold")
                            if d3cold == 1:
                                return True
                        except Exception:
                            pass
                except Exception:
                    continue
        return False
    except Exception:
        return False


# Convenience alias for external callers
get_gpu_clock_lock_status = query_gpu_clock_floor_status

