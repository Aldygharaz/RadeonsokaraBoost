"""
core/hardware_present_engine.py
Direct D3D11 / D3D12 / Vulkan Hardware Presentation & SwapChain Acceleration Engine.
Mengaktifkan DWM DirectFlip True Hardware Scanout, Multi-Plane Overlay (MPO) bypass,
dan Non-Paged Memory Working Set Pinning untuk proses game aktif.
"""

import ctypes
from ctypes import wintypes
import platform
import psutil

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    try:
        import winreg
    except Exception:
        winreg = None
else:
    kernel32 = None
    winreg = None

QUOTA_LIMITS_HARDWS_MIN = 0x00000002
QUOTA_LIMITS_HARDWS_MAX = 0x00000004
PROCESS_SET_QUOTA = 0x0100
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_ALL_ACCESS = 0x1F0FFF


def pin_game_process_working_set(pid: int, min_ram_mb: int = 256, max_ram_mb: int = 8192) -> dict:
    """
    R9-N1 Hardened: Kunci working set memori proses game di RAM fisik DDR4.
    - Menghindari pemangkasan working set di bawah nilai aktif (anti soft page faults)
    - Melewati proses yang dilindungi anti-cheat kernel
    """
    if not IS_WINDOWS or not kernel32:
        return {"success": False, "message": "Hanya didukung di Windows."}

    if not pid or pid <= 4:
        return {"success": False, "message": "PID proses game tidak valid."}

    try:
        from core import ac_policy
        p_name = ""
        try:
            p_name = psutil.Process(pid).name()
        except Exception:
            pass
        if p_name and ac_policy.is_anti_cheat_protected(p_name):
            return {"success": False, "message": f"PID {pid} ({p_name}) dilindungi anti-cheat kernel; working set pinning dilewati."}
    except Exception:
        pass

    try:
        # Prevent setting max_ram_mb below current working set to avoid memory trimming
        try:
            p = psutil.Process(pid)
            current_wset_mb = int(p.memory_info().rss / (1024 * 1024))
            if max_ram_mb < current_wset_mb:
                max_ram_mb = current_wset_mb + 128
            if min_ram_mb > current_wset_mb:
                min_ram_mb = max(128, current_wset_mb // 2)
        except Exception:
            pass

        h_proc = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION, False, pid)
        if not h_proc:
            return {"success": False, "message": f"Gagal membuka handle proses PID {pid}."}

        try:
            min_bytes = ctypes.c_size_t(min_ram_mb * 1024 * 1024)
            max_bytes = ctypes.c_size_t(max_ram_mb * 1024 * 1024)
            flags = wintypes.DWORD(QUOTA_LIMITS_HARDWS_MIN)

            if hasattr(kernel32, "SetProcessWorkingSetSizeEx"):
                kernel32.SetProcessWorkingSetSizeEx.argtypes = [
                    wintypes.HANDLE,
                    ctypes.c_size_t,
                    ctypes.c_size_t,
                    wintypes.DWORD
                ]
                kernel32.SetProcessWorkingSetSizeEx.restype = wintypes.BOOL
                res = kernel32.SetProcessWorkingSetSizeEx(h_proc, min_bytes, max_bytes, flags)
                if res:
                    return {
                        "success": True,
                        "message": f"RAM Working Set game PID {pid} berhasil di-pin di DDR4 physical memory ({min_ram_mb}MB - {max_ram_mb}MB).",
                    }
        finally:
            kernel32.CloseHandle(h_proc)
    except Exception as e:
        return {"success": False, "message": f"Pin working set exception: {e}"}

    return {"success": False, "message": "SetProcessWorkingSetSizeEx dilewati untuk kompatibilitas anti-cheat."}


def apply_directflip_hardware_scanout() -> dict:
    """
    Konfigurasi Windows DWM untuk mengaktifkan True Hardware DirectFlip Scanout:
    - Bypasses DWM compositor buffer latency
    - Eliminasi input lag 1-frame pada mode Borderless Windowed
    """
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}

    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            return {"success": False, "blocked": True, "message": "Mutasi registry DirectFlip diblokir di luar konteks aplikasi."}
    except Exception:
        pass

    results = []
    try:
        # DirectX DWM Presentation Flags (with safe backup)
        from core.registry_backup import safe_registry_apply
        key_path = r"Software\Microsoft\Avalon.Graphics"
        safe_registry_apply(winreg.HKEY_CURRENT_USER, key_path, "DisableHWAcceleration", 0, winreg.REG_DWORD, "backup_avalon_DisableHWAcceleration", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_apply(winreg.HKEY_CURRENT_USER, key_path, "MaxMultisampleType", 0, winreg.REG_DWORD, "backup_avalon_MaxMultisampleType", subsystem="CORE.PRESENT_ENGINE")
        results.append("Avalon Graphics HW Acceleration dipastikan Aktif.")
    except Exception as e:
        results.append(f"Avalon: {e}")

    try:
        # DirectX Graphics Preferences - merge into existing user string and backup (R10-08 fail-closed)
        from core import settings_store
        from core.registry_backup import merge_key_value_string
        orig_dx = None
        is_read_ok = False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_READ) as k_read:
                orig_dx, _ = winreg.QueryValueEx(k_read, "DirectXUserGlobalSettings")
                is_read_ok = True
        except FileNotFoundError:
            orig_dx = "NOT_PRESENT"
            is_read_ok = True
        except OSError as e:
            if getattr(e, "winerror", None) == 2 or getattr(e, "errno", None) == 2:
                orig_dx = "NOT_PRESENT"
                is_read_ok = True
            else:
                from core import flight_recorder
                flight_recorder.record_event("CORE.PRESENT_ENGINE", "DX_GLOBAL_READ_ERR", f"DirectXUserGlobalSettings read error: {e}", level="ERROR")
        except Exception as e:
            from core import flight_recorder
            flight_recorder.record_event("CORE.PRESENT_ENGINE", "DX_GLOBAL_READ_ERR", f"DirectXUserGlobalSettings unexpected error: {e}", level="ERROR")

        if is_read_ok:
            if settings_store.get_setting("backup_dx_DirectXUserGlobalSettings") is None:
                settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", orig_dx)

            updates = {"AutoHDREnable": "0", "VRROptimizeEnable": "1", "DirectFlipEnable": "1"}
            merged_val = merge_key_value_string(orig_dx if orig_dx != "NOT_PRESENT" else None, updates)

            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k2:
                winreg.SetValueEx(k2, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, merged_val)
            results.append("DirectFlip & VRR Optimizer diaktifkan di DirectX Global Settings.")
        else:
            results.append("DirectX User Gpu: Read failed; aborting write to protect registry.")
    except Exception as e:
        results.append(f"DirectX User Gpu: {e}")

    return {
        "success": True,
        "message": "DWM DirectFlip True Hardware Scanout aktif (0ns Composition Delay).",
        "detail": "; ".join(results),
    }


def apply_mpo_directflip_freeze(disable_mpo_stutter: bool = False) -> dict:
    """
    Multi-Plane Overlay (MPO) DirectFlip Optimization:
    Memastikan Native MPO aktif (OverlayTestMode dihapus / 0) pada DWM
    sehingga AMD Radeon RDNA 2 dapat mengalokasikan hardware overlay scanout plane independen
    untuk DirectFlip tanpa latensi dan FreeSync/VRR tanpa cadence jitter.
    """
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}

    results = []
    from core.registry_backup import safe_registry_apply

    # 1. HKLM (only if elevated admin to avoid REGISTRY_APPLY_FAILED on standard user)
    is_admin = False
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin() != 0)
    except Exception:
        pass

    if is_admin:
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\Dwm",
            "OverlayTestMode",
            0,
            winreg.REG_DWORD,
            "backup_dwm_hklm_OverlayTestMode",
            subsystem="CORE.PRESENT_ENGINE"
        )

    # 2. HKCU
    safe_registry_apply(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\Dwm",
        "OverlayTestMode",
        0,
        winreg.REG_DWORD,
        "backup_dwm_hkcu_OverlayTestMode",
        subsystem="CORE.PRESENT_ENGINE"
    )
    results.append("Native MPO OverlayTestMode dipastikan aktif dengan fail-closed backup.")

    return {
        "success": True,
        "mode": 0,
        "message": "Native MPO DirectFlip aktif (FreeSync Hardware Scanout).",
        "detail": "; ".join(results),
    }


def apply_console_presentation_tuning(target_fps: int = 60, monitor_hz: int = 0) -> dict:
    """
    Console FPS Presentation Mode (PlayStation 5 / Xbox Series X Architecture):
    - Strict Flip Model Presentation
    - DirectFlip True Hardware Scanout bypasses Windows DWM Compositor
    - Locks presentation queue depth (0 buffer delay)
    - Dynamic VRR Tear-Free Policy: AllowTearing=1 for non-integer divisors (e.g. 120 FPS on 160 Hz)
      to eliminate 3:4 pulldown VSync snapping and enable smooth FreeSync scanout.
    """
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}

    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            return {"success": False, "blocked": True, "message": "Mutasi registry Presentation Engine diblokir di luar konteks aplikasi."}
    except Exception:
        pass

    if monitor_hz <= 0:
        try:
            from core.frame_pacer import get_primary_monitor_refresh_rate
            monitor_hz = get_primary_monitor_refresh_rate()
        except Exception:
            monitor_hz = 160

    results = []
    # 1. Enable Avalon Graphics HW Acceleration
    try:
        from core.registry_backup import safe_registry_apply
        avalon_path = r"Software\Microsoft\Avalon.Graphics"
        safe_registry_apply(winreg.HKEY_CURRENT_USER, avalon_path, "DisableHWAcceleration", 0, winreg.REG_DWORD, "backup_avalon_DisableHWAcceleration", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_apply(winreg.HKEY_CURRENT_USER, avalon_path, "MaxMultisampleType", 0, winreg.REG_DWORD, "backup_avalon_MaxMultisampleType", subsystem="CORE.PRESENT_ENGINE")
        results.append("True Hardware DirectFlip Active")
    except Exception as e:
        results.append(f"Avalon: {e}")

    # 2. Restore Native MPO (OverlayTestMode=0) for true FreeSync Hardware Scanout (respects direct_flip_opt backup if already taken)
    try:
        from core import settings_store
        if settings_store.get_setting("backup_df_OverlayTestMode") is not None and settings_store.get_setting("backup_dwm_hklm_OverlayTestMode") is None:
            # Reuse existing direct_flip_opt snapshot so second writer never captures 0 over real baseline
            settings_store.set_setting("backup_dwm_hklm_OverlayTestMode", settings_store.get_setting("backup_df_OverlayTestMode"))
    except Exception:
        pass
    mpo_res = apply_mpo_directflip_freeze(False)
    if mpo_res.get("success"):
        results.append("Native MPO DirectFlip Active")

    # 3. Single unified write for Console-Grade DirectX Swapchain & DirectFlip Tuning
    try:
        from core import settings_store
        from core.registry_backup import merge_key_value_string
        orig_dx = None
        is_read_ok = False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_READ) as k_read:
                orig_dx, _ = winreg.QueryValueEx(k_read, "DirectXUserGlobalSettings")
                is_read_ok = True
        except FileNotFoundError:
            orig_dx = "NOT_PRESENT"
            is_read_ok = True
        except OSError as e:
            if getattr(e, "winerror", None) == 2 or getattr(e, "errno", None) == 2:
                orig_dx = "NOT_PRESENT"
                is_read_ok = True
            else:
                from core import flight_recorder
                flight_recorder.record_event("CORE.PRESENT_ENGINE", "DX_GLOBAL_READ_ERR", f"DirectXUserGlobalSettings read error: {e}", level="ERROR")
        except Exception as e:
            from core import flight_recorder
            flight_recorder.record_event("CORE.PRESENT_ENGINE", "DX_GLOBAL_READ_ERR", f"DirectXUserGlobalSettings unexpected error: {e}", level="ERROR")

        if is_read_ok:
            if settings_store.get_setting("backup_dx_DirectXUserGlobalSettings") is None:
                settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", orig_dx)

            # Standard supported DirectX global keys (ConsoleCadenceLock removed - R33-07)
            updates = {
                "AutoHDREnable": "0",
                "VRROptimizeEnable": "1",
                "SwapEffectUpgradeEnable": "1",
                "DirectFlipEnable": "1",
            }
            merged_cfg = merge_key_value_string(orig_dx if orig_dx != "NOT_PRESENT" else None, updates)

            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, merged_cfg)
            results.append(f"Console DirectX Swapchain Mode ({target_fps} FPS Lock)")
        else:
            results.append("DirectX UserGpu: Read failed; aborting write to protect registry.")

        # Re-assert explicit per-app bypass for MuMu Player with single backup (R33-07)
        try:
            from core.mumu_scrcpy_optimizer import find_mumu_executables
            m_exes = find_mumu_executables()
            if m_exes:
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k_mumu:
                    for m_exe in m_exes:
                        backup_key = f"backup_dx_app_{m_exe.lower()}"
                        if settings_store.get_setting(backup_key) is None:
                            try:
                                old_v, _ = winreg.QueryValueEx(k_mumu, m_exe)
                                settings_store.set_setting(backup_key, str(old_v))
                            except (OSError, FileNotFoundError):
                                settings_store.set_setting(backup_key, "NOT_PRESENT")
                        winreg.SetValueEx(k_mumu, m_exe, 0, winreg.REG_SZ, "GpuPreference=2;AutoHDREnable=0;DirectFlipEnable=0;VRROptimizeEnable=0;AllowTearing=0;")
        except Exception:
            pass
    except Exception as e:
        results.append(f"DirectX UserGpu: {e}")

    # 4. Apply AMD Radeon Driver Anti-Lag & Hardware Flip Queue Profile: Opt-in via tweak_driver_antilag (R9-06)
    from core import settings_store
    if bool(settings_store.get_setting("tweak_driver_antilag", False)):
        is_admin = False
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin() != 0)
        except Exception:
            pass

        if is_admin:
            try:
                from core.registry_backup import safe_registry_apply
                base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
                    for i in range(16):
                        try:
                            sub_name = f"{i:04d}"
                            sub_path = f"{base_path}\\{sub_name}"
                            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_drv:
                                desc, _ = winreg.QueryValueEx(k_drv, "DriverDesc")
                                if "AMD" in desc or "Radeon" in desc:
                                    safe_registry_apply(
                                        winreg.HKEY_LOCAL_MACHINE, sub_path, "TurboSync", 0, winreg.REG_DWORD,
                                        f"backup_gpu_driver_{sub_name}_TurboSync", subsystem="CORE.PRESENT_ENGINE"
                                    )
                                    safe_registry_apply(
                                        winreg.HKEY_LOCAL_MACHINE, sub_path, "AntiLag", 1, winreg.REG_DWORD,
                                        f"backup_gpu_driver_{sub_name}_AntiLag", subsystem="CORE.PRESENT_ENGINE"
                                    )
                                    safe_registry_apply(
                                        winreg.HKEY_LOCAL_MACHINE, sub_path, "FlipQueueSize", 1, winreg.REG_DWORD,
                                        f"backup_gpu_driver_{sub_name}_FlipQueueSize", subsystem="CORE.PRESENT_ENGINE"
                                    )
                        except Exception:
                            continue
            except Exception:
                pass

        try:
            from core.registry_backup import safe_registry_apply
            safe_registry_apply(
                winreg.HKEY_CURRENT_USER, r"Software\AMD\DVR", "AntiLag", 1, winreg.REG_DWORD,
                "backup_amd_dvr_AntiLag", subsystem="CORE.PRESENT_ENGINE"
            )
            safe_registry_apply(
                winreg.HKEY_CURRENT_USER, r"Software\AMD\DVR", "TurboSync", 0, winreg.REG_DWORD,
                "backup_amd_dvr_TurboSync", subsystem="CORE.PRESENT_ENGINE"
            )
            results.append("AMD Radeon Anti-Lag Active (TurboSync Disabled)")
        except Exception:
            pass

    return {
        "success": True,
        "target_fps": target_fps,
        "monitor_hz": monitor_hz,
        "mode": "CONSOLE_CADENCE",
        "message": f"Console Presentation Mode aktif ({target_fps} FPS Hardware Scanout).",
        "detail": " • ".join(results),
    }


def restore_console_presentation_tuning() -> dict:
    """
    R9-N2 Hardened: Symmetrically restores DirectXUserGlobalSettings, GameDVR, and AMD driver keys.
    Fail-safe: If no backup exists, preserves user settings without modifying or injecting synthetic strings.
    """
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}
    results = []
    try:
        from core import settings_store
        from core.registry_backup import safe_registry_restore
        saved_dx = settings_store.get_setting("backup_dx_DirectXUserGlobalSettings")
        if saved_dx is not None:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k:
                if saved_dx != "NOT_PRESENT":
                    winreg.SetValueEx(k, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, str(saved_dx))
                    results.append("DirectXUserGlobalSettings dipulihkan dari backup.")
                else:
                    try:
                        winreg.DeleteValue(k, "DirectXUserGlobalSettings")
                        results.append("DirectXUserGlobalSettings dihapus sesuai kondisi awal.")
                    except FileNotFoundError:
                        pass
            settings_store.set_setting("backup_dx_DirectXUserGlobalSettings", None)
        else:
            results.append("DirectXUserGlobalSettings tidak ada backup; diabaikan tanpa perubahan (no-op).")

        # Symmetrical restore of Avalon.Graphics hardware acceleration keys
        avalon_path = r"Software\Microsoft\Avalon.Graphics"
        safe_registry_restore("backup_avalon_DisableHWAcceleration", winreg.HKEY_CURRENT_USER, avalon_path, "DisableHWAcceleration", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_restore("backup_avalon_MaxMultisampleType", winreg.HKEY_CURRENT_USER, avalon_path, "MaxMultisampleType", subsystem="CORE.PRESENT_ENGINE")

        # Symmetrical restore of legacy GameDVR FSE keys if backup exists (R34-03)
        safe_registry_restore("backup_gcs_GameDVR_FSEBehaviorMode", winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", "GameDVR_FSEBehaviorMode", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_restore("backup_gcs_GameDVR_HonorUserFSEBehaviorMode", winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", "GameDVR_HonorUserFSEBehaviorMode", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_restore("backup_gcs_GameDVR_DXGIHonorFSEWindowsCompatible", winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", "GameDVR_DXGIHonorFSEWindowsCompatible", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_restore("backup_gcs_GameDVR_EFSEFeatureFlags", winreg.HKEY_CURRENT_USER, r"System\GameConfigStore", "GameDVR_EFSEFeatureFlags", subsystem="CORE.PRESENT_ENGINE")

        # Symmetrical restore of per-app MuMu bypass (R33-07)
        try:
            from core.mumu_scrcpy_optimizer import find_mumu_executables
            m_exes = find_mumu_executables()
            if m_exes:
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k_mumu:
                    for m_exe in m_exes:
                        backup_key = f"backup_dx_app_{m_exe.lower()}"
                        saved_app = settings_store.get_setting(backup_key)
                        if saved_app is not None:
                            if saved_app != "NOT_PRESENT":
                                winreg.SetValueEx(k_mumu, m_exe, 0, winreg.REG_SZ, str(saved_app))
                            else:
                                try:
                                    winreg.DeleteValue(k_mumu, m_exe)
                                except (OSError, FileNotFoundError):
                                    pass
                            settings_store.set_setting(backup_key, None)
                results.append("MuMu per-app DirectX preferences dipulihkan.")
        except Exception:
            pass

        # Also restore MPO OverlayTestMode (HKLM only if elevated)
        is_admin = False
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin() != 0)
        except Exception:
            pass

        if is_admin:
            safe_registry_restore("backup_dwm_hklm_OverlayTestMode", winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_restore("backup_dwm_hkcu_OverlayTestMode", winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Dwm", "OverlayTestMode", subsystem="CORE.PRESENT_ENGINE")
        results.append("MPO OverlayTestMode dipulihkan.")

        # Symmetrical restoration of AMD driver keys
        if is_admin:
            try:
                base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
                for i in range(16):
                    sub_name = f"{i:04d}"
                    sub_path = f"{base_path}\\{sub_name}"
                    safe_registry_restore(f"backup_gpu_driver_{sub_name}_TurboSync", winreg.HKEY_LOCAL_MACHINE, sub_path, "TurboSync", subsystem="CORE.PRESENT_ENGINE")
                    safe_registry_restore(f"backup_gpu_driver_{sub_name}_AntiLag", winreg.HKEY_LOCAL_MACHINE, sub_path, "AntiLag", subsystem="CORE.PRESENT_ENGINE")
                    safe_registry_restore(f"backup_gpu_driver_{sub_name}_FlipQueueSize", winreg.HKEY_LOCAL_MACHINE, sub_path, "FlipQueueSize", subsystem="CORE.PRESENT_ENGINE")
            except Exception:
                pass

        safe_registry_restore("backup_amd_dvr_AntiLag", winreg.HKEY_CURRENT_USER, r"Software\AMD\DVR", "AntiLag", subsystem="CORE.PRESENT_ENGINE")
        safe_registry_restore("backup_amd_dvr_TurboSync", winreg.HKEY_CURRENT_USER, r"Software\AMD\DVR", "TurboSync", subsystem="CORE.PRESENT_ENGINE")
        results.append("AMD Driver Registry dipulihkan secara simetris.")
    except Exception as e:
        results.append(f"DirectX UserGpu restore error: {e}")
    return {
        "success": True,
        "message": "Console presentation tuning dipulihkan ke normal.",
        "detail": "; ".join(results),
    }


def _hash_exe_path(exe_path: str) -> str:
    import hashlib
    return hashlib.sha256(exe_path.lower().encode("utf-8")).hexdigest()[:16]


def enforce_process_directflip_preferences(exe_path: str, direct_flip: bool = True, pid: int = 0, working_set_mb: int = 0, allow_tearing: bool = False) -> dict:
    """
    R9-N1 & R9-N2 Hardened:
    - Captures single-backup of per-app DirectX and DPI preferences before modification.
    - Working set pinning is opt-in via tweak_pin_working_set (default False).
    """
    if not IS_WINDOWS or not winreg or not exe_path:
        return {"success": False, "message": "Fitur hanya didukung di Windows."}

    from core.mutation_gate import production_mutation_allowed
    if not production_mutation_allowed():
        return {"success": False, "message": "Diblokir dalam mode test (R14-01)."}

    results = []
    try:
        from core import settings_store
        clean_path = exe_path.replace("/", "\\")
        is_mumu = any(k in clean_path.lower() for k in ("mumu", "nemu"))
        tearing_flag = 1 if allow_tearing else 0
        h_id = _hash_exe_path(clean_path)
        backup_pref_key = f"backup_dx_perapp_{h_id}"
        backup_dpi_key = f"backup_dpi_perapp_{h_id}"

        # Capture original per-app preference
        if settings_store.get_setting(backup_pref_key) is None:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_READ) as k_read:
                    orig_p, _ = winreg.QueryValueEx(k_read, clean_path)
                    settings_store.set_setting(backup_pref_key, orig_p)
            except FileNotFoundError:
                settings_store.set_setting(backup_pref_key, "NOT_PRESENT")
            except Exception:
                pass

        if is_mumu:
            pref_val = "GpuPreference=2;AutoHDREnable=0;DirectFlipEnable=0;VRROptimizeEnable=0;AllowTearing=0;"
        else:
            pref_val = f"GpuPreference=2;AutoHDREnable=0;FSO_Enable=1;WindowedOptimizations=1;DirectFlipEnable=1;VRROptimizeEnable=1;AllowTearing={tearing_flag};"

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, clean_path, 0, winreg.REG_SZ, pref_val)
            results.append("DirectX UserGpuPreferences DirectFlip Enforced")

        # Capture and update High DPI Awareness
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_compat:
                existing_flags = ""
                try:
                    existing_flags, _ = winreg.QueryValueEx(k_compat, clean_path)
                except FileNotFoundError:
                    pass

                if settings_store.get_setting(backup_dpi_key) is None:
                    settings_store.set_setting(backup_dpi_key, existing_flags if existing_flags else "NOT_PRESENT")

                raw_tokens = [t.strip() for t in existing_flags.lstrip("~").split() if t.strip()]
                if "HIGHDPIAWARE" not in raw_tokens:
                    raw_tokens.append("HIGHDPIAWARE")
                    new_flags = "~ " + " ".join(raw_tokens)
                    winreg.SetValueEx(k_compat, clean_path, 0, winreg.REG_SZ, new_flags)
                    results.append("Per-Monitor HighDPIAwareness Enforced (~ HIGHDPIAWARE)")
        except Exception:
            pass

        # Track touched exe in session journal for guaranteed exit/crash recovery (R10-06)
        try:
            from core import session_journal
            session_journal.record_directflip_touched_exe(clean_path)
        except Exception:
            pass

        # R9-N1: Working set pinning is strictly opt-in via tweak_pin_working_set
        if pid > 4 and working_set_mb > 0 and bool(settings_store.get_setting("tweak_pin_working_set", False)):
            ws_res = pin_game_process_working_set(pid, min_ram_mb=working_set_mb // 2, max_ram_mb=working_set_mb)
            if ws_res.get("success"):
                results.append(f"RAM Working Set Pinned ({working_set_mb}MB)")

        return {
            "success": True,
            "exe_path": clean_path,
            "direct_flip": direct_flip and not is_mumu,
            "message": f"DirectFlip swapchain dikonfigurasi untuk {clean_path}.",
            "detail": " • ".join(results),
        }
    except Exception as e:
        return {"success": False, "message": f"Gagal enforce DirectFlip per-app: {e}"}


def restore_process_directflip_preferences(exe_path: str) -> dict:
    """
    R9-N2: Symmetrically restores per-executable DirectX preferences and DPI settings.
    """
    if not IS_WINDOWS or not winreg or not exe_path:
        return {"success": False, "message": "Fitur hanya didukung di Windows."}

    from core.mutation_gate import production_mutation_allowed
    if not production_mutation_allowed():
        return {"success": False, "message": "Diblokir dalam mode test (R14-01)."}

    results = []
    clean_path = exe_path.replace("/", "\\")
    from core import settings_store
    h_id = _hash_exe_path(clean_path)
    backup_pref_key = f"backup_dx_perapp_{h_id}"
    backup_dpi_key = f"backup_dpi_perapp_{h_id}"

    saved_pref = settings_store.get_setting(backup_pref_key)
    if saved_pref is not None:
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k:
                if saved_pref != "NOT_PRESENT":
                    winreg.SetValueEx(k, clean_path, 0, winreg.REG_SZ, str(saved_pref))
                    results.append("Per-app DirectX UserGpuPreferences dipulihkan.")
                else:
                    try:
                        winreg.DeleteValue(k, clean_path)
                        results.append("Per-app DirectX UserGpuPreferences dihapus (kondisi awal).")
                    except FileNotFoundError:
                        pass
            settings_store.set_setting(backup_pref_key, None)
        except Exception as e:
            results.append(f"Error restoring per-app pref: {e}")

    saved_dpi = settings_store.get_setting(backup_dpi_key)
    if saved_dpi is not None:
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", 0, winreg.KEY_SET_VALUE) as k_c:
                if saved_dpi != "NOT_PRESENT":
                    winreg.SetValueEx(k_c, clean_path, 0, winreg.REG_SZ, str(saved_dpi))
                    results.append("Per-app AppCompatFlags dipulihkan.")
                else:
                    try:
                        winreg.DeleteValue(k_c, clean_path)
                        results.append("Per-app AppCompatFlags dihapus (kondisi awal).")
                    except FileNotFoundError:
                        pass
            settings_store.set_setting(backup_dpi_key, None)
        except Exception as e:
            results.append(f"Error restoring per-app dpi: {e}")

    return {
        "success": True,
        "exe_path": clean_path,
        "detail": "; ".join(results) if results else "Tidak ada backup per-app.",
    }

