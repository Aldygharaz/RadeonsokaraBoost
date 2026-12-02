"""
tests/test_pengukuran_header.py
Validates integrity of files placed in docs/pengukuran/ according to R19-02 standards.
Guarantees that no synthetic or unverified measurement reference files are committed without machine capture headers.
"""

import os
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PENGUKURAN_DIR = os.path.join(PROJECT_ROOT, "docs", "pengukuran")

REQUIRED_HEADERS = [
    "Diambil oleh:",
    "Tanggal:",
    "Versi software:",
    "Cara ambil:",
]

EXEMPT_FILES = {
    "README.md",
    "frame_pacer_ab_results.md",  # Architectural design matrix
}


class TestPengukuranHeader(unittest.TestCase):

    def test_measurement_files_have_mandatory_capture_headers(self):
        """Verify all captured measurement files in docs/pengukuran contain mandatory host provenance headers."""
        if not os.path.isdir(PENGUKURAN_DIR):
            return

        for fname in os.listdir(PENGUKURAN_DIR):
            if fname in EXEMPT_FILES:
                continue
            fpath = os.path.join(PENGUKURAN_DIR, fname)
            if not os.path.isfile(fpath):
                continue

            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

            for header in REQUIRED_HEADERS:
                self.assertIn(
                    header,
                    content,
                    f"File '{fname}' in docs/pengukuran/ missing mandatory provenance header: '{header}'",
                )


if __name__ == "__main__":
    unittest.main()
