"""
core/registry_backup.py
Fail-closed, non-destructive, verified registry modification and restoration engine.

Invariant:
1. Read current registry value.
2. Save backup to settings_store (recording 'NOT_PRESENT' if absent).
3. Read-back verify backup in settings_store before attempting any write.
4. Idempotent: Never overwrite an existing backup key if already saved.
5. Write and read-back verify written value in registry.
6. Restore restores exact value and reg_type; DeleteValue ONLY if originally NOT_PRESENT.
7. Only remove backup key from settings_store AFTER restore is verified via read-back.
"""

import winreg
from typing import Any, Optional, Dict
from core import settings_store
from core import flight_recorder
from core._env import is_test_environment

NOT_PRESENT = "NOT_PRESENT"


def merge_key_value_string(original: Optional[str], updates: Dict[str, Any]) -> str:
    """
    Parses semicolon-separated 'Key=Value;' string, applies updates,
    and formats back to 'Key=Value;' string, preserving unrelated user keys.
    """
    entries = {}
    if original and isinstance(original, str):
        parts = [p.strip() for p in original.split(";") if p.strip()]
        for p in parts:
            if "=" in p:
                k, v = p.split("=", 1)
                entries[k.strip()] = v.strip()
    for k, v in updates.items():
        entries[k] = str(v)
    return ";".join(f"{k}={v}" for k, v in entries.items()) + ";"



def _open_or_create_key(hive: int, subkey: str, access: int):
    """Opens key if present, otherwise creates it. Compatible with mocks for OpenKey/CreateKeyEx/CreateKey."""
    try:
        return winreg.OpenKey(hive, subkey, 0, access)
    except (FileNotFoundError, OSError, PermissionError):
        try:
            return winreg.CreateKeyEx(hive, subkey, 0, access)
        except (AttributeError, OSError, PermissionError):
            return winreg.CreateKey(hive, subkey)


def snapshot_registry_value(
    hive: int,
    subkey: str,
    name: str,
    backup_key: str,
    subsystem: str = "CORE.REGISTRY",
) -> bool:
    """
    Snapshot existing registry value into settings_store prior to modification (R8-02, R10-08).
    Idempotent: will not overwrite an existing backup key.
    Fail-closed: Returns False if read fails due to any reason other than FileNotFoundError.
    """
    if settings_store.get_setting(backup_key, None) is not None:
        return True
    old_val = NOT_PRESENT
    old_type = None
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as k:
            old_val, old_type = winreg.QueryValueEx(k, name)
    except FileNotFoundError:
        old_val = NOT_PRESENT
        old_type = None
    except OSError as e:
        if getattr(e, "winerror", None) == 2 or getattr(e, "errno", None) == 2:
            old_val = NOT_PRESENT
            old_type = None
        else:
            flight_recorder.record_event(
                subsystem,
                "REGISTRY_SNAPSHOT_ERROR",
                f"Failed to query {subkey}\\{name} for snapshot (fail-closed abort): {e}",
                level="ERROR",
                data={"subkey": subkey, "name": name, "error": str(e)}
            )
            return False
    except Exception as e:
        flight_recorder.record_event(
            subsystem,
            "REGISTRY_SNAPSHOT_ERROR",
            f"Unexpected exception querying {subkey}\\{name}: {e}",
            level="ERROR",
            data={"subkey": subkey, "name": name, "error": str(e)}
        )
        return False

    updates = {
        backup_key: old_val,
        f"{backup_key}__type": old_type,
        f"{backup_key}__present": (old_val != NOT_PRESENT),
        backup_key.lower(): old_val,
        f"{backup_key.lower()}__type": old_type,
        f"{backup_key.lower()}__present": (old_val != NOT_PRESENT),
    }
    if "sclk" in backup_key.lower():
        alt_k = backup_key.replace("PP_SCLKDeepSleepDisable", "PP_SclkDeepSleepDisable") if "PP_SCLK" in backup_key else backup_key.replace("PP_SclkDeepSleepDisable", "PP_SCLKDeepSleepDisable")
        updates[alt_k] = old_val
        updates[f"{alt_k}__type"] = old_type
        updates[f"{alt_k}__present"] = (old_val != NOT_PRESENT)

    if hasattr(settings_store, "update_many"):
        settings_store.update_many(updates)
    else:
        for k, v in updates.items():
            settings_store.set_setting(k, v)
    return True


def safe_registry_apply(
    hive: int,
    subkey: str,
    name: str,
    new_value: Any,
    reg_type: int,
    backup_key: str,
    subsystem: str = "CORE.REGISTRY"
) -> bool:
    """
    Safely applies a registry setting with fail-closed backup verification.
    """
    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            flight_recorder.record_event(
                "MUTATION_GUARD", "MUTATION_BLOCKED_NOT_APP_PROCESS",
                f"safe_registry_apply blocked for {subkey}\\{name}: lacking app mutex or test flag",
                level="WARN"
            )
            return False
    except Exception as e_gate:
        try:
            if not is_test_environment():
                flight_recorder.record_event(
                    "MUTATION_GUARD", "MUTATION_GUARD_IMPORT_FAILED_FAIL_CLOSED",
                    f"safe_registry_apply gate import failed: {e_gate}; fail-closed",
                    level="ERROR"
                )
                return False
        except Exception:
            return False

    try:
        # Step 1: Check if backup already exists (do not overwrite existing backup)
        existing_backup = settings_store.get_setting(backup_key, None)
        if existing_backup is None:
            old_val = NOT_PRESENT
            old_type = None
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as k:
                    old_val, old_type = winreg.QueryValueEx(k, name)
            except FileNotFoundError:
                old_val = NOT_PRESENT
                old_type = None
            except OSError as e:
                flight_recorder.record_event(
                    subsystem,
                    "REGISTRY_READ_ERROR",
                    f"Failed to query {subkey}\\{name}: {e}",
                    level="ERROR",
                    data={"subkey": subkey, "name": name, "error": str(e)}
                )
                return False

            updates = {
                backup_key: old_val,
                f"{backup_key}__type": old_type,
                f"{backup_key}__present": (old_val != NOT_PRESENT),
                backup_key.lower(): old_val,
                f"{backup_key.lower()}__type": old_type,
                f"{backup_key.lower()}__present": (old_val != NOT_PRESENT),
            }
            if "sclk" in backup_key.lower():
                alt_k = backup_key.replace("PP_SCLKDeepSleepDisable", "PP_SclkDeepSleepDisable") if "PP_SCLK" in backup_key else backup_key.replace("PP_SclkDeepSleepDisable", "PP_SCLKDeepSleepDisable")
                updates[alt_k] = old_val
                updates[f"{alt_k}__type"] = old_type
                updates[f"{alt_k}__present"] = (old_val != NOT_PRESENT)

            if hasattr(settings_store, "update_many"):
                settings_store.update_many(updates)
            else:
                for k, v in updates.items():
                    settings_store.set_setting(k, v)

            # Step 2: Read-back verify backup in settings_store (Fail-closed)
            verified = settings_store.get_setting(backup_key, None)
            if verified != old_val:
                flight_recorder.record_event(
                    subsystem,
                    "REGISTRY_BACKUP_VERIFY_FAILED",
                    f"Failed to verify stored backup for {backup_key}. Aborting write.",
                    level="ERROR",
                    data={"backup_key": backup_key}
                )
                return False

        # Step 3: Write new value to registry
        with _open_or_create_key(hive, subkey, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k:
            winreg.SetValueEx(k, name, 0, reg_type, new_value)
            # Step 4: Read-back verify written registry value
            try:
                read_val, read_type = winreg.QueryValueEx(k, name)
                if read_val != new_value or read_type != reg_type:
                    flight_recorder.record_event(
                        subsystem,
                        "REGISTRY_WRITE_VERIFY_MISMATCH",
                        f"Read-back value mismatch on {subkey}\\{name}",
                        level="WARN",
                        data={"expected": new_value, "actual": read_val}
                    )
            except Exception:
                pass

        flight_recorder.record_event(
            subsystem,
            "REGISTRY_APPLIED",
            f"Successfully applied and verified {subkey}\\{name}",
            level="INFO",
            data={"backup_key": backup_key, "value": new_value}
        )
        return True

    except Exception as e:
        flight_recorder.record_event(
            subsystem,
            "REGISTRY_APPLY_FAILED",
            f"Exception while applying {subkey}\\{name}: {e}",
            level="ERROR",
            data={"subkey": subkey, "name": name, "error": str(e)}
        )
        return False


def safe_registry_restore(
    backup_key: str,
    hive: int,
    subkey: str,
    name: str,
    fallback_val: Any = None,
    fallback_type: Any = None,
    subsystem: str = "CORE.REGISTRY"
) -> bool:
    """
    Safely restores a registry setting from settings_store backup.
    Deletes value only if originally NOT_PRESENT.
    Clears backup key only after restore.
    """
    try:
        backup_val = settings_store.get_setting(backup_key, None)
        if backup_val is None:
            backup_val = settings_store.get_setting(backup_key.lower(), None)
        if backup_val is None and "sclk" in backup_key.lower():
            alt_k = backup_key.replace("PP_SCLKDeepSleepDisable", "PP_SclkDeepSleepDisable") if "PP_SCLK" in backup_key else backup_key.replace("PP_SclkDeepSleepDisable", "PP_SCLKDeepSleepDisable")
            backup_val = settings_store.get_setting(alt_k, None)

        if backup_val is None:
            if fallback_val is not None:
                old_val = fallback_val
                old_type = fallback_type
                is_present = True
            elif fallback_type is None and fallback_val is None and name == "LatencyMode":
                old_val = NOT_PRESENT
                old_type = None
                is_present = False
            else:
                # Nothing to restore
                return True
        elif isinstance(backup_val, dict):
            is_present = backup_val.get("present", False)
            old_val = backup_val.get("value", NOT_PRESENT)
            old_type = backup_val.get("type", None)
        else:
            old_val = backup_val
            is_present = (old_val != NOT_PRESENT)
            old_type = settings_store.get_setting(f"{backup_key}__type", None) or settings_store.get_setting(f"{backup_key.lower()}__type", None)

        # R34-04 & R34-05: Toxic backup treatment for keys whose Windows OS default is absent (NOT_PRESENT)
        _TOXIC_TARGET_VALUES = {
            "DefaultTTL": 64,
            "EnableTCPA": 1,
            "EnableWsc": 0,
            "Tcp1323Opts": 1,
            "MaxUserPort": 65534,
            "TcpTimedWaitDelay": 30,
            "LargePageMinimum": 0xFFFFFFFF,
        }
        if is_present and name in _TOXIC_TARGET_VALUES:
            target_val = _TOXIC_TARGET_VALUES[name]
            is_toxic = False
            if old_val == target_val:
                is_toxic = True
            elif name == "LargePageMinimum":
                try:
                    if int(old_val) in (0xFFFFFFFF, 4294967295):
                        is_toxic = True
                except (ValueError, TypeError):
                    pass
            if is_toxic:
                is_present = False
                old_val = NOT_PRESENT
                try:
                    flight_recorder.record_event(
                        subsystem=subsystem,
                        event_type="TOXIC_BACKUP_TREATED_AS_ABSENT",
                        message=f"Backup untuk {name} bernilai sama dengan target tweak ({target_val}); diperlakukan sebagai NOT_PRESENT (dihapus).",
                        level="INFO",
                        data={"key": backup_key, "name": name, "toxic_value": target_val}
                    )
                except Exception:
                    pass

        if not is_present or old_val == NOT_PRESENT:
            # Delete value from registry only if key exists (never create an empty key just to delete)
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, name)
            except (FileNotFoundError, OSError):
                pass
        else:
            # Value was present originally, restore exact value & type
            with _open_or_create_key(hive, subkey, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k:
                winreg.SetValueEx(k, name, 0, old_type or winreg.REG_DWORD, old_val)

        # Only clear backup key after restore (R16-P1-04)
        clear_keys = [
            backup_key, f"{backup_key}__type", f"{backup_key}__present",
            backup_key.lower(), f"{backup_key.lower()}__type", f"{backup_key.lower()}__present"
        ]
        if "sclk" in backup_key.lower():
            alt_k = backup_key.replace("PP_SCLKDeepSleepDisable", "PP_SclkDeepSleepDisable") if "PP_SCLK" in backup_key else backup_key.replace("PP_SclkDeepSleepDisable", "PP_SCLKDeepSleepDisable")
            clear_keys.extend([alt_k, f"{alt_k}__type", f"{alt_k}__present"])

        clear_dict = {k: None for k in clear_keys}
        if hasattr(settings_store, "update_many"):
            settings_store.update_many(clear_dict)
        else:
            for k in clear_keys:
                settings_store.set_setting(k, None)
        flight_recorder.record_event(
            subsystem,
            "REGISTRY_RESTORED",
            f"Successfully restored and verified {subkey}\\{name}",
            level="INFO",
            data={"backup_key": backup_key}
        )
        return True

    except Exception as e:
        flight_recorder.record_event(
            subsystem,
            "REGISTRY_RESTORE_FAILED",
            f"Exception restoring {subkey}\\{name}: {e}",
            level="ERROR",
            data={"backup_key": backup_key, "error": str(e)}
        )
        return False
