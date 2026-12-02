"""
tests/test_rtss_shared_memory_layout.py
Automated test suite verifying Round 7 Finding R7-10:
1. Canonical RTSS SDK RTSSSharedMemoryV2 struct layout validation.
2. dwAppArrOffset and dwAppEntrySize parsing.
3. Accurate per-process dwTime0/dwTime1/dwFrames/dwFrameTime extraction and frametime_ms conversion.
4. Graceful handling when disconnected or invalid header signature.
"""

import os
import sys
import struct
import unittest
from unittest.mock import patch, MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ["SOKARA_TEST"] = "1"

from core import rtss_pacer_engine


class TestRTSSSharedMemoryLayout(unittest.TestCase):
    """Verifies RTSS shared memory parser against RTSS SDK structure specification."""

    def test_shared_memory_disconnected_graceful(self):
        """When shared memory mapping does not exist, returns safe default dictionary."""
        # Reset cache
        rtss_pacer_engine._LAST_SHM_CACHE_DATA = None
        rtss_pacer_engine._LAST_SHM_CACHE_TIME = 0.0

        with patch("mmap.mmap", side_effect=FileNotFoundError("Mapping not found")):
            res = rtss_pacer_engine.read_rtss_shared_memory()
            self.assertIsInstance(res, dict)
            self.assertFalse(res["connected"])
            self.assertEqual(res["fps"], 0.0)
            self.assertEqual(res["frametime_ms"], 0.0)

    def test_shared_memory_synthetic_valid_struct(self):
        """Parses synthetic memory buffer formatted according to RTSSSharedMemoryV2 SDK struct."""
        # Reset cache
        rtss_pacer_engine._LAST_SHM_CACHE_DATA = None
        rtss_pacer_engine._LAST_SHM_CACHE_TIME = 0.0

        # Construct synthetic buffer (64KB)
        buf = bytearray(65536)

        # Header:
        # dwSignature = b'RTSS' (0x53535452)
        # dwVersion = 0x00020000
        # dwAppEntrySize = 512
        # dwAppArrOffset = 256
        # dwAppArrSize = 1
        sig = b"RTSS"
        ver = 0x00020000
        entry_size = 512
        arr_offset = 256
        arr_size = 1

        struct.pack_into("<4sIIII", buf, 0, sig, ver, entry_size, arr_offset, arr_size)

        # Entry 0 at offset 256:
        # offset 0: dwProcessID = 4321
        # offset 4: szName = "cs2.exe\x00" (padded to 260)
        # offset 264: dwFlags = 0
        # offset 268: dwTime0 = 1000
        # offset 272: dwTime1 = 2000 (time_diff = 1000ms)
        # offset 276: dwFrames = 120 (fps = 120 * 1000 / 1000 = 120.0)
        # offset 280: dwFrameTime = 8333 us (frametime = 8.333 ms)
        entry_offset = arr_offset
        pid = 4321
        name = b"cs2.exe" + b"\x00" * (260 - len(b"cs2.exe"))
        flags = 0
        time0 = 1000
        time1 = 2000
        frames = 120
        frame_time_us = 8333

        struct.pack_into("<I", buf, entry_offset, pid)
        buf[entry_offset + 4 : entry_offset + 264] = name
        struct.pack_into("<IIIII", buf, entry_offset + 264, flags, time0, time1, frames, frame_time_us)

        import io
        mock_mm = io.BytesIO(buf)

        with patch("mmap.mmap", return_value=mock_mm):
            res = rtss_pacer_engine.read_rtss_shared_memory(target_pid=4321)
            self.assertTrue(res["connected"])
            self.assertEqual(res["active_pid"], 4321)
            self.assertIn("cs2.exe", res["active_process"])
            self.assertEqual(res["fps"], 120.0)
            self.assertAlmostEqual(res["frametime_ms"], 8.333, places=2)

    def test_shared_memory_invalid_signature_rejected(self):
        """Buffer with invalid signature is safely rejected."""
        import io
        rtss_pacer_engine._LAST_SHM_CACHE_DATA = None
        rtss_pacer_engine._LAST_SHM_CACHE_TIME = 0.0

        buf = bytearray(65536)
        struct.pack_into("<4sIIII", buf, 0, b"CORR", 1, 512, 256, 1)

        mock_mm = io.BytesIO(buf)

        with patch("mmap.mmap", return_value=mock_mm):
            res = rtss_pacer_engine.read_rtss_shared_memory()
            self.assertFalse(res["connected"])


if __name__ == "__main__":
    unittest.main()
