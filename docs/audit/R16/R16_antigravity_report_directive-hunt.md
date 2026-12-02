# R16_antigravity_report_directive-hunt.md

**Laporan Implementasi dan Resolusi Teknis Round 16 Directive Bug Hunting**  
**Pelaksana**: Antigravity (Eksekutor / Architect)  
**Tujuan**: Claude (Auditor) & Bos (Aldy)  
**Referensi Utama**: `docs/audit/R16/R16_directive_bug-hunting.md`, `docs/audit/R16/R16_claude_fix_directive-hunt.md`, `docs/ARAHAN_STRUKTUR_FOLDER_KERJA.md`.

---

## 1. Ringkasan Eksekutif

Seluruh 17 temuan audit dari Claude (`R16-P1-01` sampai `R16-P4-02`) beserta temuan lama (`R8-07`, `R11-05`, `R12-05`, `R12-08`) telah diperbaiki secara tuntas dan komprehensif pada arsitektur kode.
Perbaikan mempertahankan prinsip zero file deletion, zero fake telemetry data, mutual exclusivity router, dan isolasi ketat terhadap driver kernel AMD (`amdkmdag.sys`) serta game ber-anti-cheat.

| Kode | Area | Judul Temuan | Risiko | Status Resolusi |
|---|---|---|---|---|
| R16-P3-01 | Tweaks & Rollback | Super Boost saat game aktif ditolak (anti crash driver) | [CRITICAL] | FIXED & VERIFIED |
| R16-P2-01 | Frame Pacer | RTSS exclusion profile untuk AC & zero touch saat AC aktif | [CRITICAL] | FIXED & VERIFIED |
| R16-P1-01 | Dashboard | Suhu GPU dikarang -> Dihapus total, return None (N/A) | [HIGH] | FIXED & VERIFIED |
| R16-P2-02 | Frame Pacer / Tweaks | Key PowerPlay multi-penulis & monkeypatch global dihilangkan | [HIGH] | FIXED & VERIFIED |
| R16-P2-03 | Frame Pacer / Tweaks | Ultra smoothness stack table-driven .py tanpa monkeypatch | [HIGH] | FIXED & VERIFIED |
| R16-P3-02 | Smart Diagnosis | Wizard Safe Mode menandai DITUNDA tanpa modifikasi flag | [HIGH] | FIXED & VERIFIED |
| R16-P2-04 | Frame Pacer / Doctor | Cek dual-limiter Doctor & RTSS AC conflict diperbaiki (R8-07) | [HIGH] | FIXED & VERIFIED |
| R16-P1-02 | Dashboard | Celah guard purge RAM & registrasi game aktif per-PID | [MEDIUM] | FIXED & VERIFIED |
| R16-P3-03 | Smart Diagnosis | Wizard rollback di QThread worker & mutual exclusivity state | [MEDIUM] | FIXED & VERIFIED |
| R16-P3-04 | Smart Diagnosis | Worker wizard cleanup aman (anti Qt abort / crash saat keluar) | [MEDIUM] | FIXED & VERIFIED |
| R16-P3-05 | Stabilitas / Sesi | Gerbang wait_for_recovery_done & deep merge journal | [MEDIUM] | FIXED & VERIFIED |
| R16-P1-03 | Dashboard | Sampler GPU PDH thread-safe & nama GPU dinamis DriverDesc | [MEDIUM] | FIXED & VERIFIED |
| R16-P4-01 | Library / Dashboard | Game diluncurkan unelevated via COM Shell / os.startfile | [MEDIUM] | FIXED & VERIFIED |
| R16-P1-04 | Dashboard / Core | Amplifikasi tulis settings dieliminasi via update_many | [MEDIUM] | FIXED & VERIFIED |
| R16-P3-06 | Smart Diagnosis | Status HPET di wizard "Archived / Windows Stock" | [LOW] | FIXED & VERIFIED |
| R16-P3-07 | Tweaks & Rollback | Normalisasi alias backup registry (lowercase & alt keys) | [LOW] | FIXED & VERIFIED |
| R16-P4-02 | Core Subprocess | safe_exec OEM decoding & replace resilience | [LOW] | FIXED & VERIFIED |

---

## 2. Rincian Teknis Resolusi Per Temuan

### [R16-P3-01] Super Boost Saat Game Aktif Ditolak [CRITICAL]
- **Masalah**: Hotkey atau klik Super Boost saat game 3D berjalan menjalankan 31 tweak driver/kernel di background (`amdkmdag.sys` berisiko TDR).
- **Perbaikan**: Di `ui/__init__.py::_hardened_on_run_super_boost`, dilakukan verifikasi `memory_policy.is_game_actively_running()`. Jika game aktif, eksekusi ditolak seketika, `BoostWorker` tidak dibuat, peringatan ditampilkan via toast, dan event dicatat di `flight_recorder` (`SUPER_BOOST_REFUSED_GAME_ACTIVE`).
- **Verifikasi**: Tes negatif `test_r16_p3_01_super_boost_refused_when_game_active_negative` memverifikasi `BoostWorker` tidak pernah dipanggil.

### [R16-P2-01] RTSS Anti-Cheat Exclusion Profiles & Zero-Touch [CRITICAL]
- **Masalah**: RTSS tetap aktif dan menyuntikkan `RTSSHooks64.dll` ke game anti-cheat meskipun engine dipindahkan ke AMD.
- **Perbaikan**:
  1. Di `core/rtss_pacer_engine.py`: fungsi `ensure_ac_exclusion_profiles()` membuat profil `Profiles\<exe>.cfg` dengan `[Hooking] EnableHooking=0` untuk seluruh 15 game di `ac_policy.STRICT_AC_EXECUTABLES`.
  2. Di `core/pacer_backend.py`: Mode B (`amd`) memeriksa `ac_policy.is_anti_cheat_protected(game_exe)`. Jika true, RTSS profil dilarang disentuh sama sekali (`release_limit` dilewati).
  3. Di `core/sokara_doctor.py`: ditambahkan Check 6 `rtss_anti_cheat_conflict` yang menghasilkan status `FAIL` [CRITICAL] jika RTSS milik Sokara berjalan saat game ber-anti-cheat aktif, beserta aksi perbaikan `stop_rtss_for_ac()`.
- **Verifikasi**: `test_r16_p2_01_rtss_exclusion_profiles_and_zero_touch_on_ac_game` dan `test_ac_game_active_forces_frtc_e2e`.

### [R16-P1-01] Suhu GPU Dashboard Zero Fake Math [HIGH]
- **Masalah**: Suhu GPU dihitung dari rumus palsu `42.0 + (gpu_percent / 100.0) * 32.0`.
- **Perbaikan**:
  1. Di `core/gpu_telemetry.py`: rumus fake dihapus total. Query hardware sensor via ADL/ADLX disiapkan; jika sensor tidak tersedia, mengembalikan `gpu_temp_c = None`.
  2. Untuk kompatibilitas backward terhadap `optimizer.pyc` yang mengeksekusi `round(gpu_stats.get('gpu_temp_c', 0.0), 1)`, disediakan sentinel `_NullTemp` saat dipanggil dari `get_live_telemetry_snapshot`, yang kemudian dinormalisasi menjadi `None` murni pada `core/__init__.py::_cached_snapshot`.
  3. Gauge UI menampilkan "N/A" saat suhu `None`.
- **Verifikasi**: `test_r16_p1_01_gpu_temp_no_fake_math` dan `test_optimizer_cached_cpu_name`.

### [R16-P2-02] Key PowerPlay & Clock Floor Tanpa Monkeypatch Global [HIGH]
- **Masalah**: Wrapper `_hardened_gpu_lock_apply` menukar fungsi global `registry_backup.safe_registry_apply` yang menimbulkan race condition antar thread.
- **Perbaikan**: Monkeypatch global dihapus total. `core/gpu_clock_lock.py` dan `core/__init__.py` dipisahkan secara bersih tanpa menukar atribut modul global.
- **Verifikasi**: `test_r16_p2_02_gpu_clock_lock_no_global_monkeypatch_race`.

### [R16-P2-03] Ultra Smoothness Stack Clean Table-Driven .py [HIGH]
- **Masalah**: `core/__init__.py` menukar `winreg.SetValueEx` global dan tidak mem-backup `DisablePagingExecutive`, `LargeSystemCache`, serta menulis key `PP_*` sebagai penulis ketiga.
- **Perbaikan**: Dibuat `core/frametime_smoother.py` murni dengan tabel statis `SMOOTHER_ENTRIES` (MMCSS dan DWM). Kunci yang dilarang (`PP_*`, `LargeSystemCache`, `OverlayTestMode`, `FeatureSettingsOverride*`) dihilangkan total. Menggunakan `safe_registry_apply` dan `safe_registry_restore` fail-closed.
- **Verifikasi**: `test_r16_p2_03_frametime_smoother_clean_table` dan `test_frametime_smoother_spectre_neutralized_and_driver_snapshot`.

### [R16-P3-02] Wizard Safe Mode Jujur (DITUNDA Tanpa Modifikasi Flag) [HIGH]
- **Masalah**: Saat game aktif, mode aman menandai tweak sukses dan set flag True di settings tanpa menerapkan apapun.
- **Perbaikan**:
  1. Di `ui/diagnosis_wizard.py`: saat game aktif, seluruh tweak kernel/driver/network ditandai status `"DITUNDA (game aktif)"`, flag settings store TIDAK disentuh, dan hasil dilaporkan sebagai ditunda (`skipped_count`).
  2. Signal `fix_completed` memancarkan `(success_count, fail_count, skipped_count)` dengan ringkasan transparan di log widget.
- **Verifikasi**: `test_r16_p3_02_wizard_safe_mode_defers_without_modifying_flags` dan `test_active_game_driver_protection`.

### [R16-P2-04] Cek Dual-Limiter Doctor & Anti-Cheat Conflict [HIGH]
- **Masalah**: `core/sokara_doctor.py` memanggil `frtc_engine.read_amd_hardware_fps_cap()` dan `rtss_pacer_engine.read_profile_limit()` yang tidak ada (R8-07).
- **Perbaikan**:
  1. `core/rtss_pacer_engine.py` mengimplementasikan `read_profile_limit(profile_name, game_exe, profiles_dir) -> int`.
  2. `sokara_doctor.py` menggunakan `query_amd_hardware_fps_cap()` dan `read_profile_limit()`.
  3. Ditambahkan verifikasi konflik dual-limiter dan konflik RTSS terhadap game ber-anti-cheat.
- **Verifikasi**: `test_r16_p2_04_doctor_dual_limiter_and_ac_conflict`.

### [R16-P1-02] Celah Guard Purge RAM & Registrasi Game Aktif [MEDIUM]
- **Masalah**: Purge per-perintah RAMMap, native standby purge, dan trim working set tidak terlindungi jika game diluncurkan di luar sentinel.
- **Perbaikan**:
  1. Di `core/memory_policy.py`: ditambahkan `mark_game_active(name, pid)` dan `mark_game_exited(name, pid)` yang dipanggil dari `MainWindow` dan launcher.
  2. `may_purge` membungkus seluruh jalur purge, menolak eksekusi saat game berjalan kecuali terjadi emergency starvation (RAM tersedia < 512 MB).
- **Verifikasi**: `test_r16_p1_02_ram_purge_guard` dan `test_r12_02_ram_purge_blocked_during_game_negative`.

### [R16-P3-03] Wizard Rollback di QThread & State Machine Sibuk [MEDIUM]
- **Masalah**: Rollback wizard berjalan di thread GUI utama menyebabkan UI hang; tidak ada isolasi race condition antar operasi.
- **Perbaikan**:
  1. Dibuat `DiagnosisRollbackWorker(QThread)` untuk mengeksekusi `rollback_all_optimizations()` secara asynchronous.
  2. State machine `self._busy_op` mengatur mutual exclusivity: tombol scan, fix all, fix single, dan rollback di-disable saat ada operasi berlangsung.
  3. Ditambahkan guard game aktif terhadap rollback sistem.
- **Verifikasi**: `test_r16_p3_03_wizard_mutual_exclusivity_and_async_rollback` dan `test_rollback_button_invocation`.

### [R16-P3-04] Worker Wizard Cleanup Thread Safety [MEDIUM]
- **Masalah**: QThread dihancurkan saat masih berjalan ketika dialog wizard ditutup, memicu Qt abort.
- **Perbaikan**: Pada `DiagnosisWizardWidget.cleanup()`, setiap worker (`_fix_worker`, `_single_worker`, `_rollback_worker`) dipanggil `stop()`, `quit()`, dan ditunggu `wait(5000)`. Jika belum selesai, di-`setParent(None)` dan disambungkan ke `deleteLater`.
- **Verifikasi**: `test_r16_p3_04_wizard_cleanup_thread_safety`.

### [R16-P3-05] Gerbang Recovery & Deep Merge Journal [MEDIUM]
- **Masalah**: `wait_for_recovery_done()` tidak dipanggil oleh live applier, dan merge journal menimpa entri sesi baru.
- **Perbaikan**:
  1. Di `main.py`: `session_journal.RECOVERY_DONE_EVENT.clear()` dipanggil sebelum worker recovery dimulai.
  2. `wait_for_recovery_done(timeout=5.0)` dipanggil di awal `pacer_backend.apply`, `RealtimeGameSentinel.run`, `cstate_inhibitor`, `gpu_clock_lock`, dan streamer split.
  3. `session_journal.reconcile_startup_recovery()` melakukan deep merge terhadap seluruh kunci journal sesi baru (termasuk `rtss` dan `powercfg`).
- **Verifikasi**: `test_r16_p3_05_startup_recovery_gate_and_journal_deep_merge`.

### [R16-P1-03] Sampler GPU PDH Thread-Safe & Dynamic DriverDesc [MEDIUM]
- **Masalah**: Sampler PDH tanpa lock, berpotensi race, dan nama GPU di-hardcode.
- **Perbaikan**: Di `core/gpu_telemetry.py`, `NativeGpuSampler` menggunakan `threading.RLock()`, membaca nama GPU aktual dari `DriverDesc` registry GPU, dan tidak pernah menggunakan hardcode default string.
- **Verifikasi**: `test_r16_p1_03_gpu_sampler_thread_safety_and_dynamic_desc`.

### [R16-P4-01] Peluncuran Game Library Unelevated [MEDIUM]
- **Masalah**: Game dari Library mewarisi token Administrator Sokara, mengganggu overlay Steam/Discord atau ditolak anti-cheat.
- **Perbaikan**: Di `ui/__init__.py::_polling_launch_and_boost`, diutamakan peluncuran via URI launcher (`os.startfile`) dan eksekusi unelevated melalui Windows Desktop Shell COM (`IShellDispatch2` dari desktop Explorer instance).
- **Verifikasi**: `test_r16_p4_01_unelevated_library_launcher_logic`.

### [R16-P1-04] Eliminasi Amplifikasi Tulis Settings Store [MEDIUM]
- **Masalah**: Setiap apply memicu puluhan penulisan ulang JSON dan fsync.
- **Perbaikan**: `settings_store.update_many(dict)` mengeksekusi pembacaan dan penulisan atomik satu kali untuk seluruh batch updates. `core/registry_backup.py` memanfaatkan `update_many`.
- **Verifikasi**: `test_r16_p1_04_settings_store_update_many`.

### [R16-P3-06] Status HPET Wizard Archived & Windows Stock [LOW]
- **Masalah**: Status HPET di wizard selalu "OPTIMAL" padahal bcdedit telah diarsipkan.
- **Perbaikan**: Di `ui/diagnosis_wizard.py`, HPET diberi badge status "N/A (Archived / Windows Stock)", tombol fix di-disable ("Archived"), dan HPET dikeluarkan dari penyebut kalkulasi skor diagnosis.
- **Verifikasi**: `test_r16_p3_06_hpet_archived_and_excluded_from_score`.

### [R16-P3-07] Normalisasi Kunci Alias Registry Backup [LOW]
- **Masalah**: Alias kunci backup tersimpan di beberapa nama berbeda namun restore hanya membersihkan satu.
- **Perbaikan**: `registry_backup.py` menormalisasi kunci ke lowercase dan membersihkan seluruh alias (termasuk `PP_SCLK` / `PP_Sclk` dan lowercase) saat restore.
- **Verifikasi**: `test_r16_p3_07_registry_backup_alias_normalization`.

### [R16-P4-02] safe_exec OEM Decoding & UTF-8 PowerShell Resilience [LOW]
- **Masalah**: Output konsol Windows OEM memicu `UnicodeDecodeError` saat decode strict.
- **Perbaikan**: Di `core/safe_exec.py`, `run_silent` menggunakan `encoding="oem"`, `errors="replace"`, dan PowerShell dipaksa menggunakan `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`.
- **Verifikasi**: `test_r16_p4_02_safe_exec_oem_encoding_resilience`.

---

## 3. Hasil Pengujian & Hygiene Kode

1. **AST Silent Exception Hygiene Scanner**:
   - `tests/test_exception_hygiene_scan.py` berhasil memindai seluruh folder `core/` dan `ui/`.
   - 8 silent handler yang tidak berizin sebelumnya telah diperbaiki dengan `logger.debug(...)`. Hasil scan: **0 unauthorized exceptions (PASS)**.
2. **Master Test Suite**:
   - Seluruh test suite (544 tes) dijalankan di bawah environment `SOKARA_TEST_TEMP_ROOT` terisolasi tanpa menyentuh file proyek di root/core/ui.
   - Hasil eksekusi `python tests/run_all_tests.py`: **544 tests passed in 119.291s, OK (0 failures, 0 errors, 2 skipped)**.
3. **Kompilasi Binary & Packaging**:
   - PyInstaller build via `RadeonBoost.spec` sukses tanpa error:
     - Binary: `dist/RadeonBoost.exe` (41,594,894 bytes).
     - Portable Archive: `dist/Sokara_Boost_Radeon_Portable.zip` (41,130,181 bytes).
4. **Kepatuhan Workspace & Zero Deletion**:
   - Root direktori bersih dari file acak/dokumen audit temporer per `ARAHAN_STRUKTUR_FOLDER_KERJA.md`.
   - Tidak ada file yang dihapus (`rm`, `del`, `unlink` = 0).
   - Seluruh 17 temuan di `docs/audit/STATUS_TEMUAN.md` berstatus `VERIFIED`.
