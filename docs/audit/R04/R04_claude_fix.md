# AUDIT_FIX_ROUND4.md — Sokara Boost Radeon: Instruksi Perbaikan untuk AI Agent

> Untuk: AI coding agent (Antigravity). Baca `CLAUDE.md` di root project SEBELUM mengubah apa pun.
> Sumber: audit statis Round 4 (pembacaan kode + disassembly `.pyc`). Test suite BELUM dijalankan saat audit.
> Nomor baris berasal dari salinan staging dan bisa meleset beberapa baris. **Verifikasi dengan membuka file sebelum edit.**

---

## 0. ATURAN MUTLAK (pelanggaran = batalkan task)

1. DILARANG menyentuh/menambah/mengaktifkan BCD edit (`bcdedit`). Arsip permanen.
2. DILARANG menghapus file (`rm`, `del`, `Remove-Item`, `unlink`, `os.remove`, `shutil.rmtree`). Untuk file lama/korup: **rename atau pindahkan** ke `backups/` / `scratch/` (atau `*.corrupt-<timestamp>`).
3. DILARANG emoji sebagai icon di UI PyQt6. Pakai SVG / QIcon / QPainter / teks polos.
4. Setiap modifikasi Registry: **baca nilai lama -> simpan ke settings_store (`backup_*`) -> verifikasi backup tersimpan -> baru tulis**. Restore = kembalikan nilai persis dari backup; `DeleteValue` HANYA jika nilai awal `NOT_PRESENT`. Hapus backup hanya setelah restore terverifikasi (read-back).
5. Core 14 & 15 (Ryzen 7 3700X) = Audio Sanctuary (`audiodg.exe`, RNNoise). Tidak boleh dialokasikan ke game/profil apa pun (termasuk `ALL_THREADS`, `ALL_PHYSICAL`, dan reset-to-all).
6. Semua request affinity lewat `core/affinity_arbiter.py` dan patuhi hierarki: audio_sanctuary/streamer_optimizer 100 > master_profile 95 > manual 90 > camera_zone 85 > frame_pacer 80 > daemon 70 > sentinel 60 > dynamic_scheduler 50 > mumu_optimizer 40 > probalance 35.
7. Semua subprocess lewat `core/safe_exec.py` (`run_silent()` / `run_powershell_silent()`), `CREATE_NO_WINDOW`, `stdin=DEVNULL`.
8. Logging error: API yang benar adalah `flight_recorder.record_event(subsystem, event_type, message, level, data)`. **`log_event` TIDAK ADA** (CLAUDE.md §5.5 salah, perbaiki doc itu juga).
9. Setiap perbaikan WAJIB punya regression test baru di `tests/` (unittest + MagicMock, `patch("winreg.*")`, gaya `tests/test_bug_hunt_r3_verification.py`). Test tidak boleh menulis registry/file riil.
10. Modul `.pyc`-only (`optimizer`, `profiles`, `settings_store`, `frame_pacer`, `precision_pacer_engine`, `telemetry_worker`, `native_api`, `daemon`, `advanced_kernel`, `ui/main_window`) TIDAK bisa diedit langsung. Perbaikan lewat monkey-patch di `core/__init__.py` / `ui/__init__.py`, atau wrapper di modul `.py` terbuka. Inspeksi pakai `dis`.

## 1. Cara Kerja (wajib)

- Kerjakan per task (T1, T2, ...). Satu task = perubahan + test + jalankan suite.
- Setelah tiap task: `python tests\run_all_tests.py` harus tetap **0 failures, 0 errors** (baseline 266 tests, 2 skipped; jumlah naik sesuai test baru).
- Jangan refactor di luar scope. Jangan ubah perilaku yang tidak tercantum.
- Jika temuan ternyata tidak valid setelah dibaca langsung, jangan paksa ubah. Catat di `scratch/round4_notes.md` beserta alasan.
- Laporan akhir: tabel task -> status -> file diubah -> test baru -> hasil suite.

---

## 2. TASK LIST (urut prioritas)

### T1 [CRITICAL] Persistence settings/profiles tahan korupsi

**File:** `core/__init__.py` (`_hardened_atomic_save_json` ~604-636, `_hardened_load_profiles` ~568-578), perilaku `core/settings_store.pyc` & `core/profiles.pyc`.

**Masalah:**
- Fallback direct-write membuka target mode `w` (truncate). Crash di tengah menghasilkan file 0 byte / null bytes.
- `.bak` dibuat setelah tulis temp (~616-619), bukan dari versi valid sebelum replace.
- `settings_store.load_settings` mengembalikan default ter-cache saat parse error; `save_settings` berikutnya menimpa file dengan default => seluruh `backup_*` registry hilang (data tidak bisa dipulihkan).
- `save_settings` mengabaikan return `atomic_save_json`.
- `profiles.load_profiles` hanya menangkap `JSONDecodeError`/`OSError` (null bytes bisa memicu `UnicodeDecodeError`/`ValueError`). `_hardened_load_profiles` tidak punya else-return.

**Perbaikan:**
1. Hapus fallback truncate. Alur: validasi data (json.dumps sukses) -> tulis `*.tmp` -> `flush` + `os.fsync` -> salin file lama yang VALID ke `.bak` -> `os.replace(tmp, target)`. Jika gagal: return `False`, `record_event(..., level="ERROR")`, file lama utuh.
2. Loader (settings & profiles): tangkap `Exception`. Jika file kosong/null/JSON rusak: **rename** ke `<nama>.corrupt-<YYYYmmdd-HHMMSS>` (bukan delete), coba muat `.bak`, jika `.bak` juga rusak baru default. Catat ke flight_recorder.
3. Mode degraded: jika settings gagal dimuat dan tidak ada `.bak` valid, set flag; `save_settings` TIDAK boleh menimpa file yang berisi kunci `backup_*` dengan default. (Implementasikan via wrapper di `core/__init__.py`.)
4. Periksa & propagasikan return value save.
5. `_hardened_load_profiles`: tambah return default eksplisit pada semua cabang.

**Test baru:** `tests/test_persistence_corruption.py`, `tests/test_atomic_save_crash_safety.py`
- File `b"\x00"*N`, kosong, JSON terpotong, file terkunci -> tidak crash, dikarantina (rename), `.bak` dipakai, kunci `backup_*` tidak hilang.
- `os.replace` dipatch raise -> file lama utuh, return False.
- Pastikan tidak ada path kode yang membuka target dengan `"w"` langsung.
- Gunakan `tempfile.TemporaryDirectory`, jangan sentuh `%APPDATA%` riil.

---

### T2 [CRITICAL] closeEvent mematikan worker padahal app hide-ke-tray

**File:** `ui/__init__.py` (patched `closeEvent` ~386-446, `_hardened_boost_profile`/`_apply_preset` ~472-498, `changeEvent` ~501-515, `event` ~517-531), `ui/main_window.pyc` (`closeEvent`, `_force_quit`, `_restore_from_tray`).

**Masalah:**
- Patch `closeEvent` men-stop SEMUA worker lalu memanggil closeEvent asli yang hanya hide-ke-tray + `event.ignore()`. Klik X mematikan telemetry/sentinel/scheduler sementara app masih hidup di tray => optimasi mati diam-diam saat game jalan.
- `wait(2500)` di GUI thread di `_hardened_boost_profile`/`_apply_preset` => freeze sampai 2,5 detik.
- `changeEvent`/`event` memakai `ActivationChange` tanpa `isActiveWindow()`/`isMinimized()` => throttle/unthrottle telemetry salah.
- `_restore_from_tray` hanya unthrottle telemetry; worker yang sempat berhenti tidak dihidupkan ulang.

**Perbaikan:**
1. `closeEvent` patched: delegasikan ke handler asli (hide-ke-tray). JANGAN stop worker. Teardown penuh hanya via `_force_quit` / `_execute_full_system_teardown`.
2. Ganti `wait(2500)` di GUI thread dengan signal `finished` / pola async (stop-flag + join di worker/thread lain).
3. `changeEvent`/`event`: cek `isMinimized()` / `isActiveWindow()` sebelum throttle/unthrottle.
4. `_restore_from_tray`: setelah unthrottle, mulai ulang worker yang `not isRunning()` (idempotent).

**Test baru:** `tests/test_close_event_lifecycle.py`
- Panggil `closeEvent` dengan event mock: worker `.stop` TIDAK dipanggil, `event.ignore()` dipanggil, window hidden.
- `_force_quit` memanggil teardown semua worker (daftar nama: telemetry_worker, scheduler_worker, auto_boost_daemon, probalance_worker, eco_idle_worker, auto_ram_worker, hotkey_worker, game_sentinel, islc_worker, global_afk, game_watcher, game_scanner_worker, dns_worker, boost_worker, defender_worker, restore_worker). Mock `os._exit` dan `QApplication.quit`.
- Tidak ada pemanggilan `.wait(` > 0 pada GUI-thread path (patch `QThread.wait` dan assert).

---

### T3 [CRITICAL/HIGH] TelemetryWorker.stop tidak membangunkan loop

**File:** `core/__init__.py` (`_hardened_tw_run` ~753-795), `core/telemetry_worker.pyc` (`stop` = `_running=False; wait(800)`).

**Masalah:** `_hardened_tw_run` memakai `_wake_event.wait()` tetapi `stop()` tidak pernah `set()` event itu => thread tersangkut, `wait(800)` timeout, freeze/leak saat close.

**Perbaikan:** Patch `TelemetryWorker.stop`: `_running=False` -> `_wake_event.set()` -> `wait(<=800)`. Pastikan `_wake_event` dibuat sebelum `run` dan di-clear dengan benar saat start ulang.

**Test baru:** (di `tests/test_close_event_lifecycle.py` atau file baru) `stop()` memanggil `_wake_event.set()`, dan run-loop keluar < 1 detik (pakai event nyata + thread, tanpa Qt riil jika memungkinkan).

---

### T4 [CRITICAL/HIGH] Registry write tanpa backup / backup tercemar

Terapkan **satu helper bersama** (mis. `core/registry_backup.py`, file BARU) dengan API kira-kira:
`safe_registry_apply(hive, subkey, name, new_value, reg_type, backup_key)` dan `safe_registry_restore(backup_key, hive, subkey, name)`:
- baca lama (catat `NOT_PRESENT` bila tidak ada, simpan juga `reg_type`)
- simpan ke settings_store, **read-back verifikasi backup**; jika gagal -> BATALKAN write (fail-closed), log `record_event`
- JANGAN timpa backup yang sudah ada (cegah backup tercemar saat apply dipanggil 2x)
- tulis, read-back verifikasi
- restore: kembalikan nilai+tipe persis; `DeleteValue` hanya jika `NOT_PRESENT`; hapus backup hanya setelah read-back restore cocok

Terapkan ke modul berikut (periksa tiap modul; sebagian sudah punya backup parsial, perbaiki yang tidak simetris):

| Modul | Catatan |
|---|---|
| `core/gpu_clock_lock.py` | Tulis tanpa backup / backup tercemar. Memengaruhi restore R3-04 (`gpu_clock_governor`). Pastikan governor dan lock berbagi backup yang sama tanpa saling menimpa. |
| `core/audio_latency.py` | Backup ditulis setelah/tanpa write; pastikan 6 parameter MMCSS simetris (R3-07). |
| `core/network_traffic.py` | Backup `NetworkThrottlingIndex`, `SystemResponsiveness` sebelum write; cakup juga kunci TCP/IP lain yang ditulis. |
| `core/__init__.py` ~671-675, 732-735 | `DeleteValue D3D12ShaderCacheMaxSizeBytes` tanpa syarat: backup dulu; restore sesuai backup. |
| `core/anti_stutter.py` ~206-317 | TDR: backup bisa terhapus meski restore gagal; R2-01 mengembalikan baseline hardcoded, bukan nilai asli user. Gunakan nilai backup. |
| `core/msi_injector.py` ~160-262 | Backup per-device-key, verifikasi, rollback bila gagal. |
| `core/dxgi_hardware_sync.py`, `core/hardware_present_engine.py` | Hapus `Dwm\OverlayTestMode` (MPO) dan timpa `DirectXUserGlobalSettings` tanpa backup. **Merge** nilai `DirectXUserGlobalSettings` (jangan timpa seluruh string; pertahankan opsi user), backup `OverlayTestMode`, restore persis. |
| `core/amd_sam_optimizer.py`, `core/fast_zero_paging.py` | Verifikasi simetri backup/restore R3-01/R3-02; tambah read-back. |

**Test baru:** `tests/test_registry_nondestructive.py` (parametrik per modul, `patch("winreg.*")`):
- urutan panggilan: `QueryValueEx` -> simpan backup -> `SetValueEx`
- gagal simpan backup -> `SetValueEx` TIDAK dipanggil
- restore mengembalikan nilai & tipe persis; `NOT_PRESENT` -> `DeleteValue`; selain itu TIDAK `DeleteValue`
- restore gagal -> backup tidak dihapus
- apply dua kali -> backup pertama tidak tertimpa
- `DirectXUserGlobalSettings`: opsi user yang ada tetap tersimpan setelah apply+restore

---

### T5 [HIGH] AccessDenied anti-cheat: silent swallow + sanctuary leak

**File:** `core/affinity_arbiter.py` (~65-71, 113-115, 254-256, `reset_all_affinity_locks` ~153-179), `core/realtime_game_sentinel.py` (~236-237, 340-496, 512-665), `core/streaming_zone_verifier.py` (except di ~122-123, 161-162, 172-173, 230-231, 245-246, 272-273), `core/dynamic_scheduler.py` (~139-140), `core/anti_stutter.py` (`enforce_all_threads_affinity` ~67-83), `core/io_priority_engine.py`.

**Masalah:**
- `psutil.AccessDenied` (Valorant/Vanguard, EAC, BattlEye, ACE/Delta Force) ditelan diam-diam (return False / pop) tanpa flight_recorder; state arbiter bisa tidak konsisten.
- `reset_all_affinity_locks` mereset ke SEMUA core termasuk 14/15 (melanggar aturan #5).
- `request_affinity(force=True)` di streaming verifier bisa melewati hierarki.
- `io_priority_engine`: return memakai `or` sehingga kegagalan IO tertutup hasil lain.
- `dynamic_scheduler`: pemanggilan fungsi pyc di ~139-140 tanpa try.

**Perbaikan:**
1. Tangkap `psutil.AccessDenied` terpisah dari `NoSuchProcess`; `record_event(..., level="WARN")` dengan rate-limit (mis. 1x/PID/60 detik); tandai PID `protected` supaya tidak di-retry setiap tick; jangan tinggalkan lock arbiter yatim.
2. `reset_all_affinity_locks`: set target = semua core **dikurangi {14, 15}** (gunakan fungsi sanctuary-core yang sudah ada di arbiter), kecuali requester audio_sanctuary.
3. Streaming verifier: ganti `force=True` ke jalur normal arbiter (requester `streamer_optimizer` sudah prioritas 100); log tiap except dengan rate-limit.
4. `io_priority_engine`: pakai `and`/status terpisah per langkah; kembalikan False bila salah satu gagal.
5. Bungkus pemanggilan pyc yang tak terlindungi dengan try + log.

**Test baru:** `tests/test_anticheat_accessdenied.py`
- `psutil.Process.cpu_affinity/nice` raise `AccessDenied` -> tidak ada exception keluar, `record_event` terpanggil (mock flight_recorder), PID ditandai protected, tidak ada retry berulang dalam jendela rate-limit.
- `reset_all_affinity_locks` -> argumen `cpu_affinity` tidak mengandung 14/15.
- `io_priority_engine`: satu langkah gagal -> return False.

---

### T6 [HIGH] Hotkey, crash-log path, emoji

1. **`core/global_hotkeys.py` (~62):** F11 terdaftar tanpa modifier (mengganggu app/game lain). Wajibkan modifier (mis. Ctrl+Alt+F11 atau konfigurabel). Periksa return `RegisterHotKey` (0 = gagal, ambil `GetLastError`) dan `record_event`. Ganti polling 50ms dengan `GetMessage`/event bila memungkinkan.
2. **`main.py` + `RadeonBoost.spec`:** build onefile -> `logs/` relatif ke `__file__` berada di `_MEIPASS` (temp, hilang saat exit). Arahkan crash dump dan flight-recorder dump ke `%APPDATA%\FPSBooster\logs` (buat folder jika belum ada; jangan hapus apa pun).
3. **Emoji UI:** hapus semua emoji sebagai icon di `ui/__init__.py` (~14 baris), `ui/in_game_debug_pill.py` (~24), `ui/sokara_doctor_widget.py` (~11). Ganti dengan SVG/QIcon/QPainter atau teks polos. Jangan ubah logika.
4. `ui/in_game_debug_pill.py`: cache hasil `cpu_affinity()` per PID (jangan panggil tiap tick), dan tampilkan state "unknown/abu-abu" saat query gagal (bukan badge hijau fail-open).

**Test baru:** `tests/test_hotkey_registration.py` (RegisterHotKey gagal -> dicatat, tidak ada hotkey tanpa modifier), `tests/test_no_emoji_ui.py` (pindai `ui/*.py` untuk rentang codepoint emoji: U+1F300-1FAFF, U+2600-27BF, U+2B50, U+FE0F, dst; allowlist kosong), `tests/test_log_path_appdata.py` (path log tidak berada di `sys._MEIPASS`).

---

### T7 [MEDIUM] Thread lifecycle & exception hygiene lainnya

- `core/realtime_game_sentinel.py`: log tiap `except` di `run()` (rate-limit); bersihkan `_SENTINEL_INSTANCE` di `stop()`; `stop()` jangan `wait(2500)` di GUI thread; `KNOWN_GAMES_DICT` kunci generik -> gunakan nama exe exact.
- `core/dynamic_scheduler.py` (~120-126): ganti pencocokan substring dua arah dengan match exact / set (hindari false-positive); `set_active_game`/`stop()` memanggil pause/resume service di GUI thread -> pindahkan ke thread latar.
- `core/gpu_clock_governor.py` (~60-209, 225-502): try/finally supaya clock selalu dipulihkan saat error; log jalur diam.
- `core/profiles` (via wrapper): lihat T1.
- Seluruh `except: pass` / `except Exception: pass` di `core/*.py` dan `ui/*.py`: tambahkan `record_event` (rate-limit di loop panas). Pengecualian sah (mis. cleanup best-effort saat shutdown) masuk allowlist eksplisit di test.

**Test baru:** `tests/test_exception_hygiene_scan.py` — pemindai AST yang gagal bila ada handler yang body-nya hanya `pass`/`continue`/`return` tanpa panggilan `record_event`/`logging`, dengan allowlist `(file, fungsi)` eksplisit dan terdokumentasi. `tests/test_sentinel_lifecycle.py` — `_SENTINEL_INSTANCE` dibersihkan setelah `stop()`; scheduler pause/resume tidak dipanggil di thread utama.

---

### T8 [MEDIUM, PERLU VERIFIKASI DI MESIN] Windows 11 24H2

**File:** `core/timer_irq_lock.py` (~53-55), `core/native_api.pyc` (`disable_process_power_throttling`).

**Masalah:** "Mitigasi" BUG-03 hanya log (tidak ada tindakan). Win11 mengabaikan request timer resolution dari proses yang minimize/occluded. `disable_process_power_throttling` hanya memakai mask `EXECUTION_SPEED`, belum `PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION` (0x4).

**Perbaikan:** Tambahkan flag `IGNORE_TIMER_RESOLUTION` (0x4) pada `PROCESS_POWER_THROTTLING_STATE` (ControlMask & StateMask) dengan wrapper di `core/__init__.py` atau modul `.py` baru (karena `native_api` adalah pyc). Pertahankan release dengan nilai yang benar dan idempotent (`_TIMER_PERIOD_LOCKED`). Jangan ubah registry `GlobalTimerResolutionRequests` tanpa pola backup (T4).

**Test baru:** `tests/test_native_timer_flags.py` — mock `ctypes`/`NtSetInformationProcess`; assert mask 0x4 ikut diset. Ini hanya unit test mock; **perilaku asli diverifikasi manual di mesin user** (`clockres`, PresentMon) — tulis catatan itu di laporan, jangan klaim terbukti.

---

### T9 [LOW] Dokumentasi

- `CLAUDE.md` §5.5: ganti `flight_recorder.log_event()` dengan `flight_recorder.record_event(subsystem, event_type, message, level, data)`.
- Tambahkan bagian "Round 4" di §4 dengan ringkasan task T1-T8 setelah selesai dan lulus.

---

## 3. Catatan Verifikasi Tambahan

- `native_api.query_timer_resolution` adalah alias `get_current_timer_resolution` — BUKAN bug, jangan ubah.
- `bare except` di `core/dxgi_hardware_sync.py` sudah diganti R1 (BUG-04); verifikasi tidak ada regresi, bukan task baru.
- BUG-03 (R1), R3-04, R3-07, R2-01 dianggap **belum tuntas** (lihat T4/T8). Jangan mengandalkan test lama sebagai bukti benar; tulis test perilaku baru.
- Setelah semua task: jalankan `python tests\run_all_tests.py`, lalu `python sokara_doctor.py --all`. Rebuild EXE (`pyinstaller --noconfirm RadeonBoost.spec`) hanya jika diminta.

## 4. Definition of Done

- [ ] T1-T9 selesai, tiap task punya test baru yang lulus
- [ ] `python tests\run_all_tests.py`: 0 failures, 0 errors (skipped tetap 2)
- [ ] `grep` tidak menemukan `bcdedit`, emoji di `ui/`, `except: pass` tanpa log di luar allowlist
- [ ] Tidak ada file yang dihapus (cek `git status`: tidak ada status `D`)
- [ ] Laporan akhir berupa tabel task/status/file/test/hasil suite
