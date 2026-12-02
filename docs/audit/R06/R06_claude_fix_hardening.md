# AUDIT_FIX_ROUND6_HARDENING.md — Audit Round 6 (Concurrency, 24/7 Tray, Anti-Cheat/24H2, Session Journal)

> Untuk: AI coding agent (Antigravity). Baca `CLAUDE.md` dan `AGENTS.md` SEBELUM mengubah apa pun.
> Dasar audit: pembacaan kode terbaru setelah Round 5 (318 test dilaporkan PASS), `AUDIT_HANDOVER_ROUND6.md`, serta log dan data nyata dari PC user.
> **Batasan jujur:** audit statis. Test suite TIDAK dijalankan oleh auditor. Perilaku Windows 11 Build 26300 dan anti-cheat kernel TIDAK bisa dibuktikan dari kode; item bertanda "VERIFIKASI" wajib diukur di mesin. Nomor baris berasal dari salinan saat audit dan bisa meleset beberapa baris.

---

## 0. ATURAN MUTLAK (tetap berlaku)

1. DILARANG menyentuh/menambah BCD edit (`bcdedit`).
2. DILARANG menghapus file (`rm`, `del`, `Remove-Item`, `unlink`, `os.remove`, `shutil.rmtree`). Rename/pindah ke `backups/` atau `scratch/`.
3. DILARANG emoji sebagai icon UI PyQt6.
4. Registry: baca nilai lama -> simpan ke `settings_store` -> verifikasi -> baru tulis. Restore = nilai persis; `DeleteValue` hanya jika `NOT_PRESENT`. Pakai `core/registry_backup.py`.
5. Core 14 & 15 = Audio Sanctuary, tidak boleh dialokasikan ke game.
6. Semua request affinity lewat `core/affinity_arbiter.py` + hierarki prioritasnya.
7. Semua subprocess lewat `core/safe_exec.py` (`CREATE_NO_WINDOW`, `stdin=DEVNULL`).
8. Logging: `flight_recorder.record_event(subsystem, event_type, message, level, data)`.
9. Tiap perbaikan wajib punya regression test baru di `tests/`; suite harus 0 failures / 0 errors. Test TIDAK boleh menyentuh `%APPDATA%\FPSBooster` asli, registry asli, atau service asli.
10. Modul `.pyc`-only tidak bisa diedit; patch lewat `core/__init__.py` / `ui/__init__.py` atau wrapper `.py`.

---

## 1. RINGKASAN TEMUAN

| ID | Severity | Area | Ringkas |
|---|---|---|---|
| R6-01 | **Critical** | 24H2 / timer | Flag `IGNORE_TIMER_RESOLUTION` terbalik (`StateMask=0x4` = proses MENGABAIKAN request timer). Dipasang ke PID game dan proses Sokara sendiri. Test ikut mengunci perilaku yang salah. |
| R6-02 | High | Concurrency | `_SYSTEM_RESTORED` ditulis tanpa lock, hanya sentinel yang me-reset, restore bisa menimpa sesi baru, gagal pun dianggap sukses, dan memblokir thread sentinel. |
| R6-03 | High | Concurrency / service | Pause/resume service tidak tersinkron di 4 titik panggil; resume menyalakan SEMUA service konstanta tanpa memeriksa kondisi awal; reconcile startup menyalakan service yang sengaja dimatikan user dan mengabaikan game yang sedang berjalan. |
| R6-04 | High | Journal | Journal bukan write-ahead dan bukan fail-closed (klaim docstring tidak sesuai kode); journal korup dibaca sebagai "bersih"; restore gagal tetap menghapus status dirty. |
| R6-05 | High | Journal | Reconcile pasca reboot/BSOD memakai PID lama (PID recycling) dan mengembalikan ke NORMAL, bukan prioritas asli. |
| R6-06 | High | 24/7 / log | `flight_recorder` menulis ke `logs/` RELATIF terhadap CWD, sinkron di thread pacer, tanpa retensi. |
| R6-07 | Medium | Arbiter | Bypass sanctuary, TOCTOU di drift monitor, `release` tidak mengembalikan affinity OS, `_PROTECTED_PIDS` tanpa lock/pruning, crash-dump bisa hang di lock. |
| R6-08 | Medium | Anti-cheat | Guard strict-AC hanya melindungi `nice()`; handle `PROCESS_SET_INFORMATION` tetap dibuka ke game ber-AC; retry tiap 60 detik selamanya. |
| R6-09 | Medium | 24H2 / timer | Loop heal timer berjalan terus tiap 5 detik dan mencatat WARNING; metrik `timer_ms` di sesi tidak membuktikan efek ke game. |
| R6-10 | Medium | 24/7 | `fault.log` tanpa rotasi + open/append per pesan Qt; spam WARN menguras ring buffer; scan proses per-PID tiap 5 detik; `wait()` di GUI thread. |
| R6-11 | Medium | Concurrency | `_deprioritized_pids` diakses lintas thread tanpa lock; fsync journal per PID dalam loop. |
| R6-12 | Medium | Startup | `reconcile_startup_recovery` sinkron sebelum jendela dibuat; bisa menunda startup belasan detik dan berbenturan dengan delayed-start service saat logon. |
| R6-13 | Low | Qt | `ArtWorker.finished` menimpa sinyal bawaan `QThread.finished`; klaim handover `socket.setdefaulttimeout(3.0)` tidak ada di kode. |
| R6-14 | Low | Test | `session_journal` tidak punya guard isolasi test; tidak ada test untuk kegagalan/torn write/PID recycle/restore gagal. |
| R6-15 | Low (VERIFIKASI) | GPU | Kunci `PP_*` di class key driver kemungkinan hanya dibaca saat driver init, sehingga lock/restore per sesi game belum tentu berefek runtime. |

---

## 2. DETAIL & PERBAIKAN

### R6-01 [CRITICAL] Flag IGNORE_TIMER_RESOLUTION terbalik

**Catatan kepemilikan:** instruksi T8 di Round 4 menyebut "tambahkan flag 0x4 pada ControlMask & StateMask". Instruksi itu SALAH di bagian StateMask. Implementasi mengikuti instruksi tersebut.

**File:** `core/__init__.py` ~1281-1283 (`_hardened_disable_process_power_throttling`), `tests/test_native_timer_flags.py` (assert `StateMask & 0x4`), pemanggil: `core/realtime_game_sentinel.py:533`, `core/dynamic_scheduler.py:162` (via `anti_stutter.disable_game_power_throttling`), `core/timer_irq_lock.py:57`.

**Masalah:** Semantik `PROCESS_POWER_THROTTLING_STATE`: bit di `ControlMask` = "saya mengatur kebijakan ini"; bit di `StateMask` = kebijakan DIAKTIFKAN. Untuk `IGNORE_TIMER_RESOLUTION (0x4)`, kebijakan aktif berarti sistem MENGABAIKAN permintaan `timeBeginPeriod`/`NtSetTimerResolution` proses itu. Kode saat ini: `ControlMask = 0x1|0x4`, `StateMask = 0x4`, sehingga eksekusi-speed dimatikan throttlingnya (benar) tetapi timer-ignore DIHIDUPKAN (salah). Referensi implementasi benar (opt-out agar request dihormati): `ControlMask = EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION`, `StateMask = 0` (contoh: `timer_resolution.cpp` pada emulator Citron/yuzu; deskripsi NtDoc: "when enabled, such requests are ignored").

**Dampak:** pada game (dipanggil sentinel pada PID game, build 26300 >= 26100) request timer game sendiri dapat diabaikan, memperburuk granularity `Sleep()`/wait dan jitter. Pada proses Sokara (`timer_irq_lock`) request 0.5ms juga diabaikan, sehingga loop heal (R6-09) tak pernah "berhasil".

**Perbaikan:**
1. `state.ControlMask = exec_speed | ignore_timer`; `state.StateMask = 0`. Satu fungsi, tanpa cabang yang menyalakan bit 0x4 di `StateMask`.
2. Perbarui test: `ControlMask & 0x4` harus ada, `StateMask & 0x4` harus 0, `StateMask & 0x1` harus 0.
3. Untuk game ber-AC (lihat R6-08) jangan panggil fungsi ini pada PID game sama sekali; cukup proses Sokara sendiri.
4. Tambahkan log `record_event("NATIVE","POWER_THROTTLING_SET",...)` berisi PID, mask, dan hasil `GetLastError`.

**Test:** perbarui `tests/test_native_timer_flags.py` (assert benar) + `tests/test_timer_flag_semantics.py`: mock `SetProcessInformation`, tangkap struct; pastikan `StateMask == 0` untuk bit 0x4 pada pemanggilan untuk game dan untuk proses sendiri.

**VERIFIKASI di mesin:** jalankan `clockres` sebelum/sesudah dengan app aktif + game; bandingkan `Current timer interval`. Catat hasil di `scratch/round6_notes.md`.

---

### R6-02 [HIGH] Race pada `_SYSTEM_RESTORED` / `unified_restore_system_state`

**File:** `core/realtime_game_sentinel.py` 161-186, 356, 402, 224-243.

**Masalah:**
- `_SYSTEM_RESTORED = False` ditulis di `_check_and_boost_pid`/`_scan_running_processes` TANPA `_RESTORE_LOCK`, sedangkan restore membacanya di dalam lock. Urutan: restore (butuh beberapa detik karena `net start` x3 + registry) sedang jalan -> game baru terdeteksi -> flag di-set False -> restore selesai dan menulis `True`. Hasil: sesi baru dianggap sudah ter-restore, restore asli saat game keluar menjadi no-op (service tertinggal paused, GPU lock tertinggal). Restore yang sedang berjalan juga sudah melepas GPU lock milik sesi baru.
- Flag hanya di-set False oleh sentinel. Boost lewat jalur lain (UI manual, daemon, scheduler `set_active_game`) tidak men-set, sehingga `unified_restore_system_state` langsung `return False`.
- Semua `restore_*` gagal pun berakhir `_SYSTEM_RESTORED = True` (hasil return diabaikan). Exception menghasilkan `return False` tanpa retry (grace period sudah dihabiskan).
- Dipanggil sinkron di thread sentinel: selama `net start` (hingga ~9 detik) loop sentinel (deteksi game baru, pin timer 1 detik, heal) berhenti.

**Perbaikan:**
1. Ganti flag global dengan objek state bergenerasi: `_SESSION_GEN` (int, dinaikkan di dalam `_RESTORE_LOCK` saat sesi baru dimulai). Restore membawa `gen` saat mulai dan hanya mengubah state jika `gen` masih sama; jika sesi baru sudah mulai, batalkan sisa langkah restore (jangan lepas lock milik sesi baru).
2. Semua jalur boost (sentinel, UI manual, daemon, scheduler) memanggil satu fungsi `mark_session_active(source)` di bawah lock; semua jalur restore memanggil `unified_restore_system_state`.
3. Restore menjalankan tiap langkah terpisah, mengumpulkan hasil per langkah, dan hanya menandai bersih bila SEMUA langkah terverifikasi. Langkah gagal -> jadwalkan retry dengan backoff (5s, 15s, 60s, maksimum N kali) lalu eskalasi ke flight_recorder dan biarkan journal tetap dirty.
4. Jalankan restore di worker thread terpisah (satu thread berumur pendek, dijaga lock), bukan di thread sentinel.

**Test baru:** `tests/test_restore_race.py`: (a) mulai restore lambat (mock `run_silent` dengan `Event`), picu `mark_session_active` di tengah, pastikan state akhir = aktif dan GPU lock sesi baru tidak dilepas; (b) restore dengan satu langkah gagal tidak menandai bersih dan menjadwalkan retry; (c) boost via jalur non-sentinel tetap di-restore.

---

### R6-03 [HIGH] Service pause/resume tidak tersinkron, tidak mengingat kondisi awal, dan reconcile terlalu agresif

**File:** `core/anti_stutter.py` 388-445; `core/dynamic_scheduler.py` 79-97, 289-301; `core/__init__.py` ~1087; `core/session_journal.py` 188-212; `core/realtime_game_sentinel.py:179`.

**Masalah:**
1. Empat jalur memanggil pause/resume dari thread berbeda (`PauseServicesWorker`, `ResumeServicesWorker`, `ResumeServicesStopWorker`, sentinel, rollback). Tidak ada mutex. `game_focused` -> `game_unfocused` cepat membuat `sc stop` dan `net start` berjalan bersamaan; hasil akhir tak terdefinisi dan journal bisa mencatat "resumed" sebelum "stopped".
2. `resume_background_services` menyalakan `BACKGROUND_GAME_SERVICES` KONSTAN (`DiagTrack`, `WSearch`, `SysMain`) plus isi journal, tanpa memeriksa apakah service itu memang berjalan sebelum di-pause. Service yang sengaja dimatikan user (debloat umum di PC gaming) ikut dinyalakan.
3. `reconcile_startup_recovery` menjalankan `net start` pada setiap service konstanta berstatus STOPPED setiap kali app dibuka, walau journal bersih. Docstring menyebut "no game is running" tetapi kode tidak memeriksa. Akibatnya: (a) mengembalikan pilihan user tiap launch, (b) mengganggu delayed-start `WSearch` saat logon, (c) jika app dibuka ulang saat game berjalan (kasus laporan user), service dinyalakan lalu dihentikan lagi oleh `set_active_game`, menyebabkan I/O spike dan flip-flop.

**Perbaikan:**
1. Satu `ServiceController` (lock global `threading.RLock`) di `anti_stutter.py` atau modul baru: `pause()` dan `resume()` selalu serial. Hasil `sc stop` diverifikasi dengan `sc query` (state STOPPED) sebelum dicatat.
2. Sebelum `sc stop`, query state dan start type (`sc query`, `sc qc`). Catat per service: `{"name", "was_running": bool, "start_type"}` ke journal SEBELUM stop (write-ahead, lihat R6-04). Hanya hentikan service yang `was_running` dan start type bukan Disabled. `resume` hanya menyalakan service yang tercatat `was_running` oleh sesi ini. HAPUS fallback ke konstanta `BACKGROUND_GAME_SERVICES` di `resume`.
3. Reconcile: hanya bertindak untuk service yang ADA di journal. Hapus blok "orphan scan" berbasis konstanta, atau batasi hanya jika `fault.log`/Event Log menunjukkan crash app terakhir DAN service berstatus STOPPED DAN start type bukan Disabled DAN tercatat di journal historis. Jika game dikenal sedang berjalan saat startup, tunda resume service sampai game keluar (journal tetap dirty), jangan flip-flop.
4. Pertimbangkan MENGHAPUS `SysMain` dan `WSearch` dari daftar pause (manfaat tidak sebanding dengan I/O spike saat stop/start di tengah loading game). Jika dipertahankan, jadikan opsi eksplisit di settings dan default OFF.

**Test baru:** `tests/test_service_controller.py`: pause dan resume bersamaan (dua thread) tidak interleave; service yang awalnya STOPPED tidak pernah dinyalakan; service Disabled tidak disentuh; reconcile tanpa journal tidak memanggil `net start`; reconcile dengan game aktif menunda resume.

---

### R6-04 [HIGH] Session journal belum write-ahead dan belum fail-closed

**File:** `core/session_journal.py` 40-105, `core/anti_stutter.py` 399-404, `core/gpu_clock_lock.py` ~80-83 dan ~157-160.

**Masalah:**
1. Docstring `pause_background_services`: "mencatat... secara fail-closed". Kode: `sc stop` dulu, baru `record_services_stopped`, dan return value `record_*` DIABAIKAN. Jika tulis journal gagal (Defender lock, disk penuh, 5 retry habis), service tetap berhenti tanpa jejak.
2. GPU: `safe_registry_apply` dijalankan SEBELUM `record_gpu_floor_locked(True)` dan dibungkus `except: pass`. Crash di antaranya meninggalkan registry termodifikasi dengan journal bersih. `record_gpu_floor_locked(False)` ditulis tanpa melihat hasil `safe_registry_restore` (nilai return diabaikan); restore yang gagal tetap menghapus status dirty.
3. `read_journal` untuk file korup/kosong mengembalikan `DEFAULT_JOURNAL` (dirty=False). File `.bak` dibuat tetapi TIDAK PERNAH dibaca. Journal rusak = "tidak ada yang perlu dipulihkan".
4. `os.replace` tanpa `MOVEFILE_WRITE_THROUGH`/flush direktori: setelah power loss, update terakhir bisa hilang (file lama kembali), jadi journal tampak bersih padahal state berubah.
5. Nama tmp unik (`...tmp.{pid}_{attempt}_{ns}`) tidak pernah dibersihkan bila crash terjadi sebelum `replace`; menumpuk. (Aturan #2: jangan hapus; pakai satu nama tmp tetap `path + ".tmp"` yang selalu ditimpa di bawah lock.)

**Perbaikan:**
1. Write-ahead: tulis NIAT dulu (`pending_services`, `pending_gpu_lock=true`) -> verifikasi tulis sukses -> baru aksi -> lalu konfirmasi (pindah ke `services_stopped`/`gpu_floor_locked`). Jika tulis niat gagal, BATALKAN aksi (fail-closed) dan catat ke flight_recorder. Reconcile memperlakukan `pending_*` sama dengan state aktif (idempoten: `net start` pada service yang sudah jalan tidak berbahaya).
2. Tambahkan field `schema_version`, `boot_id`/`boot_time`, `seq` (monotonic), dan `crc32` atas payload. `read_journal`: validasi crc; jika gagal, coba `.bak`; jika keduanya gagal, kembalikan status `UNKNOWN_DIRTY` (bukan bersih) sehingga reconcile menjalankan pemeriksaan penuh berbasis state nyata (query service tercatat sebelumnya, cek nilai registry PP_* terhadap backup). Karantina file korup dengan rename `session_journal.json.corrupt-<ts>`.
3. Tulis dengan write-through: `flush` + `os.fsync` pada tmp, lalu `MoveFileExW(tmp, dst, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)` via ctypes (fallback `os.replace`), dan `FlushFileBuffers` pada hasil jika memungkinkan.
4. `restore_*`: hanya set status bersih jika read-back verifikasi sukses (service state RUNNING; registry PP_* kembali ke backup). Jika backup `settings_store` hilang (`safe_registry_restore` mengembalikan True karena "nothing to restore"), JANGAN anggap sukses: catat `RESTORE_NO_BACKUP` dan tampilkan peringatan UI.
5. Tangani `.tmp` tunggal dan salin `.bak` secara atomik (tulis `.bak.tmp` lalu replace).

**Test baru:** `tests/test_journal_resilience.py` (sandbox APPDATA):
- journal berisi null bytes / kosong / JSON terpotong / crc salah -> status `UNKNOWN_DIRTY` atau pulih dari `.bak`, tidak pernah "bersih" diam-diam;
- tulis niat gagal (patch `os.replace` raise) -> `sc stop` TIDAK dipanggil;
- crash setelah niat sebelum aksi -> reconcile memanggil `net start` idempoten;
- `safe_registry_restore` mengembalikan False -> journal tetap dirty;
- tidak ada file tmp bernama unik yang menumpuk setelah 100 tulis.

---

### R6-05 [HIGH] Reconcile memakai PID lama dan mengembalikan ke NORMAL

**File:** `core/session_journal.py` ~215-230, `core/dynamic_scheduler.py` 270-281.

**Masalah:** `deprioritized_pids` hanya berisi PID. Setelah reboot (BSOD/hard reset) PID dipakai ulang oleh proses lain; reconcile memanggil `psutil.Process(pid).nice(NORMAL)` ke proses tak terkait (mis. menurunkan OBS/audio yang HIGH menjadi NORMAL). Pada kondisi tanpa reboot pun prioritas asli tidak diketahui; selalu dikembalikan ke NORMAL dan I/O priority ke 2.

**Perbaikan:**
1. Simpan per entri: `{"pid", "create_time", "name", "orig_nice", "orig_io_prio"}`.
2. Reconcile: lewati jika `since`/`boot_time` journal lebih lama dari `psutil.boot_time()` (semua proses lama sudah hilang). Jika tidak, verifikasi `create_time` dan nama sebelum menyentuh; kembalikan ke `orig_nice`/`orig_io_prio`.
3. Batch: kumpulkan banyak PID dalam satu tulis journal (hindari fsync per PID di dalam loop `process_iter` pada `_apply_dynamic_priorities`).

**Test baru:** `tests/test_journal_pid_recycle.py`: entri lama dengan `create_time` berbeda tidak disentuh; boot_time lebih baru dari journal -> tidak ada `nice()`; prioritas asli dipulihkan, bukan NORMAL.

---

### R6-06 [HIGH] `flight_recorder` menulis ke path relatif dan sinkron di jalur panas

**File:** `core/flight_recorder.py` 107-109, 146-148 (belum berubah sejak 2 Okt).

**Masalah:**
- `os.makedirs("logs")` dan `os.path.join("logs", ...)` relatif terhadap CWD. Pada autostart saat logon (`--minimized`) atau elevasi `runas` CWD bisa `C:\Windows\System32`, sehingga dump tertulis di `System32\logs` atau gagal. Round 5 hanya memindahkan `fault.log`/crash dump ke `%APPDATA%`; `flight_recorder` tertinggal.
- `trigger_anomaly_dump` (dipanggil dari pacer saat frame drop) melakukan `json.dump(indent=2)` ~1000 event ke disk secara sinkron di thread pemanggil, bertentangan dengan klaim "tanpa I/O disk selama game aktif". Tulisan ~ratusan KB tepat saat terjadi frame drop memperparah drop.
- Retensi nol: 1 file tiap 10 detik selama badai frame drop -> ratusan file/jam.

**Perbaikan:**
1. Satu fungsi `get_logs_dir()` -> `%APPDATA%\FPSBooster\logs` (fallback aman), dipakai `dump_to_file` dan `trigger_anomaly_dump`. Doctor harus membaca dari lokasi yang sama (cek `core/sokara_doctor.py`).
2. Dump dijalankan asinkron: ambil snapshot ring (copy list di bawah lock, cepat) lalu serahkan serialisasi+tulis ke satu worker thread berprioritas rendah. Tanpa `indent`. Pemanggil tidak menunggu.
3. Retensi: simpan maksimal N (mis. 20) dump terbaru; yang lebih tua DIPINDAH ke subfolder `archive/` (bukan dihapus) dan arsip dibatasi ukuran total dengan aturan yang disetujui user, atau cukup naikkan `min_interval_s` menjadi 60 saat badai.
4. Deduplikasi event WARN berulang (lihat R6-10).

**Test baru:** `tests/test_flight_recorder_paths.py`: ubah CWD ke folder sementara, panggil `trigger_anomaly_dump`, pastikan file berada di `%APPDATA%` (sandbox) dan TIDAK di CWD; pemanggil kembali < 5 ms (worker async); retensi memindahkan dump lama ke `archive/`.

---

### R6-07 [MEDIUM] Affinity Arbiter: konkurensi dan jalur bypass

**File:** `core/affinity_arbiter.py` 90, 128, 255-277, `release_affinity`, `_PROTECTED_PIDS`; `main.py` `dump_blackbox_crash`.

1. **Bypass sanctuary (aturan #5):** `if filtered_cpus:` — jika permintaan non-audio HANYA berisi core 14/15 (mis. `[14,15]`), `filtered_cpus` kosong dan `target_cpus` asli tetap dipakai. Perbaikan: tolak (`return False` + `record_event WARN`).
2. **TOCTOU di drift monitor:** `check_and_correct_affinity_drift` mengambil snapshot `items`, lalu menerapkan `proc.cpu_affinity(state["cpus"])` tanpa lock. Jika requester prioritas lebih tinggi (manual 90) mengunci di antara snapshot dan apply, drift monitor mengembalikan afinitas ke nilai lama prioritas rendah. Perbaikan: sebelum apply, ambil lock, baca ulang state PID, bandingkan `seq`/identitas entri, dan terapkan di dalam lock (satu syscall cepat) atau lewat `request_affinity` dengan requester state yang sama.
3. **`release_affinity` hanya menghapus state**, tidak mengembalikan affinity OS. Proses non-game (streamer, probalance, scheduler) tetap ter-pin sampai tergantikan. Tambahkan opsi `restore=True` (kembalikan ke `allowed_cores` tanpa core sanctuary) untuk requester non-game, dengan pengecekan `create_time`.
4. **`_PROTECTED_PIDS`:** dict tanpa lock, tidak pernah dipangkas (kebocoran lambat pada 24/7), dikunci per PID (PID didaur ulang bisa terproteksi palsu hingga 60 detik). Kunci pakai `(pid, create_time)`, lindungi dengan lock, pangkas entri kedaluwarsa saat akses.
5. **Lock memegang syscall:** `request_affinity` menjalankan `create_time()`, `cpu_affinity()`, `name()`, dan `record_event` di dalam `_ARBITER_LOCK`. Lock bukan re-entrant (`threading.Lock`). Kurangi: lakukan query proses di luar lock, hanya mutasi state di dalam lock; pertimbangkan `RLock`.
6. **Crash dump bisa hang:** `main.dump_blackbox_crash` memakai `with affinity_arbiter._ARBITER_LOCK:` tanpa timeout; bila thread lain menahan lock (syscall macet pada proses AC), dump crash ikut hang. Pakai `lock.acquire(timeout=0.5)` dan catat "lock unavailable".

**Test baru:** `tests/test_arbiter_concurrency.py`: request `[14,15]` oleh `sentinel` ditolak; skenario drift-vs-manual dengan `threading.Barrier` (tidak ada penimpaan prioritas rendah); `_PROTECTED_PIDS` dipangkas dan keyed `(pid, create_time)`; dump crash selesai < 1 detik meski lock ditahan thread lain.

---

### R6-08 [MEDIUM] Game ber-AntiCheat: guard tidak konsisten, retry tak berujung

**Fakta dari kode:** `STRICT_ANTICHEAT_PATTERN` (`core/dynamic_scheduler.py`) hanya menjaga `p.nice(ABOVE_NORMAL)` di sentinel. Untuk game yang sama, jalur berikut tetap membuka handle tulis ke proses game: `native_api.disable_process_power_throttling(pid)`, `io_priority_engine.boost_process_io_priority(pid)` (`OpenProcess(PROCESS_SET_INFORMATION)` + `NtSetInformationProcess`), `affinity_arbiter.request_affinity` (psutil membuka handle set-information), dan `optimizer.isolate_background_processes_to_ccx1([pid])`. `mark_pid_protected` hanya menahan 60 detik; `heal_system_drift` (tiap 5 detik) mencoba lagi setelah itu, tanpa batas.

**Yang TIDAK bisa dibuktikan dari kode (jujur):** apakah Javelin (EA, Battlefield 6), Vanguard, EAC, BattlEye, ACE, atau Ricochet menandai/menolak percobaan tersebut, dan apakah build 26300/24H2 mengubah perilaku `SetProcessAffinityMask`/`NtSetInformationProcess` pada proses terlindungi. Yang umum diketahui: driver anti-cheat kernel menghapus hak akses handle (hasilnya `ACCESS_DENIED`, bukan diabaikan diam-diam), dan game sendiri sering memanggil ulang affinity/prioritas sehingga re-pin tiap 5 detik berebut dengan game. Dampak ban tidak dapat dinilai dari sini; kurangi permukaan sentuhan.

**Perbaikan:**
1. **Mode AC-Safe per exe (belajar dan persisten):** setelah SATU `AccessDenied` atau `ERROR_ACCESS_DENIED` pada game, simpan `ac_protected[exe]=true` di `settings_store` (kunci non-backup, mis. `ac_learned_<exe>`), dan untuk sisa sesi + sesi berikutnya JANGAN membuka handle apa pun ke PID itu. Reset hanya lewat tombol user.
2. Untuk game dalam `STRICT_ANTICHEAT_PATTERN` (tanpa menunggu AccessDenied): lewati `disable_process_power_throttling(pid)`, `boost_process_io_priority(pid)`, `request_affinity` langsung ke PID game, dan `enforce_all_threads_affinity`. Terapkan hanya tindakan tingkat sistem (power plan, clock GPU, isolasi proses background lewat proses LAIN, timer milik Sokara sendiri).
3. Ganti cooldown 60 detik dengan backoff eksponensial (60s, 5m, 30m, permanen sesi) dan batasi percobaan.
4. Hentikan re-pin periodik jika game mengubah affinity sendiri berulang (deteksi flapping: >3 koreksi/menit -> berhenti dan catat; jangan berebut dengan game).
5. Perketat regex: pola `cod|riot|delta|apex|rust|bf` bersubstring terlalu longgar (mis. `codec`, `rustdesk`, `delta`-apa saja). Gunakan daftar nama exe eksak atau batas kata, dan uji dengan korpus nama proses umum.
6. Log kapabilitas per game: sekali per sesi tulis ke flight_recorder ringkasan `{exe, handle_ok, affinity_ok, io_ok, throttling_ok}`.

**VERIFIKASI di mesin (Build 26300):** pada BF6 (Javelin) dan satu game EAC/BattlEye lain, jalankan app dan baca flight_recorder: catat hasil tiap API (NTSTATUS/GetLastError). Hasil ini menentukan apakah langkah 2 cukup atau perlu diperluas. Jangan klaim "aman dari ban" di UI/dokumen.

**Test baru:** `tests/test_anticheat_safe_mode.py`: untuk exe di `STRICT_ANTICHEAT_PATTERN` tidak ada `OpenProcess`/`cpu_affinity`/`NtSetInformationProcess` terhadap PID game (mock dan assert tidak dipanggil); satu `AccessDenied` menyimpan flag persisten dan percobaan berikutnya NOL; backoff meningkat; regex tidak cocok pada `codec.exe`, `rustdesk.exe`.

---

### R6-09 [MEDIUM] Loop heal timer dan metrik yang menyesatkan

**File:** `core/realtime_game_sentinel.py` `heal_system_drift` bagian 3; `core/timer_irq_lock.py`; sesi `timer_ms`.

**Masalah:** `NtQueryTimerResolution` mengembalikan resolusi SISTEM saat ini. Pada Windows 10 2004+/11 permintaan per-proses tidak selalu menurunkan nilai global (dan jauh lebih tidak efektif saat proses tidak foreground/di tray). Kondisi `curr_timer > 0.505` karena itu bisa terus benar: heal memanggil `set_timer_resolution(0.5)` + `lock_persistent_high_precision_timer()` (yang di build >= 26100 memanggil lagi `disable_process_power_throttling`) setiap 5 detik dan mencatat WARNING setiap kali. Bukti: kedua dump `flight_anomaly_*` memuat `TIMER_RESOLUTION_RE_LOCKED` berulang. Nilai `timer_ms` di `sessions/*.json` (0.5 pre/post) adalah pembacaan global dan tidak membuktikan efek untuk game.

**Perbaikan:**
1. Setelah R6-01 diperbaiki, ukur ulang. Heal hanya mencoba ulang jika permintaan proses sendiri benar-benar hilang (mis. `_TIMER_PERIOD_LOCKED` false), bukan berdasarkan nilai global.
2. Backoff + dedup log: maksimal 1 WARNING per 5 menit untuk kejadian yang sama, dengan counter `count=N`.
3. Metrik sesi: catat juga resolusi saat game fokus/foreground dan hasil `clockres` bila tersedia; beri label "global" pada nilai yang dibaca.
4. VERIFIKASI: bila setelah R6-01 timer global tetap 1.0ms saat Sokara di tray dan game foreground, evaluasi opsi `GlobalTimerResolutionRequests` (HKLM, Session Manager\kernel, butuh reboot) hanya dengan pola backup registry dan persetujuan eksplisit user. Jangan diaktifkan otomatis.

**Test baru:** `tests/test_timer_heal_backoff.py`: nilai global 1.0ms berulang tidak memicu lebih dari satu re-lock per jendela backoff dan log dideduplikasi.

---

### R6-10 [MEDIUM] Stabilitas 24/7 di system tray

1. **`fault.log` tanpa rotasi:** `main.py` `_qt_message_handler` membuka dan menambahkan ke file pada SETIAP pesan Qt (juga ke flight_recorder). Tanpa batas ukuran. Terapkan rotasi berukuran (`RotatingFileHandler`-gaya: pindah `fault.log` ke `fault.log.1` saat > 2 MB, simpan 3), buka handle sekali, batasi laju per pesan identik. `faulthandler` tetap memakai fd tetap (jangan dirotasi saat berjalan; rotasi hanya saat startup). Terapkan retensi serupa untuk `crash.log` dan `blackbox_crash_*.json` (pindah ke `archive/`, bukan hapus).
2. **Ring buffer 1000 event tercemar spam WARN:** loop heal 5 detik (timer, audio re-pin) menghasilkan >700 event/jam; konteks 200 event terakhir di blackbox menjadi tidak berguna. Tambahkan dedup/coalesce di `record_event`: event dengan `(subsystem,event_type,message-hash)` sama dalam jendela 60 detik digabung menjadi satu dengan `count` dan `last_ts`.
3. **Scan proses berulang:** `_scan_running_processes` (tiap 5 detik saat tidak ada game) memakai `core.daemon._get_running_pids` (pyc) lalu `psutil.Process(pid).name()` per PID (membuka handle ke setiap proses). `heal_system_drift` juga mengiterasi seluruh proses tiap 5 detik. Ganti dengan satu snapshot `psutil.process_iter(["pid","name","create_time"])` yang dipakai bersama, interval adaptif (mis. 5s -> 15s -> 30s bila tidak ada perubahan; kembali cepat bila fokus window berubah ke exe baru). Pertimbangkan event-driven (WMI `Win32_ProcessStartTrace` atau ETW) bila stabil.
4. **TelemetryWorker saat tray:** `sleep_time = 2.0` saat throttled (core/__init__.py ~1152) masih memanggil `optimizer.get_live_telemetry_snapshot` + `emit` ke GUI setiap 2 detik selamanya. Saat jendela tersembunyi dan tidak ada game: naikkan ke 10-15 detik dan nonaktifkan kolektor berat; `emit` hanya jika jendela terlihat.
5. **`wait()` di GUI thread:** `ui/__init__.py` 385 (`aw.wait(150)`), 452 (`w.wait(200)`), 463 (`aw.wait(200)`), TelemetryWorker `wait(800)`. Teardown dengan 18 worker bisa membekukan UI beberapa detik; `_safe_refresh_game_cards` memblokir hingga 150 ms per worker aktif. Gunakan stop-flag + sinyal `finished` + `QTimer.singleShot` untuk pengecekan, jangan blok.
6. **Sesi JSON dan journal:** tulis hanya saat perubahan; hindari fsync berantai (R6-05 butir 3).

**Test baru:** `tests/test_longrun_logging.py`: 10.000 pesan Qt tidak membuat `fault.log` melebihi batas dan hanya satu open handle; `record_event` dedup (1000 event identik -> 1 entri `count=1000`); simulasi telemetry throttled tidak memanggil snapshot lebih dari 1 per 10 detik saat window hidden; AST scan: tidak ada `.wait(` dengan argumen > 0 di jalur event GUI.

---

### R6-11 [MEDIUM] `ProActiveSchedulerWorker` tidak thread-safe

**File:** `core/dynamic_scheduler.py` 76, 109-117, 247-281, 289-301.

`_deprioritized_pids` dimodifikasi dari thread scheduler (`add`, pruning set comprehension) sekaligus dari `RestoreBgPrioWorker`/`run()` (`list(...)`, `.clear()`), tanpa lock: risiko `RuntimeError: Set changed size during iteration` dan PID yang baru ditambahkan ikut ter-`clear()` tanpa pernah dipulihkan. Setelah `set_active_game(None)`, iterasi yang sedang berjalan masih bisa menurunkan prioritas proses background (self-heal baru pada tick berikutnya, ~3 detik).

**Perbaikan:** `threading.RLock` untuk semua akses; salin snapshot dengan lock; `_apply_dynamic_priorities` memeriksa `self.active_game_name` di setiap iterasi dan berhenti begitu None; satu jalur restore saja (dijaga lock); simpan prioritas asli (R6-05).

**Test baru:** `tests/test_scheduler_thread_safety.py`: dua thread (apply dan restore) 1000 iterasi tanpa exception; PID yang ditambahkan saat restore berlangsung tetap terpulihkan.

---

### R6-12 [MEDIUM] Reconcile startup sinkron dan berpotensi lama

**File:** `main.py` (~315, sebelum `MainWindow()`), `core/session_journal.py` `reconcile_startup_recovery`.

`sc query` x3 (timeout 2s) + `net start` x3 (timeout 3.5s) berjalan di thread utama sebelum jendela/tray dibuat: worst case ~17 detik tanpa UI (nyata saat logon ketika layanan sedang delayed-start). Setelah R6-03, jalur ini lebih ringan, tetapi tetap pindahkan ke worker thread dengan timeout total, tampilkan tray lebih dulu, dan laporkan hasil lewat toast/flight_recorder. Reconcile tidak boleh berjalan bersamaan dengan sentinel yang baru memulai boost (gunakan `ServiceController`/lock R6-03).

**Test baru:** `tests/test_startup_nonblocking.py`: `reconcile_startup_recovery` dengan `run_silent` yang diblokir 5 detik tidak menunda `MainWindow()` (jalankan di worker; assert waktu konstruksi window).

---

### R6-13 [LOW] Qt dan akurasi dokumen handover

- `core/game_art_fetcher.py`: `finished = pyqtSignal(str, str)` menimpa sinyal bawaan `QThread.finished`. Ganti nama menjadi `art_ready` dan perbarui penerima (`ui/main_window.pyc` mungkin terhubung ke `.finished`; periksa dengan `dis` sebelum ganti, sediakan alias kompatibel bila perlu). Thread yang sedang di `urlopen(...).read()` tidak dapat dihentikan kooperatif; gunakan timeout pendek (sudah ada per `urlopen`) dan jangan `wait()` di GUI thread.
- `AUDIT_HANDOVER_ROUND6.md` menyebut `socket.setdefaulttimeout(3.0)`; tidak ada di kode. Perbaiki dokumen atau tambahkan.

### R6-14 [LOW] Isolasi test untuk journal

`session_journal.get_journal_path()` hanya membaca `APPDATA` dari environment. Jika `tests/test_crash_recovery.py` dijalankan langsung (`python tests\test_crash_recovery.py`), `tests/__init__.py` tidak ter-import, `APPDATA` asli dipakai, dan `clear_journal()` di `setUp/tearDown` menimpa journal ASLI. Tambahkan guard yang sama seperti `settings_store` (gunakan sandbox jika `SOKARA_TEST=1` atau `unittest` ada di `sys.modules`, dan tolak path ke `%APPDATA%\FPSBooster` asli).

### R6-15 [LOW / VERIFIKASI] Kunci `PP_*` GPU

`gpu_clock_lock.apply_gpu_clock_floor_lock` menulis `PP_MinGfxClkFreq`, `PP_DisablePowerGating`, `PP_DisableD3Cold`, dll. ke class key adapter. Kunci kelas driver semacam ini umumnya dibaca saat driver diinisialisasi (boot/reset adapter). Jika benar, menulis/memulihkannya per sesi game tidak berefek saat runtime dan baru berlaku pada boot berikutnya, sementara BSOD/crash saat terkunci membuat boot berikutnya langsung memakai konfigurasi terkunci sampai app berjalan dan restore. VERIFIKASI: baca clock GPU (HWiNFO/Adrenalin) sebelum/sesudah apply tanpa reload driver. Jika terbukti tidak berefek runtime, pertimbangkan mengandalkan watchdog governor runtime saja dan memindahkan kunci `PP_*` ke tweak persisten yang eksplisit dengan backup.

---

## 3. URUTAN KERJA

1. R6-01 (flag timer terbalik) + perbaiki test; VERIFIKASI `clockres`.
2. R6-04 + R6-05 (journal write-ahead, crc, boot_id, PID recycle), karena R6-02/R6-03 bergantung padanya.
3. R6-03 (ServiceController) lalu R6-02 (generasi sesi + restore async).
4. R6-06 (flight_recorder path/async/retensi) dan R6-10 (rotasi, dedup, polling adaptif).
5. R6-07, R6-11, R6-12.
6. R6-08 (AC-safe) — sertakan hasil VERIFIKASI per game di laporan.
7. R6-09, R6-13, R6-14, R6-15.

## 4. SKENARIO UJI EKSTREM SESSION JOURNAL (wajib tercakup)

| Skenario | Hasil yang diharapkan |
|---|---|
| Hard reset tepat antara tmp ditulis dan `replace` | Journal lama utuh; reconcile memakai state nyata; tmp tunggal ditimpa, tidak menumpuk |
| Hard reset setelah `replace` tapi sebelum flush metadata | Update terakhir mungkin hilang; reconcile tetap pulih karena `pending_*` write-ahead + query state nyata |
| Journal korup/null/crc salah | `.bak`; jika juga rusak -> `UNKNOWN_DIRTY` + pemeriksaan penuh + karantina rename |
| Reboot setelah crash (PID didaur ulang) | Tidak ada `nice()` pada proses tak terkait; boot_id berbeda -> state proses dibuang, service/registry tetap direkonsiliasi |
| `net start` gagal/timeout saat reconcile | Journal tetap dirty, retry dengan backoff, peringatan UI |
| Backup registry hilang saat restore | `RESTORE_NO_BACKUP`, tidak ditandai sukses, peringatan UI |
| App dibuka ulang saat game berjalan | Resume ditunda sampai game keluar, tidak ada flip-flop service |
| Dua instance proses menulis journal | Mutex single-instance mencegah; tambahkan lock file/`seq` untuk mendeteksi penulis ganda |

## 5. VERIFIKASI MANUAL (tidak dapat dibuktikan unit test)

- `clockres` sebelum/sesudah R6-01: app di tray + game foreground.
- BF6 (Javelin) dan satu game EAC/BattlEye: tabel hasil API per game dari flight_recorder (R6-08).
- Kill paksa app saat game berjalan (`taskkill /F` pada app uji, BUKAN pada game): periksa `Get-Service SysMain,WSearch,DiagTrack` dan registry `PP_*`; jalankan ulang app dan pastikan pemulihan tidak memicu flip-flop.
- Simulasi power loss tidak praktis; gunakan test fault-injection pada `os.replace` dan `os.fsync`.
- Pantau memori/handle app selama 24 jam di tray (Process Explorer / `psutil`): RSS, jumlah handle, ukuran `%APPDATA%\FPSBooster\logs`.

## 6. Definition of Done

- [ ] R6-01 sampai R6-14 selesai dengan test baru; R6-15 terdokumentasi dengan hasil verifikasi
- [ ] `python -X faulthandler tests\run_all_tests.py`: 0 failures, 0 errors, tidak ada Event 1000 baru
- [ ] Tidak ada test yang menyentuh `%APPDATA%\FPSBooster`, registry, atau service asli
- [ ] Tidak ada file dihapus, tidak ada `bcdedit`, tidak ada emoji UI
- [ ] Laporan akhir: tabel ID -> status -> file -> test -> bukti verifikasi mesin; sebutkan item yang belum bisa diverifikasi
