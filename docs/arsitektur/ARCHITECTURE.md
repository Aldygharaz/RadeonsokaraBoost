# Arsitektur Sistem — Sokara Boost Radeon

Status dokumen: Menggambarkan arsitektur aktual codebase dan deploy biner per Round 38 (R38).
Ruang lingkup: Topologi modul `.py` + `.pyc`, 6 layer arsitektur, Single Source of Truth (SSOT), model konkurensi, batas keamanan mutasi, skema persistensi, isolasi testing, dan pipeline packaging.

---

## 1. Diagram Blok Arsitektur Lintas Layer

```mermaid
flowchart TD
    L0["Layer 0: Boot & Diagnostics Entry\nmain.py | sokara_doctor.py | .bat launchers"]
    L1["Layer 1: PyQt6 Presentation & Overlays\nui/*.pyc (13) + ui/*.py (9) + ui/__init__.py shim (12 sections)"]
    L2["Layer 2: Orchestration & Hardening Facade\ncore/__init__.py shim (5,713L, Sections 1..17)\ncore/realtime_game_sentinel.py | core/dynamic_scheduler.py"]
    L3["Layer 3: Policy, Arbiter & Safety SSOTs\ncore/mutation_gate.py | core/ac_policy.py | core/affinity_arbiter.py\ncore/affinity_policy.py | core/memory_policy.py | core/registry_backup.py"]
    L4["Layer 4: Optimization & Pacing Engines\ncore/pacer_backend.py | rtss_pacer_engine.py | frtc_engine.pyc\ncore/gpu_clock_governor.py | hardware_present_engine.py\ncore/amd_sam_optimizer.py | audio_latency.py | network_traffic.py"]
    L5["Layer 5: Persistence, WAL & Native OS Bridge\ncore/paths.py | core/settings_store.pyc | core/session_journal.py\ncore/flight_recorder.py | core/gpu_telemetry.py\nWin32/DXGI/PDH/Registry/SC/PowerCfg/RTSS SharedMem"]

    L0 --> L1
    L0 --> L2
    L1 <--> L2
    L2 --> L3
    L2 --> L4
    L3 --> L4
    L4 --> L5
    L3 --> L5
```

---

## 2. Model Hibrida `.py` + `.pyc` (Non-Destructive Shim Architecture)

Sebagian modul lama aplikasi berada dalam bentuk bytecode terkompilasi Python 3.11 (`.pyc`, `68` file), sementara subsistem baru dan seluruh lapisan hardening dibangun sebagai source terbuka (`.py`, `55` file). Keduanya berintegrasi melalui aturan ketat berikut:

1. **Zero `.py`/`.pyc` Duplicate Rule**: Untuk setiap nama modul di `core/` atau `ui/`, hanya boleh ada satu representasi aktif (`.py` ATAU `.pyc`, tidak keduanya) agar import Python bersifat deterministik.
2. **Boundary Hardening Shims (`core/__init__.py` & `ui/__init__.py`)**:
   - **`core/__init__.py` (`5,713` baris)** mem-wrap simbol di modul `.pyc` dan `.py` saat package `core` di-import (tanpa efek samping penulisan file saat import). Bagian-bagian utamanya meliputi:
     - *64-bit Win32 API Strict Alignment Shield* (`VirtualAlloc`, `VirtualProtect`, `CreateWaitableTimerExW`, `SetWaitableTimer`, `QueryPerformanceCounter`)
     - *Browser & Environment Immunity Shield* + *Telemetry Snapshot Caching (`_cached_snapshot`)*
     - *R18-01 GPU Clock Governor Hot-Pacing Suppression*
     - *God-Tier Frame Pacer & Profiles Hardening Hooks* + *Console Pacer Hardening*
     - *Section 14 (Round 13 Tweaks & AMD Rollback Hardening)*: 12 wrapper (`CACAT-TR-01..12` untuk memory booster, CPU core parking, DXGI `OverlayTestMode`, GPU MSI-X interrupt priority, FlipQueueSize, memory compression, `WerSvc` start type preservation, AMD Anti-Lag 2, Async Compute Zero-RPM fan guard, tessellation, FRTC, dan Master Rollback R13)
     - *Section 15 (Round 2 / R14 Tweaks & Rollback Hardening)*: 12 wrapper (`CACAT-TR2-01..12` untuk `fast_zero_paging`, `frametime_smoother` / Spectre neutralizer, `shader_inspector`, `qos_network_engine`, `gpu_clock_lock`, `game_mode_shield`, `input_latency`, `advanced_kernel`, `esports_tuning`, `dpc_optimizer`, `direct_flip_opt`, dan Master Rollback R14)
     - *Section 16 (R37)*: Anti-Cheat Handle / `VM_READ` guard pada `core/process_api_detector.pyc` + bounded cache `(pid, create_time)` max `64`
     - *Section 17 (R38)*: Full mutation gate, registry backup snapshot, `amd_antilag2_pipeline` sync, dan `ac_policy` guard pada `core/tiktok_stream_optimizer.pyc`
   - **`ui/__init__.py` (`2,792` baris)** menyempurnakan widget `.pyc` di runtime lewat 10 blok patching utama (`# 1..7`, `# 10..12`):
     - Alias token warna di `theme.pyc` (`COLOR_*`, fallback `SEMANTIC_ACCENT` / `CYAN`)
     - Injeksi tab `Sokara Doctor & Triage` ke `DebugInspectorDialog` (`# 2`)
     - Submenu tray `Diagnostics & Debug` (`# 3`)
     - Hardening `GlobalAfkWatcher` headless guard (`# 4`), `RadialMetricGauge` zero-allocation (`# 5`), `ToastNotification` (`# 6`), `MiniHudOverlay` (`# 6.1`)
     - Lifecycle & worker teardown `MainWindow` (`# 7`), termasuk throttle `StreamerWidget.refresh_status` (`2.5s`) + marshal thread-safe GUI logs
     - `FramePacerWidget` & `FramePacerMiniWidget` hardening (`# 10`) dengan `_PacerUIWorker.stop(timeout=0.4)`
     - `ProfileConfigDialog` topologi CPU dinamis (`# 11`) dan Round 12 static FPS / non-modal boost harmonization (`# 12`)

---

## 3. Single Source of Truth (SSOT) Modules

| Domain Keputusan | Modul SSOT | Fungsi Kunci | Tanggung Jawab Tunggal |
|---|---|---|---|
| Paths & Isolasi Env | `core/paths.py`, `core/_env.py` | `is_test_environment()`, `app_data_dir()`, `get_logs_dir()`, `get_archive_dir()` | Menentukan path AppData vs `SOKARA_TEST_TEMP_ROOT` secara konsisten di seluruh modul. |
| Otorisasi Mutasi OS | `core/mutation_gate.py` | `production_mutation_allowed()`, `authorize_mutations(reason)` | Gerbang fail-closed sebelum operasi Registry, Service, PowerCfg, dan proses. |
| Keamanan Anti-Cheat | `core/ac_policy.py` | `is_anti_cheat_protected()`, `is_anti_cheat_system_signal_active()`, `allow_handle_ops()`, `allow_thread_level_ops()`, `is_pid_access_denied()` | Daftar 73 EXE AC, 9 proses AC, 6 service kernel AC, 6 allowlist thread, dan cache `_PERMANENT_DENIED_PIDS` (max `256`). |
| Topologi CPU Dual-CCX | `core/affinity_policy.py` | `get_topology_info()`, `is_streaming_active()`, `decide_game_cpus()`, `decide_streaming_cpus()` | Menentukan mask core untuk Game (`ALL_THREADS` 14T vs `CCX0_ALL` vs `ALL_PHYSICAL`) vs Streamer (CCX1). |
| Hak Prioritas Affinity | `core/affinity_arbiter.py` | `request_affinity()`, `release_affinity()`, `check_and_correct_affinity_drift()`, `start_drift_monitor()` | Mengelola klaim affinity terurut lewat `PRIORITY_MAP` (11 requester, prioritas `35..100`) dan mencegah perebutan mask antar subsistem. |
| Kebijakan Purge RAM | `core/memory_policy.py` | `mark_game_active()`, `mark_game_exited()`, `is_game_actively_running()`, `may_purge()` | TTL cache proses `2s`, fast-path AC via `pid_exists()`, emergency floor `512MB`. |
| Backup Registry | `core/registry_backup.py` | `snapshot_registry_value()`, `safe_registry_apply()`, `safe_registry_restore()` | Snapshot `NOT_PRESENT` & nilai awal sebelum mutasi serta proteksi `_TOXIC_TARGET_VALUES`. |
| Frame Pacer Arbiter | `core/pacer_backend.py` | `current_engine()`, `effective_engine()`, `apply()`, `release_all()`, `shutdown()` | Menjamin mutual exclusivity RTSS vs AMD FRTC, fallback AC, dan `_vrr_clamp`. |
| Pacer Thread Dispatch | `core/pacer_dispatch.py` | `PacerDispatcher`, `get_pacer_callback_bridge()` | Mengantrekan tugas pacing di background dan mengembalikan callback ke GUI thread via `QueuedConnection`. |
| Crash Recovery WAL | `core/session_journal.py` | `reconcile_startup_recovery()`, `mark_clean_shutdown()`, `read_journal()` | Pencatatan atomik CRC32 status tweaking OS untuk rollback otomatis pasca crash. |
| Telemetry & Anomali | `core/flight_recorder.py` | `record_event()`, `trigger_anomaly_dump()`, `get_recent_events()` | Ring buffer `1000` event, coalescing `60s`, dump asinkron maks `20` file. |

---

## 4. Arsitektur Konkurensi dan Komunikasi Lintas Thread

Sokara Boost Radeon memisahkan eksekusi GUI dari pekerjaan I/O, polling hardware, dan penulisan Windows API melalui batas thread yang eksplisit:

1. **GUI Main Thread (PyQt6 Event Loop)**:
   - Seluruh widget Qt (`MainWindow`, `FrametimeOscilloscope`, `CoreVisualizerWidget`, `MiniHudOverlay`, `InGameDebugPill`) hanya boleh dimutasi pada GUI thread.
   - Worker Python (`threading.Thread`) dilarang memanggil UI update atau `QTimer.singleShot` langsung ke widget; seluruh marshaling menggunakan sinyal Qt atau `_PacerCallbackBridge` (`Qt.ConnectionType.QueuedConnection` pada `core/pacer_dispatch.py`) serta `MainWindow._log` bridge di `ui/__init__.py`.
2. **Qt Worker Threads (`QThread`)**:
   - `RealtimeGameSentinel` (`core/realtime_game_sentinel.py`): Memantau proses game aktif, status sesi, drift healing, dan memicu transisi Boost/Restore dengan debounce.
   - `ProActiveSchedulerWorker` (`core/dynamic_scheduler.py`): Penjadwalan prioritas thread latar belakang dan specijalizasi thread target, dengan validasi `(pid, create_time)` saat restore.
   - `GlobalHotkeyWorker` (`core/global_hotkeys.py`): Window hook Win32 untuk 6 shortcut global.
   - `ArtWorker` (`core/game_art_fetcher.py`), `DoctorTaskWorker` (`ui/sokara_doctor_widget.py`), `_PacerUIWorker` (`ui/__init__.py`), serta worker Diagnosis Wizard (`DiagnosisFixWorker`, `DiagnosisSingleFixWorker`, `DiagnosisRollbackWorker`).
   - Setiap `QThread` memiliki mekanisme penghentian kooperatif (`stop()` / `requestInterruption()`) sebelum `wait()` pada saat penutupan dialog atau aplikasi.
3. **Daemon Watchdogs (Python `threading.Thread` / `Timer`)**:
   - `affinity_arbiter` drift monitor (`interval_s=15.0`).
   - `audio_latency` Audio Sanctuary watchdog (`interval_s=10.0`).
   - `streaming_zone_verifier` zone enforcement (`interval_s=15.0`).
   - `gpu_clock_governor` DPM stability monitor (`interval_s=15.0`).
   - `AmdRegWatchdog` (dihentikan eksplisit lewat `stop_amd_registry_watchdog()` pada teardown).
   - `PacerDispatcher` worker queue (berhenti cepat tanpa race sentinel `None`).
4. **Lock Ordering & Anti-Deadlock**:
   - Operasi eksternal yang lambat (`psutil.Process()`, query `winreg`, `subprocess` di `safe_exec.py`) dieksekusi **di luar** lock in-memory seperti `_ARBITER_LOCK` (`R37-06` di `sokara_doctor.py` dan `affinity_arbiter.py`) untuk mencegah thread starvation di UI maupun watchdog.

---

## 5. Batas Persistensi: Repositori vs AppData vs Runtime

Agar proyek bersifat stateless dan portabel, kode program terpisah tegas dari state runtime pengguna:

| Kategori | Lokasi Fisik | Isi Utama | Kebijakan Akses |
|---|---|---|---|
| **Kode & Aset App** | Workspace / `_MEIPASS` PyInstaller | `main.py`, `sokara_doctor.py`, `core/`, `ui/`, `assets/`, `bin/rtss/`, `GUIDEBOOK.md` | Read-only di runtime produksi (`bin/rtss/` disalin ke AppData Local saat provisioned). |
| **Konfigurasi & WAL** | `%APPDATA%\FPSBooster\` | `settings.json` (preferensi & backup registry), `profiles.json` (override profil), `session_journal.json` (WAL) | Ditulis atomik oleh `settings_store.pyc`, `profiles.pyc`, dan `session_journal.py`. |
| **Log & Blackbox** | `%APPDATA%\FPSBooster\logs\` (dan `logs/` lokal saat CLI Doctor) | `fault.log` (rotasi 2MB), `flight_recorder_*.json` (max 20, arsip ke `archive/`), `crash_blackbox_*.json` (max 10, arsip ke `arsip_crash/`), `diagnostic_*.json/.md` | Ditulis asinkron/terbatas ukuran agar tidak memicu disk bloat. |
| **Runtime RTSS** | `%LOCALAPPDATA%\FPSBooster\rtss\v73x\` | Binary RTSS 32-bit terisolasi, `Profiles\Global`, `Profiles\<game>.exe.cfg`, `Profiles\Config` | Dikelola penuh oleh `core/rtss_pacer_engine.py` (`provision_rtss_runtime`, backup/restore profil). |
| **Sandbox Testing** | `%TEMP%\sokara_test_isolated_*\` (`SOKARA_TEST_TEMP_ROOT`) | Simulasi `AppData\Roaming\FPSBooster` & `AppData\Local\FPSBooster` | Diciptakan dan dibersihkan oleh `tests/__init__.py`. |

---

## 6. Arsitektur Testing & Isolasi (`tests/`)

Keamanan pengujian terhadap host Windows dan data asli pengguna dijaga empat lapis di `tests/`:

1. **`tests/__init__.py`**: Menetapkan `SOKARA_TEST=1` dan mengalihkan `APPDATA` + `LOCALAPPDATA` ke direktori temporer `SOKARA_TEST_TEMP_ROOT` sebelum modul `core` melakukan write apa pun.
2. **`tests/conftest_guard.py`**: Memblokir accidental host mutation di level modul import dan fungsi API sensitif (`subprocess`, registry, powercfg, services).
3. **`tests/_host_mocks.py` (`HostMocks`)**: Otomatis membungkus `unittest.TestCase.run` untuk mem-mock panggilan host berat agar tes dapat berjalan paralel secara hermetik (kecuali test yang secara eksplisit menonaktifkannya untuk menguji guard).
4. **`tests/run_all_tests.py`**: Runner paralel multi-worker (`--jobs N`, mode `--quick` melompati `TEST_TIER = 'slow'`, mode penuh tanpa `--quick`, pengaman `--force` jika `main.py`/`RadeonBoost.exe` aktif atau tanpa isolasi), mencatat durasi per tes ke `scratch/test_timing/`.

---

## 7. Build & Packaging Architecture (`RadeonBoost.spec`)

- **Manifest & Elevation**: `RadeonBoost.manifest` menyertakan versi `2.0.0.0`, `requestedExecutionLevel level="requireAdministrator"`, dan `longPathAware=true`.
- **Artefak yang Dibundel PyInstaller**:
  - `assets/icon.ico`, `assets/sokara-logomark-dark.png` -> `assets/`
  - `GUIDEBOOK.md` -> root bundle
  - `bin/rtss/` -> `bin/rtss/`
  - `core/` (termasuk seluruh `.py` & `.pyc` + hidden imports) & `ui/`
  - Guard runtime PyInstaller: Saat build berjalan (`SOKARA_BUILD=1`), `mutation_gate.production_mutation_allowed()` bernilai `False` sehingga hook PyInstaller tidak pernah mengeksekusi mutasi OS.
- **Output Rilis**: `dist/RadeonBoost.exe` (one-file executable) + folder distribusi portabel `dist/Sokara_Boost_Radeon_Portable/` (`RadeonBoost.exe` + dokumen pengguna dari `docs/pengguna/`) beserta arsip zip `dist/Sokara_Boost_Radeon_Portable.zip`.
