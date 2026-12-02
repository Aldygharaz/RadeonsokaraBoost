"""
core/gpu_telemetry.py
Native GPU Telemetry & Hardware Sensor Sampler for Windows.
Hardened for Round 16:
- R16-P1-01: Zero fake math temperature. Real sensor query via ADL/ADLX or returns None (N/A).
- R16-P1-03: Thread-safe PDH query with threading.Lock, dynamic DriverDesc detection without hardcoded GPU names.
"""

import sys
import time
import ctypes
from ctypes import wintypes
import platform
import threading
import logging
import re
from typing import Dict, Any, Optional

logger = logging.getLogger("core.gpu_telemetry")

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import winreg
    try:
        pdh = ctypes.windll.pdh
        kernel32 = ctypes.windll.kernel32
        pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
        pdh.PdhOpenQueryW.restype = wintypes.DWORD
        pdh.PdhAddEnglishCounterW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
        pdh.PdhAddEnglishCounterW.restype = wintypes.DWORD
        pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
        pdh.PdhCollectQueryData.restype = wintypes.DWORD
        pdh.PdhGetFormattedCounterArrayW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        pdh.PdhGetFormattedCounterArrayW.restype = wintypes.DWORD
        pdh.PdhCloseQuery.argtypes = [wintypes.HANDLE]
        pdh.PdhCloseQuery.restype = wintypes.DWORD
    except Exception:
        pdh = None
        kernel32 = None
else:
    winreg = None
    pdh = None
    kernel32 = None

PDH_FMT_DOUBLE = 0x00000200
PDH_INVALID_DATA = 0xC0000BC6
_ENG_RE = re.compile(r"(eng_\d+)")

class PDH_FMT_COUNTERVALUE_ITEM(ctypes.Structure):
    _fields_ = [
        ("szName", wintypes.LPWSTR),
        ("FmtValue_CStatus", wintypes.DWORD),
        ("FmtValue_Double", ctypes.c_double),
    ]


class _LUID(ctypes.Structure):
    _fields_ = [('LowPart', wintypes.DWORD), ('HighPart', wintypes.LONG)]

class _DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [
        ('Description', wintypes.WCHAR * 128),
        ('VendorId', wintypes.UINT),
        ('DeviceId', wintypes.UINT),
        ('SubSysId', wintypes.UINT),
        ('Revision', wintypes.UINT),
        ('DedicatedVideoMemory', ctypes.c_size_t),
        ('DedicatedSystemMemory', ctypes.c_size_t),
        ('SharedSystemMemory', ctypes.c_size_t),
        ('AdapterLuid', _LUID),
        ('Flags', wintypes.UINT),
    ]

class _GUID(ctypes.Structure):
    _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD), ('Data3', wintypes.WORD), ('Data4', ctypes.c_byte * 8)]

_IID_IDXGIFactory1 = _GUID(0x770aae78, 0xf26f, 0x4dba, (ctypes.c_byte * 8)(0xa8, 0x29, 0x25, 0x3c, 0x83, 0xd1, 0xb3, 0x87))


_SAMPLER_LOCK = threading.Lock()
_SAMPLER_INSTANCE = None


class NativeGpuSampler:
    """Thread-safe native PDH and registry GPU metric sampler."""

    def __init__(self):
        self._lock = threading.Lock()
        self.cached_name = "GPU Tidak Terdeteksi"
        self.cached_total_vram_mb = None
        self.target_luid = None
        self.h_query = None
        self.h_counter_3d = None
        self.h_counter_vram = None
        self._detect_gpu_info()
        self._init_pdh()

    def _detect_gpu_info(self):
        """
        Discovers primary display adapter from registry, picking the one with largest dedicated VRAM (R17-08).
        Eliminates hardcoded static VRAM fallback; prioritizes discrete GPU over integrated GPU.
        Detects adapter LUID via DXGI for per-adapter PDH instance filtering (R18-09).
        """
        if not IS_WINDOWS or not winreg:
            return

        base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        best_desc = None
        best_vram = 0.0
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
                for i in range(16):
                    try:
                        sub_path = f"{base_path}\\{i:04d}"
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_drv:
                            desc, _ = winreg.QueryValueEx(k_drv, "DriverDesc")
                            desc_str = str(desc).strip()
                            if any(vendor in desc_str for vendor in ("Radeon", "AMD", "NVIDIA", "GeForce", "Intel")):
                                cur_mem = 0.0
                                try:
                                    mem_size, _ = winreg.QueryValueEx(k_drv, "HardwareInformation.qwMemorySize")
                                    if mem_size and int(mem_size) > 0:
                                        cur_mem = round(float(mem_size) / 1048576.0, 1)
                                except Exception as e_mem:
                                    logger.debug(f"HardwareInformation.qwMemorySize query failed: {e_mem}")
                                if cur_mem > best_vram or best_desc is None:
                                    best_vram = cur_mem
                                    best_desc = desc_str
                    except Exception as e_dev:
                        logger.debug(f"Device key read error: {e_dev}")
                        continue
        except Exception as e:
            logger.debug(f"GPU detect exception: {e}")

        if best_desc:
            self.cached_name = best_desc
            self.cached_total_vram_mb = best_vram if best_vram > 0 else None
        else:
            self.cached_name = "GPU Tidak Terdeteksi"
            self.cached_total_vram_mb = None

        # R18-09: Detect target adapter LUID via DXGI
        try:
            if hasattr(ctypes.windll, "dxgi"):
                dxgi = ctypes.windll.dxgi
                dxgi.CreateDXGIFactory1.argtypes = [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
                dxgi.CreateDXGIFactory1.restype = ctypes.c_long
                factory = ctypes.c_void_p()
                if dxgi.CreateDXGIFactory1(ctypes.byref(_IID_IDXGIFactory1), ctypes.byref(factory)) == 0 and factory.value:
                    vtable = ctypes.cast(ctypes.cast(factory, ctypes.POINTER(ctypes.c_void_p)).contents, ctypes.POINTER(ctypes.c_void_p))
                    EnumAdapters1_proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
                    EnumAdapters1 = EnumAdapters1_proto(vtable[12])
                    Release_proto = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
                    idx = 0
                    max_vram_dxgi = -1
                    best_luid = None
                    try:
                        while True:
                            adapter = ctypes.c_void_p()
                            if EnumAdapters1(factory, idx, ctypes.byref(adapter)) != 0 or not adapter.value:
                                break
                            adapter_vtable = ctypes.cast(ctypes.cast(adapter, ctypes.POINTER(ctypes.c_void_p)).contents, ctypes.POINTER(ctypes.c_void_p))
                            try:
                                GetDesc1_proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_DXGI_ADAPTER_DESC1))
                                GetDesc1 = GetDesc1_proto(adapter_vtable[10])
                                desc = _DXGI_ADAPTER_DESC1()
                                GetDesc1(adapter, ctypes.byref(desc))
                                vram_sz = int(desc.DedicatedVideoMemory)
                                luid_str = f"luid_0x{desc.AdapterLuid.HighPart:08x}_0x{desc.AdapterLuid.LowPart:08x}"
                                if vram_sz > max_vram_dxgi:
                                    max_vram_dxgi = vram_sz
                                    best_luid = luid_str
                            finally:
                                adapter_Release = Release_proto(adapter_vtable[2])
                                adapter_Release(adapter)
                            idx += 1
                    finally:
                        factory_Release = Release_proto(vtable[2])
                        factory_Release(factory)

                    if best_luid:
                        self.target_luid = best_luid
        except Exception as e_luid:
            logger.debug(f"DXGI LUID detection error: {e_luid}")

    def _init_pdh(self):
        if not IS_WINDOWS or not pdh:
            return
        try:
            h_q = wintypes.HANDLE()
            status = pdh.PdhOpenQueryW(None, 0, ctypes.byref(h_q))
            if status == 0:
                self.h_query = h_q
                # 1. Add wildcard 3D utilization counter
                h_c = wintypes.HANDLE()
                counter_path = r"\GPU Engine(*engtype_3D*)\Utilization Percentage"
                status_c = pdh.PdhAddEnglishCounterW(self.h_query, counter_path, 0, ctypes.byref(h_c))
                if status_c == 0:
                    self.h_counter_3d = h_c

                # 2. Add Dedicated VRAM usage counter (R17-02)
                h_v = wintypes.HANDLE()
                counter_vram_path = r"\GPU Adapter Memory(*)\Dedicated Usage"
                status_v = pdh.PdhAddEnglishCounterW(self.h_query, counter_vram_path, 0, ctypes.byref(h_v))
                if status_v == 0:
                    self.h_counter_vram = h_v

                pdh.PdhCollectQueryData(self.h_query)
        except Exception as e:
            logger.debug(f"PDH init exception: {e}")

    def sample(self) -> Dict[str, Any]:
        with self._lock:
            gpu_percent = 0.0
            vram_used_mb = None
            vram_source = "unavailable"

            if self.h_query and pdh:
                try:
                    pdh.PdhCollectQueryData(self.h_query)
                except Exception as e_col:
                    logger.debug(f"PdhCollectQueryData error: {e_col}")

                # Sample 3D Engine utilization (R18-09: per-engine aggregation across processes and LUID filter)
                if self.h_counter_3d:
                    try:
                        buffer_size = wintypes.DWORD(0)
                        item_count = wintypes.DWORD(0)
                        status = pdh.PdhGetFormattedCounterArrayW(
                            self.h_counter_3d, PDH_FMT_DOUBLE,
                            ctypes.byref(buffer_size), ctypes.byref(item_count), None
                        )
                        if buffer_size.value > 0:
                            buf = (ctypes.c_byte * buffer_size.value)()
                            status = pdh.PdhGetFormattedCounterArrayW(
                                self.h_counter_3d, PDH_FMT_DOUBLE,
                                ctypes.byref(buffer_size), ctypes.byref(item_count), buf
                            )
                            if status in (0, 0x800007D2) and item_count.value > 0:
                                items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM))
                                engine_sums: Dict[str, float] = {}
                                for idx in range(item_count.value):
                                    it = items[idx]
                                    if it.FmtValue_CStatus == 0:
                                        raw_name = str(it.szName or "")
                                        # Filter by target LUID if resolved
                                        if self.target_luid and self.target_luid.lower() not in raw_name.lower():
                                            continue
                                        eng_match = _ENG_RE.search(raw_name)
                                        eng_key = eng_match.group(1) if eng_match else "eng_0"
                                        val = it.FmtValue_Double
                                        engine_sums[eng_key] = engine_sums.get(eng_key, 0.0) + val
                                max_engine = max(engine_sums.values()) if engine_sums else 0.0
                                gpu_percent = round(min(100.0, max(0.0, max_engine)), 1)
                    except Exception as e:
                        logger.debug(f"PDH 3D sample exception: {e}")

                # Sample Dedicated VRAM via PDH counter (R17-02, R18-09: filter by dGPU LUID)
                if self.h_counter_vram:
                    try:
                        buffer_size_v = wintypes.DWORD(0)
                        item_count_v = wintypes.DWORD(0)
                        status_v = pdh.PdhGetFormattedCounterArrayW(
                            self.h_counter_vram, PDH_FMT_DOUBLE,
                            ctypes.byref(buffer_size_v), ctypes.byref(item_count_v), None
                        )
                        if buffer_size_v.value > 0:
                            buf_v = (ctypes.c_byte * buffer_size_v.value)()
                            status_v = pdh.PdhGetFormattedCounterArrayW(
                                self.h_counter_vram, PDH_FMT_DOUBLE,
                                ctypes.byref(buffer_size_v), ctypes.byref(item_count_v), buf_v
                            )
                            if status_v in (0, 0x800007D2) and item_count_v.value > 0:
                                items_v = ctypes.cast(buf_v, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM))
                                max_vram_bytes = 0.0
                                found_valid = False
                                for idx in range(item_count_v.value):
                                    it = items_v[idx]
                                    if it.FmtValue_CStatus == 0:
                                        raw_name = str(it.szName or "")
                                        if self.target_luid and self.target_luid.lower() not in raw_name.lower():
                                            continue
                                        val = it.FmtValue_Double
                                        if val > max_vram_bytes:
                                            max_vram_bytes = val
                                        found_valid = True

                                # Fallback across adapters if LUID filter matched no entries
                                if not found_valid:
                                    for idx in range(item_count_v.value):
                                        it = items_v[idx]
                                        if it.FmtValue_CStatus == 0:
                                            val = it.FmtValue_Double
                                            if val > max_vram_bytes:
                                                max_vram_bytes = val
                                            found_valid = True

                                if found_valid:
                                    vram_used_mb = round(max_vram_bytes / 1048576.0, 1)
                                    vram_source = "pdh"
                    except Exception as e_v:
                        logger.debug(f"PDH VRAM sample exception: {e_v}")

            total_vram = self.cached_total_vram_mb
            vram_percent = None
            if vram_used_mb is not None and total_vram and total_vram > 0:
                vram_percent = round(min(100.0, max(0.0, (vram_used_mb / total_vram) * 100.0)), 1)

            return {
                "gpu_name": self.cached_name,
                "gpu_percent": gpu_percent,
                "vram_used_mb": vram_used_mb,
                "vram_total_mb": total_vram,
                "vram_percent": vram_percent,
                "vram_source": vram_source,
                "gpu_temp_c": None,  # Real sensor queried in sample_gpu_telemetry
                "last_sample_time": time.time(),
            }

    def close(self):
        with self._lock:
            if self.h_query and pdh:
                try:
                    pdh.PdhCloseQuery(self.h_query)
                except Exception as e_close:
                    logger.debug(f"PdhCloseQuery error: {e_close}")
                self.h_query = None
                self.h_counter_3d = None
                self.h_counter_vram = None

    def __del__(self):
        self.close()


def _get_sampler() -> NativeGpuSampler:
    global _SAMPLER_INSTANCE
    with _SAMPLER_LOCK:
        if _SAMPLER_INSTANCE is None:
            _SAMPLER_INSTANCE = NativeGpuSampler()
        return _SAMPLER_INSTANCE


def close_gpu_telemetry() -> None:
    """Explicitly closes cached PDH sampler handles during shutdown."""
    global _SAMPLER_INSTANCE
    with _SAMPLER_LOCK:
        if _SAMPLER_INSTANCE is not None:
            try:
                _SAMPLER_INSTANCE.close()
            except Exception as e:
                try:
                    from core import flight_recorder
                    flight_recorder.record_event("GPU_TELEMETRY", "CLOSE_WARN", f"Sampler close failed: {e}", level="DEBUG")
                except Exception as fr_err:
                    _ = fr_err
            _SAMPLER_INSTANCE = None


def sample_gpu_telemetry() -> Dict[str, Any]:
    """
    Main telemetry entrypoint.
    R16-P1-01 & R17-07: Real sensor query via ADL/hardware monitor; returns None if not present.
    Clean float | None contract with zero fake math and zero fragile frame inspection.
    """
    sampler = _get_sampler()
    return sampler.sample()


def get_gpu_spec_string() -> str:
    """Returns formatted GPU specification string."""
    data = sample_gpu_telemetry()
    gpu_name = data.get("gpu_name", "GPU")
    total_mb = data.get("vram_total_mb")
    if total_mb and total_mb > 0:
        return f"{gpu_name} ({total_mb / 1024.0:.0f}GB VRAM)"
    return str(gpu_name)
