# R22 - Verifikasi R21 + Celah dari Default `auto_skip`

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R22/R22_claude_fix_verifikasi-r21.md`
Basis: kode setelah `docs/audit/R21/R21_antigravity_report_verifikasi-r20.md` (2026-10-09 23:40). Data mesin: `%APPDATA%\FPSBooster\` tidak berubah sejak 21:56 dan `fault.log` sejak 19:03. Artinya tidak ada lagi eksekusi liar setelah R21-03, tapi app juga belum dibuka Bos, jadi belum ada uji mesin.
Metode: baca `.py` + disassembly `.pyc` (python3.11 `dis`), termasuk enumerasi SEMUA pemanggil `apply_hot_pacing`/`disable_frame_pacing` di 44 file `.pyc`. Test suite TIDAK dijalankan oleh Claude; angka 627 PASS adalah klaim Antigravity.

Aturan mutlak tetap berlaku: tanpa bcdedit, Zero Deletion, Zero Unicode Emoji, registry backup-verify-restore exact, core 14/15 Audio Sanctuary, affinity hanya lewat `core/affinity_arbiter.py`, subprocess hanya lewat `core/safe_exec.py`, setiap fix wajib regression test positif + negatif.

---

## 0. Hasil Verifikasi R21

| Item | Status Claude | Catatan |
|---|---|---|
| R21-01 Tiga konteks auto | [PASS] | `auto_start` / `auto_release` / `auto_skip` benar di core/__init__.py 639-690; pemetaan game start (sentinel), GUI detect (skip), exit/AFK/restore (release) sesuai |
| R21-02 Jembatan sinyal Qt | [PASS] | `_PacerCallbackBridge` + `QueuedConnection` (core/pacer_dispatch.py 32-70); dipakai juga di `_bg_fix` (ui/__init__.py 1421-1428) |
| R21-03 Gerbang mutasi | [PASS sebagian] | Gerbang ada di RTSS, C-state, registry, FRTC. Sisa: fail-open saat import gagal, dan memblokir Doctor CLI resmi (R22-03, R22-04) |
| R21-04 Recovery in-flight | [PASS] | session_journal.py 726-744 |
| R21-05 Deteksi test tunggal | [PASS] | paths.py dan flight_recorder.py memakai `core._env` |

Catatan jujur dari Claude: di R21 poin 3 aku merekomendasikan default `auto_skip` untuk pemanggil tanpa konteks, tapi daftar pemanggil yang aku berikan tidak lengkap. Antigravity menerapkannya persis, jadi pemanggil yang tidak ada di daftar sekarang diam-diam tidak melakukan apa-apa. Itu temuan R22-01 di bawah.

---

## 1. Temuan

### [R22-01] Pemanggil yang tidak dibungkus sekarang diam-diam di-skip (lepas cap saat app keluar, mini widget, tray MuMu)
- **Area**: Frame Pacer (P2) / Rollback (P3)
- **Lokasi Kode**:
  - `core/__init__.py::_current_pacer_caller` (541-554): tanpa konteks -> `"auto_skip"`.
  - `core/__init__.py::_hardened_apply_hot_pacing` (sekitar 647-654): `auto_skip` -> return tanpa melakukan apa pun.
  - Pemanggil `apply_hot_pacing` yang TIDAK dibungkus (hasil enumerasi disassembly):

    | Pemanggil | Maksud | Akibat sekarang |
    |---|---|---|
    | `ui/main_window.pyc::MainWindow._execute_full_system_teardown` (baris 5736, `apply_hot_pacing(0)`) | Lepas pacing saat app keluar | Di-skip. C-state inhibitor (`PROCTHROTTLEMIN=100`, boost aggressive) TIDAK dipulihkan saat app ditutup. `pacer_backend.shutdown()` di `fast_teardown` hanya melepas RTSS/FRTC, tidak memulihkan powercfg |
    | `ui/frame_pacer_mini_widget.pyc::_show_target_picker_menu` | User memilih target dari mini widget | Tidak ada efek |
    | `ui/main_window.pyc::MainWindow._on_tray_sync_mumu` | User klik sinkron MuMu dari tray | Tidak ada efek |
    | `core/poka_yoke_guardian.pyc::PokaYokeGuardian.execute_auto_fix` | Auto-fix | Tidak ada efek, tapi bisa melaporkan sukses |
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Setiap kali app ditutup setelah pacer pernah aktif, power plan Windows tetap dalam mode "CPU minimum 100%" sampai app dibuka lagi (recovery startup). Akibatnya `session_journal.json` tetap `dirty: true` setelah keluar normal. Langkah uji mesin "dirty harus false" dari R21 akan GAGAL.
  - Dua kontrol user (picker mini widget, tray MuMu) mati tanpa pesan.
  - Setiap pemanggil baru di masa depan yang lupa dibungkus akan mengalami hal yang sama.
- **Akar Masalah**: Default `auto_skip` aman untuk preferensi user, tapi hanya benar kalau SEMUA pemanggil sudah diklasifikasikan. Tidak ada mekanisme yang memastikan itu.
- **Rekomendasi Solusi Teknis**:
  1. Bungkus pemanggil yang tersisa di `ui/__init__.py` / `core/__init__.py`:
     - `MainWindow._execute_full_system_teardown` -> `pacer_caller("auto_release")`
     - `FramePacerMiniWidget._show_target_picker_menu` -> `pacer_caller("user")` (pola sama dengan `_on_apply_clicked`)
     - `MainWindow._on_tray_sync_mumu` -> `pacer_caller("user")`
     - `PokaYokeGuardian.execute_auto_fix` -> `pacer_caller("auto_start")`, dan pastikan hasil `skipped` tidak dilaporkan sebagai perbaikan sukses
  2. Pengaman tambahan di `fast_teardown` (main.py): panggil `cstate_inhibitor.restore_cstate_sleep_inhibitor()` dan stop precision pacer engine, terlepas dari jalur teardown UI.
  3. Test cakupan statis `tests/test_pacer_caller_coverage.py`: scan semua `.pyc` di `core/` dan `ui/` dengan `marshal` + `dis`, kumpulkan setiap fungsi yang memanggil `apply_hot_pacing`/`disable_frame_pacing`/`apply_pacing_preset`, lalu cocokkan dengan daftar yang terdaftar punya wrapper `pacer_caller(...)`. Test MERAH kalau ada pemanggil baru tanpa klasifikasi. Ini mencegah kejadian serupa terulang.
  4. Regression test:
     - Positif: `_execute_full_system_teardown` dengan pacer aktif -> `restore_cstate_sleep_inhibitor` terpanggil, `pacer_user_*` tidak berubah.
     - Positif: `_show_target_picker_menu` memilih 90 -> `pacer_backend.apply` dipanggil dengan 90 dan `pacer_user_target_fps == 90`.
     - Negatif: setelah `fast_teardown`, `session_journal` `powercfg.active == False` dan `dirty == False`.
     - Mutation check: hapus wrapper teardown -> test positif pertama HARUS merah.

### [R22-02] "Rollback All", "System Reset", dan mode Normal/Eco tidak mematikan preferensi pacer
- **Area**: Tweaks & Rollback (P3) - fitur utama
- **Lokasi Kode**:
  - `core/__init__.py::_hardened_rollback_all_optimizations` (2289-2320): me-reset `frame_pacer_enabled`/`frame_pacer_target_fps` (status runtime lama), lalu `frame_pacer.disable_frame_pacing()` TANPA konteks. Tidak menyentuh `pacer_user_enabled`/`pacer_user_target_fps`.
  - `core/__init__.py::_hardened_disable_frame_pacing` (sekitar 1228+): hanya kind `"user"` yang me-reset `pacer_user_*`.
  - `core/optimizer.pyc::apply_manual_system_reset`, `core/power_modes.pyc::apply_normal_mode` dan `apply_eco_saving_mode` memanggil `disable_frame_pacing()` tanpa konteks.
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**: Bos klik Rollback All atau System Reset karena ingin PC kembali normal. Runtime memang dilepas, tapi `pacer_user_enabled` tetap `true`. Begitu game berikutnya terdeteksi, sentinel (`auto_start`) memasang lagi cap FPS, RTSS, dan C-state inhibitor. Rollback terlihat berhasil padahal tidak permanen.
- **Akar Masalah**: Pemisahan preferensi user (R20) belum diteruskan ke fitur rollback/reset.
- **Rekomendasi Solusi Teknis**:
  1. Di `_hardened_rollback_all_optimizations`, tambahkan:
     ```python
     settings_store.set_setting("pacer_user_enabled", False)
     settings_store.set_setting("pacer_user_target_fps", 0)
     settings_store.set_setting("pacer_user_preset", "uncapped")
     ```
     dan panggil `disable_frame_pacing()` di dalam `pacer_caller("user")`.
  2. Bungkus `optimizer.apply_manual_system_reset`, `power_modes.apply_normal_mode`, `power_modes.apply_eco_saving_mode` dengan `pacer_caller("user")` lewat monkey-patch di `core/__init__.py` (semuanya aksi user).
  3. Regression test:
     - Positif: user 117 aktif -> `rollback_all_optimizations()` -> `pacer_user_enabled is False`; lalu simulasi sentinel `auto_start` -> `pacer_backend.apply` TIDAK dipanggil.
     - Positif: hal yang sama untuk `apply_manual_system_reset` dan `apply_eco_saving_mode`.
     - Negatif: `_on_game_exited` (`auto_release`) tetap tidak mengubah `pacer_user_*`.

### [R22-03] Doctor CLI resmi (`run_diagnostic_doctor.bat`) diblokir gerbang mutasi tapi tetap melapor sukses
- **Area**: Smart Diagnosis / Sokara Doctor (P4)
- **Lokasi Kode**:
  - `run_diagnostic_doctor.bat` -> `python sokara_doctor.py --all`, pilihan 1 (Auto-Repair) dan 3 (Self-Healing). Entry point ini tidak lewat `main.py`, jadi `sys._rb_mutex` tidak ada.
  - `core/sokara_doctor.py::repair_frtc_registry_drift` (1526-1567): memanggil `frtc_engine.set_amd_hardware_fps_cap` dan `frame_pacer.set_amd_hardware_pacing(..., force=True)` yang sekarang diblokir gerbang, tapi tetap return `{"success": True, "message": "AMD FRTC & Driver registry synchronized..."}`.
  - `repair_dual_limiter` (1570-1609) memanggil `pacer_backend.apply`, yang lewat `set_rtss_pacing` -> `ensure_rtss_running` (diblokir). Keduanya juga masih membaca key lama `frame_pacer_enabled`/`frame_pacer_target_fps`, bukan `pacer_user_*`.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Tool diagnosa resmi menampilkan "repair sukses" padahal tidak ada yang diubah, sehingga Bos atau Antigravity mengira masalah sudah beres.
- **Akar Masalah**: Gerbang mutasi hanya mengenal dua jenis proses (app via `main.py` dan test). Doctor CLI adalah proses resmi ketiga.
- **Rekomendasi Solusi Teknis**:
  1. Fungsi resmi `core.authorize_mutations(reason: str) -> bool`: hanya boleh dipanggil dari `core/sokara_doctor.py::main` untuk flag `--repair`/`--heal`. Syarat: proses elevated (`IsUserAnAdmin`), app utama TIDAK sedang berjalan (cek mutex `Sokara_RadeonBoost_GodTier_Mutex` dengan `OpenMutexW`; kalau ada, minta user menutup app dulu atau jalankan Doctor dari dalam app). Kalau syarat terpenuhi, set flag `sys._rb_mutation_authorized = reason` dan catat ke flight_recorder.
  2. `_production_mutation_allowed()` menerima flag tersebut.
  3. Setiap fungsi repair harus meneruskan hasil `blocked`/`skipped`/`success=False` dari lapisan bawah, bukan selalu `success: True`.
  4. Ganti pembacaan `frame_pacer_enabled`/`frame_pacer_target_fps` di Doctor dengan `pacer_user_enabled`/`pacer_user_target_fps`.
  5. Regression test: tanpa otorisasi -> `repair_frtc_registry_drift()` return `success False` + `blocked True`; dengan otorisasi (mock admin, mutex tidak ada) -> FRTC dipanggil.

### [R22-04] Gerbang mutasi fail-open saat import gagal
- **Area**: Keamanan sistem
- **Lokasi Kode**: `core/registry_backup.py::safe_registry_apply` (131-140) dan `core/cstate_inhibitor.py::apply_cstate_sleep_inhibitor` (153-162): `try: from core import _production_mutation_allowed ... except Exception: pass` lalu lanjut menulis. `_production_mutation_allowed` didefinisikan di dalam blok `try` besar di `core/__init__.py` (sekitar 506-525). Kalau baris lain di blok itu error lebih dulu, fungsi tidak pernah terdefinisi dan gerbang terbuka.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Perlindungan R21-03 bisa hilang diam-diam setelah refactor `core/__init__.py` berikutnya.
- **Rekomendasi Solusi Teknis**:
  1. Pindahkan gerbang ke modul kecil sendiri, `core/mutation_gate.py`, tanpa dependensi berat, dan import dari sana.
  2. Di pemakai: `except Exception: return blocked` (fail-closed), kecuali `core._env.is_test_environment()` True.
  3. Test: simulasi `ImportError` -> `safe_registry_apply` return False di luar test env.

---

## 2. Koreksi `STATUS_TEMUAN.md`

- `R21-03` -> tetap `FIXED-UNIT`, catatan R22-03/R22-04.
- `R20-P2-01` -> tetap `FIXED-UNIT`, catatan R22-01 (pemanggil tersisa).
- Tambah `R22-01` s/d `R22-04` dengan status `OPEN`.
- `VERIFIED-MACHINE` masih 0. Antrian uji mesin di bagian 3 belum dijalankan.

## 3. Uji mesin fitur utama (Bos)

0. **Persiapan**:
   - Buka Sokara sekali, tunggu 10 detik.
   - Cek halaman Frame Pacer. Saat ini statusnya ON 117, karena di-set oleh Antigravity (R21-03), bukan oleh Bos. Atur sesuai keinginan Bos, lalu Exit lewat tray.
   - Catatan: sebelum R22-01 diperbaiki, `session_journal.json` kemungkinan masih `dirty: true` setelah exit kalau pacer ON. Itu sudah diprediksi, bukan kesalahan Bos.
1. **Quick Apply**: Apply 117, tunggu 5 detik. Tombol harus aktif lagi dan status 117.
2. **Game start/exit**: game non-AC kena 117. Tutup game, tunggu 15 detik. `RTSS.exe` milik Sokara tidak ada di Task Manager.
3. **Rollback All (setelah R22-02)**: klik Rollback All, buka game yang sama. FPS TIDAK boleh di-cap.
4. **Game anti-cheat (R10-04)**: set 100, jalankan Valorant/Apex, catat FPS, lalu buka ulang game dan catat lagi.

## 4. Checklist untuk Antigravity

- [ ] R22-01 Bungkus 4 pemanggil tersisa, restore C-state di `fast_teardown`, test cakupan statis pemanggil `.pyc`
- [ ] R22-02 Rollback/Reset/Normal/Eco me-reset `pacer_user_*`
- [ ] R22-03 Otorisasi resmi Doctor CLI + hasil repair jujur + key `pacer_user_*`
- [ ] R22-04 `core/mutation_gate.py` fail-closed
- [ ] Update `STATUS_TEMUAN.md` sesuai bagian 2
- [ ] Mutation check R22-01 dan R22-02 (output merah-lalu-hijau)
- [ ] DILARANG menjalankan kode core/ui di luar runner test resmi (AGENTS.md bagian 6)
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` setelah semua selesai
- [ ] Laporan: `docs/audit/R22/R22_antigravity_report_verifikasi-r21.md`, tanpa emoji
