# R30 - Audit dari Pemakaian Nyata 12-16 Oktober (Bug, Konflik, Lag)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R30/R30_claude_fix_audit-pemakaian-nyata.md`
Basis data mesin:
- 4 file `logs/flight_recorder_*.json` (sesi 12, 13, 14-15, dan 15-16 Oktober), total 1.478 event
- `fault.log`, `settings.json`, `session_journal.json`, `profiles.json`, folder `sessions/`
- Total main Battlefield 6 sekitar 5 jam (sesi terpanjang 204,6 menit)

Basis kode: isi folder per 2026-10-16. Metode: baca `.py` + disassembly `.pyc`. Test suite TIDAK dijalankan oleh Claude.

---

## 0. Ringkasan

| Cek | Hasil |
|---|---|
| Crash (`crash.log`, `blackbox_crash_*`) | **Nol** sejak 2026-10-10 |
| Exit | Selalu bersih (`dirty:false`) |
| `fault.log` | Hanya 1 warning font Qt per start; warning `QThreadStorage` saat exit sudah hilang |
| R29 (backup FRTC) | [PASS] di mesin: 16 nilai registry FRTC di-restore pada 12 Okt; kunci `backup_FRTC_*` dan `backup_HKCU_DVR_*` sudah kosong |
| Lag di dalam game | Tidak ada bukti. Pipeline game lock 18 ms; tulis registry hanya saat game mulai/keluar, bukan loop |

Tidak ada temuan CRITICAL. Temuan teratas (R30-01) bukan crash, tapi risiko anti-cheat: aplikasi masih mencoba mengubah proses BF6 walaupun sudah menyatakan "AC-Safe Mode".

**Catatan proses penting**: `core/__init__.py`, `ac_policy.py`, `dynamic_scheduler.py`, `game_art_fetcher.py`, dan `profiles.json` diubah pada 14 Oktober sekitar 15:50-16:20 tanpa laporan audit. `RadeonBoost.exe` terakhir di-build 12 Oktober 00:36. Artinya **yang Bos tes adalah build R29, bukan kode yang sekarang ada di folder**. Lihat R30-04.

---

## 1. Temuan (urut dari yang paling fatal)

### [R30-01] Self-heal sentinel tetap menyentuh proses game anti-cheat (BF6) tiap 5 detik dan mencoba ubah affinity tiap 60 detik
- **Area**: Anti-cheat safety / Sentinel
- **Lokasi Kode**: `core/realtime_game_sentinel.py::heal_system_drift` bagian 2 "game affinity" (sekitar baris 810-890), dipanggil tiap 5 detik dari loop sentinel (sekitar baris 377-380)
- **Tingkat Risiko**: [HIGH]
- **Bukti mesin**:
  - Saat BF6 mulai, flight recorder mencatat: `AC_SAFE_MODE_ACTIVE: Game 'bf6.exe' ber-AntiCheat terdeteksi. Menggunakan AC-Safe Mode (zero handle injection ke proses game).`
  - Dua detik kemudian dan seterusnya: `ARBITER ACCESS_DENIED_PROTECTED ... PID 6856 (bf6.exe) ... request_affinity_cpu_affinity. Cooldown 60s.` muncul **205 kali dengan jeda tepat 60,1 detik** selama sesi 204 menit (15 Okt). Di sesi lain 50, 85, dan 36 kali.
- **Dampak Potensial**:
  - `heal_system_drift` tidak punya pengecekan anti-cheat. Tiap 5 detik ia membuka handle ke `bf6.exe` (`psutil.Process(pid).cpu_affinity()`). Karena affinity BF6 (16 thread) tidak sama dengan target (0-13), ia memanggil `request_affinity`, yang ditolak EA Javelin, lalu mencoba lagi setelah cooldown 60 detik habis. Ini berlangsung terus selama game jalan.
  - Ini bertentangan dengan janji "zero handle injection" di mode AC-Safe. Percobaan membuka handle dengan hak ubah ke proses yang dilindungi kernel anti-cheat bisa tercatat oleh anti-cheat. Belum tentu berakibat kick/ban, tapi ini justru pola yang ingin dihindari oleh `ac_policy`.
- **Akar Masalah**: Gerbang tunggal `ac_policy.allow_handle_ops()` dipakai di `dynamic_scheduler` dan di sentinel saat game lock, tapi tidak dipakai di jalur self-heal.
- **Rekomendasi Solusi Teknis**:
  1. Di awal bagian 2 `heal_system_drift`, sebelum `psutil.Process(target_pid)`:
     ```python
     from core import ac_policy, affinity_arbiter
     try:
         tname = psutil.Process(target_pid).name()  # nama saja (QUERY_LIMITED), tanpa affinity
     except Exception:
         tname = ""
     if (not ac_policy.allow_handle_ops(tname, pid=target_pid)) or affinity_arbiter.is_pid_protected(target_pid):
         healed_report["details"].append(f"Game PID {target_pid} AC-protected: heal dilewati")
         # lanjut ke bagian 3 (timer), jangan sentuh proses game
     else:
         ...kode heal affinity yang sekarang...
     ```
     Lebih baik lagi: simpan `is_strict_ac` milik sentinel saat game lock (`self._active_is_ac = is_strict_ac`), lalu teruskan ke `heal_system_drift(...)` supaya tidak perlu membuka handle sama sekali untuk mengambil nama.
  2. Fallback "cari game dari `KNOWN_GAMES_DICT`" juga harus melewati gerbang yang sama.
  3. Test positif: target `bf6.exe` membuat `request_affinity` dan `Process.cpu_affinity` TIDAK pernah dipanggil (mock, hitung panggilan) selama 10 siklus heal. Test negatif: game non-AC (misal `dota2.exe`) dengan affinity melenceng tetap di-heal.

### [R30-02] Proses yang menolak affinity dicoba ulang tiap 60 detik selamanya
- **Area**: Affinity Arbiter / efisiensi
- **Lokasi Kode**: `core/affinity_arbiter.py::is_pid_protected` / `mark_pid_protected` (cooldown 60 detik)
- **Tingkat Risiko**: [MEDIUM]
- **Bukti mesin**: selain BF6, `HD-Player.exe` (BlueStacks) juga ditolak berulang (8 PID berbeda pada 12 Okt). Total 474 event WARN di 4 sesi, semuanya pola 60 detik.
- **Dampak Potensial**: Kerja sia-sia (buka handle, ditolak, catat log) tiap menit per proses, dan flight recorder penuh dengan WARN yang sama sehingga event penting tertimbun.
- **Akar Masalah**: Penolakan `AccessDenied` dari proses yang dilindungi tidak akan berubah selama proses itu hidup, tapi cooldown dibuat 60 detik.
- **Rekomendasi Solusi Teknis**:
  1. Simpan status protected per `(pid, create_time)` sampai proses berakhir. Kalau `create_time` berubah (PID didaur ulang), status direset.
  2. Log `ACCESS_DENIED_PROTECTED` cukup sekali per proses.
  3. Test positif: 10 kali `request_affinity` ke PID yang menolak menghasilkan 1 percobaan handle dan 1 log. Test negatif: PID yang sama dengan `create_time` baru dicoba lagi.

### [R30-03] Lepas FRTC menulis 14 nilai registry driver tanpa backup, walaupun pacer tidak pernah dinyalakan
- **Area**: Frame Pacer (P2) / aturan backup-restore
- **Lokasi Kode**: `core/__init__.py::_hardened_set_amd_hardware_pacing`, jalur "PATH 1: RELEASE" (sekitar baris 906-940); `hkcu_keys_to_snap`
- **Tingkat Risiko**: [MEDIUM]
- **Bukti**:
  - Disassembly `frame_pacer.pyc::set_amd_hardware_pacing(0)`: menulis HKLM `FRTC_Enable=0`, `KMD_EnableChill=0`, `ChillMinFPS=0`, `ChillMaxFPS=0`, `FlipQueueSize=1`, `KMD_EnableFlipQueue=1`, `AntiLag=1`, `KMD_EnableAntiLag=1`, `TurboSync=0`, plus HKCU `Software\AMD\DVR`: `AntiLag=1`, `TurboSync=0`, `FRTC_Enable=0`.
  - Data mesin: `PACER_BACKEND RELEASE_ALL` terjadi setiap game keluar (61 kali di sesi 12 Okt), padahal `pacer_user_enabled=false`.
- **Dampak Potensial**:
  - Jalur lepas selalu memanggil fungsi asli dengan 0 dulu, baru me-restore backup. Kalau pacer tidak pernah dinyalakan, tidak ada backup, jadi tulisan fungsi asli tadi permanen. Di setiap run aplikasi, game pertama yang ditutup memicu tulisan ini (berikutnya ditahan cache `last_cache_key` di fungsi asli).
  - Di mesin Bos nilainya kebetulan sama dengan aslinya, jadi tidak ada perubahan nyata. Di PC lain, ini memaksa Radeon Anti-Lag ON, FlipQueue 1, dan mematikan Chill/FRTC milik user di Adrenalin.
  - HKCU `AntiLag` tidak ada di daftar backup sama sekali, jadi tidak pernah bisa dikembalikan di jalur mana pun.
- **Akar Masalah**: Jalur lepas tidak membedakan "ada yang perlu dilepas" dan "tidak pernah dipasang".
- **Rekomendasi Solusi Teknis**:
  1. Di jalur lepas, cek dulu apakah ada backup tertunda milik wrapper ini (`backup_{nama}_{subkey}` untuk 12 kunci HKLM, atau `backup_HKCU_DVR_{nama}`). Kalau TIDAK ada satu pun, `return {"success": True, "skipped": True, "message": "FRTC tidak pernah dipasang, tidak ada yang dilepas"}` tanpa memanggil fungsi asli.
  2. Tambahkan `AntiLag` ke `hkcu_keys_to_snap` (backup di jalur apply, restore di jalur lepas).
  3. Test positif: settings tanpa backup, lalu lepas, hasilnya nol panggilan `SetValueEx` (mock winreg). Test negatif: apply 117 lalu lepas tetap me-restore ke-12 HKLM + 5 HKCU persis seperti awal, termasuk HKCU `AntiLag`.

### [R30-04] Ada perubahan kode 14 Oktober tanpa laporan, dan belum masuk exe yang dites
- **Area**: Proses / konsistensi build
- **Lokasi**: `core/__init__.py` (Battlefield 6 dari `CCX0_ALL` ke `ALL_THREADS`), `core/ac_policy.py`, `core/dynamic_scheduler.py`, `core/game_art_fetcher.py`, `%APPDATA%\FPSBooster\profiles.json` (backup `profiles.json.bak_20261014_155431`)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: `dist/RadeonBoost.exe` bertanggal 12 Okt 00:36. Hasil tes "normal" dari Bos berlaku untuk build itu, bukan untuk kode sekarang. Build berikutnya akan membawa perubahan yang belum diaudit dan mungkin belum dites.
- **Rekomendasi Solusi Teknis**:
  1. Antigravity membuat `docs/audit/R30/R30_antigravity_report_*.md` yang mencatat SEMUA perubahan 14 Okt (file, alasan, test), termasuk diff `profiles.json`.
  2. Jalankan `python tests/run_all_tests.py`, lalu build ulang SEKALI setelah R30 selesai, supaya kode dan exe sama lagi.
  3. Catatan: perubahan BF6 ke `ALL_THREADS` tidak berpengaruh di mesin, karena affinity BF6 memang ditolak anti-cheat (lihat R30-01). Tidak perlu dibalik, tapi deskripsi profil "14-Thread ... Cores 0-13" tidak pernah benar-benar terjadi untuk BF6. Ubah deskripsinya supaya jujur (misal "AC-Safe: penjadwalan diserahkan ke Windows").

### [R30-05] Profil Roblox sekarang mematikan `RobloxPlayerInstaller.exe` dan `RobloxCrashHandler.exe` saat Boost
- **Area**: Profil game / keamanan anti-cheat
- **Lokasi**: `%APPDATA%\FPSBooster\profiles.json` profil Roblox, `extra_kill_targets` (diubah 14 Okt), dieksekusi oleh `main_window.pyc::BoostWorker._do_boost`
- **Tingkat Risiko**: [MEDIUM] (perlu konfirmasi Bos)
- **Dampak Potensial**:
  - Mematikan `RobloxPlayerInstaller.exe` saat Roblox sedang update bisa merusak instalasi (Roblox gagal dibuka sampai di-install ulang).
  - `RobloxCrashHandler.exe` adalah bagian dari klien yang dilindungi Hyperion. Mematikannya dari luar menambah risiko terdeteksi dan menghilangkan laporan crash.
  - Ini perubahan perilaku baru yang belum ada di audit mana pun.
- **Rekomendasi Solusi Teknis**:
  1. Hapus `RobloxPlayerInstaller.exe` dari daftar. Jangan pernah mematikan installer/updater game apa pun.
  2. `RobloxCrashHandler.exe`: hapus juga, kecuali Bos sendiri yang memintanya dan sudah paham risikonya.
  3. Tambahkan pengaman di `BoostWorker` (lewat wrapper): nama yang mengandung `installer`, `updater`, `setup`, `crashhandler`, atau milik daftar `ac_policy` ditolak dari `extra_kill_targets`. Test positif/negatif untuk kedua jenis nama.

### [R30-06] Self-heal mem-pin service BlueStacks (`BstkSVC.exe`) seolah-olah game
- **Area**: Sentinel
- **Lokasi Kode**: `heal_system_drift`, fallback pencarian `KNOWN_GAMES_DICT` (sekitar baris 828-836)
- **Tingkat Risiko**: [LOW]
- **Bukti**: `GAME_AFFINITY_DRIFT_HEALED: Game PID 1032 (BstkSVC.exe) affinity drifted. Auto-repinned to CCX0 cores [0-7]` (7 kali, 12 Okt).
- **Rekomendasi**: Fallback hanya untuk proses yang punya jendela foreground atau yang sudah tercatat sebagai game aktif oleh sentinel. Kecualikan nama berakhiran `svc.exe` / `service.exe`. Test: `BstkSVC.exe` tidak pernah dipilih; `HD-Player.exe` aktif tetap dipilih.

### [R30-07] Lepas pacer dipanggil dua kali setiap game keluar
- **Area**: Frame Pacer / efisiensi
- **Bukti**: `RELEASE_ALL` selalu muncul berpasangan dalam jeda kurang dari 2 detik (30 pasang pada 12 Okt).
- **Tingkat Risiko**: [LOW]
- **Rekomendasi**: Di `pacer_backend.release_all`, kalau `_CURRENT_DECISION` sudah kosong (`target_fps == 0` dan `engine` netral) dan RTSS tidak aktif, langsung return tanpa memanggil `_frtc_off()` lagi. Test: dua kali `release_all` beruntun hanya menyentuh backend sekali.

### [R30-08] Ikon `shield-off` belum ada
- **Bukti**: `ICON_MISSING: Lucide icon 'shield-off' not found` di keempat sesi (fitur R25 berhasil menangkapnya).
- **Tingkat Risiko**: [LOW]
- **Rekomendasi**: Tambah ke `LUCIDE_PATHS`:
  `"shield-off": '<path d="m2 2 20 20"/><path d="M5 5a1 1 0 0 0-1 1v7c0 5 3.5 7.5 7.67 8.94a1 1 0 0 0 .67.01c2.35-.82 4.48-1.97 5.86-3.71"/><path d="M9.309 3.652A12.252 12.252 0 0 0 11.24 2.28a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1v7a9.784 9.784 0 0 1-.08 1.264"/>'`

### [R30-09] Cek status game di thread UI kadang 17-34 ms
- **Bukti**: `UI_PERF GAME_CHECK_SLOW: MainWindow._check_game_running_status took 33.61ms (>16ms)`, 1-2 kali per sesi.
- **Tingkat Risiko**: [LOW]
- **Dampak**: UI aplikasi bisa tersendat sesaat. Tidak berpengaruh ke game, karena game jalan di proses sendiri.
- **Rekomendasi**: Tidak perlu diubah sekarang. Kalau mau, pindahkan pemindaian proses di fungsi itu ke `PacerDispatcher` atau `QThreadPool`, lalu kirim hasilnya lewat signal.

### Catatan (bukan bug Boost Radeon)
- Pada 14 Okt 21:10 dan sesudahnya, `Sokara_RNNoise_Pro.exe` muncul dengan PID baru sekitar 22 kali dalam waktu singkat, artinya aplikasi RNNoise restart berulang. Boost Radeon menangani ini dengan benar (mem-pin tiap instance baru ke core 14-15), tapi pesannya keliru menyebut "affinity reset by OS". Kalau Bos tidak sengaja me-restart RNNoise sebanyak itu, cek aplikasi RNNoise secara terpisah.
- Warning `QFont::setPointSize (-1)` sekali per start berasal dari internal Qt dan tidak berefek.

---

## 2. Yang sudah terbukti baik di mesin

| Hal | Bukti |
|---|---|
| Stabilitas | 0 crash dalam sekitar 5 hari pemakaian, termasuk sesi BF6 204 menit |
| Exit bersih | Semua sesi `dirty:false` |
| R29 restore FRTC | 16 `REGISTRY_RESTORED` pada 12 Okt; backup FRTC kosong setelahnya |
| OPT-01 settings | 557 kunci (sebelumnya 884), tidak ada nilai `null` |
| OPT-02 flight recorder | 4 dump otomatis, dan itulah yang membuat audit ini mungkin |
| Sesi < 1 menit | Tidak ada lagi sesi launcher yang tersimpan sejak 12 Okt |

---

## 3. Checklist untuk Antigravity

- [ ] R30-01 Gerbang AC di `heal_system_drift` (termasuk fallback) + test
- [ ] R30-02 Status protected per proses (pid + create_time), log sekali + test
- [ ] R30-03 Lepas FRTC dilewati kalau tidak ada backup + HKCU `AntiLag` di daftar backup + test
- [ ] R30-04 Laporan untuk semua perubahan 14 Okt + deskripsi profil BF6 yang jujur
- [ ] R30-05 Bersihkan `extra_kill_targets` Roblox + pengaman nama installer/crashhandler/AC (TUNGGU konfirmasi Bos untuk CrashHandler)
- [ ] R30-06 s/d R30-08
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` SEKALI. Cek mtime `settings.json` di APPDATA tidak berubah saat build
- [ ] Laporan: `docs/audit/R30/R30_antigravity_report_audit-pemakaian-nyata.md`, tanpa emoji

## 4. Uji mesin Bos setelah build R30

1. Main BF6 minimal 15 menit seperti biasa, lalu exit lewat tray.
2. Kirim `logs/flight_recorder_*.json` terbaru.
3. Yang Claude cek: tidak ada lagi `ACCESS_DENIED_PROTECTED` berulang untuk `bf6.exe`, dan `RELEASE_ALL` tidak lagi berpasangan.
