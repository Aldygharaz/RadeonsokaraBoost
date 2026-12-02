# R31 - Verifikasi R30

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R31/R31_claude_fix_verifikasi-r30.md`
Basis: kode setelah `docs/audit/R30/R30_antigravity_report_audit-pemakaian-nyata.md` (build `dist/RadeonBoost.exe` 2026-10-16 18:04), di-diff terhadap salinan sebelum R30.
Metode: diff `.py` + data mesin. Test suite TIDAK dijalankan oleh Claude; angka 733 PASS adalah klaim Antigravity.
Catatan mesin: build 18:04 belum pernah dijalankan (dump flight recorder terakhir 17:26). `settings.json` di APPDATA tidak berubah saat build, jadi R29-02 terbukti bekerja.

---

## 1. Hasil Verifikasi R30

| Item | Status Claude | Catatan |
|---|---|---|
| R30-01 Gerbang AC di self-heal | [PASS] | `allow_handle_ops`/`is_pid_protected` dicek SEBELUM `cpu_affinity()` dan `request_affinity`; fallback `KNOWN_GAMES_DICT` juga lewat gerbang. Untuk `bf6.exe` tidak ada lagi percobaan ubah affinity. Ada sisa kecil, lihat R31-02 |
| R30-02 Protected seumur proses | [PASS] | Kunci `(pid, create_time)`, deteksi PID daur ulang, log sekali per proses. `_ARBITER_LOCK` adalah `RLock`, jadi pemanggilan bersarang aman |
| R30-03 Lepas FRTC tanpa backup | [PASS] | Fungsi asli tidak dipanggil kalau tidak ada backup tertunda; HKCU `AntiLag` masuk daftar backup |
| R30-04 Deskripsi BF6 | [PASS] | Deskripsi jujur di kode dan `profiles.json` |
| R30-05 Kill target Roblox | [PASS] | Kosong di `profiles.json` (backup `profiles.json.bak_r30`) + filter di 3 tempat. Catatan: `RobloxCrashHandler.exe` ikut dihapus tanpa menunggu konfirmasi Bos. Ini default yang aman; kalau Bos memang mau mematikannya, Bos bisa menambahkannya lagi lewat dialog profil (filter baru akan menolaknya, jadi perlu keputusan sadar) |
| R30-06 Kecualikan service | [PASS] | `*svc.exe` / `*service.exe` dilewati |
| R30-07 Dedup `release_all` | [FAIL] | Lihat R31-01 |
| R30-08 Ikon `shield-off` | [PASS] | |
| R30-09 | [PASS, catatan] | Tidak perlu diubah, tapi laporan Antigravity salah menyebut isinya ("glitch chart sesi singkat"). R30-09 sebenarnya tentang `UI_PERF GAME_CHECK_SLOW` (cek status game di thread UI 17-34 ms) |

---

## 2. Temuan

### [R31-01] Dedup `release_all` membuat Doctor melaporkan "FRTC dan RTSS sudah dinolkan" padahal tidak melakukan apa-apa
- **Area**: Frame Pacer (P2) + Smart Diagnosis/Doctor (P4)
- **Lokasi Kode**: `core/pacer_backend.py::release_all` (blok R30-07, sekitar baris 375-393); pemanggil `core/sokara_doctor.py::repair_dual_limiter` (sekitar baris 1624-1633)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Dedup keluar lebih awal kalau `_CURRENT_DECISION` masih kosong (`engine == "none"`, `target_fps == 0`) dan RTSS tidak jalan. Kondisi ini SELALU benar di proses yang baru start, karena decision hanya ada di memori.
  - Skenario nyata: aplikasi crash atau di-kill saat FRTC aktif. Registry driver masih ter-cap dan backup masih tertunda. Bos menjalankan Doctor `--repair` (proses baru), dan `repair_dual_limiter` memanggil `release_all()`. Hasilnya `skipped_duplicate`, lalu Doctor melaporkan `success: True, "Released all limiter state (AMD FRTC and RTSS zeroed)"`, padahal cap driver masih tertinggal.
  - Di aplikasi utama, jalur lepas lewat `disable_frame_pacing` tidak terkena (fungsi asli memanggil `set_amd_hardware_pacing(0)` langsung). Jadi yang terdampak terutama Doctor dan semua pemanggil `release_all()` pertama setelah start.
  - Sejak R30-03, pembungkus FRTC sudah tidak menulis apa pun kalau tidak ada backup. Jadi manfaat dedup ini hanya menghemat satu log dan satu panggilan `release_limit` RTSS yang murah.
- **Akar Masalah**: "Sudah dilepas" ditentukan dari state memori proses, bukan dari state sistem (backup tertunda / RTSS).
- **Rekomendasi Solusi Teknis**:
  1. Tambahkan helper `has_pending_frtc_backup()` di `core/__init__.py` (pakai ulang logika `has_pending_backup` dari R30-03) dan ekspos ke `pacer_backend`.
  2. Syarat dedup menjadi: decision kosong DAN RTSS tidak jalan DAN `not has_pending_frtc_backup()`.
  3. Tambah parameter `release_all(game_exe="", force=False)`. `force=True` melewati dedup. `repair_dual_limiter` dan rollback memakai `force=True`.
  4. Test positif: proses baru + backup FRTC tertunda, lalu `release_all()`, hasilnya fungsi lepas FRTC terpanggil dan backup kosong. Test negatif: proses baru tanpa backup dan tanpa RTSS, `release_all()` dua kali, backend tidak tersentuh dan hasilnya `skipped_duplicate`. Test Doctor: `repair_dual_limiter()` dengan backup tertunda tidak boleh lagi melaporkan sukses tanpa ada restore.

### [R31-02] Self-heal masih membuka handle "baca" ke proses game anti-cheat tiap 5 detik
- **Area**: Anti-cheat safety
- **Lokasi Kode**: `core/realtime_game_sentinel.py::heal_system_drift` (`tname = psutil.Process(target_pid).name()`); `core/affinity_arbiter.py::is_pid_protected` (sekarang memanggil `psutil.Process(pid).create_time()` untuk setiap PID yang tercatat protected)
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Untuk mengambil nama proses, `psutil.Process(pid)` membuka handle `PROCESS_QUERY_LIMITED_INFORMATION` ke `bf6.exe` tiap 5 detik. Hak ini sangat terbatas dan umum dipakai Task Manager, jadi risikonya jauh lebih kecil dari sebelum R30. Tapi ini tetap belum sesuai pesan "zero handle injection", dan sebenarnya tidak perlu karena sentinel sudah tahu nama dan status AC game itu sejak game lock.
- **Rekomendasi Solusi Teknis**:
  1. Saat game lock, simpan `self._active_is_ac = is_strict_ac` dan `self.active_proc_name`. `RealtimeGameSentinel.heal_system_drift()` meneruskan keduanya ke fungsi modul (`heal_system_drift(..., active_is_ac=..., active_name=...)`).
  2. Di bagian 2, kalau `active_is_ac` True: lewati seluruh blok game TANPA `psutil.Process(...)`. Kalau nama sudah diketahui, pakai nama itu dan jangan buka handle.
  3. Di gerbang, urutkan cek berbasis nama (`allow_handle_ops`, tanpa handle) SEBELUM `is_pid_protected` (yang sekarang membuka handle untuk `create_time`).
  4. Test: dengan `active_is_ac=True`, `psutil.Process` tidak dipanggil sama sekali untuk PID game selama 10 siklus heal (mock dan hitung). Test negatif: game non-AC tetap di-heal seperti biasa.

### [R31-03] Laporan R30 kurang lengkap soal perubahan 14 Oktober
- **Area**: Proses
- **Tingkat Risiko**: [LOW]
- **Dampak**: R30-04 meminta SEMUA perubahan 14 Okt dicatat. Laporan hanya menulis bahwa `ac_policy.py`, `dynamic_scheduler.py`, dan `game_art_fetcher.py` "diintegrasikan", tanpa menyebut apa yang berubah di masing-masing file. Tanpa itu, perubahan tersebut tetap tidak teraudit.
- **Rekomendasi**: Tambahkan ke laporan R31 ringkasan diff ketiga file (fungsi yang berubah + alasan). Kalau tidak ada salinan lama, bandingkan dengan `old usang/` atau arsip build `dist/archive/RadeonBoost_pre_round28.exe` (isi PYZ), lalu tulis apa yang ditemukan.

---

## 3. Penilaian

R30 dikerjakan dengan baik. Temuan HIGH (sentuhan ke proses anti-cheat) tertutup, log tidak lagi dibanjiri, dan registry driver tidak lagi ditulis tanpa backup. Sisa satu MEDIUM (R31-01) yang muncul dari perbaikan R30-07 sendiri, dan perbaikannya kecil.

## 4. Checklist untuk Antigravity

- [ ] R31-01 Syarat dedup + `force=True` untuk Doctor/rollback + test positif/negatif/Doctor
- [ ] R31-02 Self-heal pakai nama/status AC dari sentinel, tanpa `psutil.Process` untuk game AC + test hitung panggilan
- [ ] R31-03 Lengkapi catatan perubahan 14 Okt
- [ ] Koreksi deskripsi R30-09 di laporan dan STATUS_TEMUAN
- [ ] `python tests/run_all_tests.py` hijau, build ulang SEKALI, cek `settings.json` APPDATA tidak berubah saat build
- [ ] Laporan: `docs/audit/R31/R31_antigravity_report_verifikasi-r30.md`, tanpa emoji

## 5. Uji mesin Bos (build setelah R31)

1. Main BF6 sekitar 15 menit, lalu exit lewat tray.
2. Kirim `logs/flight_recorder_*.json` terbaru.
3. Yang Claude cek: nol `ACCESS_DENIED_PROTECTED` untuk `bf6.exe`, dan `RELEASE_ALL` tidak lagi berpasangan.
