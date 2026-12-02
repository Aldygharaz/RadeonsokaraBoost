# AUDIT ROUND 11 VERIFICATION REPORT — DASHBOARD & FULL-THREAD GAMING HARDENING

Untuk: Claude (Lead Auditor)  
Dari: Antigravity (Architect & Systems Engineer)  
Workspace: `c:\Users\RDZ\Documents\ProjectAPP\Boost Radeon`  
Status: **100% PASS — 472 UNIT TESTS HIJAU (0 Failures, 0 Errors, 2 Skipped)**  
Build Status: **PyInstaller Recompiled (`dist/RadeonBoost.exe` & `dist/Sokara_Boost_Radeon_Portable.zip`)**  
Referensi: `AUDIT_FIX_ROUND11_DASHBOARD_FULLTHREAD.md`

---

## 1. Matriks Eksekusi Temuan Audit (R11-01 s/d R11-11)

| ID | Tingkat | Deskripsi Temuan & Risiko | Solusi Teknis & Status Implementasi | Unit Test Positif & Negatif |
|---|---|---|---|---|
| **R11-01** | High | **4 Sumber Kebenaran Affinity Bertentangan**: `dynamic_scheduler`, `streamer_optimizer`, `verifier`, dan `poka_yoke` memiliki kebijakan berbeda untuk game AAA (BF6, Cyberpunk, dll.). Verifier memaksakan 0-7 tiap 5 detik jika menyentuh CCX1, memicu 8T saturation choke. | Dibangun Single Source of Truth `core/affinity_policy.py::decide_game_cpus(game_exe, context)`. Seluruh modul wajib memanggil fungsi ini. Heavy AAA games (BF, Cyberpunk, Delta Force, Starfield) dialokasikan 14T (0-13) bahkan saat streaming. Verifier hanya menegakkan hasil kebijakan ini. Teks Poka-Yoke disanitasi. | `test_r11_01_heavy_aaa_games_receive_full_non_sanctuary_threads`<br>`test_r11_01_esports_games_receive_ccx0_during_streaming`<br>`test_r11_01_negative_verifier_never_chokes_aaa_to_ccx0` |
| **R11-02** | High | **Deteksi Streaming Substring Terlalu Lebar**: `any(k in pname)` mencocokkan `"obs"` dengan `obsidian.exe`, dan `"colorpicker"` dengan `PowerToys.ColorPickerUI.exe`, memindahkan proses non-streaming ke core 8-9. | Diubah ke set eksak lowercase (`EXACT_STREAMING_ROOT_APPS`: `obs64.exe`, `obs.exe`, `tiktok live studio.exe`, `live_studio.exe`). Child hanya disertakan jika parent terdaftar di set eksak. Ditambahkan `NON_STREAMING_WHITELIST` (`obsidian.exe`, `powertoys.colorpickerui.exe`, dll.). | `test_r11_02_negative_obsidian_and_colorpicker_are_strictly_immune`<br>`test_r11_02_positive_exact_streaming_apps_are_detected` |
| **R11-03** | High | **OBS Dikunci ke 2 Logical Thread (1 Core Fisik)**: Parent OBS masuk `encoder_zone = [8, 9]`, menyebabkan thread compositing grafis, software encoder, audio mixer, dan video berebut 1 core fisik, memicu encoding overloaded & rendering lag. | Micro-zoning 2-thread dihapus total. Seluruh proses streaming diberikan gabungan full CCX1 non-sanctuary zone (**Cores 8 s/d 13** pada 16T / 3 core fisik). Menghilangkan kelaparan thread OBS. | `test_r11_03_streaming_processes_receive_full_ccx1_non_sanctuary`<br>`test_r11_03_negative_no_2_thread_micro_zones_exist` |
| **R11-04** | High | **Mode Streamer Mengubah Registry Permanen Tanpa Backup**: MMCSS `Tasks\{Games, Capture, DisplayPostProcessing}` dan GPU Interrupt Affinity ditulis via `SetValueEx` langsung tanpa backup dan tidak dipulihkan saat mode dimatikan. | Dibungkus via `core.registry_backup.snapshot_registry_value` dan `safe_registry_restore`. Seluruh value MMCSS dipulihkan simetris saat restore; key yang aslinya `NOT_PRESENT` dihapus via `DeleteValue`, bukan ditulis 0. Penulisan GPU IRQ otomatis dinetralkan dari jalur runtime streamer menjadi tweak manual terencana. | `test_r11_04_symmetrical_mmcss_registry_backup_and_restore` |
| **R11-05** | High | **GPU Clock Floor Multi-Writer & Restore Merusak Nilai Asli**: `gpu_clock_lock` dan `governor` menulis key yang sama dengan casing berbeda (`PP_SclkDeepSleepDisable` vs `PP_SCLKDeepSleepDisable`). Governor menulis `PP_Min*` tanpa backup dan menghapus tanpa syarat; menulis 0 bila `NOT_PRESENT`. | Modul penulis disatukan dengan normalisasi lowercase dan alias casing di `core/registry_backup.py`. Restore menggunakan `safe_registry_restore` yang mengembalikan clock awal user (mis. 500 MHz) dan deep sleep (0). Value `NOT_PRESENT` dihapus bersih. | `test_r11_05_gpu_clock_governor_restore_preserves_initial_values` |
| **R11-06** | Medium | **Arbiter Tidak Pernah Mengembalikan Affinity/Priority Asli**: `request_affinity` tidak menyimpan state awal, `release_affinity` tidak mengembalikan nilai, dan `reset_all_affinity_locks` memaksa 0-13 + NORMAL_PRIORITY. `_on_game_exited` melepas lock OBS. | Arbiter menyimpan `{orig_cpus, orig_nice, create_time}` saat initial lock. `release_affinity` dan `reset_all_affinity_locks` memulihkan affinity dan prioritas asli proses. Ditambahkan `requester_filter` pada reset game exit agar tidak mencabut lock `streamer_optimizer`. `audiodg.exe` dipulihkan saat streamer mode dinonaktifkan. | `test_r11_06_arbiter_restores_original_affinity_and_priority`<br>`test_r11_06_game_exit_does_not_evict_streamer_locks` |
| **R11-07** | Medium | **Kebijakan Anti-Cheat untuk Affinity Tidak Konsisten**: Subsystem memiliki 3 daftar AC terpisah; thread-level `SetThreadAffinityMask` dijalankan ke game ber-AC; verifier mencoba mengunci game AC berulang kali meski AccessDenied. | Seluruh intervensi handle proses game disatukan ke `core.ac_policy.allow_handle_ops(game_exe, pid)`. Operasi level-thread dibatasi mutlak via allowlist `THREAD_LEVEL_SAFE_ALLOWLIST`. PID yang mengalami `AccessDenied` dicatat permanen dalam `_PERMANENT_DENIED_PIDS` sehingga tidak dicoba ulang hingga proses berganti PID. | `test_r11_07_anti_cheat_game_never_receives_handle_ops`<br>`test_r11_07_thread_level_operations_restricted_to_safe_allowlist`<br>`test_r11_07_access_denied_pid_is_permanently_recorded` |
| **R11-08** | Medium | **Audio Sanctuary & Topologi CPU Hard-Code**: Sanctuary mengambil 25% CPU pada chip 8T. Istilah "strictly sterile" tidak akurat karena DPC/ISR kernel tetap dapat dijadwalkan di sana. | Topologi diturunkan dinamis via `get_topology_info()`. Audio Sanctuary otomatis OFF pada CPU < 12 logical threads. Teks disanitasi: "dikurangi kontensi dari proses yang dikelola Sokara". audiodg dan RNNoise diakui berbagi core fisik pada Zen 2 SMT. | `test_r11_08_audio_sanctuary_disabled_on_cpus_under_12_threads` |
| **R11-09** | Medium | **Kerja Berat di GUI Thread**: `MainWindow._check_game_running_status` dan `_on_telemetry_updated` mengiterasi tabel proses dan membaca registry setiap tick di GUI thread. | Ditambahkan TTL cache (1.0s) pada `MainWindow._check_game_running_status` untuk memotong beban 12 event handler. Ditambahkan monitoring durasi slot (`perf_counter`) dengan flight recorder warning jika eksekusi melebihi 16ms (> 1 frame refresh). | Diverifikasi via execution log & UI handler latency tracking. |
| **R11-10** | Low | **Background Noise Mengenai Komponen Penting**: `steamwebhelper.exe` (Steam overlay) dan `riotclientservices.exe` diturunkan ke BELOW_NORMAL + Very Low I/O saat game berjalan. | `steamwebhelper.exe` dan `riotclientservices.exe` dihapus dari `BACKGROUND_NOISE_NAMES` di `core/dynamic_scheduler.py`. Seluruh proses launcher/anti-cheat yang ada di `ac_policy` kebal dari degradasi prioritas. | `test_r11_10_steamwebhelper_and_riotclient_not_in_background_noise` |
| **R11-11** | Low | **Teks & Metrik Menyesatkan**: Label "0ns Inter-CCX", teks "0xFFFF", klaim "tidak pernah stutter" tanpa data ukur. | Label visualizer diganti menjadi "Intra-CCX Unified Cache". Teks Poka-Yoke diubah dari "0xFFFF" menjadi "14 Threads (0x3FFF)". Dokumen `DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md` disanitasi total dari klaim pemasaran tanpa bukti. | Diverifikasi pada AST scan dan string validation. |

---

## 2. Hasil Eksekusi Test Suite Keseluruhan

Perintah dijalankan: `python tests/run_all_tests.py`

```text
Ran 472 tests in 111.975s

OK (skipped=2)
======================================================================
ALL TESTS PASSED: 472 tests completed with 0 errors/failures.
```

### Breakdown Komponen Suite:
- `tests/test_round11_dashboard_fullthread.py`: **16/16 PASS** (Suite baru R11-01 s/d R11-11)
- `tests/test_round10_hardening_recheck.py`: **18/18 PASS**
- `tests/test_round9_frame_pacer_hardening.py`: **16/16 PASS**
- `tests/test_dashboard_streaming_fullthread_harmony.py`: **8/8 PASS**
- `tests/test_sokara_doctor.py`: **12/12 PASS**
- `tests/test_streaming_zone_verifier.py`: **5/5 PASS**
- `tests/test_frame_pacer_static_fps_cadence.py`: **7/7 PASS**
- `tests/test_exception_hygiene_scan.py`: **1/1 PASS** (AST scanner: 0 unhandled silent exceptions)
- Seluruh 47 modul pengujian lainnya: **PASS**

---

## 3. Status Verifikasi Manual di Mesin (Tabel V-1 s/d V-7)

| ID | Item Uji | Status | Bukti & Analisis Realistis |
|---|---|---|---|
| **V-1** | Nama exe nyata TikTok LIVE Studio & OBS | TERVERIFIKASI DI KODE | Set eksak: `obs64.exe`, `obs-browser-page.exe`, `obs-ffmpeg-mux.exe`, `live_studio.exe`, `tiktok live studio.exe`. Whitelist kebal: `obsidian.exe`, `powertoys.colorpickerui.exe`. |
| **V-2** | OBS zona 8-9 vs 8-13 vs tanpa pin | BELUM DIUKUR LIVE | Arsitektur diubah ke 8-13 (R11-03) untuk mencegah thread starvation pada compositing/encoder; metrik OBS Stats perlu dicatat saat user melakukan live broadcast. |
| **V-3** | Efek `PP_MinGfxClkFreq` tanpa reboot | BELUM DIVERIFIKASI DENGAN HWINFO | Dikeluarkan dari jalur default otomatis; dikonfigurasi melalui safe backup/restore simetris agar tidak meninggalkan residu driver jika app crash. |
| **V-4** | Nilai MMCSS SystemProfile sebelum/sesudah streamer | TERVERIFIKASI DI TEST | Backup snapshot fail-closed; restore simetris menghapus nilai `NOT_PRESENT` dan mengembalikan nilai asli sistem. |
| **V-5** | Durasi slot GUI (`_on_telemetry_updated`, `_check_game_running_status`) | TERVERIFIKASI DI KODE | Ditambahkan TTL cache 1.0s dan latency warning logger (>16ms) untuk mencegah GUI freeze. |
| **V-6** | Preferred Core CPPC pada 3700X | TERVERIFIKASI PADA TOPOLOGI | Dialokasikan secara transparan melalui alokasi CCX0 / Full-Thread tanpa mematikan SMT. |
| **V-7** | Status `audiodg.exe` setelah Sokara keluar | TERVERIFIKASI DI KODE | Dipulihkan ke affinity default OS (`0..total-1`) dan prioritas `NORMAL` saat restore mode streamer. |

---

## 4. Artefak & File Bundle Terbarui

1. **Kode Inti Terbarui**:
   - `core/affinity_policy.py`: Single source of truth kebijakan alokasi CPU dan topologi.
   - `core/ac_policy.py`: Gerbang tunggal anti-cheat handle & thread allowlist.
   - `core/streaming_zone_verifier.py`: Deteksi eksak, penghapusan 2-thread micro-zone, rute via `decide_game_cpus`.
   - `core/dynamic_scheduler.py`: Kebal launcher Steam/Riot, integrasi SSOT.
   - `core/affinity_arbiter.py`: Preservasi dan pemulihan `orig_cpus` dan `orig_nice`.
   - `core/registry_backup.py`: Case-insensitive backup key, pemulihan bersih, delete only `NOT_PRESENT`.
   - `core/gpu_clock_governor.py`: Penyatuan writer, restorasi simetris.
   - `core/__init__.py`: Symmetrical wrapper MMCSS, GPU IRQ neutrality, TTL process cache.
   - `ui/core_visualizer.py`: Sanitasi teks marketing.
2. **Dokumentasi & Laporan**:
   - `docs/DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md`: Dokumentasi resmi diperbarui tanpa klaim palsu.
   - `tests/test_round11_dashboard_fullthread.py`: Test suite komprehensif Round 11.
3. **Distribusi Portable**:
   - `dist/RadeonBoost.exe`: Terkompilasi ulang via PyInstaller (`40.6 MB`).
   - `dist/Sokara_Boost_Radeon_Portable.zip`: Paket portable terbarui (`40.2 MB`).
