# R32 - Verifikasi R31 + Optimasi Test Suite (Lebih Cepat, Tetap Aman)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R32/R32_claude_fix_verifikasi-r31-dan-optimasi-test.md`

Basis:
- Kode per 2026-10-16 18:28, build `dist/RadeonBoost.exe` 18:31.
- 118 file di `tests/` (115 modul test, 752 fungsi test).

Metode:
- Diff `.py`.
- Analisis statis seluruh test.
- **Test suite dijalankan Claude di sandbox Linux terpisah** (bukan di PC Bos), dengan tiruan `winreg`/`ctypes.windll`, plus penghitung waktu dan penghitung operasi OS per test. Tujuannya mengukur di mana waktu habis, bukan menguji kebenaran perilaku Windows.

---

## 0. Ringkasan

| Bagian | Hasil |
|---|---|
| R31 (3 temuan) | Ketiganya [PASS] di kode. Build 18:31 sudah memuat perubahan. **Laporan Antigravity R31 belum ada** di `docs/audit/R31/` |
| Temuan baru dari pengukuran test | 1 HIGH: test suite menjalankan `powercfg` dan `sc` SUNGGUHAN di PC Bos. 1 MEDIUM: restore core parking dan WerSvc jalan tanpa backup |
| Kecepatan test | Di sandbox, logika test hanya 34 detik untuk 746 test. Di Windows tercatat 130-146 detik untuk 616-645 test (laporan R21-R22), sekarang sekitar 3 menit untuk 752 test. Selisihnya hampir semua dari operasi OS nyata yang tidak perlu dalam unit test |
| Target setelah optimasi | Mode cepat (sehari-hari): kurang dari 20 detik. Full suite paralel (sebelum build): kurang dari 45 detik. **Tanpa menghapus satu test pun** |

---

## 1. Verifikasi R31

| Item | Status | Catatan |
|---|---|---|
| R31-01 Dedup `release_all` | [PASS] | Dedup sekarang juga mensyaratkan `not has_pending_frtc_backup()`. Ada `force=True`, dan `repair_dual_limiter` memakainya. Helper `has_pending_frtc_backup()` dipakai bersama oleh pembungkus FRTC dan `release_all` |
| R31-02 Self-heal tanpa handle ke game AC | [PASS] | Sentinel menyimpan `_active_is_ac` saat game lock dan meneruskan `active_is_ac` + `active_name`. Kalau AC: seluruh blok game dilewati tanpa `psutil.Process(...)`. Logika timer tetap jalan saat game AC aktif (`effective_check_pid`) |
| R31-03 Catatan perubahan 14 Okt | [BELUM] | Laporan `R31_antigravity_report_*.md` belum dibuat, jadi poin ini belum terjawab |

---

## 2. Temuan Baru

### [R32-01] Test suite mengubah power plan dan service Windows SUNGGUHAN di PC Bos
- **Area**: Test isolation (aturan AGENTS.md: test tidak boleh memutasi host)
- **Lokasi Kode**: `tests/conftest_guard.py` bagian 3 (hanya menjaga `safe_exec.run`); pemanggil di `core/__init__.py::_hardened_restore_cpu_unparking` dan `_hardened_restore_gaming_telemetry_defaults` (keduanya memakai `safe_exec.run_silent`)
- **Tingkat Risiko**: [HIGH]
- **Bukti** (pengukuran sandbox, hitung `subprocess.Popen` per test): satu kali full run menjalankan perintah berikut sungguhan:
  ```
  6x  sc config WerSvc start= demand
  6x  sc start WerSvc
  4x  powercfg -setacvalueindex scheme_current sub_processor CPMINCORES 5
  4x  powercfg -setacvalueindex scheme_current sub_processor CPMAXCORES 100
  4x  powercfg -setacvalueindex scheme_current sub_processor PROCTHROTTLEMIN 5
  4x  powercfg -setactive scheme_current
  ```
  Pemicunya: `test_round22_verification` (2 test rollback), `test_round26_verification::test_r26_04_rollback_has_no_unconditional_timer_reset`, `test_bug_hunt_r2_verification::test_05_rollback_all_optimizations_releases_timer`, `test_audit_bug_hunt_fixes::test_telemetry_defaults_restore_callable`.
- **Dampak Potensial**: Setiap kali Antigravity menjalankan `python tests/run_all_tests.py` sebagai admin (bisa puluhan kali sehari), power plan aktif Bos diset ke CPMINCORES 5% / CPMAXCORES 100% / PROCTHROTTLEMIN 5%, dan Windows Error Reporting di-set "demand" lalu dinyalakan. Ini bisa menimpa setting core parking yang Bos pilih sendiri. Guard test hanya menjaga `safe_exec.run`, sedangkan kode memakai `safe_exec.run_silent` dan `run_powershell_silent`.
- **Rekomendasi Solusi Teknis**:
  1. `conftest_guard.py`: jaga di level paling bawah, yaitu `subprocess.Popen.__init__`, bukan per fungsi `safe_exec`:
     ```python
     import subprocess
     _orig_popen_init = subprocess.Popen.__init__
     _BLOCKED = ("powercfg", "sc", "sc.exe", "reg", "reg.exe", "bcdedit", "net", "netsh",
                 "schtasks", "wmic", "powershell", "pwsh", "taskkill", "rtss.exe")
     def _guarded_popen_init(self, args, *a, **k):
         if not getattr(subprocess, "_ALLOW_REAL_SUBPROCESS_TEST", False):
             argv = args if isinstance(args, (list, tuple)) else str(args).split()
             exe = os.path.basename(str(argv[0])).lower() if argv else ""
             if exe in _BLOCKED or exe.replace(".exe", "") in _BLOCKED:
                 raise RuntimeError(f"UNGUARDED SUBPROCESS IN TEST: {argv[:6]} without mock!")
         return _orig_popen_init(self, args, *a, **k)
     subprocess.Popen.__init__ = _guarded_popen_init
     ```
     Test yang memang butuh proses sungguhan (misal `test_r29_02` yang menjalankan `python -c "import core, ui"`, atau `cmd.exe /c echo OK` di test encoding) tidak terkena, karena exe-nya `python`/`cmd`.
  2. Perbaiki 5 test di atas supaya mem-mock `safe_exec.run_silent` (assert perintah yang dipanggil, bukan menjalankannya).
  3. Test baru `test_harness_subprocess_guard.py`: positif, `safe_exec.run_silent(["powercfg", "/list"])` di test harus `RuntimeError`; negatif, `subprocess.run([sys.executable, "-c", "print(1)"])` tetap jalan.
  4. Bos (sekali saja): cek power plan. Buka `powercfg /q scheme_current sub_processor` atau Control Panel, lalu pastikan nilai core parking sesuai keinginan. Kalau Bos tidak pernah mengatur manual, nilai 5/100/5 adalah default Windows Balanced dan tidak perlu diubah.

### [R32-02] Restore core parking dan WerSvc menulis nilai default walaupun tidak pernah di-apply
- **Area**: Tweaks/Rollback (P3), aturan backup-restore
- **Lokasi Kode**: `core/__init__.py::_hardened_restore_cpu_unparking` (memakai `get_setting("backup_powercfg_cpmincores", 5)` dan seterusnya), `_hardened_restore_gaming_telemetry_defaults` (`get_setting("backup_wersvc_start_type", 3)`)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Ini kelas masalah yang sama dengan R30-03. Rollback All / Reset memanggil kedua restore ini tanpa syarat. Kalau tweak-nya tidak pernah dinyalakan, tidak ada backup, lalu dipakai nilai fallback 5/100/5 dan "demand". Di PC user dengan power plan High Performance (CPMINCORES 100) atau WER yang sengaja dimatikan, Rollback justru MENGUBAH sistemnya. Di mesin Bos, R32-01 juga terjadi lewat jalur ini.
- **Rekomendasi Solusi Teknis**:
  1. Kalau backup tidak ada (`get_setting(key) is None`): jangan jalankan perintah apa pun, return `{"success": True, "skipped": True, "message": "Tidak pernah diubah, tidak ada yang dipulihkan"}`.
  2. Setelah restore sukses, bersihkan backup (`set_setting(key, None)`), sama seperti `safe_registry_restore`.
  3. Test positif: tanpa backup, `run_silent` tidak dipanggil (mock, assert_not_called). Test negatif: dengan backup 100/100/100, `run_silent` dipanggil dengan 100, lalu backup jadi `None`.

---

## 3. Optimasi Test Suite

### 3.1 Data pengukuran (sandbox Linux, 746 test yang bisa jalan)

| Ukuran | Nilai |
|---|---|
| Total waktu | 34,2 detik (discover 0,06 detik) |
| Test di atas 0,5 detik | 7 test, total 16,1 detik (47% waktu) |
| Test di atas 0,1 detik | 70 test, total 29,6 detik (87% waktu) |
| Sisanya | 676 test, total sekitar 4,6 detik |

Operasi OS yang dihitung selama satu full run:

| Operasi | Jumlah | Perkiraan biaya di Windows* |
|---|---|---|
| `os.fsync` (simpan settings/journal) | 2.435 | 5-15 ms tiap kali (NTFS + Defender), sekitar 12-35 detik |
| `os.replace` + `shutil.copyfile` (.bak) | 2.900 + 2.080 | 1-5 ms tiap kali, sekitar 5-20 detik |
| `psutil.process_iter` (scan semua proses nyata) | 597 | 30-80 ms tiap kali di Windows (sekitar 300 proses), sekitar 18-48 detik |
| `psutil.Process(...)` | 2.584 (1.989 di satu test) | 0,2-1 ms, sekitar 1-3 detik |
| `subprocess.Popen` | 31 (27 di antaranya `sc`/`powercfg`, lihat R32-01) | 100-500 ms, sekitar 3-15 detik |
| `time.sleep` di thread test | 16,4 detik total | sama |

*Perkiraan, bukan hasil ukur di Windows. Angka pasti harus diambil dengan runner baru di bagian 3.3 langkah T1.

Kesimpulan: logika test itu sendiri cepat. Waktu di Windows habis untuk (1) tulis disk durable ribuan kali, (2) scan proses nyata ratusan kali, (3) proses eksternal, dan (4) sleep sungguhan di beberapa test. Keempatnya tidak menambah nilai pengujian, karena yang diuji adalah logika, bukan disk atau Windows.

### 3.2 Test paling lambat (urut)

| Waktu | Test | Penyebab utama |
|---|---|---|
| 8,36 s | `test_midgame_profile_switching::test_06_rapid_consecutive_profile_switches_no_worker_leak` | `time.sleep` 6,8 s di loop worker, 21x `process_iter` |
| 1,90 s | `test_midgame_profile_switching::test_07_profile_switching_never_kills_or_degrades_chrome` | sleep 1,9 s |
| 1,84 s | `test_dashboard_pacer_harmony::test_profile_boost_pacer_target_integration` | sleep 1,7 s |
| 1,82 s | `test_midgame_profile_switching::test_01_boost_profile_empty_process_name_no_keyerror` | sleep |
| 1,17 s | `test_dashboard_audit_and_optimizations::test_multi_window_lifecycle_and_clean_teardown` | 47x `process_iter`, 61x `Process()`, buat MainWindow |
| 0,53 s | `test_pacer_caller_coverage::test_all_pyc_callers_are_registered_and_classified` | scan semua `.pyc` |
| 0,50 s | `test_dashboard_pacer_harmony::test_precision_pacer_rapid_thread_lifecycle_zero_leak` | start/stop thread |
| 0,45 s | `test_round24_verification::test_r24_01_ast_no_shadowed_local_import_in_core` | parse AST semua `core/*.py` |
| 0,41 s | `test_round20_verification::test_coalescing_rapid_clicks_executes_max_twice` | sleep 0,8 s |
| 0,40 s | `test_round15_smart_diagnosis_hardening::test_sokara_doctor_zero_emojis` | scan file |

Selain itu ada **8 test scan statis** yang masing-masing mem-parse ulang seluruh `core/` dan `ui/` (AST atau `marshal`): `test_pacer_caller_coverage`, `test_exception_hygiene_scan`, `test_round24` (AST), `test_round25` (ikon), `test_round26` (atribut `session_journal`), `test_round28`, `test_round29` (`co_consts`), `test_round15` (emoji). Tiap file di-parse berulang kali per run.

Ada juga **thread latar yang bocor**: di 6 test, waktu tunggu thread latar melebihi durasi test itu sendiri (sampai 15 detik). Artinya thread dari test sebelumnya masih hidup, bangun berkala, dan ikut berebut CPU dengan test berikutnya. Contoh: `test_r19_05_dpm_watchdog...`, `test_r17_03_memory_policy...`, `test_r29_01_negative_emulator...`.

### 3.3 Rencana (urut dikerjakan; tidak ada test yang dihapus)

#### T1. Ukur dulu di Windows, dengan timing bawaan runner
- `tests/run_all_tests.py`: tambah `TimedResult` (catat durasi tiap test), lalu di akhir cetak 25 test paling lambat dan total per modul. Simpan JSON ke `scratch/test_timing/last_run.json` (folder `scratch/` sudah ada; jangan menulis ke `core/` atau `ui/`).
  ```python
  class TimedResult(unittest.TextTestResult):
      def startTest(self, test):
          self._t0 = time.perf_counter(); super().startTest(test)
      def stopTest(self, test):
          self.durations.append((test.id(), time.perf_counter() - self._t0)); super().stopTest(test)
      def __init__(self, *a, **k):
          super().__init__(*a, **k); self.durations = []
  ```
- Jalankan sekali sebelum perubahan apa pun, tulis angka "sebelum" di laporan. Semua perbaikan di bawah dinilai dari angka ini.

#### T2. Tutup lubang subprocess (= R32-01)
- Selain menutup risiko, ini juga menghemat 27 proses eksternal.

#### T3. Disk cepat di mode test
- `conftest_guard.py`: kalau `SOKARA_TEST == "1"` dan `SOKARA_TEST_DURABLE_IO != "1"`, ganti `os.fsync` dengan no-op:
  ```python
  _orig_fsync = os.fsync
  def _test_fsync(fd):
      if os.environ.get("SOKARA_TEST_DURABLE_IO") == "1":
          return _orig_fsync(fd)
      return None
  os.fsync = _test_fsync
  ```
- Test yang memang menguji ketahanan crash (`test_atomic_save_crash_safety`, `test_persistence_corruption`, `test_journal_resilience`, `test_crash_recovery`) memasang `patch.dict(os.environ, {"SOKARA_TEST_DURABLE_IO": "1"})` di `setUp`.
- Kode produksi TIDAK diubah, jadi aplikasi asli tetap `fsync`.

#### T4. Scan proses palsu secara default
- `conftest_guard.py`: `psutil.process_iter` mengembalikan daftar kecil (proses test itu sendiri saja), kecuali `psutil._ALLOW_REAL_PROCESS_SCAN = True`:
  ```python
  _orig_iter = psutil.process_iter
  def _test_process_iter(attrs=None, ad_value=None):
      if getattr(psutil, "_ALLOW_REAL_PROCESS_SCAN", False):
          return _orig_iter(attrs, ad_value)
      me = psutil.Process(os.getpid())
      if attrs:
          me.info = me.as_dict(attrs=attrs, ad_value=ad_value)
      return iter([me])
  psutil.process_iter = _test_process_iter
  ```
- Hampir semua test sudah mem-mock `process_iter` sendiri. Mock lokal tetap menang, karena `patch` mengganti atribut yang sama.
- Langkah aman: jalankan suite, kumpulkan test yang jadi merah, lalu untuk masing-masing pilih: (a) mock eksplisit (disarankan), atau (b) set `_ALLOW_REAL_PROCESS_SCAN` di test itu saja. Catat daftarnya di laporan.

#### T5. Hilangkan sleep sungguhan di 5 test terlambat
- `test_midgame_profile_switching` test_01, test_06, test_07: ganti tunggu berbasis `time.sleep` dengan `threading.Event` / `QThread.wait()` pada worker yang ditunggu, atau patch `time.sleep` di modul worker (`patch("ui.main_window.time.sleep")` / modul yang tepat) supaya instan. Kurangi jumlah iterasi "rapid switch" dari puluhan ke 5. Perilaku yang diuji (tidak ada worker bocor) tetap terbukti.
- `test_dashboard_pacer_harmony::test_profile_boost_pacer_target_integration` dan `test_round20::test_coalescing_rapid_clicks...`: sama.
- Target: masing-masing di bawah 0,3 detik.

#### T6. Tutup thread yang bocor
- Tiap test yang menyalakan sentinel, drift monitor, DPM watchdog, audio watchdog, streaming monitor, `PacerDispatcher`, atau `PrecisionPacerEngine` wajib `self.addCleanup(<fungsi stop>)` tepat setelah start.
- `tests/__init__.py` atau runner: setelah tiap modul selesai, catat `threading.enumerate()` selain `MainThread`. Kalau ada thread non-daemon tertinggal, cetak `[LEAK] <nama thread> dari <modul>`. Mulai sebagai peringatan dulu; setelah bersih, jadikan gagal.

#### T7. Satu indeks kode untuk semua test scan statis
- File baru `tests/_code_index.py`:
  ```python
  import ast, functools, glob, marshal, os
  ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  @functools.lru_cache(maxsize=None)
  def py_ast(rel_path):
      with open(os.path.join(ROOT, rel_path), encoding="utf-8") as f:
          return ast.parse(f.read())
  @functools.lru_cache(maxsize=None)
  def pyc_code(rel_path):
      with open(os.path.join(ROOT, rel_path), "rb") as f:
          f.read(16); return marshal.load(f)
  @functools.lru_cache(maxsize=None)
  def files(pattern):
      return tuple(sorted(os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, pattern))))
  ```
- 8 test scan statis memakai fungsi ini. Hasil parse dipakai bersama dalam satu proses.

#### T8. MainWindow cukup dibuat sekali per kelas test
- 7 modul membuat `MainWindow(...)` (paling banyak `test_dashboard_audit_and_optimizations`, 5 kali). Untuk test yang hanya membaca/memeriksa widget, pindahkan pembuatan ke `setUpClass` dan tutup di `tearDownClass`. Test yang menguji lifecycle (buka/tutup jendela) tetap membuat sendiri.

#### T9. Runner paralel
- `python tests/run_all_tests.py --jobs N` (default `N = max(2, min(6, os.cpu_count() - 2))`, jadi 6 di Ryzen 7 3700X).
- Cara kerja:
  1. Daftar modul `test_*.py` dibagi ke N kelompok, diseimbangkan memakai durasi dari `scratch/test_timing/last_run.json` (algoritma greedy: modul terlama masuk ke kelompok yang totalnya paling kecil).
  2. Tiap kelompok dijalankan sebagai proses terpisah: `python -m unittest tests.<modA> tests.<modB> ...`, dengan env sendiri: `SOKARA_TEST=1`, `SOKARA_TEST_TEMP_ROOT=<mkdtemp unik>`, `APPDATA`/`LOCALAPPDATA` di dalam temp itu, dan `QT_QPA_PLATFORM=offscreen`.
  3. Runner induk menunggu semua, menggabungkan hasil (jumlah run/gagal/error), dan exit code 1 kalau ada yang gagal.
- Kalau `--jobs 1`, perilaku sama persis dengan sekarang (untuk debugging).
- Risiko yang harus dicek: test yang menulis ke lokasi bersama di luar temp (misal `core/rtss_test_runtime`). Pastikan `get_rtss_runtime_dir()` di mode test memakai `SOKARA_TEST_TEMP_ROOT` (sudah begitu) dan tidak ada test lain yang menulis ke `tests/` atau `scratch/` dengan nama tetap.

#### T10. Dua tingkat run
- `--quick`: lewati modul yang ditandai lambat. Penanda: konstanta modul `TEST_TIER = "slow"` (UI MainWindow, thread lifecycle, scan statis, subprocess). Dipakai Antigravity setiap selesai mengubah satu hal.
- Default (tanpa flag): full suite paralel. WAJIB hijau sebelum build (aturan DoD tidak berubah).
- Aturan AGENTS.md ditambah: "Selama mengerjakan: `--quick`. Sebelum build: full. Laporan mencantumkan waktu keduanya."

### 3.4 Perkiraan hasil

| Tahap | Perkiraan waktu di Windows (752 test) |
|---|---|
| Sekarang | sekitar 3 menit (diukur ulang di T1) |
| Setelah T2-T5 | sekitar 50-70 detik |
| + T6-T8 | sekitar 40-55 detik |
| + T9 paralel 6 proses | sekitar 15-25 detik |
| `--quick` | sekitar 8-15 detik |

Angka di atas perkiraan dari pengukuran sandbox dan jumlah operasi. Angka sebenarnya wajib diukur dengan T1 sebelum dan sesudah, lalu ditulis di laporan.

### 3.5 Yang TIDAK boleh dilakukan demi kecepatan
- Menghapus atau menonaktifkan test (Zero Deletion; cakupan regresi R4-R31 adalah aset).
- Menambah `skip` tanpa alasan platform yang sah.
- Mematikan guard keamanan (`conftest_guard`) atau isolasi APPDATA.
- Mengubah kode produksi hanya supaya test lebih cepat (contoh: cabang `if SOKARA_TEST` baru di `core/`). Semua percepatan dilakukan di `tests/`.

---

## 4. Checklist untuk Antigravity

- [ ] Tulis laporan R31 yang tertinggal (termasuk catatan perubahan 14 Okt)
- [ ] R32-01 Guard `subprocess.Popen` + perbaiki 5 test rollback + test guard
- [ ] R32-02 Restore core parking/WerSvc dilewati tanpa backup + bersihkan backup setelah restore + test
- [ ] T1 Ukur "sebelum" dengan runner bertiming
- [ ] T3, T4, T5, T6, T7, T8 (urut)
- [ ] T9 runner paralel + T10 `--quick`
- [ ] Ukur "sesudah", tulis tabel sebelum/sesudah per tahap di laporan
- [ ] Jumlah test sebelum dan sesudah HARUS sama (atau bertambah); 0 gagal
- [ ] Build ulang SEKALI
- [ ] Laporan: `docs/audit/R32/R32_antigravity_report_verifikasi-r31-dan-optimasi-test.md`, tanpa emoji

## 5. Untuk Bos

1. Sekali saja, cek setting core parking di power plan (lihat R32-01 poin 4). Kalau Bos tidak pernah mengubahnya, tidak perlu melakukan apa-apa.
2. Setelah R32 selesai, minta Antigravity menyertakan tabel waktu test "sebelum vs sesudah". Target: di bawah 20 detik untuk `--quick`, di bawah 45 detik untuk full.
