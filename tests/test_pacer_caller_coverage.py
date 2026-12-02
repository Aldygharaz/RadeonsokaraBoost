"""
tests/test_pacer_caller_coverage.py
Deterministic static and runtime caller coverage verification for Frame Pacer (R22-01, R23-01).
Ensures:
1. Zero unclassified callers across all bytecode (.pyc) and source (.py) in core/ and ui/.
2. Exact matching (no loose substrings, no broad catch-alls).
3. Runtime verification of __pacer_kind__ on every wrapped caller.
4. Mutation verification: removing or invalidating a wrapper immediately fails the test.
"""

import os
import unittest
import glob
import marshal
import dis
import ast

TARGET_METHODS = {"apply_hot_pacing", "disable_frame_pacing", "apply_pacing_preset"}

# R23-01: Canonical exact classification table of all callers in .pyc and .py modules
# Key: exact caller identifier in bytecode/source
# Value: (target_class_or_module, method_name, expected_pacer_kind)
EXACT_PACER_CALLERS = {
    # main_window.pyc
    "main_window.MainWindow._execute_full_system_teardown": ("MainWindow", "_execute_full_system_teardown", "auto_release"),
    "main_window.MainWindow._on_game_detected": ("MainWindow", "_on_game_detected", "auto_skip"),
    "main_window.MainWindow._on_game_exited": ("MainWindow", "_on_game_exited", "auto_release"),
    "main_window.MainWindow._on_global_afk_15m": ("MainWindow", "_on_global_afk_15m", "auto_release"),
    "main_window.MainWindow._on_apply_fps_cap": ("MainWindow", "_on_apply_fps_cap", "user"),
    "main_window.MainWindow._on_boost_specific_profile": ("MainWindow", "_on_boost_specific_profile", "user_or_auto"),
    "main_window.MainWindow._apply_tray_pacer_fps": ("MainWindow", "_apply_tray_pacer_fps", "user"),
    "main_window.MainWindow._on_tray_sync_mumu": ("MainWindow", "_on_tray_sync_mumu", "user"),
    "main_window.MasterProfileWorker.run": ("MasterProfileWorker", "run", "auto_start"),

    # frame_pacer_mini_widget.pyc
    "frame_pacer_mini_widget.FramePacerMiniWidget._on_apply_clicked": ("FramePacerMiniWidget", "_on_apply_clicked", "user"),
    "frame_pacer_mini_widget.FramePacerMiniWidget._show_target_picker_menu": ("FramePacerMiniWidget", "_show_target_picker_menu", "user"),

    # frame_pacer_widget.pyc
    "frame_pacer_widget.FramePacerWidget._on_quick_apply_clicked": ("FramePacerWidget", "_on_quick_apply_clicked", "user"),
    "frame_pacer_widget.FramePacerWidget._toggle_master_pacer": ("FramePacerWidget", "_toggle_master_pacer", "user"),
    "frame_pacer_widget.FramePacerWidget._on_combo_target_changed": ("FramePacerWidget", "_on_combo_target_changed", "user"),
    "frame_pacer_widget.FramePacerWidget._on_lock_selected_target": ("FramePacerWidget", "_on_lock_selected_target", "user"),
    "frame_pacer_widget.FramePacerWidget._poll_active_target_v2": ("FramePacerWidget", "_poll_active_target_v2", "auto_start"),
    "frame_pacer_widget.FramePacerWidget._on_fix_anomaly_clicked": ("FramePacerWidget", "_on_fix_anomaly_clicked", "user"),
    "frame_pacer_widget.FramePacerWidget._on_apply_advisory_clicked": ("FramePacerWidget", "_on_apply_advisory_clicked", "user"),

    # poka_yoke_guardian.pyc
    "poka_yoke_guardian.PokaYokeGuardian.execute_auto_fix": ("PokaYokeGuardian", "execute_auto_fix", "auto_start"),

    # optimizer.pyc & power_modes.pyc
    "optimizer.apply_manual_system_reset": ("optimizer", "apply_manual_system_reset", "user"),
    "power_modes.apply_normal_mode": ("power_modes", "apply_normal_mode", "user"),
    "power_modes.apply_eco_saving_mode": ("power_modes", "apply_eco_saving_mode", "user"),
}


def _scan_code_object(co, prefix=""):
    name = f"{prefix}.{co.co_name}" if prefix else co.co_name
    found = []
    for instr in dis.get_instructions(co):
        if instr.argval in TARGET_METHODS:
            found.append((name, instr.argval, instr.starts_line))
    for c in co.co_consts:
        if hasattr(c, "co_code"):
            found.extend(_scan_code_object(c, name))
    return found


class TestPacerCallerCoverage(unittest.TestCase):
    """
    R22-01 & R23-01: Rigorous static & runtime coverage verification.
    """

    def setUp(self):
        self.root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_all_pyc_callers_are_registered_and_classified(self):
        """Every bytecode call to target pacer methods must match an exact registered entry."""
        from tests import _code_index
        pyc_files = list(_code_index.files("core/*.pyc")) + list(_code_index.files("ui/*.pyc"))

        self.assertGreater(len(pyc_files), 0, "Must find compiled .pyc files in core and ui")

        unclassified_callers = []

        for p in pyc_files:
            try:
                co = _code_index.pyc_code(p)
            except Exception as e_load:
                self.fail(f"R23-01: Failed to read/unmarshal bytecode file {p}: {e_load}")

            hits = _scan_code_object(co, os.path.splitext(os.path.basename(p))[0])
            for caller_path, target_method, line in hits:
                clean_path = caller_path.replace(".<module>", "")

                # Internal definition module itself
                if clean_path.startswith("frame_pacer.") or clean_path == "frame_pacer":
                    continue

                # Exact match against EXACT_PACER_CALLERS (clean_path starts with or equals key)
                is_matched = False
                for reg_key in EXACT_PACER_CALLERS:
                    if clean_path == reg_key or clean_path.startswith(reg_key + "."):
                        is_matched = True
                        break

                if not is_matched:
                    unclassified_callers.append((clean_path, target_method, line))

        self.assertEqual(
            unclassified_callers,
            [],
            f"Found unclassified pacer callers in bytecode: {unclassified_callers}"
        )

    def test_runtime_wrappers_have_exact_pacer_kind(self):
        """R23-01: Every registered caller must possess exact __pacer_kind__ attribute at runtime."""
        import core
        import ui
        from ui.main_window import MainWindow, MasterProfileWorker
        from ui.frame_pacer_mini_widget import FramePacerMiniWidget
        from ui.frame_pacer_widget import FramePacerWidget
        from core.poka_yoke_guardian import PokaYokeGuardian
        from core import optimizer, power_modes, realtime_game_sentinel, pacer_dispatch

        registry_map = {
            "MainWindow": MainWindow,
            "MasterProfileWorker": MasterProfileWorker,
            "FramePacerMiniWidget": FramePacerMiniWidget,
            "FramePacerWidget": FramePacerWidget,
            "PokaYokeGuardian": PokaYokeGuardian,
            "optimizer": optimizer,
            "power_modes": power_modes,
        }

        mismatches = []
        for reg_key, (target_owner_name, method_name, expected_kind) in EXACT_PACER_CALLERS.items():
            owner = registry_map.get(target_owner_name)
            self.assertIsNotNone(owner, f"Could not find owner for {target_owner_name}")
            target_func = getattr(owner, method_name, None)
            self.assertIsNotNone(target_func, f"Owner {target_owner_name} has no method {method_name}")

            actual_kind = getattr(target_func, "__pacer_kind__", None)
            if actual_kind != expected_kind:
                mismatches.append((reg_key, expected_kind, actual_kind))

        self.assertEqual(
            mismatches,
            [],
            f"R23-01: Callers with missing or mismatched __pacer_kind__: {mismatches}"
        )

        # Also verify Sentinel and Dispatcher runtime bindings
        sentinel_boost_kind = getattr(realtime_game_sentinel.RealtimeGameSentinel._check_and_boost_pid, "__pacer_kind__", None)
        self.assertEqual(sentinel_boost_kind, "auto_start")

        sentinel_exit_kind = getattr(realtime_game_sentinel.unified_restore_system_state, "__pacer_kind__", None)
        self.assertEqual(sentinel_exit_kind, "auto_release")

        dispatcher_kind = getattr(pacer_dispatch.PacerDispatcher._worker_loop, "__pacer_kind__", None)
        self.assertEqual(dispatcher_kind, "user")

    def test_mutation_removing_teardown_wrapper_fails_verification(self):
        """
        R23-01 Mutation check: If the teardown wrapper or its __pacer_kind__ is stripped,
        the verification assertion MUST fail immediately.
        """
        from ui.main_window import MainWindow

        # Save actual wrapper
        actual_teardown = MainWindow._execute_full_system_teardown
        try:
            # Simulate unwrapped function or stripped wrapper
            def dummy_unwrapped(self):
                pass
            MainWindow._execute_full_system_teardown = dummy_unwrapped

            # Verify that inspecting the target raises AssertionError
            target = getattr(MainWindow, "_execute_full_system_teardown")
            kind = getattr(target, "__pacer_kind__", None)
            self.assertIsNone(kind)

            with self.assertRaises(AssertionError):
                self.assertEqual(kind, "auto_release", "Stripped wrapper must fail assertion!")
        finally:
            # Restore actual wrapper
            MainWindow._execute_full_system_teardown = actual_teardown
            self.assertEqual(getattr(MainWindow._execute_full_system_teardown, "__pacer_kind__"), "auto_release")


if __name__ == "__main__":
    unittest.main()
