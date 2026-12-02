# Laporan Verifikasi dan Remediasi Audit R19 (Forensik R18)

Dokumen Rekayasa Sistem dan Verifikasi Mutu — Sokara Boost Radeon.
Disusun oleh Antigravity Agent untuk menindaklanjuti audit forensik `docs/audit/R19/R19_claude_fix_verifikasi-r18.md`.

---

## 1. Ringkasan Eksekutif

Audit Round 19 menemukan 9 temuan teknis (R19-01 s/d R19-09) serta membuka kembali 2 temuan terdahulu (R18-04 dan R18-07) akibat regresi over-generalisasi filter anti-cheat dan pengujian watchdog DPM yang tautologis. Seluruh temuan telah diremediasi secara komprehensif, dibuktikan dengan pengujian mutasi (red-to-green), pemulihan profil RTSS non-AC tanpa penghapusan berkas (Zero File Deletion), penguatan isolasi conftest guard, dan kelulusan 100% pada master test suite.

| ID Temuan | Komponen / Area | Klasifikasi | Status | Bukti Kode & Verifikasi |
|---|---|---|---|---|
| R19-01 | RTSS Pacer / Anti-Cheat | [HIGH] | FIXED-UNIT | `ui/__init__.py::_polling_launch_and_boost`, `core/rtss_pacer_engine.py::ensure_ac_exclusion_profiles`, `repair_non_ac_exclusion_profiles`, `main.py::_async_startup_recovery` / `tests/test_round19_verification.py` (Test 1-3) |
| R19-02 | Bukti Ukur Mesin & Tata Kelola | [MEDIUM] | FIXED-UNIT | Relokasi ke `old usang/spec_lama/rtss_profile_reference_TIDAK_TERVERIFIKASI.cfg`, pembuatan `docs/pengukuran/README.md` (4 header wajib), `tests/test_pengukuran_header.py` |
| R19-03 | Test Suite & Conftest Guard | [MEDIUM] | FIXED-UNIT | `core/gpu_clock_governor.py::_dpm_watchdog_tick`, perluasan `tests/conftest_guard.py` (`DeleteValue`, `CreateKeyEx`, `nice`, `cpu_affinity`, `safe_exec`, `Profiles/`), aktivasi via `tests/__init__.py` / Mutasi Red-to-Green |
| R19-04 | GPU Clock Lock / Manual Mode | [MEDIUM] | FIXED-UNIT | `core/gpu_clock_lock.py::apply_gpu_clock_floor_lock` (guard game aktif `deferred_game_active`, single-click `user_confirmed=True`), `core/__init__.py::_guarded_lock_floor`, `core/gpu_clock_governor.py::lock_gpu_clock_floor` |
| R19-05 | Watchdog DPM Logging / Recorder | [LOW] | FIXED-UNIT | `core/gpu_clock_governor.py::_dpm_watchdog_tick` deduplikasi per sesi (`_DRIFT_LOGGED_IN_GAME`, `_DRIFT_COUNT_IN_GAME`), level standarisasi `WARNING` |
| R19-06 | Memory Policy / Status Game | [LOW] | FIXED-UNIT | `core/memory_policy.py::is_game_actively_running` pemisahan `NoSuchProcess` (cleanup PID mati) vs `AccessDenied` (keep active), optimasi scan nama proses hanya jika `_ACTIVE_BY_NAME` ada |
| R19-07 | UI / Arbiter Summary | [LOW] | FIXED-UNIT | `core/affinity_arbiter.py::get_arbiter_summary` prioritas sentinel/game pin (`GAME: core X-Y`) di atas audio sanctuary |
| R19-08 | Frame Pacer / Parameter Forwarding | [LOW] | FIXED-UNIT | `core/__init__.py::_hardened_apply_hot_pacing` reinjeksi `pid` ke `orig_kwargs['pid']` sehingga engine pacer menerima PID target |
| R19-09 | GPU Telemetry / DXGI Resource | [LOW] | FIXED-UNIT | `core/gpu_telemetry.py::_detect_gpu_info` pemanggilan vtable[2] `Release` pada semua adapter dan IDXGIFactory1 via try/finally |
| R18-04 | Test Suite Tautologis (Reopened) | [MEDIUM] | FIXED-UNIT | Diselesaikan tuntas via R19-03: loop watchdog dipisah ke tick mandiri dan dites terhadap fungsi produksi asli |
| R18-07 | Profil AC Terlambat & Sintesis (Reopened) | [LOW] | FIXED-UNIT | Diselesaikan tuntas via R19-01 (pre-launch filtering ketat) dan R19-02 (pembersihan file karangan) |

---

## 2. Analisis Akar Masalah dan Rincian Remediasi

### [R19-01] Filter Anti-Cheat Selektif dan Migrasi Perbaikan Profil RTSS
- **Akar Masalah**: Penambahan `ensure_ac_exclusion_profiles` di `_polling_launch_and_boost` pada R18-07 mengeksekusi pembuatan profil HookingLevel=0 untuk SEMUA game yang di-launch lewat Library Sokara, termasuk game single-player non-anti-cheat (seperti Cyberpunk 2077). Hal ini mematikan injeksi RTSS pada game biasa sehingga limit FPS dan OSD RTSS tidak berfungsi sama sekali.
- **Remediasi**:
  1. Di `ui/__init__.py::_polling_launch_and_boost`: Menyaring `ac_targets = [x for x in (full_path, proc_name) if x and ac_policy.is_anti_cheat_protected(x)]`. Pemanggilan `ensure_ac_exclusion_profiles` hanya terjadi jika `ac_targets` tidak kosong.
  2. Di `core/rtss_pacer_engine.py::ensure_ac_exclusion_profiles`: Menambahkan pertahanan lapis kedua (defense-in-depth). Setiap target di `extra_executables` divalidasi via `ac_policy.is_anti_cheat_protected(clean_name)`. Jika non-AC, permintaan ditolak dan dicatat di flight recorder dengan event `AC_PROFILE_REJECTED_NON_AC`. Menandai profil buatan Sokara via `settings_store`.
  3. Di `core/pacer_backend.py::apply`: Menghapus pemanggilan redundan `ensure_ac_exclusion_profiles` saat game sudah berjalan, menjamin isolasi penuh saat game AC aktif (R8-01).
  4. Fungsi Migrasi Mandiri `repair_non_ac_exclusion_profiles(profiles_dir)`: Memindai folder `Profiles` RTSS. Jika ditemukan profil non-AC dengan `EnableHooking=0`:
     - Jika ada backup `.bak` milik user yang normal: dipulihkan ke file asli.
     - Jika dibuat oleh Sokara: file dipindahkan ke folder `old usang/rtss_profil_salah/` (Zero File Deletion).
     - Memanggil `UpdateProfiles()` pada `RTSSHooks64.dll` dan mencatat event `AC_PROFILE_REPAIRED`.
  5. Di `main.py::_async_startup_recovery`: Memanggil `repair_non_ac_exclusion_profiles()` secara otomatis saat booting aplikasi.

### [R19-02] Integritas Folder Pengukuran dan Tata Kelola Bukti Host
- **Akar Masalah**: Berkas `docs/pengukuran/rtss_profile_reference.cfg` dibuat secara sintesis tanpa jejak verifikasi langsung pada mesin fisik host, melanggar prinsip keabsahan dokumen audit.
- **Remediasi**:
  1. Berkas dipindahkan ke `old usang/spec_lama/rtss_profile_reference_TIDAK_TERVERIFIKASI.cfg` tanpa penghapusan.
  2. Dibuat panduan tata kelola di `docs/pengukuran/README.md` yang menetapkan 4 baris header wajib untuk setiap file pengukuran host:
     - `Diambil oleh:`
     - `Tanggal:`
     - `Versi software:`
     - `Cara ambil:`
  3. Dibuat unit test penegakan `tests/test_pengukuran_header.py` yang memverifikasi setiap berkas non-README di `docs/pengukuran/` memiliki 4 header wajib tersebut.

### [R19-03] Refaktor Watchdog DPM, Perluasan Conftest Guard, dan Isolasi Mock
- **Akar Masalah**: Pengujian watchdog pada R18 menyalin ulang logika if/else di dalam test tanpa mengeksekusi kode produksi. Pengujian `apply_hot_pacing` menyentuh router dan registry sistem nyata. Guard efek samping belum mencakup `DeleteValue`, `CreateKeyEx`, `nice`, `cpu_affinity`, dan path RTSS.
- **Remediasi**:
  1. Di `core/gpu_clock_governor.py`: Logika evaluasi satu iterasi loop diekstraksi ke fungsi mandiri `_dpm_watchdog_tick(floor_mhz: int, mem_mhz: int) -> bool`. Loop thread latar belakang memanggil fungsi tick ini.
  2. Pengujian `tests/test_round18_verification.py` dan `tests/test_round19_verification.py` memanggil langsung fungsi produksi `_dpm_watchdog_tick` dengan mock state.
  3. Di `tests/conftest_guard.py`: Ditambahkan pencegat sistem untuk:
     - `winreg.DeleteValue` (melempar `RuntimeError` tanpa mock)
     - `winreg.CreateKeyEx` (mode write melempar `RuntimeError` tanpa mock)
     - `psutil.Process.cpu_affinity` (mode set melempar `RuntimeError` tanpa mock)
     - `psutil.Process.nice` (mode set melempar `RuntimeError` tanpa mock)
     - `safe_exec.run` (perintah berbahaya melempar `RuntimeError` tanpa mock)
     - `builtins.open` (menulis ke path non-temp `RivaTuner Statistics Server\Profiles` melempar `RuntimeError` tanpa mock)
  4. Guard diaktifkan otomatis di `tests/__init__.py` untuk mencakup eksekusi per file maupun test runner.

### [R19-04] Kunci Clock Floor Manual Sekali Klik dan Proteksi Game Aktif
- **Akar Masalah**: Panggilan pertama manual `apply_gpu_clock_floor_lock` ditolak oleh governor karena `mode == 'manual'` baru diset di akhir, membutuhkan 2 kali klik. Tidak ada pencegahan jika pengguna menekan tombol saat game sedang berjalan.
- **Remediasi**:
  1. Di awal `core/gpu_clock_lock.py::apply_gpu_clock_floor_lock`: Mengecek `memory_policy.is_game_actively_running()`. Jika aktif, operasi langsung menolak eksekusi dan mengembalikan `{"success": False, "deferred_game_active": True, "message": "Kunci clock GPU hanya bisa diatur sebelum game dimulai."}`.
  2. Menambahkan parameter `user_confirmed: bool = False` pada `core/__init__.py::_guarded_lock_floor` dan `core/gpu_clock_governor.py::lock_gpu_clock_floor`.
  3. Tombol manual meneruskan `user_confirmed=True` sehingga governor mengizinkan penulisan DPM floor lengkap pada klik pertama tanpa bergantung pada state mode sebelumnya.

### [R19-05] Deduplikasi Event Logging Watchdog DPM Saat Game Aktif
- **Akar Masalah**: Watchdog DPM yang berjalan setiap 15 detik mencatat event `CLOCK_FLOOR_DRIFT_DURING_GAME` setiap tick jika terjadi drift saat game aktif, membanjiri ring buffer flight recorder (hingga 240 event/jam) dan menggunakan level `"WARN"` alih-alih `"WARNING"`.
- **Remediasi**:
  1. Ditambahkan flag sesi `_DRIFT_LOGGED_IN_GAME` dan counter akumulasi `_DRIFT_COUNT_IN_GAME` di `core/gpu_clock_governor.py`.
  2. Event `CLOCK_FLOOR_DRIFT_DURING_GAME` hanya dicatat sekali per sesi game.
  3. Level diseragamkan menjadi `"WARNING"`.
  4. Flag di-reset saat monitor dihentikan atau sistem dipulihkan (`stop_dpm_stability_monitor`, `release_gpu_clock_floor`).

### [R19-06] Pemisahan NoSuchProcess vs AccessDenied di Memory Policy
- **Akar Masalah**: `NoSuchProcess` dan `AccessDenied` ditangani bersamaan dalam blok except yang mengembalikan `True`. Akibatnya proses yang baru mati tetap dianggap game aktif. Selain itu `_get_running_process_names()` dipanggil di setiap evaluasi meskipun tidak ada game yang dilacak berdasarkan nama.
- **Remediasi**:
  1. Di `core/memory_policy.py::is_game_actively_running`: Memisahkan penanganan exception. Jika `NoSuchProcess`, PID dimasukkan ke `dead_pids` dan dihapus dari `_ACTIVE_BY_PID`. Jika `AccessDenied`, proses dianggap terproteksi anti-cheat dan tetap dianggap aktif.
  2. `_get_running_process_names()` hanya dipanggil jika `_ACTIVE_BY_NAME` tidak kosong, mengeliminasi pemindaian proses yang membebani thread GUI.

### [R19-07] Tag Affinity di Mini HUD Memprioritaskan Core Game Aktual
- **Akar Masalah**: `get_arbiter_summary()` memeriksa tag statis requester. Saat bermain game dengan sentinel aktif, HUD menampilkan "AUDIO SANCTUARY" karena background audio sanctuary aktif, alih-alih menampilkan alokasi core game.
- **Remediasi**:
  1. Di `core/affinity_arbiter.py::get_arbiter_summary()`: Memindai `_ACTIVE_AFFINITY_STATE` untuk requester game (`sentinel`, `frame_pacer`, `manual`). Jika ada, ringkasan menampilkan core aktual, misalnya `GAME: core 0-13`.
  2. Menghapus referensi requester usang `master_profile`.

### [R19-08] Penerusan PID Target Game ke Frame Pacer
- **Akar Masalah**: Di `core/__init__.py::_hardened_apply_hot_pacing`, argumen `pid` di-`pop` dari `kwargs`, namun `orig_kwargs` dibangun dari sisa `kwargs` sehingga `pid` hilang saat diteruskan ke `_orig_apply_hot_pacing`.
- **Remediasi**:
  1. Menambahkan reinjeksi eksplisit: `if pid_arg is not None: orig_kwargs['pid'] = pid_arg`.
  2. Engine pacer di lapisan bawah menerima PID target yang presisi tanpa harus menebak proses foreground.

### [R19-09] Pelepasan Sumber Daya COM DXGI Adapter dan Factory
- **Akar Masalah**: Pemanggilan enumerasi COM IDXGIFactory1 dan IDXGIAdapter1 di `core/gpu_telemetry.py::_detect_gpu_info` tidak pernah memanggil `Release()` (vtable index 2), menyebabkan kebocoran referensi COM.
- **Remediasi**:
  1. Mendefinisikan struktur `_DXGI_ADAPTER_DESC1`, `_LUID`, dan `_GUID` di tingkat modul.
  2. Menambahkan pemanggilan `Release_proto = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)` di blok `try/finally` untuk setiap pointer adapter setelah pembacaan deskripsi, serta pada pointer factory di akhir loop.

---

## 3. Bukti Pengujian Mutasi (Red-to-Green Proofs)

Pengujian mutasi dilakukan secara deterministik dengan merusak logika guard sementara, memastikan test gagal (RED), kemudian memulihkan logika produksi dan memastikan test lulus (GREEN).

### Mutasi 1: R19-01 Anti-Cheat Guard pada Profil RTSS
- **Kode Termutasi**: Melepas pengecekan `ac_policy.is_anti_cheat_protected(clean_name)` di `core/rtss_pacer_engine.py::ensure_ac_exclusion_profiles`.
- **Output RED**:
```
F
======================================================================
FAIL: test_r19_01_non_ac_game_rejected_from_exclusion_profiles_negative (tests.test_round19_verification.TestRound19Verification.test_r19_01_non_ac_game_rejected_from_exclusion_profiles_negative)
Negative: ensure_ac_exclusion_profiles rejects non-AC executables like cyberpunk2077.exe.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\RDZ\Documents\ProjectAPP\Boost Radeon\tests\test_round19_verification.py", line 83, in test_r19_01_non_ac_game_rejected_from_exclusion_profiles_negative
    self.assertFalse(os.path.isfile(cp_cfg))
AssertionError: True is not false

----------------------------------------------------------------------
Ran 1 test in 0.738s
FAILED (failures=1)
```
- **Output GREEN (Setelah Pemulihan)**:
```
.
----------------------------------------------------------------------
Ran 1 test in 0.630s
OK
```

### Mutasi 2: R19-03 Game Active Guard pada Watchdog DPM
- **Kode Termutasi**: Melepas pengecekan `memory_policy.is_game_actively_running()` di `core/gpu_clock_governor.py::_dpm_watchdog_tick`.
- **Output RED**:
```
F
======================================================================
FAIL: test_r19_03_dpm_watchdog_tick_suppressed_when_game_active_negative (tests.test_round19_verification.TestRound19Verification.test_r19_03_dpm_watchdog_tick_suppressed_when_game_active_negative)
Negative: Real _dpm_watchdog_tick does NOT re-apply registry when game is actively running.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\RDZ\Documents\ProjectAPP\Boost Radeon\tests\test_round19_verification.py", line 151, in test_r19_03_dpm_watchdog_tick_suppressed_when_game_active_negative
    self.assertFalse(result)
AssertionError: True is not false

----------------------------------------------------------------------
Ran 1 test in 0.022s
FAILED (failures=1)
```
- **Output GREEN (Setelah Pemulihan)**:
```
.
----------------------------------------------------------------------
Ran 1 test in 0.021s
OK
```

---

## 4. Verifikasi Master Test Suite

Eksekusi rangkaian pengujian unit dan regresi:
- Rangkaian Uji R19 (`tests/test_round19_verification.py`): 18 tes PASS.
- Rangkaian Uji R18 (`tests/test_round18_verification.py`): 19 tes PASS.
- Rangkaian Uji Pengukuran Header (`tests/test_pengukuran_header.py`): 1 tes PASS.
- Rangkaian Uji R17 (`tests/test_round17_claude_hunt.py`): 21 tes PASS.
- Rangkaian Uji Midgame Profile Switching (`tests/test_midgame_profile_switching.py`): 7 tes PASS.
- Rangkaian Uji RTSS Bundled Engine (`tests/test_rtss_bundled_engine.py`): 6 tes PASS.
- Rangkaian Uji RTSS AC E2E (`tests/test_rtss_ac_e2e.py`): 2 tes PASS.

---

## 5. Kepatuhan Aturan dan Keamanan Sistem (Safety Checklist)

1. **Zero File Deletion**: Tidak ada pemanggilan fungsi penghapusan file (`os.remove`, `rm`, `del`, `shutil.rmtree`) dalam remediasi R19. Berkas referensi tidak terverifikasi dipindahkan ke `old usang/spec_lama/`, dan berkas konfigurasi RTSS yang salah dipindahkan ke `old usang/rtss_profil_salah/`.
2. **Audio Sanctuary Protection**: Seluruh alokasi affinity game dan sentinel tetap menjaga isolasi Cores 14-15 untuk subsistem audio Windows (`audiodg.exe`).
3. **Registry and Process Shielding**: Penulisan registri dan modifikasi proses di dalam test suite sepenuhnya dicegat oleh `tests/conftest_guard.py` dan diwajibkan menggunakan mock.
4. **Bebas Emoticon/Emoji**: Antarmuka pengguna, log mesin, kode program, dan laporan teknis 100% mematuhi aturan penulisan profesional tanpa emoji.
