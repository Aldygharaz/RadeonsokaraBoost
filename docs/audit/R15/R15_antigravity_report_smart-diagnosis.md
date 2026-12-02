# AUDIT REPORT ROUND 15: SMART DIAGNOSIS WIZARD & SOKARA DOCTOR HARDENING

## 1. Executive Summary
- **Target Subsystems**: `ui/diagnosis_wizard.py`, `core/sokara_doctor.py`, `ui/__init__.py`.
- **Primary Objective**: Hardening Smart Diagnosis Wizard and Sokara Doctor triage engine against AMD Adrenalin driver TDR (`amdkmdag.sys`), WattMan custom tuning conflicts, Windows OS kernel stability risks, main GUI thread freezes, and unhandled subsystem scan exceptions.
- **Rules Compliance**: Zero Unicode emojis, zero file deletions, strict asynchronous execution, safe rollback integration.

---

## 2. Identified Vulnerabilities & Technical Resolutions

| ID | Issue / Risk Area | Root Cause | Impact | Technical Resolution |
|---|---|---|---|---|
| SEC-01 | Absence of Python source file (`diagnosis_wizard.py`) | Only bytecode `diagnosis_wizard.pyc` existed in workspace. | High maintainability and debugging barrier; opaque runtime behavior. | Authored 38.7 KB clean, typed Python source file `ui/diagnosis_wizard.py` while preserving `.pyc`. |
| AMD-01 | AMD Driver TDR (`amdkmdag.sys`) during game runtime | Triage repairs wrote directly to driver registry keys (`0000`) while 3D swapchains were rendering. | GPU driver crash, blank screen, or system freeze. | Integrated `realtime_game_sentinel.get_active_game_info()`. If 3D game is running, driver registry writes are clamped/deferred with safe user warning. |
| AMD-02 | WattMan Custom Tuning Overwrite | Doctor flagged GPU clock deviation as an anomaly when user had custom undervolt/overclock profiles. | Overwrote custom WattMan profiles with stock target clocks. | Integrated `gpu_clock_governor.is_custom_tuning_active()`. Returns `HARMONIZED` status without forcing overwrite. |
| AMD-03 | Hardcoded FRTC Registry Drift Repair | `repair_frtc_registry_drift` forced 120 FPS unconditionally. | Overwrote user 144Hz/240Hz frame rate limits and forced cap even when Frame Pacer was disabled. | Dynamically queries `settings_store`. Zeros FRTC if pacer is off, or applies user-configured `target_fps`. |
| WIN-01 | Subsystem Scan Crash on Missing WMI/Registry | Unhandled exceptions in any of 18 diagnostic subsystem checks aborted entire scan. | Application crash or blank scan results. | Wrapped all 18 subsystem scanners in isolated `try...except Exception` blocks with granular error fallbacks. |
| WIN-02 | Main GUI Thread Freeze during Individual Fixes | Individual repair buttons executed synchronous repair routines directly on Qt GUI thread. | OS marked window as "Not Responding" during multi-second registry/service tasks. | Implemented `DiagnosisSingleFixWorker(QThread)` for asynchronous single-item execution. |
| WIN-03 | Unhandled Elevation Rights | Registry repairs failed silently on non-elevated user accounts. | Incomplete repairs and inconsistent UI state. | Added Admin Elevation Badge (`ADMIN: OK` / `ADMIN: LIMITED (ELEVATION REQUIRED)`). |
| WIN-04 | Race Condition During Fix Execution | Scan and Rollback buttons remained clickable while automated repairs were actively writing. | Registry write collisions and corrupted state. | UI controls (`btn_rescan`, `btn_rollback`, fix buttons) disable atomically during active repairs. |
| WIN-05 | Ungraceful Process Teardown | Diagnosis background threads continued executing when application window closed. | Zombie threads or `QThread: Destroyed while thread is still running` crash. | Hooked `MainWindow._execute_full_system_teardown` to invoke `diagnosis_page.cleanup()`. |
| UI-01 | Math Domain Error on Empty Subsystem Total | Division by zero in score calculation when total subsystems was 0. | `ZeroDivisionError` crashing UI score render. | Replaced calculation with `safe_total = max(1, total)`. |
| UI-02 | Semantic Color Signature Mismatch | Called `theme.get_semantic_color_for_value(score, 85, 60, higher_is_better=True)`. | `TypeError` crashing health score gauge render. | Corrected call signature to `theme.get_semantic_color_for_value(score, 85, 60, invert=True)`. |
| UI-03 | Missing Rollback Access in Wizard View | Users had no direct way to revert diagnosis optimizations without switching views. | Workflow friction and delayed recovery. | Integrated dedicated `Rollback Tweaks` button in header toolbar wired to `optimizer.rollback_all_optimizations()`. |
| DSK-01 | Redundant File Writes in Sound Feedback Repair | `repair_sound_feedback` rewrote file to disk on every scan even when valid. | Unnecessary disk I/O and potential file lock errors. | Validates file existence and byte size (335 bytes) before triggering write. |
| STD-01 | Unicode Emojis in Reports & Prompts | Markdown reports and UI labels contained Unicode emojis. | Violated strict anti-emote project standards. | Replaced all emojis with standardized bracketed status tags: `[PASS]`, `[WARN]`, `[FAIL]`, `[NOMINAL]`, `[ACTIVE]`. |

---

## 3. Subsystem Diagnostics Matrix (18 Checks)

1. `gpu_clock`: Dynamic clock governor harmonization with WattMan.
2. `amd_driver`: Driver registry key integrity and branch detection.
3. `dxgi_iflip`: Hardware Independent Flip queue and DWM presentation mode.
4. `game_mode`: Windows Game Mode registry flags (`AllowAutoGameMode`).
5. `display_refresh`: Current display panel refresh rate against maximum EDID capability.
6. `power_plan`: High Performance / Ultimate Performance power scheme alignment.
7. `pstate`: Processor minimum/maximum performance states.
8. `timer_res`: High-precision multimedia timer resolution (0.5ms - 1.0ms).
9. `hags`: Hardware-Accelerated GPU Scheduling state.
10. `frtc_cap`: Frame Rate Target Control registry synchronization.
11. `ram_standby`: Standby memory cache saturation and purge availability.
12. `cleanmgr`: Temporary shader cache and system drive space.
13. `gpu_sched`: Direct3D graphics priority and GPU scheduling queue.
14. `core_isolation`: Memory Integrity / HVCI virtualization overhead status.
15. `amd_services`: AMD Crash Defender and External Events utility status.
16. `sys_integrity`: DISM / SFC baseline system integrity verification.
17. `rtss_sync`: RivaTuner Statistics Server hook coordination.
18. `vram_budget`: Video memory allocation headroom and paging threshold.

---

## 4. Verification & Test Metrics
- Unit test suite: `tests/test_round15_smart_diagnosis_hardening.py`
  - Total tests: 10
  - Passed: 10
  - Failed: 0
  - Execution time: 1.75s
- Test coverage areas:
  - Source file existence and non-zero size.
  - Active game running guard preventing driver crashes.
  - WattMan custom profile harmonization.
  - Asynchronous single-fix worker execution.
  - Score calculation zero-division immunity.
  - Dynamic FRTC registry drift repair without hardcoded 120 FPS.
  - Sound feedback idempotent disk write check.
  - Clean emoji-free markdown report generation.
  - UI cleanup method lifecycle termination.
  - Admin elevation status reporting.
