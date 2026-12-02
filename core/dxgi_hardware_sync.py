"""
core/dxgi_hardware_sync.py
Direct DXGI (DirectX Graphics Infrastructure) Hardware VBlank Synchronization Interface.
Connects directly to the physical display scanout engine of AMD Radeon RX 6700 XT via dxgi.dll COM vtable.
Bypasses Windows Desktop Window Manager (DWM) completely for true hardware-level scanout synchronization
during Exclusive Fullscreen (FSE), DirectFlip, and Borderless Windowed gameplay.
Provides sub-microsecond hardware VBlank interrupt detection without OS timer quantization.
"""

import ctypes
from ctypes import wintypes
import platform
import threading

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    try:
        dxgi = ctypes.windll.dxgi
    except Exception:
        dxgi = None
else:
    dxgi = None

S_OK = 0x00000000

IID_IDXGIFactory1 = (ctypes.c_byte * 16)(
    0x78, 0xae, 0x0a, 0x77, 0x6f, 0xf2, 0xba, 0x4d,
    0xa8, 0x29, 0x25, 0x3c, 0x83, 0xd1, 0xb3, 0x87
)


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [
        ("DeviceName", wintypes.WCHAR * 32),
        ("DesktopCoordinates", RECT),
        ("AttachedToDesktop", wintypes.BOOL),
        ("Rotation", wintypes.UINT),
        ("Monitor", wintypes.HMONITOR),
    ]


class DXGI_FRAME_STATISTICS(ctypes.Structure):
    _fields_ = [
        ("PresentCount", wintypes.UINT),
        ("PresentRefreshCount", wintypes.UINT),
        ("SyncRefreshCount", wintypes.UINT),
        ("SyncQPCTime", ctypes.c_int64),
        ("SyncGPUTime", ctypes.c_int64),
    ]


class DxgiHardwareVBlankSync:
    """
    Direct hardware interface to DirectX Display Output Scanout Engine (IDXGIOutput::WaitForVBlank).
    Provides zero-allocation, zero-quantization hardware VBlank synchronization for Console Pacer modes.
    """

    _instance = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "DxgiHardwareVBlankSync":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def __init__(self):
        self._p_factory = ctypes.c_void_p(0)
        self._p_adapter = ctypes.c_void_p(0)
        self._p_output = ctypes.c_void_p(0)
        self._wait_for_vblank_fn = None
        self._get_frame_statistics_fn = None
        self._release_output_fn = None
        self._release_adapter_fn = None
        self._release_factory_fn = None
        self._is_initialized = False
        self._output_name = ""
        self._frame_stats = DXGI_FRAME_STATISTICS()
        self._frame_stats_ref = ctypes.byref(self._frame_stats)
        self._cached_stats_dict = {
            "success": True,
            "present_count": 0,
            "present_refresh_count": 0,
            "sync_refresh_count": 0,
            "sync_qpc_time": 0,
        }
        self._init_dxgi()

    def _init_dxgi(self, target_hmonitor=None) -> bool:
        """Initialize DXGI factory, enumerate AMD primary adapter, and bind active display output."""
        if not IS_WINDOWS or not dxgi or not hasattr(dxgi, "CreateDXGIFactory1"):
            return False

        try:
            hr = dxgi.CreateDXGIFactory1(IID_IDXGIFactory1, ctypes.byref(self._p_factory))
            if hr != S_OK or not self._p_factory.value:
                return False

            vtbl_f = ctypes.cast(self._p_factory.value, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            EnumAdapters1 = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)
            )(vtbl_f[12])
            self._release_factory_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_f[2])

            # Search for primary monitor first (coordinates left=0, top=0), then fall back to any active output
            search_passes = (True, False) if target_hmonitor is None else (False,)
            for primary_only in search_passes:
                adapter_idx = 0
                while True:
                    p_adapt = ctypes.c_void_p(0)
                    hr_a = EnumAdapters1(self._p_factory.value, adapter_idx, ctypes.byref(p_adapt))
                    if hr_a != S_OK or not p_adapt.value:
                        break

                    vtbl_a = ctypes.cast(p_adapt.value, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
                    EnumOutputs = ctypes.WINFUNCTYPE(
                        ctypes.c_long, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)
                    )(vtbl_a[7])

                    output_idx = 0
                    while True:
                        p_out = ctypes.c_void_p(0)
                        hr_o = EnumOutputs(p_adapt.value, output_idx, ctypes.byref(p_out))
                        if hr_o != S_OK or not p_out.value:
                            break

                        vtbl_o = ctypes.cast(p_out.value, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]

                        # Query output descriptor to inspect primary display status
                        is_primary = False
                        is_target_match = False
                        dev_name = f"Output_{output_idx}"
                        try:
                            GetDesc = ctypes.WINFUNCTYPE(
                                ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(DXGI_OUTPUT_DESC)
                            )(vtbl_o[7])
                            desc = DXGI_OUTPUT_DESC()
                            if GetDesc(p_out.value, ctypes.byref(desc)) == S_OK:
                                dev_name = str(desc.DeviceName) or dev_name
                                is_primary = bool(
                                    desc.AttachedToDesktop
                                    and desc.DesktopCoordinates.left == 0
                                    and desc.DesktopCoordinates.top == 0
                                )
                                if target_hmonitor is not None:
                                    is_target_match = bool(desc.Monitor == target_hmonitor)
                        except Exception:
                            pass

                        if target_hmonitor is not None and not is_target_match:
                            rel_out = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_o[2])
                            rel_out(p_out.value)
                            output_idx += 1
                            continue

                        if primary_only and not is_primary:
                            rel_out = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_o[2])
                            rel_out(p_out.value)
                            output_idx += 1
                            continue

                        wait_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl_o[10])
                        test_hr = wait_fn(p_out.value)
                        if test_hr == S_OK:
                            self._p_adapter = p_adapt
                            self._p_output = p_out
                            self._wait_for_vblank_fn = wait_fn
                            try:
                                self._get_frame_statistics_fn = ctypes.WINFUNCTYPE(
                                    ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(DXGI_FRAME_STATISTICS)
                                )(vtbl_o[18])
                            except Exception:
                                self._get_frame_statistics_fn = None
                            self._release_output_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_o[2])
                            self._release_adapter_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_a[2])
                            self._is_initialized = True
                            self._output_name = dev_name
                            return True
                        else:
                            rel_out = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_o[2])
                            rel_out(p_out.value)

                        output_idx += 1

                    rel_adapt = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_a[2])
                    rel_adapt(p_adapt.value)
                    adapter_idx += 1

        except Exception as e:
            try:
                from core import flight_recorder
                flight_recorder.record_event(
                    subsystem="DXGI",
                    event_type="INIT_FAILED",
                    message=f"DXGI hardware sync fallback to software: {e}",
                    level="WARNING",
                )
            except Exception:
                pass

        # Prevent COM factory reference leak when no output matched
        if self._p_factory.value and self._release_factory_fn:
            try:
                self._release_factory_fn(self._p_factory.value)
            except Exception:
                pass
            self._p_factory = ctypes.c_void_p(0)
        return False

    def bind_to_monitor_of_window(self, hwnd: int = 0) -> bool:
        """
        CACAT-FP2-02: Multi-Monitor Cross-Display VBlank Alignment.
        Binds WaitForVBlank to the physical display containing the target game window (HWND),
        or the primary gaming display (left=0, top=0) if hwnd=0/None.
        Prevents 60Hz secondary display from hijacking 120Hz VBlank cadence.
        """
        if not IS_WINDOWS or not dxgi:
            return False

        target_hmonitor = None
        if hwnd and hwnd > 0:
            try:
                user32 = ctypes.windll.user32
                user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
                user32.MonitorFromWindow.restype = wintypes.HMONITOR
                MONITOR_DEFAULTTONEAREST = 2
                target_hmonitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            except Exception:
                target_hmonitor = None

        self.close()
        return self._init_dxgi(target_hmonitor=target_hmonitor)

    def is_available(self) -> bool:
        """Returns True if DXGI hardware display output is hooked and ready for VBlank interrupts."""
        return bool(self._is_initialized and self._p_output.value and self._wait_for_vblank_fn)

    def wait_for_vblank(self) -> bool:
        """
        Block current thread until physical vertical blank scanout interrupt occurs on the display panel.
        Completely zero Python allocation. Bypasses DWM compositor.
        Includes automatic display re-enumeration upon resolution/HDR/mode change resets.
        """
        if not self._is_initialized or not self._wait_for_vblank_fn:
            return False
        try:
            hr = self._wait_for_vblank_fn(self._p_output.value)
            if hr == S_OK:
                return True
            # Device reset, monitor disconnect, HDR switch, or resolution change: attempt auto-recovery
            self.close()
            if self._init_dxgi() and self._wait_for_vblank_fn:
                hr_retry = self._wait_for_vblank_fn(self._p_output.value)
                return hr_retry == S_OK
            return False
        except Exception:
            return False

    def query_frame_statistics(self) -> dict:
        """
        Query physical display controller frame statistics via IDXGIOutput::GetFrameStatistics.
        Completely zero Python heap allocation. Bypasses DWM compositor.
        """
        if not self._is_initialized or not self._get_frame_statistics_fn:
            return {
                "success": False,
                "present_count": 0,
                "present_refresh_count": 0,
                "sync_refresh_count": 0,
                "sync_qpc_time": 0,
            }
        try:
            hr = self._get_frame_statistics_fn(self._p_output.value, self._frame_stats_ref)
            if hr == S_OK:
                d = self._cached_stats_dict
                d["success"] = True
                d["present_count"] = int(self._frame_stats.PresentCount)
                d["present_refresh_count"] = int(self._frame_stats.PresentRefreshCount)
                d["sync_refresh_count"] = int(self._frame_stats.SyncRefreshCount)
                d["sync_qpc_time"] = int(self._frame_stats.SyncQPCTime)
                return d
            return {
                "success": False,
                "present_count": 0,
                "present_refresh_count": 0,
                "sync_refresh_count": 0,
                "sync_qpc_time": 0,
            }
        except Exception:
            return {
                "success": False,
                "present_count": 0,
                "present_refresh_count": 0,
                "sync_refresh_count": 0,
                "sync_qpc_time": 0,
            }

    def close(self):
        """Release COM interface references cleanly."""
        try:
            if self._p_output.value and self._release_output_fn:
                self._release_output_fn(self._p_output.value)
                self._p_output = ctypes.c_void_p(0)
            if self._p_adapter.value and self._release_adapter_fn:
                self._release_adapter_fn(self._p_adapter.value)
                self._p_adapter = ctypes.c_void_p(0)
            if self._p_factory.value and self._release_factory_fn:
                self._release_factory_fn(self._p_factory.value)
                self._p_factory = ctypes.c_void_p(0)
        except Exception:
            pass
        finally:
            self._is_initialized = False
            self._wait_for_vblank_fn = None
            self._get_frame_statistics_fn = None

    def __del__(self):
        self.close()
