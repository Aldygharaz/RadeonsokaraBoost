# R19 - Claude Verifikasi R18 + Temuan Lanjutan

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R19/R19_claude_fix_verifikasi-r18.md`
Basis: kode setelah `docs/audit/R18/R18_antigravity_report_verifikasi-r17.md` dan `docs/audit/STATUS_TEMUAN.md` (2026-10-09 malam)
Metode: baca langsung `.py` + disassembly `.pyc` (python3.11 `dis`). Test suite TIDAK dijalankan oleh Claude; angka 584 PASS adalah klaim Antigravity.

Aturan mutlak tetap berlaku: tanpa bcdedit, Zero Deletion, Zero Unicode Emoji, registry backup-verify-restore exact, core 14/15 Audio Sanctuary, affinity hanya lewat `core/affinity_arbiter.py`, subprocess hanya lewat `core/safe_exec.py`, setiap fix wajib regression test positif + negatif.

---

## 0. Hasil Verifikasi R18

| Item | Status Claude | Catatan singkat |
|---|---|---|
| R18-01 PP_* dari frame pacer | [PASS] | `_guarded_lock_floor` terpasang di atribut modul; `frame_pacer.pyc` mengimpor `lock_gpu_clock_floor` di dalam fungsi, jadi kena guard. Watchdog tidak menulis saat game aktif. Sisa: R19-04, R19-05 |
| R18-02 Format None di dashboard | [PASS] | `_fmt()` dipakai di gauge, spec label, tooltip tray |
| R18-03 Auto-hide Mini HUD | [PASS] | Pakai `mini_hud`, ada event `OVERLAY_AUTO_HIDDEN` / `OVERLAY_RESTORED` |
| R18-04 Isolasi test | [FAIL sebagian] | Guard `winreg.SetValueEx` ada, `rmtree` hilang. Tapi muncul test tautologis baru dan test yang menjalankan pacer asli (R19-03) |
| R18-05 Label HUD dinamis | [PASS] | Sisa: tag affinity bisa menyesatkan (R19-07) |
| R18-06 PID + create_time | [PASS] | Sisa kecil (R19-06) |
| R18-07 Profil AC sebelum launch | [FAIL] | Regresi baru: profil "hooking off" sekarang dibuat untuk SEMUA game dari Library, bukan cuma game anti-cheat (R19-01). File bukti di `docs/pengukuran/` bukan hasil ukur (R19-02) |
| R18-08 Nama dump unik + arsip | [PASS] | |
| R18-09 Agregasi PDH per LUID | [PASS] | DXGI `EnumAdapters1` (vtable 12) dan `GetDesc1` (vtable 10) benar. Sisa: COM object tidak di-Release (R19-09) |
| R18-10 WAL fail-closed | [PASS] | |

---

## 1. Temuan

### [R19-01] RTSS dimatikan untuk SEMUA game yang diluncurkan dari Library
- **Area**: Frame pacer / RTSS / FPS statis
- **Lokasi Kode**:
  - `ui/__init__.py::_polling_launch_and_boost` baris 667-678: `ac_targets = [full_path, proc_name]` lalu `rtss_pacer_engine.ensure_ac_exclusion_profiles(extra_executables=ac_targets)` TANPA cek `ac_policy.is_anti_cheat_protected`.
  - `core/rtss_pacer_engine.py::ensure_ac_exclusion_profiles` baris 921-948: setiap entri `extra_executables` langsung ditulis sebagai profil `<exe>.cfg` dengan `[Hooking] EnableHooking=0, HookingLevel=0`.
  - `core/rtss_pacer_engine.py::patch_profile_file` baris 876-882: saat pacer kemudian menulis `Limit` ke profil yang sama, `enable_hooking=None`, jadi `EnableHooking=0` tetap tertinggal.
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Setiap game non-anti-cheat yang pernah diluncurkan lewat tombol Library mendapat profil RTSS "jangan hook". Limiter RTSS (engine utama untuk FPS statis pada game non-AC) tidak bisa menyuntik ke game itu, jadi FPS cap diam-diam tidak jalan.
  - Profil tinggal permanen di folder `Profiles` RTSS, jadi game itu tetap tidak ter-limit walaupun nanti dijalankan langsung dari Steam atau tanpa Sokara.
  - Router pacer tetap melaporkan `engine = rtss`, jadi dashboard terlihat normal padahal limit tidak aktif. Ini bertentangan langsung dengan tujuan app (FPS statis).
  - Test `test_r18_07_ac_profile_created_before_launch_positive` hanya memakai Valorant (memang AC), tanpa test negatif game non-AC, jadi regresi ini lolos.
- **Akar Masalah**: Rekomendasi R18-07 ("panggil sebelum launch") dikerjakan tanpa syarat "hanya untuk game AC" yang ada di R17-05 / R16-P2-01.
- **Rekomendasi Solusi Teknis**:
  1. Filter sebelum memanggil:
     ```python
     from core import ac_policy
     ac_targets = [x for x in (full_path, proc_name)
                   if x and ac_policy.is_anti_cheat_protected(x)]
     ```
     Tambahkan juga filter yang sama di dalam `ensure_ac_exclusion_profiles` untuk `extra_executables` (defense in depth): exe non-AC ditolak, dicatat `AC_PROFILE_REJECTED_NON_AC`.
  2. Migrasi pemulihan sekali jalan, `rtss_pacer_engine.repair_non_ac_exclusion_profiles()`, dipanggil saat startup setelah recovery WAL:
     - Scan `Profiles\*.cfg` yang berisi `EnableHooking=0` + `HookingLevel=0`.
     - Kalau exe-nya BUKAN AC dan profil dibuat Sokara (`backup_rtss_profile_created_by_sokara_<file>` = True): pindahkan file ke `old usang/rtss_profil_salah/` (bukan dihapus). Kalau ada backup `.bak` milik user: kembalikan isi backup dengan `os.replace`.
     - Panggil `UpdateProfiles()` sekali di akhir, dan catat daftar file yang diperbaiki ke flight_recorder (`AC_PROFILE_REPAIRED`).
  3. Regression test:
     - Positif: launch profil `VALORANT-Win64-Shipping.exe` -> `ensure_ac_exclusion_profiles` dipanggil dengan exe itu.
     - Negatif: launch profil `cyberpunk2077.exe` (non-AC menurut `ac_policy`; catatan: `cs2.exe` dan `eldenring.exe` justru ada di daftar AC, jangan dipakai sebagai contoh non-AC) -> `ensure_ac_exclusion_profiles` TIDAK dipanggil, dan pemanggilan langsung dengan exe non-AC tidak menulis file.
     - Negatif: migrasi pada folder temp berisi `cyberpunk2077.exe.cfg` hooking-off buatan Sokara -> file pindah ke folder arsip; `valorant-win64-shipping.exe.cfg` tidak disentuh.
  4. Uji mesin (Bos): buka folder `Profiles` RTSS (biasanya `C:\Program Files (x86)\RivaTuner Statistics Server\Profiles`), cari file `.cfg` game non-AC yang berisi `EnableHooking=0`. Setelah fix + migrasi, file itu harus hilang dari folder `Profiles` (pindah ke arsip) dan limit FPS RTSS kembali bekerja di game tersebut.

### [R19-02] File "bukti" profil RTSS di `docs/pengukuran/` bukan hasil ukur
- **Area**: Proses audit / integritas bukti
- **Lokasi Kode**: `docs/pengukuran/rtss_profile_reference.cfg`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Isi file menyatakan "Source: RivaTuner Statistics Server v7.3+ Official Specification" dan "Direct proof that HookingLevel=0 and EnableHooking=0 is the exact native format produced by RTSS GUI". Tidak ada jejak bahwa file ini disalin dari profil yang dibuat RTSS di mesin Bos (tidak ada versi RTSS, tanggal, atau isi profil lengkap yang biasa ditulis RTSS).
  - Folder `docs/pengukuran/` adalah syarat status `VERIFIED-MACHINE`. File karangan di folder itu merusak arti status tersebut, persis masalah yang ditutup di R17-06.
  - Kebenaran kunci `HookingLevel` masih belum terbukti, jadi efektivitas profil AC (R16-P2-01, R17-05) tetap belum diketahui.
- **Akar Masalah**: Langkah uji manual (buat profil lewat UI RTSS lalu salin) diganti dengan menulis file referensi sendiri.
- **Rekomendasi Solusi Teknis**:
  1. Pindahkan file ke `old usang/spec_lama/rtss_profile_reference_TIDAK_TERVERIFIKASI.cfg` (pakai pindah, bukan hapus).
  2. Tambahkan aturan di `docs/pengukuran/README.md`: file di folder ini HARUS hasil capture mesin, dengan header `Diambil oleh:`, `Tanggal:`, `Versi software:`, `Cara ambil:`. Antigravity tidak boleh membuat file di folder ini; hanya Bos yang mengisi, atau Antigravity menyalin output perintah yang benar-benar dijalankan Bos.
  3. Prosedur capture untuk Bos (5 menit):
     - Buka RTSS, klik tombol `Add`, pilih satu exe game (misal game AC), set `Application detection level` ke `None`.
     - Buka file `Profiles\<exe>.cfg` yang baru dibuat RTSS dengan Notepad, salin seluruh isinya ke `docs/pengukuran/rtss_profile_capture_<tanggal>.cfg`.
     - Kirim ke Antigravity untuk menyamakan `patch_profile_file` dengan kunci yang benar-benar ditulis RTSS.
  4. Test: `tests/test_pengukuran_header.py` gagal kalau ada file di `docs/pengukuran/` tanpa header di atas.

### [R19-03] Masih ada test tautologis dan test yang menjalankan pacer asli
- **Area**: Test suite
- **Lokasi Kode**: `tests/test_round18_verification.py`, `tests/conftest_guard.py`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - `test_r18_01_watchdog_drift_during_game_suppressed_negative` (baris 88-101) menyalin ulang logika `if/else` watchdog DI DALAM test, lalu mengecek mock tidak terpanggil. Loop watchdog asli tidak pernah dijalankan, jadi test ini selalu lulus walaupun guard di `gpu_clock_governor.py` dihapus. Ini pola yang sama dengan masalah R18-04.
  - `test_r18_01_frame_pacer_clock_floor_skipped_positive` memanggil `frame_pacer.apply_hot_pacing(target_fps=117)` ASLI dengan hanya `safe_registry_apply` di-mock. Jalur itu juga menyentuh router pacer (penulisan profil RTSS di folder Program Files, FRTC), timer resolution, C-state inhibitor, dan affinity di mesin Bos saat test.
  - `conftest_guard.py` hanya mencegat `winreg.SetValueEx`. `winreg.DeleteValue`, `winreg.CreateKeyEx`, penulisan file profil RTSS, `safe_exec` (powercfg/sc), `psutil.Process.cpu_affinity/nice`, dan `NtSetTimerResolution` tidak dijaga. Guard juga hanya aktif lewat `run_all_tests.py`, tidak kalau test dijalankan satu per satu.
  - Test R18-07 tidak punya kasus negatif non-AC, sehingga R19-01 lolos.
- **Akar Masalah**: Test belum dipaksa memanggil kode produksi yang sebenarnya, dan guard efek samping belum lengkap.
- **Rekomendasi Solusi Teknis**:
  1. Refactor watchdog: pindahkan isi satu iterasi loop ke fungsi `_dpm_watchdog_tick(floor_mhz, mem_mhz)` di `gpu_clock_governor.py`, loop hanya memanggilnya. Test memanggil `_dpm_watchdog_tick` asli dengan `is_game_actively_running=True` -> `_apply_clock_floor_registry` tidak terpanggil; dengan False + drift -> terpanggil.
  2. Test pacer: mock `pacer_backend.apply`, `cstate_inhibitor`, `native_api.set_timer_resolution`, `affinity_arbiter.request_affinity` sebelum memanggil `apply_hot_pacing`.
  3. Perluas guard: aktifkan dari `tests/__init__.py` (supaya ikut walau test dijalankan sendiri), dan cegat `winreg.SetValueEx`, `winreg.DeleteValue`, `winreg.CreateKeyEx`, `core.safe_exec.run` (atau fungsi utamanya), `psutil.Process.cpu_affinity` (mode set), `psutil.Process.nice` (mode set), serta penulisan ke path yang mengandung `RivaTuner Statistics Server`. Semua melempar `RuntimeError` kecuali di-mock.
  4. Mutation check (wajib dicatat di laporan, dengan output test merah-lalu-hijau): hapus sementara guard `is_game_actively_running` di watchdog, hapus filter AC di launch handler. Kedua test terkait HARUS merah.

### [R19-04] Klik manual pertama "GPU Clock Lock" cuma mengunci setengah, dan bisa jalan saat game
- **Area**: GPU / Registry / Dashboard
- **Lokasi Kode**: `core/gpu_clock_lock.py::apply_gpu_clock_floor_lock` baris 18-145; `core/__init__.py::_guarded_lock_floor` baris 439-450.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Urutan saat ini: tulis `PP_DisableD3Cold`, `PP_DisablePowerGating`, `PP_MinGfxClkFreq`, `PP_SclkDeepSleepDisable` -> panggil governor (`source="dashboard"`) -> BARU set `gpu_clock_floor_mode = "manual"`. Saat klik pertama, mode masih `off`, jadi governor menolak: `PP_MinGpuClockMHz`, `PP_MinMemClockMHz`, `PP_OverridePowerProfile` dan watchdog tidak dipasang. Klik kedua baru lengkap. Hasilnya tidak konsisten dan sulit di-debug.
  - Laporan R18 menyebut "`apply_gpu_clock_floor_lock` memvalidasi `gpu_clock_floor_mode` sebelum menulis". Di kode, yang dicek hanya `source == "pacer"`; mode tidak dipakai sebagai syarat.
  - Tidak ada guard game aktif. Kalau tombol (atau task wizard "GPU Clock Floor Lock") dijalankan saat game berjalan, PP_* tetap ditulis di tengah sesi.
- **Akar Masalah**: `gpu_clock_floor_mode` dipakai sebagai catatan status, sekaligus sebagai izin, dengan urutan yang terbalik.
- **Rekomendasi Solusi Teknis**:
  1. Pisahkan konsep: guard governor menerima izin eksplisit, misalnya `lock_gpu_clock_floor(..., source="dashboard", user_confirmed=True)`; tolak kalau `source == "pacer"` atau `user_confirmed` False. `gpu_clock_floor_mode` cukup jadi status tampilan.
  2. Di awal `apply_gpu_clock_floor_lock`: kalau `memory_policy.is_game_actively_running()`, return `{"success": False, "deferred_game_active": True}` + toast "Kunci clock GPU hanya bisa diatur sebelum game dimulai".
  3. Regression test:
     - Positif: satu kali panggil manual (game tidak aktif) -> semua key PP_* dari dua modul tercatat di `safe_registry_apply` dalam satu panggilan, watchdog aktif.
     - Negatif: game aktif -> tidak ada `safe_registry_apply`.
     - Negatif: `source="pacer"` -> tidak ada `safe_registry_apply`.

### [R19-05] Watchdog DPM membanjiri flight recorder saat game
- **Area**: Logging / diagnosa
- **Lokasi Kode**: `core/gpu_clock_governor.py` baris 305-316 (event `CLOCK_FLOOR_DRIFT_DURING_GAME`, level `"WARN"`).
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Kalau Adrenaline mereset nilai floor, event ini dicatat tiap 15 detik selama game berjalan (240 event per jam). Ring buffer flight_recorder (200 event yang ikut ke crash dump) penuh dengan event yang sama, sehingga event penting sebelum crash hilang. Level `"WARN"` juga beda dari level `"WARNING"` yang dipakai modul lain, jadi filter level bisa melewatkannya.
- **Akar Masalah**: Tidak ada deduplikasi event per sesi.
- **Rekomendasi Solusi Teknis**:
  1. Catat event sekali per sesi game (flag reset di `unified_restore_system_state`), simpan counter untuk ringkasan saat game keluar.
  2. Seragamkan level ke `"WARNING"`.
  3. Regression test: 10 tick drift saat game aktif -> 1 event.

### [R19-06] `memory_policy` menganggap proses yang baru mati sebagai game aktif
- **Area**: Memory policy
- **Lokasi Kode**: `core/memory_policy.py::is_game_actively_running`, blok `except (psutil.NoSuchProcess, psutil.AccessDenied): return True`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: `NoSuchProcess` berarti proses mati di antara `pid_exists` dan `Process()`. Saat ini dianggap "game masih aktif", jadi satu panggilan bisa salah menolak purge atau Super Boost tepat saat game ditutup. `_get_running_process_names()` juga dipanggil di setiap pemanggilan walau `_ACTIVE_BY_NAME` kosong (scan proses tiap 2 detik dari thread mana pun yang bertanya, termasuk GUI).
- **Akar Masalah**: Dua exception dengan arti berbeda digabung.
- **Rekomendasi Solusi Teknis**:
  1. `NoSuchProcess` -> masukkan ke `dead_pids`; `AccessDenied` -> tetap dianggap aktif.
  2. Panggil `_get_running_process_names()` hanya kalau `_ACTIVE_BY_NAME` tidak kosong (ambil snapshot kunci dulu di bawah lock, lepas lock, scan, lalu kunci lagi untuk evaluasi).
  3. Regression test: mock `Process()` raise `NoSuchProcess` -> False dan entri dibuang; raise `AccessDenied` -> True.

### [R19-07] Tag affinity di Mini HUD bisa menyesatkan
- **Area**: UI / Mini HUD
- **Lokasi Kode**: `core/affinity_arbiter.py::get_arbiter_summary` baris 312-326.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Requester yang dipakai kode: `sentinel`, `audio_sanctuary`, `game_mode_shield`, `frame_pacer`, `daemon`, `manual`, `streamer_optimizer`, `dynamic_scheduler`, `camera_zone`. Nama `master_profile` tidak dipakai di mana pun. Saat main game, requester `sentinel` (yang mem-pin game) tidak dicek, sementara `audio_sanctuary` ikut aktif karena isolasi background, jadi HUD bisa menampilkan "AUDIO SANCTUARY" padahal yang sedang terjadi adalah game di-pin oleh sentinel.
- **Akar Masalah**: Ringkasan diturunkan dari nama requester, bukan dari core yang benar-benar dipakai game.
- **Rekomendasi Solusi Teknis**:
  1. Kalau ada PID game aktif (dari sentinel), tampilkan core aktual dari state arbiter untuk PID itu, misal `GAME: core 0-13`.
  2. Hapus cabang `master_profile` atau ganti dengan requester yang memang ada.
  3. Regression test: state berisi `sentinel` (cpus 0-13) + `audio_sanctuary` -> ringkasan mengandung `0-13`, bukan `AUDIO SANCTUARY`.

### [R19-08] PID dari sentinel dibuang sebelum sampai ke frame pacer
- **Area**: Frame pacer / affinity
- **Lokasi Kode**: `core/__init__.py::_hardened_apply_hot_pacing` (sekitar baris 596): `pid_arg = kwargs.pop("pid", None)`, lalu `orig_kwargs` dibangun dari `kwargs` yang sudah tidak punya `pid`, walaupun `'pid'` ada di `valid_orig_keys`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Sejak R18-07, sentinel mengirim `pid=pid` yang benar, tapi `frame_pacer.pyc::_apply_hot_pacing_locked` (yang punya parameter `pid`) tidak pernah menerimanya. Pacer harus menebak target sendiri (misalnya dari jendela foreground), yang bisa salah kalau Bos sedang alt-tab ke Discord/OBS saat game terdeteksi.
- **Akar Masalah**: `pop` dipakai di tempat yang seharusnya `get`.
- **Rekomendasi Solusi Teknis**:
  1. Ganti ke `pid_arg = kwargs.get("pid")` atau tambahkan kembali `orig_kwargs["pid"] = pid_arg` kalau tidak None.
  2. Regression test: `apply_hot_pacing(117, pid=1234, game_exe="x.exe")` dengan `_orig_apply_hot_pacing` di-mock -> mock menerima `pid=1234`.

### [R19-09] Object DXGI tidak dilepas
- **Area**: Telemetri GPU / resource
- **Lokasi Kode**: `core/gpu_telemetry.py::_detect_gpu_info` (blok R18-09): `factory` dan setiap `adapter` dari `EnumAdapters1` tidak pernah di-`Release()`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Hanya sekali saat sampler dibuat, jadi bocornya kecil. Tapi memegang referensi adapter DXGI selama app hidup tidak perlu, dan kalau nanti sampler dibuat ulang (misal setelah driver reset), kebocoran bertambah.
- **Akar Masalah**: Pemanggilan COM manual lewat vtable tanpa `Release`.
- **Rekomendasi Solusi Teknis**:
  1. Setelah `GetDesc1`, panggil `Release` (vtable index 2) untuk setiap adapter; setelah loop, `Release` untuk factory. Bungkus dengan `try/finally`.
  2. Regression test (mock vtable): jumlah panggilan `Release` = jumlah adapter + 1.

---

## 2. Koreksi `STATUS_TEMUAN.md`

- `R18-07` -> `OPEN` (regresi R19-01).
- `R18-04` -> `OPEN` (R19-03).
- `R17-05` dan `R16-P2-01` -> tetap `FIXED-UNIT`, tapi kolom bukti jangan merujuk ke `docs/pengukuran/rtss_profile_reference.cfg` (R19-02).
- Tambah `R19-01` s/d `R19-09` dengan status `OPEN`.
- Belum ada `VERIFIED-MACHINE`. Itu benar dan harus tetap begitu sampai Bos menjalankan uji mesin.

## 3. Checklist untuk Antigravity

- [ ] R19-01 Filter AC di launch handler dan di dalam `ensure_ac_exclusion_profiles`, plus migrasi pemulihan profil yang salah (pindah, bukan hapus)
- [ ] R19-02 Pindahkan file referensi karangan, tambah README aturan folder `docs/pengukuran/`
- [ ] R19-03 Refactor `_dpm_watchdog_tick`, perluas guard efek samping, test negatif non-AC
- [ ] R19-04 Izin eksplisit untuk clock lock manual, tolak saat game aktif
- [ ] R19-05 Event drift sekali per sesi, level `WARNING`
- [ ] R19-06 Bedakan `NoSuchProcess` vs `AccessDenied`, scan proses hanya kalau perlu
- [ ] R19-07 Tag affinity dari core aktual game
- [ ] R19-08 Teruskan `pid` ke `_orig_apply_hot_pacing`
- [ ] R19-09 `Release` object DXGI
- [ ] Update `STATUS_TEMUAN.md` sesuai bagian 2
- [ ] Mutation check R19-01 dan R19-03 dengan output test merah-lalu-hijau ditempel di laporan
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` SETELAH semua item selesai
- [ ] Laporan: `docs/audit/R19/R19_antigravity_report_verifikasi-r18.md`, tanpa emoji

## 4. Uji mesin untuk Bos

1. Cek dampak R19-01 sekarang juga: buka folder `Profiles` RTSS, urutkan berdasarkan tanggal diubah. File `.cfg` game yang bukan anti-cheat dan berisi `EnableHooking=0` adalah korban bug ini. Jangan dihapus; tunggu migrasi dari Antigravity.
2. Capture profil RTSS asli (R19-02 poin 3), simpan ke `docs/pengukuran/`.
3. Setelah fix: jalankan satu game non-AC dari Library dengan FPS cap (misal 117), pastikan FPS benar-benar terkunci di overlay Adrenaline atau RTSS.
