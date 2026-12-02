import winreg
import platform

IS_WINDOWS = platform.system() == "Windows"

TARGET_PCI_CLASS_GUIDS = {
    "{4d36e968-e325-11ce-bfc1-08002be10318}": "Display",
    "{4d36e972-e325-11ce-bfc1-08002be10318}": "Net",
    "{36fc9e60-c465-11cf-8056-444553540000}": "USB",
    "{4d36e96c-e325-11ce-bfc1-08002be10318}": "MEDIA",
}

def apply_msi_x_overdrive() -> dict:
    """
    Universal MSI-X Mode (Message Signaled Interrupts).
    Mengubah rute IRQ dari Line-Based ke MSI untuk Display, Network, dan USB.
    Memusnahkan antrean DPC Latency secara permanen (10x Effort Safety Backup).
    """
    if not IS_WINDOWS: return {"success": False, "message": "Hanya untuk Windows."}

    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            return {"success": False, "blocked": True, "message": "Mutasi registry MSI-X diblokir di luar konteks aplikasi."}
    except Exception:
        pass

    pci_path = r"SYSTEM\CurrentControlSet\Enum\PCI"
    success_count = 0
    modified_devices = []

    try:
        from core import settings_store
        msi_backups = settings_store.get_setting("backup_msi_injector_pci_states", {})
        if not isinstance(msi_backups, dict):
            msi_backups = {}
        backups_dirty = False

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, pci_path, 0, winreg.KEY_READ) as k_pci:
            num_devices, _, _ = winreg.QueryInfoKey(k_pci)
            
            for i in range(num_devices):
                dev_name = winreg.EnumKey(k_pci, i)
                dev_path = f"{pci_path}\\{dev_name}"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, dev_path, 0, winreg.KEY_READ) as k_dev:
                        num_instances, _, _ = winreg.QueryInfoKey(k_dev)
                        for j in range(num_instances):
                            inst_name = winreg.EnumKey(k_dev, j)
                            inst_path = f"{dev_path}\\{inst_name}"
                            
                            try:
                                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, inst_path, 0, winreg.KEY_READ) as k_inst:
                                    try:
                                        dev_class, _ = winreg.QueryValueEx(k_inst, "Class")
                                    except Exception:
                                        dev_class = ""
                                    try:
                                        class_guid, _ = winreg.QueryValueEx(k_inst, "ClassGUID")
                                        class_guid = class_guid.lower()
                                    except Exception:
                                        class_guid = ""
                                        
                                    if dev_class in ["Display", "Net", "USB", "MEDIA"] or class_guid in TARGET_PCI_CLASS_GUIDS:
                                        try:
                                            desc, _ = winreg.QueryValueEx(k_inst, "DeviceDesc")
                                            desc = desc.split(';')[-1]
                                        except FileNotFoundError:
                                            desc = f"Unknown {dev_class} Device"
                                        
                                        msi_path = f"{inst_path}\\Device Parameters\\Interrupt Management\\MessageSignaledInterruptProperties"
                                        try:
                                            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, msi_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_msi:
                                                try:
                                                    orig, _ = winreg.QueryValueEx(k_msi, "MSISupported")
                                                except FileNotFoundError:
                                                    orig = 0
                                                
                                                # Clean up any foreign leftover in-registry backup keys
                                                try:
                                                    winreg.DeleteValue(k_msi, "RadeonBoostBackup_MSI")
                                                except Exception:
                                                    pass

                                                winreg.SetValueEx(k_msi, "MSISupported", 0, winreg.REG_DWORD, 1)
                                            
                                            aff_path = f"{inst_path}\\Device Parameters\\Interrupt Management\\Affinity Policy"
                                            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, aff_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_aff:
                                                try:
                                                    orig_prio, _ = winreg.QueryValueEx(k_aff, "DevicePriority")
                                                except FileNotFoundError:
                                                    orig_prio = 0

                                                # Clean up any foreign leftover in-registry backup keys
                                                try:
                                                    winreg.DeleteValue(k_aff, "RadeonBoostBackup_DevicePriority")
                                                except Exception:
                                                    pass

                                                if inst_path not in msi_backups:
                                                    msi_backups[inst_path] = {
                                                        "orig_msi": orig,
                                                        "orig_prio": orig_prio,
                                                        "dev_class": dev_class,
                                                        "desc": desc,
                                                    }
                                                    backups_dirty = True

                                                if dev_class == "USB" or class_guid == "{36fc9e60-c465-11cf-8056-444553540000}":
                                                    try:
                                                        winreg.DeleteValue(k_aff, "DevicePriority")
                                                    except FileNotFoundError:
                                                        pass
                                                else:
                                                    winreg.SetValueEx(k_aff, "DevicePriority", 0, winreg.REG_DWORD, 3)

                                            success_count += 1
                                            if desc not in modified_devices:
                                                modified_devices.append(desc)
                                        except Exception:
                                            pass
                            except Exception:
                                pass
                except Exception:
                    pass
        if backups_dirty:
            settings_store.set_setting("backup_msi_injector_pci_states", msi_backups)
        
        if success_count > 0:
            devs = ", ".join(modified_devices[:3])
            return {
                "success": True,
                "message": f"Universal MSI-X aktif pada {success_count} device PCI ({devs}). IRQ antrean dimusnahkan. (Berlaku permanen setelah restart PC).",
            }
        else:
            return {"success": False, "message": "Tidak ada perangkat yang dimodifikasi. Pastikan jalankan sebagai Admin."}

    except Exception as e:
        return {"success": False, "message": f"Gagal membaca PCI Registry: {e}"}

def restore_msi_x() -> dict:
    if not IS_WINDOWS: return {}
    pci_path = r"SYSTEM\CurrentControlSet\Enum\PCI"
    restored = 0
    try:
        from core import settings_store
        msi_backups = settings_store.get_setting("backup_msi_injector_pci_states", {})
        if not isinstance(msi_backups, dict):
            msi_backups = {}

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, pci_path, 0, winreg.KEY_READ) as k_pci:
            num_devices, _, _ = winreg.QueryInfoKey(k_pci)
            for i in range(num_devices):
                dev_name = winreg.EnumKey(k_pci, i)
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{pci_path}\\{dev_name}", 0, winreg.KEY_READ) as k_dev:
                        num_instances, _, _ = winreg.QueryInfoKey(k_dev)
                        for j in range(num_instances):
                            inst_name = winreg.EnumKey(k_dev, j)
                            inst_path = f"{pci_path}\\{dev_name}\\{inst_name}"
                            b_info = msi_backups.get(inst_path)

                            msi_path = f"{inst_path}\\Device Parameters\\Interrupt Management\\MessageSignaledInterruptProperties"
                            try:
                                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, msi_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_msi:
                                    target_msi = None
                                    if b_info and "orig_msi" in b_info:
                                        target_msi = b_info["orig_msi"]
                                    else:
                                        try:
                                            target_msi, _ = winreg.QueryValueEx(k_msi, "RadeonBoostBackup_MSI")
                                        except FileNotFoundError:
                                            target_msi = None

                                    if target_msi is not None:
                                        winreg.SetValueEx(k_msi, "MSISupported", 0, winreg.REG_DWORD, target_msi)
                                        restored += 1

                                    # Always clean up legacy backup keys if present
                                    try:
                                        winreg.DeleteValue(k_msi, "RadeonBoostBackup_MSI")
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                            
                            aff_path = f"{inst_path}\\Device Parameters\\Interrupt Management\\Affinity Policy"
                            try:
                                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, aff_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_aff:
                                    target_prio = None
                                    if b_info and "orig_prio" in b_info:
                                        target_prio = b_info["orig_prio"]
                                    else:
                                        try:
                                            target_prio, _ = winreg.QueryValueEx(k_aff, "RadeonBoostBackup_DevicePriority")
                                        except FileNotFoundError:
                                            target_prio = None

                                    if target_prio is not None and target_prio > 0:
                                        winreg.SetValueEx(k_aff, "DevicePriority", 0, winreg.REG_DWORD, target_prio)
                                    elif target_prio == 0:
                                        try:
                                            winreg.DeleteValue(k_aff, "DevicePriority")
                                        except FileNotFoundError:
                                            pass

                                    # Always clean up legacy backup keys if present
                                    try:
                                        winreg.DeleteValue(k_aff, "RadeonBoostBackup_DevicePriority")
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                except Exception:
                    pass

        # Clear settings store backup once restored
        settings_store.set_setting("backup_msi_injector_pci_states", {})
        return {
            "success": True,
            "message": f"MSI-X dikembalikan ke standar bawaan pabrik untuk {restored} perangkat. (Berlaku setelah restart PC).",
        }
    except Exception as e:
        return {"success": False, "message": str(e)}


def restore_usb_device_priority() -> dict:
    """
    Mengembalikan DevicePriority seluruh USB Host Controller ke default Windows (Undefined).
    Mencegah tabrakan interrupt USB dengan GPU dan drop koneksi/freeze pada mouse saat gaming berat.
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Hanya untuk Windows."}

    pci_path = r"SYSTEM\CurrentControlSet\Enum\PCI"
    restored = 0
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, pci_path, 0, winreg.KEY_READ) as k_pci:
            num_devices, _, _ = winreg.QueryInfoKey(k_pci)
            for i in range(num_devices):
                dev_name = winreg.EnumKey(k_pci, i)
                dev_path = f"{pci_path}\\{dev_name}"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, dev_path, 0, winreg.KEY_READ) as k_dev:
                        num_instances, _, _ = winreg.QueryInfoKey(k_dev)
                        for j in range(num_instances):
                            inst_name = winreg.EnumKey(k_dev, j)
                            inst_path = f"{dev_path}\\{inst_name}"
                            try:
                                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, inst_path, 0, winreg.KEY_READ) as k_inst:
                                    try:
                                        dev_class, _ = winreg.QueryValueEx(k_inst, "Class")
                                    except Exception:
                                        dev_class = ""
                                    try:
                                        class_guid, _ = winreg.QueryValueEx(k_inst, "ClassGUID")
                                        class_guid = class_guid.lower()
                                    except Exception:
                                        class_guid = ""

                                    if dev_class == "USB" or class_guid == "{36fc9e60-c465-11cf-8056-444553540000}":
                                        aff_path = f"{inst_path}\\Device Parameters\\Interrupt Management\\Affinity Policy"
                                        try:
                                            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, aff_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k_aff:
                                                winreg.DeleteValue(k_aff, "DevicePriority")
                                                restored += 1
                                        except FileNotFoundError:
                                            pass
                            except Exception:
                                pass
                except Exception:
                    pass
        return {
            "success": True,
            "message": f"DevicePriority USB Controller dipulihkan ke default OS (Undefined) pada {restored} controller.",
            "restored_count": restored,
        }
    except Exception as e:
        return {"success": False, "message": f"Gagal memulihkan USB DevicePriority: {e}"}


def query_gpu_msi_mode() -> bool:
    if not IS_WINDOWS:
        return False
    pci_path = r"SYSTEM\CurrentControlSet\Enum\PCI"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, pci_path, 0, winreg.KEY_READ) as k_pci:
            num_devices, _, _ = winreg.QueryInfoKey(k_pci)
            for i in range(num_devices):
                dev_name = winreg.EnumKey(k_pci, i)
                dev_path = f"{pci_path}\\{dev_name}"
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, dev_path, 0, winreg.KEY_READ) as k_dev:
                        num_instances, _, _ = winreg.QueryInfoKey(k_dev)
                        for j in range(num_instances):
                            inst_name = winreg.EnumKey(k_dev, j)
                            inst_path = f"{dev_path}\\{inst_name}"
                            try:
                                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, inst_path, 0, winreg.KEY_READ) as k_inst:
                                    try:
                                        dev_class, _ = winreg.QueryValueEx(k_inst, "Class")
                                    except Exception:
                                        dev_class = ""
                                    try:
                                        class_guid, _ = winreg.QueryValueEx(k_inst, "ClassGUID")
                                        class_guid = class_guid.lower()
                                    except Exception:
                                        class_guid = ""
                                    if dev_class == "Display" or class_guid == "{4d36e968-e325-11ce-bfc1-08002be10318}":
                                        msi_path = f"{inst_path}\\Device Parameters\\Interrupt Management\\MessageSignaledInterruptProperties"
                                        try:
                                            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, msi_path, 0, winreg.KEY_READ) as k_msi:
                                                supported, _ = winreg.QueryValueEx(k_msi, "MSISupported")
                                                if supported == 1:
                                                    return True
                                        except Exception:
                                            pass
                            except Exception:
                                pass
                except Exception:
                    pass
        return False
    except Exception:
        return False

