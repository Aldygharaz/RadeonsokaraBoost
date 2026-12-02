# R28 - Audit Ulang Setelah Pemakaian Nyata + Rencana Optimasi

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R28/R28_claude_fix_audit-ulang-dan-optimasi.md`
Basis: kode build 2026-10-11 15:01 (setelah R26/R27), plus data mesin `%APPDATA%\FPSBooster\` dari pemakaian Bos 2026-10-11 16:11 sampai 22:39.
Metode: baca `.py` + disassembly `.pyc` (python3.11), analisis `settings.json` dan `session_journal.json` asli. Test suite TIDAK dijalankan oleh Claude.
Aturan tetap berlaku: tidak ada fitur baru yang ribet, tidak ada bcdedit, Zero Deletion untuk file, tanpa emoji, setiap perbaikan wajib punya test positif dan negatif.

---

## 0. Data Mesin (pemakaian nyata pertama dengan build terbaru)

| Cek | Hasil |
|---|---|
| Sesi | App dibuka 16:11, main Battlefield 6 (`bf6.exe`) 16:15-16:56 (40.9 menit), exit 22:39 |
| `crash.log`, `blackbox_crash_*.json` | Tidak ada yang baru sejak 2026-10-10 |
| `fault.log` | Hanya 1 warning saat start (`QFont::setPointSize: Point size <= 0 (-1)`) dan 2 warning `QThreadStorage` saat exit. Keduanya tidak berbahaya |
| `session_journal.json` | `dirty:false`, `clean_exit_at` 22:39:00, RTSS `stopped`, powercfg `released` |
| `settings.json` | `pacer_user_enabled:false`. **Frame Pacer tidak dipakai di sesi ini**, jadi jalur pacer belum teruji di pemakaian nyata |
| Ukuran `settings.json` | 884 kunci (45 KB), 816 di antaranya `backup_*`, 280 bernilai `null` |

Kesimpulan: aplikasi stabil 6,5 jam termasuk 41 menit game berat. Tapi ada satu temuan registry yang hanya kelihatan dari data mesin ini (R28-01).

---

## 1. Temuan

### [R28-01] Melepas FRTC menulis angka 0 ke registry driver, bukan mengembalikan nilai asli. Backup-nya menggantung selamanya
- **Area**: Frame Pacer (P2) + Rollback (P3), aturan "backup-verify-restore exact"
- **Lokasi Kode**: `core/__init__.py::_hardened_set_amd_hardware_pacing` (sekitar baris 833-985)
- **Tingkat Risiko**: [MEDIUM]
- **Bukti mesin** (`settings.json` Bos, pacer OFF, journal bersih):
  ```
  backup_FRTC_TargetFPS_0000   = 315        (nilai asli driver)
  backup_FRTC_Enable_0000      = 0
  backup_KMD_MaxFrameRate_0000 = 0
  backup_KMD_EnableChill_0000  = 0
  backup_ChillEnabled_0000     = NOT_PRESENT (nilai ini aslinya TIDAK ADA)
  backup_HKCU_DVR_FRTC_TargetFPS / _FRTC_Enable / _ChillEnabled / _TurboSync = 0
  backup_AntiLag_0000, backup_KMD_EnableAntiLag_0000, backup_FlipQueueSize_0000, backup_KMD_EnableFlipQueue_0000 = 1
  backup_ChillMinFPS_0000, backup_ChillMaxFPS_0000, backup_TurboSync_0000 = 0
  ```
  Semua kunci di atas masih tertunda (belum di-restore) walaupun pacer sudah lama mati.
- **Dampak Potensial**:
  1. Saat lepas (`target_fps = 0`), wrapper tetap memanggil `safe_registry_apply(..., 0)` untuk `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`, `KMD_EnableChill`, `ChillEnabled` (HKLM) dan `ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS` (HKCU). Hasilnya: `FRTC_TargetFPS` driver jadi 0 (aslinya 315), dan `ChillEnabled=0` DIBUAT padahal aslinya tidak ada. Ini melanggar aturan "DeleteValue hanya kalau aslinya NOT_PRESENT", dan registry tidak pernah kembali persis seperti semula.
  2. `grep` di semua `.py` dan `.pyc`: tidak ada satu pun `safe_registry_restore` untuk namespace `backup_<nama>_<subkey>` dan `backup_HKCU_DVR_*`. Rollback All dan Doctor juga tidak menyentuhnya.
  3. Tujuh kunci (`AntiLag`, `KMD_EnableAntiLag`, `FlipQueueSize`, `KMD_EnableFlipQueue`, `TurboSync`, `ChillMinFPS`, `ChillMaxFPS`) di-snapshot tapi TIDAK PERNAH ditulis oleh wrapper ini. Nilai yang sama juga dimiliki modul lain dengan namespace sendiri (`backup_frtc_<sub>_<nama>` di `frtc_engine`, `backup_amd_flipqueue_<sub>` di DPC, `backup_antilag_<sub>_<nama>` di AntiLag2). Satu nilai registry dengan 2 sampai 3 pemilik backup membuat urutan restore bisa saling menimpa.
  4. Dampak di game: kecil di mesin Bos (FRTC memang mati, dan Adrenalin menulis ulang saat slider digeser). Tapi ini satu-satunya tempat yang tersisa di mana aplikasi meninggalkan jejak registry permanen.
- **Akar Masalah**: Jalur "lepas" diperlakukan sebagai "pasang nilai 0", bukan "kembalikan dari backup". Daftar snapshot lebih luas dari daftar yang benar-benar ditulis.
- **Rekomendasi Solusi Teknis**:
  1. Persempit daftar snapshot ke kunci yang memang ditulis wrapper ini:
     - HKLM: `KMD_EnableChill`, `ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`
     - HKCU `Software\AMD\DVR`: `ChillEnabled`, `FRTC_Enable`, `FRTC_TargetFPS`
     Hapus `ChillMinFPS`, `ChillMaxFPS`, `KMD_EnableFlipQueue`, `FlipQueueSize`, `AntiLag`, `KMD_EnableAntiLag`, `TurboSync` dari `hklm_keys_to_snap`, dan `TurboSync` dari `hkcu_keys_to_snap`.
  2. PENTING: `set_amd_hardware_pacing(0)` saat ini dipakai untuk DUA arti berbeda di `core/pacer_backend.py`:
     - baris sekitar 243 (mode RTSS): `_frtc_off()` untuk MENETRALKAN FRTC selama RTSS yang membatasi FPS. Di sini nilai 0 memang harus ditulis. Kalau di-restore, dan nilai asli user `FRTC_Enable=1`, akan terjadi dua limiter sekaligus.
     - baris sekitar 372 (`release_all`): `_frtc_off()` untuk MELEPAS semuanya. Di sini yang benar adalah restore.

     Solusi tanpa bergantung pada state engine:
     - Tambah kwarg `neutralize` di wrapper (di-`pop` sebelum memanggil fungsi asli, karena fungsi `.pyc` tidak mengenalnya).
     - `pacer_backend`: pecah `_frtc_off()` menjadi `_frtc_neutralize()` yang memanggil `set_amd_hardware_pacing(0, neutralize=True)` untuk dipakai di cabang RTSS, dan `_frtc_off()` yang memanggil `set_amd_hardware_pacing(0)` untuk `release_all`.
     - Di wrapper:
       - `target_fps > 0` ATAU `neutralize=True`: perilaku sekarang (snapshot lalu apply; saat netralisasi nilainya 0).
       - `target_fps <= 0` dan bukan `neutralize` (lepas): JANGAN snapshot dan JANGAN apply. Panggil dulu `_orig_set_amd_hardware_pacing(0, ...)`, LALU `safe_registry_restore` untuk 5 kunci HKLM per subkey AMD dan 3 kunci HKCU dengan nama backup yang sama persis. `safe_registry_restore` sudah menangani `NOT_PRESENT` dengan `DeleteValue`. Urutan ini membuat nilai akhir adalah nilai asli, bukan tulisan fungsi asli.
     - Pemanggil lain `set_amd_hardware_pacing(0)` (cari di `.py` dan `.pyc`, termasuk Doctor `repair_frtc_registry_drift` dan `frame_pacer.disable_frame_pacing`) diperlakukan sebagai "lepas". Catat daftarnya di laporan.
  3. Bersihkan kunci yatim (7 kunci yang tidak pernah ditulis): saat startup, kalau journal bersih dan pacer tidak aktif, set kunci `backup_{AntiLag,KMD_EnableAntiLag,FlipQueueSize,KMD_EnableFlipQueue,TurboSync,ChillMinFPS,ChillMaxFPS}_<sub>` dan `backup_HKCU_DVR_TurboSync` (plus `__type`/`__present`) ke `None` lewat `update_many`. JANGAN restore kunci-kunci ini, karena wrapper ini tidak pernah mengubahnya, dan pemilik aslinya punya backup sendiri.
  4. Kunci tertunda yang valid (5 HKLM + 3 HKCU) otomatis ter-restore pada exit berikutnya, karena `pacer_backend.shutdown()` memanggil `release_all()`, lalu `_frtc_off()`, lalu `set_amd_hardware_pacing(0)` (jalur lepas). Tidak perlu migrasi khusus.
  5. Test positif (mock winreg + settings sementara): apply 117 lalu lepas 0. Nilai akhir sama persis dengan awal; `ChillEnabled` yang aslinya tidak ada terhapus; 8 kunci backup jadi `None`.
  6. Test negatif: (a) lepas tanpa backup apa pun (belum pernah apply) tidak menulis registry sama sekali; (b) `neutralize=True` dengan nilai asli `FRTC_Enable=1` tetap menulis `FRTC_Enable=0` dan backup tetap tersimpan, jadi tidak ada dua limiter; (c) restore gagal (OSError) membuat backup TIDAK dihapus; (d) alur lengkap RTSS: apply RTSS 117 (netralisasi), lalu `release_all`, membuat nilai akhir FRTC sama dengan awal.
  7. Test statis: setiap `backup_key` yang dipakai `snapshot_registry_value`/`safe_registry_apply` di wrapper ini punya pasangan `safe_registry_restore` dengan string format yang sama.

### [R28-02] Statistik sesi game menampilkan angka yang menyesatkan
- **Area**: Dashboard (P1) / tanda visual
- **Lokasi Kode**: `core/session_analytics.pyc` (pencatat `pre_boost`/`post_boost`); file `sessions/session_*.json`
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial** (bukti mesin):
  - `pre_boost.timer_ms` sudah 0.5 karena sentinel mengunci timer 0.5ms sebelum snapshot "sebelum" diambil. Akibatnya `latency_reduction_pct` dan `timer_delta_ms` selalu 0.0 di semua sesi.
  - `post_boost.cpu_percent` 69.5 (BF6) adalah beban game, bukan efek boost.
  - Sesi Roblox 12 detik (launcher) ikut tercatat sebagai sesi game.
  Kalau angka ini tampil di halaman Analytics, kesannya boost "tidak berpengaruh".
- **Akar Masalah**: Snapshot "sebelum" diambil setelah sebagian optimasi sudah jalan.
- **Rekomendasi Solusi Teknis** (tanpa fitur baru):
  1. Jangan tampilkan metrik yang `pre == post` (latency/timer). Tampilkan "-" atau sembunyikan barisnya.
  2. Jangan simpan sesi dengan durasi di bawah 1 menit.
  3. Jangan tampilkan `cpu_percent` setelah boost sebagai "hasil boost". Kalau tetap ditampilkan, labelnya "Beban CPU saat main".
  4. Test positif: sesi 0.2 menit tidak tersimpan; metrik dengan pre == post tidak muncul di widget. Test negatif: sesi 40 menit tersimpan normal.

---

## 2. Rencana Optimasi (kecil, aman, bisa diukur)

Urutan dari yang paling berguna dan paling rendah risiko. Antigravity kerjakan OPT-01 dan OPT-02. OPT-03 hanya kalau hasil ukur Bos membenarkan.

### [OPT-01] Kurangi tulis disk `settings.json` yang tidak perlu
- **Fakta**:
  - `settings_store.set_setting` (`.pyc`) selalu memanggil `load_settings`, lalu `save_settings`.
  - `save_settings` (hardened, `core/__init__.py` sekitar 1948-2003) serialisasi 45 KB, lalu `fsync`, membaca dan mem-parse file lama untuk validasi, `copyfile` ke `.bak`, lalu `os.replace`.
  - Setiap `set_setting` jadi sekitar 4 operasi file dan 2 kali parse JSON 45 KB, walaupun nilainya tidak berubah. Contoh: `apply_hot_pacing` mode auto menulis ulang 3 kunci `pacer_user_*` dengan nilai yang sama pada setiap apply; satu kali apply FRTC menghasilkan sekitar 8 kali `update_many`.
  - 280 kunci `backup_*` bernilai `null` (bekas restore) ikut ditulis ulang setiap kali.
- **Rekomendasi**:
  1. Bungkus `settings_store.set_setting`: kalau kunci sudah ada dan nilainya sama (`==` dan tipe sama), return tanpa save.
  2. `_hardened_update_many`: buang pasangan yang nilainya sama dengan yang ada. Kalau tidak tersisa apa pun, return `True` tanpa save.
  3. Di `_hardened_save_settings`, sebelum serialisasi: buang kunci yang diawali `backup_` dan bernilai `None`. Ini aman karena semua pembaca backup (`snapshot_registry_value`, `safe_registry_restore`) sudah memperlakukan `None` sama dengan "tidak ada". Ini menghapus kunci di dalam JSON, bukan menghapus file, jadi tidak melanggar Zero Deletion.
  4. Test positif: `set_setting("x", 1)` dua kali hanya menulis disk sekali (mock `atomic_save_json`, hitung panggilan). Simpan dengan `backup_a=None` menghasilkan file tanpa `backup_a`. Test negatif: nilai berubah (1 ke 2, atau `False` ke `0` beda tipe) tetap disimpan; `backup_b=0` dan `backup_c="NOT_PRESENT"` TIDAK dibuang.
- **Hasil yang diharapkan**: `settings.json` turun dari sekitar 884 ke sekitar 600 kunci, dan tulis disk saat game mulai dan apply pacer berkurang drastis.

### [OPT-02] Simpan rekaman flight recorder saat exit normal
- **Fakta**: `flight_recorder` hanya di RAM dan hanya di-dump saat crash/anomali. Setelah sesi normal (seperti BF6 tadi) tidak ada bukti apa pun yang bisa diaudit, misalnya untuk memastikan R25-01 (tidak ada apply ulang tiap 60 detik) benar-benar bekerja di mesin.
- **Rekomendasi**:
  1. Di jalur exit bersih (setelah `mark_clean_shutdown`), panggil sekali `flight_recorder.dump_to_file()`. Fungsi sudah ada, dan retensi 20 file dengan pemindahan ke `logs/archive` (bukan hapus) juga sudah ada.
  2. Bungkus `try/except`, tidak boleh menghambat exit lebih dari sekitar 200 ms (tulis di thread biasa, `join(timeout=0.5)`).
  3. Test positif: exit bersih menghasilkan satu file `flight_recorder_*.json`. Test negatif: dump gagal (folder read-only, di-mock) tidak mencegah exit dan tidak mengubah `clean_exit_at`.

### [OPT-03] (UKUR DULU) Loop tidur 50 ms di thread latar
- **Fakta**: `daemon.pyc`, `telemetry_worker.pyc`, `probalance.pyc`, dan `auto_islc.pyc` memakai pola `for _ in range(N): if not self._running: break; time.sleep(0.05)`. Total sekitar 80 kali bangun per detik hanya untuk mengecek flag berhenti, termasuk saat game jalan.
- **Rekomendasi**: JANGAN diubah sekarang (file `.pyc`, risiko patch lebih besar dari manfaatnya). Bos cukup ukur dulu: saat main BF6, buka Task Manager tab Details, catat kolom CPU untuk `RadeonBoost.exe` selama sekitar 1 menit. Kalau rata-rata di bawah 1%, abaikan. Kalau di atas 1%, round berikutnya ganti pola ini dengan `threading.Event.wait(timeout)` lewat wrapper `run`.

---

## 3. Yang sengaja TIDAK dimasukkan

| Hal | Alasan |
|---|---|
| Warning `QFont::setPointSize (-1)` | Tidak ada `setPointSize`/`pointSize` di kode `.py` maupun `.pyc` aplikasi; berasal dari internal Qt saat start, sekali, tanpa efek visual |
| Warning `QThreadStorage` saat exit | Sisa thread Qt saat proses selesai; journal bersih, tidak ada efek |
| Backup `backup_doctor_vk_layer_*` (path `_MEI`) | Jejak historis dari Doctor yang sudah membersihkan layer Vulkan rusak. Hanya catatan, tidak pernah di-restore, aman |
| Pasangan kunci huruf besar/kecil `backup_*` | Disengaja oleh `snapshot_registry_value` (menulis dua versi), dan `safe_registry_restore` membersihkan keduanya. Akan ikut mengecil lewat OPT-01 |
| Banyak `.pyc` yang menulis `cpu_affinity` langsung (sekitar 16 fungsi) | Utang arsitektur lama terhadap aturan "affinity hanya lewat arbiter". Tidak ada bukti masalah di mesin, dan perbaikan menyeluruh menyentuh banyak `.pyc`. Catat untuk proyek terpisah, jangan dikerjakan di round ini |

---

## 4. Checklist untuk Antigravity

- [ ] R28-01 Lepas FRTC = restore dari backup, persempit daftar snapshot, bersihkan 7 kunci yatim + test positif/negatif/statis
- [ ] R28-02 Statistik sesi: sembunyikan metrik pre == post, abaikan sesi di bawah 1 menit, label CPU jujur + test
- [ ] OPT-01 Guard nilai sama di `set_setting`/`update_many` + buang `backup_*` bernilai `None` saat save + test
- [ ] OPT-02 Dump flight recorder saat exit bersih + test
- [ ] OPT-03 JANGAN dikerjakan sebelum ada angka CPU dari Bos
- [ ] Catat semua perubahan di laporan, termasuk yang tidak diminta (pelajaran dari R26)
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` SEKALI
- [ ] Laporan: `docs/audit/R28/R28_antigravity_report_audit-ulang-dan-optimasi.md`, tanpa emoji

## 5. Uji mesin Bos setelah build R28 (sekitar 15 menit)

1. Nyalakan Frame Pacer 117, main BF6 atau game lain 5 menit, lalu keluar game.
2. Matikan pacer, exit lewat tray.
3. Saat main, catat CPU `RadeonBoost.exe` di Task Manager tab Details (untuk OPT-03).
4. Kirim: `settings.json`, `session_journal.json`, `logs\fault.log`, dan file `logs\flight_recorder_*.json` terbaru (baru ada setelah OPT-02).
5. Yang Claude cek dari file itu:
   - kunci `backup_FRTC_*` dan `backup_HKCU_DVR_*` sudah kosong;
   - jumlah kunci `settings.json` turun;
   - tidak ada `apply` berulang tiap 60 detik di flight recorder.
