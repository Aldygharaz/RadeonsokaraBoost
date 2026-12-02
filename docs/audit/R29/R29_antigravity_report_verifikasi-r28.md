# Laporan Verifikasi & Implementasi Round 29 — Verifikasi R28 & Koreksi Auditor

Tanggal: 2026-10-12  
Penulis: Antigravity (Pelaksana)  
Dokumen Acuan: `docs/audit/R29/R29_claude_fix_verifikasi-r28.md` (Auditor: Claude)  
Basis Kode: Build `dist/RadeonBoost.exe` 2026-10-12 00:16 WIB pasca verifikasi 100% test suite

---

## 1. Ringkasan Eksekutif

Pada Round 29, dilakukan tindak lanjut atas koreksi teknis dari auditor terkait instruksi Round 28, serta perbaikan integritas data pada level import dan proses build:
1. **R29-01**: Mengembalikan daftar snapshot ke 12 kunci HKLM dan 4 kunci HKCU karena fungsi biner asli `core/frame_pacer.pyc::set_amd_hardware_pacing` menulis ke-12 kunci tersebut. Jalur pelepasan (`release_all` / `target_fps <= 0`) mengembalikan ke-16 kunci tersebut dari backup asli. Menghapus blok pembersihan orphan backup, dan memulihkan 24 entri backup data Bos di `%APPDATA%\FPSBooster\settings.json` secara atomik (didukung cadangan `settings.json.pre-r29`).
2. **R29-02**: Mengeliminasi seluruh efek samping penulisan file pada level import modul `core` dan `ui`. Memindahkan tugas migrasi startup ke `main.py::_async_startup_recovery()`. Memasang guard `SOKARA_BUILD=1` pada `RadeonBoost.spec` dan `core/mutation_gate.py`.
3. **R29-03**: Memperbaiki logika pemformatan kolom Timer pada `AnalyticsWidget.refresh_data` agar memeriksa data sesi riil (`load_all_sessions()`) dan memformat `"0.500ms (terkunci)"` saat `pre_boost.timer_ms == post_boost.timer_ms`, alih-alih pencocokan string teks.

Seluruh target diselesaikan tanpa merusak fungsionalitas yang ada, diverifikasi oleh master test runner (719 tes lulus 100%, 0 error, 0 kegagalan).

---

## 2. Rincian Implementasi Temuan

### [R29-01] [HIGH] Restorasi Lengkap 12 HKLM + 4 HKCU Keys & Pemulihan Data Backup Mesin
- **Masalah**:
  - Pada R28, auditor merekomendasikan penyempitan snapshot ke 5+3 kunci. Namun, fungsi biner asli `frame_pacer.pyc::set_amd_hardware_pacing` menulis 12 kunci HKLM (`FRTC_TargetFPS`, `KMD_MaxFrameRate`, `FRTC_Enable`, `KMD_EnableFlipQueue`, `KMD_EnableChill`, `ChillMinFPS`, `ChillMaxFPS`, `AntiLag`, `KMD_EnableAntiLag`, `TurboSync`, `FlipQueueSize`, plus HKCU `DVR`).
  - Pembersihan orphan R28 sempat mengosongkan 7 kunci backup pada `settings.json` Bos.
- **Implementasi**:
  1. Di `core/__init__.py::_hardened_set_amd_hardware_pacing`, daftar `hklm_keys_to_snap` dikembalikan ke seluruh 12 kunci dan `hkcu_keys_to_snap` ke 4 kunci (`ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS`, `TurboSync`).
  2. Jalur pelepasan (`target_fps <= 0 and not neutralize`): setelah memanggil fungsi asli dengan nilai 0, mengeksekusi `safe_registry_restore` untuk ke-12 kunci HKLM dan 4 kunci HKCU. Kunci yang aslinya `NOT_PRESENT` (`ChillEnabled`) dihapus via `DeleteValue`, sedangkan kunci lainnya dikembalikan ke nilai awal driver.
  3. Jalur apply/neutralize: tetap menulis 5 kunci HKLM dan 3 kunci HKCU melalui wrapper; 7 kunci lainnya dikelola langsung oleh fungsi asli dan terlindungi oleh snapshot lengkap.
  4. Blok pembersihan orphan backup pada level modul `core/__init__.py` dihapus seluruhnya.
  5. Penambalan data Bos pada `%APPDATA%\FPSBooster\settings.json`: dicadangkan terlebih dahulu ke `settings.json.pre-r29` (Zero Deletion), lalu ditambahkan kembali 24 entri backup asli secara atomik tanpa mengimpor modul `core`.

### [R29-02] [MEDIUM] Eliminasi Efek Samping Tulis File Saat Import & Isolasi Build
- **Masalah**:
  - `collect_submodules('core')` milik PyInstaller pada build spec mengimpor seluruh paket `core`, yang mengeksekusi penulisan disk saat startup module import.
  - Terdapat pemanggilan fungsi `_migrate_pacer_user_settings()` pada level modul di `core/__init__.py` yang memicu penulisan file jika preferensi pengguna belum terdefinisi.
- **Implementasi**:
  1. Pemanggilan `_migrate_pacer_user_settings()` pada level modul dihapus. Fungsi diekspor ke namespace dan dipanggil secara tertib di `main.py::_async_startup_recovery()` setelah proses utama terinisialisasi.
  2. Di `RadeonBoost.spec`, ditambahkan `os.environ["SOKARA_BUILD"] = "1"` pada baris paling atas sebelum `collect_submodules`.
  3. Di `core/mutation_gate.py::production_mutation_allowed()`, ditambahkan evaluasi `if os.environ.get("SOKARA_BUILD") == "1": return False` sebagai gerbang fail-closed lapis kedua.
  4. Aturan resmi ditambahkan pada `AGENTS.md` Bagian 6: "Larangan Efek Samping Import: Import `core`/`ui` tidak boleh menulis file apa pun. Tugas startup dipanggil dari `main.py` setelah mutex dan `production_mutation_allowed()`."

### [R29-03] [LOW] Perapian Kolom Timer AnalyticsWidget Berbasis Data Sesi Riil
- **Masalah**:
  - Wrapper sebelumnya mencocokkan string `"0.500ms -> 0.500ms"`, sedangkan biner asli menyusun teks dengan format `f"{pre:.1f}ms  ...{post:.3f}ms"` sehingga penggantian tidak pernah aktif.
- **Implementasi**:
  1. Di `ui/__init__.py::_hardened_refresh_data`, wrapper mengambil daftar sesi terurut dari `self.mgr.load_all_sessions()`.
  2. Untuk setiap baris tabel `row`, diperiksa `pre_t = s["pre_boost"]["timer_ms"]` dan `post_t = s["post_boost"]["timer_ms"]`.
  3. Jika `pre_t == post_t` (toleransi `< 0.0001`), kolom 3 (`item_timer`) diubah menjadi `f"{post_t:.3f}ms (terkunci)"`.
  4. Sesi dengan penurunan latensi nyata (misal `15.625ms` ke `0.500ms`) tetap dibiarkan utuh tanpa penambahan label `(terkunci)`.

---

## 3. Matriks Perubahan Berkas

| Berkas | Lokasi / Fungsi | Perubahan Teknis |
|---|---|---|
| `core/__init__.py` | `_hardened_set_amd_hardware_pacing` (888–935, 985–1005) | Kembalikan `hklm_keys_to_snap` ke 12 kunci & `hkcu_keys_to_snap` ke 4 kunci; terapkan `safe_registry_restore` pada seluruh 12+4 kunci saat release; pisahkan `hklm_keys_to_write` (5) & `hkcu_keys_to_write` (3) pada jalur apply/neutralize. |
| `core/__init__.py` | Modul level (594–596) | Hapus eksekusi modul level `_migrate_pacer_user_settings()`; ekspor ke `frame_pacer` dan `globals()`. |
| `core/__init__.py` | Modul level (2315–2340) | Hapus blok pembersihan orphan backup registry R28. |
| `main.py` | `_async_startup_recovery` (457–461) | Jalankan `_migrate_pacer_user_settings()` secara tertib di dalam worker thread startup aplikasi. |
| `ui/__init__.py` | `_hardened_refresh_data` (2313–2330) | Format kolom Timer berbasis perbandingan data numerik `pre_t == post_t` dari `self.mgr.load_all_sessions()`. |
| `core/mutation_gate.py` | `production_mutation_allowed` (27–29) | Cegat mutasi jika `os.environ.get("SOKARA_BUILD") == "1"`. |
| `RadeonBoost.spec` | Baris 1–4 | Tambahkan `os.environ["SOKARA_BUILD"] = "1"` sebelum impor PyInstaller hooks. |
| `AGENTS.md` | Bagian 6 (72) | Tambahkan klausul larangan efek samping penulisan berkas pada level import. |
| `%APPDATA%\FPSBooster\settings.json` | Konfigurasi Pengguna | Cadangkan ke `settings.json.pre-r29`; tambal 24 entri backup asli (604 kunci total). |
| `tests/test_round29_verification.py` | Berkas Baru (305 baris) | 7 unit & integration tests mencakup restorasi 12+4 kunci, mode emulator, static co_consts superset, import purity subprocess, SOKARA_BUILD guard, dan formatting locked timer. |
| `docs/audit/STATUS_TEMUAN.md` | Baris 110–115 | Pencatatan status `FIXED-UNIT` untuk `R29-01`, `R29-02`, dan `R29-03`. |

---

## 4. Bukti Penambalan Data Mesin Bos (`settings.json`)

Penambalan dilakukan menggunakan skrip Python terisolasi tanpa memuat modul aplikasi:
- **Berkas Cadangan (Zero Deletion)**: `C:\Users\RDZ\AppData\Roaming\FPSBooster\settings.json.pre-r29`
- **Jumlah Kunci Sebelum**: 580 kunci (Ukuran: 30 KB)
- **Jumlah Kunci Sesudah**: 604 kunci (Ukuran: 31,5 KB)
- **Daftar Entri yang Dipulihkan (24 Entri)**:
  ```json
  {
    "backup_AntiLag_0000": 1,            "backup_AntiLag_0000__type": 4,            "backup_AntiLag_0000__present": true,
    "backup_KMD_EnableAntiLag_0000": 1,  "backup_KMD_EnableAntiLag_0000__type": 4,  "backup_KMD_EnableAntiLag_0000__present": true,
    "backup_FlipQueueSize_0000": 1,      "backup_FlipQueueSize_0000__type": 4,      "backup_FlipQueueSize_0000__present": true,
    "backup_KMD_EnableFlipQueue_0000": 1,"backup_KMD_EnableFlipQueue_0000__type": 4,"backup_KMD_EnableFlipQueue_0000__present": true,
    "backup_TurboSync_0000": 0,          "backup_TurboSync_0000__type": 4,          "backup_TurboSync_0000__present": true,
    "backup_ChillMinFPS_0000": 0,        "backup_ChillMinFPS_0000__type": 4,        "backup_ChillMinFPS_0000__present": true,
    "backup_ChillMaxFPS_0000": 0,        "backup_ChillMaxFPS_0000__type": 4,        "backup_ChillMaxFPS_0000__present": true,
    "backup_HKCU_DVR_TurboSync": 0,      "backup_HKCU_DVR_TurboSync__type": 4,      "backup_HKCU_DVR_TurboSync__present": true
  }
  ```

---

## 5. Bukti Kemurnian Import & Integritas Build (R29-02)

Pengujian verifikasi mtime dan hash SHA256 pada `%APPDATA%\FPSBooster\settings.json` dilakukan persis sebelum dan sesudah kompilasi PyInstaller:

| Parameter | Sebelum Build PyInstaller | Sesudah Build PyInstaller | Status Verifikasi |
|---|---|---|---|
| **Path Berkas** | `C:\Users\RDZ\AppData\Roaming\FPSBooster\settings.json` | `C:\Users\RDZ\AppData\Roaming\FPSBooster\settings.json` | Identik |
| **mtime (Timestamp)** | `1791738593.045817` | `1791738593.045817` | **100% Identik (Tidak Berubah)** |
| **SHA256 Checksum** | `52718b31288fe79e1d90979d531b8bd43c286911e43ed1b60dfe0ba8500ff6b2` | `52718b31288fe79e1d90979d531b8bd43c286911e43ed1b60dfe0ba8500ff6b2` | **100% Identik (Byte-for-Byte)** |
| **Ukuran Berkas** | 31.563 bytes | 31.563 bytes | Identik |

### Pembuktian Uji Negatif (Subprocess Import Purity)
Pada pengujian awal sebelum penghapusan pemanggilan modul level `_migrate_pacer_user_settings()`, skrip uji `test_r29_02_subprocess_import_does_not_modify_settings_or_create_files` mendeteksi perbedaan timestamp:
```
AssertionError: 1791738671.7054412 != 1791738671.9298623 : settings.json was modified during module import!
```
Setelah pemindahan pemanggilan ke `_async_startup_recovery()` di `main.py`, pengujian subprocess menghasilkan:
```
Writes detected during import core, ui: 0
Ran 7 tests in 10.302s -> OK
```
Hal ini membuktikan secara empiris bahwa impor modul `core` maupun `ui` kini berstatus murni (pure) dan bebas efek samping.

---

## 6. Hasil Pengujian Test Suite

1. **Suite Khusus Round 29 (`tests/test_round29_verification.py`)**:
   - `test_r29_01_positive_apply_then_release_restores_all_12_and_4_keys`: PASS
   - `test_r29_01_negative_emulator_mode_restores_antilag`: PASS
   - `test_r29_01_negative_clean_journal_does_not_mutate_backup_keys`: PASS
   - `test_r29_01_static_co_consts_superset`: PASS (memvalidasi bahwa 11 konstanta nama registry di `frame_pacer.pyc` adalah subset dari `hklm_keys_to_snap`)
   - `test_r29_02_subprocess_import_does_not_modify_settings_or_create_files`: PASS
   - `test_r29_02_sokara_build_blocks_production_mutation`: PASS
   - `test_r29_03_analytics_widget_formats_locked_timer_by_data_not_text`: PASS
   - **Hasil**: 7 / 7 tests lulus (100% PASS).

2. **Suite Khusus Round 28 (`tests/test_round28_verification.py`)**:
   - 14 / 14 tests lulus (100% PASS).

3. **Master Test Runner (`tests/run_all_tests.py`)**:
   - Total Tests: **719 tests**
   - Failures: **0**
   - Errors: **0**
   - Skipped: **2** (eksklusif platform)
   - Status: **ALL TESTS PASSED** (100% Hijau).

---

## 7. Kompilasi Binary Executable

- **Arsip Cadangan (Zero Deletion)**:
  - `dist/archive/RadeonBoost_pre_round29.exe`
  - `dist/archive/Sokara_Boost_Radeon_Portable_pre_round29.zip`
- **Hasil Kompilasi Build R29**:
  - `dist/RadeonBoost.exe` (Ukuran: 42,6 MB, Waktu: 2026-10-12 00:16 WIB)
  - `dist/Sokara_Boost_Radeon_Portable/RadeonBoost.exe`
  - `dist/Sokara_Boost_Radeon_Portable.zip` (Ukuran: 42,2 MB)
- Entrypoint `Run_Boost_Radeon.bat` siap diluncurkan.

---

## 8. Panduan Verifikasi Mesin untuk Pengguna

Setelah menjalankan binary build R29:
1. **Uji Pengukuran CPU/RAM (5 Menit)**:
   - Buka Task Manager -> tab Details -> aktifkan kolom "Memory (private working set)".
   - **Kondisi Diam**: Aplikasi di tray tanpa game selama 2 menit. Catat CPU% dan Memory `RadeonBoost.exe`.
   - **Kondisi Main**: Jalankan game (misal Battlefield 6) selama 2 menit. Catat CPU% dan Memory.
   - Kirimkan data tersebut untuk pertimbangan implementasi OPT-03 pada round berikutnya.
2. **Uji Siklus Frame Pacer**:
   - Aktifkan pacer 117 FPS, mainkan game 5 menit, keluar game, matikan pacer, exit aplikasi lewat tray.
   - Verifikasi bahwa `settings.json` tetap bersih dan rekaman `flight_recorder_*.json` baru tersimpan di folder `logs\`.
