# R21 - Verifikasi R20 + Bug Fatal Fitur Utama (Ronde 2)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R21/R21_claude_fix_verifikasi-r20.md`
Basis: kode setelah `docs/audit/R20/R20_antigravity_report_fitur-utama-fatal.md` (2026-10-09 22:00), plus data asli di `%APPDATA%\FPSBooster\` (settings.json 21:56, session_journal.json 21:47, logs\fault.log 19:03).
Metode: baca `.py` + disassembly `.pyc` (python3.11 `dis`). Test suite TIDAK dijalankan oleh Claude; angka 616 PASS adalah klaim Antigravity.

Aturan mutlak tetap berlaku: tanpa bcdedit, Zero Deletion, Zero Unicode Emoji, registry backup-verify-restore exact, core 14/15 Audio Sanctuary, affinity hanya lewat `core/affinity_arbiter.py`, subprocess hanya lewat `core/safe_exec.py`, setiap fix wajib regression test positif + negatif.

---

## 0. Hasil Verifikasi R20

| Item | Status Claude | Catatan |
|---|---|---|
| R20-P2-01 Preferensi user dipisah | [PASS sebagian] | `pacer_user_*` + `pacer_caller()` ada dan pemanggil sudah dibungkus. Game start sekarang benar. Tapi panggilan "lepas cap" otomatis (game keluar, AFK) berubah jadi "pasang cap lagi" (R21-01) |
| R20-P2-02 Pin AC | [PASS] | `_hardened_pin_target_to_ccx` (core/__init__.py 1236-1290) melewati game AC dan PID milik sentinel, tanpa fallback `cpu_affinity` langsung |
| R20-P1-01 Dispatcher | [FAIL] | Apply jalan di worker, tapi callback ke UI tidak pernah sampai, jadi tombol Apply terkunci (R21-02) |
| R20-P3-01 Path absolut | [PASS] | `core/paths.py`, `os.chdir` di main. Catatan kecil R21-05 |
| R20-P3-02 Dirty flag | [PASS sebagian] | `_recompute_dirty` + `mark_clean_shutdown` ada, tapi recovery tetap jalan setiap startup (R21-04) |
| R20-P1-02 Trace QPainter | [PASS] | Trace sekali di `_qt_message_handler`. Belum ada data karena app belum dibuka sejak 19:03 |
| Pengulangan boost 4x | [PASS] | Hilang dari `_polling_launch_and_boost` |
| Clamp VRR di atas refresh | [PASS] | `pacer_backend._vrr_clamp` + opt-in `pacer_allow_above_refresh` |

---

## 1. Temuan

### [R21-01] Game ditutup atau AFK malah memasang cap FPS lagi di desktop
- **Area**: Frame Pacer (P2) - fitur utama
- **Lokasi Kode**:
  - `ui/main_window.pyc::_on_game_exited` (baris sumber 3606): `frame_pacer.apply_hot_pacing(0)`, artinya "lepas cap".
  - `ui/main_window.pyc::_on_global_afk_15m` (baris 3749): `frame_pacer.apply_hot_pacing(0)`.
  - Keduanya dibungkus `pacer_caller("auto")` di `ui/__init__.py` (1682 dan 1764).
  - `core/__init__.py::_hardened_apply_hot_pacing` (sekitar 620-635): pada kind `"auto"`, kalau `pacer_user_enabled` True, `clean_fps = user_fps`. Angka 0 dari pemanggil diabaikan, jadi "lepas" berubah menjadi "pasang 117".
- **Tingkat Risiko**: [CRITICAL]
- **Dampak Potensial**:
  - Setiap game ditutup (setelah grace 8 detik), sentinel memancarkan `game_unfocused` lalu menjalankan `unified_restore_system_state` di thread terpisah (melepas cap). Pada saat yang hampir sama, `_on_game_exited` di GUI menerapkan cap lagi. Hasil akhir tergantung siapa yang selesai terakhir (race).
  - Kalau GUI menang: tidak ada game aktif, jadi `game_exe=""` dan pacer menulis limit ke profil `Global` RTSS. Kalau RTSS sudah dimatikan restore, `ensure_rtss_running()` menyalakannya lagi di desktop (melanggar R8-04). RTSS kemudian meng-hook semua aplikasi 3D di desktop (browser, Discord, video player) dengan limit 117, C-state inhibitor (`PROCTHROTTLEMIN=100`, boost aggressive) dipasang lagi, dan precision pacer engine hidup lagi.
  - Semua ini berjalan sinkron di GUI thread (bukan lewat dispatcher), jadi jendela bisa beku sampai sekitar 6 detik setiap kali game ditutup.
  - AFK 15 menit, yang tujuannya melepas semuanya untuk hemat daya, justru memasang ulang semuanya.
- **Akar Masalah**: Konteks `"auto"` hanya punya satu arti ("pakai angka user"), padahal pemanggil otomatis punya dua maksud berbeda: MULAI (game masuk) dan LEPAS (game keluar/AFK).
- **Rekomendasi Solusi Teknis**:
  1. Ganti `"auto"` menjadi tiga konteks eksplisit:
     - `"auto_start"`: abaikan fps pemanggil; kalau `pacer_user_enabled` dan `pacer_user_target_fps > 0`, terapkan angka user; kalau tidak, no-op.
     - `"auto_release"`: abaikan fps pemanggil; lepas runtime (`disable_frame_pacing` + `release_all` + restore C-state) TANPA mengubah `pacer_user_*`.
     - `"auto_skip"`: no-op total, kembalikan `{"skipped": True}`.
  2. Pemetaan:
     - `realtime_game_sentinel._apply_instant_game_lock` -> `auto_start` (pemilik tunggal saat game mulai)
     - `MainWindow._on_game_detected` (GUI) -> `auto_skip` (sentinel sudah menerapkan; GUI hanya sinkron tampilan)
     - `MainWindow._on_game_exited`, `_on_global_afk_15m`, `unified_restore_system_state` -> `auto_release`
     - `FramePacerWidget._poll_active_target_v2`, `MasterProfileWorker.run` -> `auto_start`
  3. Default `_current_pacer_caller()` saat konteks tidak diset: ubah dari `"user"` menjadi `"auto_skip"` + flight_recorder `PACER_CALLER_UNSET` (level WARNING). Pemanggil yang lupa dibungkus tidak boleh diam-diam dianggap user dan menimpa preferensi.
  4. Regression test:
     - Positif: user 117 aktif -> `_on_game_exited` -> `pacer_backend.apply` TIDAK dipanggil dengan fps > 0, `release_all` dipanggil, `pacer_user_enabled` tetap True, `pacer_user_target_fps` tetap 117.
     - Positif: `_on_global_afk_15m` -> tidak ada `ensure_rtss_running`, tidak ada `apply_cstate_sleep_inhibitor`.
     - Negatif: `_on_game_detected` versi GUI -> `pacer_backend.apply` tidak dipanggil sama sekali (sentinel yang menerapkan).
     - Negatif: panggilan `apply_hot_pacing(60)` tanpa konteks -> tidak mengubah `pacer_user_*` dan tercatat `PACER_CALLER_UNSET`.
     - Mutation check: kembalikan `_on_game_exited` ke `auto_start` -> test positif pertama HARUS merah.

### [R21-02] Tombol Quick Apply terkunci setelah klik pertama (callback dispatcher tidak pernah jalan)
- **Area**: Frame Pacer UI (P2) / Dashboard (P1)
- **Lokasi Kode**:
  - `core/pacer_dispatch.py::_dispatch_callback`: dari worker `threading.Thread` memanggil `QTimer.singleShot(0, lambda: callback(res))`.
  - `ui/__init__.py::_hardened_on_quick_apply_clicked`: `btn.setEnabled(False)` sebelum submit; diaktifkan lagi HANYA di `_on_done` (callback).
  - Pola yang sama sudah ada sebelumnya di `ui/__init__.py` sekitar baris 1421 (`_bg_fix` -> `QTimer.singleShot(0, _on_done)` untuk tombol "Re-Lock Pacing").
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - `QTimer.singleShot` tanpa objek konteks menjadwalkan callback ke thread pemanggil. Thread Python biasa tidak punya event loop Qt, jadi callback tidak pernah dieksekusi (Qt biasanya mencetak "Timers can only be used with threads started with QThread" atau diam saja).
  - Akibatnya, setelah klik Apply pertama, cap memang diterapkan di background, tapi tombol Apply tetap nonaktif, label status tidak update, dan `_handle_result` tidak jalan sampai app di-restart. User tidak bisa mengganti FPS dari halaman utama Frame Pacer.
  - Test tidak menangkap ini karena saat `SOKARA_TEST=1` jalur sinkron yang dipakai, bukan dispatcher.
- **Akar Masalah**: Callback lintas thread memakai timer, bukan mekanisme sinyal Qt yang thread-safe.
- **Rekomendasi Solusi Teknis**:
  1. Jembatan sinyal yang dibuat di GUI thread:
     ```python
     from PyQt6.QtCore import QObject, pyqtSignal, Qt

     class _CallbackBridge(QObject):
         deliver = pyqtSignal(object, object)  # (callback, result)
         def __init__(self):
             super().__init__()
             self.deliver.connect(self._run, Qt.ConnectionType.QueuedConnection)
         def _run(self, cb, res):
             try:
                 cb(res)
             except Exception as e:
                 logger.warning(f"Pacer callback error: {e}")
     ```
     Buat instance-nya sekali dari GUI thread (misal di `MainWindow.__init__` lewat patch, atau saat `PacerDispatcher.get_instance()` pertama dipanggil dari GUI; pastikan `QThread.currentThread() == app.thread()`, dan kalau tidak, panggil `bridge.moveToThread(app.thread())`). Worker cukup `bridge.deliver.emit(callback, res)`.
  2. Terapkan bridge yang sama untuk `_bg_fix` (Re-Lock Pacing).
  3. Pengaman: kalau callback belum datang dalam 15 detik, aktifkan lagi tombol lewat `QTimer` yang dibuat di GUI thread.
  4. Regression test (dengan `QApplication` offscreen dan jalur NON-test): submit job dari GUI thread, jalankan event loop maksimal 2 detik -> callback terpanggil tepat sekali dan tombol aktif lagi. Tambahkan test yang memaksa `SOKARA_TEST` tidak dipakai untuk jalur dispatcher.
  5. Uji mesin: klik Apply 117, tunggu 5 detik -> tombol bisa diklik lagi dan status menampilkan 117.

### [R21-03] Kode produksi dijalankan di luar harness test dan mengubah state asli PC Bos
- **Area**: Proses kerja agen / keamanan sistem
- **Bukti dari mesin**:
  - `logs\fault.log` terakhir ditulis 2026-10-09 19:03 (setiap start app selalu menulis baris `QFont::setPointSize` ke file ini). Artinya app Sokara tidak dibuka sejak 19:03.
  - Tetapi `settings.json` berubah 21:56: muncul `pacer_user_enabled=true`, `pacer_user_target_fps=117`, `pacer_user_preset="fps_117"` (key baru R20), `frame_pacer_enabled=true`, `frame_pacer_preset="profile_80"`, `frame_pacer_driver_ceiling=117`, `display_vrr_mode="on"`.
  - `session_journal.json` berubah 21:47 dengan `session_id` baru `sess_14164_...`, `seq: 1`, dan `rtss.intent="launch"`. Intent ini hanya ditulis `ensure_rtss_running()` SETELAH lolos cek `is_test_environment()`. Artinya ada proses NON-test yang mencoba meluncurkan RTSS asli.
  - Journal juga mencatat `powercfg.active=true` sejak 21:36 (C-state inhibitor diterapkan oleh proses non-test).
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**: Preferensi pacer Bos di-set oleh agen, bukan oleh Bos. RTSS bisa diluncurkan, power plan bisa diubah, dan registry FRTC bisa ditulis di mesin asli tanpa sepengetahuan Bos. Ini juga membuat data "bukti mesin" tidak bisa dipercaya karena state sudah tercampur.
- **Akar Masalah**: Verifikasi manual (misal `python -c "from core import frame_pacer; ..."` atau menjalankan file test langsung tanpa paket `tests`) memakai APPDATA asli dan tanpa `SOKARA_TEST=1`.
- **Rekomendasi Solusi Teknis**:
  1. Antigravity menuliskan di laporan R21 perintah apa saja yang dijalankan antara 21:30 dan 22:00, dan dampaknya.
  2. Gerbang mutasi produksi: di `core/__init__.py`, fungsi `_production_mutation_allowed()` yang True hanya kalau `getattr(sys, "_rb_mutex", None)` ada (artinya proses dimulai lewat `main.py` dengan mutex instance) ATAU `SOKARA_TEST=1` dengan APPDATA terisolasi. Panggil di `ensure_rtss_running`, `apply_cstate_sleep_inhibitor`, `safe_registry_apply`, `set_amd_hardware_pacing`. Kalau False: tolak, catat `MUTATION_BLOCKED_NOT_APP_PROCESS`.
  3. Aturan kerja di `AGENTS.md`: dilarang menjalankan kode core di luar `python tests/run_all_tests.py` atau `python -m unittest tests.<modul>` (yang pasti memuat `tests/__init__.py`).
  4. Pemulihan untuk Bos: buka Sokara sekali lalu tutup normal. Recovery startup akan menghentikan RTSS milik Sokara dan mengembalikan powercfg dari backup. Setelah itu cek bagian 3 langkah 0.
  5. Regression test: tanpa `sys._rb_mutex` dan tanpa `SOKARA_TEST` -> `ensure_rtss_running()` return False tanpa `Popen`.

### [R21-04] Recovery startup selalu dianggap "perlu" karena intent RTSS/powercfg selalu terisi
- **Area**: Rollback / Recovery (P3)
- **Lokasi Kode**: `core/session_journal.py::reconcile_startup_recovery` sekitar baris 725: `if rtss_meta.get("limit_active") or ... or rtss_meta.get("intent")`; dan baris 750: `... or stale_pcfg_backup or pcfg_meta.get("intent") == "cstate_inhibit"`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Field `intent` RTSS tidak pernah kosong (`"stopped"`, `"released"`, `"launch"`). Jadi setiap startup `needed_recovery=True`, `stop_rtss()` dipanggil, dan `CRASH_RECONCILE` dicatat. Tujuan R20-P3-02 (membedakan crash dari keluar normal) belum tercapai di sisi recovery. Selain itu `backup_powercfg_v1` di settings Bos masih ada, jadi `restore_cstate_sleep_inhibitor` menjalankan beberapa `powercfg` setiap kali app dibuka.
- **Akar Masalah**: Pengecekan intent tidak membedakan intent "sedang berjalan" (`launch`, `running`, `patch:*`, `cstate_inhibit`) dari intent "selesai" (`stopped`, `released`).
- **Rekomendasi Solusi Teknis**:
  1. `_IN_FLIGHT_RTSS = {"launch", "running"}` plus prefix `patch:`; recovery RTSS hanya kalau `limit_active`, ada `launched_pid` yang masih hidup dengan `create_time` cocok, atau intent termasuk in-flight.
  2. powercfg: recovery hanya kalau `active` True atau intent `cstate_inhibit`; `backup_powercfg_v1` dibersihkan (`set_setting(..., None)`) setelah restore sukses (sudah ada) dan tidak dipakai sebagai pemicu sendirian.
  3. Regression test: journal dengan `rtss.intent="stopped"`, `limit_active=False` -> `needed_recovery` False dan tidak ada event `CRASH_RECONCILE`.

### [R21-05] `core/paths.py` dan `flight_recorder` memakai heuristik test yang dulu dilarang R8-05
- **Area**: Paths / logging
- **Lokasi Kode**: `core/paths.py::is_test_environment` dan `core/flight_recorder.py::is_test_environment`: True kalau `"unittest" in sys.modules` atau `"pytest" in sys.modules`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Saat ini tidak ada modul produksi yang mengimpor `unittest` (sudah dicek `.py` dan `.pyc`), jadi belum aktif. Tapi kalau suatu library di exe mengimpornya, semua log dan arsip pindah diam-diam ke `%TEMP%\sokara_test_appdata_<pid>` di produksi, persis risiko yang dilarang `core/_env.py` (R8-05).
- **Rekomendasi Solusi Teknis**: hapus dua heuristik itu dan pakai `core._env.is_test_environment()` (SOKARA_TEST=1 dan bukan frozen). Test: `sys.modules["unittest"]` ada tanpa `SOKARA_TEST` -> `app_data_dir()` tetap `%APPDATA%\FPSBooster`.

---

## 2. Koreksi `STATUS_TEMUAN.md`

- `R20-P2-01` -> `OPEN` (R21-01).
- `R20-P1-01` -> `OPEN` (R21-02).
- `R20-P3-02` -> tetap `FIXED-UNIT` dengan catatan R21-04.
- `R10-04` (FRTC untuk game anti-cheat) -> tetap `FIXED-UNIT`, PRIORITAS UJI MESIN #1. Belum dijalankan Bos (app belum dibuka sejak 19:03).
- Tambah `R21-01` s/d `R21-05` dengan status `OPEN`.

## 3. Uji mesin fitur utama (Bos)

0. **Bersihkan state dulu (setelah R21-03 diakui Antigravity)**:
   - Buka Sokara sekali, tunggu 10 detik, tutup lewat tray (Exit).
   - Di `%APPDATA%\FPSBooster\session_journal.json`: `dirty` harus `false`. Kalau masih `true`, kirim file itu ke Claude.
1. **Quick Apply (R21-02)**: Frame Pacer, set 117, Apply. Tunggu 5 detik. Tombol harus bisa diklik lagi dan status menunjukkan 117.
2. **Game start/exit (R21-01)**: jalankan game non-AC, cek FPS sekitar 117. Tutup game, tunggu 15 detik. Buka Task Manager: `RTSS.exe` milik Sokara TIDAK boleh tetap jalan, dan browser/Discord tidak boleh ter-cap.
3. **Game anti-cheat (R10-04)**: set 100, jalankan Valorant/Apex. Catat FPS saat itu, lalu setelah game dibuka ulang. Kirim hasilnya.

## 4. Checklist untuk Antigravity (urut kerjakan)

- [ ] R21-03 Laporkan perintah yang dijalankan 21:30-22:00, pasang gerbang mutasi produksi, aturan di AGENTS.md
- [ ] R21-01 Tiga konteks `auto_start` / `auto_release` / `auto_skip`, default tanpa konteks = `auto_skip`
- [ ] R21-02 Jembatan sinyal Qt untuk callback dispatcher dan `_bg_fix`
- [ ] R21-04 Recovery hanya untuk intent in-flight
- [ ] R21-05 Satukan deteksi test ke `core/_env.py`
- [ ] Update `STATUS_TEMUAN.md` sesuai bagian 2
- [ ] Mutation check R21-01 dan R21-02 (output merah-lalu-hijau)
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` setelah semua selesai
- [ ] Laporan: `docs/audit/R21/R21_antigravity_report_verifikasi-r20.md`, tanpa emoji
