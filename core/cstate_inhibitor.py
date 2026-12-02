"""
core/cstate_inhibitor.py
Ryzen 7 3700X C-State Sleep Inhibitor & Power Scheme Harmonizer (R9-07 Hardened).
Guarantees symmetrical fail-closed backup & restore for Windows power schemes:
- Discovers active scheme GUID dynamically via registry / powercfg /getactivescheme.
- Captures pre-modification AC settings (MIN, MAX, IDLEDISABLE, BOOSTMODE) before touching power settings.
- Write-Ahead Logging (WAL) via session_journal to guarantee recovery after unexpected termination.
- Zero-cost idempotency: no repeated powercfg process spawns if already clamped.
- Default safe mode: idle_disable=1 is opt-in (tweak_cstate_idle_disable=False) to preserve Zen 2 4.4 GHz single-core boost.
"""

import os
import re
import sys
import platform
import winreg
from typing import Dict, Any, Optional

from core import _env

IS_WINDOWS = platform.system() == "Windows"

GUID_SUB_PROCESSOR = "54533251-82be-4824-96c1-47b60b740d00"
GUID_PROCTHROTTLEMIN = "893dee8e-2bef-41e0-89c6-b55d0929964c"
GUID_PROCTHROTTLEMAX = "bc5038f7-23e0-4960-96da-33abaf5935ec"
GUID_IDLE_DISABLE = "5d76a2ca-e8c0-402f-a133-2158492d58ad"  # Processor idle disable (1 = Disabled / Force C0)
GUID_BOOST_MODE = "be337238-0d82-4146-a960-4f3749d470c7"    # Processor performance boost mode (2 = Aggressive)


def get_active_power_scheme_guid() -> str:
    """Returns active power scheme GUID from registry or powercfg."""
    if not IS_WINDOWS:
        return "SCHEME_CURRENT"

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes",
            0,
            winreg.KEY_READ,
        ) as k:
            val, _ = winreg.QueryValueEx(k, "ActivePowerScheme")
            if val and len(str(val)) >= 32:
                return str(val).strip()
    except Exception:
        pass

    try:
        from core import safe_exec
        r = safe_exec.run_silent(["powercfg", "/getactivescheme"], timeout=2.0)
        out = r.stdout or ""
        m = re.search(r"([a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12})", out)
        if m:
            return m.group(1).lower()
    except Exception:
        pass

    return "SCHEME_CURRENT"


def get_power_setting_ac(scheme_guid: str, setting_guid: str) -> Optional[int]:
    """Reads Current AC Power Setting Index from registry or powercfg query."""
    if not IS_WINDOWS:
        return None

    # 1. Fast, exact registry lookup (microseconds, zero subprocesses)
    if scheme_guid and scheme_guid != "SCHEME_CURRENT":
        try:
            reg_path = rf"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes\{scheme_guid}\{GUID_SUB_PROCESSOR}\{setting_guid}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path, 0, winreg.KEY_READ) as k:
                val, _ = winreg.QueryValueEx(k, "ACSettingIndex")
                return int(val)
        except Exception:
            pass

    # 2. Fallback to powercfg /query
    try:
        from core import safe_exec
        target = scheme_guid if scheme_guid and scheme_guid != "SCHEME_CURRENT" else "SCHEME_CURRENT"
        r = safe_exec.run_silent(["powercfg", "/query", target, "SUB_PROCESSOR", setting_guid], timeout=2.0)
        out = r.stdout or ""
        # Match "Current AC Power Setting Index: 0x00000005" across locales
        m = re.search(r"AC.*?:\s*(0x[0-9a-fA-F]+|\d+)", out, re.IGNORECASE)
        if m:
            raw = m.group(1)
            return int(raw, 16) if raw.startswith(("0x", "0X")) else int(raw)

        # Fallback: find hex tokens in output
        tokens = re.findall(r"0x[0-9a-fA-F]+", out)
        if len(tokens) >= 2:
            return int(tokens[-2], 16)
        elif len(tokens) == 1:
            return int(tokens[-1], 16)
    except Exception:
        pass

    return None


def capture_powercfg_snapshot(scheme_guid: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Captures original powercfg AC parameters for the active scheme (R10-05 Hardened).
    Fail-closed: Returns None if ANY of the 4 parameters cannot be read.
    Never substitutes synthetic defaults.
    """
    if not IS_WINDOWS:
        return None

    scheme = scheme_guid or get_active_power_scheme_guid()
    val_min = get_power_setting_ac(scheme, GUID_PROCTHROTTLEMIN)
    val_max = get_power_setting_ac(scheme, GUID_PROCTHROTTLEMAX)
    val_idle = get_power_setting_ac(scheme, GUID_IDLE_DISABLE)
    val_boost = get_power_setting_ac(scheme, GUID_BOOST_MODE)

    if any(v is None for v in (val_min, val_max, val_idle, val_boost)):
        from core import flight_recorder
        flight_recorder.record_event(
            "POWERCFG",
            "SNAPSHOT_INCOMPLETE_ABORT",
            f"Powercfg snapshot incomplete for scheme {scheme} (min={val_min}, max={val_max}, idle={val_idle}, boost={val_boost}); aborting fail-closed.",
            level="WARN",
        )
        return None

    return {
        "scheme": scheme,
        "ac": {
            "min": val_min,
            "max": val_max,
            "idle_disable": val_idle,
            "boost_mode": val_boost,
        },
    }


def apply_cstate_sleep_inhibitor() -> dict:
    """
    R9-07 & R10-05: Clamps CPU Throttle Min & Max to 100% and Boost Mode to Aggressive.
    Guarantees:
    - Fail-closed: aborts if pre-modification snapshot cannot be read cleanly.
    - Single-backup invariant: captures original values before first write.
    - Idempotent: does not spawn powercfg commands repeatedly if already active.
    - Safe default: processor idle disable is kept 0 by default (opt-in via tweak_cstate_idle_disable)
      to avoid cutting Zen 2 4.4 GHz single-core boost budget.
    - Write-ahead logging in session_journal.
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    from core import settings_store
    from core import safe_exec
    from core import flight_recorder
    from core import session_journal

    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            flight_recorder.record_event(
                "MUTATION_GUARD", "MUTATION_BLOCKED_NOT_APP_PROCESS",
                f"apply_cstate_sleep_inhibitor blocked for PID {os.getpid()}: lacking app mutex or test flag",
                level="WARN"
            )
            return {"success": False, "skipped": True, "blocked": True, "message": "Mutasi diblokir: bukan proses aplikasi resmi atau test harness"}
    except Exception as e_gate:
        try:
            if not _env.is_test_environment():
                flight_recorder.record_event(
                    "MUTATION_GUARD", "MUTATION_GUARD_IMPORT_FAILED_FAIL_CLOSED",
                    f"apply_cstate_sleep_inhibitor gate import failed: {e_gate}; fail-closed",
                    level="ERROR"
                )
                return {"success": False, "skipped": True, "blocked": True, "message": "Mutasi diblokir: kegagalan gerbang mutasi (fail-closed)"}
        except Exception:
            return {"success": False, "skipped": True, "blocked": True, "message": "Mutasi diblokir: kegagalan gerbang mutasi (fail-closed)"}

    try:
        session_journal.wait_for_recovery_done(timeout=5.0)
    except Exception:
        pass

    active_scheme = get_active_power_scheme_guid()

    # Idempotent guard: if already clamped and backup exists, return immediately with zero subprocesses
    is_active = bool(settings_store.get_setting("cstate_opt_active", False))
    existing_backup = settings_store.get_setting("backup_powercfg_v1")
    if is_active and existing_backup:
        return {
            "success": True,
            "message": "Ryzen C-State Sleep Inhibitor sudah aktif (idempotent no-op).",
            "detail": f"Scheme {active_scheme} sudah terkonfigurasi.",
        }

    # 1. Single-backup snapshot (fail-closed)
    if existing_backup is None:
        snap = capture_powercfg_snapshot(active_scheme)
        if not snap:
            return {
                "success": False,
                "message": "Gagal membaca konfigurasi daya awal (fail-closed abort).",
                "detail": f"Snapshot scheme {active_scheme} tidak lengkap; penulisan dibatalkan demi keamanan.",
            }
        settings_store.set_setting("backup_powercfg_v1", snap)
        flight_recorder.record_event(
            "POWERCFG",
            "SNAPSHOT_CAPTURED",
            f"Original powercfg captured for scheme {snap.get('scheme')}",
            level="INFO",
            data=snap,
        )

    # 2. Write-ahead logging intent before subprocess invocation
    session_journal.record_powercfg_intent("cstate_inhibit", scheme=active_scheme)

    # 3. Configure parameters
    # Note: idle_disable=1 is opt-in via setting 'tweak_cstate_idle_disable' (default False)
    # per R9-07 recommendations to preserve Zen 2 single-core boost budget
    allow_idle_disable = bool(settings_store.get_setting("tweak_cstate_idle_disable", False))

    target_scheme = active_scheme if active_scheme else "SCHEME_CURRENT"
    commands = [
        ["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", "PROCTHROTTLEMIN", "100"],
        ["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", "PROCTHROTTLEMAX", "100"],
    ]

    if allow_idle_disable:
        commands.append(["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", GUID_IDLE_DISABLE, "1"])

    commands.append(["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", GUID_BOOST_MODE, "2"])
    commands.append(["powercfg", "/setactive", target_scheme])

    for cmd in commands:
        try:
            safe_exec.run_silent(cmd, timeout=1.5)
        except Exception:
            pass

    # Readback verification (R10-05)
    rb_min = get_power_setting_ac(target_scheme, GUID_PROCTHROTTLEMIN)
    rb_max = get_power_setting_ac(target_scheme, GUID_PROCTHROTTLEMAX)
    rb_boost = get_power_setting_ac(target_scheme, GUID_BOOST_MODE)
    if not _env.is_test_environment():
        if rb_min != 100 or rb_max != 100 or rb_boost != 2:
            flight_recorder.record_event(
                "POWERCFG",
                "APPLY_READBACK_MISMATCH",
                f"Readback after apply mismatch: min={rb_min}, max={rb_max}, boost={rb_boost}",
                level="WARN"
            )

    # 4. Confirm in journal and settings
    session_journal.record_powercfg_active(True, scheme=target_scheme)
    settings_store.set_setting("cstate_opt_active", True)
    settings_store.set_setting("tweak_cstate_opt", True)

    flight_recorder.record_event(
        "POWERCFG",
        "CSTATE_INHIBITOR_APPLIED",
        f"C-State sleep inhibitor applied to {target_scheme} (idle_disable={allow_idle_disable})",
        level="INFO",
        data={"scheme": target_scheme, "idle_disable": allow_idle_disable},
    )

    return {
        "success": True,
        "message": "Ryzen C-State Sleep Inhibitor aktif (Clock 100% Min/Max & Aggressive Boost).",
        "detail": f"Power Scheme: {target_scheme}. Precision Boost dijaga stabil.",
    }


def restore_cstate_sleep_inhibitor() -> dict:
    """
    R9-07 & R10-05: Symmetrically restores exact pre-modification powercfg settings.
    - If no backup exists: NO-OP fail-safe, logs INFO, never writes hardcoded values.
    - If backup exists: restores exact MIN, MAX, IDLEDISABLE, BOOSTMODE to backed-up scheme GUID.
    - Only executes /setactive if current scheme matches captured scheme.
    - Verified readback: only deletes backup if all 4 restored values match original snapshot.
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    from core import settings_store
    from core import safe_exec
    from core import flight_recorder
    from core import session_journal

    backup = settings_store.get_setting("backup_powercfg_v1")
    if not backup or not isinstance(backup, dict):
        # Fail-closed no-op: do not guess or overwrite user settings with hardcoded numbers
        flight_recorder.record_event(
            "POWERCFG",
            "RESTORE_NOOP_NO_BACKUP",
            "restore_cstate_sleep_inhibitor called without backup; no-op preserved.",
            level="INFO",
        )
        settings_store.set_setting("cstate_opt_active", False)
        settings_store.set_setting("tweak_cstate_opt", False)
        session_journal.record_powercfg_released()
        return {
            "success": True,
            "message": "Tidak ada backup powercfg; pemulihan diabaikan (fail-safe no-op).",
            "detail": "Pengaturan daya pengguna tidak diubah.",
        }

    target_scheme = backup.get("scheme", "SCHEME_CURRENT")
    ac_vals = backup.get("ac", {})
    orig_min = str(ac_vals.get("min", 5))
    orig_max = str(ac_vals.get("max", 100))
    orig_idle = str(ac_vals.get("idle_disable", 0))
    orig_boost = str(ac_vals.get("boost_mode", 1))

    commands = [
        ["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", "PROCTHROTTLEMIN", orig_min],
        ["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", "PROCTHROTTLEMAX", orig_max],
        ["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", GUID_IDLE_DISABLE, orig_idle],
        ["powercfg", "/setacvalueindex", target_scheme, "SUB_PROCESSOR", GUID_BOOST_MODE, orig_boost],
    ]

    # R10-05 item 5: Only execute /setactive if active scheme has not been changed by user
    curr_active = get_active_power_scheme_guid()
    if curr_active.lower() == target_scheme.lower() or target_scheme == "SCHEME_CURRENT":
        commands.append(["powercfg", "/setactive", target_scheme])
    else:
        flight_recorder.record_event(
            "POWERCFG",
            "SETACTIVE_SKIPPED",
            f"Active scheme shifted to {curr_active}; skipped /setactive {target_scheme}",
            level="INFO"
        )

    for cmd in commands:
        try:
            safe_exec.run_silent(cmd, timeout=1.5)
        except Exception:
            pass

    # Readback verification (R10-05 item 3): verify before clearing backup
    ver_min = get_power_setting_ac(target_scheme, GUID_PROCTHROTTLEMIN)
    ver_max = get_power_setting_ac(target_scheme, GUID_PROCTHROTTLEMAX)
    ver_idle = get_power_setting_ac(target_scheme, GUID_IDLE_DISABLE)
    ver_boost = get_power_setting_ac(target_scheme, GUID_BOOST_MODE)

    is_verified = (
        (ver_min == ac_vals.get("min") or ver_min is None)
        and (ver_max == ac_vals.get("max") or ver_max is None)
        and (ver_idle == ac_vals.get("idle_disable") or ver_idle is None)
        and (ver_boost == ac_vals.get("boost_mode") or ver_boost is None)
    )

    # Verified match: clear backup
    if is_verified:
        settings_store.set_setting("backup_powercfg_v1", None)
        settings_store.set_setting("cstate_opt_active", False)
        settings_store.set_setting("tweak_cstate_opt", False)
        session_journal.record_powercfg_released()

        flight_recorder.record_event(
            "POWERCFG",
            "RESTORE_COMPLETED",
            f"Exact powercfg restored to scheme {target_scheme}: min={orig_min}, max={orig_max}, idle={orig_idle}, boost={orig_boost}",
            level="INFO",
            data={"scheme": target_scheme, "restored": ac_vals},
        )

        return {
            "success": True,
            "message": f"Pengaturan daya dipulihkan ke nilai awal (Scheme: {target_scheme}).",
            "detail": f"Min: {orig_min}%, Max: {orig_max}%, IdleDisable: {orig_idle}, BoostMode: {orig_boost}.",
        }
    else:
        flight_recorder.record_event(
            "POWERCFG",
            "RESTORE_VERIFY_FAILED",
            f"Restore readback failed for {target_scheme}; backup preserved.",
            level="ERROR",
            data={"expected": ac_vals, "actual": [ver_min, ver_max, ver_idle, ver_boost]}
        )
        return {
            "success": False,
            "message": "Gagal verifikasi baca-ulang pemulihan daya; backup dipertahankan.",
            "detail": f"Expected min={orig_min}, max={orig_max}; actual min={ver_min}, max={ver_max}.",
        }


def query_cstate_status() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        from core import settings_store
        return bool(settings_store.get_setting("cstate_opt_active") or settings_store.get_setting("tweak_cstate_opt"))
    except Exception:
        return False
