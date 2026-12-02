# -*- coding: utf-8 -*-
"""
Environment and execution runtime detection utilities.
Unified definition to prevent test-heuristic bleed into production release builds (R8-05).
"""
import os
import sys

_TEST_MODE_LATCHED = (os.environ.get("SOKARA_TEST") == "1" and not getattr(sys, "frozen", False))

def is_test_environment() -> bool:
    """
    Check strictly if execution is under an active automated test suite.
    Production release builds (frozen or normal run) MUST NOT trigger test mode
    just because a library or dependency imported unittest/pytest.
    Latched at startup to prevent environment wipe from exposing host files (R33-06).
    """
    if getattr(sys, "frozen", False):
        return False
    global _TEST_MODE_LATCHED
    if _TEST_MODE_LATCHED:
        return True
    if os.environ.get("SOKARA_TEST") == "1":
        _TEST_MODE_LATCHED = True
        return True
    return False
