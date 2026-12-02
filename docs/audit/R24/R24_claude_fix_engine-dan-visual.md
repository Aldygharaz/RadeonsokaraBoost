# R24 - Bug Engine dari Data Pemakaian Asli + Cek Perubahan Visual Saat Event

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R24/R24_claude_fix_engine-dan-visual.md`
Basis: kode saat ini (tidak ada perubahan sejak R23), plus data ASLI pemakaian Bos:
- `%APPDATA%\FPSBooster\logs\crash.log` (7 kejadian, 2026-10-10)
- `logs\blackbox_crash_*.json` (7 file)
- `logs\fault.log` (sampai 2026-10-11 12:43)
- `settings.json` dan `session_journal.json` (2026-10-11 12:43)

Batasan dari Bos: JANGAN menambah fitur baru. Round ini hanya memperbaiki bug dan memastikan tanda visual (warna, label, ikon) berubah dengan benar saat event: ganti profil, pacing mulai, stop.
Metode: baca `.py` + disassembly `.pyc` (python3.11 `dis`), dicocokkan dengan traceback asli. Test suite TIDAK dijalankan oleh Claude.

---

## 0. Yang sudah terbukti bekerja di mesin Bos (kandidat VERIFIED-MACHINE pertama)

| Item | Bukti |
|---|---|
| Keluar normal = journal bersih (R20-P3-02, R22-01) | `session_journal.json`: `dirty: false`, `clean_exit_at: 2026-10-11T12:43:30`, `powercfg.active: false`, `rtss.intent: stopped` |
| Tidak ada native crash | `fault.log`: nol `access violation` sejak 2026-10-08 |
| Rollback / Normal mereset preferensi pacer (R22-02) | `settings.json`: `pacer_user_enabled=false`, `selected_preset="normal"`, `gpu_clock_locked=false` |
| Sesi 2026-10-11 11:19 sampai 12:43 | Tidak ada entri baru di `crash.log` |

Salin `session_journal.json` itu ke `docs/pengukuran/` dengan header sesuai README, lalu tandai item di atas `VERIFIED-MACHINE`.

---

## 1. Bug Engine (Prioritas 1)

### [R24-01] RTSS tidak pernah bisa dinyalakan: `UnboundLocalError` di `ensure_rtss_running`
- **Area**: Frame Pacer / RTSS (P2) - fitur utama
- **Lokasi Kode**: `core/rtss_pacer_engine.py::ensure_rtss_running` baris 514-539:
  ```python
  try:
      from core.mutation_gate import production_mutation_allowed
      if not production_mutation_allowed(): ... return False
  except Exception as e_guard:
      try:
          from core._env import is_test_environment   # <- import LOKAL
          ...
  if is_test_environment():                           # <- baris 537
  ```
- **Tingkat Risiko**: [CRITICAL]
- **Bukti mesin**: `crash.log` 2026-10-10 19:48:11, 19:49:11, 19:50:12, 19:51:12, 19:52:13 -> `UnboundLocalError: cannot access local variable 'is_test_environment'` di baris 537. Jalurnya: `_poll_active_target_v2` -> `apply_hot_pacing` -> `pacer_backend.apply` -> `set_rtss_pacing` -> `ensure_rtss_running`.
- **Dampak Potensial**:
  - Karena ada `from ... import is_test_environment` di dalam fungsi, Python menganggap nama itu variabel lokal untuk SELURUH fungsi. Di jalur normal (gerbang lolos, blok `except` tidak jalan), variabel lokal itu belum pernah diisi, jadi baris 537 selalu melempar error. Import global di baris 31 tertutupi.
  - Setiap kali RTSS belum jalan dan pacer ingin memakainya, `apply` gagal dengan exception, bukan `applied=False`. Fallback ke AMD FRTC di `pacer_backend.apply` (yang hanya bereaksi pada `applied=False`) juga tidak terjadi. FPS tidak di-cap sama sekali.
  - Saat halaman Frame Pacer terbuka, `_poll_active_target_v2` mencoba lagi tiap sekitar 60 detik, jadi tiap menit ada crash dump baru (5 file blackbox dalam 5 menit di mesin Bos).
- **Akar Masalah**: Import lokal yang menutupi import global (diperkenalkan di R22-04).
- **Rekomendasi Solusi Teknis**:
  1. Hapus `from core._env import is_test_environment` di dalam blok `except` (baris 526). Nama global dari baris 31 sudah cukup. Atau beri alias lokal: `from core._env import is_test_environment as _is_test_env_local`.
  2. Claude sudah men-scan seluruh `core/*.py`, `ui/*.py`, dan `main.py` (AST, termasuk blok `except`) untuk pola "nama global di-import ulang secara lokal lalu dipakai di luar bloknya". Hasilnya HANYA satu kejadian, yaitu baris 526/537 ini. File lain yang disentuh R22-04 bersih.
  3. Pengaman di `pacer_backend.apply`: bungkus `rtss_pacer_engine.set_rtss_pacing(...)` dengan `try/except Exception`, isi `r = {"applied": False, "message": str(e)}` supaya fallback ke FRTC tetap jalan.
  4. Regression test (tanpa mock `ensure_rtss_running`):
     - Positif: gerbang lolos, `resolve_active_rtss` mengembalikan `running=False`, `is_test_environment` di-patch False -> `ensure_rtss_running()` tidak melempar exception (boleh return False karena `Popen` di-mock).
     - Negatif: `set_rtss_pacing` melempar exception -> `pacer_backend.apply` mengembalikan `engine == "amd"` dan `fallback_to_amd` True.
     - Test statis: scan AST `core/*.py`, gagal kalau ada nama yang di-import lokal di satu cabang lalu dipakai di luar cabang itu dalam fungsi yang sama.

### [R24-02] Tombol ON/OFF Frame Pacer (dan 6 tombol lain) error setiap diklik
- **Area**: Frame Pacer UI / Dashboard / Tray (P1, P2)
- **Lokasi Kode**: `ui/__init__.py`, wrapper `pacer_caller` yang memanggil `_orig(self, *args, **kwargs)`, padahal fungsi aslinya hanya menerima `self`:

  | Wrapper (ui/__init__.py) | Fungsi asli (argcount) | Sinyal Qt | Akibat |
  |---|---|---|---|
  | `_hardened_toggle_master_pacer` (1975) | `FramePacerWidget._toggle_master_pacer(self)` | `clicked(bool)` | TERBUKTI di `crash.log` 2026-10-10 10:18:46 dan 19:48:13: `TypeError: ... takes 1 positional argument but 2 were given` |
  | `_hardened_mini_on_apply_clicked` (1849) | `FramePacerMiniWidget._on_apply_clicked(self)` | `clicked(bool)` | Tombol Apply mini widget error (tombol Enter masih jalan karena `returnPressed` tanpa argumen) |
  | `_hardened_mini_picker` (1858), `_hardened_direct_picker` (1871) | `_show_target_picker_menu(self)` | `clicked(bool)` | Menu pilih target mini widget tidak muncul |
  | `_hardened_on_lock_selected_target` (1993) | `_on_lock_selected_target(self)` | `clicked(bool)` | Tombol Lock target error |
  | `_hardened_on_apply_advisory_clicked` (2002) | `_on_apply_advisory_clicked(self)` | `clicked(bool)` | Tombol Apply saran error |
  | `_hardened_on_apply_fps_cap` (1816) | `MainWindow._on_apply_fps_cap(self)` | `clicked(bool)` | Tombol FPS cap di dashboard error |
  | `_hardened_on_tray_sync_mumu` (1825) | `MainWindow._on_tray_sync_mumu(self)` | `triggered(bool)` | Menu tray sinkron MuMu error |
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**: Kontrol utama Start/Stop Frame Pacer tidak melakukan apa pun saat diklik, dan tidak ada perubahan visual sama sekali. Dari sisi user, ini terlihat persis seperti "tanda tidak berubah saat stop/run". Satu-satunya tanda adalah crash dump di folder logs.
- **Akar Masalah**: Wrapper generik `*args` meneruskan argumen `checked` yang dikirim PyQt. Fungsi asli dulu aman karena PyQt otomatis membuang argumen yang tidak diterima slot, tapi wrapper `*args` menerima semuanya.
- **Rekomendasi Solusi Teknis**:
  1. Helper di `ui/__init__.py`:
     ```python
     import inspect
     def _call_compat(orig, self, *args, **kwargs):
         co = getattr(orig, "__code__", None)
         if co is not None and not (co.co_flags & 0x04):  # tidak punya *args
             max_pos = co.co_argcount - 1                 # tanpa self
             args = args[:max_pos]
         return orig(self, *args, **kwargs)
     ```
     Ganti semua `return _orig_xxx(self, *args, **kwargs)` di wrapper `pacer_caller` dengan `return _call_compat(_orig_xxx, self, *args, **kwargs)`. Terapkan juga ke decorator `pacer_kind` dari R23 kalau sudah dipakai.
  2. Regression test (PyQt offscreen): buat `FramePacerWidget`, panggil `btn_master_toggle.click()` -> tidak ada exception dan status pacer berubah. Lakukan hal yang sama untuk `FramePacerMiniWidget` Apply dan tray MuMu `QAction.trigger()`.
  3. Test generik: untuk setiap wrapper yang punya `__pacer_kind__`, panggil `wrapper(fake_self, True)` dengan `orig` di-mock memakai signature asli (`inspect.signature`) -> tidak ada `TypeError`.

### [R24-03] Halaman Frame Pacer menerapkan ulang pacing tiap sekitar 60 detik
- **Area**: Frame Pacer (P2)
- **Lokasi Kode**: `ui/frame_pacer_widget.pyc::_on_telemetry_tick` (baris 2965) -> `_poll_active_target_v2` (baris 2090) -> `apply_hot_pacing`, dibungkus `auto_start` di `ui/__init__.py` (1888).
- **Tingkat Risiko**: [MEDIUM]
- **Bukti mesin**: crash 19:49:11, 19:50:12, 19:51:12, 19:52:13, dengan interval tepat sekitar 60 detik dan jalur yang sama.
- **Dampak Potensial**: Setelah R24-01 diperbaiki, panggilan per menit ini tidak lagi crash, tapi tiap menit akan menulis ulang profil RTSS, memanggil `UpdateProfiles()`, dan memicu transisi precision pacer. Kalau halaman Frame Pacer dibiarkan terbuka saat main game, ini berpotensi menimbulkan hitch kecil tiap menit.
- **Rekomendasi Solusi Teknis**: Di `_hardened_poll_active_target_v2`, lewati panggilan kalau `pacer_backend.current_decision()` sudah sama (engine, `game_exe`, `target_fps` sama dengan target user). Cukup sinkronkan tampilan. Test: dua kali poll dengan state sama -> `pacer_backend.apply` dipanggil maksimal sekali.

---

## 2. Perubahan Visual Saat Event (Prioritas 2)

### [R24-04] Saat game mulai, angka FPS di layar = "rekomendasi", bukan cap yang benar-benar aktif
- **Area**: Dashboard / Frame Pacer UI
- **Lokasi Kode**: `ui/main_window.pyc::_on_game_detected` baris 3503-3514: `rec = get_target_recommended_pacing(proc_name)` lalu `frame_pacer_page.sync_target_fps(rec["target_fps"])`, `frame_pacer_mini_widget.sync_target_fps(...)`, `_sync_dashboard_combo_fps(...)`. Sejak R21, panggilan `apply_hot_pacing` di sini di-skip (sentinel yang menerapkan angka user), tapi sinkron tampilan tetap memakai angka rekomendasi.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: User set 117, lalu buka game non-esports (rekomendasi 0). Sentinel mengunci 117, tapi combo dashboard, halaman Frame Pacer, dan mini widget menampilkan 0 / "Uncapped". Untuk game esports, layar menampilkan VRR cap (misal 117) walaupun user memilih angka lain. Tanda di layar tidak cocok dengan kenyataan.
- **Rekomendasi Solusi Teknis**: Di `_hardened_on_game_detected` (ui/__init__.py), SETELAH `_orig_on_game_detected` selesai:
  ```python
  dec = pacer_backend.current_decision() or {}
  eff = int(dec.get("target_fps") or 0)
  if eff <= 0 and settings_store.get_setting("pacer_user_enabled", False):
      eff = int(settings_store.get_setting("pacer_user_target_fps", 0) or 0)
  for w in (getattr(self, "frame_pacer_page", None), getattr(self, "frame_pacer_mini_widget", None)):
      if w and hasattr(w, "sync_target_fps"): w.sync_target_fps(eff)
  if hasattr(self, "_sync_dashboard_combo_fps"): self._sync_dashboard_combo_fps(eff)
  if getattr(self, "frame_pacer_page", None) and hasattr(self.frame_pacer_page, "_load_status"):
      self.frame_pacer_page._load_status()
  ```
  Karena sentinel menerapkan pacing di thread-nya SEBELUM sinyal `game_focused` sampai ke GUI, `current_decision()` sudah berisi angka final. Test: user 117 aktif, game non-esports -> ketiga widget menerima `sync_target_fps(117)`.

### [R24-05] Setelah ganti preset, tombol GPU Clock menampilkan "[2200MHz LOCKED]" merah padahal tidak terkunci
- **Area**: Dashboard
- **Lokasi Kode**: `ui/main_window.pyc::_on_master_profile_finished` baris 4389-4397: untuk preset `aaa`, `esports`, `streamer`, `160fps`, label diset statis `' GPU Clock [2200MHz LOCKED]'` (warna DANGER) dan `' Timer 0.500ms [0.500ms LOCKED]'`. Fungsi preset di `optimizer.pyc` tidak memanggil `apply_gpu_clock_floor_lock`, dan sejak R18 kunci GPU hanya manual. Di mesin Bos: `gpu_clock_locked=false`, `gpu_floor_locked=false`.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Tanda status bohong. User mengira clock GPU dikunci 2200 MHz, padahal tidak.
- **Rekomendasi Solusi Teknis**: Bungkus `MainWindow._on_master_profile_finished` di `ui/__init__.py`. Setelah fungsi asli jalan, tulis ulang dua tombol dari STATE ASLI:
  - GPU: `session_journal.read_journal().get("gpu_floor_locked")` atau `settings_store.get_setting("gpu_clock_locked")`. Kalau False, pakai teks dan warna netral yang sudah ada di cabang `normal` (`' GPU Clock [DYNAMIC POWERPLAY]'`, gaya putih).
  - Timer: `settings_store.get_setting("timer_resolution_locked")` / status `timer_irq_lock`. Kalau tidak terkunci, pakai teks `[15.6ms DEFAULT]`.

  Pakai string dan style yang sudah ada di `.pyc` (tanpa desain baru). Test: preset `esports` dengan `gpu_floor_locked=False` -> teks tombol mengandung `DYNAMIC`.

### [R24-06] Ikon dan tanda status di Diagnosis Wizard kosong (sumber 159 warning QPainter)
- **Area**: Smart Diagnosis (P4)
- **Bukti mesin**: `fault.log` 2026-10-11 11:19:55 `[QPAINTER_0X0_TRACE]` -> `ui\diagnosis_wizard.py line 472, in _build_ui` -> `lucide_icons.py line 84, get_lucide_pixmap`.
- **Lokasi Kode**: `ui/lucide_icons.py`: `get_lucide_icon(name, color, size)` / `get_lucide_pixmap(name, color, size)`. `ui/diagnosis_wizard.py` memanggil dengan urutan TERBALIK `(name, size, color)` di 7 tempat:
  - baris 54 `get_lucide_pixmap("activity", 18, theme.SEMANTIC_NEUTRAL)`
  - baris 79 `get_lucide_icon("zap", 14, theme.ACCENT)`
  - baris 89 `get_lucide_pixmap("check-circle", 18, theme.SEMANTIC_SAFE)`
  - baris 100 `get_lucide_pixmap("alert-triangle", 18, theme.SEMANTIC_WARN)`
  - baris 472 `get_lucide_icon("refresh", 14, "#64748B")`
  - baris 479 `get_lucide_icon("rotate-ccw", 14, theme.DANGER)`
  - baris 487 `get_lucide_icon("sparkles", 14, "#FFFFFF")`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: `QPixmap(size, size)` menerima string warna sebagai ukuran, sehingga dianggap overload `QPixmap(fileName, format)` dan menghasilkan pixmap null. Akibatnya ikon tombol Re-Scan, Rollback, Fix All, dan Fix tidak tampil, dan ikon status per baris (lingkaran netral, centang hijau, segitiga peringatan) juga kosong. Persis tanda visual yang seharusnya berubah saat hasil scan/fix keluar.
- **Rekomendasi Solusi Teknis**:
  1. Ganti ke argumen bernama di 7 tempat, misal `get_lucide_icon("refresh", color="#64748B", size=14)` dan `get_lucide_pixmap("check-circle", color=theme.SEMANTIC_SAFE, size=18)`.
  2. Pengaman di `lucide_icons.py`: kalau `size` bukan `int` atau `color` bukan `str`, tukar otomatis dan catat sekali ke log (mencegah regresi).
  3. Test: `get_lucide_pixmap("check-circle", color="#059669", size=18).isNull()` -> False; panggilan terbalik lewat pengaman juga tidak null.

### [R24-07] Teks toast dan tray tidak akurat atau melanggar aturan emoji
- **Area**: UI
- **Lokasi Kode** (`ui/main_window.pyc`):
  - `_on_game_detected` baris 3525: toast `"<profil> Detected: CCX0 & NVMe I/O High Priority"` untuk semua game, termasuk profil `ALL_THREADS` dan game anti-cheat yang affinity-nya tidak disentuh.
  - `_on_boost_finished` baris 5463: toast `"Super Boost Complete - 100% Esports Ready"` untuk SEMUA boost profil (termasuk AAA/MuMu).
  - `_on_game_exited` baris 3649: `tray_status_action.setText("<emoji petir U+26A1> MODE: NORMAL")` mengandung emoji, melanggar aturan Zero Unicode Emoji.
- **Tingkat Risiko**: [LOW]
- **Rekomendasi Solusi Teknis** (tanpa fitur baru, hanya ganti teks lewat wrapper yang sudah ada):
  - Setelah `_orig_on_game_detected`: kalau ada toast, tampilkan ulang dengan `f"{prof_name} terdeteksi"` + ringkasan `affinity_arbiter.get_arbiter_summary()`.
  - Bungkus `_on_boost_finished`: toast `f"Boost {prof_name} selesai"`.
  - Setelah `_orig_on_game_exited`: `tray_status_action.setText("MODE: NORMAL")`.
  - Test `test_no_emoji_ui.py` diperluas ke string di `.pyc` yang bisa ditimpa runtime.

### [R24-08] Setelah game keluar, Frame Pacer menampilkan 0 tanpa info bahwa 117 akan aktif lagi
- **Area**: Frame Pacer UI
- **Lokasi Kode**: `ui/main_window.pyc::_on_game_exited` baris 3607-3614: `sync_target_fps(0)`, `reset_target_standby()`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Runtime memang dilepas (benar), tapi user bisa mengira pilihannya hilang, lalu kaget saat game berikutnya otomatis di-cap 117.
- **Rekomendasi Solusi Teknis** (tanpa widget baru): setelah `_orig_on_game_exited`, kalau `pacer_user_enabled` True, set teks label status yang sudah ada (`lbl_status_desc` di FramePacerWidget) menjadi `f"Standby: {pacer_user_target_fps} FPS aktif saat game berikutnya mulai"`, dengan warna `theme.TEXT_SECONDARY`.

---

## 3. Ringkasan Prioritas

| ID | Risiko | Inti |
|---|---|---|
| R24-01 | CRITICAL | RTSS tidak bisa dinyalakan (UnboundLocalError), terbukti di crash.log |
| R24-02 | HIGH | 7 tombol error karena argumen `checked`, termasuk ON/OFF Frame Pacer (terbukti) |
| R24-03 | MEDIUM | Re-apply tiap 60 detik saat halaman Frame Pacer terbuka |
| R24-04 | MEDIUM | Angka FPS di layar saat game mulai tidak sama dengan cap aktif |
| R24-05 | MEDIUM | Label "GPU 2200MHz LOCKED" palsu setelah ganti preset |
| R24-06 | MEDIUM | Ikon dan tanda status Wizard kosong (argumen tertukar), sumber warning QPainter |
| R24-07 | LOW | Teks toast/tray tidak akurat, ada emoji |
| R24-08 | LOW | Info standby setelah game keluar |

## 4. Uji mesin setelah fix (Bos, sekitar 10 menit)

1. Buka halaman Frame Pacer, klik tombol ON/OFF dua kali. Warna/status harus berubah tiap klik, dan tidak ada file baru di `%APPDATA%\FPSBooster\logs\blackbox_crash_*`.
2. Set 117, jalankan game non-AC. FPS terkunci 117, dan angka di dashboard, halaman Frame Pacer, serta mini widget semuanya menunjukkan 117.
3. Tutup game. Status menunjukkan standby 117, dan `RTSS.exe` milik Sokara tidak ada di Task Manager.
4. Ganti preset ke Esports. Tombol GPU Clock TIDAK boleh bertuliskan "LOCKED" kecuali Bos mengunci manual.
5. Buka Diagnosis Wizard. Ikon Re-Scan/Rollback/Fix All tampil, dan setelah scan tiap baris punya ikon centang hijau atau segitiga kuning.
6. Kirim lagi `crash.log`, `fault.log`, `settings.json`, `session_journal.json`.

## 5. Checklist untuk Antigravity

- [ ] R24-01 Hapus import lokal, scan pola serupa, pengaman exception di `pacer_backend.apply`
- [ ] R24-02 `_call_compat` untuk semua wrapper, test klik tombol nyata (offscreen)
- [ ] R24-03 Poll tidak re-apply kalau keputusan sama
- [ ] R24-04 Sinkron tampilan dari `current_decision()` setelah game terdeteksi
- [ ] R24-05 Label GPU/Timer dari state asli setelah preset
- [ ] R24-06 Argumen bernama di 7 pemanggilan ikon Wizard + pengaman tukar argumen
- [ ] R24-07, R24-08 Ganti teks lewat wrapper yang sudah ada (tanpa widget baru)
- [ ] Tandai item bagian 0 sebagai `VERIFIED-MACHINE` dengan bukti di `docs/pengukuran/`
- [ ] TIDAK menambah fitur baru; DILARANG menjalankan kode core/ui di luar runner test resmi
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` sekali
- [ ] Laporan: `docs/audit/R24/R24_antigravity_report_engine-dan-visual.md`, tanpa emoji
