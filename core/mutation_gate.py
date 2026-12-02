"""
core/mutation_gate.py
Single Source of Truth for Mutation Authorization Guard (R21-03, R22-03, R22-04).
Ensures hardware/system mutators only execute within:
1. Active official application process holding sys._rb_mutex (main.py).
2. Authorized CLI execution such as Sokara Doctor CLI via authorize_mutations().
3. Official isolated test environment verified by core._env.is_test_environment().
Fails closed on any import or execution failure outside test environment.
"""

import sys
import os
import ctypes
from typing import Optional


def is_mutation_authorized() -> bool:
    """Check if process was explicitly authorized via authorize_mutations()."""
    return bool(getattr(sys, "_rb_mutation_authorized", None))


def production_mutation_allowed() -> bool:
    """
    Evaluates whether system mutations (RTSS, powercfg, registry, FRTC) are permitted.
    Fail-closed by default.
    """
    # R29-02: Never allow production mutations during build process
    if os.environ.get("SOKARA_BUILD") == "1":
        return False
    try:
        from core import _env
        if _env.is_test_environment():
            return True
    except Exception:
        pass

    # 1. Main Application Process with active mutex or permanent app marker (R23-02)
    if getattr(sys, "_rb_app_process", False):
        return True

    if getattr(sys, "_rb_mutex", None) is not None:
        return True

    # 2. Authorized CLI process (e.g. Sokara Doctor CLI --repair/--heal)
    if is_mutation_authorized():
        return True

    return False


def authorize_mutations(reason: str) -> bool:
    """
    Authorizes system mutations for standalone official tooling (R22-03).
    Requirements:
    1. Process must be elevated (Administrator).
    2. Main application instance must NOT be running concurrently (checked via mutex).
    """
    # Check test environment bypass for testing authorize_mutations logic
    try:
        from core import _env
        if _env.is_test_environment():
            # In test environment, allow mocking or direct grant
            sys._rb_mutation_authorized = str(reason or "test_authorized")
            return True
    except Exception:
        pass

    # Step 1: Elevation check
    is_admin = False
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "shell32"):
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        is_admin = False

    if not is_admin:
        try:
            from core import flight_recorder
            flight_recorder.record_event(
                "MUTATION_AUTH", "AUTH_REFUSED_NOT_ADMIN",
                f"Mutation authorization refused for '{reason}': process is not elevated",
                level="WARN"
            )
        except Exception:
            pass
        return False

    # Step 2: Main app concurrency check (MUTEX check)
    app_running = False
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "kernel32"):
            # SYNCHRONIZE = 0x00100000
            h_mutex = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, "Sokara_RadeonBoost_GodTier_Mutex")
            if h_mutex:
                ctypes.windll.kernel32.CloseHandle(h_mutex)
                app_running = True
    except Exception:
        app_running = False

    if app_running:
        try:
            from core import flight_recorder
            flight_recorder.record_event(
                "MUTATION_AUTH", "AUTH_REFUSED_APP_RUNNING",
                f"Mutation authorization refused for '{reason}': main application is currently running",
                level="WARN"
            )
        except Exception:
            pass
        return False

    # Authorization granted
    sys._rb_mutation_authorized = str(reason or "authorized_cli")
    try:
        from core import flight_recorder
        flight_recorder.record_event(
            "MUTATION_AUTH", "MUTATION_AUTHORIZED",
            f"System mutations authorized for CLI: {sys._rb_mutation_authorized}",
            level="INFO"
        )
    except Exception:
        pass
    return True
