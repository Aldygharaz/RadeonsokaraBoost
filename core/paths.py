"""
core/paths.py
Centralized filesystem path resolution for Sokara Radeon Boost.
Ensures absolute, predictable paths ke %APPDATA%\\FPSBooster dan isolasi tes (R20-P3-01).
Mencegah file tercecer di C:\\Windows\\System32 saat elevated via UAC.
"""

import os
import sys
import tempfile


def is_test_environment() -> bool:
    """Mendeteksi apakah kode sedang berjalan di dalam unit/integration test (R21-05)."""
    try:
        from core._env import is_test_environment as _core_env_test
        if _core_env_test():
            return True
    except Exception:
        pass
    if os.environ.get("SOKARA_TEST_TEMP_ROOT"):
        return True
    return False


def app_data_dir() -> str:
    """
    Mengembalikan path absolut direktori data aplikasi.
    Produksi: %APPDATA%\\FPSBooster
    Tes: SOKARA_TEST_TEMP_ROOT/FPSBooster atau temporary directory
    """
    test_root = os.environ.get("SOKARA_TEST_TEMP_ROOT")
    if test_root:
        p = os.path.join(test_root, "FPSBooster")
        os.makedirs(p, exist_ok=True)
        return p

    if is_test_environment():
        test_dir = os.path.join(tempfile.gettempdir(), f"sokara_test_appdata_{os.getpid()}")
        os.makedirs(test_dir, exist_ok=True)
        return test_dir

    appdata = os.environ.get("APPDATA")
    if appdata:
        p = os.path.join(appdata, "FPSBooster")
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = os.path.join(base_dir, "data")
    os.makedirs(p, exist_ok=True)
    return p


def get_logs_dir() -> str:
    """Mengembalikan path absolut direktori logs."""
    p = os.path.join(app_data_dir(), "logs")
    os.makedirs(p, exist_ok=True)
    return p


def get_archive_dir(category: str = "") -> str:
    """Mengembalikan path absolut direktori arsip file usang/migrasi."""
    if category:
        p = os.path.join(app_data_dir(), "arsip", category)
    else:
        p = os.path.join(app_data_dir(), "arsip")
    os.makedirs(p, exist_ok=True)
    return p


def get_rtss_archive_dir() -> str:
    """Mengembalikan path absolut direktori arsip profil RTSS salah (R20-P3-01)."""
    return get_archive_dir("rtss_profil_salah")
