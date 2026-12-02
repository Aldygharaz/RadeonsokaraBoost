# Panduan Audit Forensik, Cacat Logika & Peta Perbaikan Sistem — Sokara Boost Radeon
> Dokumen ini adalah panduan teknis komprehensif, acuan arsitektur, dan katalog audit cacat logika untuk **Claude** (Claude Code / Anthropic AI) saat melakukan inspeksi, pengerasan (hardening), eliminasi bug, dan optimasi pada repositori ini.

---

## 1. Identitas & Target Arsitektur Sistem

* **Nama Aplikasi**: Sokara Boost Radeon (Boost Radeon)
* **Tujuan**: Desktop system tuning & low-latency gaming engine berbasis Python 3.11 & PyQt6 untuk hardware scanout synchronization, DWM compositor bypass, low-jitter CPU affinity partitioning, dan zero-stutter frame pacing.
* **Target Hardware Spesifik**:
  - **CPU**: AMD Ryzen 7 3700X (8 Physical Cores / 16 Logical Threads, Arsitektur Zen 2 Matisse Dual-CCX):
    - `CCX0` (Core 0–7 logical / Thread 0–7): Dedicated Game Pipeline & High L3 Cache Locality (32MB L3 per-CCX, penalti latensi inter-CCX 35–50ns via Infinity Fabric).
    - `CCX1` (Core 8–15 logical / Thread 8–15): Windows OS, Background Tasks, Discord, Browser, Streaming Encoder (AMF/OBS).
    - `Audio Sanctuary` (Core 14–15 logical): Didedikasikan **SECARA EKSKLUSIF** untuk `audiodg.exe` dan `sokara_rnnoise_pro.exe` guna mencegah distorsi suara, DPC latency spike, dan audio dropouts.
  - **GPU**: AMD Radeon RX 6700 XT (12GB GDDR6, RDNA 2 Navi 22).
  - **RAM**: 16 GB DDR4 Dual-Channel (3200 MT/s).
  - **Display Target**: 120Hz / 144Hz / 160Hz FreeSync Premium / VRR Monitor.
  - **Target OS**: Windows 10 (22H2) & Windows 11 (23H2 & 24H2 build 26100+).
* **Status Codebase & Pengujian (Round 38 Baseline)**: **123 file aplikasi (`55` `.py` + `68` `.pyc`, zero duplikat)**, **122 modul unit test + 5 harness**, **818/818 Unit Tests PASS (full `--force`: 21.56s)** dan **743/743 PASS (`--quick --force`: 10.99s, 114 modul aktif)**.
* **Dokumen Referensi Utama Audit**: `docs/arsitektur/SPESIFIKASI_DAN_FITUR_LENGKAP.md`, `docs/arsitektur/ARCHITECTURE.md`, `docs/arsitektur/WORKFLOW.md`, `docs/arsitektur/API_CONTRACT.md`, dan `docs/audit/STATUS_TEMUAN.md`.
* **Audit Rekayasa Forensik Round 1**: Lihat [`CLAUDE_FRAMEPACER_STATIC_FPS_AUDIT.md`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/CLAUDE_FRAMEPACER_STATIC_FPS_AUDIT.md) untuk blueprint rekayasa 10 cacat logika frame pacer (CACAT-FP-01 s/d CACAT-FP-10) yang telah diimplementasikan dan diverifikasi 100% flatline.
* **Audit Rekayasa Forensik Round 2**: Lihat [`CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md) untuk investigasi dan implementasi 10 cacat logika lanjutan (CACAT-FP2-01 s/d CACAT-FP2-10) pada arsitektur dual-monitor, GPU DPM PowerPlay underclocking shield, dan phase lead alignment.

---

## 2. Struktur Repositori & Pola Monkey-Patching

Aplikasi memiliki struktur hybrid antara **source code terbuka (`.py`)** dan **modul terkompilasi bytecode (`.pyc-only`)**:

```
Boost Radeon/
├── core/
│   ├── __init__.py                     <-- MASTER CORE MONKEY-PATCH LAYER (Titik injeksi utama perbaikan)
│   ├── affinity_arbiter.py             <-- Centralized CPU Affinity Lock & Priority Manager
│   ├── timer_irq_lock.py               <-- 0.500ms High-Precision Multimedia Timer Resolution Engine
│   ├── hardware_present_engine.py      <-- DirectFlip True Hardware Scanout, MPO Bypass, DWM Latency
│   ├── dynamic_scheduler.py            <-- ProActiveSchedulerWorker & AutoBoost Thread Enforcer
│   ├── realtime_game_sentinel.py       <-- Background Game Detector, Foreground Watchdog, Drift Healer
│   ├── anti_stutter.py                 <-- GPU TDR Delay Shield, Background Service Pauser, Standby List Purge
│   ├── dxgi_hardware_sync.py           <-- Direct COM IDXGIOutput::WaitForVBlank Scanout Engine
│   ├── msi_injector.py                 <-- Message Signaled Interrupts (MSI-X) PCI Tuner
│   ├── network_traffic.py              <-- TCP/IP AckFrequency, NoDelay, SystemProfile Throttling
│   ├── gpu_clock_governor.py           <-- AMD Driver DPM Clock Floor & Watchdog Loop
│   ├── gpu_clock_lock.py               <-- PowerPlay Anti-Downclocking Registry Lock
│   ├── amd_sam_optimizer.py            <-- Smart Access Memory (ReBAR), HAGS, LargePageMinimum
│   ├── audio_latency.py                <-- MMCSS 2ms WASAPI Audio Buffer & Audio Sanctuary
│   ├── fast_zero_paging.py             <-- Spectre/Meltdown Mitigation & Memory Zeroing Tuner
│   ├── io_priority_engine.py           <-- ntdll!NtSetInformationProcess I/O (3) & Page Priority (5)
│   ├── safe_exec.py                    <-- Zero-Window (CREATE_NO_WINDOW) Subprocess Runner
│   ├── sokara_doctor.py                <-- Automated Self-Healing & Health Triage Engine
│   ├── flight_recorder.py              <-- Zero-Allocation In-Memory Ring Buffer Event Blackbox
│   ├── session_journal.py              <-- Crash-Resilient WAL Journal v2 with CRC32 Verification
│   ├── registry_backup.py              <-- Fail-Closed Non-Destructive Registry Manager (+ Toxic Backup Guard)
│   ├── mutation_gate.py                <-- Fail-Closed Guard Otorisasi Mutasi OS Produksi
│   ├── ac_policy.py                    <-- Kebijakan Anti-Cheat (73 EXEs, 6 Service Kernel, Allowlist Thread)
│   ├── pacer_backend.py                <-- Arbiter Dual-Engine Pacer (RTSS v7.3x vs AMD FRTC + VRR Clamp)
│   ├── rtss_pacer_engine.py            <-- Engine RTSS Runtime Provisioning, Exclusion AC & SharedMem
│   ├── pacer_dispatch.py               <-- Antrian Asinkron Pacer + QueuedConnection Bridge ke GUI
│   ├── display_vrr.py & frametime_source.py <-- Deteksi EDID VRR & Snapshot Statistik Frametime
│   ├── affinity_policy.py & memory_policy.py <-- SSOT Topologi Dual-CCX & Guard Purge RAM (512MB floor)
│   ├── paths.py & _env.py              <-- SSOT Direktori AppData vs Sandbox SOKARA_TEST_TEMP_ROOT
│   ├── settings_store.pyc              <-- [PYC] JSON Settings Store di %APPDATA%\FPSBooster
│   ├── profiles.pyc                    <-- [PYC] Game Profiles Store (17 DEFAULT_PROFILES)
│   ├── frame_pacer.pyc & precision_pacer_engine.pyc <-- [PYC] Frame Pacer Facade & Precision Engine
│   ├── optimizer.pyc & auto_islc.pyc & probalance.pyc <-- [PYC] Optimizer Facade, ISLC & ProBalance
│   ├── process_api_detector.pyc & tiktok_stream_optimizer.pyc <-- [PYC] API Detector & TikTok/MuMu Tuning (ter-wrap R37/R38)
│   └── (+ total 44 .py + 55 .pyc = 99 modul core; daftar lengkap di docs/arsitektur/SPESIFIKASI_DAN_FITUR_LENGKAP.md)
├── ui/
│   ├── __init__.py                     <-- MASTER UI MONKEY-PATCH LAYER (10 blok patching: MainWindow, Tray, Lifecycle, Widget Guards)
│   ├── main_window.pyc                 <-- [PYC] PyQt6 Main Application Window (9 Halaman Navigasi)
│   ├── theme.pyc                       <-- [PYC] UI Theme Colors & QSS Design Tokens (+ alias fallback di ui/__init__.py)
│   ├── sokara_doctor_widget.py         <-- Diagnostic & Self-Repair UI Widget (terpasang di Diagnosis & DebugInspectorDialog)
│   ├── diagnosis_wizard.py             <-- Smart Diagnosis Wizard (Admin check, VC++ x86, VRR, HPET, 1-Click Fix)
│   ├── in_game_debug_pill.py           <-- In-Game Telemetry & Drift Debug Pill Overlay
│   ├── frametime_graph.py & core_visualizer.py & lucide_icons.py & profile_config_dialog.py & toast.py <-- .py UI Widgets & Icon Cache
│   └── frame_pacer_widget.pyc & frame_pacer_mini_widget.pyc & streamer_widget.pyc & ... <-- [PYC] Widget GUI lainnya (total 9 .py + 13 .pyc = 22 modul ui)
├── tests/                              <-- 122 Modul Tes + 5 Harness (818 Unit Tests R38 — Wajib selalu PASS)
│   ├── run_all_tests.py                <-- Master Test Runner (--quick --force / --force)
│   ├── conftest_guard.py & _host_mocks.py <-- Isolasi Sandbox & Blocker Mutasi Host Non-Test
│   └── test_*.py                       <-- 122 modul regresi & verifikasi lintas round (R01–R38)
├── docs/
│   ├── arsitektur/                     <-- SPESIFIKASI_DAN_FITUR_LENGKAP.md, ARCHITECTURE.md, WORKFLOW.md, API_CONTRACT.md
│   ├── pengguna/                       <-- Panduan Pengguna & Portabel (disalin ke paket portable)
│   ├── pengukuran/                     <-- Data Pengukuran & Baseline (header mesin wajib, anti-fake)
│   └── audit/                          <-- Arsip Dokumen Audit per Round (R00-R38)
│       └── STATUS_TEMUAN.md            <-- Pelacak Status Temuan Audit (hanya OPEN/SEBAGIAN/RESOLVED/REGRESI)
├── main.py                             <-- Entrypoint GUI & Orchestrator Teardown
└── sokara_doctor.py                    <-- Entrypoint CLI Diagnostik & Self-Heal (--scan/--live/--repair/--heal)
```

### Aturan Folder Kerja
- Root hanya berisi: entry point, spec/manifest, README/CLAUDE/AGENTS/GUIDEBOOK, requirements, .gitignore, dan file .bat. Jangan membuat file baru di root.
- Dokumen audit: `docs/audit/R<NN>/R<NN>_<peran>_<jenis>_<topik>.md`
  - peran: `directive` | `antigravity` | `claude`
  - jenis: `report` | `fix` | `ringkasan`
  - topik: kebab-case singkat (mis. `frame-pacer`, `dashboard-fullthread`)
- Setiap temuan baru dicatat di `docs/audit/STATUS_TEMUAN.md`.
- Barang usang/duplikat/digantikan: pindah ke `old usang/<kategori>/`. Dilarang keras menghapus file.
- Tes tidak boleh menulis ke `core/` atau `ui/`. Wajib gunakan `SOKARA_TEST_TEMP_ROOT`.

### Mekanisme Patching Bytecode
Untuk seluruh modul yang berstatus `.pyc` (`optimizer`, `profiles`, `frame_pacer`, `precision_pacer_engine`, `main_window`, dll.), **perbaikan logika dilakukan melalui monkey-patching pada `core/__init__.py` dan `ui/__init__.py`**.
- Import `core` akan langsung mengeksekusi pengerasan fungsi tanpa merusak file `.pyc`.
- Jika Claude perlu memeriksa isi fungsi internal modul `.pyc`, gunakan modul Python `dis` (`dis.dis` atau `dis.get_instructions`).

---

## 3. Aturan Keselamatan Mutlak (Safety Rules & Red Lines)

Claude WAJIB mematuhi aturan ini tanpa pengecualian:

1. **LARANGAN KERAS BCD EDIT**:
   - Dilarang keras menyentuh `bcdedit` (`useplatformclock`, `disabledynamictick`, `tpm`, dll.). Fitur ini telah dinetralkan permanen. Modifikasi BCD berisiko merusak bootloader Windows!
2. **LARANGAN HAPUS FILE (Strict File Protection)**:
   - Dilarang mengeksekusi perintah penghapusan berkas (`rm`, `Remove-Item`, `del`, `unlink`) di workspace atau sistem tanpa izin eksplisit user.
   - Berkas usang WAJIB dipindahkan ke `old usang/<kategori>/`.
3. **LARANGAN EMOJI PADA ANTARMUKA & OUTPUT**:
   - Dilarang menggunakan emoji/emoticon sebagai icon pada PyQt6 UI. Wajib menggunakan `lucide-react` / SVG.
   - Komunikasi agent wajib lugas, to the point, padat, dan akurat secara teknis tanpa basa-basi berbelit-belit.
4. **POLA BACKUP REGISTRY NON-DESTRUKTIF**:
   - Setiap modifikasi registry WAJIB membaca nilai asli -> menyimpan ke `settings_store` (`backup_*`) -> baru menerapkan modifikasi.
   - Restorasi hanya boleh menghapus nilai jika nilai aslinya bernilai `NOT_PRESENT`.
5. **ISOLASI STERIL AUDIO SANCTUARY (Cores 14 & 15)**:
   - Cores 14 dan 15 pada Ryzen 7 3700X adalah milik eksklusif `audiodg.exe` / `rnnoise`. Jangan pernah mengalokasikan Cores 14 & 15 untuk proses game apapun.
6. **HIERARKI PRIORITAS AFFINITY ARBITER**:
   ```
   100: audio_sanctuary, streamer_optimizer
    95: master_profile
    90: manual (Boost manual via tombol UI)
    85: camera_zone
    80: frame_pacer
    70: daemon (AutoBoost background)
    60: sentinel (RealtimeGameSentinel drift correction)
    50: dynamic_scheduler
    40: mumu_optimizer
    35: probalance
   ```
   Prioritas lebih rendah dilarang menimpa (hijack) afinitas yang dikunci oleh prioritas lebih tinggi.
7. **PENCEGAHAN KILATAN CMD CONHOST**:
   - Seluruh eksekusi shell/PowerShell WAJIB menggunakan `core.safe_exec.run_silent()` atau `core.safe_exec.run_powershell_silent()` dengan flag `CREATE_NO_WINDOW = 0x08000000`.

---

## 4. Riwayat Hardening yang Telah Selesai (Rounds 1–7)

Pahami riwayat ini agar Claude tidak mengulangi pekerjaan yang sudah tuntas:

* **Round 1**: Eliminasi deadlock `time.sleep` pada worker stop event; resolusi timer 0.5ms per-process Win11 24H2; TDR delay adaptif (Win10: 4s, Win11: 8s); proteksi `wuauserv`.
* **Round 2**: Pembersihan residu `AllowTearing` dan `MaxFrameLatency`; inisialisasi counter sentinel anti-freeze 5s; isolasi permanen Audio Sanctuary Cores 14-15; sinkronisasi profil RLock.
* **Round 3**: Backup/restore simetris Spectre/Meltdown, DirectX UserGpu, HwSchMode, MMCSS Audio, dan PCI MSI-X; isolasi test runner via mock registry.
* **Round 4**: Pengerasan integritas file JSON (`_hardened_atomic_save_json`, karantina `.corrupt-<ts>`); degradasi aman settings_store; `closeEvent` delegasi ke hide-to-tray; unified registry manager `core/registry_backup.py`.
* **Round 5**: Stabilisasi jitter dan eliminasi crash worker background; pengerasan crash dump folder `%APPDATA%\FPSBooster\logs`.
* **Round 6**: WAL Session Journal v2 (`core/session_journal.py`) dengan CRC32; Flight Recorder non-blocking anomaly dump (`core/flight_recorder.py`); AC-Safe Mode (Anti-Cheat AccessDenied rate-limiting).
* **Console Pacer Overhaul (Round 1)**: Bypass Esports Trap (prioritas `CONSOLE_1:1` dan `CONSOLE_MULTI` atas monitor Hz); imunitas emulator VM Android (`EMULATOR_QPC`); netralisasi flicker fisik `ChangeDisplaySettingsExW` pada `DisplayCadenceHarmonizer`; penguncian `set_elastic_auto_tiering(False)` selama hot pacing; lock GPU clock floor 2200MHz RDNA 2.
* **Console Pacer Round 2 (Flawless Hardening)**:
  - **Pembasmian Fatal Access Violation (0xC0000005)**: Penegakan signature 64-bit strict Win32 API (`restype = ctypes.c_void_p`, `argtypes`) pada `VirtualAlloc`, `VirtualFree`, `CreateWaitableTimerExW`, `WaitForSingleObject`, dan `CloseHandle`. Menghentikan pemotongan pointer memori JIT dan kernel handle 64-bit ke 32-bit (`c_long`).
  - **Sinkronisasi State Harmonizer**: Update instance state singleton `_is_harmonized = True` pada `DisplayCadenceHarmonizer` untuk meniadakan peringatan *pulldown judder* pada Poka-Yoke Banner.
  - **Admin Guard Registry Anti-Chill**: Pengecekan `ctypes.windll.shell32.IsUserAnAdmin()`. Bypass HKLM secara senyap saat non-admin untuk meniadakan error toast merah di UI, dengan proteksi tetap aktif di HKCU DVR.
  - **Softening `AMD_DeLag` & VRR**: Menurunkan severity `AMD_DeLag` dan `Global_VRR_User` pada `StartupValidator` menjadi `LOW` (opsional) agar tidak memicu status merah palsu pada Sokara Doctor.
  - **Type Resilience**: Sanitasi tipe data `target_fps` pada `_detect_sync_mode` (kebal `None` dan string kosong).
  - **Workspace Hygiene**: Pemindahan berkas audit lama ke `docs/audit_history/` dan log lama ke `logs/archive/`.

---

## 5. Katalog Cacat Logika & Area Perbaikan Mendalam untuk Claude

Berikut adalah daftar **cacat logika tersembunyi, edge cases, dan peluang perbaikan arsitektural** yang teridentifikasi dalam audit forensik kode. Claude dapat memprioritaskan perbaikan pada poin-poin ini:

---

### Cacat Logika 1: Unhandled `FileNotFoundError` pada Loop Adapter `gpu_clock_governor.py`
* **File & Lokasi**: [`core/gpu_clock_governor.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/gpu_clock_governor.py#L126-L217) (fungsi `_apply_clock_floor_registry`)
* **Tingkat Keparahan**: **MEDIUM (Noise & Log Pollution)**
* **Akar Masalah**:
  Loop adapter memeriksa `0000` hingga `0015` (16 subkeys):
  ```python
  for i in range(16):
      sub_name = f"{i:04d}"
      sub_path = f"{base_path}\\{sub_name}"
      try:
          with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_read:
              ...
      except Exception as e:
          flight_recorder.record_event(
              subsystem="GPU_GOVERNOR",
              event_type="REGISTRY_PROBE_ERROR",
              message=f"Error probing GPU registry subkey {sub_name}: {e}",
              level="WARN",
          )
  ```
  Pada sistem nyata, biasanya hanya ada subkey `0000` (atau `0001`). Subkey `0002` sampai `0015` tidak ada. `OpenKey` melempar `FileNotFoundError` (`[WinError 2] The system cannot find the file specified`). Karena blok `except Exception` menangkap semua error tanpa mengecualikan `FileNotFoundError`, fungsi ini mencatat 14 event `REGISTRY_PROBE_ERROR` (level `WARN`) ke *Flight Recorder* **setiap kali loop watchdog berjalan**!
* **Solusi Perbaikan**:
  Tangkap `FileNotFoundError` secara eksplisit dan lanjutkan loop tanpa mencatat peringatan:
  ```python
      except FileNotFoundError:
          continue
      except Exception as e:
          # Catat hanya jika error selain FileNotFoundError (misal PermissionError)
  ```

---

### Cacat Logika 2: Unchecked HKLM Writes saat Aplikasi Berjalan Non-Admin
* **File & Lokasi**:
  1. [`core/audio_latency.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/audio_latency.py#L41-L49) (`apply_wasapi_low_latency_audio`)
  2. [`core/hardware_present_engine.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L246-L255) (`apply_console_presentation_tuning`)
  3. [`core/gpu_clock_lock.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/gpu_clock_lock.py#L48-L72) (`apply_gpu_clock_floor_lock`)
* **Tingkat Keparahan**: **HIGH (Pemicu Error Toast / Log Spam)**
* **Akar Masalah**:
  Saat game terdeteksi, `RealtimeGameSentinel` memicu pipeline:
  - `audio_latency.apply_wasapi_low_latency_audio()` mencoba menulis 7 key ke `HKLM\...\Multimedia\SystemProfile\Tasks\Audio`.
  - `hardware_present_engine.apply_console_presentation_tuning()` mencoba menulis `TurboSync=0` dan `AntiLag=1` ke `HKLM\...\Class\{...}`.
  - `gpu_clock_lock.apply_gpu_clock_floor_lock()` mencoba menulis PowerPlay keys ke `HKLM\...\Class\{...}`.
  Jika user menjalankan Boost Radeon tanpa "Run as Administrator", seluruh pemanggilan `safe_registry_apply` pada HKLM akan gagal dengan `PermissionError: [WinError 5] Access is denied`, yang kemudian dicatat sebagai `level="ERROR"` di *Flight Recorder*.
* **Solusi Perbaikan**:
  Bungkus modifikasi registry HKLM dengan pengecekan `is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0`.
  - Jika `is_admin == True`: jalankan modifikasi HKLM.
  - Jika `is_admin == False`: lewati penulisan HKLM secara diam-diam (*silent skip*), dan tetap jalankan isolasi CPU affinity / task pinning (karena task pinning di user space tidak memerlukan hak admin).

---

### Cacat Logika 3: Destructive Overwrite pada `DirectXUserGlobalSettings`
* **File & Lokasi**: [`core/hardware_present_engine.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L215-L217) & [`L287-L302`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L287-L302)
* **Tingkat Keparahan**: **MEDIUM (Potensi Menimpa Konfigurasi Pengguna)**
* **Akar Masalah**:
  Pada `apply_directflip_hardware_scanout` (baris 114–118), nilai string `DirectXUserGlobalSettings` dimodifikasi secara aman menggunakan `merge_key_value_string(orig_dx, updates)` sehingga pengaturan lain milik pengguna tetap terjaga.
  Namun pada `apply_console_presentation_tuning` (baris 216–217):
  ```python
  cfg = f"AutoHDREnable=0;VRROptimizeEnable=1;DirectFlipEnable=1;SwapEffectUpgradeEnable=1;AllowTearing={allow_tearing};MaxFrameLatency=1;ConsoleCadenceLock={target_fps};"
  winreg.SetValueEx(k, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, cfg)
  ```
  String tersebut **ditimpa total** secara mentah! Pengaturan custom DirectX yang sudah ada sebelumnya (seperti preferensi HDR atau custom flags) akan hilang.
  Selain itu, pada `restore_console_presentation_tuning` (baris 299–300), jika nilai backup tidak ditemukan, fungsi ini menulis string hardcoded `cfg = "AutoHDREnable=0;..."`.
* **Solusi Perbaikan**:
  Gunakan `merge_key_value_string` pada `apply_console_presentation_tuning` dengan membaca nilai saat ini, menyimpan backup nilai awal, dan melakukan merge kunci baru (`AllowTearing`, `ConsoleCadenceLock`, dll.). Saat restore, gunakan backup asli untuk mengembalikan nilai secara atomik.

---

### Cacat Logika 4: Asimetri Pemulihan saat Game Ditutup (`unified_restore_system_state`)
* **File & Lokasi**: [`core/realtime_game_sentinel.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/realtime_game_sentinel.py#L180-L238)
* **Tingkat Keparahan**: **MEDIUM (State Residue)**
* **Akar Masalah**:
  Saat game aktif terdeteksi, `_apply_instant_game_lock` memicu:
  1. Background process CCX1 isolation
  2. GPU clock floor lock
  3. Frame pacer hot apply (`frame_pacer.apply_hot_pacing`)
  4. DirectFlip presentation tuning (`enforce_process_directflip_preferences`)
  Namun saat game ditutup dan `unified_restore_system_state` dieksekusi setelah grace period 8 detik:
  - Background processes dipulihkan: `optimizer.restore_isolated_background_processes()` [YA]
  - GPU clock dipulihkan: `gpu_clock_lock.restore_gpu_clock_floor()` [YA]
  - Affinity dead PID dilepas: `affinity_arbiter.release_affinity()` [YA]
  - Services dipulihkan: `anti_stutter.resume_background_services()` [YA]
  - **Frame pacer**: TIDAK dipulihkan/dinetralkan ke baseline!
  - **Console presentation tuning**: `restore_console_presentation_tuning()` TIDAK dipanggil!
  Akibatnya, flag `ConsoleCadenceLock` dan status pacer tetap tertinggal di registry setelah sesi permainan berakhir.
* **Solusi Perbaikan**:
  Tambahkan pemulihan pacer dan presentation tuning ke dalam blok `_do_restore()` pada `unified_restore_system_state`:
  ```python
  # Step 5: restore frame pacer and presentation tuning
  try:
      from core import hardware_present_engine, frame_pacer
      hardware_present_engine.restore_console_presentation_tuning()
      # Jika pacer tidak dikunci permanen oleh dashboard, kembalikan ke uncapped
  except Exception:
      pass
  ```

---

### Cacat Logika 5: Asumsi Single-Monitor pada `DxgiHardwareVBlankSync`
* **File & Lokasi**: [`core/dxgi_hardware_sync.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/dxgi_hardware_sync.py#L111-L135)
* **Tingkat Keparahan**: **LOW-MEDIUM (Multi-Monitor Glitch)**
* **Akar Masalah**:
  `DxgiHardwareVBlankSync._init_dxgi()` melakukan iterasi `EnumOutputs` dan langsung mengikat dirinya ke output pertama yang berhasil diuji:
  ```python
  test_hr = wait_fn(p_out.value)
  if test_hr == S_OK:
      self._p_adapter = p_adapt
      self._p_output = p_out
      self._wait_for_vblank_fn = wait_fn
      return True
  ```
  Pada setup multi-monitor (misal: Monitor Utama 160Hz di DisplayPort dan Monitor Kedua 60Hz di HDMI), jika `Output_0` ternyata adalah monitor kedua (60Hz), maka pemanggilan `wait_for_vblank()` akan tersinkronisasi ke VBlank monitor sekunder (60Hz), bukan monitor gaming utama (160Hz)! Hal ini memicu micro-stuttering dan tearing parah pada monitor utama.
* **Solusi Perbaikan**:
  Gunakan `GetMonitorInfoW` / `MonitorFromWindow` atau periksa `DXGI_OUTPUT_DESC.DesktopCoordinates` untuk memastikan bahwa display output yang dipilih adalah monitor yang memiliki koordinat primer `(0, 0)` atau monitor tempat game aktif berada.

---

### Cacat Logika 6: Kepatuhan W^X (Write XOR Execute) pada JIT Spinwait Memory
* **File & Lokasi**: [`core/precision_pacer_engine.pyc`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/precision_pacer_engine.pyc) & [`core/__init__.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/__init__.py#L14)
* **Tingkat Keparahan**: **LOW (Keamanan Windows 11 24H2 / HVCI)**
* **Akar Masalah**:
  Inisialisasi kode JIT native pause stub menggunakan `PAGE_EXECUTE_READWRITE` (0x40):
  `kernel32.VirtualAlloc(None, 16, 0x1000, 0x40)`
  Pada Windows 11 24H2 dengan Hypervisor-Protected Code Integrity (HVCI) atau Exploit Protection (Arbitrary Code Guard / ACG), alokasi memori yang sekaligus dapat ditulis dan dieksekusi (`RWX`) dapat diblokir atau memicu peringatan Defender/EDR.
* **Solusi Perbaikan**:
  Alokasikan dengan `PAGE_READWRITE` (0x04) -> salin bytecode stub (`0xF3 0x90 0xC3`) -> gunakan `kernel32.VirtualProtect` untuk mengubah proteksi ke `PAGE_EXECUTE_READ` (0x20). Pola W^X ini 100% compliant dengan standar keamanan modern Windows kernel.

---

### Cacat Logika 7: Validasi QPC Frequency saat Wake from Sleep / Hibernate
* **File & Lokasi**: [`core/precision_pacer_engine.pyc`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/precision_pacer_engine.pyc)
* **Tingkat Keparahan**: **LOW (Edge Case)**
* **Akar Masalah**:
  Frekuensi QPC (`QueryPerformanceFrequency`) dibaca sekali saat startup. Jika PC masuk ke mode Sleep / Modern Standby (S0ix) lalu bangun kembali, atau jika terjadi skew kalkulasi delta tick setelah jeda waktu yang sangat panjang (> 24 jam), perhitungan frametime interval dapat mengalami anomali sesaat sebelum normal kembali.
* **Solusi Perbaikan**:
  Tambahkan sanitas timestamp delta: jika `elapsed_ticks < 0` atau `elapsed_s > 10.0` (indikasi sleep/resume), reset baseline deadline ke QPC saat ini tanpa melakukan sleep atau spin kompensasi.

---

## 6. Standar Prosedur Pengujian & Verifikasi

Setiap perbaikan kode yang dilakukan oleh Claude **WAJIB** diverifikasi menggunakan perintah berikut:

### 1. Menjalankan Regression Test Frame Pacer Flatline:
```powershell
python -m unittest tests/test_console_framepacer_flatline.py -v
```

### 2. Menjalankan Seluruh Test Suite (353+ Tests Wajib Hijau):
```powershell
python -X faulthandler tests/run_all_tests.py
```
*Kriteria Sukses: `ALL TESTS PASSED: 353 tests completed with 0 errors/failures`.*

### 3. Menguji Self-Healing & Health Check:
```powershell
python sokara_doctor.py --all
```

---

## 7. Status Eksekusi Perbaikan Round 8 (COMPLETED)

Semua 7 cacat logika forensik telah berhasil diperbaiki, diverifikasi, dan dilindungi oleh regression test suite (`tests/test_claude_logic_fixes_round8.py`):

| ID Cacat | Modul File | Status | Solusi Implementasi |
|---|---|---|---|
| **BUG-LOGIC-01** | `core/gpu_clock_governor.py` & `core/gpu_clock_lock.py` | RESOLVED | Menangani `FileNotFoundError` secara diam-diam saat scan adapter `0000`–`0015` (menghapus 14 false WARN); menambahkan proteksi `is_admin` pada registry lock HKLM. |
| **BUG-LOGIC-02** | `core/audio_latency.py` | RESOLVED | Memeriksa elevasi `is_admin` sebelum mencoba modifikasi HKLM AudioDG, mencegah 7 error `REGISTRY_APPLY_FAILED` pada non-admin. |
| **BUG-LOGIC-03** | `core/hardware_present_engine.py` | RESOLVED | Menambahkan `is_admin` guard pada penulisan HKLM driver class (`TurboSync`/`AntiLag`) dan HKLM MPO (`OverlayTestMode`). |
| **BUG-LOGIC-04** | `core/hardware_present_engine.py` | RESOLVED | Mengganti string overwrite destruktif dengan `merge_key_value_string`, fail-closed backup, dan restorasi simetris. |
| **BUG-LOGIC-05** | `core/realtime_game_sentinel.py` | RESOLVED | Menambahkan Step 5 pada `unified_restore_system_state` untuk memanggil `hardware_present_engine.restore_console_presentation_tuning()` dan `frame_pacer.disable_frame_pacing()` saat game ditutup. |
| **BUG-LOGIC-06** | `core/dxgi_hardware_sync.py` | RESOLVED | Menambahkan `DXGI_OUTPUT_DESC` dan memprioritaskan monitor primer (`DesktopCoordinates.left == 0 and top == 0`), mencegah desync multi-monitor. |
| **BUG-LOGIC-07** | `core/__init__.py` | RESOLVED | Menerapkan alokasi memori W^X (Write XOR Execute) via `VirtualProtect(PAGE_EXECUTE_READ = 0x20)` untuk native pause stub. |

---

## 8. Status Eksekusi Perbaikan Round 9 (COMPLETED) — Static FPS & Flatline Cadence

Sepuluh cacat logika forensik frame pacer telah berhasil diperbaiki, diverifikasi, dan dilindungi oleh unit test suite (`tests/test_frame_pacer_static_fps_cadence.py`):

| ID Cacat | Modul File | Status | Solusi Implementasi |
|---|---|---|---|
| **CACAT-FP-01** | `core/__init__.py` (`_wait_to_deadline`) | RESOLVED | Mengganti spin threshold statis 400µs yang lebih sempit dari timer quantum 500µs dengan threshold adaptif 1.25ms–2.0ms (`max(0.00125, min(0.0020, target_ms * 0.15))`). Menghilangkan sporadic frame drop & overshoot. |
| **CACAT-FP-02** | `core/__init__.py` (`set_console_cadence_mode`) | RESOLVED | Mematikan Holt-Winters double exponential smoothing (`predictive_feedforward_active = False`, `_predicted_render_ms = target_ms`, `_hw_trend = 0.0`) dan mengunci `elastic_auto_tiering = False` saat console cadence mode aktif. |
| **CACAT-FP-03** | `core/__init__.py` (`_evaluate_pi_controller`) | RESOLVED | Menetralkan PI hunting (`_pi_deadline_lead_ticks = 0`, `active_correction_fps = 0.0`) saat mode console aktif guna mencegah akumulasi drift temporal. |
| **CACAT-FP-04** | `core/hardware_present_engine.py` & `core/__init__.py` | RESOLVED | Hierarki multi-limiter diselaraskan: DirectX DirectFlip swapchain & pacer menjadi primary master, driver Anti-Chill dinonaktifkan (`ChillEnabled = 0`), mencegah phase beating. |
| **CACAT-FP-05** | `core/hardware_present_engine.py` | RESOLVED | DirectFlip hardware scanout (`DirectFlipEnable=1`, `VRROptimizeEnable=1`) dengan `AllowTearing=0` untuk monitor VRR FreeSync, mengeliminasi pulldown judder. |
| **CACAT-FP-06** | `core/__init__.py` (`_pacer_worker_loop`) | RESOLVED | Mengunci thread worker pacer secara eksklusif ke CCX1 Cores 8 & 9 (`0x0300`) dengan prioritas `THREAD_PRIORITY_TIME_CRITICAL` (15), mengisolasi pacer dari CCX0 game cores dan Cores 14-15 Audio Sanctuary. |
| **CACAT-FP-07** | `core/__init__.py` (`apply_hot_pacing` / `disable_frame_pacing`) | RESOLVED | Mengintegrasikan `cstate_inhibitor.apply_cstate_sleep_inhibitor()` saat hot pacing aktif (`cstate_clamped = True`) dan memulihkannya saat pacer dinonaktifkan (`cstate_clamped = False`), meniadakan C1E/C6 wake-up latency. |
| **CACAT-FP-08** | `core/__init__.py` (`_wait_to_deadline`) | RESOLVED | Menambahkan sanity clamp delta QPC (`rem_ticks < -qpc_freq or rem_ticks > (qpc_freq * 10)`) untuk menangani lonjakan tick counter saat sistem resume dari sleep/modern standby tanpa crash/hang. |
| **CACAT-FP-09** | `core/dxgi_hardware_sync.py` | RESOLVED | IDXGIOutput hardware VBlank sync dikonfigurasi dengan zero Python allocation dan koordinat desktop primer (`(0,0)`). |
| **CACAT-FP-10** | `core/anti_stutter.py` | RESOLVED | Algoritma ISLC standby list purge aktif saat standby > 3500MB & free < 2048MB dengan proteksi status gameplay aktif. |

---

## 9. Status Eksekusi Perbaikan Round 10 (Round 2 Audit — CACAT-FP2-01 s/d CACAT-FP2-10)

Sepuluh cacat logika lanjutan dari blueprint [`CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md) telah berhasil diperbaiki, diverifikasi, dan dilindungi oleh unit test suite (`tests/test_frame_pacer_round2_audit.py`):

| ID Cacat | Modul File | Status | Solusi Implementasi |
|---|---|---|---|
| **CACAT-FP2-01** | `core/__init__.py` (`_hardened_detect_sync_mode`) | RESOLVED | Smart argument unpacking positional args dinamis berbasis inspeksi tipe data (`str` vs `int`/`float`). Memperbaiki fatal crash `TypeError: '<=' not supported between instances of 'str' and 'int'` saat pemanggilan `(60, 'ESPORTS')`. |
| **CACAT-FP2-02** | `core/dxgi_hardware_sync.py` & `core/__init__.py` | RESOLVED | Menambahkan runtime API `bind_to_monitor_of_window(hwnd)` dan seleksi display primer berbasis `DesktopCoordinates.left == 0 and top == 0` dan `MonitorFromWindow`, mencegah pembajakan VBlank oleh secondary monitor 60Hz pada setup dual-monitor. |
| **CACAT-FP2-03** | `core/hardware_present_engine.py` | RESOLVED | True Hardware DirectFlip swapchain diaktifkan independen (`FSO_Enable=1`, `WindowedOptimizations=1`, `GameDVR_DXGIHonorFSEWindowsCompatible=1`), mengisolasi scanout monitor utama dari DWM demotion saat video/stream aktif di layar 60Hz. |
| **CACAT-FP2-04** | `core/__init__.py` & `core/display_cadence_harmonizer.pyc` | RESOLVED | Dynamic Integer Divisor Harmonizer diterapkan via `calculate_integer_divisor_fps`: memanjangkan interval VBlank jika VRR FreeSync aktif, atau menyelaraskan target FPS ke pembagi bulat terdekat (160Hz -> 80 FPS; 144Hz -> 72 FPS; 120Hz -> 60 FPS) jika fixed-refresh untuk mencegah 3:2 pulldown judder. |
| **CACAT-FP2-05** | `core/__init__.py` & `core/gpu_clock_lock.py` | RESOLVED | GPU DPM PowerPlay underclocking shield sinkron saat pacer start (`apply_gpu_clock_floor_lock(source="pacer")`), mengunci `PP_MinGfxClkFreq = 2200` MHz, `PP_SclkDeepSleepDisable = 1`, `PP_GfxOffControl = 0` guna mengeliminasi 35-50ms render stall pada frame beban rendah. |
| **CACAT-FP2-06** | `core/__init__.py` (`_wx_hardened_pacer_init`, `_hardened_get_metrics`) | RESOLVED | Bias awal `_smooth_jitter_ms = 0.02` dieliminasi saat inisialisasi; pemotongan instan decay EMA (`_smooth_jitter_ms = 0.0`, `jitter_ms = 0.0`) saat mode console cadence aktif atau raw jitter <= 0.03ms. |
| **CACAT-FP2-07** | `core/__init__.py` (`PokaYokeGuardian.inspect_system_conflicts`) | RESOLVED | Deteksi in-game limiter ditambahkan ke Poka-Yoke Guardian: merekomendasikan `fps_max 0` / `t.MaxFPS 0` saat Sokara Pacer aktif guna mengeliminasi lonjakan phase beating akibat deviasi frekuensi kristal osilator clock. |
| **CACAT-FP2-08** | `core/hardware_present_engine.py` | RESOLVED | Restorasi simetris fail-closed diterapkan untuk subkey driver AMD (`TurboSync`, `AntiLag`, `FlipQueueSize`) di HKLM dan HKCU `Software\AMD\DVR` via `safe_registry_apply` dan `safe_registry_restore`. |
| **CACAT-FP2-09** | `core/__init__.py` & `core/realtime_game_sentinel.py` | RESOLVED | Windows 11 24H2 Process Power Throttling (EcoQoS) dibebaskan untuk target game PID (`ControlMask = 0x5`, `StateMask = 0`), memaksa kernel tidak mengabaikan resolusi timer 0.5ms. |
| **CACAT-FP2-10** | `core/anti_stutter.py` (`check_and_auto_purge_standby`) | RESOLVED | Disk I/O Throughput Guard disisipkan: pembersihan standby list ditunda (`reason: disk_io_busy_loading_assets`) jika throughput baca disk > 5 MB/s, mencegah hard page fault micro-freezes 30-80ms saat loading screen. |

---

## 10. Format Pelaporan untuk User

Saat Claude selesai mengevaluasi atau memperbaiki poin-poin di atas:
1. **To the Point & Padat**: Langsung paparkan temuan teknis tanpa basa-basi pembuka.
2. **Detail Komprehensif**: Sertakan tabel ringkasan (ID Cacat, File, Status, Dampak).
3. **Bukti Testing**: Sertakan potongan output dari terminal yang membuktikan bahwa seluruh test suite tetap 100% pass (hijau).


---

## 11. Ringkasan Evolusi Hardening Lanjutan (Rounds 11–38)

Sejak Round 10, codebase mengalami ekspansi besar dan saat ini berada pada baseline **Round 38 (R38)**:

1. **Rounds 11–15 (Dashboard, Static FPS & Tweaks/Rollback)**:
   - Implementasi `affinity_policy.py` (14T `ALL_THREADS` untuk AAA vs `CCX0_ALL` untuk Esports/Streamer + Audio Sanctuary Cores 14–15) dan `core/__init__.py` Section 14–15 (`CACAT-TR-01..12` & `CACAT-TR2-01..12`) dengan pre-snapshot registry & Symmetrical Master Rollback.
2. **Rounds 16–29 (Safety Gates, Dual-Engine Frame Pacer & SSOT)**:
   - Penambahan `mutation_gate.py` (fail-closed guard), `ac_policy.py` (`73` EXEs + `9` proses AC + `6` service kernel + `6` `THREAD_LEVEL_SAFE_ALLOWLIST` + `_PERMANENT_DENIED_PIDS` max `256`), `paths.py`, dan `_env.py`.
   - Arsitektur Dual-Engine Frame Pacer (`pacer_backend.py` + `rtss_pacer_engine.py` + `pacer_dispatch.py` + `display_vrr.py` + `frametime_source.py`) dengan mutual exclusivity RTSS v7.3x vs AMD FRTC, fallback AC, dan `_vrr_clamp`.
   - Konsolidasi dokumen audit terstruktur di `docs/audit/R<NN>/` dan `docs/audit/STATUS_TEMUAN.md`.
3. **Rounds 30–35 (Parallel Runner, Toxic Backup & FSR 4.1 Compatibility)**:
   - Akselerasi `tests/run_all_tests.py` (`--jobs N` & `--quick` mode), penghapusan duplikasi `.py`/`.pyc`, penambahan `_TOXIC_TARGET_VALUES` di `core/registry_backup.py`, dan validasi kompatibilitas Adrenalin / FSR 4.1 / MPO DirectFlip.
4. **Rounds 36–38 (Full AST + Bytecode `.pyc` Hardening & Binary Deploy)**:
   - Pensiun BCD tweaks (`backups/bcd_tweaks_archived`), `core/__init__.py` Section 16 (`process_api_detector.pyc` AC/`VM_READ` guard) dan Section 17 (`tiktok_stream_optimizer.pyc` mutation gate/snapshot/AC guard), penambahan `native_api.is_admin`, perbaikan `theme.INFO` fallback, pre-filter AC di `probalance.pyc` & `deep_ram_optimizer.pyc`, validasi `(pid, create_time)` anti PID-reuse, throttle `StreamerWidget` (`2.5s`) + cache ikon terikat (`256` entri), dan teardown kooperatif worker UI.
   - Verifikasi akhir R38 (dengan VC++ Redistributable x86 aktif): `python tests/run_all_tests.py --quick --force` **743/743 PASS** (`10.99s`), `python tests/run_all_tests.py --force` **818/818 PASS** (`21.56s`, `122` modul), dan biner `dist/RadeonBoost.exe` (`42,728,874` bytes) terbuild bersih.
