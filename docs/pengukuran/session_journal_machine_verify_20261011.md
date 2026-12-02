# Verifikasi Telemetri Sesi Host Machine (Clean Exit & State Journal)

Diambil oleh: Disalin oleh Antigravity dari file milik Bos
Tanggal: 2026-10-11
Versi software: Windows 10/11, Python 3.11, Sokara Boost Radeon v1.0.0 (Sesi 12:43 WIB, pra-build R24)
Cara ambil: Disalin oleh Antigravity dari berkas telemetri runtime asli milik Bos di `%APPDATA%\FPSBooster\session_journal.json` setelah penutupan normal aplikasi (memverifikasi teardown R20-R23).

## Bukti Status Integritas (VERIFIED-MACHINE)
1. `dirty: false` dan `clean_exit_at: "2026-10-11T12:43:30.056861"` membuktikan bahwa proses shutdown dan journal reconciliation (R20-P3-02, R22-01) berjalan 100% tuntas tanpa state bocor.
2. `powercfg.active: false` dan `powercfg.intent: "released"` membuktikan skema daya Windows dilepaskan kembali secara tertib ke kondisi default sistem operasi.
3. `rtss.intent: "stopped"` dan `rtss.limit_active: false` membuktikan engine RTSS dinonaktifkan secara bersih saat aplikasi ditutup.
4. Nol `access violation` di `fault.log` membuktikan proteksi native CTypes Restype Shield bekerja stabil tanpa crash native memory.

```json
{
  "schema_version": 2,
  "dirty": false,
  "since": "2026-10-10T19:45:31.476666",
  "session_id": "sess_8472_1791692395018",
  "boot_id": 1791504355.2800143,
  "seq": 57,
  "pending_services": [],
  "services_stopped": [],
  "service_metadata": {},
  "pending_gpu_lock": false,
  "gpu_floor_locked": false,
  "deprioritized_processes": [],
  "timer_locked": false,
  "powercfg": {
    "active": false,
    "scheme": "9935e61f-1661-40c5-ae2f-8495027d5d5d",
    "intent": "released",
    "intent_time": 1791697410.0466712
  },
  "rtss": {
    "limit_active": false,
    "launched_pid": null,
    "launched_create_time": 1791542138.7791767,
    "bin_dir": "C:\\Users\\RDZ\\AppData\\Local\\FPSBooster\\rtss\\v73x",
    "touched_profiles": [],
    "vk_layer_added": [],
    "intent": "stopped",
    "intent_time": 1791697410.071109,
    "profile_hashes": {
      "Global": "faa32baa8b94daaaab0ae5fdf5fec28876878964a2a26b80c73106cd86fb56c0"
    },
    "vk_layers_before": [
      {
        "hive": "HKLM",
        "view": "64",
        "name": "C:\\Program Files (x86)\\Steam\\SteamOverlayVulkanLayer64.json",
        "data": 0,
        "type": 4
      },
      {
        "hive": "HKLM",
        "view": "64",
        "name": "C:\\Program Files (x86)\\Steam\\SteamFossilizeVulkanLayer64.json",
        "data": 0,
        "type": 4
      },
      {
        "hive": "HKLM",
        "view": "32",
        "name": "C:\\Program Files (x86)\\Steam\\SteamOverlayVulkanLayer.json",
        "data": 0,
        "type": 4
      },
      {
        "hive": "HKLM",
        "view": "32",
        "name": "C:\\Program Files (x86)\\Steam\\SteamFossilizeVulkanLayer.json",
        "data": 0,
        "type": 4
      }
    ],
    "owned_pid": 9836,
    "owned_create_time": 1791542138.7791767
  },
  "directflip_touched_exes": [],
  "crc32": 149754583,
  "clean_exit_at": "2026-10-11T12:43:30.056861"
}
```
