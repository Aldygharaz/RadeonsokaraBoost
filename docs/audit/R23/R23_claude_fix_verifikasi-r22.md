# R23 - Verifikasi R22 + Rekomendasi Berhenti Audit Kode, Mulai Uji Mesin

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R23/R23_claude_fix_verifikasi-r22.md`
Basis: kode setelah `docs/audit/R22/R22_antigravity_report_verifikasi-r21.md` (2026-10-10 01:45). Data mesin `%APPDATA%\FPSBooster\` masih belum berubah sejak 2026-10-09 21:56 (tidak ada eksekusi liar, tapi app juga belum dibuka Bos).
Metode: baca `.py` + disassembly `.pyc` (python3.11 `dis`). Test suite TIDAK dijalankan oleh Claude; angka 645 PASS adalah klaim Antigravity.

---

## 0. Hasil Verifikasi R22

| Item | Status Claude | Catatan |
|---|---|---|
| R22-01 Pemanggil tersisa dibungkus | [PASS] | Teardown `auto_release` (ui/__init__.py 476-548), tray MuMu `user` (1804-1809), picker mini widget `user` (1831-1847). Picker memakai `QMenu.exec` (blocking), jadi konteks masih aktif saat aksi dipilih. `fast_teardown` sekarang memulihkan C-state dan menghentikan precision pacer |
| R22-02 Rollback/Reset/Normal/Eco | [PASS] | core/__init__.py 2366-2400; `optimizer.apply_normal_mode` dan `apply_eco_saving_mode` memanggil `power_modes.<fungsi>` lewat atribut modul saat dipanggil, jadi patch ikut terbaca |
| R22-03 Doctor CLI | [PASS] | `authorize_mutations` cek admin + mutex app; hasil repair melaporkan `BLOCKED` dengan jujur |
| R22-04 Gerbang fail-closed | [PASS] | `core/mutation_gate.py` mandiri, exception -> False |
| Test cakupan pemanggil | [FAIL sebagian] | Lihat R23-01 |

---

## 1. Temuan

### [R23-01] Test cakupan pemanggil (`test_pacer_caller_coverage.py`) tidak bisa gagal untuk kasus yang ingin dicegah
- **Area**: Test suite / proses
- **Lokasi Kode**: `tests/test_pacer_caller_coverage.py`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Pencocokan memakai substring: `reg_name in clean_path`. Entri catch-all `"frame_pacer"`, `"realtime_game_sentinel"`, `"core.__init__"`, `"ui.__init__"` membuat SEMUA fungsi di `frame_pacer_widget.pyc`, `frame_pacer_mini_widget.pyc`, sentinel, dan kedua `__init__` otomatis dianggap terdaftar. Kalau besok ditambah method baru di `FramePacerWidget` yang memanggil `apply_hot_pacing` tanpa wrapper, test tetap hijau.
  - Tabel klasifikasi tidak dicek terhadap kode: tabel menulis `MainWindow._on_game_detected: "auto_start"`, padahal wrapper sebenarnya `auto_skip` (ui/__init__.py baris 1654). Test tetap lulus.
  - `test_runtime_wrappers_present_in_ui_and_core` hanya mengecek fungsi bisa dipanggil (`callable`), bukan bahwa wrapper terpasang. Kalau wrapper teardown dihapus, test ini tetap hijau.
  - `except Exception: continue` saat membaca `.pyc` menelan file yang gagal dibaca.
- **Akar Masalah**: Test memeriksa nama, bukan perilaku.
- **Rekomendasi Solusi Teknis**:
  1. Decorator penanda di `core/__init__.py`:
     ```python
     def pacer_kind(kind):
         def deco(fn):
             @functools.wraps(fn)
             def inner(*a, **k):
                 with pacer_caller(kind):
                     return fn(*a, **k)
             inner.__pacer_kind__ = kind
             return inner
         return deco
     ```
     Pakai untuk semua wrapper (ganti pola `with frame_pacer.pacer_caller(...)` manual).
  2. Test baru: untuk setiap entri tabel (pencocokan PERSIS `Kelas.method`, tanpa substring, tanpa catch-all), import kelas/modulnya dan assert `getattr(target, "__pacer_kind__") == kind_di_tabel`. Pemanggil di `.pyc` yang tidak ada di tabel -> MERAH. File `.pyc` yang gagal dibaca -> MERAH.
  3. Mutation check wajib: hapus wrapper `_execute_full_system_teardown` -> test MERAH.

### [R23-02] Gerbang mutasi juga memblokir operasi PELEPASAN setelah teardown
- **Area**: Rollback (P3) / gerbang mutasi
- **Lokasi Kode**: `core/__init__.py::_hardened_set_amd_hardware_pacing` (sekitar 802-819) memblokir semua nilai, termasuk `0` (lepas FRTC). `ui/main_window.pyc::_execute_full_system_teardown` (baris 5810-5812) menutup mutex dan men-set `sys._rb_mutex = None`. Setelah itu `fast_teardown` (`aboutToQuit`/`atexit`) memanggil `pacer_backend.shutdown()` -> `_frtc_off()` -> diblokir.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Di alur Exit normal, FRTC sudah dilepas lebih dulu oleh teardown UI (`auto_release`), jadi biasanya aman. Tapi kalau langkah pertama itu gagal atau terlewat, jaring pengaman kedua di `fast_teardown` tidak bisa melepas FRTC, dan cap driver bisa tertinggal setelah app tertutup.
- **Akar Masalah**: Gerbang tidak membedakan "memasang perubahan" dan "mengembalikan ke asal". Penanda proses resmi (`_rb_mutex`) dihapus sebelum pembersihan terakhir selesai.
- **Rekomendasi Solusi Teknis**:
  1. Tambah penanda permanen `sys._rb_app_process = True` di `main()` yang tidak pernah dihapus teardown. `production_mutation_allowed()` menerimanya.
  2. Operasi pelepasan (`set_amd_hardware_pacing(0)`, `safe_registry_restore`, `restore_cstate_sleep_inhibitor`, `release_limit`, `stop_rtss`) tidak memakai gerbang sama sekali. Gerbang cukup untuk operasi yang memasang perubahan.
  3. Test: setelah `sys._rb_mutex = None`, `set_amd_hardware_pacing(0)` tetap menulis (mock registry); `set_amd_hardware_pacing(117)` tanpa penanda apa pun -> diblokir.

### [R23-03] Doctor via `.bat` tidak meminta hak admin, jadi Auto-Repair selalu BLOCKED
- **Area**: Smart Diagnosis / Doctor (P4)
- **Lokasi Kode**: `run_diagnostic_doctor.bat` pilihan 1 (`--repair`) dan 3 (`--heal`); `core/mutation_gate.py::authorize_mutations` mensyaratkan admin.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Double-click `.bat` berjalan tanpa admin, jadi repair selalu `BLOCKED`. Ini jujur, tapi fiturnya tidak berguna kalau user tidak tahu harus "Run as administrator".
- **Rekomendasi Solusi Teknis**: Di awal `.bat`, cek admin (`net session >nul 2>&1`); kalau gagal, jalankan ulang diri sendiri lewat `powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"` lalu `exit /b`. Tampilkan juga pesan "Tutup Sokara dulu sebelum Auto-Repair" sebelum menu.

---

## 2. Penilaian Keseluruhan dan Rekomendasi Proses

| Indikator | R16 | R17 | R18 | R19 | R20 | R21 | R22 | R23 |
|---|---|---|---|---|---|---|---|---|
| Temuan CRITICAL | ada | 0 | 0 | 0 | 1 | 1 | 0 | 0 |
| Temuan HIGH | banyak | 3 | 1 | 1 | 2 | 2 | 2 | 0 |
| Fitur terbukti di mesin (`VERIFIED-MACHINE`) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Sisi kode sudah menyempit: round ini tidak ada CRITICAL atau HIGH. Tapi hampir setiap round, perbaikan ronde sebelumnya ikut memunculkan bug baru (R19-08 ke R20, R20 ke R21, saran Claude di R21 ke R22). Itu tanda audit kode murni sudah mendekati batasnya. Risiko terbesar sekarang adalah hal yang hanya bisa dijawab mesin:

1. Apakah FPS benar-benar terkunci (RTSS dan FRTC)?
2. Apakah tombol Apply benar-benar aktif lagi?
3. Apakah setelah game ditutup, RTSS dan C-state benar-benar dilepas?

Rekomendasi:
1. **Bekukan perubahan kode** setelah R23-01 s/d R23-03 selesai. Jangan ada fitur atau refactor baru sampai uji mesin bagian 3 dijalankan.
2. Build ulang `dist/` sekali, lalu Bos menjalankan uji mesin.
3. Round berikutnya berbasis hasil uji mesin (log, `settings.json`, `session_journal.json`, `fault.log`, screenshot overlay FPS), bukan baca kode lagi.

## 3. Uji mesin fitur utama (Bos, sekitar 20 menit)

Siapkan overlay FPS Adrenalin (Alt+R > Performance > Metrics, tampilkan FPS).

0. **Persiapan**: buka Sokara, cek halaman Frame Pacer. Statusnya ON 117 karena di-set Antigravity, jadi atur sesuai keinginan Bos.
1. **Quick Apply**: set 117, klik Apply, tunggu 5 detik. Tombol harus aktif lagi dan status 117.
2. **Game non-AC**: jalankan, FPS harus sekitar 117. Tutup game, tunggu 15 detik. `RTSS.exe` milik Sokara tidak ada di Task Manager.
3. **Game anti-cheat (paling penting)**: set 100, jalankan Valorant atau Apex, catat FPS. Tutup dan buka lagi game-nya, catat lagi.
4. **Rollback All**: klik Rollback All, jalankan game non-AC. FPS tidak boleh di-cap.
5. **Exit bersih**: Exit lewat tray. Buka `%APPDATA%\FPSBooster\session_journal.json`: `dirty` harus `false`.
6. Kirim ke Claude: hasil langkah 1-5, plus file `settings.json`, `session_journal.json`, dan `logs\fault.log` dari folder yang sama.

## 4. Checklist untuk Antigravity

- [ ] R23-01 Decorator `pacer_kind` + test cakupan yang benar-benar bisa merah
- [ ] R23-02 Penanda `_rb_app_process`, pelepasan tidak digerbang
- [ ] R23-03 `.bat` Doctor self-elevate + pesan tutup app
- [ ] Update `STATUS_TEMUAN.md`
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` SEKALI
- [ ] BEKUKAN perubahan kode sampai hasil uji mesin Bos masuk
- [ ] Laporan: `docs/audit/R23/R23_antigravity_report_verifikasi-r22.md`, tanpa emoji
