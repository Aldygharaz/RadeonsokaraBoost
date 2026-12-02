"""
core/frametime_smoother.py
High-Precision MMCSS, SystemProfile, and DWM Frametime Smoother.
Clean table-driven implementation (R16-P2-03) with zero global function swapping.
Fail-closed snapshots, exact symmetrical restoration, and strict omission of CPU mitigation overrides.
"""

import sys
import platform
import logging
from typing import Dict, Any

logger = logging.getLogger("core.frametime_smoother")

IS_WINDOWS = platform.system() == "Windows"
if IS_WINDOWS:
    import winreg
else:
    winreg = None

from core.registry_backup import safe_registry_apply, safe_registry_restore

# Strict, non-destructive, safe registry table:
# (hive, path, value_name, target_value, reg_type, backup_key)
# Notice: Zero FeatureSettingsOverride*, zero PP_*, zero LargeSystemCache, zero OverlayTestMode!
SMOOTHER_ENTRIES = [
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
        "GPU Priority", 8, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_games_gpu_priority"
    ),
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
        "Priority", 6, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_games_priority"
    ),
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
        "Scheduling Category", "High", winreg.REG_SZ if IS_WINDOWS else 1, "backup_smoother_games_scheduling_category"
    ),
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
        "SFIO Priority", "High", winreg.REG_SZ if IS_WINDOWS else 1, "backup_smoother_games_sfio_priority"
    ),
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\Games",
        "Clock Rate", 10000, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_games_clock_rate"
    ),
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
        "SystemResponsiveness", 0, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_sys_systemresponsiveness"
    ),
    (
        winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS else 0,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
        "NetworkThrottlingIndex", 0xFFFFFFFF, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_sys_networkthrottlingindex"
    ),
    (
        winreg.HKEY_CURRENT_USER if IS_WINDOWS else 0,
        r"Software\Microsoft\Windows\DWM",
        "Composition", 1, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_dwm_composition"
    ),
    (
        winreg.HKEY_CURRENT_USER if IS_WINDOWS else 0,
        r"Software\Microsoft\Windows\DWM",
        "MaxDeviceOutputFps", 0, winreg.REG_DWORD if IS_WINDOWS else 4, "backup_smoother_dwm_maxdeviceoutputfps"
    ),
]


def apply_ultra_smoothness_stack(*args, **kwargs) -> Dict[str, Any]:
    """Applies MMCSS and DWM smoothness tuning using safe fail-closed snapshot registry apply."""
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}
    
    all_ok = True
    for hive, path, name, val, rtype, bkey in SMOOTHER_ENTRIES:
        ok = safe_registry_apply(hive, path, name, val, rtype, bkey, subsystem="CORE.SMOOTHER")
        if not ok:
            all_ok = False
            
    return {
        "success": all_ok,
        "message": "Ultra-smoothness stack applied." if all_ok else "Sebagian registry smoothness gagal diterapkan."
    }


def restore_ultra_smoothness_stack(*args, **kwargs) -> Dict[str, Any]:
    """Restores MMCSS and DWM smoothness tuning exactly to baseline values."""
    if not IS_WINDOWS or not winreg:
        return {"success": False, "message": "Hanya didukung di Windows."}
        
    all_ok = True
    for hive, path, name, val, rtype, bkey in SMOOTHER_ENTRIES:
        ok = safe_registry_restore(bkey, hive, path, name, subsystem="CORE.SMOOTHER")
        if not ok:
            all_ok = False
            
    return {
        "success": all_ok,
        "message": "Ultra-smoothness stack restored." if all_ok else "Sebagian registry smoothness gagal dipulihkan."
    }
