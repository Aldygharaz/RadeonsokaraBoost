# R37 — Audit Lanjutan (Double-Check Menyeluruh AST, Bytecode `.pyc`, Kebocoran, & Optimasi Hot-Path)

Penulis: Antigravity
Lokasi simpan: `docs/audit/R37/R37_antigravity_report_double-check-audit-dan-optimasi.md`
Basis: Pemeriksaan ulang lintas-modul `.py` + `.pyc` setelah R36 sesuai [implementation_plan_r37_deep_audit_doublecheck.md](file:///C:/Users/RDZ/.gemini/antigravity/brain/cd303858-f7ed-46ad-ba9d-be224e84bfd5/implementation_plan_r37_deep_audit_doublecheck.md).

---

## 0. Ringkasan Eksekutif

Audit R37 menelusuri panggilan fungsi antar-modul via AST dan disassembler bytecode pada seluruh modul `.pyc` yang dibungkus `core/__init__.py` maupun `ui/__init__.py`. Ditemukan dan diperbaiki 10 kelompok temuan nyata (`R37-01` s/d `R37-10`), termasuk 4 bug `AttributeError`/rollback yang sebelumnya tersembunyi di balik blok `try/except`, celah `OpenProcess` + `memory_maps()` (`VM_READ`) ke proses Anti-Cheat pada `process_api_detector.pyc`, sinyal `QTimer.singleShot` dari thread background UI, watchdog `AmdRegWatchdog` yang belum dihentikan saat keluar, serta kegagalan serialisasi `NonSerializable` pada `flight_recorder.py`.

---

## 1. Daftar Temuan & Perbaikan (Round 37)

| ID | Area & Lokasi | Risiko | Masalah & Solusi |
|---|---|---|---|
| R37-01 | `ui/in_game_debug_pill.py:436` | [HIGH] | `ac_policy.is_pid_protected` tidak ada -> `AttributeError` tertelan sehingga drift badge selalu 0. Diubah ke `ac_policy.is_pid_access_denied(pid)`. |
| R37-02 | `core/__init__.py` (`_hardened_apply_gaming_telemetry_stripper`) | [HIGH] | Memanggil `windows_service_suspender.get_service_start_type("WerSvc")` yang tidak ada -> `backup_wersvc_start_type` selalu `None` dan restore telemetry selalu skip. Sekarang membaca `Start` DWORD langsung via `winreg.OpenKey` (`Services\WerSvc`) dengan gerbang `production_mutation_allowed()`. |
| R37-03 | `core/__init__.py` (`game_mode_shield` & legacy keys) | [MEDIUM] | Menghapus panggilan mati `register_wallpaper_engine_compatibility_fix()` serta duplikasi penulisan `backup_shield_AppCaptureEnabled` / `backup_shield_GameDVR_Enabled`, dan membersihkan sisa key legacy saat `_hardened_shield_restore()`. |
| R37-04 | `core/__init__.py` (`rollback_all_optimizations` & Section 15) | [MEDIUM] | Menambahkan `__pacer_kind__ = "user"` pada `_round13_master_rollback_all` dan `_round14_master_rollback_all`, filter `_is_amd_display_subkey` sebelum snapshot driver di `_hardened_deep_apply` / `_hardened_fq_low_latency_apply`, serta gerbang `production_mutation_allowed()` di wrapper Section 14/15. |
| R37-05 | `core/memory_policy.py` (`get_active_game_name`, `may_purge`, AC fast-path) | [MEDIUM] | Menambahkan `get_active_game_names()` & `get_active_game_name()`, fast-path `pid_exists()` untuk AC PID tanpa membuka `psutil.Process()`, mengunci `_LAST_EMERGENCY_PURGE_TS` di `may_purge()`, dan menyatukan log skip di `_get_running_process_names()`. |
| R37-06 | `core/sokara_doctor.py` (`diagnose_live_pipeline`, `repair_rtss_vk_layers`) | [MEDIUM] | Melepas `_ARBITER_LOCK` sebelum `psutil.Process()` pada snapshot arbiter, mengecek `ac_policy` sebelum `cpu_affinity()`, dan menormalkan key backup Vulkan menjadi hash `backup_doctor_vk_layer_<hash12>`. |
| R37-07 | `core/__init__.py` + `core/process_api_detector.pyc` | [CRITICAL] | Membungkus `detect_process_graphics_api`, `get_process_bitness`, dan `is_gpu_workload_process` dengan `ac_policy` guard (0 `OpenProcess` dan 0 `VM_READ`/`memory_maps()` pada AC PID) serta cache terikat `(pid, create_time)` max 64 entri. |
| R37-08 | `ui/__init__.py` (`_on_restart_mumu_clicked`, `_on_fix_fullscreen_mumu_clicked`, `_log`, `_on_boost_finished`) | [HIGH] | Mengganti jalur `QTimer.singleShot(0, ...)` dari Python `threading.Thread` pada handler MuMu/MSI menjadi pengiriman via `QueuedConnection` bridge, mem-marshal `_log` dari background thread ke GUI thread, dan menyinkronkan tombol lock di `_on_boost_finished`. |
| R37-09 | `main.py`, `ui/__init__.py` (`AmdRegWatchdog` & `_PacerUIWorker`) | [MEDIUM] | Menambahkan `stop_amd_registry_watchdog()` pada `fast_teardown()` dan `_hardened_full_system_teardown()`, serta method `_PacerUIWorker.stop(timeout=0.4)` pada `FramePacerWidget.cleanup()`. |
| R37-10 | `core/pacer_dispatch.py`, `core/flight_recorder.py`, `core/display_vrr.py`, `core/affinity_policy.py`, `core/frametime_source.py`, `core/__init__.py` (`R30-09`), `ui/frametime_graph.py`, `ui/core_visualizer.py`, `ui/lucide_icons.py` | [MEDIUM] | Fast shutdown `PacerDispatcher` bebas race sentinel `None` + guard `on_gui_thread` sebelum `processEvents()`; penulisan atomik + `default=str` di `flight_recorder`; cache EDID 30s di `display_vrr`; cache topologi per logical-thread di `affinity_policy`; cache statistik & `perf_counter()` di `frametime_source`; fast-path 2s cache di `_hardened_check_game_running_status` (`R30-09`); serta guard `w<=2`/`h<=2`/`painter.isActive()`/`painter.end()` anti `QPainter 0x0 engine == 0` dan lazy sort/paint cache. |

---

## 2. Verifikasi & Wall Time (Setelah Edit Final)

1. **`python -m unittest tests.test_round37_deep_audit tests.test_exception_hygiene_scan`**: **10/10 PASS** (`0.506s`), AST scan exception hygiene 0 pelanggaran.
2. **`python sokara_doctor.py --scan`**: Exit code `0`, mengonfirmasi `rtss_runtime: vcruntime140_x86, mfc140_x86` tidak ada di host Windows saat ini.
3. **`python tests/run_all_tests.py --quick --force`**: Wall time **12.03s** (**726/733 PASS**, 0 error).
4. **`python tests/run_all_tests.py --force`**: Wall time **21.52s** (**799/808 PASS**, 0 error).
5. **9 kegagalan host-dependent (bukan regresi R36/R37)**: 8 unit test RTSS gagal karena `C:\Windows\SysWOW64\mfc140.dll` tidak terpasang (`rtss_preflight()` mengembalikan `compatible: False` dan fallback ke AMD FRTC), serta 1 test `DisplayCadenceHarmonizer` gagal karena monitor host terbaca di `160Hz` (pembagi `80` alih-alih `60` pada `120Hz`).

---

## 3. Build & Deploy Binary (`RadeonBoost.exe`)

1. **Arsip Pra-Build**: Biner & paket portabel sebelumnya dipindahkan ke `dist/archive/RadeonBoost_pre_round37_20261112.exe`, `dist/archive/Sokara_Boost_Radeon_Portable_pre_round37_20261112.zip`, dan `old usang/2026-11-12/dist/Sokara_Boost_Radeon_Portable/RadeonBoost.exe` (zero file deletion).
2. **Kompilasi**: `python -m PyInstaller RadeonBoost.spec --noconfirm` -> exit code `0`.
3. **Artifak Deploy**:
   - `dist/RadeonBoost.exe` (`42,719,641` bytes, SHA-256 `FAC6843797A9EE3DEC1F225F704C108A549EBAEB27A997E5DB6B2440B6B9C609`), menjadi target langsung shortcut desktop `RadeonBoost - Shortcut.lnk`.
   - `dist/Sokara_Boost_Radeon_Portable/RadeonBoost.exe` (`42,719,641` bytes).
   - `dist/Sokara_Boost_Radeon_Portable.zip` (`42,268,870` bytes, SHA-256 `6E24F56BB221D240CC04B8D4B3FA7E82372B60972E6E3ADAAF5F84E8F88EFDE5`).
4. **Integritas `settings.json` Host**: SHA-256 pra dan pasca build identik (`412A671E30E2063BEA7E28C3E7E36A646AFD9F835B89D2B872F38021CEECD7C0`, mtime UTC `2026-11-08T07:31:30.0649691Z`).
