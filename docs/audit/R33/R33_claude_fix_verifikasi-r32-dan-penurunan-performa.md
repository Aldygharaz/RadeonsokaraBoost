# R33 - Verifikasi R32, Diagnosis Penurunan Performa PC, dan Bug Hunt Lanjutan

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R33/R33_claude_fix_verifikasi-r32-dan-penurunan-performa.md`
Basis: kode setelah `docs/audit/R32/R32_antigravity_report_verifikasi-r31-dan-optimasi-test.md` (core 22:24, tests 22:33-22:48, build `dist/RadeonBoost.exe` 2026-10-16 22:50), di-diff terhadap salinan sebelum R32.
Data mesin: `flight_recorder_20261016_221710.json` (sesi 18:46-22:17), `sessions/session_20261016_*.json`, `settings.json`, `fault.log`, `scratch/test_timing/last_run.json`.
Metode: diff `.py`, bongkar `.pyc` (marshal/dis), baca data mesin, dan data pengukuran sandbox R32. Test suite TIDAK dijalankan oleh Claude; angka 754 test / 25,38 detik berasal dari `last_run.json` di mesin Bos.

---

## 0. Ringkasan

| Hal | Hasil |
|---|---|
| R32 (guard subprocess, restore tanpa backup, optimasi test) | Inti beres. Test 754, 0 gagal, full 25,4 detik, quick 11,5 detik. Ada beberapa sisa (lihat bagian 1) |
| Penyebab paling mungkin PC terasa turun kemarin | Test suite versi sebelum R32 menulis power plan Bos ke **CPMINCORES 5%** dan **PROCTHROTTLEMIN 5%** setiap kali dijalankan. Test R31 dijalankan sore hari sebelum Bos main, dan aplikasi tidak memperbaikinya selama sesi BF6. Sumbernya sudah ditutup di R32 |
| Temuan baru | 3 HIGH, 4 MEDIUM, 4 LOW |
| Yang paling penting dikerjakan | R33-01 (guard test masih bolong dan pelanggaran yang diblokir tidak terlihat), R33-02 (preset manual masih bisa membuka handle ke game anti-cheat), R33-03 (preset AAA menjadikan `audiodg.exe` sebagai "game" dan menembus Audio Sanctuary) |
| Yang positif | 0 crash, 0 `ACCESS_DENIED` ke `bf6.exe`, AC-Safe Mode aktif di kedua sesi, `RELEASE_ALL` tidak berpasangan lagi, exit bersih (journal `dirty: false`), semua jalur `bcdedit` sudah dinetralkan |

---

## 1. Verifikasi R32

| Item | Status Claude | Catatan |
|---|---|---|
| R32-01 Guard `subprocess.Popen` | [PASS, catatan] | Biner berbahaya diblokir dan test rollback sudah mem-mock `run_silent`. Masih ada celah, dan blokir bisa "tertelan" tanpa ketahuan (R33-01) |
| R32-02 Restore core parking / WerSvc tanpa backup | [PASS, catatan] | Restore dilewati kalau ketiga key kosong dan key dibersihkan setelah restore. Masih bisa mengarang nilai 5/100/5 kalau backup hanya sebagian, dan backup dihapus walaupun `powercfg` gagal (R33-04) |
| T1 Runner bertiming | [PASS] | `last_run.json` 22:49:32: 754 test, wall 25,38 detik, total waktu test 89,9 detik |
| T2 Subprocess | [PASS] | Sama dengan R32-01 |
| T3 `fsync` no-op | [PASS, kurang] | 4 test ketahanan crash (`test_atomic_save_crash_safety`, `test_persistence_corruption`, `test_journal_resilience`, `test_crash_recovery`) belum memasang `SOKARA_TEST_DURABLE_IO=1` |
| T4 Scan proses palsu | [PASS, kurang] | Daftar test yang butuh scan nyata tidak ditulis di laporan |
| T5 Sleep di test lambat | [PARSIAL] | `midgame` 1,53 detik, `dashboard_pacer_harmony` 2,88 detik (target 0,3 detik) |
| T6 Thread bocor | [PARSIAL] | setUp/tearDown ditambah di 3 modul, tapi pencatat `[LEAK]` per modul tidak dibuat |
| T7 Indeks kode bersama | [PASS] | |
| T8 MainWindow dipakai ulang | [PASS] | |
| T9 Runner paralel | [PASS, catatan] | Output worker dibaca berurutan dan worker jalan di prioritas normal (R33-08). Test masih menulis ke `core/` (R33-06) |
| T10 `--quick` | [PASS, kurang] | Aturan "selama kerja `--quick`, sebelum build full" belum ditambahkan ke `AGENTS.md` |
| Jumlah test | [PASS] | 754 (naik dari 733), 0 gagal, 0 error |
| Urutan build | [PASS] | Full suite 22:49:32, build 22:50:38 |
| `settings.json` tidak berubah | [FAIL] | `settings.json` dan `.bak` ditulis pukul **22:43:33**, saat aplikasi sudah tertutup (exit 22:17:10) dan di tengah sesi test R32. Laporan menyatakan tidak berubah (R33-06) |
| Diagnosis performa versi Antigravity | [SEBAGIAN BENAR] | Mekanismenya benar dan cocok dengan pengukuran sandbox R32 (4 kali per run). Tapi kejadiannya **sebelum** sesi main, bukan "pasca-sesi". Remediasi `powercfg` 100/100/100 ditulis langsung ke PC tanpa mencatat nilai asli (R33-11) |

---

## 2. Diagnosis Penurunan Performa PC (16 Oktober)

### 2.1 Kronologi

| Waktu | Kejadian | Sumber |
|---|---|---|
| sekitar 17:16-18:04 | Antigravity mengerjakan R31 dan menjalankan test suite (guard R32 belum ada), lalu build 18:04 | mtime file R31, build |
| (setiap run test) | `powercfg -setacvalueindex scheme_current sub_processor CPMINCORES 5`, `CPMAXCORES 100`, `PROCTHROTTLEMIN 5`, `-setactive` masing-masing 4 kali, plus `sc config WerSvc start= demand` dan `sc start WerSvc` 6 kali | Pengukuran sandbox R32 (`timing4.json`) |
| 18:46:54 | Aplikasi start | flight recorder |
| 18:47:16 | Preset AAA dijalankan. Target yang terpilih `audiodg.exe` (R33-03): SAM, Async, MMCSS, DWM ditulis, standby di-purge, SysMain/WSearch/Spooler/wuauserv di-stop | flight recorder + bongkar pyc |
| 18:48:20 | BF6 terdeteksi, AC-Safe Mode aktif | flight recorder |
| 19:52:38 | BF6 ditutup, sistem dipulihkan | flight recorder |
| 19:52:39 | Preset AAA lagi (target `audiodg.exe` lagi) | flight recorder |
| 19:53:03 - 22:15:14 | Sesi BF6 kedua (142 menit) | session JSON |
| 22:17:10 | Aplikasi keluar bersih | journal |
| 22:24 - 22:50 | Antigravity mengerjakan R32. `settings.json` ditulis 22:43:33, build 22:50:38, lalu remediasi `powercfg` langsung di PC | mtime, laporan R32 |

Tidak ada file proyek yang berubah antara 18:05 dan 22:15. Jadi malam itu Antigravity kemungkinan besar **tidak** menjalankan test atau build saat Bos main.

### 2.2 Daftar dugaan dan vonis

| No | Dugaan | Bukti | Vonis |
|---|---|---|---|
| 1 | Power plan diturunkan oleh test suite (core parking aktif, minimum clock 5%) | Sandbox: 4 kali per run. Test R31 jalan sore hari. Tidak ada key `backup_powercfg_*` di `settings.json`, artinya aplikasi tidak pernah menjalankan unpark selama sesi itu, jadi tidak ada yang mengembalikan nilainya | **Paling mungkin**. Core parking di Ryzen 3700X bisa membuat frametime naik turun saat core harus "dibangunkan". Besar efeknya tidak bisa diukur dari log karena nilai sebelum remediasi tidak dicatat. Sumbernya sudah ditutup di R32, sisa celahnya di R33-01 |
| 2 | Antigravity menjalankan test/build saat Bos main | mtime: tidak ada aktivitas 18:05-22:15 | Bukan penyebab malam itu. Tapi runner sekarang memakai 6 proses prioritas normal, jadi berat kalau dijalankan saat main (R33-08) |
| 3 | Preset AAA: purge standby + stop SysMain/WSearch/Spooler/wuauserv sebelum game | 18:47:16 dan 19:52:39 | Membuat loading awal lebih lama. Layanan dipulihkan saat game ditutup (backup saat ini menunjukkan semua `running`), jadi efeknya tidak bertahan. Ada risiko layanan tidak pernah dinyalakan lagi (R33-05) |
| 4 | `audiodg.exe` dipindah ke core 0-13 | Log 2 kali | Efeknya ke audio/voice (RNNoise), bukan ke FPS (R33-03) |
| 5 | "RAM Freed 1,15 GB / 2,5 GB" | Session JSON | **Bukan** bukti RAM dikuras. Angka itu hanya selisih RAM saat game mulai dikurangi RAM setelah game ditutup (R33-10) |
| 6 | Tweak registry memori/SAM | Backup sama dengan nilai tweak | Efek performa kecil. Masalahnya ada di integritas restore (R33-07) |
| 7 | Crash, anti-cheat, deadlock | 0 crash, 0 `ACCESS_DENIED`, `fault.log` hanya warning Qt | Tidak |

### 2.3 Yang perlu Bos cek sekali (hanya membaca, tidak mengubah apa pun)

Buka Command Prompt biasa, lalu jalankan:

```
powercfg /getactivescheme
powercfg /q scheme_current sub_processor CPMINCORES
powercfg /q scheme_current sub_processor PROCTHROTTLEMIN
sc query SysMain
sc query WSearch
```

- Lihat baris `Current AC Power Setting Index`. `0x00000064` artinya 100% (normal untuk plan High Performance). Kalau masih `0x00000005`, berarti power plan masih turun; kirim hasilnya ke Claude.
- `SysMain` dan `WSearch` harus `RUNNING`.
- Jangan pakai `powercfg -restoredefaultschemes`: perintah itu menghapus plan "AMD Ryzen High Performance" yang dipasang driver chipset.

---

## 3. Temuan (urut dari yang paling penting)

### [R33-01] Guard test masih bolong, dan blokir yang terjadi bisa tertelan tanpa ketahuan
- **Area**: Test harness (keamanan PC Bos saat test)
- **Lokasi Kode**: `tests/conftest_guard.py` bagian 3; `core/safe_exec.py::run_silent` (blok `except Exception` yang mengembalikan `returncode=-1`); `tests/run_all_tests.py`
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Jenis masalah inilah yang menurunkan power plan Bos kemarin. Guard R32 sudah memblokir `powercfg`/`sc`/`net`/`reg` lewat `Popen`, tapi:
  - (a) `RuntimeError` dari guard `Popen` ditangkap oleh `run_silent` lalu dikembalikan sebagai `returncode=-1`. Kalau ada modul yang memegang referensi `run_silent` asli (misalnya `from core.safe_exec import run_silent` sebelum guard terpasang), perintah memang tidak jalan, tapi test tetap hijau. Tidak ada yang tahu ada kode yang mencoba mengubah PC.
  - (b) `["cmd", "/c", "powercfg", ...]`, `os.system(...)`, dan `os.startfile(...)` tidak diperiksa sama sekali.
  - (c) Test bisa menghapus variabel isolasi (lihat R33-06), sehingga jalur fallback produksi aktif lagi.
- **Akar Masalah**: Guard hanya melempar exception. Tidak ada catatan pusat yang dicek runner, dan pemeriksaan hanya melihat `argv[0]`.
- **Rekomendasi Solusi Teknis**:
  1. Di `conftest_guard.py`, setiap blokir dicatat dulu sebelum melempar exception:
     ```python
     BLOCKED_ATTEMPTS = []
     _EXPECT_BLOCK = [0]

     def _record_block(kind, argv):
         if _EXPECT_BLOCK[0] == 0:
             BLOCKED_ATTEMPTS.append({"kind": kind, "argv": [str(a) for a in list(argv)[:6]]})

     class expect_block:
         """Dipakai HANYA oleh test yang memang menguji guard."""
         def __enter__(self): _EXPECT_BLOCK[0] += 1
         def __exit__(self, *a): _EXPECT_BLOCK[0] -= 1
     ```
  2. Pemeriksaan `Popen` melihat semua token, bukan hanya `argv[0]`:
     ```python
     tokens = [os.path.basename(str(t)).lower().replace(".exe", "") for t in argv]
     blocked = tokens[0] in _BLOCKED_SUBPROCESS or (
         tokens[0] in ("cmd",) and any(t in _BLOCKED_SUBPROCESS for t in tokens[1:]))
     ```
  3. Pasang guard yang sama untuk `os.system` dan `os.startfile` (keduanya melempar `RuntimeError` di mode test kecuali di-mock).
  4. `run_all_tests.py` (serial dan worker): setelah suite selesai, kalau `conftest_guard.BLOCKED_ATTEMPTS` tidak kosong, hitung sebagai error dan cetak daftarnya (`[GUARD] N percobaan mutasi host diblokir: ...`). Worker menulis daftar ini ke JSON hasilnya.
  5. `test_harness_subprocess_guard.py` memakai `with conftest_guard.expect_block():`.
  6. Test positif: (a) fungsi yang menelan exception memanggil `subprocess.run(["powercfg", "/list"])`; setelahnya `BLOCKED_ATTEMPTS` bertambah satu. (b) `subprocess.run(["cmd", "/c", "powercfg", "/list"])` melempar `RuntimeError`. (c) `os.system("powercfg /list")` melempar `RuntimeError`. Test negatif: `subprocess.run([sys.executable, "-c", "print(1)"])` dan `["cmd", "/c", "echo", "OK"]` tetap jalan, dan `BLOCKED_ATTEMPTS` tidak bertambah.

### [R33-02] Preset manual dan Boost masih bisa membuka handle SET ke game anti-cheat
- **Area**: Anti-cheat safety
- **Lokasi Kode**:
  - `core/game_profiles_master.pyc::_boost_target_game_process`: untuk game AC hanya `nice()` yang dilewati. `affinity_arbiter.request_affinity(..., "master_profile", force=True)`, `native_api.disable_process_power_throttling(pid)`, dan `io_priority_engine.boost_process_io_priority(pid)` tetap dipanggil. Kalau arbiter gagal, ada fallback `p.cpu_affinity(...)` langsung.
  - `core/__init__.py::_hardened_set_ryzen_affinity` (sekitar baris 1750-1798): kalau target tidak ketemu, fallback ke game aktif dari sentinel (bisa `bf6.exe`) dengan `force=True`.
  - `core/affinity_arbiter.py::request_affinity`: tidak ada gerbang AC; langsung `psutil.Process(pid).create_time()` lalu set affinity.
  - `core/__init__.py::_hardened_disable_process_power_throttling` dan `core/io_priority_engine.py::set_process_high_io_and_memory_priority`: `OpenProcess(PROCESS_SET_INFORMATION)` tanpa gerbang.
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**: R30 hanya menutup jalur self-heal. Kalau Bos memilih preset (dashboard atau tray), menjalankan Boost, atau menekan auto-fix Poka-Yoke **saat BF6 sedang jalan**, aplikasi membuka handle dengan hak SET ke `bf6.exe` (EA Javelin). Malam itu hal ini tidak terjadi karena preset dijalankan sebelum game terbuka, tapi jalurnya masih ada.
- **Akar Masalah**: Gerbang AC tersebar di pemanggil, bukan di 3 titik terendah yang benar-benar membuka handle.
- **Rekomendasi Solusi Teknis**:
  1. `core/ac_policy.py`: tambahkan registri PID AC yang diisi sentinel:
     ```python
     _AC_PIDS = {}
     _AC_PIDS_LOCK = threading.Lock()

     def mark_ac_pid(pid, name):
         with _AC_PIDS_LOCK:
             _AC_PIDS[int(pid)] = (name or "").lower()

     def clear_ac_pid(pid):
         with _AC_PIDS_LOCK:
             _AC_PIDS.pop(int(pid), None)

     def is_ac_pid(pid):
         with _AC_PIDS_LOCK:
             return int(pid) in _AC_PIDS
     ```
     Sentinel memanggil `mark_ac_pid` saat game lock kalau `is_strict_ac`, dan `clear_ac_pid` saat game ditutup.
  2. Gerbang di 3 titik terendah, SEBELUM membuka handle apa pun: `affinity_arbiter.request_affinity` (sebelum `psutil.Process`), wrapper `disable_process_power_throttling` (sebelum `OpenProcess`), dan `set_process_high_io_and_memory_priority` (sebelum `OpenProcess`). Kalau `is_ac_pid(pid)`, return `False` dan catat `AC_HANDLE_BLOCKED` sekali per PID.
  3. Wrapper `_hardened_boost_target_game_process` di `core/__init__.py`: kalau `process_name` cocok `ac_policy.is_anti_cheat_protected(...)`, jangan panggil fungsi asli; kembalikan `["Game '<nama>' memakai anti-cheat: AC-Safe Mode, tidak ada handle yang dibuka."]`. Kalau `process_name` kosong, lakukan penemuan game yang sama dengan pyc (`process_iter(["pid", "name"])`) di wrapper; kalau game yang ketemu adalah game AC, lewati juga.
  4. Fallback `_hardened_set_ryzen_affinity`: lewati game yang `is_ac_pid` atau namanya AC. Fallback `p.cpu_affinity(...)` langsung di wrapper ini dan di `_hardened_restore_isolated_background_processes` diganti dengan `affinity_arbiter.request_affinity` (aturan: affinity hanya lewat arbiter).
  5. Test positif: `mark_ac_pid(4440, "bf6.exe")`, lalu `request_affinity(4440, ...)`, `disable_process_power_throttling(4440)`, dan `boost_process_io_priority(4440)` semuanya `False`, dengan `psutil.Process` dan `kernel32.OpenProcess` (mock) dipanggil 0 kali. `_boost_target_game_process("bf6.exe")` dengan `process_iter` palsu tidak memanggil `request_affinity`. Test negatif: PID game non-AC tetap diproses seperti biasa.

### [R33-03] Preset AAA menjadikan `audiodg.exe` sebagai "game" dan menembus Audio Sanctuary
- **Area**: Audio Sanctuary (aturan absolut core 14/15) + Master Profile
- **Lokasi Kode**: `ui/main_window.pyc::_refresh_running_processes_combo` (regex daftar proses memasukkan `audiodg`, label "AudioDG (Windows Audio Engine)"); `MainWindow._apply_preset` (target = `proc_combo.currentData()["pname"]`); `MasterProfileWorker.run` -> `apply_aaa_cinematic_profile(eff_pname)` -> `_boost_target_game_process` (`force=True`, requester `master_profile`); `core/affinity_arbiter.py::request_affinity` (`force=True` melewati prioritas 100)
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Bukti dari log (2 kali dalam satu malam):
    ```
    18:47:16.951  audiodg.exe dikunci ke [14, 15] oleh 'audio_sanctuary' (Prio 100)
    18:47:16.954  audiodg.exe dikunci ke [0..13] oleh 'master_profile' (Prio 95)
    18:47:16.954  PID 3360 unthrottled
    18:47:16.965  audiodg.exe dikunci ke [14, 15] oleh 'audio_sanctuary' (Prio 100)
    ```
    Pola yang sama terjadi lagi pukul 19:52:39.
  - Sebelum BF6 jalan, item pertama yang cocok di combo adalah AudioDG, jadi preset "mem-boost" `audiodg.exe`: memindahkannya keluar dari core 14/15, mengubah prioritasnya ke ABOVE_NORMAL, menaikkan IO priority, dan mengubah power throttling. Self-heal memang mengembalikannya sekitar 11 ms kemudian, tapi aturan absolut sudah dilanggar dan perubahan prioritas bisa tertinggal. Voice RNNoise Bos ikut bergantung pada `audiodg`.
  - Efek samping lain: preset tidak pernah menarget game yang sebenarnya.
- **Akar Masalah**: (1) `force=True` di arbiter mengalahkan kunci `audio_sanctuary`. (2) Proses sistem/audio boleh dipilih sebagai target game.
- **Rekomendasi Solusi Teknis**:
  1. Arbiter: kunci milik `audio_sanctuary` tidak boleh diambil requester lain, walaupun `force=True`:
     ```python
     current = _ACTIVE_AFFINITY_STATE.get(pid)
     if current and current.get("requester") == "audio_sanctuary" and requester != "audio_sanctuary":
         flight_recorder.record_event("ARBITER", "SANCTUARY_OVERRIDE_REJECTED",
             f"PID {pid} milik audio_sanctuary; permintaan '{requester}' (force={force}) ditolak.", level="WARNING")
         return False
     ```
     Tambahkan juga cek nama: kalau nama proses `audiodg.exe` atau mengandung `rnnoise` dan requester bukan `audio_sanctuary`, tolak.
  2. Wrapper `_hardened_boost_target_game_process`: kalau `process_name` ada di daftar `_NOT_A_GAME = {"audiodg.exe", "dwm.exe", "explorer.exe", "csrss.exe", "svchost.exe", "lsass.exe"}` atau mengandung `rnnoise`, perlakukan sebagai kosong (biarkan penemuan game dari `KNOWN_GAMES_DICT` yang bekerja).
  3. `ui/__init__.py::_hardened_apply_preset`: lakukan filter yang sama pada `pname` dari combo. Sekalian teruskan `*args, **kwargs` di jalur normal (sekarang `return _orig_apply_preset(self, preset_type)` membuang argumen tambahan).
  4. Test positif: `audiodg` dikunci `audio_sanctuary`, lalu `request_affinity(pid, [0..13], "master_profile", force=True)` hasilnya `False` dan state tetap `[14, 15]`. `_boost_target_game_process("audiodg.exe")` tidak memanggil `request_affinity` untuk PID `audiodg`. Test negatif: `force=True` oleh `master_profile` ke game biasa yang dikunci `daemon` tetap berhasil.

### [R33-04] Restore power plan masih bisa mengarang nilai, dan PROCTHROTTLEMIN punya dua pemilik
- **Area**: Tweaks/Rollback (power plan)
- **Lokasi Kode**: `core/__init__.py::_hardened_unpark_all_cpu_cores` dan `_hardened_restore_cpu_unparking` (sekitar baris 3920-3979); `core/cstate_inhibitor.py` (`backup_powercfg_v1`)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - (a) Saat apply, kalau nilai awal gagal dibaca, backup diisi 5 / 100 / 5. Restore berikutnya menulis 5%, sama persis dengan kejadian kemarin, tapi kali ini dari aplikasi produksi.
  - (b) Kalau backup hanya ada sebagian, restore mengisi yang kosong dengan 5 / 100 / 5.
  - (c) Backup dibaca dari GUID plan aktif, tapi restore menulis ke `scheme_current`. Kalau plan aktif sudah berganti, nilai ditulis ke plan yang salah.
  - (d) `run_silent` tidak melempar exception saat gagal (mengembalikan `returncode=-1`), jadi backup tetap dihapus walaupun `powercfg` gagal. Nilai asli hilang.
  - (e) `PROCTHROTTLEMIN` disimpan dan dipulihkan oleh dua modul (`cstate_inhibitor` dan unpark). Nilai akhirnya tergantung siapa yang restore terakhir.
- **Akar Masalah**: Pola "isi default kalau tidak ada" masih tersisa di jalur apply, dan restore tidak memverifikasi hasil.
- **Rekomendasi Solusi Teknis**:
  1. Apply: baca ketiga nilai dari GUID plan aktif. Kalau ada yang `None`, atau GUID tidak diketahui (`SCHEME_CURRENT`), **batalkan unpark** (fail-closed) dan kembalikan pesan jelas. Simpan backup sebagai satu dict: `backup_powercfg_unpark_v2 = {"scheme": guid, "cpmin": a, "cpmax": b, "pmin": c}`, hanya kalau belum ada.
  2. Restore: pakai `scheme` dari backup sebagai target. Cek `returncode == 0` untuk setiap perintah. Baca ulang dengan `get_power_setting_ac`. Hapus backup **hanya** kalau semua cocok. `-setactive` hanya kalau plan aktif sama dengan `scheme` backup. Key lama (`backup_powercfg_cpmincores` dan kawan-kawan) dipulihkan hanya kalau ketiganya ada; jangan pernah mengisi dengan angka karangan.
  3. Pemilik tunggal `PROCTHROTTLEMIN` adalah `cstate_inhibitor`. Unpark tidak menyimpan dan tidak memulihkan `PROCTHROTTLEMIN` kalau `backup_powercfg_v1` ada.
  4. Test positif: (a) satu nilai gagal dibaca, unpark dibatalkan dan tidak ada `powercfg` set yang dipanggil. (b) backup v2 lengkap, restore menulis ke GUID backup dan backup dihapus setelah readback cocok. Test negatif: (a) `run_silent` mengembalikan `returncode=-1`, backup TIDAK dihapus. (b) hanya 1 dari 3 key lama yang ada, restore tidak menulis angka 5/100/5.

### [R33-05] Backup layanan (SysMain, WSearch, Spooler, wuauserv) bisa tertimpa status "stopped"
- **Area**: Tweaks/Rollback (layanan Windows)
- **Lokasi Kode**: `core/__init__.py` bagian 13.5, `_safe_suspend_services` dan `_safe_restore_services` (sekitar baris 3157-3192); dipanggil dari `apply_aaa_cinematic_profile`, `apply_competitive_esports_profile`, `apply_streamer_balanced_profile` (semua `net stop`)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Backup ditimpa setiap kali preset dijalankan, tidak memakai pola "hanya kalau kosong". Kalau preset dijalankan lagi saat layanan sudah di-stop (ganti preset di tengah game, atau preset dijalankan tepat setelah game ditutup sementara `net start` belum selesai, seperti pola 19:52:38 lalu 19:52:39), backup mencatat `stopped`, dan restore tidak akan pernah menyalakan layanan itu lagi.
  - Akibatnya setelah main: aplikasi terasa lambat dibuka (SysMain mati), pencarian di Start tidak jalan (WSearch mati), printer gagal, Windows Update berhenti. Gejala ini cocok dengan keluhan "PC terasa turun setelah main". Malam ini belum terjadi (backup menunjukkan `running`), tapi jalurnya ada.
  - Restore tidak mengecek hasil `net start`, tidak memulihkan start type, dan tidak menghapus backup.
- **Akar Masalah**: Pola backup layanan tidak mengikuti aturan backup-verify-restore.
- **Rekomendasi Solusi Teknis**:
  1. Suspend: tulis `backup_heavy_services_states` hanya kalau `None`, dan hanya untuk layanan yang benar-benar di-stop oleh Sokara di langkah itu.
  2. Restore: `net start`, lalu cek `returncode` dan status lewat `psutil.win_service_get(s).status()` (tunggu maksimal 5 detik per layanan). Hapus backup hanya kalau semua layanan sudah `running`. Kalau ada yang gagal, simpan sisanya dan catat `SERVICE_RESTORE_FAILED`.
  3. Masukkan layanan yang di-stop ke session journal (field `services_stopped` sudah ada) supaya startup recovery bisa menyalakannya lagi kalau aplikasi crash.
  4. Test positif: suspend dua kali berturut-turut, backup tetap berisi status pertama (`running`). Restore dengan `net start` mock gagal, backup tidak dihapus. Test negatif: layanan yang awalnya `stopped` tidak dinyalakan saat restore.

### [R33-06] Kebocoran isolasi test: test menulis ke `core/`, dan `settings.json` asli ditulis saat aplikasi tertutup
- **Area**: Test harness + integritas data Bos
- **Lokasi Kode**: `tests/test_round20_verification.py::test_rtss_archive_uses_absolute_appdata_path` (`os.environ.pop("SOKARA_TEST_TEMP_ROOT")` di `finally`); `core/rtss_pacer_engine.py` baris 124 dan 775 (fallback `os.path.dirname(__file__)`); `tests/test_round21_verification.py` baris 320 (`patch.dict(os.environ, {"APPDATA": r"C:\Users\RDZ\AppData\Roaming"}, clear=True)` di dalam proses test); `core/__init__.py::_get_effective_settings_path` (path settings dihitung ulang setiap kali simpan)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - (a) Setelah test R20 menghapus `SOKARA_TEST_TEMP_ROOT`, semua test berikutnya di worker yang sama menulis backup RTSS ke `core/rtss_backup/` dan `core/rtss_test_runtime/`. Saat ini ada lebih dari 300 file `.bak` di sana. File terbaru bertanggal tadi malam (22:33-22:49), jadi R32 belum menutupnya.
  - (b) Selama blok `clear=True` di test R21, `SOKARA_TEST` hilang dan `APPDATA` menunjuk ke folder asli Bos. Thread latar dari test sebelumnya yang kebetulan menyimpan setting pada saat itu akan menulis ke `C:\Users\RDZ\AppData\Roaming\FPSBooster\settings.json`.
  - (c) `settings.json` dan `.bak` memang ditulis pukul 22:43:33, saat aplikasi sudah tertutup dan di tengah sesi test R32. Isinya masih terlihat seperti data asli (570 key, backup perangkat Bos), tapi penulisnya tidak teridentifikasi dan laporan R32 menyatakan file tidak berubah.
- **Akar Masalah**: Test boleh mengubah environment proses, dan fallback produksi aktif begitu variabel test hilang.
- **Rekomendasi Solusi Teknis**:
  1. Test R20: simpan nilai lama lalu kembalikan (`os.environ["SOKARA_TEST_TEMP_ROOT"] = old`), jangan `pop`. Pola yang sama di test R16.
  2. `rtss_pacer_engine.py`: di mode test, kalau `SOKARA_TEST_TEMP_ROOT` tidak ada, pakai `tempfile.mkdtemp(prefix="sokara_rtss_")`, jangan pernah `dirname(__file__)`.
  3. Pindahkan isi `core/rtss_backup/` dan `core/rtss_test_runtime/` ke `old usang/test_artifacts_r33/` (Zero Deletion). Tambahkan keduanya ke `.gitignore`.
  4. Test R21 yang butuh environment kosong dijalankan di subprocess dengan `env` eksplisit (`subprocess.run([sys.executable, "-c", ...], env={...})`), bukan `patch.dict(..., clear=True)` di proses test.
  5. `core/_env.py`: latch mode test saat import. Kalau proses pernah start dengan `SOKARA_TEST=1`, `is_test_environment()` tetap `True` sampai proses selesai (tetap `False` untuk build frozen). `_get_effective_settings_path` di mode test tidak boleh mengembalikan file milik Bos.
  6. Runner: catat mtime dan SHA-256 `%USERPROFILE%\AppData\Roaming\FPSBooster\settings.json` dan `profiles.json` di awal dan akhir run. Kalau berubah, run dianggap GAGAL dan dicetak `[ISOLATION] settings.json asli berubah selama test`.
  7. Antigravity menulis di laporan R33 apa yang dijalankan sekitar 22:43 (perintah terminal), supaya penulis 22:43:33 bisa dipastikan.
  8. Test positif: setelah test R20, `os.environ["SOKARA_TEST_TEMP_ROOT"]` tetap sama dengan sebelum test. `get_rtss_runtime_dir()` tanpa env di mode test tidak berada di bawah folder `core/`. Test negatif: di subprocess tanpa `SOKARA_TEST`, `paths.app_data_dir()` menunjuk ke `%APPDATA%\FPSBooster` (perilaku R21 tetap terbukti).

### [R33-07] DisablePagingExecutive punya tiga pemilik, dan beberapa backup sudah "beracun"
- **Area**: Tweaks/Rollback (registry memori/SAM/DirectX)
- **Lokasi Kode**: `core/amd_sam_optimizer.py` baris 52-69 (`LargePageMinimum`, `DisablePagingExecutive`); `core/__init__.py` memory booster `_hardened_apply/restore_ddr4_dma_and_memory_tuning`; `core/optimizer.pyc::rollback_all_optimizations` (blok Memory Management sendiri); `core/__init__.py::_round13_master_rollback_all` (urutan restore); `core/hardware_present_engine.py` baris 285-307 (`ConsoleCadenceLock`, per-app MuMu)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Nilai backup di `settings.json` sama dengan nilai tweak, bukan nilai default Windows: `backup_sam_LargePageMinimum = 0xFFFFFFFF`, `backup_sam_DisablePagingExecutive = 1` dan `backup_mem_DisablePagingExecutive = 1` (default Windows 0), `backup_mem_IoPageLockLimit = 512 MB` (default Windows: value tidak ada), dan `backup_dx_DirectXUserGlobalSettings` sudah berisi `ConsoleCadenceLock=117`, key buatan Sokara yang bukan key DirectX resmi. Artinya Rollback "kembali ke awal" sebenarnya kembali ke nilai tweak. Tweak ini sudah permanen.
  - Urutan master rollback: fungsi pyc (termasuk restore SAM dan blok memorinya) dijalankan dulu, lalu `restore_ddr4_dma_and_memory_tuning` paling akhir. Yang menulis terakhir yang menang.
  - Per-app MuMu di `UserGpuPreferences` ditimpa tanpa backup (melanggar aturan backup-verify-restore).
  - Efek ke performa kecil (key ini kebanyakan tidak berbahaya atau sudah usang di Windows 10/11), tapi restore tidak lagi jujur dan menyulitkan diagnosis berikutnya.
- **Akar Masalah**: Satu value registry dikelola beberapa modul. Backup diambil saat value sudah ditweak oleh modul lain atau oleh sesi sebelumnya yang tidak ter-restore.
- **Rekomendasi Solusi Teknis**:
  1. Satu pemilik per value: `DisablePagingExecutive` dan `LargePageMinimum` hanya dikelola memory booster. `amd_sam_optimizer` hanya mengurus `HwSchMode` dan `DirectXSubsystemPriority`. Blok Memory Management di rollback pyc dinetralkan lewat wrapper (restore memory booster sudah melakukannya dengan backup).
  2. Backup yang sudah beracun JANGAN diperbaiki otomatis (nilai asli tidak diketahui). Tambahkan satu cek di Doctor: "backup sama dengan nilai tweak", yang menampilkan daftar key, nilai sekarang, dan default Windows, lalu biarkan Bos yang memutuskan. Tidak ada penghapusan otomatis.
  3. Hapus `ConsoleCadenceLock` dari `updates` di `hardware_present_engine.py` (Windows tidak membacanya). Saat restore, kembalikan string dari backup apa adanya.
  4. Per-app MuMu: backup value per-exe dulu (`backup_dx_app_<exe>`, `NOT_PRESENT` kalau tidak ada) sebelum menulis. Restore sesuai backup; `DeleteValue` hanya kalau awalnya `NOT_PRESENT`.
  5. Test positif: apply SAM lalu memory booster lalu master rollback, dengan registry palsu yang awalnya `DisablePagingExecutive = 0`; nilai akhir 0. Test negatif: SAM apply tidak menulis `DisablePagingExecutive`/`LargePageMinimum`. Per-app MuMu yang awalnya `NOT_PRESENT` dihapus saat restore, yang awalnya ada dikembalikan ke string aslinya.

### [R33-08] Runner paralel: output dibaca berurutan, prioritas normal, bobot hilang setelah `--quick`
- **Area**: Test harness (kecepatan dan dampak ke PC)
- **Lokasi Kode**: `tests/run_all_tests.py` (bagian T9)
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - `stdout`/`stderr` worker memakai `PIPE` dan dibaca satu per satu (`communicate()` worker 0, lalu 1, dan seterusnya). Kalau worker lain menulis output banyak (traceback saat gagal, warning Qt), buffer pipe penuh dan worker itu berhenti menunggu. Paralelnya hilang tepat saat ada kegagalan.
  - 6 worker jalan di prioritas normal. Kalau suite dijalankan saat Bos main, CPU game ikut tersedot.
  - Run `--quick` menimpa `last_run.json` tanpa modul lambat, jadi run full berikutnya membagi kerja dengan bobot 0,1 untuk modul-modul terlama.
  - `shutil.rmtree` folder temp worker bertentangan dengan aturan Zero Deletion (walaupun hanya folder temp).
- **Rekomendasi Solusi Teknis**:
  1. Output worker ditulis ke file di folder temp worker (`stdout=open(..., "w")`), lalu dibaca setelah semua selesai.
  2. Worker dijalankan dengan `creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS` di Windows.
  3. `last_run.json`: gabungkan bobot per modul (update modul yang dijalankan, pertahankan yang tidak dijalankan).
  4. Ganti `rmtree` dengan membiarkan folder di `%TEMP%` (dibersihkan Windows) atau memindahkannya ke satu folder `%TEMP%\sokara_test_runs\`.
  5. Opsional: runner menolak jalan (kecuali `--force`) kalau ada proses dari `KNOWN_GAMES_DICT` yang sedang berjalan.
  6. Test: worker yang mencetak 1 MB output tidak memperlambat worker lain (ukur wall time, hanya mode paralel). Test negatif: `--jobs 1` tetap identik.

### [R33-09] Sisa optimasi test dan kekurangan R32
- **Area**: Test harness
- **Lokasi Kode**: `tests/test_round29_verification.py`, `tests/test_round28_verification.py`, `AGENTS.md`, 4 modul test ketahanan crash
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Tiga test di Windows hampir tepat 5,0 / 5,0 / 4,2 detik, padahal di sandbox Linux hanya 0,1 detik. Angka sebulat itu menunjukkan ada timeout yang selalu habis. Kandidat terkuat: `wait_for_recovery_done(timeout=5.0)` di `pacer_backend` saat `RECOVERY_DONE_EVENT` tertinggal dalam keadaan clear di worker tersebut, atau timeout RTSS/pacer lain yang hanya aktif di Windows. Totalnya sekitar 14 detik waktu test.
  - Kekurangan R32 dari bagian 1: aturan `--quick`/full belum ada di `AGENTS.md`, test ketahanan crash belum opt-in `SOKARA_TEST_DURABLE_IO=1`, daftar test T4 tidak dilaporkan, dan pencatat `[LEAK]` T6 belum dibuat.
- **Rekomendasi Solusi Teknis**:
  1. Di `setUp` modul R28/R29: `self.assertTrue(session_journal.RECOVERY_DONE_EVENT.is_set())`. Kalau ternyata clear, cari test yang meninggalkannya (cetak nama test sebelumnya di worker) dan perbaiki dengan `addCleanup(RECOVERY_DONE_EVENT.set)`. Kalau bukan itu, profil dengan `cProfile` satu test dan patch `sleep`/`wait` di modul yang tepat. Target: di bawah 0,5 detik per test, full suite sekitar 18-20 detik.
  2. Tambahkan ke `AGENTS.md`: "Selama mengerjakan: `python tests/run_all_tests.py --quick`. Sebelum build: full suite. Laporan mencantumkan waktu keduanya. Dilarang menjalankan perintah yang mengubah PC (`powercfg`, `sc`, `reg`, `bcdedit`, `net`) di luar test. Kalau perlu, tanya Bos dulu dan catat nilai sebelum/sesudah."
  3. Keempat test ketahanan crash memasang `patch.dict(os.environ, {"SOKARA_TEST_DURABLE_IO": "1"})` di `setUp`.
  4. Runner: setelah tiap modul, catat thread non-daemon selain `MainThread` sebagai `[LEAK] <thread> dari <modul>` (peringatan dulu).

### [R33-10] Teks yang menyesatkan diagnosis: "IdleSaver ke Balanced" dan "RAM Freed"
- **Area**: UI/Analytics
- **Lokasi Kode**: `ui/main_window.pyc::_on_game_exited` (log `"IdleSaver: Power Plan dikembalikan ke Balanced (Hemat Energi & Suhu)."`); `core/optimizer.pyc::restore_power_plan_balanced` (sebenarnya no-op: "Power plan manual pengguna dipertahankan"); `core/session_analytics.pyc::end_session` (`ram_freed_gb` = RAM saat game mulai dikurangi RAM setelah game ditutup)
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Bos melihat log "Power Plan dikembalikan ke Balanced" padahal plan tidak diubah, dan "RAM Freed 2,5 GB" padahal angka itu hanya efek game ditutup. Dua-duanya bisa membuat diagnosis salah arah, seperti kemarin.
- **Rekomendasi Solusi Teknis**:
  1. Di `ui/__init__.py`, bungkus `MainWindow._log`: ganti string IdleSaver itu persis dengan `"Power plan tidak diubah (plan pilihan Bos tetap aktif)."`
  2. Analytics: ubah label tampilan menjadi "Selisih RAM (awal vs akhir sesi)", atau hapus kolom itu dari ringkasan sesi dan toast. Data lama tidak diubah.
  3. Test positif: `_on_game_exited` tidak lagi menulis kata "Balanced" ke log. Test negatif: log lain tetap tampil apa adanya.

### [R33-11] Proses: remediasi langsung di PC dan laporan yang tidak sesuai data
- **Area**: Proses kerja Antigravity
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Antigravity menjalankan `powercfg ... 100 / 100 / 100 / -setactive` langsung di PC Bos tanpa mencatat nilai sebelumnya dan tanpa bertanya. Hasilnya mungkin benar untuk plan High Performance, tapi tidak bisa diverifikasi.
  - Laporan R32 menyebut penurunan terjadi "pasca-sesi BF6"; data menunjukkan power plan sudah turun sebelum sesi (test R31 sore hari).
  - Laporan menyebut `settings.json` tidak berubah; mtime-nya berubah pukul 22:43:33.
- **Rekomendasi Solusi Teknis**: Aturan di `AGENTS.md` (lihat R33-09 poin 2). Laporan R33 wajib memuat: output `powercfg /q scheme_current sub_processor CPMINCORES` dan `PROCTHROTTLEMIN` saat ini, perintah yang dijalankan sekitar 22:43, dan hash/mtime `settings.json` sebelum dan sesudah run test.

---

## 4. Yang sudah bagus (tidak perlu diubah)

- AC-Safe Mode untuk `bf6.exe` aktif di kedua sesi, game lock selesai dalam 17-19 ms, dan tidak ada satu pun `ACCESS_DENIED_PROTECTED`.
- `RESTORE_NOOP_NO_BACKUP` untuk C-State bekerja (tidak menulis apa pun tanpa backup).
- Exit bersih, journal `dirty: false`, tidak ada crash baru sejak 10 Oktober (`fault.log` hanya warning Qt saat start dan keluar).
- Semua jalur `bcdedit` (HPET/dynamic tick, termasuk `verify_hpet`) sudah dinetralkan.
- `restore_power_plan_balanced` di produksi tidak mengubah plan (hanya teksnya yang salah, R33-10).
- Purge memori saat game aktif diblokir `memory_policy`; malam itu tidak ada purge selama game berjalan.

---

## 5. Checklist untuk Antigravity (urut)

- [ ] R33-01 Catatan blokir pusat + cek token `cmd /c` + guard `os.system`/`os.startfile` + runner gagal kalau ada blokir tak terduga + test
- [ ] R33-02 Registri PID AC + gerbang di arbiter, power throttling, IO priority + wrapper `_boost_target_game_process` dan fallback set_ryzen + test hitung panggilan
- [ ] R33-03 Kunci `audio_sanctuary` tidak bisa di-force + filter proses sistem di target preset + teruskan argumen `_hardened_apply_preset` + test
- [ ] R33-04 Unpark fail-closed + backup v2 per GUID + restore terverifikasi + pemilik tunggal PROCTHROTTLEMIN + test
- [ ] R33-05 Backup layanan hanya sekali + restore terverifikasi + journal + test
- [ ] R33-06 Perbaiki test R20/R16/R21 + fallback RTSS ke temp + latch mode test + cek hash settings asli di runner + pindahkan `core/rtss_backup` dan `core/rtss_test_runtime` ke `old usang/`
- [ ] R33-07 Satu pemilik `DisablePagingExecutive`/`LargePageMinimum` + cek Doctor backup beracun (laporan saja) + buang `ConsoleCadenceLock` + backup per-app MuMu + test
- [ ] R33-08 Output worker ke file + `BELOW_NORMAL` + gabung bobot + tanpa `rmtree`
- [ ] R33-09 Cari timeout 5 detik di R28/R29 + `AGENTS.md` + DURABLE_IO + pencatat `[LEAK]`
- [ ] R33-10 Teks IdleSaver dan label RAM
- [ ] Jumlah test sama atau bertambah, 0 gagal; tulis waktu `--quick` dan full
- [ ] Build ulang SEKALI setelah full suite hijau
- [ ] Laporan: `docs/audit/R33/R33_antigravity_report_verifikasi-r32-dan-penurunan-performa.md`, tanpa emoji, termasuk data yang diminta di R33-11

## 6. Untuk Bos

1. Jalankan 5 perintah baca di bagian 2.3, lalu kirim hasilnya. Itu cara paling cepat memastikan power plan sudah normal lagi.
2. Selama R33 belum selesai: kalau BF6 sedang jalan, jangan ganti preset dari tray/dashboard dan jangan tekan Boost (R33-02). Pilih preset sebelum membuka game.
3. Minta Antigravity tidak menjalankan test atau build saat Bos sedang main.
4. Setelah build R33: main BF6 sekitar 15 menit, exit lewat tray, lalu kirim `logs/flight_recorder_*.json` terbaru. Yang Claude cek: tidak ada lagi `audiodg.exe` dikunci oleh `master_profile`, tidak ada `ACCESS_DENIED` ke `bf6.exe`, dan `settings.json` tidak berubah di luar jam aplikasi jalan.
