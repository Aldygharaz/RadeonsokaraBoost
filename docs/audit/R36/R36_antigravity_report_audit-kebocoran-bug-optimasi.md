# R36 — Audit Menyeluruh Bug, Kebocoran Resource, Keamanan, dan Optimasi Hot-Path

Penulis: Antigravity
Lokasi simpan: `docs/audit/R36/R36_antigravity_report_audit-kebocoran-bug-optimasi.md`
Basis: Audit menyeluruh seluruh kode aktif (`main.py`, `core/`, `ui/`, `RadeonBoost.spec`) sesuai [implementation_plan_full_audit_hardening.md](file:///C:/Users/RDZ/.gemini/antigravity/brain/cd303858-f7ed-46ad-ba9d-be224e84bfd5/implementation_plan_full_audit_hardening.md).

---

## 0. Ringkasan Eksekutif

- **Bug Runtime & Thread Safety**: Diperbaiki `UnboundLocalError` (`aff_query_failed`) di `ui/in_game_debug_pill.py`, shallow copy `DEFAULT_JOURNAL` dan kelengkapan restorasi `orig_io_prio` di `core/session_journal.py`, marshaling log GUI lintas-thread (`_UiLogBridge`) di `ui/__init__.py`, idempotensi teardown `_fast_teardown_once` + guard mutex di `main.py`, pengamanan `_hardened_full_system_teardown` (sebelum `_force_quit` melakukan `os._exit(0)` di `ui/main_window.pyc`), serta perbaikan race lock pada `core/dynamic_scheduler.py`, `core/anti_stutter.py`, `core/realtime_game_sentinel.py`, `core/timer_irq_lock.py`, dan `core/__init__.py`.
- **64-bit Win32 / COM / Handle Safety**: Ditambahkan `argtypes`/`restype` ketat pada PDH (`wintypes.DWORD`), DXGI `CreateDXGIFactory1` dan `MonitorFromWindow` (`wintypes.HMONITOR`), `NtSetInformationProcess`, `NtSetTimerResolution`/`timeBeginPeriod`, `MoveFileExW`, `RegisterHotKey`/`PeekMessageW`/`DispatchMessageW`, `GetForegroundWindow`/`GetWindowThreadProcessId`, serta pembersihan pointer COM `self._p_factory` saat `_init_dxgi()` gagal menemukan output dan fungsi `close_gpu_telemetry()`.
- **Eliminasi Kebocoran Memori / Thread / Cache**: Pembatasan ukuran cache + proteksi PID reuse (`create_time`) pada `core/ac_policy.py::_PERMANENT_DENIED_PIDS` (max 256), pruning `core/affinity_arbiter.py::_PROTECTED_LOGGED` (max 512), penguncian dan pembatasan `core/rtss_pacer_engine.py::_LAST_SHM_CACHE_DATA`, join eksplisit `ProActiveSchedulerWorker.stop()` (`self.wait(800)`), dan guard worker ganda + `deleteLater()` pada `ui/sokara_doctor_widget.py`.
- **Optimasi Performa & Pengurangan Overhead Polling**:
  - Penghapusan blocking fallback `psutil.cpu_percent(interval=0.05)` di `core/__init__.py` (`_cached_snapshot`).
  - `TelemetryWorker._hardened_tw_run` kini melewati polling PDH/CPU saat `is_throttled` dan game aktif (`sleep 5.0s` via `_wake_event`).
  - Caching PID audio 10 detik di `ui/in_game_debug_pill.py` dan 30 detik di `core/audio_latency.py` (skip arbiter/nice saat sudah tepat).
  - Reuse hasil scan `streaming_procs` tunggal di `core/streaming_zone_verifier.py` dan pengelompokan batch write `record_deprioritized_processes_batch()` di `core/dynamic_scheduler.py`.
  - Pengecekan cepat `psutil.win_service_get` (<1ms) di `core/anti_stutter.py::get_service_status`, pengosongan `idle heal` ke 15 detik tanpa 1Hz `set_timer_resolution(0.5)`, serta penulisan atomik `.tmp` + `os.replace` tanpa global `socket.setdefaulttimeout` di `core/game_art_fetcher.py`.
- **Keamanan, Gerbang Mutasi, & Kebersihan Workspace**:
  - `core/fast_zero_paging.py` menjadi default-safe (`FeatureSettingsOverride`/`Mask` dilewati kecuali opt-in `tweak_allow_speculative_override=True`).
  - `core/windows_service_suspender.py` dan `_safe_suspend_services` tidak menyentuh `wuauserv` (daftar layanan berat aman: `SysMain`, `WSearch`, `Spooler`, `DiagTrack`).
  - Penambahan gerbang `production_mutation_allowed()` pada `enforce_process_directflip_preferences`, `restore_process_directflip_preferences`, `apply_msi_x_overdrive`, dan `apply_godtier_network_overdrive`, serta restorasi simetris `backup_avalon_*` dan `winreg.OpenKey` pada jalur `NOT_PRESENT` di `core/registry_backup.py`.
  - Arsip file usang (`query` di root dan `core/windows_service_suspender.pyc` duplikat) ke `old usang/2026-11-12/`, pembersihan `'ui.mini_overlay_original'` di `RadeonBoost.spec`, dan sinkronisasi UI `profile_config_dialog.py` & `diagnosis_wizard.py`.

---

## 1. Daftar Temuan & Perbaikan (Round 36)

| ID | Area | Risiko | Ringkasan Masalah & Perbaikan |
|---|---|---|---|
| R36-01 | UI / Telemetry Pill (`ui/in_game_debug_pill.py`) | [HIGH] | Perbaikan `UnboundLocalError` (`aff_query_failed`), caching PID audio 10s TTL, penghapusan scan `process_iter` saat idle ke `get_active_game_info()`, dan gate `ac_policy` di bagian Drift Status. |
| R36-02 | Teardown & Cross-Thread UI (`main.py`, `ui/__init__.py`, `ui/sokara_doctor_widget.py`) | [HIGH] | Marshaling `_UiLogBridge` (`QueuedConnection`) pada `_hardened_on_game_exited`; idempotensi `_fast_teardown_once()` + penguncian `fault.log`; pengerasan `_execute_full_system_teardown` (`_r36_teardown_done is True`, stop worker tanpa `terminate()` dini, tutup mutex 64-bit `HANDLE`); guard worker ganda `SokaraDoctorWidget`. |
| R36-03 | Win32 / NTAPI / DXGI / COM 64-bit (`core/gpu_telemetry.py`, `core/dxgi_hardware_sync.py`, `core/io_priority_engine.py`, `core/timer_irq_lock.py`, `core/global_hotkeys.py`, `core/realtime_game_sentinel.py`) | [HIGH] | Definisi `argtypes`/`restype` 64-bit untuk seluruh fungsi Win32/PDH/NTAPI (`HMONITOR`, `HANDLE`, `DWORD`, `LONG`, `BOOL`); pelepasan `_p_factory` saat gagal di `_init_dxgi()`; fungsi cleanup `close_gpu_telemetry()`. |
| R36-04 | Bounded Cache & PID Reuse (`core/ac_policy.py`, `core/affinity_arbiter.py`, `core/rtss_pacer_engine.py`) | [MEDIUM] | `_PERMANENT_DENIED_PIDS` berkapasitas max 256 berbasis `create_time`; pruning `_PROTECTED_LOGGED` (512); lock & bound `_LAST_SHM_CACHE_DATA`; `is_ac_pid`/`is_anti_cheat_protected` fail-closed. |
| R36-05 | Journal Deep Copy & Batch I/O (`core/session_journal.py`, `core/dynamic_scheduler.py`, `core/game_art_fetcher.py`) | [MEDIUM] | `copy.deepcopy(DEFAULT_JOURNAL)` + `MoveFileExW` argtypes + restore `orig_io_prio`; batching `record_deprioritized_processes_batch` dan `self.wait(800)` di `ProActiveSchedulerWorker.stop()`; penulisan atomik `game_art_fetcher` tanpa global `socket.setdefaulttimeout`. |
| R36-06 | Optimasi Hot-Path (`core/__init__.py`, `core/audio_latency.py`, `core/streaming_zone_verifier.py`, `core/realtime_game_sentinel.py`, `core/anti_stutter.py`) | [MEDIUM] | Hapus blocking 50ms `cpu_percent` di `_cached_snapshot`; skip polling PDH saat throttled + game aktif; cache audio PIDs 30s; single `process_iter` pass di streaming verifier; `win_service_get` cepat di `get_service_status`; hapus 1Hz redundant timer lock & 15s idle heal. |
| R36-07 | Security & Mutation Gating (`core/fast_zero_paging.py`, `core/windows_service_suspender.py`, `core/hardware_present_engine.py`, `core/msi_injector.py`, `core/network_traffic.py`, `core/registry_backup.py`) | [MEDIUM] | `fast_zero_paging` default-safe R12-12 (skip `FeatureSettingsOverride*` tanpa opt-in); keluarkan `wuauserv` dari service suspender; gerbang `production_mutation_allowed()` di `hardware_present_engine`, `msi_injector`, `network_traffic`; restore `backup_avalon_*` dan `OpenKey` pada `NOT_PRESENT` di `registry_backup.py`. |
| R36-08 | Kebersihan Spec & UI Konsistensi (`RadeonBoost.spec`, `ui/profile_config_dialog.py`, `ui/diagnosis_wizard.py`, root `query`, `core/windows_service_suspender.pyc`) | [LOW] | Hapus hiddenimport non-existent `'ui.mini_overlay_original'`, perbaiki label AudioDG 14-15 & placeholder kill target aman, skip task HPET archived tanpa eksekusi, dan arsipkan `query` + `.pyc` duplikat ke `old usang/2026-11-12/`. |

---

## 2. Verifikasi & Kondisi Host

1. **`python -m unittest tests.test_round36_full_audit_hardening tests.test_exception_hygiene_scan`**: **13/13 PASS** (0.445s). AST exception hygiene scan bersih tanpa handler senyap tak terdokumentasi.
2. **`python tests/run_all_tests.py --quick --force`**: Total wall time **11.40s** (**717/724 PASS**, 0 error).
3. **`python tests/run_all_tests.py --force`**: Total wall time **21.56s** (**790/799 PASS**, 0 error).
4. **Analisis 9 kegagalan host-dependent pada run full suite**:
   - **8 test RTSS** (`test_core_dual_backend_pacing`, `test_ui_frame_pacer_engine_selector`, `test_non_ac_game_allows_rtss`, `test_rtss_mode_zeroes_amd_frtc`, `test_engine_change_when_disabled_does_not_apply`, `test_engine_change_when_enabled_dispatches_apply`, `test_r24_01_pacer_backend_rtss_exception_fallback`, `test_r28_01_rtss_full_flow_neutralize_then_release_all_restores_original`): Gagal karena pada host ini `C:\Windows\SysWOW64\mfc140.dll` (Microsoft Visual C++ 2015-2022 Redistributable x86) tidak terpasang (`Test-Path` = `False`), sehingga `rtss_preflight()` secara jujur mengembalikan `compatible: False` dan `pacer_backend` melakukan fallback aman ke `amd`.
   - **1 test DisplayCadenceHarmonizer** (`test_blackout_neutralization_and_instance_state`): Mengharapkan `60` pada monitor 120Hz, sedangkan monitor host saat ini mengembalikan pembagi `80` (mode 160Hz tanpa VRR aktif).
5. **`python sokara_doctor.py --scan`**: Status `WARNING` (non-elevated CLI shell, `rtss_runtime`: `vcruntime140_x86, mfc140_x86` tidak ditemukan, dan catatan lama `backup_integrity`).
