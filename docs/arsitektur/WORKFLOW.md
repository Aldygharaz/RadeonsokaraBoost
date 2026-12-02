# Workflow Operasional dan Alur Pengembangan — Sokara Boost Radeon

Dokumen ini memetakan alur eksekusi runtime aplikasi (startup hingga teardown) serta workflow pengembangan, audit, pengujian, dan build executable per kondisi Round 38 (R38).

---

## 1. Alur Startup, UAC, Single-Instance Mutex, dan WAL Recovery

Entry point: `main.py` (`579` baris).

```mermaid
flowchart TD
    S["Start main.py / RadeonBoost.exe"] --> E{"Admin UAC?\n(--no-elevate check)"}
    E -- "Bukan Admin" --> RE["ShellExecuteW runas\nElevate & Exit child"]
    E -- "Sudah Admin" --> CWD["Lock CWD & UTF-8 streams"]
    CWD --> M{"CreateMutexW\nSokara_RadeonBoost_GodTier_Mutex"}
    M -- "ERROR_ALREADY_EXISTS" --> EX["Fokus instance lama / Exit"]
    M -- "Owned (sys._rb_mutex)" --> FLT["Init faulthandler + fault.log (2MB rotation)"]
    FLT --> APP["Boot QApplication & MainWindow\n(--minimized / -m jika headless tray)"]
    APP --> REC["Async thread: _async_startup_recovery()"]
    REC --> WAL{"session_journal.reconcile_startup_recovery()\nKotor dari crash?"}
    WAL -- "Ya" --> FIX["Pulihkan services, GPU clock, powercfg,\nRTSS limit, priority (validasi create_time)"]
    WAL -- "Tidak" --> HK["Start GlobalHotkeyWorker & Sentinel"]
    FIX --> HK
```

Urutan penting saat startup:
1. Import `core` dan `ui` tidak memicu penulisan file apa pun ke disk (efek samping import dilarang oleh `AGENTS.md` Bagian 6).
2. Mutasi produksi baru diizinkan setelah `main.py` melewati mutex dan `production_mutation_allowed()` bernilai `True`.
3. Jika sesi sebelumnya mati mendadak (listrik padam atau terminate paksa), `_async_startup_recovery()` memanggil `session_journal.reconcile_startup_recovery()` di thread terpisah agar UI tetap responsif saat boot.

---

## 2. Alur Deteksi Game Real-Time, Gerbang Anti-Cheat, dan Affinity Arbiter

Komponen utama: `core/realtime_game_sentinel.py`, `core/ac_policy.py`, `core/affinity_policy.py`, `core/affinity_arbiter.py`, `core/dynamic_scheduler.py`.

```mermaid
sequenceDiagram
    participant FG as "Foreground / Process Scan"
    participant SNT as "RealtimeGameSentinel"
    participant AC as "core/ac_policy.py"
    participant AP as "core/affinity_policy.py"
    participant ARB as "core/affinity_arbiter.py"
    participant WAL as "core/session_journal.py"

    FG->>SNT: Poll proses aktif + debounce
    SNT->>AC: allow_handle_ops(game_exe, pid) & system_signal
    alt Game Anti-Cheat / AccessDenied
        AC-->>SNT: False (catat di _PERMANENT_DENIED_PIDS)
        SNT->>AC: allow_thread_level_ops(game_exe)
        note over SNT,ARB: Skip OpenProcess / SetProcessAffinityMask / EmptyWorkingSet
    else Game Non-AC
        AC-->>SNT: True
        SNT->>AP: decide_game_cpus(game_exe, context)
        AP-->>SNT: List CPU (14T ALL_THREADS / CCX0 / ALL_PHYSICAL)
        SNT->>ARB: request_affinity(pid, cpus, caller="sentinel", priority=90)
        ARB-->>SNT: Applied (di luar _ARBITER_LOCK untuk psutil ops)
        SNT->>WAL: Catat status sesi aktif
    end
```

Aturan selama game aktif:
1. **`memory_policy.mark_game_active(name, pid)`** menutup izin `may_purge("periodic")` selama game berjalan, kecuali RAM bebas jatuh di bawah floor darurat `512MB`.
2. **Watchdog Periodik Berjalan Paralel**:
   - `affinity_arbiter` drift monitor (`15.0s`),
   - `audio_latency` Audio Sanctuary Core 14–15 (`10.0s`),
   - `gpu_clock_governor` DPM stability monitor (`15.0s`),
   - `streaming_zone_verifier` (`15.0s` jika mode streamer aktif).
3. Saat game keluar, `unified_restore_system_state(source, dead_pid)` mengembalikan power scheme, clock GPU, services, dan prioritas proses yang diturunkan (`ProActiveSchedulerWorker._restore_background_priorities`) dengan validasi `(pid, create_time)` agar tidak mengenai PID baru hasil reuse OS.

---

## 3. Alur Dual-Engine Frame Pacer dan Umpan Balik UI

Komponen utama: `core/pacer_backend.py`, `core/rtss_pacer_engine.py`, `core/frtc_engine.pyc`, `core/display_vrr.py`, `core/pacer_dispatch.py`.

```mermaid
flowchart LR
    REQ["User / Sentinel / Profile\n(target_fps, engine_pref)"] --> ACCHK{"ac_policy:\nAC kernel aktif?"}
    ACCHK -- "Ya & RTSS unsafe" --> FRTC["Pilih Engine: AMD FRTC"]
    ACCHK -- "Aman" --> PRE{"rtss_preflight()\nmfc140 + vcruntime140?"}
    PRE -- "Compatible & Engine=RTSS" --> RTSS["Pilih Engine: RTSS v7.3x"]
    PRE -- "False" --> FRTC

    RTSS --> VRR["display_vrr.vrr_status()\n_vrr_clamp(fps, hz, mode)"]
    FRTC --> VRR

    VRR --> EX1["RTSS path: _frtc_neutralize()\nensure_ac_exclusion_profiles()\npatch_profile_file() + set_rtss_pacing()"]
    VRR --> EX2["FRTC path: rtss_pacer_engine.release_limit()\n_frtc_on(clamped_fps)"]

    EX1 --> DISP["PacerDispatcher -> _PacerCallbackBridge\n(QueuedConnection ke GUI Thread)"]
    EX2 --> DISP
```

Poin audit pada Frame Pacer:
- **Mutual Exclusivity**: Tidak pernah membiarkan RTSS dan AMD FRTC sama-sama mengunci FPS sekaligus (mencegah frame pacing double-jitter).
- **VRR & Cadence Clamp**: Target FPS dibatasi agar berada di bawah batas atas EDID/FreeSync atau mengikuti pembagi cadence monitor aktif pada mode Konsol/Emulator (mis. `160Hz -> 80 FPS`, `120Hz -> 60 FPS`).
- **Thread Boundary**: Worker RTSS/FRTC hanya mengembalikan hasil via `PacerDispatcher` -> `_PacerCallbackBridge` (`Qt.ConnectionType.QueuedConnection`).

---

## 4. Alur Streamer Dual-CCX (OBS / TikTok Live Studio / MuMu / Scrcpy)

Komponen utama: `ui/streamer_widget.pyc`, `core/tiktok_stream_optimizer.pyc`, `core/streamer_optimizer.pyc`, `core/streaming_zone_verifier.py`, `core/__init__.py` (Section 17).

1. User mengaktifkan Mode Streamer atau tombol Fix di tab `Streamer Suite (TikTok/OBS)`.
2. `affinity_policy.is_streaming_active()` bernilai `True`: game dikunci ke **CCX0** (mis. thread `0..7`), sedangkan OBS, TikTok Live Studio, webcam/virtual cam, dan helper emulator dipindah ke **CCX1** (`streaming_zone_verifier.enforce_streaming_zone_assignments`).
3. Audio windows & perangkat audio dialokasikan ke Audio Sanctuary Cores (`14–15`).
4. Wrapper Section 17 (`core/__init__.py`) pada `tiktok_stream_optimizer.pyc` mengeksekusi mutasi berikut setelah memeriksa `production_mutation_allowed()` dan pre-snapshot `registry_backup`:
   - `set_mpo_capture_fix()` (mengatur `OverlayTestMode` aman bagi capture window / FSR 4.1),
   - `set_antilag_capture_safe_mode()` (sinkron ke `amd_antilag2_pipeline`),
   - `set_mumu_mmcss_games_priority()` & `set_tiktok_gpu_high_performance_preference()`,
   - `pin_mumu_and_adb_threads()` (melewati seluruh PID ber-AC).
5. `StreamerWidget.refresh_status` dilindungi throttle `2.5s` serta filter PID anti-cheat agar polling UI tidak membebani event loop.

---

## 5. Alur Tweaks Sistem, Snapshot Registry, dan Symmetrical Rollback

Komponen utama: `core/__init__.py` (Sections 14 & 15), `core/registry_backup.py`, `core/tweak_verifier.pyc`.

```mermaid
flowchart TD
    T["Trigger Tweak OS / Driver AMD\n(Tweaks & Rollback / Diagnosis Wizard)"] --> MG{"production_mutation_allowed()"}
    MG -- "False" --> BLK["Tolak & return blocked status"]
    MG -- "True" --> SUB{"Subkey Display AMD?"}
    SUB -- "Driver Tweak & bukan subkey AMD" --> SKIP["Lewati adapter lain\n(_is_amd_display_subkey)"]
    SUB -- "Valid / OS Key" --> SNAP["registry_backup.snapshot_registry_value()\nSimpan nilai+tipe atau NOT_PRESENT"]
    SNAP --> APPLY["safe_registry_apply() / sc / powercfg"]
    APPLY --> VER["tweak_verifier / WAL journal update"]

    RB["Trigger Symmetrical Rollback"] --> RSNAP["safe_registry_restore()"]
    RSNAP --> TOX{"Cek _TOXIC_TARGET_VALUES\n(backup == nilai tweak?)"}
    TOX -- "Ya" --> DEL["Perlakukan sebagai NOT_PRESENT\nHapus value registry"]
    TOX -- "Tidak & asal ada" --> SET["Kembalikan value + REG type asli"]
    TOX -- "Asal NOT_PRESENT" --> DEL
    SET --> CLR["Hapus key backup hanya setelah sukses"]
    DEL --> CLR
```

---

## 6. Alur Diagnostik Sokara Doctor, Triage, dan Clean Shutdown

### 6.1 Sokara Doctor (`sokara_doctor.py` / Tab `Smart Diagnosis Wizard` & `Kernel Debug Inspector`)
- **Mode Read-Only (`--scan`, `--live`, `--triage`, `--json`, `--clipboard`, `--export`)**: Memeriksa integritas file (termasuk invariant `SOUND_FEEDBACK_EXPECTED_BYTES = 335` pada `core/sound_feedback.py`), status VC++ x86 (`mfc140.dll`, `vcruntime140.dll`), status admin, VRR/EDID, dual limiter drift, log crash di `%APPDATA%\FPSBooster\logs`, dan mengekspor bundel JSON + Markdown (`logs/diagnostic_bundle_*.json`, `logs/diagnostic_report_*.md`).
- **Mode Mutasi (`--repair`, `--heal`, `--rollback`)**: Memanggil `authorize_mutations(...)` sebelum menjalankan 12+ prosedur `repair_all()` atau `heal_all_drift()` atau `rollback_system_tweaks()`.

### 6.2 Clean Shutdown (`main.py` -> `_fast_teardown_once` & `ui/__init__.py`)
1. Terpicu sekali saja (`idempotent` lock) pada signal `aboutToQuit`, `commitDataRequest` (Windows shutdown/logoff), atau `atexit`.
2. Menghentikan worker GUI & daemon berurutan: `_PacerUIWorker.stop(0.4)`, `DoctorTaskWorker.stop()`, `DiagnosisFixWorker`/`DiagnosisRollbackWorker.stop()`, `streamer_page._timer.stop()`, `InGameDebugPill.stop()`, `stop_amd_registry_watchdog()`, `pacer_backend.shutdown()` (`PacerDispatcher` flush), `close_gpu_telemetry()`, `clear_icon_cache()`.
3. Melepas lock aktif (`unified_restore_system_state` jika sesi game masih terbuka) dan memanggil `session_journal.mark_clean_shutdown()`.

---

## 7. Alur Pengembangan, Pengujian, dan Deploy Biner (`RadeonBoost.exe`)

Setiap perubahan kode atau dokumentasi wajib mengikuti urutan kerja di `AGENTS.md`:

```mermaid
flowchart LR
    E["1. Edit Kode / Docs\n(Zero file deletion -> old usang/)"] --> Q["2. Quick Test Gate\npython tests/run_all_tests.py --quick --force"]
    Q --> DOC["3. Scan Integritas\npython sokara_doctor.py --scan"]
    DOC --> FULL["4. Full Regression Gate\npython tests/run_all_tests.py --force"]
    FULL --> ARC["5. Arsip Biner Lama\ndist/archive/ & old usang/"]
    ARC --> BLD["6. PyInstaller Build\npython -m PyInstaller RadeonBoost.spec --noconfirm"]
    BLD --> VER["7. Verifikasi Manifest, Zip Portabel & settings.json SHA-256"]
```

Perintah standar verifikasi yang dipakai auditor dan developer:
- Scan cepat tanpa mutasi host: `python sokara_doctor.py --scan`
- Tes cepat saat iterasi fitur (melewati `TEST_TIER = 'slow'`): `python tests/run_all_tests.py --quick --force`
- Tes penuh wajib sebelum build/rilis (`122` modul): `python tests/run_all_tests.py --force`
- Build executable (hanya bila kode aplikasi berubah): `python -m PyInstaller RadeonBoost.spec --noconfirm`
