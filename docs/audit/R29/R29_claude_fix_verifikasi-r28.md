# R29 - Verifikasi R28 (Ada Koreksi dari Auditor)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R29/R29_claude_fix_verifikasi-r28.md`
Basis: kode setelah `docs/audit/R28/R28_antigravity_report_audit-ulang-dan-optimasi.md` (build `dist/RadeonBoost.exe` 2026-10-11 23:42), di-diff terhadap salinan sebelum R28, plus `settings.json` asli Bos.
Metode: diff `.py`, disassembly `.pyc`. Test suite TIDAK dijalankan oleh Claude; angka 713 PASS adalah klaim Antigravity.

---

## 0. Ringkasan

- **R28-01 punya kesalahan dari rekomendasi Claude sendiri.** Di R28, Claude menyebut 7 kunci "tidak pernah ditulis" karena hanya membaca wrapper, padahal fungsi asli `.pyc` yang dipanggil wrapper menulis ke-7 kunci itu. Antigravity mengikuti arahan dengan benar. Kesalahannya ada di dokumen R28, dan diperbaiki di R29-01.
- Kode pembersihan R28 berjalan saat `import core` dan sudah mengubah `settings.json` ASLI Bos pada 23:42:19, padahal aplikasi tidak dibuka. Lihat R29-02.
- OPT-01, OPT-02, dan pemisahan `neutralize` di `pacer_backend`: [PASS].
- **Sampai R29 selesai: JANGAN nyalakan Frame Pacer di build 23:42.** Pemakaian lain (boost, tweak, main game tanpa pacer) aman.

---

## 1. Hasil Verifikasi R28

| Item | Status Claude | Catatan |
|---|---|---|
| R28-01 Jalur lepas = restore, kwarg `neutralize` | [PASS] | Pemisahan `_frtc_neutralize()` (mode RTSS) dan `_frtc_off()` (`release_all`) benar. Gerbang mutasi untuk `neutralize` benar |
| R28-01 Persempit snapshot ke 5+3 kunci | [FAIL] (salah arahan auditor) | Lihat R29-01 |
| R28-01 Pembersihan 7 kunci yatim | [FAIL] (salah arahan auditor) | Lihat R29-01 dan R29-02 |
| R28-02 Sesi < 60 detik tidak disimpan/ditampilkan | [PASS] | Signature `end_session(self, game_name)` cocok dengan `.pyc` |
| R28-02 Tampilan metrik | [PASS sebagian] | Lihat R29-03 |
| OPT-01 Guard nilai sama + buang `backup_*` bernilai `None` | [PASS] | `settings.json` Bos turun dari 884 ke 580 kunci (45 KB ke 30 KB), 0 kunci `null` |
| OPT-02 Dump flight recorder saat exit | [PASS] | Thread dengan `join(timeout=0.5)` |
| Build | [PASS] | 23:42, setelah semua perubahan kode |

---

## 2. Temuan

### [R29-01] Fungsi asli `set_amd_hardware_pacing` menulis 12 kunci, tapi sekarang hanya 5 yang di-backup. Backup asli 7 kunci sudah terhapus
- **Area**: Frame Pacer (P2) + Rollback (P3), aturan "backup-verify-restore exact"
- **Lokasi Kode**: `core/__init__.py::_hardened_set_amd_hardware_pacing` (`hklm_keys_to_snap`, `hkcu_keys_to_snap`, sekitar baris 890-895); blok "R28-01: Clean orphan backup keys" (sekitar baris 2309-2340)
- **Tingkat Risiko**: [HIGH]
- **Bukti**:
  - Konstanta di `core/frame_pacer.pyc::set_amd_hardware_pacing` (fungsi asli yang dipanggil wrapper di KEDUA jalur, apply maupun lepas): `FRTC_TargetFPS`, `KMD_MaxFrameRate`, `FRTC_Enable`, `KMD_EnableFlipQueue`, `KMD_EnableChill`, `ChillMinFPS`, `ChillMaxFPS`, `AntiLag`, `KMD_EnableAntiLag`, `TurboSync`, `FlipQueueSize`, plus `Software\AMD\DVR`. Juga ada teks "FlipQueueSize=1 & Chill locked di ...", "Anti-Lag dinonaktifkan (Emulator Mode)".
  - `settings.json` Bos sebelum 23:42 (Claude baca pukul 22:39): backup ke-7 kunci ada dan valid. Sesudah 23:42, semuanya hilang.
- **Dampak Potensial**:
  1. Setiap kali pacer menyala, fungsi asli bisa mengubah `ChillMinFPS`/`ChillMaxFPS` (dikunci ke target), `AntiLag`/`KMD_EnableAntiLag` (dimatikan di mode emulator), `FlipQueueSize`, `KMD_EnableFlipQueue`, dan `TurboSync` tanpa backup. Saat lepas, kunci-kunci ini tidak bisa dikembalikan.
  2. Nilai asli dari mesin Bos sudah terhapus dari `settings.json` (dan `.bak` ikut tertimpa pada detik yang sama).
- **Akar Masalah**: Arahan R28 hanya melihat isi wrapper, tidak melihat isi fungsi asli yang dipanggilnya. Ini kesalahan auditor.
- **Rekomendasi Solusi Teknis** (urutan wajib, jangan dibalik):
  1. **Kode, daftar snapshot**: kembalikan ke 12 kunci HKLM dan 4 kunci HKCU (`ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS`, `TurboSync`) persis seperti sebelum R28.
  2. **Kode, jalur lepas**: restore SEMUA 12 kunci HKLM + 4 HKCU (bukan 5+3), setelah memanggil fungsi asli dengan 0. Jalur apply/neutralize tetap hanya MENULIS 5+3 kunci seperti sekarang; ke-7 kunci lain ditulis oleh fungsi asli, dan cukup di-backup.
  3. **Kode**: HAPUS seluruh blok "R28-01: Clean orphan backup keys". Kunci itu bukan yatim.
  4. **Data Bos**, dikerjakan setelah langkah 1-3 masuk, dengan aplikasi tertutup:
     - Salin `%APPDATA%\FPSBooster\settings.json` ke `settings.json.pre-r29` (Zero Deletion).
     - Pakai skrip Python biasa yang TIDAK meng-import `core` (cukup `json`, sesuai AGENTS.md). Tambahkan kunci berikut hanya kalau kuncinya BELUM ada. Nilai diambil dari `settings.json` Bos pukul 22:39, ditulis oleh snapshot pertama (idempotent) sehingga itulah nilai asli driver:
       ```json
       {
         "backup_AntiLag_0000": 1,            "backup_AntiLag_0000__type": 4,            "backup_AntiLag_0000__present": true,
         "backup_KMD_EnableAntiLag_0000": 1,  "backup_KMD_EnableAntiLag_0000__type": 4,  "backup_KMD_EnableAntiLag_0000__present": true,
         "backup_FlipQueueSize_0000": 1,      "backup_FlipQueueSize_0000__type": 4,      "backup_FlipQueueSize_0000__present": true,
         "backup_KMD_EnableFlipQueue_0000": 1,"backup_KMD_EnableFlipQueue_0000__type": 4,"backup_KMD_EnableFlipQueue_0000__present": true,
         "backup_TurboSync_0000": 0,          "backup_TurboSync_0000__type": 4,          "backup_TurboSync_0000__present": true,
         "backup_ChillMinFPS_0000": 0,        "backup_ChillMinFPS_0000__type": 4,        "backup_ChillMinFPS_0000__present": true,
         "backup_ChillMaxFPS_0000": 0,        "backup_ChillMaxFPS_0000__type": 4,        "backup_ChillMaxFPS_0000__present": true,
         "backup_HKCU_DVR_TurboSync": 0,      "backup_HKCU_DVR_TurboSync__type": 4,      "backup_HKCU_DVR_TurboSync__present": true
       }
       ```
     - Tulis atomik (tmp lalu `os.replace`). Cantumkan diff sebelum dan sesudah di laporan.
     - Pada exit berikutnya, `release_all` akan me-restore semuanya ke nilai asli.
  5. Test positif: fungsi asli (mock) menulis ke-12 kunci saat apply 117; setelah lepas, ke-12 HKLM dan 4 HKCU kembali persis seperti awal, termasuk `ChillMinFPS`/`ChillMaxFPS`.
  6. Test negatif: mode emulator (`AntiLag` ditulis 0 oleh fungsi asli) lalu lepas mengembalikan `AntiLag` ke 1; startup dengan journal bersih TIDAK mengubah kunci `backup_*` apa pun.
  7. Test statis pengganti `test_r28_01_static_ast_backup_key_format_match`: daftar kunci yang di-backup wrapper harus merupakan superset dari semua string nama-nilai registry di `co_consts` fungsi asli `frame_pacer.set_amd_hardware_pacing` (baca `.pyc` dengan `marshal`). Test ini akan merah kalau suatu hari daftar dipersempit lagi.

### [R29-02] Kode di `core/__init__.py` menulis ke `settings.json` asli saat di-import, termasuk saat build PyInstaller
- **Area**: Proses / integritas data
- **Lokasi Kode**: blok pembersihan R28-01 di `core/__init__.py` (berjalan di level import); `RadeonBoost.spec` baris 5-6 (`collect_submodules('core')`, `collect_submodules('ui')`)
- **Tingkat Risiko**: [MEDIUM]
- **Bukti**: `settings.json` dan `settings.json.bak` asli Bos berubah pukul 23:42:19 (884 ke 580 kunci). `session_journal.json` tetap 22:39 dan tidak ada `fault.log` baru, jadi aplikasi tidak dijalankan. Sekitar 12 detik kemudian `RadeonBoost.exe` selesai di-build. `collect_submodules` milik PyInstaller meng-import paket untuk mendaftar submodule, sehingga seluruh `core/__init__.py` ikut berjalan di mesin Bos dengan `APPDATA` asli.
- **Dampak Potensial**: Setiap alat yang meng-import `core` (build, Doctor CLI, skrip lain) bisa mengubah data pengguna. Registry aman karena dijaga gerbang mutasi, tapi `settings.json` tidak.
- **Akar Masalah**: Ada efek samping tulis file di level import.
- **Rekomendasi Solusi Teknis**:
  1. Dengan R29-01 langkah 3, satu-satunya penulis di level import sudah hilang. Pastikan tidak ada penulis lain: cari semua `set_setting`/`update_many`/`save_settings`/`atomic_save_json`/`open(..., "w")` yang dieksekusi di level modul `core/__init__.py` dan `ui/__init__.py` (di luar `def`).
  2. Aturan baru di AGENTS.md: "Import `core`/`ui` tidak boleh menulis file apa pun. Tugas startup dipanggil dari `main.py` setelah mutex dan `production_mutation_allowed()`."
  3. Test (subprocess, `APPDATA` dan `LOCALAPPDATA` diarahkan ke folder temp yang sudah berisi `settings.json` contoh): `python -c "import core, ui"`. Assert mtime dan isi `settings.json` tidak berubah, dan tidak ada file baru di folder temp. Negatif: test ini harus merah kalau blok R28-01 lama dikembalikan (cek manual sekali, tulis hasilnya di laporan).
  4. Build: set `os.environ["SOKARA_BUILD"]="1"` di awal `RadeonBoost.spec` sebagai lapisan kedua. `production_mutation_allowed()` mengembalikan `False` kalau variabel ini ada.

### [R29-03] Perapian kolom Timer di Analytics tidak pernah cocok
- **Area**: Dashboard / tanda visual
- **Lokasi Kode**: `ui/__init__.py::_hardened_refresh_data` (sekitar baris 2307-2336)
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Wrapper mencari teks `"0.500ms -> 0.500ms"`, sedangkan `analytics_widget.pyc` menyusun teks dengan format `f"{pre:.1f}ms  ...{post:.3f}ms"` (konstanta `.1f`, `"ms  "`, `.3f`, `"ms"`). Jadi cabang ini tidak pernah jalan. Pengganti `0.0%` menjadi `-` tetap bekerja.
- **Rekomendasi Solusi Teknis**: Jangan cocokkan teks. Baca data sesi (`load_all_sessions()` dengan urutan yang sama dengan tabel). Kalau `pre_boost.timer_ms == post_boost.timer_ms`, set sel kolom 3 menjadi `"0.500ms (terkunci)"` (pakai nilai sebenarnya). Test: sesi dengan pre == post menghasilkan teks itu, sesi dengan pre 15.625 dan post 0.5 tidak diubah.

---

## 3. Soal "app jadi lebih ringan"

Yang sudah terbukti dari R28:

| Hal | Sebelum | Sesudah |
|---|---|---|
| Ukuran `settings.json` | 884 kunci, 45 KB | 580 kunci, 30 KB |
| Tulis disk saat nilai tidak berubah | Selalu menulis ulang penuh + `fsync` + salin `.bak` | Dilewati |

Ini mengurangi kerja disk, terutama saat game mulai dan saat pacer apply. Tapi pengaruhnya ke CPU dan RAM belum diukur, jadi belum bisa disebut "app jadi ringan". Kandidat terbesar untuk CPU (OPT-03: sekitar 80 kali bangun per detik di 4 thread latar, dan timer UI 100 ms) sengaja ditahan sampai ada angka.

Cara ukur untuk Bos (sekitar 5 menit, pakai build setelah R29):
1. Task Manager, tab Details, klik kanan header kolom, aktifkan "Memory (private working set)".
2. **Diam**: app terbuka di tray tanpa game, tunggu 2 menit. Catat CPU dan Memory `RadeonBoost.exe`.
3. **Main**: game jalan 2 menit. Catat lagi.
4. Kirim keempat angka. Kalau CPU saat main di atas 1%, OPT-03 dikerjakan di round berikutnya.

---

## 4. Checklist untuk Antigravity

- [ ] R29-01 Snapshot kembali 12+4, restore lepas 12+4, hapus blok pembersihan, tambal data Bos (sesudah kode) + test positif/negatif/statis superset
- [ ] R29-02 Tidak ada tulis file saat import + test subprocess + `SOKARA_BUILD` di spec + aturan AGENTS.md
- [ ] R29-03 Kolom Timer berdasar data, bukan teks
- [ ] Catat semua perubahan di laporan
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` SEKALI. Setelah build, cek mtime `%APPDATA%\FPSBooster\settings.json` TIDAK berubah dan tulis hasilnya di laporan
- [ ] Laporan: `docs/audit/R29/R29_antigravity_report_verifikasi-r28.md`, tanpa emoji

## 5. Uji mesin Bos (setelah build R29)

1. Ukur CPU/RAM sesuai bagian 3.
2. Nyalakan pacer 117, main 5 menit, keluar game, matikan pacer, exit lewat tray.
3. Kirim `settings.json`, `session_journal.json`, `logs\fault.log`, dan `logs\flight_recorder_*.json` terbaru.
