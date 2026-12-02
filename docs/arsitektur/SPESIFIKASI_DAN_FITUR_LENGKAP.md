# Spesifikasi Sistem dan Daftar Fitur Lengkap — Sokara Boost Radeon

Status dokumen: Sinkron dengan kondisi kode dan deploy biner Round 38 (R38).
Target audiens: Auditor teknis, pengembang, dan maintainer `Boost Radeon`.

---

## 1. Identitas Produk dan Lingkungan Target

| Atribut | Nilai Terverifikasi |
|---|---|
| Nama Aplikasi | Sokara Boost Radeon |
| Entry Point Utama | `main.py` (GUI), `sokara_doctor.py` (CLI Diagnostik) |
| Binary Rilis | `dist/RadeonBoost.exe` (`42,728,874` bytes, SHA-256 R38: `7E306F2449C8C335D107242950973F865C6437655906CE208FA49B7489650E7A`) |
| Paket Portabel | `dist/Sokara_Boost_Radeon_Portable/` + `dist/Sokara_Boost_Radeon_Portable.zip` (`42,278,887` bytes) |
| Versi Manifest | `2.0.0.0` (`RadeonBoost.manifest`) |
| Hak Akses OS | UAC `requireAdministrator` (`uiAccess="false"`), `longPathAware=true` |
| OS Target | Windows 10 / Windows 11 64-bit |
| Runtime Dependencies | Python 3.11 + `PyQt6` + `psutil` (`requirements.txt`), Microsoft Visual C++ Redistributable x86 (`mfc140.dll`, `vcruntime140.dll` di `SysWOW64` untuk bundled RTSS v7.3x) |
| Target Hardware | CPU AMD Ryzen multi-core / Dual-CCX (optimasi utama pada topologi 8C/16T CCX0 `0-7` + CCX1 `8-15`), GPU AMD Radeon (Adrenalin / RDNA, SAM, FRTC, Anti-Lag 2, Async Compute, DPM) |
| Skala Codebase | `123` file aplikasi (`55` `.py` + `68` `.pyc`, zero duplikasi `.py`/`.pyc`), `122` modul unit test + `5` harness (`818` unit test pada full suite R38) |

---

## 2. Batasan Keamanan, Anti-Cheat, dan Invariant Keselamatan

Semua fitur optimasi harus tunduk pada lapisan guard berikut:

### 2.1 Fail-Closed Mutation Gate (`core/mutation_gate.py`, `core/_env.py`, `core/paths.py`)
- Seluruh fungsi pengubah registry, service Windows (`sc`), power plan (`powercfg`), atau file sistem produksi wajib memeriksa `production_mutation_allowed()`.
- Gerbang otomatis **menutup (fail-closed)** jika terdeteksi salah satu kondisi: `SOKARA_TEST=1`, `PYTEST_CURRENT_TEST`, runner unittest, `SOKARA_BUILD=1`, atau sesi CLI non-interaktif yang belum memanggil `authorize_mutations(reason)`.
- Eksekusi `main.py` mengaktifkan mode aplikasi produksi setelah melewati single-instance mutex `Sokara_RadeonBoost_GodTier_Mutex` (`sys._rb_mutex`, `sys._rb_app_process`).
- Test suite wajib terisolasi di `SOKARA_TEST_TEMP_ROOT` (tidak pernah menyentuh `%APPDATA%\FPSBooster` maupun registry host).

### 2.2 Kebijakan Zero-Touch Anti-Cheat (`core/ac_policy.py`)
- **Daftar Proteksi Statis & Sinyal Kernel**:
  - `73` executable game terproteksi (`allow_handle_ops` bernilai `False`).
  - `9` proses helper anti-cheat.
  - `6` service kernel anti-cheat yang dipantau aktif (`vgk`/`vgc`, `EasyAntiCheat`/`EasyAntiCheat_EOS`, `BEDaisy`, `ACE-GAME`/`ACE-BASE`/`SGuard64`, `mhyprot`, `npggsvc`).
  - Deteksi penanda direktori anti-cheat lokal pada folder executable (`check_directory_ac_markers`).
- **Pemisahan Level Operasi**:
  - `allow_handle_ops(game_exe, pid)`: Memblokir `OpenProcess(VM_READ)`, `memory_maps()`, `SetProcessAffinityMask`, `SetPriorityClass`, dan `EmptyWorkingSet` pada game ber-AC maupun PID dengan flag akses ditolak.
  - `allow_thread_level_ops(game_exe)`: Mengizinkan operasi level thread selektif hanya untuk `6` executable pada `THREAD_LEVEL_SAFE_ALLOWLIST`.
- **Cache Penolakan Permanen**: `_PERMANENT_DENIED_PIDS` (kapasitas maksimum `256` entri) mencatat PID sistem (`pid <= 4`) dan `AccessDenied` agar `ProBalanceWorker`, `deep_ram_optimizer.pyc`, `process_api_detector.pyc`, `affinity_arbiter.py`, `tiktok_stream_optimizer.pyc`, `realtime_game_sentinel.py`, dan `StreamerWidget` tidak mengulang pemanggilan `OpenProcess`.
- **Integrasi RTSS Exclusion**: `rtss_pacer_engine.ensure_ac_exclusion_profiles()` memasang aturan pengecualian hook RTSS pada executable ber-AC. Saat sinyal kernel AC aktif dan RTSS tidak dapat memberi pacing dengan aman, `pacer_backend.apply()` otomatis fallback ke AMD FRTC.

### 2.3 Backup Registry Fail-Closed dan Guard Backup Beracun (`core/registry_backup.py`)
- Sebelum mutasi registry, `snapshot_registry_value()` wajib menyimpan nilai asli beserta tipe REG (`REG_DWORD`, `REG_SZ`, dll.) atau penanda eksplisit `NOT_PRESENT` bila key awalnya tidak ada.
- `safe_registry_restore()` menghapus kembali key yang status awalnya `NOT_PRESENT` (zero leftover key) dan hanya membersihkan entri backup setelah restore terverifikasi.
- **Toxic Backup Shield (`_TOXIC_TARGET_VALUES`)**: Mencegah nilai tweak yang terlanjur tersimpan sebagai backup dianggap sebagai default asli OS (`DefaultTTL=64`, `EnableTCPA=1`, `EnableWsc=0`, `Tcp1323Opts=1`, `MaxUserPort=65534`, `TcpTimedWaitDelay=30`, `LargePageMinimum=0xFFFFFFFF`), dan memperlakukannya sebagai `NOT_PRESENT` saat restore.
- **Validasi Driver Subkey**: Modul driver AMD hanya menyentuh subkey adapter display terverifikasi (`_is_amd_display_subkey`).

### 2.4 Guard Memory W^X, Pensiun BCD, dan Proteksi PID Reuse
- **64-bit Win32 Pointer Shield (`core/__init__.py`)**: Menetapkan `argtypes` dan `restype` (`c_void_p`, `c_size_t`, `c_int64`) untuk `VirtualAlloc`, `VirtualFree`, `VirtualProtect`, `CreateWaitableTimerExW`, `SetWaitableTimer`, `QueryPerformanceCounter`, `QueryPerformanceFrequency` agar pointer tidak terpotong menjadi 32-bit (`0xC0000005`).
- **BCD Tweaks Retired**: Tweaks boot Windows (`bcdedit` `useplatformclock`, `disabledynamictick`, `tscsyncpolicy`) dipensiunkan (`backups/bcd_tweaks_archived`).
- **Validasi `create_time` (Anti PID-Reuse)**: `_restore_background_priorities` (`core/dynamic_scheduler.py`) dan `_HEAL_AUDIO_PIDS` (`core/realtime_game_sentinel.py`) serta `session_journal.py` memverifikasi `(pid, create_time)` sebelum mengubah atau memulihkan prioritas proses.

---

## 3. Spesifikasi Antarmuka Pengguna (PyQt6 GUI, Tray, Overlay, Hotkey)

### 3.1 Sembilan Halaman Utama `MainWindow` (`ui/main_window.pyc` + `ui/__init__.py`)

| No | Nama Halaman | Modul UI | Modul Core Utama | Fungsi Audit & Operasional |
|---|---|---|---|---|
| 1 | `Dashboard` | `main_window.pyc`, `gauges.pyc`, `boost_progress_dialog.pyc` | `optimizer.pyc`, `gpu_telemetry.py`, `realtime_game_sentinel.py` | Telemetri real-time CPU/GPU/VRAM/RAM, status Sentinel & Frame Pacer, kartu preset master, eksekusi Boost/Restore non-modal, panel log ringkas. |
| 2 | `Latency Oscilloscope` | `frametime_graph.py`, `telemetry_graph.pyc` | `frametime_source.py`, `present_telemetry_etw.pyc`, `latency_tester.pyc` | Plot osiloskop frametime real-time dengan guard anti `QPainter` 0x0 (`w<=2`, `h<=2`), statistik 1% Low, 0.1% Low, dan P99. |
| 3 | `Session Analytics` | `analytics_widget.pyc` | `session_analytics.pyc`, `session_watermark.pyc` | Ringkasan histori sesi gaming (durasi, rata-rata FPS, stabilitas frame time per sesi). |
| 4 | `Game Library & Config` | `profile_config_dialog.py` | `profiles.pyc`, `game_profiles_master.pyc`, `game_scanner.pyc`, `game_art_fetcher.py`, `game_ini_optimizer.pyc` | Daftar game terdeteksi + 17 profil default + profil kustom, editor target FPS, mode affinity CPU, preferensi engine pacer, preset INI. |
| 5 | `Streamer Suite (TikTok/OBS)` | `streamer_widget.pyc` | `streamer_optimizer.pyc`, `tiktok_stream_optimizer.pyc`, `streaming_zone_verifier.py` | Partisi Dual-CCX (game vs OBS/TikTok Live Studio/MuMu/Scrcpy/kamera), Audio Sanctuary Cores 14–15, MPO capture fix, MMCSS `Games`, GPU High-Performance preference, Anti-Lag capture-safe. |
| 6 | `Frame Pacer Pro` | `frame_pacer_widget.pyc`, `frame_pacer_mini_widget.pyc` | `pacer_backend.py`, `rtss_pacer_engine.py`, `frtc_engine.pyc`, `display_vrr.py`, `display_cadence_harmonizer.pyc`, `hardware_present_engine.py` | Kontrol Dual-Engine Frame Pacer (RTSS v7.3x vs AMD FRTC), sinkronisasi VRR/EDID ceiling, Display Cadence Harmonizer (mis. 160Hz -> 80 FPS, 120Hz -> 60 FPS), Console Mode (80/90 FPS), DirectFlip & MPO toggle, status OSD RTSS. |
| 7 | `Smart Diagnosis Wizard` | `diagnosis_wizard.py`, `sokara_doctor_widget.py` | `sokara_doctor.py`, `native_api.pyc`, `ac_policy.py` | Pemindaian interaktif status Admin (`IsUserAnAdmin`), runtime VC++ x86, VRR/EDID, konflik dual-limiter RTSS+FRTC, HPET, resolusi timer, bloat background, 1-click Fix & Global Rollback. |
| 8 | `Process Inspector` | `process_scanner.pyc`, `core_visualizer.py` | `advanced_kernel.pyc`, `process_api_detector.pyc`, `affinity_arbiter.py`, `probalance.pyc` | Daftar proses real-time + pemakaian RAM/CPU + API grafis terdeteksi (DX11/DX12/Vulkan, terfilter AC), visualisasi beban per-thread/per-CCX, aksi boost/restrain aman. |
| 9 | `Tweaks & Rollback` | `main_window.pyc` + wrapper `ui/__init__.py` | `core/__init__.py` Section 14 & 15, `registry_backup.py`, `tweak_verifier.pyc` | Toggle tweak OS Windows & AMD Adrenalin per-item beserta pembacaan status riil registry/service, Master Apply & Symmetrical Master Rollback. |

### 3.2 Dialog Modal, Overlay, System Tray, dan Global Hotkeys
- **Modal Sidebar**:
  - `Manual Books & Panduan` (`ui/guidebook_dialog.pyc` membaca `GUIDEBOOK.md`).
  - `Kernel Debug Inspector` (`ui/debug_inspector_dialog.pyc`) memuat tab tambahan `Sokara Doctor & Triage` (`ui/sokara_doctor_widget.py` disuntikkan oleh `ui/__init__.py` Section 2).
- **Overlay Mengambang**:
  - `MiniHudOverlay` (`ui/mini_overlay.pyc`): Jendela always-on-top ringan untuk FPS, GPU temp, RAM, dan sparkline frametime.
  - `InGameDebugPill` (`ui/in_game_debug_pill.py`): Pill debug live yang membaca engine pacer aktif, status timer IRQ, jumlah drift/protected PID via `ac_policy.is_pid_access_denied`, dan event anomali terbaru.
- **System Tray (`ui/__init__.py` Section 3)**: Menu konteks tray `Diagnostics & Debug` (buka Inspector, Doctor, Export Bundle, Triage) serta kontrol window show/hide/quit.
- **Global Hotkeys (`core/global_hotkeys.py` + `MainWindow`)**:
  - `Ctrl+Shift+F9`: Jalankan Benchmark.
  - `Ctrl+Shift+F10`: Jalankan RAM Purge (tunduk pada `memory_policy.may_purge`).
  - `Ctrl+Shift+F11`: Toggle `MiniHudOverlay`.
  - `Ctrl+Shift+F12`: Jalankan Super Boost.
  - `Ctrl+Shift+O` dan `Ctrl+Alt+F11`: Toggle `InGameDebugPill`.
  - `F11` (lokal `MainWindow`): Toggle Mini HUD / Compact mode.
- **Kebijakan Teks UI (`ui/__init__.py`, `tests/test_no_emoji_ui.py`)**: Seluruh label tombol, banner, dan log UI bebas emoji dan simbol petir (`\u26a1`).

---

## 4. Spesifikasi Teknis Subsistem Optimasi dan Profil Game

### 4.1 17 Profil Bawaan (`core.profiles.DEFAULT_PROFILES`)

| # | Nama Profil | Executable Target | Mode CPU Affinity Bawaan | Target FPS Bawaan |
|---|---|---|---|---|
| 1 | Generic / Global Boost | Global fallback | Sesuai deteksi / global | Dinamis / global |
| 2 | Delta Force: Hawk Ops | `DeltaForce-Win64-Shipping.exe` | `ALL_THREADS` | `160` |
| 3 | Roblox | `RobloxPlayerBeta.exe` | `CCX0_ALL` | Profil / VRR |
| 4 | Valorant | `valorant.exe` | `CCX0_ALL` | Profil / VRR |
| 5 | Counter-Strike 2 | `cs2.exe` | `CCX0_ALL` | Profil / VRR |
| 6 | Apex Legends | `r5apex.exe` | `CCX0_ALL` | Profil / VRR |
| 7 | PUBG | `TslGame.exe` | `CCX0_ALL` | Profil / VRR |
| 8 | Call of Duty: Warzone | `cod.exe` | `ALL_THREADS` | Profil / VRR |
| 9 | Battlefield 6 / 2042 | `bf6.exe` | `ALL_THREADS` | Profil / VRR |
| 10 | Crimson Desert | `crimsondesert.exe` | `ALL_THREADS` | Profil / VRR |
| 11 | Dota 2 | `dota2.exe` | `CCX0_ALL` | Profil / VRR |
| 12 | GTA V / FiveM | `gta5.exe` | `ALL_PHYSICAL` | Profil / VRR |
| 13 | MSI App Player | `HD-Player.exe` | `CCX0_ALL` | `60` |
| 14 | MuMu Player 12 | `MuMuNxDevice.exe` | `CCX0_ALL` | Profil / 60 |
| 15 | Scrcpy Mobile Mirroring | `scrcpy.exe` | `ALL_PHYSICAL` | Dinamis |
| 16 | Console Mode (80 FPS Paced) | Preset profil pacer | `CCX0_ALL` | `80` |
| 17 | Console Mode (90 FPS Paced) | Preset profil pacer | `CCX0_ALL` | `90` |

### 4.2 Dual-CCX Affinity Policy & Priority Arbiter (`core/affinity_policy.py`, `core/affinity_arbiter.py`)
- **Topologi Otomatis (`get_topology_info`)**: Membaca jumlah core fisik dan logical thread per sistem (ter-cache untuk fast-path UI dan worker).
- **Aturan Alokasi Game (`decide_game_cpus`)**:
  - Jika streaming tidak aktif dan game bertipe AAA/UE5/heavy multi-thread (`ALL_THREADS`): mengalokasikan hingga 14 thread (menghindari mengganggu Core audio 14–15 saat Audio Sanctuary aktif).
  - Saat mode Streaming aktif atau game kompetitif/emulator (`CCX0_ALL`): Game dikunci ke CCX0 (thread 0–7 pada 16T) agar cache L3 CCX0 tidak tercemar thread encoder.
  - Mode `ALL_PHYSICAL`: Menggunakan core fisik tanpa thread SMT sekunder untuk mencegah kontensi pipeline.
- **Alokasi Streamer (`decide_streaming_cpus`) & Zone Verifier (`streaming_zone_verifier.py`)**: OBS, TikTok Live Studio, camera pipeline, dan emulator helper diarahkan ke CCX1 (di luar CCX0), dengan verifier periodik setiap `15.0s`.
- **Audio Sanctuary (`audio_latency.py`)**: WASAPI low-latency tuning + penguncian proses audio Windows (`audiodg.exe`) ke Core 14–15 dengan watchdog tiap `10.0s` (tidak pernah menyentuh `pid <= 4` atau AC PID).
- **Arbiter Hak Prioritas (`PRIORITY_MAP` 11 requester, skor `35..100`)**: Menjamin penulisan affinity oleh subsistem minor tidak menimpa lock yang lebih tinggi (`user`, `sentinel`, `pacer`), dilengkapi `start_drift_monitor(interval_s=15.0)` yang memeriksa penyimpangan affinity sambil melewati PID ber-AC.

### 4.3 Dual-Engine Frame Pacer, VRR, Cadence Harmonizer & DirectFlip
- **Mutual Exclusivity (`core/pacer_backend.py`)**: Hanya satu limiter aktif pada satu waktu.
  - Memilih **RTSS (`rtss_pacer_engine.py`)**: Memeriksa `rtss_preflight()` (keberadaan `bin/rtss`, `mfc140.dll`, `vcruntime140.dll`), menyalin runtime ke `%LOCALAPPDATA%\FPSBooster\rtss\v73x`, mengisolasi profil game/AC exclusion, menetralkan AMD FRTC via `_frtc_neutralize()` / `_frtc_off()`, lalu menerapkan limiter RTSS.
  - Memilih **AMD FRTC (`frtc_engine.pyc`)**: Menutup/melepas limiter RTSS terlebih dahulu lalu mengaktifkan driver-level FRTC (`_frtc_on(fps)`).
  - Panggilan ke backend pacer ditandai `__pacer_caller__` & `__pacer_kind__` (`user`, `sentinel`, `pacer`) serta didispatch asinkron melalui `PacerDispatcher` (`core/pacer_dispatch.py`) -> GUI `_PacerCallbackBridge` (`QueuedConnection`).
- **VRR Clamp & EDID (`core/display_vrr.py`, `pacer_backend._vrr_clamp`)**: Membaca EDID monitor aktif (cached `30s`) untuk mendeteksi kapabilitas Adaptive-Sync/FreeSync dan batas rentang Hz; membatasi target FPS agar berada di bawah batas atas VRR sehingga mencegah lonjakan input lag VSync.
- **Display Cadence Harmonizer (`display_cadence_harmonizer.pyc`)**: Menyelaraskan target pacing konsol/emulator terhadap pembagi integer atau cadence aman refresh rate monitor aktif (contoh: `160Hz -> 80 FPS`, `120Hz -> 60 FPS`).
- **DirectFlip, MPO & Console Present (`hardware_present_engine.py`, `direct_flip_opt.pyc`, `dxgi_hardware_sync.py`)**: Menyiapkan preferensi per-executable (`_hash_exe_path`, Registry DXGI DirectFlip/allow tearing) dengan jejak rollback di `session_journal` (`record_directflip_touched_exe`) serta perlindungan khusus `OverlayTestMode` agar aman pada mode Capture/OBS/Adrenalin FSR 4.1.

### 4.4 Memory, Paging, ProBalance & IO Engine
- **Memory Policy (`core/memory_policy.py`)**: Cache daftar proses berjalan (`2s` TTL) dengan pengecekan cepat `pid_exists()` untuk AC PID tanpa membuka handle penuh; `may_purge(reason)` melarang trim/purge saat game aktif berjalan kecuali kondisi darurat di bawah floor `512MB` RAM tersedia (terkunci `_LAST_EMERGENCY_PURGE_TS` agar tidak terjadi purge storm).
- **Auto ISLC, Deep RAM & Self Trimmer (`auto_islc.pyc`, `deep_ram_optimizer.pyc`, `self_trimmer.pyc`, `fast_zero_paging.py`)**: Membersihkan standby list berlebih, mengecek `memory_compression.pyc`, dan melakukan pemadatan memori latar belakang yang melewatkan semua PID anti-cheat (`allow_handle_ops`).
- **ProBalance & Dynamic Scheduler (`probalance.pyc`, `dynamic_scheduler.py`, `io_priority_engine.py`)**: Menurunkan prioritas CPU proses latar belakang yang mengganggu (dengan pre-filter AC, `pid <= 4`, dan `is_pid_access_denied`), menaikkan I/O & Memory Priority pada game aktif, dan memulihkan prioritas awal menggunakan validasi `(pid, create_time)`.

### 4.5 GPU Clock Governor, Adrenalin Tweaks, Network, Timer & Services
- **GPU Clock Governor (`gpu_clock_governor.py`, `gpu_clock_lock.py`, `thermal_shield.py`)**: Penguncian clock floor GPU (`lock_gpu_clock_floor` / `release_gpu_clock_floor`) dengan watchdog DPM setiap `15.0s`, menghormati custom overclock/tuning Adrenalin (`detect_amd_custom_tuning_active()`), membaca sensor suhu/VRAM native DXGI+PDH (`gpu_telemetry.py`), dan mengevaluasi status termal (`thermal_shield.py`).
- **Adrenalin Driver Pipeline (`amd_sam_optimizer.py`, `amd_antilag2_pipeline.pyc`, `async_compute_queue.pyc`, `tessellation_optimizer.pyc`)**: Tuning Large Bar/SAM, sinkronisasi Anti-Lag 2 mode aman untuk capture/TikTok (`set_antilag_capture_safe_mode`), Async Compute dengan proteksi fan Zero RPM (`CACAT-TR-10`), serta override tessellation aman. Semua write driver wajib pre-snapshot dan melewati filter `_is_amd_display_subkey`.
- **Network, MSI-X, Timer & Services (`network_traffic.py`, `qos_network_engine.pyc`, `msi_injector.py`, `timer_irq_lock.py`, `cstate_inhibitor.py`, `anti_stutter.py`, `windows_service_suspender.py`, `telemetry_stripper.pyc`, `game_mode_shield.pyc`)**: QoS & TCP tuning dengan backup fail-closed, MSI-X interrupt mode + prioritas USB controller, penguncian timer presisi tinggi Windows, pengaturan C-State non-destruktif berbasis snapshot power scheme aktif, suspensi sementara service background non-esensial selama sesi game (tercatat di WAL), dan GPU TDR stability shield.

---

## 5. Ketahanan Crash, WAL Recovery, Blackbox & Sokara Doctor

### 5.1 Write-Ahead Log (`core/session_journal.py`)
- Lokasi file runtime: `%APPDATA%\FPSBooster\session_journal.json` (saat testing diarahkan ke `SOKARA_TEST_TEMP_ROOT`).
- Penulisan atomik (`_atomic_write_json` via temp file + replace) disertai CRC32 (`_compute_crc32`) dan `boot_id` OS.
- Mencatat intent dan status aktif untuk: suspended services, GPU clock lock, proses yang diturunkan prioritasnya `(pid, create_time, orig_prio)`, timer lock, RTSS active limit, powercfg intent/scheme, dan executable yang dimodifikasi DirectFlip.
- Saat aplikasi dimulai ulang (`main.py -> _async_startup_recovery -> reconcile_startup_recovery`), apabila sesi sebelumnya kotor (crash / power loss), seluruh perubahan sistem dipulihkan otomatis dengan verifikasi PID/boot yang aman.

### 5.2 Flight Recorder & Crash Blackbox (`core/flight_recorder.py`, `main.py`)
- **Flight Recorder**: Ring buffer in-memory maksimum `1000` event dengan timestamp resolusi tinggi, coalescing anomali berulang dalam jendela `60s`, dan `trigger_anomaly_dump()` asinkron (serialisasi atomik `default=str`, retensi maksimal `20` dump dengan pemindahan dump lama ke subdirektori `archive/`).
- **Crash Blackbox & Fault Logger (`main.py`)**: `dump_blackbox_crash()` (rate limit `60s`, maksimal `10` dump aktif di `logs/`, overflow dipindahkan ke `logs/arsip_crash`) ditambah `fault.log` (`faulthandler` C-level traceback + Qt message handler, rotasi ukuran `2MB`).

### 5.3 Sokara Doctor CLI & Self-Heal (`sokara_doctor.py`, `core/sokara_doctor.py`)
- **Flag CLI**: `--scan`, `--live`, `--triage`, `--repair`, `--heal`, `--rollback`, `--clipboard`, `--ai-prompt`, `--export [dir]`, `--json`, `--all`.
- **Launcher Batch**: `Run_Boost_Radeon.bat`, `run_diagnostic_doctor.bat`, `run_health_check.bat`.
- **12+ Prosedur Self-Repair (`repair_all` & spesifik)**:
  1. `repair_sound_feedback` (menjaga invariant `SOUND_FEEDBACK_EXPECTED_BYTES = 335` bytes pada `core/sound_feedback.py`),
  2. `repair_corrupted_profiles`,
  3. `repair_corrupted_settings`,
  4. `repair_purge_corrupted_sessions`,
  5. `repair_stale_arbiter_locks`,
  6. `repair_audio_sanctuary`,
  7. `repair_timer_resolution`,
  8. `repair_theme_aliases`,
  9. `repair_frtc_registry_drift`,
  10. `repair_dual_limiter`,
  11. `repair_rtss_vk_layers` (backup key Vulkan dengan format hash `backup_doctor_vk_layer_<hash12>`),
  12. `stop_rtss_for_ac`.

---

## 6. Inventaris Modul Aplikasi (`123` File Aktif)

Total modul aktif saat ini berjumlah **123 file** (`55` `.py` source + `68` `.pyc` bytecode terkompilasi, **0 file duplikat `.py`/`.pyc`**). Seluruh fungsi `.pyc` yang berhubungan dengan lifecycle UI, hardware tuning, telemetry, anti-cheat, dan rollback dibungkus secara non-destruktif oleh shim di `core/__init__.py` (`5,713` baris) dan `ui/__init__.py` (`2,792` baris).

### 6.1 Entry Point Root (`2` File `.py`)
- `main.py` (`579` baris) — Elevation, CWD lock, single-instance mutex, crash blackbox, async WAL recovery, Qt boot, fast teardown.
- `sokara_doctor.py` (`27` baris) — CLI wrapper menuju `core.sokara_doctor.main()`.

### 6.2 `core/` — Sumber Terbuka `.py` (`44` File)
`__init__.py`, `_env.py`, `ac_policy.py`, `affinity_arbiter.py`, `affinity_policy.py`, `amd_sam_optimizer.py`, `anti_stutter.py`, `audio_latency.py`, `cstate_inhibitor.py`, `defender_control.py`, `display_vrr.py`, `dxgi_hardware_sync.py`, `dynamic_scheduler.py`, `fast_zero_paging.py`, `flight_recorder.py`, `frametime_smoother.py`, `frametime_source.py`, `game_art_fetcher.py`, `global_hotkeys.py`, `gpu_clock_governor.py`, `gpu_clock_lock.py`, `gpu_telemetry.py`, `hardware_present_engine.py`, `io_priority_engine.py`, `memory_policy.py`, `msi_injector.py`, `mutation_gate.py`, `network_traffic.py`, `pacer_backend.py`, `pacer_dispatch.py`, `paths.py`, `realtime_game_sentinel.py`, `registry_backup.py`, `rtss_pacer_engine.py`, `safe_exec.py`, `session_journal.py`, `shader_primer.py`, `sokara_doctor.py`, `sound_feedback.py` (`335`B invariant), `streaming_zone_verifier.py`, `thermal_shield.py`, `timer_irq_lock.py`, `unreal_pipeline.py`, `windows_service_suspender.py`.

### 6.3 `core/` — Bytecode `.pyc` (`55` File)
`advanced_kernel.pyc`, `amd_antilag2_pipeline.pyc`, `async_compute_queue.pyc`, `auto_islc.pyc`, `autostart.pyc`, `daemon.pyc`, `debug_inspector.pyc`, `deep_ram_optimizer.pyc`, `direct_flip_opt.pyc`, `display_cadence_harmonizer.pyc`, `dns_benchmark.pyc`, `dpc_driver_sniffer.pyc`, `dpc_optimizer.pyc`, `esports_tuning.pyc`, `explorer_sniper.pyc`, `fps_meter.pyc`, `frame_pacer.pyc`, `frtc_engine.pyc`, `frtc_verifier.pyc`, `game_ini_optimizer.pyc`, `game_mode_shield.pyc`, `game_profiles_db.pyc`, `game_profiles_master.pyc`, `game_scanner.pyc`, `input_latency.pyc`, `inspectre_stripper.pyc`, `latency_tester.pyc`, `memory_booster.pyc`, `memory_compression.pyc`, `mumu_scrcpy_optimizer.pyc`, `native_api.pyc`, `optimizer.pyc`, `poka_yoke_guardian.pyc`, `power_modes.pyc`, `precision_pacer_engine.pyc`, `present_telemetry_etw.pyc`, `probalance.pyc`, `process_api_detector.pyc`, `profile_porter.pyc`, `profiles.pyc`, `qos_network_engine.pyc`, `self_trimmer.pyc`, `session_analytics.pyc`, `session_watermark.pyc`, `settings_store.pyc`, `shader_inspector.pyc`, `startup_validator.pyc`, `streamer_optimizer.pyc`, `system_restore_guard.pyc`, `telemetry_stripper.pyc`, `telemetry_worker.pyc`, `tessellation_optimizer.pyc`, `tiktok_stream_optimizer.pyc`, `tweak_verifier.pyc`, `wddm_kernel_sync.pyc`.

### 6.4 `ui/` — Sumber Terbuka `.py` (`9` File) & Bytecode `.pyc` (`13` File)
- **`.py` (`9`)**: `__init__.py`, `core_visualizer.py`, `diagnosis_wizard.py`, `frametime_graph.py`, `in_game_debug_pill.py`, `lucide_icons.py`, `profile_config_dialog.py`, `sokara_doctor_widget.py`, `toast.py`.
- **`.pyc` (`13`)**: `analytics_widget.pyc`, `boost_progress_dialog.pyc`, `debug_inspector_dialog.pyc`, `frame_pacer_mini_widget.pyc`, `frame_pacer_widget.pyc`, `gauges.pyc`, `guidebook_dialog.pyc`, `main_window.pyc`, `mini_overlay.pyc`, `process_scanner.pyc`, `streamer_widget.pyc`, `telemetry_graph.pyc`, `theme.pyc`.
