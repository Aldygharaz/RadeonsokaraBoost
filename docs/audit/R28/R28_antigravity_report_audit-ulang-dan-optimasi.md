# Laporan Verifikasi & Implementasi Round 28 — Audit Ulang & Optimasi

Tanggal: 2026-10-11  
Penulis: Antigravity (Pelaksana)  
Dokumen Acuan: `docs/audit/R28/R28_claude_fix_audit-ulang-dan-optimasi.md` (Auditor: Claude)  
Basis Kode: Build 2026-10-11 pasca R26/R27 + Analisis Data Mesin Host `%APPDATA%\FPSBooster\` (Sesi 6,5 Jam, Battlefield 6 40,9 Menit)

---

## 1. Ringkasan Eksekutif

Audit Round 28 berfokus pada evaluasi data telemetri dan konfigurasi dari pemakaian nyata di mesin host pengguna (`Ryzen 7 3700X` + `Radeon RX 6700 XT`). Berdasarkan rekaman `session_journal.json` dan `settings.json`:
- Aplikasi berjalan stabil selama 6,5 jam tanpa crash (`crash.log` dan `blackbox_crash_*.json` nihil sejak 2026-10-10).
- Penutupan aplikasi terbukti tertib (`dirty: false`, `clean_exit_at: 22:39:00`, RTSS `stopped`, powercfg `released`).
- Teridentifikasi 2 temuan fungsional/visual (`R28-01`, `R28-02`) dan 2 optimasi disk/IO (`OPT-01`, `OPT-02`). Optimasi `OPT-03` sengaja ditahan sesuai arahan audit hingga diperoleh data profil CPU riil dari pengguna.

Seluruh target perbaikan telah diselesaikan tanpa merusak fungsi yang sudah ada, dibuktikan dengan kelulusan 100% pada master test suite (713 tes lulus, 0 error, 0 kegagalan).

---

## 2. Rincian Implementasi Temuan & Optimasi

### [R28-01] [MEDIUM] Restorasi Nilai Eksak Registry Saat Pelepasan FRTC & Eliminasi Snapshot Orphan
- **Masalah**:
  - Saat pelepasan FRTC (`target_fps = 0`), wrapper sebelumnya memanggil `safe_registry_apply(..., 0)` yang menulis nilai `0` ke `FRTC_TargetFPS` (aslinya `315`) dan membuat kunci baru `ChillEnabled=0` yang aslinya `NOT_PRESENT`.
  - Snapshot mencakup 7 kunci yang tidak pernah ditulis wrapper (`AntiLag`, `KMD_EnableAntiLag`, `FlipQueueSize`, `KMD_EnableFlipQueue`, `TurboSync`, `ChillMinFPS`, `ChillMaxFPS`), memicu tumpang tindih backup dengan modul DPC dan AntiLag2.
- **Implementasi**:
  1. **Penyempitan Snapshot Target**:
     - HKLM dibatasi pada 5 kunci: `KMD_EnableChill`, `ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`.
     - HKCU dibatasi pada 3 kunci: `ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS`.
  2. **Dukungan Kwarg `neutralize`**:
     - Ditambahkan parameter `neutralize=False` pada `_hardened_set_amd_hardware_pacing` (di-`pop` sebelum memanggil fungsi biner `.pyc` asli).
     - Di `core/pacer_backend.py`, dibuat fungsi `_frtc_neutralize()` yang memanggil `_frtc_off(neutralize=True)`. Mode RTSS memanggil fungsi ini sehingga FRTC dinetralkan ke 0 guna mencegah dual-limiter, namun backup tetap dipertahankan.
  3. **Jalur Pelepasan Bersih (Release Path)**:
     - Untuk `target_fps <= 0` tanpa `neutralize`: memanggil fungsi driver asli dengan nilai 0, lalu segera mengeksekusi `safe_registry_restore` untuk seluruh kunci HKLM dan HKCU terdaftar. Kunci yang aslinya bernilai `NOT_PRESENT` dihapus via `DeleteValue`, dan kunci dengan nilai asli dikembalikan ke angka awalnya. Backup pada `settings_store` otomatis dibersihkan (`None`).
  4. **Pembersihan Kunci Yatim (Startup Cleanup)**:
     - Saat startup di `core/__init__.py`, jika journal bersih dan frame pacer tidak aktif, 7 kunci snapshot yang tidak pernah ditulis beserta metadata `__present` dan `__type` direset ke `None` via `update_many`.

### [R28-02] [LOW] Sanitasi Statistik Sesi Game & Filter Sesi Singkat Launcher
- **Masalah**:
  - Sesi launcher singkat (seperti Roblox Launcher 12 detik) ikut tersimpan sebagai sesi game.
  - Snapshot `pre_boost` yang diambil setelah timer resolution terkunci menampilkan latensi identik sehingga `latency_reduction_pct` selalu 0.0%.
- **Implementasi**:
  1. Di `core/__init__.py`, `SessionAnalyticsManager.end_session` dibungkus untuk mengabaikan dan tidak menyimpan sesi dengan durasi < 60 detik.
  2. Di `core/__init__.py`, `SessionAnalyticsManager.load_all_sessions` menyaring sesi dengan durasi < 1 menit.
  3. Di `ui/__init__.py`, metode `AnalyticsWidget.refresh_data` memformat metrik dengan `0.0%` atau nilai pre == post menjadi `"-"` agar tidak menyesatkan pengguna.

### [OPT-01] [LOW] Pengurangan Penulisan Disk Berlebih pada `settings.json`
- **Masalah**:
  - Setiap `set_setting` memicu pembacaan, validasi, dan penulisan ulang file 45 KB sebanyak 4 operasi I/O file sekalipun nilainya tidak berubah.
  - Kunci `backup_*` bernilai `null` (hasil restore) tetap dipertahankan dan diserialisasi berulang kali.
- **Implementasi**:
  1. `_hardened_set_setting`: Mengecek apakah kunci sudah ada dengan nilai dan tipe data identik (`old_val == value and type(old_val) is type(value)`). Jika sama, langsung mengembalikan `True` tanpa menyimpan ke disk.
  2. `_hardened_update_many`: Menyaring seluruh pasangan key-value yang nilainya identik. Jika kamus kosong setelah penyaringan, langsung mengembalikan `True` tanpa I/O disk.
  3. `_hardened_save_settings`: Sebelum serialisasi JSON, memangkas seluruh kunci `backup_*` yang bernilai `None`. Kunci non-backup atau backup dengan nilai valid (`0`, `"NOT_PRESENT"`, integer) tetap dipertahankan utuh.

### [OPT-02] [LOW] Ekspor Flight Recorder Saat Exit Bersih Aplikasi
- **Masalah**:
  - `flight_recorder` hanya tersimpan di memori dan hanya di-dump ke disk saat terjadi crash atau pengecualian tidak tertangani. Akibatnya, sesi normal tidak meninggalkan jejak rekaman untuk keperluan audit kepatuhan.
- **Implementasi**:
  1. Di `main.py::fast_teardown`, setelah `mark_clean_shutdown()`, diluncurkan daemon thread yang memanggil `flight_recorder.dump_to_file()`.
  2. Eksekusi dibungkus try/except di dalam thread target dengan batas tunggu `join(timeout=0.5)` agar tidak menghambat penutupan aplikasi.

### [OPT-03] Evaluasi Loop Tidur 50ms Thread Latar (Ditahan)
- **Status**: Sesuai rekomendasi auditor, komponen ini **TIDAK DISENTUH** pada Round 28 guna menghindari risiko regresi modul `.pyc` sebelum adanya bukti pengukuran beban CPU langsung dari pengguna saat bermain game.

---

## 3. Matriks Perubahan Berkas

| Berkas | Lokasi / Fungsi | Perubahan Teknis |
|---|---|---|
| `core/__init__.py` | `_hardened_set_amd_hardware_pacing` | Dukungan kwarg `neutralize`, persempit snapshot HKLM (5) & HKCU (3), implementasi release path via `safe_registry_restore`. |
| `core/__init__.py` | Startup block | Pembersihan 7 kunci orphan backup registry saat journal bersih & pacer mati. |
| `core/__init__.py` | `_hardened_set_setting` | Guard nilai dan tipe identik sebelum melakukan save. |
| `core/__init__.py` | `_hardened_update_many` | Filter pasangan bernilai sama sebelum eksekusi penyimpanan batch. |
| `core/__init__.py` | `_hardened_save_settings` | Pruning kunci `backup_*` bernilai `None` sebelum serialisasi JSON. |
| `core/__init__.py` | `SessionAnalyticsManager` wrapper | Pengabaian sesi < 60s pada `end_session` dan penyaringan pada `load_all_sessions`. |
| `core/pacer_backend.py` | `_frtc_neutralize` & `_frtc_off` | Pemisahan fungsionalitas netralisasi (Mode A) dan pelepasan (release_all) dengan delegasi aman tanpa memutus mock eksisting. |
| `main.py` | `fast_teardown` | Dump `flight_recorder` otomatis via thread berbatas waktu (0.5s timeout) pada clean exit. |
| `ui/__init__.py` | `AnalyticsWidget.refresh_data` | Sanitasi metrik pre==post dan latency 0.0% menjadi `"-"`. |
| `tests/test_round28_verification.py` | Berkas Baru (366 baris) | 14 test method mencakup pengujian positif, negatif, alur RTSS, AST static scan, analytics filter, settings deduplication, dan flight recorder dump. |
| `docs/audit/STATUS_TEMUAN.md` | Baris 106–111 | Pencatatan status `FIXED-UNIT` untuk `R28-01`, `R28-02`, `OPT-01`, `OPT-02`. |

---

## 4. Daftar Pemanggil `set_amd_hardware_pacing(0)`

Sesuai instruksi audit Bagian 1 rekomendasi 2, berikut daftar seluruh titik pemanggilan pelepasan FRTC di codebase beserta klasifikasinya:

1. `core/pacer_backend.py::_frtc_off()`:
   - **Konteks**: Dipanggil oleh `pacer_backend.release_all()` saat game keluar atau pacer dinonaktifkan.
   - **Klasifikasi**: Jalur Pelepasan (`neutralize=False`). Mengembalikan nilai asli registry driver dari backup.
2. `core/pacer_backend.py::_frtc_neutralize()`:
   - **Konteks**: Dipanggil oleh `pacer_backend.apply(..., engine="rtss")` pada Mode A.
   - **Klasifikasi**: Jalur Netralisasi (`neutralize=True`). Menulis nilai 0 untuk mencegah dual-limiter namun tetap mempertahankan backup.
3. `core/frame_pacer.py::disable_frame_pacing()`:
   - **Konteks**: Penonaktifan manual melalui modul frame pacer langsung.
   - **Klasifikasi**: Jalur Pelepasan. Mengembalikan registry driver ke nilai semula.
4. `core/sokara_doctor.py::repair_frtc_registry_drift()`:
   - **Konteks**: Auto-repair oleh Sokara Doctor saat terdeteksi drift registry FRTC di luar sesi game.
   - **Klasifikasi**: Jalur Pelepasan / Pembersihan. Mengembalikan nilai driver ke baseline.

---

## 5. Hasil Pengujian & Verifikasi

Pengujian dilakukan melalui harness terisolasi (`SOKARA_TEST=1` dan `SOKARA_TEST_TEMP_ROOT`):

1. **Uji Khusus Round 28 (`tests/test_round28_verification.py`)**:
   - `test_r28_01_positive_apply_then_release_restores_exact_values`: PASS
   - `test_r28_01_negative_release_without_backup_does_not_mutate_registry`: PASS
   - `test_r28_01_negative_neutralize_preserves_backup_and_writes_zero`: PASS
   - `test_r28_01_negative_restore_failure_preserves_backup_in_settings`: PASS
   - `test_r28_01_rtss_full_flow_neutralize_then_release_all_restores_original`: PASS
   - `test_r28_01_static_ast_backup_key_format_match`: PASS
   - `test_r28_02_positive_short_session_under_60s_not_saved`: PASS
   - `test_r28_02_negative_long_session_saved_normally`: PASS
   - `test_r28_02_ui_displays_dash_for_zero_or_identical_metrics`: PASS
   - `test_r28_opt01_positive_identical_set_setting_skips_disk_write`: PASS
   - `test_r28_opt01_positive_save_prunes_none_backup_keys`: PASS
   - `test_r28_opt01_negative_different_value_or_type_triggers_save`: PASS
   - `test_r28_opt02_positive_clean_exit_dumps_flight_recorder`: PASS
   - `test_r28_opt02_negative_dump_error_does_not_block_teardown`: PASS
   - **Hasil**: 14 / 14 tests lulus (0 failures, 0 errors).

2. **Master Test Runner (`python tests/run_all_tests.py`)**:
   - Total Tests: **713 tests**
   - Failures: **0**
   - Errors: **0**
   - Skipped: **2** (tes platform khusus)
   - Status: **ALL TESTS PASSED** (100% Hijau)

---

## 6. Kompilasi Binary Executable

Mengikuti SOP Definition of Done dan kepatuhan Zero File Deletion:
- Binary lama dicadangkan ke:
  - `dist/archive/RadeonBoost_pre_round28.exe`
  - `dist/archive/Sokara_Boost_Radeon_Portable_pre_round28.zip`
- Kompilasi ulang berhasil dilakukan via PyInstaller (`RadeonBoost.spec`):
  - **Executable**: `dist/RadeonBoost.exe` (Ukuran: 42,6 MB, Waktu: 2026-10-11 23:42 WIB)
  - **Paket Portable**: `dist/Sokara_Boost_Radeon_Portable/RadeonBoost.exe`
  - **Arsip ZIP Portable**: `dist/Sokara_Boost_Radeon_Portable.zip` (Ukuran: 42,2 MB)
- Seluruh file uji sementara dipindahkan tertib ke `old usang/tests/`.

---

## 7. Panduan Verifikasi Mesin untuk Pengguna (15 Menit)

Setelah menjalankan binary terbaru melalui `Run_Boost_Radeon.bat`:
1. Aktifkan Frame Pacer pada target FPS pilihan (misal 117 FPS).
2. Jalankan game (misal Battlefield 6) selama 3-5 menit, kemudian tutup game.
3. Selama game berjalan, amati kolom CPU untuk proses `RadeonBoost.exe` di Task Manager (tab Details) untuk mengevaluasi apakah OPT-03 diperlukan di masa depan.
4. Nonaktifkan Frame Pacer dan tutup aplikasi melalui tray menu (Clean Exit).
5. Verifikasi pasca-exit pada folder `%APPDATA%\FPSBooster\`:
   - `settings.json`: Kunci `backup_FRTC_*` dan `backup_HKCU_DVR_*` telah bersih, dan jumlah total kunci menyusut dari ~884 menjadi ~600 kunci.
   - `session_journal.json`: Berstatus `dirty: false`.
   - `logs\`: Ditemukan file log rekaman `flight_recorder_*.json` baru hasil dump exit bersih (OPT-02).
