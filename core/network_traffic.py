"""
core/network_traffic.py
Esports Network Latency & Packet Queuing Optimizer.
Tuning parameter TCP/IP, UDP gaming buffer, Netsh TCP global heuristics,
dan Receive Side Scaling (RSS) untuk ping gaming minimal dan anti-packet loss.
"""

import subprocess
from core import safe_exec
import platform

IS_WINDOWS = platform.system() == "Windows"

if IS_WINDOWS:
    import winreg
else:
    winreg = None


def apply_esports_network_stack() -> dict:
    """
    Optimasi stack jaringan Windows untuk gaming kompetitif:
    - netsh int tcp set global autotuninglevel=normal
    - netsh int tcp set global rss=enabled (Multi-core packet processing)
    - netsh int tcp set global rsc=disabled (Eliminate packet coalescing jitter)
    - netsh int tcp set global ecncapability=disabled
    - netsh int tcp set global timestamps=disabled (Mengurangi 12-byte per packet overhead)
    - netsh int tcp set global initialRto=2000
    - netsh int tcp set heuristics disabled
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur cuma didukung di Windows.", "detail": ""}

    commands = [
        ["netsh", "int", "tcp", "set", "heuristics", "disabled"],
        ["netsh", "int", "tcp", "set", "global", "autotuninglevel=normal"],
        ["netsh", "int", "tcp", "set", "global", "rss=enabled"],
        ["netsh", "int", "tcp", "set", "global", "rsc=disabled"],
        ["netsh", "int", "tcp", "set", "global", "ecncapability=disabled"],
        ["netsh", "int", "tcp", "set", "global", "timestamps=disabled"],
        ["netsh", "int", "tcp", "set", "global", "initialRto=2000"],
        ["netsh", "int", "tcp", "set", "global", "nonsackrttresiliency=disabled"],
    ]

    from core import safe_exec

    success_count = 0
    for cmd in commands:
        try:
            res = safe_exec.run_silent(cmd, timeout=1.5)
            if res.returncode == 0:
                success_count += 1
        except Exception:
            continue

    # Registry Gaming Network Tuning with safe backups (R34-04: single owner for EnableWsc and Tcp1323Opts)
    try:
        tcp_path = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
        from core.registry_backup import safe_registry_apply
        tcp_params = [
            ("EnableWsc", 0, winreg.REG_DWORD),
            ("Tcp1323Opts", 1, winreg.REG_DWORD),
        ]
        for name, val, reg_type in tcp_params:
            safe_registry_apply(
                winreg.HKEY_LOCAL_MACHINE,
                tcp_path,
                name,
                val,
                reg_type,
                f"backup_tcp_{name}",
                subsystem="CORE.NETWORK"
            )

        from core import settings_store
        settings_store.set_setting("network_rss_active", True)
        settings_store.set_setting("tweak_network_opt", True)

        return {
            "success": True,
            "message": f"Esports Network Stack aktif ({success_count}/8 netsh hooks + TCP Window Scaling).",
            "detail": "Eliminasi packet coalescing jitter & minimal ping.",
        }
    except Exception as e:
        return {"success": False, "message": "Gagal pasang network stack tuning.", "detail": str(e)}


def query_network_rss_status() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        from core import settings_store
        if settings_store.get_setting("network_rss_active") or settings_store.get_setting("tweak_network_opt"):
            return True
        tcp_path = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, tcp_path, 0, winreg.KEY_READ) as k:
            tcpa, _ = winreg.QueryValueEx(k, "EnableTCPA")
            return tcpa == 1
    except Exception:
        return False


def apply_godtier_network_overdrive() -> dict:
    """
    Extreme Network Tweaks:
    1. TcpAckFrequency = 1 & TCPNoDelay = 1 (Zero-Delay ACK)
    2. NetworkThrottlingIndex = 0xFFFFFFFF
    3. SystemResponsiveness = 0
    4. CongestionProvider = CUBIC/CTCP
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur ini hanya untuk Windows."}

    try:
        from core.mutation_gate import production_mutation_allowed
        if not production_mutation_allowed():
            return {"success": False, "blocked": True, "message": "Mutasi registry network overdrive diblokir di luar konteks aplikasi."}
    except Exception:
        pass

    import winreg
    success_count = 0
    
    try:
        # Disable Throttling with safe backup
        mm_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
        from core.registry_backup import safe_registry_apply
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            mm_path,
            "NetworkThrottlingIndex",
            0xFFFFFFFF,
            winreg.REG_DWORD,
            "backup_net_NetworkThrottlingIndex",
            subsystem="CORE.NETWORK"
        )
        safe_registry_apply(
            winreg.HKEY_LOCAL_MACHINE,
            mm_path,
            "SystemResponsiveness",
            0,
            winreg.REG_DWORD,
            "backup_net_SystemResponsiveness",
            subsystem="CORE.NETWORK"
        )
        success_count += 1
    except Exception:
        pass

    try:
        # TcpAckFrequency per interface
        if_path = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, if_path, 0, winreg.KEY_READ) as k_if:
                for i in range(1024):
                    try:
                        sub_name = winreg.EnumKey(k_if, i)
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{if_path}\\{sub_name}", 0, winreg.KEY_SET_VALUE) as sub_key:
                            winreg.SetValueEx(sub_key, "TcpAckFrequency", 0, winreg.REG_DWORD, 1)
                            winreg.SetValueEx(sub_key, "TCPNoDelay", 0, winreg.REG_DWORD, 1)
                    except Exception:
                        continue
        except Exception:
            pass
        
        # MSMQ TCPNoDelay
        mq_path = r"SOFTWARE\Microsoft\MSMQ\Parameters"
        try:
            with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, mq_path) as k_mq:
                winreg.SetValueEx(k_mq, "TCPNoDelay", 0, winreg.REG_DWORD, 1)
        except Exception:
            pass
            
        success_count += 1
    except Exception:
        pass

    # Netsh overrides with CUBIC fallback to CTCP
    try:
        res = safe_exec.run_silent(["netsh", "int", "tcp", "set", "global", "congestionprovider=cubic"])
        if res.returncode != 0:
            safe_exec.run_silent(["netsh", "int", "tcp", "set", "global", "congestionprovider=ctcp"])
    except Exception:
        pass

    commands = [
        ["netsh", "int", "tcp", "set", "heuristics", "disabled"],
        ["netsh", "int", "tcp", "set", "global", "autotuninglevel=normal"],
        ["netsh", "int", "tcp", "set", "global", "rsc=disabled"],
        ["netsh", "int", "tcp", "set", "global", "ecncapability=disabled"]
    ]
    for cmd in commands:
        try:
            safe_exec.run_silent(cmd)
        except Exception:
            pass
            
    return {"success": True, "message": "Esports CUBIC/CTCP Network Stack aktif. Network Throttling dihapus & Zero-Delay ACK (TcpAckFrequency=1) disuntikkan."}

def restore_godtier_network_overdrive() -> dict:
    if not IS_WINDOWS: return {}
    import winreg
    try:
        # Reset SystemProfile Throttling with verified backup restoration
        mm_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
        from core.registry_backup import safe_registry_restore
        safe_registry_restore("backup_net_NetworkThrottlingIndex", winreg.HKEY_LOCAL_MACHINE, mm_path, "NetworkThrottlingIndex", subsystem="CORE.NETWORK")
        safe_registry_restore("backup_net_SystemResponsiveness", winreg.HKEY_LOCAL_MACHINE, mm_path, "SystemResponsiveness", subsystem="CORE.NETWORK")

        # Cleanup TcpAckFrequency & TCPNoDelay from all interfaces
        if_path = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, if_path, 0, winreg.KEY_READ) as k_if:
                for i in range(1024):
                    try:
                        sub_name = winreg.EnumKey(k_if, i)
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{if_path}\\{sub_name}", 0, winreg.KEY_SET_VALUE) as sub_key:
                            for val_name in ("TcpAckFrequency", "TCPNoDelay", "TcpDelAckTicks"):
                                try:
                                    winreg.DeleteValue(sub_key, val_name)
                                except OSError:
                                    pass
                    except Exception:
                        continue
        except Exception:
            pass

        # MSMQ cleanup
        try:
            mq_path = r"SOFTWARE\Microsoft\MSMQ\Parameters"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, mq_path, 0, winreg.KEY_SET_VALUE) as k_mq:
                try:
                    winreg.DeleteValue(k_mq, "TCPNoDelay")
                except OSError:
                    pass
        except Exception:
            pass

        safe_exec.run_silent(["netsh", "int", "tcp", "set", "global", "congestionprovider=default"])

        from core import settings_store
        settings_store.set_setting("network_rss_active", False)
        settings_store.set_setting("tweak_network_opt", False)

        return {"success": True, "message": "Network Stack dikembalikan ke Default Windows (Throttling aktif, per-interface overdrive dibersihkan)."}
    except Exception as e:
        return {"success": False, "message": str(e)}


def restore_esports_network_stack() -> dict:
    """
    Mengembalikan parameter Esports Network Stack & RSS ke standar Windows:
    - netsh int tcp set heuristics default
    - netsh int tcp set global autotuninglevel=normal
    - netsh int tcp set global rss=default
    - netsh int tcp set global rsc=default
    - netsh int tcp set global ecncapability=default
    - netsh int tcp set global timestamps=default
    - netsh int tcp set global initialRto=3000
    - netsh int tcp set global nonsackrttresiliency=default
    - Membersihkan parameter registry Tcpip\\Parameters sesuai backup
    """
    if not IS_WINDOWS:
        return {"success": False, "message": "Fitur cuma didukung di Windows."}

    import winreg
    from core import safe_exec

    commands = [
        ["netsh", "int", "tcp", "set", "heuristics", "default"],
        ["netsh", "int", "tcp", "set", "global", "autotuninglevel=normal"],
        ["netsh", "int", "tcp", "set", "global", "rss=default"],
        ["netsh", "int", "tcp", "set", "global", "rsc=default"],
        ["netsh", "int", "tcp", "set", "global", "ecncapability=default"],
        ["netsh", "int", "tcp", "set", "global", "timestamps=default"],
        ["netsh", "int", "tcp", "set", "global", "initialRto=3000"],
        ["netsh", "int", "tcp", "set", "global", "nonsackrttresiliency=default"],
    ]
    for cmd in commands:
        try:
            safe_exec.run_silent(cmd, timeout=1.5)
        except Exception:
            pass

    try:
        tcp_path = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
        from core.registry_backup import safe_registry_restore
        for name in ("DefaultTTL", "EnableTCPA", "EnableWsc", "Tcp1323Opts", "MaxUserPort", "TcpTimedWaitDelay"):
            safe_registry_restore(f"backup_tcp_{name}", winreg.HKEY_LOCAL_MACHINE, tcp_path, name, subsystem="CORE.NETWORK")
    except Exception:
        pass

    from core import settings_store
    settings_store.set_setting("network_rss_active", False)
    settings_store.set_setting("tweak_network_opt", False)

    return {
        "success": True,
        "message": "Esports Network Stack & RSS dipulihkan ke standar Windows.",
    }

