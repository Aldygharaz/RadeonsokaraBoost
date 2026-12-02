# R25 - Verifikasi R24 (Engine + Tanda Visual)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R25/R25_claude_fix_verifikasi-r24.md`
Basis: kode setelah `docs/audit/R24/R24_antigravity_report_engine-dan-visual.md` (build ulang 2026-10-11 13:25), plus data mesin `%APPDATA%\FPSBooster\`.
Metode: baca `.py` + disassembly `.pyc` (python3.11 `dis`). Test suite TIDAK dijalankan oleh Claude; angka 665 PASS adalah klaim Antigravity.
Batasan dari Bos: JANGAN tambah fitur baru. Round ini hanya bug dan kebenaran tanda visual (warna, teks, ikon) saat event: ganti profile, game mulai, game berhenti.

---

## 0. Data Mesin

| Cek | Hasil |
|---|---|
| `logs/crash.log` | Tidak ada entri baru sejak 2026-10-10 19:52 |
| `logs/blackbox_crash_*.json` | Tetap 7 file, semua 2026-10-10 |
| `logs/fault.log` | Terakhir 2026-10-11 12:43, tidak ada access violation |
| `session_journal.json` | `dirty:false`, `clean_exit_at` 12:43:30, RTSS `stopped`, powercfg `released` |

Catatan bukti `docs/pengukuran/session_journal_machine_verify_20261011.*`:
- Isinya benar, tapi itu sesi 12:43, yaitu SEBELUM build R24 (13:25). Jadi bukti ini memverifikasi teardown R20-R23, belum memverifikasi perubahan R24.
- Header menulis "Diambil oleh: Bos". Yang benar: "Disalin oleh Antigravity dari file milik Bos". Perbaiki header supaya provenance jujur.

---

## 1. Hasil Verifikasi R24

| Item | Status Claude | Catatan |
|---|---|---|
| R24-01 UnboundLocalError RTSS | [PASS] | Import lokal di `except` sudah hilang. `pacer_backend` punya fallback ke FRTC kalau RTSS melempar exception |
| R24-02 TypeError tombol (`checked`) | [PASS] | `_call_compat` memotong argumen berlebih. Ada sisa risiko kecil, lihat R25-06 |
| R24-03 Re-apply 60 detik | [FAIL] | Dedup hanya lolos di test (basename + fps sama). Di mesin tidak akan cocok, lihat R25-01 |
| R24-04 Sync FPS saat game terdeteksi | [PASS sebagian] | Membaca `current_decision()`. Kalau handler GUI jalan sebelum sentinel selesai apply, angka bisa belum final, lihat R25-05 |
| R24-05 Label GPU/Timer | [PASS] | Kunci `gpu_floor_locked` (journal) sama dengan yang dibaca `_on_manual_lock_gpu`, jadi label dan arah toggle konsisten. Sisa: flag timer, lihat R25-04 |
| R24-06 Ikon wizard | [PASS] | 7 pemanggilan sudah keyword, `lucide_icons.py` punya guard urutan argumen. Tapi ada nama ikon yang tidak ada di kamus, lihat R25-03 |
| R24-07 Toast/tray tanpa emoji | [FAIL sebagian] | Hanya `_on_game_exited` yang ditimpa. `_refresh_tray_menu` dan tombol pacer masih memakai emoji, lihat R25-02 |
| R24-08 Label standby | [PASS, catatan] | Teks R24-08 ditimpa lagi oleh `_on_telemetry_tick` dalam satu tick dengan teks asli "Status: Frame Pacer Standby (N FPS Target)". Hasil akhirnya tetap benar, jadi tidak perlu diubah |
| Test R24-03 | [FAIL] | Tidak ada kasus negatif (path penuh, fps ter-clamp, `protected_ac_game.exe`) |

---

## 2. Temuan

### [R25-01] Dedup R24-03 tidak pernah cocok di mesin nyata, re-apply tetap berjalan
- **Area**: Frame Pacer (P2)
- **Lokasi Kode**: `ui/__init__.py::_hardened_poll_active_target_v2` (sekitar baris 1953-1972); `core/pacer_backend.py::apply` (`_CURRENT_DECISION`, sekitar baris 277-282 dan 325-330); `core/realtime_game_sentinel.py` baris 714-719; `core/__init__.py` baris 750-759
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Tiga kondisi membuat `dec_exe == active_exe` atau `dec_fps == user_fps` gagal:
  1. Sentinel mengirim `game_exe=p.exe()` (PATH PENUH, misal `c:\games\x\game.exe`), sedangkan `_last_detected_exe` berisi basename dari `tgt["exe"]`. Poll pertama selalu re-apply.
  2. Game anti-cheat: `psutil.Process(pid).name()` kena `AccessDenied`, jadi `game_exe` menjadi `"protected_ac_game.exe"`. Nilai ini tidak pernah sama dengan nama exe asli, jadi re-apply jalan TERUS selama main Valorant/Apex. Ini justru game yang paling sensitif terhadap tulis ulang FRTC.
  3. `_CURRENT_DECISION["target_fps"]` adalah fps SETELAH clamp VRR. Kalau Bos set 144 di monitor 120 Hz, keputusan jadi sekitar 117. `117 != 144`, jadi re-apply terus.
  Test R24 hanya menguji kasus `"game.exe"` vs `"game.exe"` dengan 117 vs 117, jadi tetap hijau.
- **Akar Masalah**: Membandingkan identitas game lewat string exe yang formatnya berbeda di tiap pemanggil, dan membandingkan fps permintaan dengan fps efektif.
- **Rekomendasi Solusi Teknis**:
  1. `pacer_backend.apply`: simpan juga `"requested_fps": raw_fps` di `_CURRENT_DECISION` (semua cabang: RTSS, AMD, release).
  2. Dedup di poll:
     ```python
     import os
     def _exe_key(s):
         return os.path.basename(str(s or "")).lower()
     dec_req = int(dec.get("requested_fps") or dec.get("target_fps") or 0)
     dec_key = _exe_key(dec.get("game_exe"))
     act_key = _exe_key(getattr(self, "_last_detected_exe", ""))
     same_game = (not act_key) or dec_key == act_key or dec_key == "protected_ac_game.exe"
     if user_en and user_fps > 0 and dec_req == user_fps and int(dec.get("target_fps") or 0) > 0 and same_game:
         ...sync UI; return
     ```
  3. Test positif: (a) dec path penuh `C:\Games\Game.exe` vs `game.exe`; (b) dec `protected_ac_game.exe`; (c) user 144, `target_fps` 117, `requested_fps` 144. Semua harus SKIP re-apply.
  4. Test negatif: (a) user fps berubah 117 ke 90, harus re-apply; (b) game beda (`a.exe` vs `b.exe`), harus re-apply; (c) `target_fps` 0 (sudah dilepas), harus re-apply.

### [R25-02] Emoji masih muncul di tray dan tombol utama Frame Pacer
- **Area**: UI / tanda visual
- **Lokasi Kode**: `ui/main_window.pyc::_refresh_tray_menu` (`"<U+26A1> MODE: "`, `"<U+26A1> [GAME] "`); `ui/frame_pacer_widget.pyc::_build_ui`, `sync_target_fps`, `_load_status` (`" <U+26A1> AKTIFKAN PACER"`)
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: R24-07 hanya menimpa teks tray di `_on_game_exited`. Begitu menu tray di-refresh (ganti preset, game mulai), emoji kembali. Tombol ON/OFF pacer, tanda paling penting di halaman Frame Pacer, juga masih memakai emoji. Melanggar aturan Zero Emoji.
- **Akar Masalah**: Teks ada di `.pyc`, jadi perbaikan satu titik ditimpa fungsi lain.
- **Rekomendasi Solusi Teknis**:
  1. Helper kecil di `ui/__init__.py`:
     ```python
     _EMOJI_TOKENS = ("\u26a1 ", "\u26a1")
     def _strip_ui_emoji(text):
         t = str(text or "")
         for tok in _EMOJI_TOKENS:
             t = t.replace(tok, "")
         return t.strip() if t.startswith(" ") else t
     ```
  2. Bungkus `MainWindow._refresh_tray_menu`, `FramePacerWidget.sync_target_fps`, `FramePacerWidget._load_status`: panggil asli lewat `_call_compat`, lalu bersihkan teks `tray_status_action`, aksi tray game, dan tombol toggle pacer (`btn_toggle_pacer` atau nama atribut tombol "AKTIFKAN PACER" yang sebenarnya) dengan `_strip_ui_emoji`. Juga setelah `__init__` FramePacerWidget untuk teks awal dari `_build_ui`.
  3. Warna dan ikon tombol jangan diubah; hanya teksnya.
  4. Test positif: setelah `_refresh_tray_menu` dan `sync_target_fps(117)` / `sync_target_fps(0)`, tidak ada karakter U+26A1 di teks tray maupun tombol. Test negatif: teks tanpa emoji tidak berubah.
  5. Tambah scan statis: semua konstanta string di `ui/*.pyc` dan `ui/*.py` yang tampil di UI tidak boleh mengandung U+26A1. Allowlist eksplisit kalau perlu (misal bullet U+25CF tetap boleh).

### [R25-03] Sembilan nama ikon tidak ada di kamus, semua tampil sebagai ikon "activity"
- **Area**: UI / tanda visual
- **Lokasi Kode**: `ui/lucide_icons.py::LUCIDE_PATHS` dan `get_lucide_svg` (fallback ke `"activity"`). Pemakai:
  - `rotate-ccw`: tombol Rollback di `ui/diagnosis_wizard.py` baris 479, dan `main_window.pyc::_create_tweak_row`
  - `chevron-up` / `chevron-down`: `frame_pacer_widget.pyc::_build_ui`, `_set_stability_collapsed`
  - `maximize` / `minimize-2`: `frame_pacer_widget.pyc::_build_ui`, `_on_toggle_scope_clicked`
  - `wrench`, `lightbulb`: `frame_pacer_widget.pyc::_build_ui`
  - `layers`: `main_window.pyc::_build_sidebar`
  - `minus`: `frame_pacer_mini_widget.pyc::_build_ui`
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Tombol collapse dan tombol scope memakai ikon yang SAMA untuk dua keadaan (keduanya jatuh ke "activity"), jadi saat diklik tandanya tidak berubah. Ini persis masalah "tanda visual saat event" yang Bos maksud. Tombol Rollback juga tampil dengan ikon garis detak, bukan panah putar.
- **Akar Masalah**: Kamus ikon tidak lengkap dan fallback diam-diam.
- **Rekomendasi Solusi Teknis**:
  1. Tambah entri berikut ke `LUCIDE_PATHS` (path Lucide standar, lisensi ISC):
     ```python
     "chevron-up": '<path d="m18 15-6-6-6 6"/>',
     "chevron-down": '<path d="m6 9 6 6 6-6"/>',
     "rotate-ccw": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
     "minus": '<path d="M5 12h14"/>',
     "maximize": '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/><path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>',
     "minimize-2": '<polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/><line x1="14" x2="21" y1="10" y2="3"/><line x1="3" x2="10" y1="21" y2="14"/>',
     "layers": '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
     "wrench": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
     "lightbulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
     ```
  2. Fallback: tetap ke "activity", tapi catat sekali per nama lewat `flight_recorder` level `WARN` (`ICON_MISSING`), supaya kasus baru kelihatan di log.
  3. Test positif: scan semua nama ikon literal di `ui/*.py` dan `ui/*.pyc` (konstanta string tepat setelah `get_lucide_icon`/`get_lucide_pixmap`), semuanya harus ada di `LUCIDE_PATHS`. Test negatif: nama palsu `"tidak-ada"` tetap menghasilkan pixmap non-null (fallback) dan memicu satu event `ICON_MISSING`.

### [R25-04] Flag `timer_resolution_locked` tidak ikut direset saat Normal/Eco/Reset/Rollback
- **Area**: Tweaks/Rollback (P3) + label dashboard
- **Lokasi Kode**: wrapper R22-02 untuk `optimizer.apply_manual_system_reset`, `power_modes.apply_eco_saving_mode`, `power_modes.apply_normal_mode`, `_hardened_rollback_all_optimizations` di `core/__init__.py`; pembaca flag `main_window.pyc::_on_manual_lock_timer` dan wrapper R24-05.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Fungsi di atas memanggil `restore_timer_resolution`, tapi flag setting `timer_resolution_locked` tetap `True` (hanya dibersihkan saat startup recovery di `session_journal.py` baris 720). Akibatnya label Timer di dashboard bisa tetap "[0.500ms LOCKED]" padahal timer sudah 15.6ms, dan klik pertama tombol Timer malah menjalankan "restore" (tidak ada efek), baru klik kedua mengunci.
- **Akar Masalah**: Status timer disimpan di dua tempat (setting dan journal `timer_locked`) dan jalur restore massal hanya mengurus satu.
- **Rekomendasi Solusi Teknis**:
  1. Di wrapper yang sudah ada (jangan buat wrapper baru), setelah fungsi asli sukses: `settings_store.set_setting("timer_resolution_locked", False)`.
  2. Lalu panggil sinkron label yang sama dengan R24-05 (ekstrak jadi helper `_sync_lock_buttons(self)` di `ui/__init__.py`, dipakai di `_on_master_profile_finished` dan setelah Rollback/Reset dari UI).
  3. Test positif: flag `True`, jalankan `apply_manual_system_reset` (mock restore sukses), flag jadi `False`, label "[15.6ms DEFAULT]". Test negatif: kalau restore gagal (return False/exception), flag TIDAK diubah.

### [R25-05] Sync FPS dan toast saat game terdeteksi bisa mendahului sentinel
- **Area**: Dashboard (P1) / tanda visual saat game mulai
- **Lokasi Kode**: `ui/__init__.py` blok R24-04 (sekitar 1688-1703) dan R24-07 toast (sekitar 1706-1715)
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Sentinel menerapkan pacer dan pin affinity di thread-nya sendiri. Kalau `_on_game_detected` di GUI jalan lebih dulu:
  - `current_decision()` masih kosong, sehingga dipakai `pacer_user_target_fps` mentah (misal 144, padahal hasil clamp nanti 117);
  - `get_arbiter_summary()` mengembalikan `"DEFAULT"`, sehingga toast berbunyi "X terdeteksi: DEFAULT".
- **Akar Masalah**: Tidak ada sinkron ulang setelah pipeline sentinel selesai.
- **Rekomendasi Solusi Teknis** (tanpa fitur baru, cukup jadwal ulang):
  1. Pindahkan isi blok R24-04 ke helper `_sync_fps_from_decision(self, proc_name)`. Panggil sekarang, lalu sekali lagi lewat `QTimer.singleShot(2000, lambda: self._sync_fps_from_decision(proc_name))`.
  2. Toast: kalau `summary == "DEFAULT"`, tampilkan `f"{prof_name} terdeteksi"` saja, tanpa ringkasan core.
  3. Test positif: decision kosong saat panggilan pertama, berisi 117 saat panggilan kedua, `sync_target_fps` terakhir dipanggil dengan 117. Test negatif: game sudah keluar sebelum timer jalan (`_last_detected_exe` kosong atau beda), sync kedua tidak menimpa apa pun.

### [R25-06] `_call_compat` bisa menjalankan slot dua kali
- **Area**: UI wrapper (semua 15 pemakai)
- **Lokasi Kode**: `ui/__init__.py::_call_compat` baris 36-51
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Kalau fungsi asli SUDAH berjalan lalu di dalamnya terjadi `TypeError` yang pesannya mengandung "positional argument", `_call_compat` memanggil `orig(self)` lagi. Untuk slot seperti Apply atau Boost, efek samping (apply pacer, tulis registry) bisa terjadi dua kali.
- **Akar Masalah**: Retry tidak membedakan error saat binding argumen dan error dari dalam badan fungsi.
- **Rekomendasi Solusi Teknis**:
  ```python
  except TypeError as te:
      tb = te.__traceback__
      raised_at_call = tb is not None and tb.tb_next is None
      if raised_at_call and "positional argument" in str(te):
          return orig(self)
      raise
  ```
  Test positif: fungsi `def f(self): ...` dipanggil dengan `(self, True)` tetap jalan sekali. Test negatif: fungsi yang di dalamnya melempar `TypeError("... positional argument ...")` dipanggil tepat SATU kali dan error diteruskan.

---

## 3. Penilaian

| Indikator | R22 | R23 | R24 | R25 |
|---|---|---|---|---|
| Temuan CRITICAL | 0 | 0 | 1 | 0 |
| Temuan HIGH | 2 | 0 | 1 | 0 |
| Temuan MEDIUM | - | 1 | 4 | 1 |
| Crash baru di mesin | - | - | 2 jenis (sudah FIXED) | 0 |

Engine sudah aman dari sisi crash. Yang tersisa satu MEDIUM (re-apply di game anti-cheat) dan sisanya kosmetik tanda visual. Semua perbaikan di atas memakai wrapper atau kamus yang sudah ada; tidak ada fitur baru.

## 4. Uji mesin singkat untuk Bos (sekitar 10 menit, pakai build baru)

1. **Toggle pacer**: halaman Frame Pacer, nyalakan lalu matikan. Warna dan teks tombol harus berubah setiap klik, tanpa simbol petir.
2. **Game mulai** (set 117 dulu): angka FPS di halaman Frame Pacer, mini widget, dan dashboard harus sama (117). Overlay Adrenalin sekitar 117.
3. **Game anti-cheat** (Valorant/Apex), main 3 menit. Setelah keluar, kirim `logs\fault.log` dan flight recorder; Claude cek apakah ada apply berulang tiap 60 detik.
4. **Game berhenti**: label status menunjukkan Standby dengan angka target, tray tertulis "MODE: NORMAL" tanpa simbol.
5. **Ganti preset ke Esports**: tombol GPU di dashboard harus "DYNAMIC POWERPLAY" (bukan "LOCKED") kecuali Bos memang mengunci GPU manual.
6. **Wizard diagnosis**: semua ikon tampil; tombol Rollback berikon panah putar (setelah R25-03).
7. Kirim: `settings.json`, `session_journal.json`, `logs\crash.log`, `logs\fault.log`.

## 5. Checklist untuk Antigravity

- [ ] R25-01 `requested_fps` di decision + dedup basename/AC + test positif dan negatif
- [ ] R25-02 Bersihkan U+26A1 dari tray dan tombol pacer + scan statis
- [ ] R25-03 Lengkapi 9 ikon + event `ICON_MISSING` + test scan nama ikon
- [ ] R25-04 Reset `timer_resolution_locked` di wrapper restore yang sudah ada + helper `_sync_lock_buttons`
- [ ] R25-05 Sync ulang 2 detik + toast tanpa "DEFAULT"
- [ ] R25-06 Retry `_call_compat` hanya untuk error binding
- [ ] Perbaiki header provenance bukti `session_journal_machine_verify_20261011.*`
- [ ] Update `STATUS_TEMUAN.md`
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` SEKALI
- [ ] Laporan: `docs/audit/R25/R25_antigravity_report_verifikasi-r24.md`, tanpa emoji
