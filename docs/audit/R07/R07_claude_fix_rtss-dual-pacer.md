# AUDIT_FIX_ROUND7_RTSS_DUAL_PACER.md
Sokara Boost Radeon, Round 7. Target: Antigravity. Auditor: Claude.
Scope: respons terhadap `CLAUDE_RTSS_DUAL_PACER_AND_SYSTEM_AUDIT.md` (bundled RTSS, router dual-backend, UI selector, packaging).

Dasar audit: kode asli (`core/rtss_pacer_engine.py`, `core/__init__.py`, `ui/__init__.py`, `RadeonBoost.spec`, `tests/test_rtss_bundled_engine.py`), disassembly `core/frame_pacer.pyc`, analisis PE biner `bin/rtss/*` (pefile + strings), dan isi `bin/rtss/Profiles/*` di PC pengguna. Saya TIDAK menjalankan test suite (sandbox Linux). Klaim "392/392 PASS" tidak saya verifikasi, dan sebagian test lulus secara vakum (R7-11).

---

## 0. VERDICT TERHADAP LAPORAN ANTIGRAVITY

| Klaim di laporan | Hasil audit |
|---|---|
| Mode "rtss": AMD FRTC Backend = Inactive | SALAH. FRTC (driver) tetap ditulis. Dua limiter aktif (R7-01). |
| Mode "amd": RTSS "explicitly zeroed", anti-cheat safe | SEBAGIAN SALAH. Meng-nol-kan justru MELUNCURKAN `RTSS.exe` (R7-02). |
| Game exit mengembalikan limit RTSS ke 0 | SALAH. `disable_frame_pacing` tidak menyentuh RTSS (R7-03). |
| Fallback `.cfg` Global dual-write | `Global.cfg` bukan file milik RTSS. RTSS membaca `Profiles\Global` (tanpa ekstensi) (R7-04). |
| Unit `Limit` | Tidak anomali: integer FPS. Dibuktikan di PC (`cs2.exe.cfg` Limit=120). |
| "Flatline 0.0ms", "Anti-Cheat Safe", "QPC spin-locking" | Klaim pemasaran tanpa bukti. Hapus dari UI dan docstring (R7-08). |
| 1.275 file di bin/rtss | Aktual 1245 file, 6,14 MB (829 Localization, 395 ProfileTemplates). |
| Shared memory telemetry | Parser salah baca header (R7-10). |

---

## 1. ATURAN MUTLAK (tidak berubah)

1. Tanpa bcdedit/BCD.
2. Tanpa hapus berkas (rename/pindah ke `backups/` atau `scratch/`). Termasuk: jangan panggil `DeleteProfile` dari RTSSHooks.
3. Tanpa emoji di UI PyQt6.
4. Registry: baca nilai lama -> simpan ke `settings_store` (`backup_*`) -> verifikasi -> tulis. Restore nilai persis; `DeleteValue` hanya jika asalnya `NOT_PRESENT`.
5. Core 14 dan 15 = Audio Sanctuary.
6. Affinity lewat `core/affinity_arbiter.py` dan hierarkinya.
7. Subprocess lewat `core/safe_exec.py`. Pengecualian terdokumentasi: peluncuran `RTSS.exe` (aplikasi GUI) boleh `subprocess.Popen` langsung dengan `DETACHED_PROCESS`, tapi harus lewat satu fungsi pembungkus yang diberi komentar alasan.
8. Logging: `flight_recorder.record_event(subsystem, event_type, message, level, data)`. Tidak ada `except Exception: pass` tanpa log di file yang disentuh.
9. Setiap fix wajib punya regression test di `tests/`. Baseline: `python tests\run_all_tests.py`.

Satu tambahan khusus Round 7: **Sokara tidak boleh memodifikasi profil RTSS milik pengguna tanpa backup byte-exact dan restore saat berhenti.** Ini perluasan semangat aturan 4 ke berkas konfigurasi pihak ketiga.

---

## 2. TABEL TEMUAN

| ID | Severity | File | Ringkasan |
|---|---|---|---|
| R7-01 | Critical | `core/__init__.py` 506-520, 549-625; `frame_pacer.pyc::_apply_hot_pacing_locked` | Tidak ada mutual exclusivity. Mode "rtss" tetap menulis AMD FRTC. Dua limiter aktif. |
| R7-02 | Critical | `rtss_pacer_engine.py` 225, `core/__init__.py` 470, 518 | `set_rtss_pacing(0)` selalu memanggil `ensure_rtss_running()`. Mode "amd" dan uncapped meluncurkan RTSS yang meng-inject hook. |
| R7-03 | High | `core/__init__.py` 708-747, 1608; `rtss_pacer_engine.py` 440 | Limit RTSS tidak di-reset saat game exit. `stop_rtss` tidak pernah dipanggil. Tidak ada jurnal. RTSS yatim setelah crash. |
| R7-04 | High | `rtss_pacer_engine.py` 233-282, 301-374 | Salah target profil (`Global.cfg`), override global untuk semua app, profil per-game basi (`cs2.exe.cfg` Limit=120 saat ini), tanpa backup, return value DLL diabaikan. |
| R7-05 | High | `rtss_pacer_engine.py` 72-81, 28-61 | Instans RTSS milik pengguna (Afterburner/instal sistem) tidak dikenali. Tulisan Sokara ke profil bundel = no-op diam-diam. |
| R7-06 | High | `rtss_pacer_engine.py` 110-159; `ui/__init__.py` 1315-1338 | Peluncuran/IO sinkron di GUI thread (hingga >1,5 s), check-then-act di luar lock, hasil `ensure` diabaikan, `success` selalu True. |
| R7-07 | High | `RadeonBoost.spec`, `rtss_pacer_engine.py` 28-61 | Dependensi VC++ x86 + x64 + MFC tidak dipreflight. Jalan dari `_MEIPASS` (profil hilang, dir temp terkunci). 1245 file diekstrak tiap start. Profil dev ikut terbungkus. |
| R7-08 | Med | `ui/__init__.py` 1298-1341 | Handler combo/checkbox menerapkan lock FPS (default 120) walau pacer nonaktif. GUI thread memblok. Label berisi klaim tak terbukti. |
| R7-09 | Med | `bin/rtss/RTSS.exe`, `Vulkan/RTSSVkLayer64.json` | RTSS meregistrasi dirinya sebagai Vulkan ImplicitLayer (HKLM saat elevated). Di luar pola backup registry Sokara. Path basi jika dir sementara. |
| R7-10 | Med | `rtss_pacer_engine.py` 377-437 | Parser shared memory salah baca header; offset 512 hardcode; `is_rtss_running()` scan proses tiap panggilan. |
| R7-11 | Med | `tests/test_rtss_bundled_engine.py` | Assert vakum (`assertTrue(dict)`), test meluncurkan RTSS.exe asli dan menulis ke `bin/rtss/Profiles` repo. |
| R7-12 | Med | desain | Tidak ada kebijakan anti-cheat untuk mode "rtss". Stealth OSD tidak menjawab masalah yang sebenarnya (hook ter-inject). |
| R7-13 | Med | `rtss_pacer_engine.py` 440-453 | `stop_rtss` membunuh semua `rtss.exe` (termasuk milik pengguna) dengan `kill()`, tanpa langkah graceful, tanpa cek game aktif. |
| R7-14 | Low | `rtss_pacer_engine.py` umum | 13 blok `except: pass` diam, tulis `.cfg` non-atomik, race pada `_RTSS_BIN_DIR`/launch. |
| R7-15 | Low | Sokara Doctor | Tambah check: dual limiter, limit RTSS basi, runtime VC++, ImplicitLayer, Anti-Lag/Chill. |

---

## 3. DETAIL PER TEMUAN

### R7-01 Mutual exclusivity tidak ada (Critical)

**Bukti.**
- `frame_pacer._apply_hot_pacing_locked` (pyc) selalu memanggil `set_amd_hardware_pacing(...)`, `PrecisionPacerEngine.start()`, serta menulis `HKCU\Software\AMD\DVR\AntiLag`. Tidak ada cabang yang membaca `frame_pacer_engine`.
- `_hardened_set_amd_hardware_pacing` (`core/__init__.py` 551-625) menulis `FRTC_TargetFPS` dan `KMD_MaxFrameRate` ke `HKLM\...\Class\{4d36e968...}\000N` (jika admin) dan `FRTC_TargetFPS` ke `HKCU\Software\AMD\DVR`, tanpa memeriksa engine.
- Router (`core/__init__.py` 506-520) memanggil `_orig_apply_hot_pacing` DULU (menyalakan FRTC), baru RTSS. Cabang "rtss" hanya MENAMBAH RTSS di atas FRTC.
- Test `test_core_dual_backend_pacing` hanya memeriksa `_LAST_SET_FPS` RTSS, bukan state FRTC.

**Dampak.** Mode "rtss" = RTSS + FRTC driver aktif bersamaan pada target yang sama (dua limiter saling menunggu = jitter, sumber keluhan yang sama dengan Round 5). Mode "amd" menulis FRTC lalu baru menolkan RTSS (celah beberapa ratus ms sampai detik karena R7-06). Watchdog `verify_amd_hardware_pacing`/`frtc_verifier.force_sync_frtc` (core/__init__ 660-720, 820-851) dan `_hardened_fix_anomaly_clicked` (ui 1237-1245) akan MENULIS ULANG FRTC saat drift, sehingga walau Anda gate satu titik, watchdog menghidupkannya kembali.

**Perbaikan.**
1. Buat `core/pacer_backend.py` (modul baru, tanpa `.pyc`-only dependency) sebagai satu-satunya pintu:
   ```python
   _ROUTER_LOCK = threading.RLock()

   def effective_engine(game_exe: str = "") -> str:
       """'rtss' | 'amd' | 'none'. Satu sumber kebenaran."""
       # 1) fps<=0 -> 'none'
       # 2) kebijakan anti-cheat (R7-12) -> paksa 'amd'
       # 3) setting frame_pacer_engine
       # 4) rtss_preflight_ok() gagal (R7-07) -> 'amd'

   def apply(fps: int, game_exe: str = "") -> dict:
       with _ROUTER_LOCK:
           eng = effective_engine(game_exe)
           if eng == "rtss":
               _frtc_off()                     # LAWAN DIMATIKAN DULU
               r = rtss_pacer_engine.set_rtss_pacing(fps, game_exe=game_exe, ...)
               if not r["applied"]:            # RTSS gagal -> fallback, jangan tinggalkan tanpa limiter
                   eng = "amd"
           if eng == "amd":
               rtss_pacer_engine.release_limit(game_exe)   # hanya jika RTSS sedang berjalan (R7-02)
               _frtc_on(fps)
           ...
   ```
2. Urutan wajib saat pindah engine: matikan limiter lawan, verifikasi (baca balik), baru nyalakan limiter tujuan. Celah "tanpa limiter" lebih baik daripada "dua limiter".
3. `_hardened_set_amd_hardware_pacing`: jika `effective_engine() == "rtss"` dan `target_fps > 0`, panggil original dengan 0 dan LEWATI penulisan `FRTC_TargetFPS`/`KMD_MaxFrameRate` (tetap pertahankan `ChillEnabled=0`). Semua penulisan HKLM tetap lewat `safe_registry_apply`.
4. Patch `verify_amd_hardware_pacing`, `frtc_verifier.verify_frtc_sync`, `force_sync_frtc`, dan `_hardened_fix_anomaly_clicked`: saat engine "rtss", kondisi benar adalah FRTC = off, dan "anomali" adalah FRTC aktif. Verifikasi RTSS memakai `GetProfileProperty` (R7-04), bukan registry.
5. Periksa `PrecisionPacerEngine.start()`: jika thread-nya menahan/sleep per frame (bukan hanya pinning + timer), itu limiter ketiga. Tentukan dari disassembly `precision_pacer_engine.pyc` dan dokumentasikan. Jika hanya observasi, tidak ada tindakan.

**Test baru** `tests/test_pacer_mutual_exclusion.py`:
- `engine=rtss, fps=120`: mock registry -> tidak ada penulisan `FRTC_TargetFPS`/`KMD_MaxFrameRate` bernilai >0; RTSS menerima 120.
- `engine=amd, fps=120`: RTSS tidak diluncurkan (mock Popen tidak dipanggil), FRTC=120.
- Urutan: rekam panggilan berurutan, assert lawan dinolkan sebelum tujuan dinyalakan, di kedua arah.
- Watchdog tidak menulis FRTC saat engine rtss.
- RTSS gagal (mock `applied=False`) -> fallback ke FRTC, tidak berakhir tanpa limiter.

### R7-02 Mode "amd" dan uncapped meluncurkan RTSS (Critical)

**Bukti.** `set_rtss_pacing` baris 225 memanggil `ensure_rtss_running()` tanpa syarat, termasuk saat `target_fps == 0`. Router memanggil `set_rtss_pacing(0)` di cabang uncapped (core/__init__ 470) dan cabang "amd" (518). Jadi dengan opsi berlabel "Anti-Cheat Safe", `RTSS.exe` tetap diluncurkan, lalu `RTSSHooks`/ImplicitLayer meng-inject ke proses 3D berikutnya, termasuk game ber-anti-cheat.

**Perbaikan.**
- `set_rtss_pacing(0)` -> panggil `release_limit()`: hanya menulis jika `is_rtss_running()` (instans yang ada) atau jika ada profil yang pernah ditulis Sokara (jurnal R7-03). TIDAK PERNAH meluncurkan RTSS untuk menulis nol.
- `ensure_rtss_running()` hanya dipanggil dari jalur `effective_engine() == "rtss"` dengan `fps > 0`.
- Mode "amd" + RTSS milik Sokara sedang berjalan + tidak ada game aktif -> hentikan RTSS (graceful, R7-13).

**Test**: `engine=amd` atau `fps=0` dengan `subprocess.Popen` dimock -> `Popen.assert_not_called()`.

### R7-03 Lifecycle dan jurnal RTSS (High)

**Bukti.**
- `_hardened_disable_frame_pacing` (core/__init__ 710-745) tidak memanggil RTSS. Jalur game-exit sentinel memanggil `frame_pacer.disable_frame_pacing()` langsung (core/__init__ 1608). Hasil: setelah game ditutup, `Profiles\Global` tetap `Limit=N`, dan semua app 3D berikutnya (browser GPU, emulator, game lain yang di-"uncapped" oleh profil BF/redsec) ikut tercekik.
- `stop_rtss()` tidak dipanggil di mana pun (grep seluruh repo). RTSS tetap hidup setelah Sokara keluar atau crash.
- `session_journal` tidak punya field RTSS. Crash -> limit tetap, dan `reconcile_startup_recovery` tidak tahu.

**Perbaikan.**
1. Dalam `_hardened_disable_frame_pacing` dan di jalur unified restore sentinel: `pacer_backend.release_all()` (restore profil dari backup, R7-04).
2. `session_journal`: field baru `rtss = {"limit_active": bool, "launched_pid": int, "launched_create_time": float, "bin_dir": str, "touched_profiles": [names], "vk_layer_added": [..]}`. Tulis **write-ahead** (journal dulu, `fsync`, baru ubah profil/luncurkan RTSS). Sesuai pola Round 6.
3. `reconcile_startup_recovery`: jika `rtss.limit_active` -> restore profil dari backup; jika `launched_pid` + `create_time` cocok dan tidak ada game aktif -> hentikan graceful. Cek `create_time` untuk menghindari PID recycling.
4. Hook `atexit` + `closeEvent` (tanpa `wait()` di GUI thread, patuhi Round 5) memanggil `pacer_backend.shutdown()`.

**Test** `tests/test_rtss_lifecycle_journal.py`: crash simulasi (journal dirty, tanpa shutdown) -> reconcile memulihkan `Limit` ke nilai awal; PID recycling (create_time beda) -> tidak membunuh; game exit -> `Limit` kembali ke nilai awal.

### R7-04 Semantik profil RTSS (High)

**Bukti (PC pengguna).**
- `Profiles\Global` = berkas yang ditulis RTSS (format penuh + `[Info] Timestamp`). `Profiles\Global.cfg` (164 byte, mtime identik) adalah buatan `_write_direct_profile_cfg`. RTSS tidak membaca nama itu. Dual-write untuk profil global adalah kode mati yang menciptakan kesan redundansi. Nama per-game `cs2.exe.cfg` benar (bentuk `<exe>.cfg`).
- `Profiles\cs2.exe.cfg` berisi `Limit=120` sekarang. Profil per-game menimpa Global. Router hanya menolkan Global, jadi cs2 tetap 120 walau pengguna memilih "amd" atau uncapped. Itu double-limiter permanen di game tersebut.
- DLL `RTSSHooks64.dll` mengekspos tabel properti: `FramerateLimit`, `FramerateLimitDenominator`, `FrametimeLimit`, `ScanlineSync`, `EnableOSD`, `AppDetectionLevel`, dst. `SyncLimiter` TIDAK ada di tabel properti (hanya sebagai kunci INI). Panggilan `SetProfileProperty(b"SyncLimiter", ...)` kemungkinan besar mengembalikan False. Kode mengabaikan return value dan tetap `success = True`.
- Satuan: `FramerateLimit` = integer FPS, `FramerateLimitDenominator` untuk pecahan, `FrametimeLimit` = frametime. Tidak ada anomali skala mikro-FPS.
- Router tidak pernah meneruskan `game_exe` (semua pemanggil memakai Global). Efek: limit untuk SEMUA aplikasi yang di-hook dan `EnableOSD=0` menimpa OSD milik pengguna (Afterburner/HWiNFO) tanpa backup dan tanpa restore.

**Perbaikan.**
1. **Cakupan.** Terapkan hanya ke profil game aktif (`<exe>`), diteruskan dari sentinel. Profil `Global` tidak disentuh. Jika game tidak diketahui (mis. tombol manual tanpa game), tampilkan peringatan bahwa limit global memengaruhi semua aplikasi dan minta konfirmasi.
2. **Backup byte-exact** setiap profil sebelum sentuhan pertama ke `%APPDATA%\FPSBooster\rtss_backup\<nama>.<timestamp>` dan catat hash di `settings_store` (`backup_rtss_profile_<nama>`). Jika profil belum ada sebelumnya (`NOT_PRESENT`): saat restore, JANGAN hapus (aturan 2). Pindahkan ke `backups/rtss_created_by_sokara/` atau set `FramerateLimit` ke 0 dan biarkan.
3. **Hanya Limit dan EnableOSD yang diubah**, via DLL. `SyncLimiter` hanya lewat patch berkas (bukan DLL), atomik (`tmp` + `os.replace`), dan hanya jika nilainya perlu berubah. Hapus penulisan `Global.cfg` sepenuhnya.
4. **Verifikasi:** setelah `SaveProfile` + `UpdateProfiles`, baca balik via `GetProfileProperty("FramerateLimit")` dan cocokkan. Return value setiap `SetProfileProperty` dicek. Hasil fungsi:
   ```python
   {"applied": bool, "rtss_running": bool, "via": "dll"|"file"|"none",
    "readback_fps": int|None, "profile": str, "message": str}
   ```
   Hapus `success=True` yang tidak bersyarat. Semua pemanggil (router, UI) memperlakukan `applied=False` sebagai kegagalan nyata.
5. **Pembersihan sekali jalan** untuk kondisi saat ini: `cs2.exe.cfg` (Limit=120) dipindahkan ke `backups/` oleh langkah migrasi (jangan hapus), `Global.cfg` dipindahkan juga.

**Test** `tests/test_rtss_profile_scope.py` (di `tmp` salinan bin/rtss, DLL dimock):
- Router tidak menulis `Global`; menulis `<game>.exe` saja.
- Backup dibuat sebelum tulis; restore menghasilkan byte identik.
- `SetProfileProperty` mengembalikan False -> `applied=False`.
- Tidak ada pembuatan `Global.cfg`.
- Profil per-game basi dinolkan saat engine berganti ke "amd".

### R7-05 Instans RTSS milik pengguna (High)

**Bukti.** `is_rtss_running()` bernilai True bila ADA `rtss.exe` (juga cocok dengan `rtsshookloader64.exe`, typo; nama sebenarnya `RTSSHooksLoader64.exe`, dan loader saja bukan bukti RTSS hidup). Pemain dengan MSI Afterburner (sangat umum) punya RTSS sendiri. Sokara lalu: memuat `RTSSHooks64.dll` versi bundel ke prosesnya, menulis profil di `bin/rtss/Profiles` bundel, sementara instans yang berjalan membaca profil instalnya sendiri. Hasil: limit tidak pernah berlaku, `success=True`. RTSS satu-instans, jadi `RTSS.exe` bundel yang diluncurkan kedua kali langsung keluar.

**Perbaikan.**
- `resolve_active_rtss()` -> cari proses `RTSS.exe` via psutil, ambil `proc.exe()`; jika ada, mode `attach`: pakai `dirname(exe)` untuk DLL dan `Profiles`. Jika `Profiles` di sana tidak bisa ditulis (Program Files, non-admin), tampilkan peringatan dan fallback "amd".
- Mode attach: `owned=False`. Jangan pernah kill, jangan sentuh Global, tulis hanya profil game, backup/restore wajib.
- Deteksi hanya `rtss.exe`.

**Test**: dua skenario mock `psutil.process_iter` (instans eksternal vs tidak ada) -> path DLL/Profiles benar; `stop` tidak membunuh instans eksternal.

### R7-06 Blokir GUI dan race peluncuran (High)

**Bukti.** `_on_engine_selection_changed`/`_on_stealth_toggled` (ui 1315-1338) berjalan di GUI thread dan memanggil `set_rtss_pacing`, yang: `process_iter` (hingga 31 kali), `Popen`, `sleep` 30 x 50 ms, `LoadLibrary`, tulis disk, dan `UpdateProfiles`. Lalu `btn_quick_apply.click()` memanggil `apply_hot_pacing` lagi (iterasi 16 subkey HKLM + `set_rtss_pacing` kedua). `ensure_rtss_running()` memeriksa `is_rtss_running()` di luar `_RTSS_LOCK` (check-then-act): dua thread bisa meluncurkan dua kali. Return `ensure` diabaikan. 1,5 detik tidak cukup untuk cold start (disk lambat, Defender memindai DLL, regenerasi FnOffsetCache).

**Perbaikan.**
- Satu worker thread `RtssApplyWorker` (queue, last-write-wins/coalescing). `set_rtss_pacing_async()` dipakai UI. Tidak ada `QThread.terminate()`, tidak ada `wait()` di GUI thread (aturan Round 5). Hasil kembali via signal Qt.
- `ensure_rtss_running()`: seluruh check+launch di dalam `_RTSS_LOCK`; tunggu hingga 8 detik dengan kriteria yang benar (proses ada DAN `OpenFileMappingW("RTSSSharedMemoryV2")` berhasil), dengan backoff, di worker thread. Kembalikan status ke pemanggil.
- Pecah `set_rtss_pacing`: `ensure` di luar bagian tulis, tetapi hasilnya dipakai.

**Test**: handler UI dengan `ensure` yang di-patch sleep 2 s -> handler kembali < 100 ms. Dua thread bersamaan -> `Popen` dipanggil satu kali.

### R7-07 Packaging dan dependensi runtime (High)

**Bukti PE (pefile).**
- `RTSS.exe`: **32-bit (0x14c)**, impor `vcruntime140.dll`, `mfc140.dll`, `api-ms-win-crt-*`. `RTUI.dll`, `RTFC.dll`: 32-bit, `vcruntime140.dll` (+ `mfc140.dll` untuk RTUI).
- `RTSSHooksLoader64.exe`: x64, impor `vcruntime140.dll`, `vcruntime140_1.dll`, `mfc140.dll`.
- `RTSSHooks64.dll`: hanya `kernel32/user32/gdi32/setupapi/shlwapi/winmm` (tidak butuh redist).
- Kesimpulan: target "fresh install" tanpa **VC++ 2015-2022 x86 DAN x64** akan menampilkan dialog "MFC140.dll/VCRUNTIME140.dll not found" dari OS ketika `RTSS.exe` diluncurkan. `Popen` tetap sukses, lalu loop 1,5 detik berakhir diam-diam. Mesin pengembang punya keduanya, jadi test lokal tidak akan menangkapnya.

**Bukti lain.**
- `datas=[('bin/rtss','bin/rtss')]` pada onefile: 1245 file (6,14 MB) diekstrak ke `%TEMP%\_MEIxxxx` pada SETIAP start, lalu dipindai Defender. Dampak: startup lebih lambat, I/O lonjakan.
- `get_rtss_bin_dir()`: urutan `exe_dir\bin\rtss` (folder portabel; ada di `dist\Sokara_Boost_Radeon_Portable\bin`) baru `_MEIPASS`. Dari `_MEIPASS`: `Profiles\Config` (FnOffsetCache, ukuran jendela) dan semua profil ditulis ke temp dan hilang saat keluar; selain itu `RTSS.exe` yang masih berjalan mengunci `_MEIxxxx` sehingga bootloader gagal membersihkan (sisa ~6 MB per start).
- `Profiles\Config` bundel berisi `FnOffsetCache` dari PC dev, `WindowX/Y`, `LastUpdateCheck`; `Profiles\Global` dan `cs2.exe.cfg` juga ikut terbungkus ke `dist` dan dibagikan ke teman (`CARA_PAKAI_UNTUK_TEMAN.md` menandakan distribusi). Profil pengguna dev bocor ke pengguna lain.

**Perbaikan.**
1. **Preflight** `rtss_preflight()`: probe `LoadLibraryEx` pada `%SystemRoot%\SysWOW64\vcruntime140.dll`, `SysWOW64\mfc140.dll`, `System32\vcruntime140_1.dll`, `System32\mfc140.dll`. Gagal -> opsi "rtss" dinonaktifkan di UI (tampilkan alasan jelas), `effective_engine` = "amd". Tambah check di Sokara Doctor.
2. **Opsi pemulihan (pilih satu, keputusan pengguna):** (a) petunjuk instal VC++ redist x86+x64; (b) bundel salinan app-local (`vcruntime140.dll`, `vcruntime140_1.dll`, `mfc140.dll`) di folder RTSS. Opsi (b) mensyaratkan pengecekan lisensi redistributable Microsoft; jangan lakukan tanpa konfirmasi.
3. **Runtime dir tetap:** pada start pertama, salin bin/rtss ke `%LOCALAPPDATA%\FPSBooster\rtss\<versi>\` (copy-if-newer berdasarkan hash `RTSS.exe`; jangan menimpa `Profiles\` yang sudah ada). Jalankan RTSS dari sana. Jangan pernah jalankan dari `_MEIPASS`.
4. **Spec:** keluarkan `Profiles/*` runtime dari `datas` (tinggal `ProfileTemplates`, `Skins`, `Fonts`, `Localization` jika perlu). Sediakan `Profiles\Config` template bersih. Pertimbangkan mengirim `bin/rtss` sebagai folder pendamping (portable zip sudah begitu) dan keluarkan dari `datas` onefile untuk menghilangkan ekstraksi 1245 file per start.
5. Jika `Localization` (829 file) tidak diperlukan, sisakan `English` saja (cek apakah RTSS fallback ke bahasa Inggris dengan aman; verifikasi manual).

**Test** `tests/test_rtss_packaging_preflight.py`: preflight dengan `ctypes` dimock (DLL hilang) -> engine "rtss" tidak tersedia; ekstraksi runtime dir idempoten; profil pengguna tidak ditimpa; spec tidak memuat `Profiles/Global`/`*.exe.cfg` (parse spec, assert `datas`).

### R7-08 UI selector (Med)

**Bukti dan perbaikan.**
- `_on_engine_selection_changed` memakai `spin_quick_fps.value()` (default 120) dan `btn_quick_apply.click()` selalu. Pengguna yang hanya memilih engine saat pacer MATI langsung mendapat lock 120 FPS. `_on_stealth_toggled` juga memanggil `set_rtss_pacing(fps...)` dengan nilai spin. Perbaikan: baca `settings_store["frame_pacer_enabled"]` dan `frame_pacer_target_fps`. Jika pacer tidak aktif, hanya simpan setting. Jika aktif, panggil `pacer_backend.apply_async(target_fps_aktif)` (R7-06) tanpa `click()` tombol.
- Rekursi: tidak ada loop pada pembacaan awal (combo diinisialisasi sebelum `connect`). Tidak perlu `blockSignals`, tapi tambahkan agar aman terhadap perubahan di masa depan.
- Layout 1366x768 / 150%: teks item combo ("RTSS Async Limiter (Flatline 0.0ms — Console Grade)") sangat panjang dalam `QHBoxLayout` tanpa batas lebar, memaksa lebar `target_card`. Perbaikan: label pendek ("RTSS" / "AMD Driver"), tooltip untuk penjelasan, `setSizeAdjustPolicy(AdjustToMinimumContentsLengthWithIcon)`, `setMinimumContentsLength(12)`. Karakter em dash dihapus.
- Hapus klaim yang tidak terbukti ("Flatline 0.0ms", "Console Grade", "Anti-Cheat Safe") dari label dan docstring. Untuk "amd", tooltip faktual: "Limiter di driver AMD; tidak memuat hook overlay."
- Tampilkan status nyata dari `result` (applied, via, readback). Bila `applied=False`, tampilkan peringatan di label status.

**Test** `tests/test_rtss_ui_handlers.py`: pacer nonaktif + ganti engine -> `apply_hot_pacing` tidak dipanggil, tidak ada penulisan limit; lebar minimum combo < batas; handler non-blocking.

### R7-09 Vulkan ImplicitLayer (Med)

**Bukti.** `RTSS.exe` memuat string `Software\Khronos\Vulkan\ImplicitLayers`. Manifest `Vulkan/RTSSVkLayer64.json`: `"type": "GLOBAL"`, `library_path ".\\RTSSVkLayer64.dll"`, nama `VK_LAYER_RTSS`. Jawaban untuk 4.2 di laporan: layer didaftarkan sebagai **ImplicitLayer** (bukan Explicit), dan dilakukan oleh RTSS sendiri saat berjalan, ke HKLM bila elevated (Sokara `uac_admin=True`, jadi RTSS anak ikut elevated) atau HKCU. Verifikasi di PC: `reg query HKLM\SOFTWARE\Khronos\Vulkan\ImplicitLayers` dan HKCU.
**Dampak.** (1) Penulisan registry di luar pola backup Sokara. (2) Setiap aplikasi Vulkan, termasuk game ber-anti-cheat, memuat `RTSSVkLayer64.dll` selama entri ada, TERMASUK saat engine dipilih "amd". (3) Path menunjuk ke direktori RTSS saat itu; jika `_MEIxxxx`/lokasi berpindah, entri basi dan loader mencatat error. (4) Duplikat dengan instal RTSS sistem.

**Perbaikan.** Sebelum peluncuran RTSS pertama oleh Sokara, snapshot semua nilai `ImplicitLayers` (HKLM dan HKCU, tampilan 64-bit dan WOW6432Node) ke `settings_store` (`backup_rtss_vk_layers`) dan jurnal. Setelah RTSS milik Sokara berhenti (graceful), hapus HANYA nilai yang tidak ada di snapshot dan menunjuk ke direktori runtime Sokara (`DeleteValue` sah di sini karena asalnya `NOT_PRESENT`, sesuai aturan 4). Mode attach (instans eksternal): tidak menyentuh apa pun.

**Test**: registry dimock; snapshot -> restore menghasilkan state awal; nilai milik pengguna tidak dihapus.

### R7-10 Shared memory (Med)

**Bukti.** Header `RTSS_SHARED_MEMORY` (SDK `RTSSSharedMemory.h`, dari ingatan; WAJIB diverifikasi terhadap header SDK atau hex dump): `dwSignature ('RTSS' -> bytes b"SSTR")`, `dwVersion`, `dwAppEntrySize`, `dwAppArrOffset`, `dwAppArrSize`, `dwOSDEntrySize`, `dwOSDArrOffset`, `dwOSDArrSize`, `dwOSDFrame`, ... Entri app: `dwProcessID`, `szName[260]`, `dwFlags`, `dwTime0`, `dwTime1`, `dwFrames`, `dwFrameTime`, ...
Kode (`rtss_pacer_engine.py` baris 401-404) membaca byte 8..19 sebagai `dwTime0/dwTime1/dwFrames`. Itu sebenarnya `dwAppEntrySize/dwAppArrOffset/dwAppArrSize`. Nilai `fps` dari cabang itu sampah. Offset entri 512 di-hardcode, padahal posisinya `dwAppArrOffset`. Ukuran 65536 arbitrer.

Jawaban 1.4: ukuran mapping tidak boleh diasumsikan. Pakai `OpenFileMappingW` + `MapViewOfFile(…, 0)` + `VirtualQuery` (ctypes) untuk mendapat ukuran sebenarnya. Dengan >1 game ter-hook, array berisi banyak entri (lompati sebesar `dwAppEntrySize`); pilih entri dengan PID sama dengan game aktif sentinel, bukan entri pertama.

**Perbaikan.** Parse header, validasi `AppEntrySize >= 296`, `AppArrOffset + AppArrSize*AppEntrySize <= ukuran mapping`, iterasi entri. `fps = 1000 * dwFrames / (dwTime1 - dwTime0)`, `frametime_ms = dwFrameTime / 1000` (satuan µs; verifikasi). Ganti pra-cek `is_rtss_running()` (scan proses penuh per panggilan) dengan keberhasilan `OpenFileMappingW`. Tutup view/handle di `finally`.

Jawaban pertanyaan 3 (mmap berulang): tidak ada kebocoran nyata; CPython menutup mapping saat objek dibebaskan, dan jalur pengecualian tanpa `close()` hanya menunda sampai GC. On-demand lebih aman daripada handle persisten karena RTSS bisa restart (view lama menampilkan data basi). Tambahkan cache hasil 250 ms jika dipanggil >4 Hz.

Jawaban 6.1 (deadlock): tidak ada deadlock; fungsi baca tidak mengambil `_RTSS_LOCK` dan memetakan read-only memori milik RTSS. Pembacaan sobek (torn read) pada DWORD tunggal tak berbahaya; validasi rentang di atas menutup sisanya.

**Test** `tests/test_rtss_shared_memory_layout.py`: parameterisasi nama mapping modul (`_SHM_NAME`) dan buat mapping bernama sintetik dengan header+2 entri -> parser memilih PID yang benar, menolak header rusak/offset di luar batas.

### R7-11 Kualitas test (Med)

- `ok = set_rtss_pacing(...); assertTrue(ok)`: `ok` adalah dict, selalu truthy. Test lulus apa pun hasilnya. Ganti dengan `assertTrue(res["applied"])` setelah R7-04.
- Test memanggil `ensure_rtss_running()` sungguhan -> `RTSS.exe` DILUNCURKAN pada setiap run suite, tidak pernah dihentikan, dan `Profiles\Global` repo ditulis (itu sebabnya `Global.cfg`, timestamp `Global` 16:34, dan `cs2.exe.cfg` ada di bundel). Perbaikan: fixture yang menyalin `bin/rtss` ke `tmp`, set `_RTSS_BIN_DIR` ke sana, patch `subprocess.Popen` dan `psutil.process_iter`, dan guard keras: jika `SOKARA_TEST=1`, `ensure_rtss_running()` TIDAK PERNAH meluncurkan proses.
- `test_ui_frame_pacer_engine_selector` mengubah setting lewat `setCurrentIndex` yang memicu `set_rtss_pacing` + `click()` sungguhan; patch keduanya.
- Test bundle (`test_bundled_rtss_directory_structure`) boleh tetap, tetapi jangan mengharuskan `Profiles/Config` runtime ada di repo (R7-07).

### R7-12 Kebijakan anti-cheat (Med) dan jawaban pertanyaan 2

Fakta yang bisa saya buktikan: artikel resmi EA (BF6 anti-cheat update Season 4) hanya mendaftar kategori yang dilarang (remapper input, overlay yang memodifikasi tampilan, dst.) dan **tidak menyebut RTSS**. Saya tidak menemukan sumber yang menyatakan RTSS aman atau diblokir untuk Javelin, Vanguard, EAC, BattlEye, ACE. Kebijakan tiap anti-cheat berubah dan tidak dapat diverifikasi dari kode. Jangan mengklaim aman.

Yang bisa diputuskan secara teknis: kekhawatiran anti-cheat bukan teks OSD, tetapi **hook ter-inject** (RTSSHooks via CBT/loader, dan layer Vulkan global). `EnableOSD=0` tidak menghilangkan hook karena limiter butuh hook `Present`. Jadi Stealth OSD tidak menjawab pertanyaan itu. Rekomendasi:
- Ya, implementasikan **Auto Fallback ke AMD FRTC** sebagai kebijakan default, bukan tombol: `ac_policy.is_protected(game_exe)` (pola dari daftar strict-AC yang sudah ada di `dynamic_scheduler` ditambah daftar game user: Valorant, BF6/REDSEC, Delta Force, R6, Fortnite/EAC, Apex, dll.; tetap perbaiki regex substring longgar dari R6) -> `effective_engine = "amd"` dan RTSS tidak boleh berjalan.
- Waktu: hook ter-inject saat proses game dibuat. Menghentikan RTSS setelah game berjalan tidak menjamin hook terlepas. Karena itu pilihan harus diputuskan SEBELUM game start: jika game ber-anti-cheat ada di library pengguna, RTSS tidak diluncurkan secara proaktif; RTSS hanya dinyalakan ketika game non-AC terdeteksi dan sebelum game itu mencapai stage hook.
- Override per-game "izinkan RTSS" harus opt-in dengan peringatan eksplisit ("risiko ditanggung pengguna; kebijakan anti-cheat tidak terverifikasi").
- Sokara Doctor: tampilkan "RTSS ter-hook ke game: ya/tidak" untuk game non-AC (modul `RTSSHooks64.dll` pada daftar modul). Untuk proses AC `AccessDenied` diharapkan; jangan pernah dibaca untuk game AC.

**Test** `tests/test_rtss_ac_policy.py`: tiap pola AC -> `effective_engine == "amd"` walau setting "rtss"; override opt-in dihormati; RTSS tidak diluncurkan saat game AC aktif.

### R7-13 Penghentian RTSS (Med) dan jawaban 6.2

**Bukti.** `stop_rtss` memanggil `proc.kill()` pada SETIAP `rtss.exe` bila flag `_RTSS_LAUNCHED_BY_SOKARA` benar, termasuk instans pengguna yang diluncurkan belakangan. Flag hanya di memori, hilang saat crash.
Jawaban 6.2: `TerminateProcess` pada RTSS tidak memberi kesempatan melepas hook; DLL hook yang sudah ter-inject di proses game tetap termuat sampai game keluar. Efeknya tidak dapat diverifikasi dari kode (perilaku internal RTSS), tetapi risikonya nyata, jadi: (1) jangan hentikan RTSS saat ada game aktif, (2) coba graceful dulu (`PostMessageW(hwnd, WM_CLOSE)` ke jendela utama RTSS milik PID yang diluncurkan, tunggu hingga 3 detik), (3) `kill()` hanya sebagai opsi terakhir, (4) hanya PID + `create_time` yang tercatat di jurnal (R7-03), (5) bukan di mode attach.

**Test**: dua proses mock bernama `rtss.exe` (satu milik Sokara, satu eksternal) -> hanya yang cocok PID+create_time yang dihentikan; tidak berjalan saat game aktif.

### R7-14 Higiene eksepsi, atomisitas, race (Low)

- Belasan `except Exception: pass` di `rtss_pacer_engine.py` (baris 79, 106, 145, 156, 197, 256, 275, 281, 313, 374, 430, 434, 452). Ganti dengan `flight_recorder.record_event("RTSS", <event>, <pesan>, "WARN", {...})`. Tambahkan file ini ke cakupan `test_exception_hygiene_scan`.
- `_write_direct_profile_cfg` memakai `open(...,"w")` (truncate lalu tulis): RTSS bisa membaca berkas separuh jadi. Ganti `tmp` + `os.replace`.
- `_RTSS_BIN_DIR` di-cache walau direktori kemudian hilang; `os.path.isdir` pada baris 31 menutupnya tetapi `get_rtss_bin_dir()` mengembalikan `local_dir` yang mungkin tidak ada. Idempoten, race-nya tidak berbahaya. Cukup ditangani dengan modul konfigurasi tunggal (R7-07).
- Peluncuran: `ShellExecuteW(..., "runas", ...)` (cabang WinError 740) praktis tidak tercapai pada rilis karena Sokara `uac_admin=True` sudah elevated dan anak mewarisi token. Pada mode dev non-admin cabang itu memunculkan satu UAC per peluncuran. Jawaban 1.2: tidak ada UAC ganda karena RTSS satu-instans, tetapi buat jalur ini opt-in dan batasi satu kali per sesi.

### R7-15 Check baru Sokara Doctor (Low)

Tambahkan, masing-masing dengan severity dan remediation singkat:
1. `dual_limiter`: RTSS `Limit>0` pada profil game/Global DAN `FRTC_TargetFPS>0` -> Critical.
2. `rtss_stale_limit`: profil RTSS dengan `Limit>0` tanpa game aktif dan tanpa jurnal Sokara -> High.
3. `rtss_runtime`: preflight VC++ x86/x64/MFC (R7-07).
4. `rtss_vk_layer`: entri `VK_LAYER_RTSS` pada ImplicitLayers menunjuk path yang tidak ada/di luar direktori runtime Sokara.
5. `rtss_external_instance`: instans RTSS eksternal terdeteksi -> info (mode attach).
6. `amd_overlay_features`: Chill aktif (Sokara sudah memaksa `ChillEnabled=0`, jadi peringatan hanya bila driver mengembalikan nilai) dan `AntiLag` DVR aktif bersamaan dengan limiter RTSS. Dampak jitter tidak terbukti dari kode; tampilkan sebagai advisory ("ukur dengan PresentMon sebelum memakai kombinasi").

Jawaban 5.1: Chill sudah ditangani oleh kode FRTC (core/__init__ 593-600, 618); konflik pacing Chill vs RTSS tidak lagi terjadi selama jalur itu berjalan. Anti-Lag: `frame_pacer` menulis `HKCU\Software\AMD\DVR\AntiLag` (0 atau 1 tergantung cabang); kombinasi dengan limiter RTSS tidak dapat dinilai dari kode, jadi dijadikan advisory di atas.

Jawaban 5.2 (MPO/DirectFlip): tidak dapat dibuktikan dari kode. Hook `Present` RTSS aktif walau OSD dimatikan karena limiter. Ukur dengan PresentMon: kolom `PresentMode` harus `Hardware: Independent Flip` (atau `Hardware Composed: Independent Flip`) dengan RTSS mati lalu hidup, pada DX12/Vulkan. Jika berubah ke `Composed: Flip`, catat di dokumentasi dan jadikan alasan memilih "amd" untuk game kompetitif.

---

## 4. JAWABAN PERTANYAAN KHUSUS (ringkas)

1. **Fallback C-API ke `.cfg`:** ada cacat logika. Berkas global yang benar adalah `Profiles\Global`, bukan `Global.cfg`. Bagian fallback untuk `<exe>.cfg` memang sesuai nama RTSS tetapi menjadi sumber profil basi karena router tidak menolkannya. Soal pembacaan ulang: `UpdateProfiles` ada tepat untuk memberi tahu app ter-hook agar memuat ulang, dan game yang dimulai setelah penulisan memuat profil dari disk saat hook diinisialisasi. Itu kesimpulan dari desain API, belum diuji di PC ini. Uji: ubah limit saat game berjalan dan amati; lalu mulai game baru.
2. **Mitigasi EAC/BattlEye:** lihat R7-12. Stealth OSD tidak cukup. Auto fallback ke FRTC sebagai kebijakan default, diputuskan sebelum game start.
3. **mmap berulang:** tidak bocor secara nyata; pertahankan on-demand dengan `try/finally`. Masalah sebenarnya adalah parser (R7-10) dan scan proses per panggilan.

---

## 5. URUTAN KERJA

1. R7-04 + R7-05 + R7-14 (perbaiki `rtss_pacer_engine.py`: profil, backup, attach, hasil terstruktur, logging, atomik).
2. R7-01 + R7-02 (`core/pacer_backend.py`, gate FRTC, watchdog sadar-engine).
3. R7-03 + R7-13 (jurnal write-ahead, restore, shutdown graceful).
4. R7-06 + R7-08 (worker async, handler UI).
5. R7-07 + R7-09 (preflight, runtime dir, spec, snapshot ImplicitLayers).
6. R7-10 (parser shared memory; wajib verifikasi header di PC dulu).
7. R7-12 (kebijakan AC).
8. R7-11 (perbaiki test lebih awal jika mengganggu kerja; semua test baru wajib masuk `run_all_tests.py`).
9. R7-15 (Doctor).
10. Rebuild PyInstaller dan jalankan ulang suite penuh.

Migrasi sekali jalan untuk kondisi PC sekarang (jangan hapus): pindahkan `bin/rtss/Profiles/cs2.exe.cfg` dan `Global.cfg` ke `backups/`; set `Limit=0` pada `Profiles/Global` jika bukan nilai milik pengguna; kosongkan `Profiles/*` dari hasil `dist` sebelum build berikutnya.

---

## 6. VERIFIKASI MANUAL DI PC (tidak bisa dibuktikan dari kode)

1. `reg query HKLM\SOFTWARE\Khronos\Vulkan\ImplicitLayers` dan HKCU: apakah `VK_LAYER_RTSS` terdaftar dan ke path mana.
2. Dump 128 byte pertama `RTSSSharedMemoryV2` saat game berjalan; cocokkan dengan layout header di R7-10.
3. Jalankan game non-AC, set limit lewat Sokara, cek di UI RTSS bahwa limit pada profil game benar-benar berubah tanpa restart (jawaban 1).
4. Ubah limiter mode di UI RTSS, bandingkan diff berkas profil untuk memastikan arti nilai `SyncLimiter` (0/1/2/3) sebelum menyatakan "Async" di UI.
5. PresentMon: `PresentMode` dengan RTSS mati vs hidup (R7-15 / jawaban 5.2).
6. Mesin bersih (VM) tanpa VC++ redist: konfirmasi perilaku R7-07 dan preflight.
7. Cold start RTSS pada drive lambat: ukur waktu sampai `RTSSSharedMemoryV2` ada (menetapkan timeout R7-06).
8. Uji tiap game anti-cheat secara terpisah dengan akun uji. Hasilnya menentukan isi daftar `ac_policy`. Jangan diubah menjadi klaim "aman" di UI.

---

## 7. DEFINITION OF DONE

- Mode "rtss": FRTC tidak aktif, terbukti oleh test registry mock dan Doctor `dual_limiter` hijau.
- Mode "amd" dan fps=0: `RTSS.exe` tidak pernah diluncurkan oleh Sokara.
- Game exit, shutdown normal, dan crash + relaunch: limit RTSS kembali ke nilai awal pengguna; byte profil identik dengan backup.
- Instans RTSS eksternal tidak dibunuh, tidak ditimpa Global; limit benar-benar berlaku (readback cocok).
- Tidak ada pemanggilan blokir > 100 ms di GUI thread dari handler RTSS.
- `Profiles/Global.cfg` tidak pernah dibuat; tidak ada file profil dev di `dist`.
- Preflight VC++ memutus opsi "rtss" dengan pesan jelas di mesin tanpa runtime.
- Tidak ada `except: pass` tanpa log di `rtss_pacer_engine.py`; test exception hygiene mencakupnya.
- Tidak ada assert vakum; suite tidak meluncurkan `RTSS.exe` dan tidak menulis ke `bin/rtss` repo.
- `python tests\run_all_tests.py` hijau, jumlah test bertambah sesuai file test baru. Laporkan angka sebenarnya.
