# R17 - Claude Bug Hunt Round 2 (Verifikasi R16 + Temuan Baru)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R17/R17_claude_fix_round2-hunt.md`
Basis: kode setelah R16 + rapihin folder (`old usang/pyc_tergantikan/` sudah terpisah)

Aturan mutlak tetap berlaku: tanpa bcdedit, Zero Deletion (pindah / `os.replace` / `.bak`), Zero Unicode Emoji, registry wajib backup-verify-restore exact, core 14/15 Audio Sanctuary, affinity hanya lewat `core/affinity_arbiter.py`, subprocess hanya lewat `core/safe_exec.py`, setiap fix wajib regression test positif + negatif, baseline `python tests/run_all_tests.py` harus tetap hijau.

---

## 0. Ringkasan Verifikasi R16

| Item R16 | Status Claude | Catatan |
|---|---|---|
| Super Boost ditolak saat game aktif | [PASS] | Toast + event `SUPER_BOOST_REFUSED_GAME_ACTIVE` ada |
| Diagnosis Wizard defer saat game aktif | [PASS] | `fix_completed(success, fail, skipped)`, rollback lewat `DiagnosisRollbackWorker` |
| Wizard `cleanup()` tidak orphan QThread | [PASS] | stop/quit/`wait(5000)`, fallback `deleteLater` |
| GPU clock lock dicabut dari hot pacing | [PASS sebagian] | Masih dipanggil sentinel saat game terdeteksi (R17-04) |
| Telemetri GPU di-.py-kan | [FAIL] | VRAM jadi angka karangan (R17-02), suhu None bikin Mini HUD crash (R17-01) |
| `memory_policy` manual active games | [FAIL] | Key `id(name)` bikin status "game aktif" bisa nyangkut selamanya (R17-03) |
| AC exclusion profile RTSS | [PASS sebagian] | Cuma nama exe exact, efek `EnableHooking=0` per profil belum dibuktikan (R17-05) |
| `STATUS_TEMUAN.md` | [FAIL] | Label VERIFIED dipakai untuk hal yang cuma lulus unit test (R17-06) |

Urutan kerja yang disarankan: R17-01, R17-02, R17-03 dulu (ini yang kerasa langsung di dashboard), lalu sisanya.

---

## 1. Temuan

### [R17-01] Mini HUD crash setiap tick karena `gpu_temp_c` = None
- **Area**: UI / Mini HUD / Telemetri
- **Lokasi Kode**: `ui/mini_overlay.pyc` -> `MiniHudOverlay.update_telemetry` (format `f"{gpu_temp:.0f}C | {vram_used:.1f}GB VRAM)"`), dipanggil dari `ui/__init__.py` `_optimized_on_telemetry_updated` (sekitar baris 964, tanpa try/except). Sumber None: `core/gpu_telemetry.py` `_query_real_hardware_gpu_temp()` selalu `None`, lalu `core/__init__.py` `_cached_snapshot` menormalkan suhu non-numerik ke `None`.
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Selama Mini HUD tampil, setiap tick telemetri melempar `TypeError: unsupported format string passed to NoneType.__format__`.
  - `sys.excepthook` -> `dump_blackbox_crash` jalan tiap detik: `crash.log` dan file blackbox JSON numpuk terus (disk I/O saat main game = potensi stutter, dan log jadi tidak berguna).
  - Sisa slot `_optimized_on_telemetry_updated` setelah baris itu tidak dieksekusi (tooltip tray, dll. berhenti update).
  - Catatan: `data.get("gpu_temp_c", 45.0)` tidak menolong karena key-nya ADA dengan nilai None.
- **Akar Masalah**: Kontrak data berubah (suhu boleh None) tapi konsumen lama di `.pyc` masih asumsi float. Gauge (`ui/gauges.pyc set_value`) sudah aman terhadap None, Mini HUD belum.
- **Rekomendasi Solusi Teknis**:
  1. Jangan patch `.pyc`. Di `ui/__init__.py`, bungkus pemanggilan Mini HUD dengan sanitizer:
     ```python
     def _hud_safe_payload(data: dict) -> dict:
         out = dict(data)
         for k in ("gpu_temp_c", "vram_used_gb", "vram_used_mb", "gpu_percent", "cpu_percent", "fps"):
             v = out.get(k)
             if not isinstance(v, (int, float)):
                 out[k] = 0.0
         return out
     ```
     lalu `self.mini_hud.update_telemetry(_hud_safe_payload(data))` di dalam `try/except Exception` yang log sekali per jenis error (rate-limit, bukan tiap tick) dan TIDAK memanggil `dump_blackbox_crash`.
  2. Lebih baik lagi: monkey-patch `MiniHudOverlay.update_telemetry` di `ui/__init__.py` supaya teks suhu tampil `N/A` kalau None (bukan `0C`, karena 0C menyesatkan).
  3. Tambah rate-limit di `dump_blackbox_crash`: exception dengan signature (tipe + file + baris) yang sama maksimal 1 dump per 60 detik; selebihnya cuma counter. Rotasi file pakai `os.replace`, bukan hapus.
  4. Regression test:
     - Positif: `update_telemetry` dengan `gpu_temp_c=None` -> tidak raise, label mengandung `N/A`.
     - Positif: dengan `gpu_temp_c=62.0` -> label `62C`.
     - Negatif: 10 exception identik dalam 5 detik -> hanya 1 file dump yang tercipta.

### [R17-02] VRAM terpakai sekarang angka karangan, bukan pembacaan nyata
- **Area**: Telemetri GPU
- **Lokasi Kode**: `core/gpu_telemetry.py`, `NativeGpuSampler` -> `vram_used_mb = round(total_vram * (gpu_percent/100.0*0.4 + 0.1), 1)` dengan `total_vram = self.cached_total_vram_mb or 12272.0`
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Dashboard, Mini HUD, dan keputusan apa pun yang baca VRAM (purge, warning VRAM penuh) memakai angka palsu yang cuma turunan dari GPU%.
  - Contoh nyata: game idle di menu dengan VRAM 10 GB terisi akan tampil sekitar 1,5 GB. Warning VRAM tidak akan pernah benar.
  - Ini regresi: `.pyc` lama (sekarang di `old usang/pyc_tergantikan/core/gpu_telemetry.pyc`) membaca counter PDH `\GPU Adapter Memory(*)\Dedicated Usage`.
  - Melanggar prinsip evidence-based dari direktif (data yang ditampilkan harus hasil ukur).
- **Akar Masalah**: Saat port `.pyc` -> `.py`, pembacaan counter VRAM diganti placeholder heuristik dan tidak dikembalikan.
- **Rekomendasi Solusi Teknis**:
  1. Kembalikan PDH counter `\GPU Adapter Memory(*)\Dedicated Usage`, filter instance berdasarkan LUID adapter dGPU yang sama dengan yang dipilih `_detect_gpu_info` (lihat R17-08). Jumlahkan per LUID, konversi byte -> MB.
  2. Kalau counter gagal dibuka, kembalikan `None` (bukan angka tebakan) dan UI tampilkan `N/A`. Field tambahan `vram_source: "pdh" | "unavailable"` di snapshot.
  3. Hapus total hardcoded `12272.0`; total diambil dari `HardwareInformation.qwMemorySize` (registry class adapter) atau DXGI `DedicatedVideoMemory`; kalau tidak dapat, `None`.
  4. Regression test:
     - Positif: mock PDH mengembalikan 8_589_934_592 byte -> `vram_used_mb == 8192.0`, `vram_source == "pdh"`.
     - Negatif: mock PDH raise -> `vram_used_mb is None`, tidak ada angka hasil rumus GPU%.
     - Negatif: grep test memastikan tidak ada lagi ekspresi `gpu_percent/100.0*0.4` di `core/gpu_telemetry.py`.

### [R17-03] `memory_policy` bisa menganggap game aktif selamanya
- **Area**: Memory policy / guard game aktif
- **Lokasi Kode**: `core/memory_policy.py` `mark_game_active(name, pid=0)` dan `is_game_actively_running()`. Dipanggil dari `ui/__init__.py:1564` (mark active, tanpa pid) dan `:1600` (mark exited, by name).
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Kalau pid=0, key-nya `id(name)` (integer besar, biasanya > 1.000.000), jadi cek `psutil.pid_exists` dilewati dan entri dianggap hidup terus.
  - Kalau `mark_game_exited` tidak terpanggil (game crash, game ditutup dari luar, nama beda kapitalisasi / alias profil vs nama exe), status "game aktif" nyangkut sampai app restart.
  - Efek berantai: purge memori selalu diblok, Super Boost selalu ditolak, Diagnosis Wizard selalu defer semua task. Dari sisi user kelihatan seperti "fitur rusak".
  - `id(name)` juga tidak stabil: string yang sama dari sumber berbeda bisa punya `id` beda, jadi satu game bisa tercatat dua kali.
  - Dict `_MANUAL_ACTIVE_GAMES` diakses dari GUI thread dan worker thread tanpa lock.
- **Akar Masalah**: Mencampur dua jenis key (pid dan id objek) dalam satu dict, ditambah tidak ada TTL atau verifikasi proses untuk entri tanpa pid.
- **Rekomendasi Solusi Teknis**:
  1. Pisahkan struktur: `_ACTIVE_BY_PID: dict[int, str]` dan `_ACTIVE_BY_NAME: dict[str, float]` (nama exe lowercase -> timestamp), keduanya dijaga `threading.Lock`.
  2. Entri by-name diverifikasi tiap pemanggilan: cari proses dengan `name().lower()` sama lewat `psutil.process_iter(["name"])` (dicache 2 detik supaya murah). Kalau tidak ketemu selama > 15 detik setelah ditandai (grace untuk launcher), entri dibuang dan event `GAME_ACTIVE_STALE_CLEARED` dicatat ke flight_recorder.
  3. `mark_game_exited(name)` normalisasi ke lowercase exe; terima juga nama profil dengan memetakan lewat profil game.
  4. Di `ui/__init__.py` saat launch: begitu sentinel menemukan pid game, panggil `mark_game_active(name, pid=real_pid)` agar pakai jalur pid.
  5. Regression test:
     - Positif: `mark_game_active("game.exe")` tanpa proses hidup -> setelah grace lewat, `is_game_actively_running()` False.
     - Positif: pid hidup -> True; pid mati -> False dan entri hilang.
     - Negatif: `mark_game_exited("GAME.EXE")` membersihkan entri `game.exe`.
     - Negatif: 2 thread memanggil mark/is bersamaan 10.000 kali -> tidak ada `RuntimeError: dictionary changed size during iteration`.

### [R17-04] Sentinel masih menulis PowerPlay `PP_*` di tengah sesi game
- **Area**: GPU / AMD driver / Registry
- **Lokasi Kode**: `core/realtime_game_sentinel.py:679` -> `apply_gpu_clock_floor_lock(source="sentinel")`; `core/gpu_clock_lock.py` menulis `PP_DisableD3Cold`, `PP_DisablePowerGating`, `PP_MinGfxClkFreq`, `PP_SclkDeepSleepDisable`.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Kunci `PP_*` dibaca driver saat init. Menulisnya saat game baru mulai tidak berefek untuk sesi itu, tapi berefek di boot / reset driver berikutnya, jadi efeknya "tertunda" dan membingungkan (klaim "clock floor locked" di UI tidak benar).
  - `PP_DisablePowerGating` + `PP_SclkDeepSleepDisable` permanen bikin idle power dan suhu naik, dan bisa bentrok dengan Adrenaline Tuning (Adrenaline bisa reset atau menimpa).
  - Kalau app crash sebelum restore, nilai tertinggal sampai WAL recovery berjalan.
- **Akar Masalah**: R16 mencabut panggilan dari hot pacing, tapi jalur sentinel terlewat.
- **Rekomendasi Solusi Teknis**:
  1. Cabut panggilan di sentinel. Fitur GPU clock lock hanya boleh dipicu manual dari dashboard dengan dialog yang menjelaskan "berlaku setelah restart driver/PC".
  2. Tambah flag di settings `gpu_clock_floor_mode: "off" | "manual"` dengan default `off`.
  3. Pertahankan alur backup-verify-restore yang sudah ada; `DeleteValue` hanya kalau nilai asal `NOT_PRESENT`.
  4. Regression test:
     - Positif: simulasi deteksi game oleh sentinel -> `apply_gpu_clock_floor_lock` tidak terpanggil (mock assert_not_called).
     - Negatif: mode `manual` + aksi tombol -> terpanggil sekali, backup tercatat di `backup_*`.

### [R17-05] AC exclusion profile RTSS cuma menutup nama exe yang persis
- **Area**: Frame pacer / RTSS / Anti-cheat
- **Lokasi Kode**: `core/rtss_pacer_engine.py` `ensure_ac_exclusion_profiles()` -> loop `ac_policy.STRICT_AC_EXECUTABLES`; `core/ac_policy.py` deteksi via regex dan marker direktori.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Game yang dikenali anti-cheat lewat regex atau marker folder (misalnya folder `EasyAntiCheat`, `BattlEye`) dirouting ke AMD FRTC oleh `pacer_backend`, tapi RTSS tetap bisa hook karena tidak ada `{exe}.cfg` untuk mereka. Risiko: crash game atau kick anti-cheat.
  - Belum ada bukti bahwa RTSS versi terpasang menghormati `[Hooking] EnableHooking=0` di profil per-exe (yang pasti didukung adalah fitur "Application detection level: None" per profil).
- **Akar Masalah**: Sumber daftar exe untuk profile berbeda dengan sumber keputusan routing.
- **Rekomendasi Solusi Teknis**:
  1. Satukan sumber: saat `pacer_backend` memutuskan rute AMD karena `ac_policy`, panggil `ensure_ac_exclusion_profile(exe_name)` untuk exe yang SEDANG berjalan (dari pid), bukan cuma daftar statis.
  2. Cara paling aman dan pasti didukung: buat profil per-exe lewat UI RTSS sekali secara manual (Application detection level = None), lalu bandingkan isi `.cfg` yang dihasilkan RTSS dengan yang ditulis app. Pakai kunci persis hasil perbandingan itu di `patch_profile_file`, lalu panggil `UpdateProfiles`. Backup file profil lama via `.bak` sebelum ditimpa.
  3. Bukti mesin (wajib sebelum label VERIFIED): jalankan satu game EAC, cek di RTSS bahwa OSD tidak muncul dan `RTSSHooks64.dll` tidak termuat di proses game (Process Explorer / `tasklist /m RTSSHooks64.dll`). Simpan hasil di `docs/pengukuran/`.
  4. Regression test:
     - Positif: exe `foo.exe` di folder dengan marker `EasyAntiCheat` -> file `Profiles\foo.exe.cfg` tercipta dengan hooking off.
     - Negatif: exe biasa tanpa marker -> tidak ada profil baru.

### [R17-06] `STATUS_TEMUAN.md` memakai label VERIFIED untuk hal yang belum diuji di mesin
- **Area**: Dokumentasi / proses audit
- **Lokasi Kode**: `docs/audit/STATUS_TEMUAN.md`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - R10-04 (efektivitas AMD FRTC di mesin) ditandai VERIFIED padahal hanya unit test dengan mock. Kunci registry FRTC sendiri belum terbukti dibaca driver.
  - Dokumen menyebut `core/frtc_engine.py` dan `core/settings_store.py` yang tidak ada sebagai `.py` (hanya `.pyc`), jadi referensi bukti tidak bisa dicek.
  - Risiko: Bos dan auditor berikutnya mengira fitur sudah terbukti jalan, padahal belum.
- **Akar Masalah**: Tidak ada definisi status yang membedakan lulus unit test vs terbukti di hardware.
- **Rekomendasi Solusi Teknis**:
  1. Pakai 4 status saja:
     - `OPEN`: belum dikerjakan
     - `FIXED-UNIT`: kode diubah + regression test lulus
     - `VERIFIED-MACHINE`: ada bukti ukur di Ryzen 7 3700X + RX 6700 XT (log, screenshot, CapFrameX/PresentMon CSV) yang ditaruh di `docs/pengukuran/`
     - `WONTFIX`: dengan alasan
  2. Setiap baris VERIFIED-MACHINE wajib punya kolom `Bukti` berisi path file di `docs/pengukuran/`.
  3. Turunkan ke `FIXED-UNIT` sekarang: R10-04, R16 item telemetri GPU, R16 item AC profile, dan semua item yang buktinya hanya `run_all_tests.py`.
  4. Perbaiki path file: tulis `core/frtc_engine.pyc` / `core/settings_store.pyc` apa adanya, atau path modul patch di `core/__init__.py`.
  5. Tambah item R17-01 sampai R17-11 dengan status `OPEN`.

### [R17-07] Suhu GPU permanen N/A, thermal shield mati, dan hack `_NullTemp` rapuh
- **Area**: Telemetri GPU / proteksi termal
- **Lokasi Kode**: `core/gpu_telemetry.py` `_query_real_hardware_gpu_temp()` (stub return None) dan sentinel `_NullTemp` yang dipilih dengan inspeksi nama frame pemanggil `get_live_telemetry_snapshot`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Semua warning / throttle berbasis suhu GPU tidak pernah aktif.
  - Inspeksi frame (`sys._getframe` / `inspect.stack`) mahal kalau dipanggil tiap tick, dan langsung salah kalau fungsi pemanggil di-rename atau dibungkus decorator.
- **Akar Masalah**: ADLX belum diimplementasi; solusi sementara memakai trik berbasis nama fungsi.
- **Rekomendasi Solusi Teknis**:
  1. Hapus logika `_NullTemp` + inspeksi frame. Kontrak tunggal: suhu `float | None`, semua konsumen wajib tahan None (lihat R17-01).
  2. Sumber suhu GPU yang layak: ADLX (`amdadlx64.dll`, ikut terpasang dengan driver Adrenaline) lewat binding yang dibuat terpisah dan diuji di mesin. Jangan pakai WMI `MSAcpi_ThermalZoneTemperature` sebagai pengganti karena itu bukan suhu GPU. Selama ADLX belum ada, None dan UI tampilkan `N/A` dengan tooltip "Suhu GPU belum didukung".
  3. Thermal shield ditandai nonaktif secara eksplisit di UI selama sumber suhu None, jangan diam-diam.
  4. Regression test:
     - Positif: `get_live_telemetry_snapshot()["gpu_temp_c"] is None` tanpa sumber -> thermal shield status `unavailable`.
     - Negatif: rename fungsi pemanggil (test membungkus lewat wrapper) -> hasil tetap sama.

### [R17-08] Deteksi adapter bisa memilih iGPU, dan total VRAM di-hardcode
- **Area**: Telemetri GPU
- **Lokasi Kode**: `core/gpu_telemetry.py` `_detect_gpu_info` (ambil `DriverDesc` pertama yang cocok Radeon/AMD/NVIDIA/GeForce/Intel), fallback `12272.0`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Di mesin Bos aman (3700X tidak punya iGPU), tapi di PC lain dengan iGPU Intel/AMD atau setelah kartu ganti, angka utilisasi dan VRAM bisa dari adapter yang salah. 12272 MB hanya benar untuk RX 6700 XT.
- **Akar Masalah**: Urutan enumerasi registry tidak menjamin dGPU duluan.
- **Rekomendasi Solusi Teknis**:
  1. Pilih adapter dengan `HardwareInformation.qwMemorySize` terbesar (dedicated VRAM), atau lewat DXGI `EnumAdapters1` dengan `DedicatedVideoMemory` terbesar dan bukan software adapter.
  2. Simpan LUID adapter terpilih dan pakai untuk filter instance PDH (dipakai juga di R17-02).
  3. Regression test: mock dua adapter (Intel UHD 128 MB, Radeon 12 GB) -> Radeon terpilih; mock tanpa adapter -> `None`, tidak ada angka 12272.

### [R17-09] `wait_for_recovery_done(timeout=5.0)` di `gpu_clock_lock` bisa membekukan GUI
- **Area**: Threading / UI responsiveness
- **Lokasi Kode**: `core/gpu_clock_lock.py` -> `session_journal.wait_for_recovery_done(timeout=5.0)`
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Kalau dipicu dari tombol dashboard (GUI thread) saat WAL recovery belum selesai, UI freeze sampai 5 detik ("Not Responding").
- **Akar Masalah**: Wait sinkron dipanggil tanpa memastikan konteks thread.
- **Rekomendasi Solusi Teknis**:
  1. Kalau `QThread.currentThread()` adalah thread GUI: jangan tunggu; cek `RECOVERY_DONE_EVENT.is_set()`, kalau belum, tolak dengan toast "Pemulihan sesi belum selesai, coba lagi sebentar" dan return.
  2. Atau jalankan seluruh apply di worker QThread dan lapor hasil via signal.
  3. Regression test: dari thread utama dengan event belum set -> return < 50 ms dan status `deferred_recovery`; dari worker -> menunggu sampai event set.

### [R17-10] Launch game: fallback ke Popen elevated, dan teks "CCX0 Locked" masih muncul
- **Area**: UI / launch game / Windows UAC
- **Lokasi Kode**: `ui/__init__.py` sekitar baris 600-700 (urutan URI `os.startfile` -> COM `Shell.Application ... ShellExecute` -> `subprocess.Popen`), plus `_on_game_detected(prof_name, proc_name)` dipanggil langsung tanpa pid; teks toast "CCX0 Locked".
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Kalau trik COM gagal (Explorer belum siap, tidak ada jendela shell), game jalan dengan token admin warisan app. Steam overlay, input dari app non-admin, dan beberapa anti-cheat bisa bermasalah.
  - `subprocess.Popen` langsung melanggar aturan "subprocess via `core/safe_exec.py`".
  - `_on_game_detected` tanpa pid -> masuk jalur `id(name)` di R17-03.
  - "CCX0 Locked" tidak akurat sejak affinity dipegang `affinity_arbiter` (core 14/15 Audio Sanctuary, keputusan CCX dinamis).
- **Akar Masalah**: Fallback terakhir tidak mempertimbangkan elevasi, dan teks UI tidak ikut diupdate saat logika affinity berubah.
- **Rekomendasi Solusi Teknis**:
  1. Kalau URI dan COM gagal: jangan Popen elevated; tampilkan toast "Jalankan game dari Steam/launcher, Sokara akan mendeteksi otomatis" dan biarkan sentinel yang mendeteksi.
  2. Kalau tetap butuh spawn, lewat `core/safe_exec.py` dan catat di flight_recorder bahwa proses berjalan elevated.
  3. Hapus panggilan `_on_game_detected` langsung saat launch; tunggu sentinel memberikan pid nyata (timeout 60 detik, lalu toast "Game tidak terdeteksi").
  4. Ganti teks "CCX0 Locked" dengan status dari `affinity_arbiter` (misalnya "Affinity: core 0-13, audio 14-15").
  5. Regression test: mock COM raise + URI kosong -> tidak ada `subprocess.Popen` terpanggil; teks toast tidak mengandung `CCX0`.

### [R17-11] `.gitignore` mengabaikan `*.pyc` padahal sebagian modul hanya ada sebagai `.pyc`
- **Area**: Repo hygiene / backup
- **Lokasi Kode**: `.gitignore`
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Kalau repo di-commit atau di-clone, modul `.pyc`-only (misalnya `ui/mini_overlay.pyc`, `core/frtc_engine.pyc`, `core/settings_store.pyc`) hilang, app tidak bisa jalan dari hasil clone.
- **Akar Masalah**: Template `.gitignore` standar Python dipakai tanpa melihat struktur hybrid.
- **Rekomendasi Solusi Teknis**:
  1. Ganti aturan jadi `__pycache__/` saja, lalu whitelist eksplisit `!core/*.pyc` dan `!ui/*.pyc`. `old usang/` tetap boleh di-ignore kalau Bos mau.
  2. Tambah test kecil `tests/test_repo_hygiene.py`: setiap modul yang diimpor `core/__init__.py`/`ui/__init__.py` harus ada sebagai `.py` atau `.pyc` yang tidak di-ignore (pakai `git check-ignore` lewat `safe_exec` kalau git tersedia, skip kalau tidak).

---

## 2. Checklist untuk Antigravity

- [ ] R17-01 Mini HUD tahan None + rate-limit crash dump
- [ ] R17-02 VRAM kembali ke PDH Dedicated Usage, hapus rumus karangan
- [ ] R17-03 `memory_policy` pisah key pid/nama, lock, stale-clear
- [ ] R17-04 Cabut GPU clock lock dari sentinel, mode default `off`
- [ ] R17-05 AC profile dari keputusan routing + bukti mesin
- [ ] R17-06 Revisi `STATUS_TEMUAN.md` dengan 4 status + kolom bukti
- [ ] R17-07 Hapus `_NullTemp`, thermal shield tampil `unavailable`
- [ ] R17-08 Pilih dGPU berdasarkan VRAM terbesar, hapus 12272
- [ ] R17-09 Jangan block GUI di `gpu_clock_lock`
- [ ] R17-10 Launch tanpa Popen elevated, teks affinity akurat
- [ ] R17-11 `.gitignore` whitelist `.pyc` modul
- [ ] `python tests/run_all_tests.py` hijau, jumlah test bertambah (minimal 1 positif + 1 negatif per item)
- [ ] Laporan balik di `docs/audit/R17/R17_antigravity_report_round2-hunt.md`, status pakai `FIXED-UNIT` / `VERIFIED-MACHINE`, tanpa emoji

## 3. Uji mesin yang perlu Bos jalankan (bukan unit test)

1. Buka Mini HUD 5 menit saat main game -> folder crash/blackbox tidak bertambah.
2. Bandingkan VRAM di dashboard vs Adrenaline overlay (selisih < 300 MB).
3. Tutup game lewat Task Manager (bukan menu) -> dalam 20 detik Super Boost bisa dipakai lagi.
4. Main game EAC 10 menit dengan RTSS terbuka -> tidak ada OSD RTSS di game itu, tidak kena kick.
