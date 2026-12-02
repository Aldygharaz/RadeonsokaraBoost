# LAPORAN IMPLEMENTASI DAN VERIFIKASI ROUND 21: VERIFIKASI R20 DAN HARDENING FITUR UTAMA

Tanggal: 2026-10-09
Pelaksana: Antigravity (Bos / Tech Lead Orchestrator)
Dasar Acuan: `docs/audit/R21/R21_claude_fix_verifikasi-r20.md`
Status: SELESAI (100% Lulus Pengujian Unit & Integrasi — 627 PASS)

---

## 1. EKSEKUTIF SUMMARY

Audit Round 21 oleh Claude mengidentifikasi 5 temuan penting pada sistem Sokara Boost Radeon:
1. `R21-01` [CRITICAL]: Pemanggilan pacer otomatis saat game keluar atau AFK justru menerapkan cap FPS (117) ke desktop karena konteks `auto` ambigu dan mengabaikan nilai 0.
2. `R21-02` [HIGH]: Tombol Quick Apply terkunci permanen setelah klik pertama akibat `QTimer.singleShot` dipanggil dari background worker thread tanpa Qt event loop.
3. `R21-03` [HIGH]: Eksekusi manual CLI di luar harness test antara 21:30 - 22:00 memicu perubahan file `%APPDATA%\FPSBooster\`.
4. `R21-04` [LOW]: Reconcile startup recovery selalu menganggap recovery RTSS dan powercfg diperlukan karena field intent tidak membedakan intent aktif vs intent selesai.
5. `R21-05` [LOW]: Pemeriksaan `sys.modules["unittest"]` di `paths.py` dan `flight_recorder.py` melanggar isolasi environment R8-05.

Seluruh 5 temuan telah diperbaiki secara tuntas dengan bukti verifikasi red-to-green mutation check, penambahan test suite terisolasi di `tests/test_round21_verification.py`, perbaruan pelacak di `docs/audit/STATUS_TEMUAN.md`, dan kelulusan 100% seluruh rangkaian test runner (`627 tests, 0 failures, 0 errors`).

---

## 2. DETAIL PERBAIKAN TEKNIS DAN VERIFIKASI

### [R21-03] Akuntabilitas Aktivitas CLI 21:30 - 22:00 dan Gerbang Mutasi Produksi

#### 1. Laporan Aktivitas CLI Antara 21:30 dan 22:00
Pada rentang waktu 21:30 - 22:00 (Round 20), Antigravity menjalankan perintah CLI triage ad-hoc untuk memverifikasi inisialisasi GUI dan komponen `MainWindow`:
- Perintah yang dijalankan: `python -c "from ui import MainWindow; ..."` dan pengecekan parsial modul UI.
- Dampak: Karena perintah tersebut dijalankan langsung dari terminal tanpa mengeset variabel `SOKARA_TEST=1` (dan tanpa melalui test runner `tests/run_all_tests.py` yang mengisolasi `APPDATA`), runtime memuat path `%APPDATA%\FPSBooster\` host asli Bos. Akibatnya, `settings.json` menuliskan kunci preferensi pacer baru (`pacer_user_*`), dan `session_journal.json` mencatat inisialisasi sesi `sess_14164_...`.
- Tindakan Preventif: Dibuat gerbang mutasi fail-closed dan larangan tegas pada aturan kerja tim.

#### 2. Implementasi Gerbang Mutasi Produksi
Di `core/__init__.py`, ditambahkan fungsi `_production_mutation_allowed()`:
```python
def _production_mutation_allowed() -> bool:
    if is_test_environment():
        return True
    if getattr(sys, "_rb_mutex", None) is not None:
        return True
    return False
```
Fungsi ini dipasang pada seluruh fungsi mutator sistem:
- `core/rtss_pacer_engine.py::ensure_rtss_running`: Jika bukan proses resmi atau test harness, tolak peluncuran RTSS dan catat log `MUTATION_BLOCKED_NOT_APP_PROCESS`.
- `core/cstate_inhibitor.py::apply_cstate_sleep_inhibitor`: Jika bukan proses resmi atau test harness, tolak eksekusi powercfg, kembalikan `{"success": False, "skipped": True, "blocked": True}` dan catat log `MUTATION_BLOCKED_NOT_APP_PROCESS`.
- `core/registry_backup.py::safe_registry_apply`: Jika bukan proses resmi atau test harness, tolak penulisan registry, kembalikan `False` dan catat log `MUTATION_BLOCKED_NOT_APP_PROCESS`.
- `core/__init__.py::_hardened_set_amd_hardware_pacing`: Tolak penulisan FRTC jika mutasi tidak diizinkan.

#### 3. Penegakan Aturan di `AGENTS.md`
Di bagian 6 `AGENTS.md`, ditambahkan aturan tegas:
`Isolasi Mutasi & Eksekusi CLI: Dilarang keras mengeksekusi kode core/ui yang melakukan mutasi sistem di luar runner test resmi (python tests/run_all_tests.py atau python -m unittest tests.<modul> yang selalu mengaktifkan tests/__init__.py dan SOKARA_TEST=1). Dilarang menjalankan skrip ad-hoc python -c "from core ..." atau python -c "from ui ..." tanpa isolasi environment test.`

---

### [R21-01] Pemisahan Konteks Auto Caller (`auto_start`, `auto_release`, `auto_skip`)

#### 1. Akar Masalah
Konteks tunggal `"auto"` di R20 memperlakukan semua pemanggilan otomatis sama: jika `pacer_user_enabled` aktif, maka FPS dipaksa menjadi `pacer_user_target_fps` (117 FPS). Ketika game ditutup (`_on_game_exited`) atau AFK 15 menit (`_on_global_afk_15m`), pemanggil mengirim nilai `0` dengan maksud melepas cap. Namun karena dibungkus `"auto"`, angka 0 diabaikan dan diganti dengan 117 FPS, sehingga RTSS diaktifkan di desktop dan meng-hook aplikasi non-game.

#### 2. Implementasi Tiga Konteks Eksplisit
Konteks dipisahkan menjadi:
- `"auto_start"`: Khusus saat game mulai berjalan. Jika `pacer_user_enabled` aktif dan `pacer_user_target_fps > 0`, terapkan target user. Jika pacer user nonaktif, lewati tanpa mutasi.
- `"auto_release"`: Khusus saat game selesai, AFK, atau restore darurat. Abaikan angka pemanggil, paksa `clean_fps = 0`, lepas runtime pacer (`disable_frame_pacing` + `release_all` + restore C-state), TANPA mengubah atau menghapus preferensi user di `pacer_user_*`.
- `"auto_skip"`: No-op total, mengembalikan `{"success": True, "skipped": True, "target_fps": 0, "effective_fps": 0}` tanpa mutasi apa pun.
- Default Unset Caller: Jika kode memanggil pacer tanpa pembungkus `pacer_caller(...)`, `_current_pacer_caller()` mengembalikan `"auto_skip"` dan mencatat peringatan `PACER_CALLER_UNSET` di `flight_recorder`.

#### 3. Pemetaan Pemanggil
- `realtime_game_sentinel._apply_instant_game_lock` -> `auto_start`
- `MainWindow._on_game_detected` (GUI) -> `auto_skip` (karena sentinel sudah mengunci)
- `MainWindow._on_game_exited` -> `auto_release`
- `MainWindow._on_global_afk_15m` -> `auto_release`
- `realtime_game_sentinel.unified_restore_system_state` -> `auto_release`
- `MasterProfileWorker.run` -> `auto_start`
- `FramePacerWidget._poll_active_target_v2` -> `auto_start`
- `FramePacerWidget._on_quick_apply_clicked` dan aksi UI user lainnya -> `user`

#### 4. Bukti Mutation Check (Red-to-Green)
- Mutasi Uji: Mengubah pembungkus `_on_game_exited` di `ui/__init__.py` dari `auto_release` menjadi `auto_start`.
- Hasil Merah:
  `AssertionError: 117 not less than or equal to 0 : apply should not be called with fps > 0, got 117` (FAILED)
- Pemulihan: Mengembalikan ke `auto_release`.
- Hasil Hijau:
  `test_positive_game_exited_calls_release_without_touching_user_settings ... ok` (PASS)

---

### [R21-02] Jembatan Sinyal Qt QueuedConnection dan Watchdog 15 Detik

#### 1. Akar Masalah
`PacerDispatcher._dispatch_callback` mengeksekusi callback menggunakan `QTimer.singleShot(0, lambda: callback(res))` dari background thread Python (`threading.Thread`). Karena thread worker Python tidak memiliki Qt event loop (`QEventLoop`), timer tidak pernah dieksekusi oleh Qt. Akibatnya, tombol Quick Apply yang di-disable sebelum submit tidak pernah di-enable kembali oleh callback.

#### 2. Implementasi Jembatan Sinyal Thread-Safe
Di `core/pacer_dispatch.py`, dibuat kelas sinyal:
```python
class _PacerCallbackBridge(QObject):
    deliver = pyqtSignal(object, object)  # (callback, result)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.deliver.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def _run(self, cb, res):
        try:
            cb(res)
        except Exception as e:
            logger.warning(f"Pacer callback execution error: {e}")
```
- Inisialisasi Bridge: Bridge dibuat pada GUI thread utama (`app.thread()`) saat `PacerDispatcher.get_instance()` pertama kali dipanggil atau saat modul UI dimuat.
- Pengiriman Callback: Background worker cukup memancarkan `bridge.deliver.emit(callback, res)`. Mekanisme `QueuedConnection` Qt menjamin slot `_run` dieksekusi di thread utama GUI.
- Watchdog Re-Enable: Pada `FramePacerWidget._on_quick_apply_clicked`, dipasang `QTimer` single-shot 15 detik di thread GUI. Jika terjadi kegagalan fatal pada worker, watchdog otomatis mengaktifkan kembali tombol `btn.setEnabled(True)`.

#### 3. Bukti Mutation Check (Red-to-Green)
- Mutasi Uji: Mengubah `_dispatch_callback` kembali menggunakan `QTimer.singleShot(0, lambda: callback(res))`.
- Hasil Merah:
  `AssertionError: False is not true : Button was not re-enabled by dispatcher callback` (FAILED)
- Pemulihan: Mengembalikan pengiriman via `bridge.deliver.emit(callback, res)`.
- Hasil Hijau:
  `test_quick_apply_re_enables_button_via_async_dispatcher ... ok` (PASS)

---

### [R21-04] Penapisan In-Flight Intent pada Reconcile Startup Recovery

#### 1. Akar Masalah
Pemeriksaan di `core/session_journal.py::reconcile_startup_recovery` sebelumnya memeriksa `if rtss_meta.get("intent")`. Nilai intent seperti `"stopped"` atau `"released"` bernilai truthy, sehingga startup normal selalu menandai `needed_recovery = True`, memanggil `stop_rtss()`, dan memancarkan event `CRASH_RECONCILE`. Selain itu, adanya `backup_powercfg_v1` memicu recovery powercfg berulang.

#### 2. Implementasi Penapisan In-Flight
- Penapisan RTSS:
  ```python
  _IN_FLIGHT_RTSS = {"launch", "running"}
  rtss_intent = str(rtss_meta.get("intent") or "").lower()
  is_rtss_in_flight = rtss_intent in _IN_FLIGHT_RTSS or rtss_intent.startswith("patch:")
  ```
  Recovery RTSS hanya dijalankan jika:
  - `limit_active` bernilai `True`, ATAU
  - Terdapat proses RTSS yang masih hidup (`has_living_rtss_pid` dengan validasi `create_time`), ATAU
  - Intent termasuk dalam status in-flight (`launch`, `running`, `patch:*`).
- Penapisan Powercfg: Recovery powercfg hanya dijalankan jika `powercfg.active` bernilai `True` atau `powercfg.intent == "cstate_inhibit"`. Kunci backup dibersihkan setelah restore.
- Verifikasi: Journal dengan `rtss.intent="stopped"` dan `limit_active=False` menghasilkan `needed_recovery=False` dan bebas dari event `CRASH_RECONCILE`.

---

### [R21-05] Unifikasi Deteksi Test Environment ke `core._env`

#### 1. Akar Masalah
`core/paths.py` dan `core/flight_recorder.py` mengecek `"unittest" in sys.modules` atau `"pytest" in sys.modules`. Jika modul produksi atau library mengimpor `unittest`, direktori data produksi berisiko teralihkan ke folder temporary.

#### 2. Implementasi
Heuristik `sys.modules` dihapus sepenuhnya dari `paths.py` dan `flight_recorder.py`. Kedua modul kini mengacu secara terpusat pada `core._env.is_test_environment()`, yang hanya mengevaluasi `SOKARA_TEST == "1"` dan memastikan proses tidak berstatus frozen (PyInstaller).
Verifikasi: Ketika `"unittest" in sys.modules` namun `SOKARA_TEST` tidak diset, `paths.is_test_environment()` mengembalikan `False` dan `paths.app_data_dir()` tetap mengarah ke `%APPDATA%\FPSBooster`.

---

## 3. HASIL PENGUJIAN LENGKAP

### 1. Test Suite Regresi Baru (`tests/test_round21_verification.py`)
- `TestR21PacerCallerDecoupling`:
  - `test_positive_game_exited_calls_release_without_touching_user_settings`: PASS
  - `test_positive_afk_15m_does_not_start_rtss_or_cstate`: PASS
  - `test_negative_gui_game_detected_skips_pacer_apply`: PASS
  - `test_negative_unset_caller_defaults_to_auto_skip_and_logs_warning`: PASS
- `TestR21QtQueuedConnectionBridge`:
  - `test_bridge_delivers_callback_across_threads_safely`: PASS
  - `test_quick_apply_re_enables_button_via_async_dispatcher`: PASS
- `TestR21ProductionMutationGate`:
  - `test_production_mutation_allowed_in_test_env`: PASS
  - `test_mutation_blocked_when_not_in_test_env_and_no_mutex`: PASS
- `TestR21SessionJournalRecoveryReconciliation`:
  - `test_clean_stopped_rtss_does_not_trigger_recovery`: PASS
  - `test_inflight_rtss_intent_triggers_recovery`: PASS
- `TestR21UnifiedTestEnvironment`:
  - `test_unittest_in_sys_modules_without_sokara_test_keeps_production_path`: PASS
Hasil: 11 tests in 3.907s — OK.

### 2. Master Test Suite Runner (`tests/run_all_tests.py`)
Hasil eksekusi master test runner:
`ALL TESTS PASSED: 627 tests completed with 0 errors/failures. (Ran 627 tests in 136.215s, OK skipped=2)`
Total 627 tes lulus 100% tanpa regresi di seluruh modul aplikasi.

---

## 4. PEMBARUAN PELACAK STATUS (`STATUS_TEMUAN.md`)

Seluruh status temuan di `docs/audit/STATUS_TEMUAN.md` telah disinkronkan:
- `R20-P2-01`: Diperbarui ke `FIXED-UNIT` (penyelesaian penuh pemisahan konteks `auto_start`, `auto_release`, `auto_skip`).
- `R20-P1-01`: Diperbarui ke `FIXED-UNIT` (penyelesaian penuh `_PacerCallbackBridge` Qt QueuedConnection).
- `R20-P3-02`: Diperbarui ke `FIXED-UNIT` (penapisan in-flight recovery).
- `R21-01` s/d `R21-05`: Ditambahkan dan berstatus `FIXED-UNIT` dengan rujukan file dan unit test.

---

## 5. PANDUAN UJI MESIN HOST UNTUK BOS

Langkah-langkah pengujian di mesin host (Ryzen 7 3700X + RX 6700 XT):

1. **Pembersihan State Awal**:
   - Buka aplikasi Sokara Boost Radeon sekali, tunggu 10 detik, lalu tutup melalui tray (Exit).
   - Periksa `%APPDATA%\FPSBooster\session_journal.json`: pastikan `dirty` bernilai `false`.
2. **Uji Quick Apply (R21-02)**:
   - Buka menu Frame Pacer, masukkan angka 117 FPS, klik tombol Apply.
   - Tunggu 5 detik: tombol Apply harus aktif kembali (tidak terkunci) dan label status menunjukkan angka 117 FPS.
3. **Uji Siklus Game Start dan Game Exit (R21-01)**:
   - Jalankan game non-anti-cheat (contoh: Cyberpunk 2077 / game DX11/DX12). Cek overlay RTSS aktif pada 117 FPS.
   - Tutup game, tunggu 15 detik.
   - Buka Task Manager: proses `RTSS.exe` milik Sokara tidak boleh tetap berjalan di desktop, dan aplikasi desktop (browser, Discord) tidak boleh dibatasi ke 117 FPS.
4. **Uji Game Anti-Cheat (R10-04)**:
   - Jalankan game anti-cheat (contoh: Valorant / Apex Legends). Pastikan RTSS tidak menyuntik proses dan pembatasan dialihkan ke FRTC driver AMD tanpa risiko ban.
