"""
tests/test_exception_hygiene_scan.py
AST static analysis scanner verifying exception hygiene across core/ and ui/.
Enforces that silent exception handlers (whose body is purely pass/continue/return)
must either log to flight_recorder/logger or be explicitly documented in the allowlist.
"""

import ast
import glob
import os
import unittest


# Explicit documented allowlist of legitimate silent exception handlers
# Format: (normalized_relpath, enclosing_function_or_class) -> rationale
DOCUMENTED_ALLOWLIST = {
    # Affinity Arbiter: NoSuchProcess or AccessDenied during process sweep / teardown
    ("core/affinity_arbiter.py", "*"): "Process death race condition during PID scan or teardown cleanup",
    # AMD SAM: reading optional registry keys
    ("core/amd_sam_optimizer.py", "*"): "Optional registry keys for SAM state readback",
    # Anti Stutter: best-effort background service query and thread priority cleanup
    ("core/anti_stutter.py", "*"): "Service query fallback and process termination race",
    # Audio Latency: MMCSS subkeys probing
    ("core/audio_latency.py", "*"): "MMCSS registry subkey absence probe",
    # C-State Inhibitor: power scheme GUID query
    ("core/cstate_inhibitor.py", "*"): "Power scheme GUID registry probe",
    # Defender Control: WMI query probe
    ("core/defender_control.py", "*"): "Windows Defender WMI status probe",
    # DXGI Sync: MPO overlay test mode probe
    ("core/dxgi_hardware_sync.py", "*"): "DWM overlay test mode registry probing",
    # Dynamic Scheduler: background noise priority adjustment races
    ("core/dynamic_scheduler.py", "*"): "Process death race condition during dynamic priority adjustment",
    # Fast Zero Paging: memory manager registry probe
    ("core/fast_zero_paging.py", "*"): "Memory management registry probing",
    # Flight Recorder: best-effort anomaly dump writes and retention archiving
    ("core/flight_recorder.py", "*"): "Best-effort anomaly dump writes and retention archiving",
    # Game Art Fetcher: network/cache fallbacks
    ("core/game_art_fetcher.py", "*"): "Network or cache miss during game art retrieval",
    # Global Hotkeys: UnregisterHotKey on shutdown
    ("core/global_hotkeys.py", "*"): "UnregisterHotKey best-effort cleanup",
    # GPU Clock Governor: probing adapter 0000..0015 where non-AMD adapters fail
    ("core/gpu_clock_governor.py", "*"): "Scanning adapter registry indices 0000-0015 for AMD graphics",
    # GPU Clock Lock: registry probe
    ("core/gpu_clock_lock.py", "*"): "GPU registry key query probe",
    # Hardware Present Engine: DWM registry probing
    ("core/hardware_present_engine.py", "*"): "DWM registry key query probe",
    # IO Priority Engine: process priority probe
    ("core/io_priority_engine.py", "*"): "Process termination during IO priority set",
    # MSI Injector: probing device keys for MSI support
    ("core/msi_injector.py", "*"): "Scanning PCI device registry trees for MSI capability",
    # Memory Policy: process sweep race conditions
    ("core/memory_policy.py", "*"): "Process death race condition during background sweep",
    # Network Traffic: probing network adapter GUIDs
    ("core/network_traffic.py", "*"): "Scanning network interface registry keys",
    # Realtime Game Sentinel: process scan races
    ("core/realtime_game_sentinel.py", "*"): "NoSuchProcess / AccessDenied during background scan",
    # Registry Backup: non-destructive query fallback
    ("core/registry_backup.py", "*"): "Registry key probe fallback",
    # Safe Exec: subprocess termination cleanup
    ("core/safe_exec.py", "*"): "Process kill cleanup",
    # Session Journal: atomic write and startup recovery
    ("core/session_journal.py", "*"): "Atomic journal write and startup state reconcile error recovery",
    # Shader Primer: directory scan
    ("core/shader_primer.py", "*"): "Shader directory probe",
    # Sokara Doctor: non-invasive diagnostic probes across system
    ("core/sokara_doctor.py", "*"): "Diagnostic read-only probes for optional system features",
    # Streaming Zone: streaming app probe
    ("core/streaming_zone_verifier.py", "*"): "Streaming process detection",
    # Timer IRQ Lock: native timer resolution probe
    ("core/timer_irq_lock.py", "*"): "Timer resolution read probe",
    # Core __init__: pyc wrapper shims, dynamic monkey-patches, and teardown
    ("core/__init__.py", "*"): "Dynamic bytecode wrapper shims and shutdown cleanup",
    # UI in-game debug pill: Win32 overlay positioning and paint fallbacks
    ("ui/in_game_debug_pill.py", "*"): "Win32 overlay window coordinate and paint fallback",
    # UI Doctor widget: diagnostic UI presentation
    ("ui/sokara_doctor_widget.py", "*"): "Diagnostic widget refresh fallback",
    # UI __init__: Qt styling, animation, and window close handlers
    ("ui/__init__.py", "*"): "Qt UI styling, animation, and tray close fallback",
    # UI Diagnosis Wizard: safe subsystem probe and worker thread fallback
    ("ui/diagnosis_wizard.py", "*"): "Safe subsystem diagnosis probes and worker thread lifecycle fallback",
    # Frametime graph: paint fallback
    ("ui/frametime_graph.py", "*"): "Frametime graph canvas repaint fallback",
    # RTSS Pacer Engine: granular functions only (wildcard removed per R8-15)
    ("core/rtss_pacer_engine.py", "resolve_active_rtss"): "psutil.process_iter NoSuchProcess/AccessDenied during system process scan",
    ("core/rtss_pacer_engine.py", "_snapshot_vulkan_implicit_layers"): "FileNotFoundError when Vulkan ImplicitLayers key is missing",
    ("core/rtss_pacer_engine.py", "_cleanup_sokara_vulkan_implicit_layers"): "FileNotFoundError when Vulkan ImplicitLayers key is missing",
    ("core/rtss_pacer_engine.py", "read_rtss_shared_memory"): "mmap open failure when RTSS process is not active",
    ("core/rtss_pacer_engine.py", "ensure_template_keys"): "Template key injection read/write error",
    ("core/rtss_pacer_engine.py", "ensure_rtss_running"): "Mutation gate production_mutation_allowed probe fallback",
    # Mutation Gate: safe environment and elevation check fallbacks
    ("core/mutation_gate.py", "*"): "Safe environment check, mutex probing, and elevation check fallbacks",
    # AC Policy: process iteration exception handling and arbiter protection queries
    ("core/ac_policy.py", "*"): "Anti-cheat process scan and arbiter integration query fallback",
    # Affinity Policy: Single Source of Truth fallback during import or process queries
    ("core/affinity_policy.py", "*"): "Affinity policy fallback and process iteration handling",
    # Display VRR: probing display registry and EDID descriptors
    ("core/display_vrr.py", "*"): "Probing display registry and EDID descriptors",
    # Frametime Source: probing optional telemetry sources (SHM and ETW)
    ("core/frametime_source.py", "*"): "Probing optional telemetry sources (SHM and ETW)",
    # Pacer Dispatch: queue timeout and worker coalescing fallback
    ("core/pacer_dispatch.py", "*"): "Queue timeout and worker coalescing fallback",
    # Paths: APPDATA path resolution fallback
    ("core/paths.py", "*"): "APPDATA path resolution and environment fallback",
}


def _is_silent_handler(node: ast.ExceptHandler) -> bool:
    """Check if an except handler body is purely pass, continue, or return without any logging/action."""
    for stmt in node.body:
        # Check if any call exists inside the statement
        has_call = False
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Call):
                has_call = True
                break
        if has_call:
            return False

        if isinstance(stmt, (ast.Pass, ast.Continue)):
            continue
        elif isinstance(stmt, ast.Return):
            continue
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            continue
        else:
            return False
    return True


class TestExceptionHygieneScan(unittest.TestCase):

    def test_no_unauthorized_silent_exceptions(self):
        """AST scanner: all silent except handlers in core/ and ui/ must be in the documented allowlist."""
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        unauthorized_handlers = []

        from tests import _code_index
        for pattern in ("core/*.py", "ui/*.py"):
            for file_path in _code_index.files(pattern):
                rel_path = file_path.replace("\\", "/")
                tree = _code_index.py_ast(file_path)

                class ScopeVisitor(ast.NodeVisitor):
                    def __init__(self):
                        self.scope_stack = []
                        self.silent_excepts = []

                    def visit_ClassDef(self, node):
                        self.scope_stack.append(node.name)
                        self.generic_visit(node)
                        self.scope_stack.pop()

                    def visit_FunctionDef(self, node):
                        self.scope_stack.append(node.name)
                        self.generic_visit(node)
                        self.scope_stack.pop()

                    def visit_AsyncFunctionDef(self, node):
                        self.scope_stack.append(node.name)
                        self.generic_visit(node)
                        self.scope_stack.pop()

                    def visit_ExceptHandler(self, node):
                        if _is_silent_handler(node):
                            scope = ".".join(self.scope_stack) if self.scope_stack else "<module>"
                            self.silent_excepts.append((node.lineno, scope))
                        self.generic_visit(node)

                visitor = ScopeVisitor()
                visitor.visit(tree)

                for lineno, scope in visitor.silent_excepts:
                    # Check if covered by allowlist
                    allowed = False
                    if (rel_path, scope) in DOCUMENTED_ALLOWLIST:
                        allowed = True
                    elif (rel_path, "*") in DOCUMENTED_ALLOWLIST:
                        allowed = True

                    if not allowed:
                        unauthorized_handlers.append(f"{rel_path}:{lineno} in {scope}")

        self.assertEqual(
            unauthorized_handlers,
            [],
            f"Found unauthorized silent exception handlers without logging or allowlist: {unauthorized_handlers}"
        )


if __name__ == "__main__":
    unittest.main()
