"""
tests package for Sokara Boost Radeon Inter-App Harmony & System Integrity.
T3 Enforcement: Total test isolation of APPDATA, LOCALAPPDATA, and logs directories.
Prevents any test suite execution from corrupting or mutating real user settings/backups.
"""

import os
import tempfile
import sys

# Flag test execution
os.environ["SOKARA_TEST"] = "1"

# Create persistent test isolated environment directory for this test process run
_TEST_TEMP_ROOT = os.environ.get("SOKARA_TEST_TEMP_ROOT")
if not _TEST_TEMP_ROOT or not os.path.exists(_TEST_TEMP_ROOT):
    _TEST_TEMP_ROOT = tempfile.mkdtemp(prefix="sokara_test_isolated_")
    os.environ["SOKARA_TEST_TEMP_ROOT"] = _TEST_TEMP_ROOT

_TEST_APPDATA = os.path.join(_TEST_TEMP_ROOT, "AppData", "Roaming")
_TEST_LOCALAPPDATA = os.path.join(_TEST_TEMP_ROOT, "AppData", "Local")
os.makedirs(os.path.join(_TEST_APPDATA, "FPSBooster", "logs"), exist_ok=True)
os.makedirs(os.path.join(_TEST_LOCALAPPDATA, "FPSBooster"), exist_ok=True)

# Point environment to isolated directories
os.environ["APPDATA"] = _TEST_APPDATA
os.environ["LOCALAPPDATA"] = _TEST_LOCALAPPDATA

# If settings_store or profiles are already loaded, update their path constants immediately
if "core.settings_store" in sys.modules:
    import core.settings_store as ss
    ss.SETTINGS_DIR = os.path.join(_TEST_APPDATA, "FPSBooster")
    ss.SETTINGS_FILE = os.path.join(ss.SETTINGS_DIR, "settings.json")
    if hasattr(ss, "_settings_cache"):
        ss._settings_cache = None

if "core.profiles" in sys.modules:
    import core.profiles as cp
    if hasattr(cp, "_cached_profiles"):
        cp._cached_profiles = None

try:
    import tests.conftest_guard
except Exception:
    pass

try:
    import unittest
    from ._host_mocks import HostMocks

    _orig_testcase_run = unittest.TestCase.run
    if not hasattr(unittest.TestCase, "_ORIG_TESTCASE_RUN"):
        def _guarded_testcase_run(self, result=None):
            mod_name = getattr(self, "__module__", "")
            cls_name = getattr(self.__class__, "__name__", "")
            if "test_harness_subprocess_guard" in mod_name or "TestHarnessSubprocessGuard" in cls_name:
                return _orig_testcase_run(self, result)
            meth = getattr(self, getattr(self, "_testMethodName", ""), None)
            if getattr(self, "_NO_HOST_MOCKS", False) or getattr(self.__class__, "_NO_HOST_MOCKS", False) or getattr(meth, "_NO_HOST_MOCKS", False):
                return _orig_testcase_run(self, result)
            if "safe_exec_oem_encoding" in str(getattr(self, "_testMethodName", "")):
                return _orig_testcase_run(self, result)

            with HostMocks():
                return _orig_testcase_run(self, result)

        unittest.TestCase.run = _guarded_testcase_run
        unittest.TestCase._ORIG_TESTCASE_RUN = _orig_testcase_run
except Exception:
    pass
