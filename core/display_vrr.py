"""
core/display_vrr.py
Display Variable Refresh Rate (VRR) & FreeSync Detection Engine (R9-08 & R9-01 Hardened).
Directly inspects monitor EDID (Range Limits descriptor tag 0xFD) from Windows Enum\\DISPLAY
and combines with settings_store override (display_vrr_mode: auto|on|off).
"""

import os
import time
import winreg
import logging
import platform
import threading
from typing import Dict, Any, Optional, Tuple

IS_WINDOWS = platform.system() == "Windows"
_logger = logging.getLogger(__name__)

_EDID_CACHE_LOCK = threading.Lock()
_EDID_CACHE_TS: float = 0.0
_EDID_CACHE_BYTES: Optional[bytes] = None
_EDID_CACHE_VALID: bool = False
_EDID_CACHE_TTL_S: float = 30.0



def has_adaptive_sync_extension(edid_bytes: bytes) -> bool:
    """
    R10-02: Scans CTA-861 Extension for AMD FreeSync VSDB (OUI 1A 00 00)
    or DisplayID Adaptive-Sync Video Timing block (0x22).
    """
    if not edid_bytes or len(edid_bytes) < 256:
        return False
    num_blocks = len(edid_bytes) // 128
    for b_idx in range(1, num_blocks):
        ext_block = edid_bytes[b_idx * 128 : (b_idx + 1) * 128]
        ext_tag = ext_block[0]
        if ext_tag == 0x02:  # CTA-861 Extension
            dtd_start = ext_block[2] if len(ext_block) > 2 else 128
            pos = 4
            while pos < min(dtd_start, 127):
                db_tag = ext_block[pos] >> 5
                db_len = ext_block[pos] & 0x1F
                db_data = ext_block[pos + 1 : pos + 1 + db_len]
                if db_tag == 3 and len(db_data) >= 7:  # Vendor-Specific Data Block
                    if db_data[:3] == b"\x1a\x00\x00":  # AMD FreeSync VSDB
                        return True
                pos += 1 + db_len
        elif ext_tag == 0x70:  # DisplayID Extension
            pos2 = 5
            while pos2 < 125 and ext_block[pos2] != 0:
                sec_tag = ext_block[pos2]
                sec_len = ext_block[pos2 + 2] if pos2 + 2 < 128 else 0
                if sec_tag == 0x22:  # Adaptive-Sync block
                    return True
                pos2 += 3 + sec_len
    return False


def parse_edid_range_limits(edid_bytes: bytes) -> Optional[Tuple[int, int]]:
    """
    Parses vertical range limits from EDID Block 0 descriptor tag 0xFD.
    Returns (min_hz, max_hz) if present and valid (span >= 15), else None.
    """
    if not edid_bytes or len(edid_bytes) < 128:
        return None
    if edid_bytes[:8] != b"\x00\xFF\xFF\xFF\xFF\xFF\xFF\x00":
        return None

    block0 = edid_bytes[:128]
    for offset in (54, 72, 90, 108):
        desc = block0[offset : offset + 18]
        if len(desc) < 18:
            continue
        if desc[:3] == b"\x00\x00\x00" and desc[3] == 0xFD:
            min_hz = int(desc[5])
            max_hz = int(desc[6])
            if 20 <= min_hz < max_hz <= 500 and (max_hz - min_hz) >= 15:
                return (min_hz, max_hz)
    return None


def find_active_display_edid() -> Optional[bytes]:
    """
    R10-02 Hardened:
    Finds the active primary display EDID:
    1. First tries Win32 EnumDisplayDevicesW to locate the PRIMARY_DEVICE adapter,
       and retrieves the active device interface name (e.g. \\\\?\\DISPLAY#AUS275C#...).
       Maps directly to HKLM\\SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\<Model>\\<Instance>\\Device Parameters\\EDID.
    2. Fallback to enumerating Enum\\DISPLAY if EnumDisplayDevicesW fails.
    """
    if not IS_WINDOWS:
        return None

    try:
        from core._env import is_test_environment
        if is_test_environment() and not os.environ.get("SOKARA_TEST_MOCK_EDID"):
            return None
    except Exception as e_env:
        _logger.debug(f"Env check skipped: {e_env}")

    global _EDID_CACHE_TS, _EDID_CACHE_BYTES, _EDID_CACHE_VALID
    now_m = time.monotonic()
    with _EDID_CACHE_LOCK:
        if _EDID_CACHE_VALID and (now_m - _EDID_CACHE_TS) < _EDID_CACHE_TTL_S:
            return _EDID_CACHE_BYTES

    found_edid: Optional[bytes] = None
    # 1. Primary Monitor Discovery via EnumDisplayDevicesW
    try:
        import ctypes
        from ctypes import wintypes

        class DISPLAY_DEVICEW(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("DeviceName", wintypes.WCHAR * 32),
                ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD),
                ("DeviceID", wintypes.WCHAR * 128),
                ("DeviceKey", wintypes.WCHAR * 128),
            ]

        u32 = ctypes.windll.user32
        try:
            u32.EnumDisplayDevicesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(DISPLAY_DEVICEW), wintypes.DWORD]
            u32.EnumDisplayDevicesW.restype = wintypes.BOOL
        except Exception as e_sig:
            _logger.debug(f"EnumDisplayDevicesW signature config: {e_sig}")

        dev = DISPLAY_DEVICEW()
        dev.cb = ctypes.sizeof(dev)
        i = 0
        while found_edid is None and u32.EnumDisplayDevicesW(None, i, ctypes.byref(dev), 0):
            # Check DISPLAY_DEVICE_PRIMARY_DEVICE (0x04) and ATTACHED_TO_DESKTOP (0x01)
            if (dev.StateFlags & 0x04) and (dev.StateFlags & 0x01):
                mon = DISPLAY_DEVICEW()
                mon.cb = ctypes.sizeof(mon)
                j = 0
                while u32.EnumDisplayDevicesW(dev.DeviceName, j, ctypes.byref(mon), 1):  # EDD_GET_DEVICE_INTERFACE_NAME
                    dev_id = str(mon.DeviceID)
                    parts = dev_id.split("#")
                    if len(parts) >= 3 and "DISPLAY" in parts[0]:
                        m_model = parts[1]
                        m_instance = parts[2]
                        param_path = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{m_model}\{m_instance}\Device Parameters"
                        try:
                            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, param_path, 0, winreg.KEY_READ) as k_p:
                                edid_data, _ = winreg.QueryValueEx(k_p, "EDID")
                                if isinstance(edid_data, (bytes, bytearray)) and len(edid_data) >= 128:
                                    found_edid = bytes(edid_data)
                                    break
                        except Exception as e_reg:
                            _logger.debug(f"EDID primary query skipped: {e_reg}")
                    j += 1
            i += 1
    except Exception as e_disp:
        _logger.debug(f"EnumDisplayDevicesW probe failed: {e_disp}")

    # 2. Fallback to iterating Enum\DISPLAY
    if found_edid is None:
        base_path = r"SYSTEM\CurrentControlSet\Enum\DISPLAY"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
                num_monitors = winreg.QueryInfoKey(k_base)[0]
                for i in range(num_monitors):
                    if found_edid is not None:
                        break
                    m_name = winreg.EnumKey(k_base, i)
                    with winreg.OpenKey(k_base, m_name, 0, winreg.KEY_READ) as k_m:
                        num_instances = winreg.QueryInfoKey(k_m)[0]
                        for j in range(num_instances):
                            inst_name = winreg.EnumKey(k_m, j)
                            try:
                                param_path = rf"{inst_name}\Device Parameters"
                                with winreg.OpenKey(k_m, param_path, 0, winreg.KEY_READ) as k_p:
                                    edid_data, _ = winreg.QueryValueEx(k_p, "EDID")
                                    if isinstance(edid_data, (bytes, bytearray)) and len(edid_data) >= 128:
                                        limits = parse_edid_range_limits(bytes(edid_data))
                                        if limits:
                                            found_edid = bytes(edid_data)
                                            break
                            except Exception:
                                continue
        except Exception as e_fb:
            _logger.debug(f"Enum DISPLAY fallback failed: {e_fb}")

    with _EDID_CACHE_LOCK:
        _EDID_CACHE_BYTES = found_edid
        _EDID_CACHE_TS = time.monotonic()
        _EDID_CACHE_VALID = True
    return found_edid


def vrr_status() -> Dict[str, Any]:
    """
    R10-02 Hardened:
    SSOT for monitor Variable Refresh Rate status.
    - supported: True ONLY if FreeSync / Adaptive-Sync VSDB is verified in EDID, or user override is 'on'.
                 None if unknown (e.g. 60Hz standard monitor with only 0xFD).
    - enabled: Always None from EDID (EDID cannot observe driver/OSD toggle). Only True/False from user override.
    - source: 'override' | 'edid' | 'unknown'
    """
    from core import settings_store
    mode = str(settings_store.get_setting("display_vrr_mode", "auto")).lower().strip()

    if mode == "on":
        return {
            "supported": True,
            "range": (48, 120),
            "enabled": True,
            "source": "override",
        }
    elif mode == "off":
        return {
            "supported": False,
            "range": None,
            "enabled": False,
            "source": "override",
        }

    # Auto mode: parse hardware EDID
    edid = find_active_display_edid()
    if edid:
        limits = parse_edid_range_limits(edid)
        if limits:
            if has_adaptive_sync_extension(edid):
                return {
                    "supported": True,
                    "range": limits,
                    "enabled": None,  # R10-02: Never claim enabled=True from EDID alone
                    "source": "edid",
                }
            else:
                return {
                    "supported": None,
                    "range": limits,
                    "enabled": None,
                    "source": "standard_edid",
                }

    # Standard non-VRR or unverified monitor: supported=None, enabled=None -> DO NOT CLAMP
    return {
        "supported": None,
        "range": None,
        "enabled": None,
        "source": "unknown",
    }


def is_vrr_active() -> bool:
    """Convenience helper returning True if VRR is active."""
    st = vrr_status()
    # When mode == 'on': supported=True and enabled=True -> True
    # When mode == 'auto': supported=True and enabled is not False -> True
    # When supported is None (unverified / 60Hz): False
    return st.get("supported") is True and st.get("enabled") is not False
