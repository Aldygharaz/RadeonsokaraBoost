# AUDIT_FIX_ROUND5_CRASH_JITTER.md — Crash Mendadak + Jitter Parah (Sokara Boost Radeon)

> Untuk: AI coding agent (Antigravity). Baca `CLAUDE.md` dan `AGENTS.md` di root SEBELUM mengubah apa pun.
> Konteks: Round 4 (`AUDIT_FIX_ROUND4.md`) sudah diterapkan. Dokumen ini adalah audit lanjutan atas laporan user.
> Laporan user: "app Sokara tiba-tiba crash di tengah pemakaian, lalu jittering/lag parah. Setelah app dibuka lagi dan masuk game, smooth lagi (masih ada sedikit jitter)."
> Sesi game terakhir user (dari `%APPDATA%\FPSBooster\sessions`): Battlefield 6 (`bf6.exe`), 19:01:59 s/d 19:27:48 (25,8 menit), 2026-10-06.

---

## 0. ATURAN MUTLAK (sama seperti sebelumnya, tetap berlaku)

1. DILARANG menyentuh/menambah BCD edit (`bcdedit`).
2. DILARANG menghapus file (`rm`, `del`, `Remove-Item`, `unlink`, `os.remove`, `shutil.rmtree`). Rename/pindah ke `backups/` atau `scratch/`.
3. DILARANG emoji sebagai icon UI PyQt6.
4. Registry: baca nilai lama -> simpan ke `settings_store` -> verifikasi -> baru tulis. Restore = nilai persis; `DeleteValue` hanya jika `NOT_PRESENT`. Pakai `core/registry_backup.py`.
5. Core 14 & 15 = Audio Sanctuary, tidak boleh dialokasikan ke game.
6. Semua request affinity lewat `core/affinity_arbiter.py` + hierarki prioritasnya.
7. Semua subprocess lewat `core/safe_exec.py` (`CREATE_NO_WINDOW`, `stdin=DEVNULL`).
8. Logging pakai `flight_recorder.record_event(subsystem, event_type, message, level, data)`. `log_event` tidak ada.
9. Tiap perbaikan wajib punya regression test baru di `tests/` dan `python tests\run_all_tests.py` harus 0 failures / 0 errors.
10. Modul `.pyc`-only (`optimizer`, `profiles`, `settings_store`, `telemetry_worker`, `native_api`, `daemon`, `auto_islc`, `ui/main_window`, dll) tidak bisa diedit. Patch lewat `core/__init__.py` / `ui/__init__.py` atau wrapper di `.py`. Inspeksi dengan `dis`.

---

## 1. BUKTI YANG SUDAH ADA (jangan diulang, gunakan sebagai dasar)

| # | Bukti | Sumber | Arti |
|---|---|---|---|
| E1 | Windows Event 1000: `python.exe` crash, **exception 0xC0000005 (access violation), faulting module `QtCore.pyd`, fault offset `0x156d6a`**, persis sama di 5 kejadian | `logs/diagnostic_bundle_20261006_185807.json` -> `error_triage.windows_event_log_errors` | Crash NATIVE di Qt, bukan exception Python. Offset identik = satu jalur kode yang deterministik. |
| E2 | Waktu 5 crash (lokal, UTC+7): 18:33:52, 18:40:17, 18:50:27, 18:55:29, 18:57:58 | idem (epoch ms -> waktu) | Berdekatan dengan edit file Antigravity (mtime `ui/__init__.py` 18:38, `dynamic_scheduler.py` 18:45, `realtime_game_sentinel.py` 18:56). Kemungkinan besar crash ini muncul saat test suite / doctor dijalankan. |
| E3 | `crash.log` ABSEN dan tidak ada `blackbox_crash_*.json` di `%APPDATA%\FPSBooster\` | doctor + listing folder | `main.py` hanya menangkap exception Python (`sys.excepthook`). Crash native tidak meninggalkan jejak apa pun. **Tidak ada `faulthandler` di repo.** |
| E4 | Doctor menyimpulkan crash ini sebagai "Check Radeon GPU driver stability" | `error_triage.actionable_root_causes[2]` | Hint salah: modul pelaku adalah `QtCore.pyd`, bukan driver GPU. |
| E5 | `settings.json` real berisi `test_key`, `test_backup_*`; tests memanggil `settings_store.set_setting("backup_*", None)` langsung | `%APPDATA%\FPSBooster\settings.json`, `tests/test_bug_hunt_r3_verification.py` (baris 50-52, 85-87, 119-120, 153-154, 190, ...) | Test suite menulis ke settings.json ASLI user dan MENGHAPUS backup registry asli. |
| E6 | `RAMMap Standby Cache: 139755.5 MB` padahal RAM total 15,93 GB; `standby_priorities_mb[7] = 129366 MB` | diagnostic bundle `live_pipeline.memory` | Angka mustahil (> total RAM). Parser standby list salah (unit/struct). |
| E7 | Sesi `bf6.exe` 19:01:31 -> 19:01:32 (1 detik), lalu 19:01:59 -> 19:27:48; `post_boost.cpu_percent = 75.2` pada sesi kedua | `sessions/session_20261006_1901*.json` | Siklus boost/restore bisa terpicu singkat berulang (flap) dan boost sendiri tampak membebani CPU. |
| E8 | `flight_anomaly_*.json` di `logs/` berisi PID palsu (`1234 DeltaForceClient`, python.exe dikunci ke core [0,1]) | `logs/flight_anomaly_20261005_141002.json`, `..._20261006_013055.json` | Dump berasal dari fixture test, tetapi doctor melaporkannya sebagai anomali frametime NYATA (false positive HIGH). |

**Batasan bukti (jujur):** Event Log hanya diambil sampai 18:58, SEBELUM sesi BF6 (19:01-19:27). Crash yang dialami user saat bermain belum terkonfirmasi di log. Tugas 0 di bawah wajib mengambil bukti itu sebelum menyimpulkan.

---

## 2. MEKANISME GEJALA (hipotesis utama, keyakinan sedang-tinggi)

Urutan: **crash native -> semua state yang hanya hidup di dalam proses hilang / state yang butuh restore tertinggal -> jitter -> relaunch app -> sentinel menerapkan ulang -> smooth.**

State yang HILANG saat proses mati (penyebab lag mendadak):
- Timer resolution 0.5ms (`NtSetTimerResolution` + `timeBeginPeriod(1)`): di Windows 10 2004+/11 permintaan timer bersifat per-proses. Proses mati = permintaan hilang, resolusi kembali ke default (sering 15,6 ms jika game tidak meminta sendiri). Hasil `diagnostic` build 26300 menunjukkan timer `1.000ms` saat app tidak jalan.
- Re-pin affinity drift, watchdog audio sanctuary, drift monitor arbiter, GPU DPM watchdog (semua thread di dalam proses).

State yang TERTINGGAL tanpa restore (penyebab lag yang menetap sampai app dibuka lagi):
- `anti_stutter.pause_background_services()` menjalankan `sc stop DiagTrack/WSearch/SysMain`. Flag `_services_paused` hanya di memori. Jika proses mati, service **tetap berhenti** sampai ada yang `net start`. Tidak ada jurnal dan tidak ada recovery saat startup.
- `ProActiveSchedulerWorker._deprioritized_pids`: proses background yang diturunkan prioritasnya tidak dikembalikan jika proses mati.
- Lock GPU floor (`gpu_clock_lock` + registry PP_*), `gpu_floor_locked = true` di `settings.json` stale.
- Tidak ada satu pun kode "reconcile pada startup" (grep `startup|recover|dirty|stale` pada `core/__init__.py`, `ui/__init__.py`, `main.py` kosong).

---

## 3. TASK LIST (urut prioritas)

### T0 [WAJIB PERTAMA] Tangkap bukti crash native dan temukan jalur kode pelaku

Tidak ada perbaikan sebelum ini selesai.

1. Aktifkan `faulthandler` secara permanen:
   - `main.py`: sebelum `QApplication(...)`, buka file `%APPDATA%\FPSBooster\logs\fault.log` (mode append, simpan handle di `sys._rb_fault_fh` agar tidak di-GC) lalu `faulthandler.enable(file=fh, all_threads=True)`.
   - Pasang `QtCore.qInstallMessageHandler(...)` yang menulis semua pesan Qt (warning/critical/fatal) ke `flight_recorder` dan `fault.log`. Pesan seperti "QObject::startTimer: Timers cannot be started from another thread", "QThread: Destroyed while thread is still running", "QObject::connect: Cannot queue arguments" adalah petunjuk langsung.
   - Jangan membuat dump WER via registry (melanggar aturan #4 kecuali pakai pola backup). `faulthandler` sudah cukup.
2. Reproduksi di test: jalankan `python -X faulthandler -X dev tests\run_all_tests.py` dan catat stack Python saat access violation. Bisect per modul: `python -X faulthandler -m unittest tests.<modul> -v` untuk semua `tests/test_*.py` sampai ketemu modul yang membuat `python.exe` mati dengan 0xC0000005. Catat modul dan fungsi di `scratch/round5_notes.md`.
3. Ambil bukti sesi BF6: jalankan PowerShell (via `core.safe_exec` atau manual):
   `Get-WinEvent -FilterHashtable @{LogName='Application';Id=1000,1001;StartTime='2026-10-06 19:00'} | fl TimeCreated,Message`
   dan periksa `C:\ProgramData\Microsoft\Windows\WER\ReportArchive\` (hanya baca). Cocokkan waktu crash dengan 19:01-19:27 dan dengan `Faulting process id`. Jika ada crash di rentang itu dan modulnya sama (`QtCore.pyd` offset `0x156d6a`), jalur kode di app produksi sama dengan yang di test.
4. Tersangka yang harus diperiksa (urut kecurigaan):
   a. `QThread.terminate()` di `ui/__init__.py` (`_safe_refresh_game_cards`, `_hardened_full_system_teardown`, art_workers). `ArtWorker` (`core/game_art_fetcher.py`) **tidak punya `stop()`**, jadi cabang `terminate()` yang dipakai, saat thread bisa sedang di dalam `urllib.request.urlopen` (I/O + alokasi heap). Terminate di tengah mutex/heap = korupsi heap = AV di Qt belakangan. Ditambah `self.art_workers.clear()` membuang referensi QThread yang masih jalan.
   b. `tests/test_close_event_lifecycle.py::test_telemetry_worker_stop_wakes_loop_and_exits_rapidly`: memanggil `TelemetryWorker.run()` dari `threading.Thread` biasa (bukan QThread yang di-start), tanpa `QApplication`, lalu `stop()` memanggil `wait()` pada QThread yang belum pernah start. Menyentuh QObject/sinyal dari thread non-Qt.
   c. Test yang membuat `MainWindow` asli dan membiarkan worker QThread hidup saat objek di-GC / saat `os._exit` di `run_all_tests.py`.
   d. Emit sinyal dari `threading.Thread` ke slot widget (mis. `dynamic_scheduler` thread `PauseServicesWorker`, `RestoreBgPrioWorker` memanggil kode yang menyentuh UI).
   e. `RealtimeGameSentinel.__init__` menyimpan `self` ke global `_SENTINEL_INSTANCE` yang tidak pernah dibersihkan: objek C++ sudah dihapus, global masih memegang wrapper Python (use-after-free jika dipanggil lagi).
5. Setelah pelaku ditemukan, perbaiki dan tambah test regresi spesifik. Kriteria selesai: `python -X faulthandler tests\run_all_tests.py` selesai TANPA ada event 1000 baru di Event Log, dan exit code 0.

**Test baru:** `tests/test_native_crash_guards.py`
- Pemindai AST: tidak ada `QThread.terminate()` di `ui/` dan `core/` (allowlist kosong). Semua worker QThread punya `stop()` berbasis event + `requestInterruption()`, tidak ada `.terminate()` sebagai fallback tanpa `wait()`.
- `ArtWorker` punya `stop()` dan menghormati `isInterruptionRequested()`; `_safe_refresh_game_cards` tidak membuang referensi worker yang `isRunning()`.
- `_SENTINEL_INSTANCE` dibersihkan di `stop()`/`finished`.
- `main.py` mengaktifkan `faulthandler` dengan file di `%APPDATA%\FPSBooster\logs` (uji dengan `APPDATA` sementara).

---

### T1 [CRITICAL] Recovery setelah crash (dirty-session journal + reconcile saat startup)

**Masalah:** state yang tertinggal (service berhenti, prioritas turun, GPU floor lock, flag stale) tidak pernah dipulihkan jika proses mati mendadak. Ini penyebab lag menetap tepat seperti laporan user.

**Perbaikan:**
1. Jurnal sesi di `settings_store` (atau file JSON atomik terpisah di `%APPDATA%\FPSBooster\session_journal.json`, ditulis lewat `_hardened_atomic_save_json`): `{"dirty": true, "since": ts, "services_stopped": [...], "deprioritized": [...], "gpu_floor_locked": bool, "timer_locked": bool}`. Tulis SEBELUM tiap tindakan yang mengubah state (sc stop, nice, lock GPU), bersihkan (`dirty=false`) hanya setelah restore terverifikasi.
2. `anti_stutter.pause_background_services()`: catat service yang BENAR-BENAR berhasil dihentikan ke jurnal sebelum/sesudah `sc stop`; `resume_background_services()` memulihkan daftar dari jurnal, bukan konstanta. Pertimbangkan HAPUS `SysMain` dan `WSearch` dari daftar pause (menghentikan SysMain/Prefetch di tengah game menambah hard-fault; manfaatnya tidak sebanding). Jika tetap dipertahankan, wajib lewat jurnal.
3. Reconcile saat startup (di `main.py` setelah mutex & sebelum `MainWindow`, atau di patch `core/__init__.py`): jika jurnal `dirty=true` atau ada service di `BACKGROUND_GAME_SERVICES` berstatus STOPPED sedangkan tidak ada game aktif -> `resume_background_services()`, `restore_gpu_clock_floor(source="recovery")`, kembalikan prioritas proses yang tercatat, reset flag stale (`gpu_floor_locked`, `timer_resolution_locked`) sesuai state nyata. Catat `record_event("RECOVERY", "CRASH_RECONCILE", ..., level="WARN")`.
4. Saat game masih berjalan ketika app start ulang (kasus user): sentinel harus langsung mendeteksi game yang sudah berjalan dan menerapkan lock + timer 0.5ms dalam < 2 detik (cek `_scan_running_processes` yang baru jalan tiap 5 detik; turunkan jeda pertama saat startup).
5. Opsional tapi dianjurkan: proses penjaga kecil (guardian) yang memantau PID app dan, bila app mati tanpa `clean_exit`, menjalankan langkah restore (resume services, restore GPU lock via `registry_backup`) lalu meluncurkan ulang app dengan `--minimized`. `launcher.exe` sudah ada di root; evaluasi memakainya. Semua tetap lewat `safe_exec` dan pola backup registry.

**Test baru:** `tests/test_crash_recovery.py` (tanpa registry/service riil; patch `safe_exec.run_silent`, `winreg`, `psutil`, dan **redirect APPDATA ke folder sementara**):
- Jurnal ditulis sebelum `sc stop`; kegagalan tulis jurnal membatalkan pause (fail-closed).
- Startup dengan jurnal `dirty=true`: `net start` dipanggil untuk tiap service di jurnal, GPU floor di-restore, jurnal bersih.
- Startup tanpa jurnal tetapi service STOPPED dan tidak ada game: service dihidupkan kembali.
- `resume_background_services` memakai daftar dari jurnal.

---

### T2 [HIGH] Parser standby list salah -> kemungkinan purge berulang (sumber stutter)

**Bukti:** E6. `core/anti_stutter.check_and_auto_purge_standby()`: `if free_mb < min_free_ram_mb and standby_est_mb > max_standby_mb: native_api.native_purge_standby_memory()`. Dengan `standby_est_mb` ~139.755 MB (bogus), kondisi kedua SELALU benar; purge hanya ditentukan `free_mb < 2048`. Di RAM 16 GB saat bermain game, free RAM memang sering < 2 GB (laporan: free_zero 1,33 GB). Purge standby berulang saat gameplay membuang file cache aset game -> hard fault -> hitch. Ini cocok dengan "masih ada jitter".

**Perbaikan:**
1. Bongkar `core/auto_islc.pyc` (`get_standby_list_mb`) dan pembaca standby di `core/debug_inspector`/telemetri yang menghasilkan `standby_priorities_mb`: temukan salah unit/struct (kemungkinan `SYSTEM_MEMORY_LIST_INFORMATION` dibaca 32-bit vs 64-bit, atau halaman vs byte). Karena `.pyc`, perbaiki dengan wrapper di `core/__init__.py`/`anti_stutter.py`.
2. Sanity clamp: jika `standby_est_mb > total_ram_mb` atau negatif -> anggap tidak valid, log `record_event("ISLC","STANDBY_READING_INVALID",...)`, fallback ke `available - free` yang sudah ada.
3. Guard purge: cooldown minimal 60 detik antar purge; JANGAN purge saat game aktif/foreground kecuali `available_mb < 512`; setiap purge dicatat ke flight_recorder dengan nilai free/standby.
4. Periksa `ISLCWorker`/`auto_islc.pyc` untuk interval polling dan pastikan memakai `check_and_auto_purge_standby` yang sama (bukan jalur kedua tanpa guard).

**Test baru:** `tests/test_islc_purge_guard.py`: standby bogus (> total RAM) -> tidak purge dan ada log; cooldown mencegah purge kedua dalam 60 detik; game aktif + available > 512 MB -> tidak purge; kondisi sah (free < 2048 dan standby masuk akal > 3500) -> purge sekali.

---

### T3 [HIGH] Test suite menulis ke settings.json ASLI dan menghapus backup registry asli

**Bukti:** E5, E8. Tests memanggil `settings_store.set_setting("backup_*", None)` dan fungsi apply/restore tanpa mengisolasi `%APPDATA%`. `settings.json` real memuat `test_key = 123`, `test_backup_*`, dan banyak `backup_* = null` (net, fzp, tdr, gpu...) padahal `tweak_network_opt`, `dscp_qos_active`, `wasapi_audio_active`, `timer_resolution_locked`, `gpu_floor_locked` bernilai `true`. Artinya backup nilai asli kemungkinan hilang sementara tweak tetap aktif: restore tidak bisa mengembalikan nilai asli user. Selain itu dump flight recorder dari fixture test masuk ke `logs/` dan dibaca doctor sebagai anomali nyata.

**Perbaikan:**
1. Isolasi total: `tests/__init__.py` (sudah ada) HARUS, sebelum import `core`/`settings_store`, mengatur `os.environ["APPDATA"]` (dan `LOCALAPPDATA`) ke `tempfile.mkdtemp()` dan mengarahkan logs dir flight_recorder/doctor ke folder sementara itu. Lakukan hal sama di bagian paling atas `tests/run_all_tests.py` (sebelum `unittest discover`). Periksa bagaimana `settings_store.pyc`/`profiles.pyc` menentukan path (`dis`), karena bisa dihitung saat import: pastikan env diset sebelum import pertama.
2. Tambahkan guard di `settings_store` wrapper (via `core/__init__.py`): jika proses berjalan di bawah `unittest` (`"unittest" in sys.modules` / `PYTEST_CURRENT_TEST` / env `SOKARA_TEST=1`) dan path settings menunjuk ke `%APPDATA%\FPSBooster` asli, raise/abort dengan pesan jelas.
3. JANGAN memperbaiki data user dengan menebak. Buat skrip READ-ONLY `scratch/audit_registry_vs_backup.py` (tidak menulis registry/settings) yang mencetak: nilai registry saat ini untuk semua kunci yang disentuh tweak vs isi `backup_*` di `settings.json`, serta daftar tweak yang aktif tanpa backup. Berikan hasilnya ke user untuk keputusan. Sebelum menyentuh `settings.json`, buat salinan `settings.json.pre-round5-<timestamp>` (copy, bukan hapus). Kunci `test_*` boleh dipindahkan keluar (tulis ulang JSON secara atomik setelah salinan dibuat), tanpa menyentuh `backup_*`.
4. Doctor: abaikan `flight_anomaly_*.json` yang berisi PID/nama fixture, atau tandai `source="test_fixture"`; jangan memberi severity HIGH tanpa bukti sesi nyata.

**Test baru:** `tests/test_test_isolation.py`: setelah import suite, `settings_store` path berada di bawah direktori sementara, bukan `%APPDATA%\FPSBooster` asli; `flight_recorder` dump dir bukan `logs/` repo; menjalankan `set_setting("backup_x", None)` tidak mengubah file asli (bandingkan hash `settings.json` asli sebelum/sesudah, dibaca saja).

---

### T4 [MEDIUM] Boost/restore flapping pada deteksi game

**Bukti:** E7 (sesi 1 detik). Setiap `game_focused` memicu pipeline berat (`sc stop` x3 dengan timeout 2,5 detik, registry apply, purge, lock GPU) dan setiap `game_unfocused` memicu restore penuh. Launcher/stub proses (`bf6.exe` yang spawn lalu keluar, anti-cheat bootstrap) membuat siklus ini cepat berulang dan mengubah state registry/service berkali-kali.

**Perbaikan:**
- Debounce di `RealtimeGameSentinel`: boost berat baru dijalankan setelah proses game hidup >= 3 detik dan menjadi foreground/memiliki window; restore ditunda grace period 8-10 detik, dibatalkan bila PID game baru dengan judul sama muncul dalam grace.
- Satukan pemanggilan `restore_*` menjadi satu jalur idempoten dengan lock (hindari restore ganda dari sentinel + UI + daemon).
- Catat durasi pipeline boost ke flight_recorder (mulai/selesai); investigasi `post_boost.cpu_percent = 75.2` (apakah `_do_boost`/purge/scan berjalan di thread yang bersaing dengan game?). Pastikan pipeline boost TIDAK berjalan di core 0-7 saat game aktif jika tidak perlu (gunakan arbiter, bukan memaksa).

**Test baru:** `tests/test_sentinel_debounce.py`: proses hidup < 3 detik tidak memicu boost berat; start-stop-start dalam grace tidak memicu restore; restore hanya sekali walau dipanggil dari tiga sumber.

---

### T5 [MEDIUM] Doctor: triase crash salah arah

- `core/sokara_doctor.py` (`windows_event_log_errors` / `actionable_root_causes`): parse `Faulting module name`, `Exception code`, `Fault offset`. Jika modul `QtCore.pyd|Qt6*.dll|python311.dll` -> root cause "Native crash di Qt/Python (cek `fault.log`, thread/lifecycle Qt)", bukan "driver GPU". Kelompokkan kejadian dengan modul+offset sama dan tampilkan jumlah + rentang waktu.
- Ambil lebih dari 5 event dan filter berdasarkan waktu sesi terakhir (`sessions/*.json`) agar crash saat game tidak terpotong.
- Sertakan isi tail `fault.log` (50 baris terakhir) dalam bundle diagnostik.

**Test baru:** `tests/test_doctor_crash_triage.py`: event 1000 dengan `QtCore.pyd` menghasilkan hint Qt, bukan GPU; event identik dikelompokkan; tail `fault.log` dimasukkan.

---

### T6 [LOW / VERIFIKASI] Catatan lain dari data

- `startup_validator` menandai `DirectXUserGlobalSettings: VRROptimizeEnable=1` sebagai HIGH (klaim: memicu crash driver Wallpaper Engine dan stutter emulator). Nilai itu ADALAH nilai asli user (ada di `backup_dx_DirectXUserGlobalSettings`). Jangan menimpa otomatis; hanya tampilkan sebagai saran opsional dan jelaskan bahwa ini heuristik, bukan bukti.
- Doctor dijalankan tanpa elevasi (`Elevated: False`); tweak HKLM akan gagal bila app tidak dijalankan sebagai admin. Pastikan semua `safe_registry_apply` yang gagal karena izin dicatat jelas (`REGISTRY_APPLY_FAILED`) dan UI menampilkan status "tidak diterapkan", bukan "aktif".
- `settings.json`: `tweak_gpu_clock=false` tetapi `gpu_floor_locked=true`. Reconcile flag ini dari state nyata saat startup (T1).

---

## 4. URUTAN KERJA YANG DISARANKAN

1. T0 (bukti + faulthandler + reproduksi) -> laporkan modul/fungsi pelaku sebelum lanjut.
2. T3 (isolasi test) SEBELUM menjalankan suite berulang, supaya data user tidak makin rusak.
3. T1 (recovery) dan T2 (standby guard) paralel.
4. T4, T5, T6.
5. Jalankan `python -X faulthandler tests\run_all_tests.py`, lalu `python sokara_doctor.py --all`; pastikan tidak ada Event 1000 baru dan `fault.log` kosong.

## 5. VERIFIKASI MANUAL DI MESIN USER (tidak bisa dibuktikan lewat unit test)

- Ukur timer: `clockres` (Sysinternals) saat app jalan vs setelah proses app di-kill (`taskkill /F /PID <pid>` pada app uji, BUKAN pada game): bandingkan "Current timer interval".
- Setelah kill paksa saat game berjalan: cek `Get-Service SysMain,WSearch,DiagTrack` (harus kembali Running setelah reconcile T1) dan jalankan ulang app: harus pulih < 2 detik.
- PresentMon/CapFrameX pada BF6 dengan dan tanpa ISLC purge aktif untuk memastikan T2 mengurangi hitch.

## 6. Definition of Done

- [ ] T0: pelaku crash native teridentifikasi, `fault.log` aktif, suite berjalan tanpa Event 1000 baru
- [ ] T1-T5 selesai, masing-masing punya test baru yang lulus
- [ ] `python tests\run_all_tests.py`: 0 failures, 0 errors
- [ ] Test suite tidak lagi menyentuh `%APPDATA%\FPSBooster` asli (T3), dibuktikan oleh test isolasi
- [ ] Tidak ada file dihapus (`git status` tanpa status `D`), tidak ada `bcdedit`, tidak ada emoji UI baru
- [ ] Laporan akhir: tabel task, status, file diubah, test baru, hasil suite, plus temuan T0 (stack/modul pelaku)
