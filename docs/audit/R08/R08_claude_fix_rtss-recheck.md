# AUDIT_FIX_ROUND8_RTSS_RECHECK.md
Sokara Boost Radeon, Round 8. Target: Antigravity. Auditor: Claude.
Scope: verifikasi implementasi Round 7 (`REPORT_AUDIT_ROUND7_FOR_CLAUDE.md`) terhadap kode asli, dan temuan baru.

Dasar: pembacaan langsung `core/pacer_backend.py`, `core/rtss_pacer_engine.py`, `core/ac_policy.py`, `core/session_journal.py`, `core/__init__.py`, `core/sokara_doctor.py`, `ui/__init__.py`, `RadeonBoost.spec`, 8 file test baru, `tests/test_exception_hygiene_scan.py`, disassembly `core/frame_pacer.pyc` dan `core/frtc_engine.pyc`. Saya tidak menjalankan test suite (sandbox Linux), jadi angka "416/416" tidak saya verifikasi. Banyak test lulus karena memock tepat bagian yang rusak (lihat Section 3).

---

## 0. VERDICT: KLAIM LAPORAN vs KODE

| Klaim di laporan R7 | Fakta di kode |
|---|---|
| Anti-cheat policy memaksa game AC ke AMD FRTC | Tidak pernah aktif di jalur produksi. `get_active_game_info` tidak didefinisikan di mana pun, jadi `game_exe` selalu `""` (R8-01). |
| Mode `rtss` menetralkan FRTC | Hanya `FRTC_TargetFPS` dan `KMD_MaxFrameRate` yang dinolkan. `FRTC_Enable=1` tetap tertulis (R8-02). |
| Fallback ke FRTC saat RTSS gagal / game AC | Fallback diveto oleh wrapper registry, hasilnya TANPA limiter sama sekali (R8-02). |
| Backup byte-exact + restore | Backup ditimpa pada setiap apply. Yang "dipulihkan" adalah state Sokara sendiri (R8-03). |
| Graceful shutdown | `pacer_backend.shutdown()` tidak dipanggil dari mana pun (tidak ada atexit, tidak ada closeEvent) (R8-04). |
| WAL journal | Bukan write-ahead, dan baca-ubah-tulis berjalan di luar lock (R8-06). |
| Doctor: Dual Limiter PASS | Check memanggil `read_profile_limit` dan `read_amd_hardware_fps_cap` yang tidak ada. AttributeError ditelan, nilai 0, selalu PASS (R8-07). |
| `readback_fps` | Diisi `int(target_fps)` tanpa membaca balik apa pun (R8-08). |
| Higiene eksepsi | `("core/rtss_pacer_engine.py", "*")` masuk allowlist wildcard. Test lulus tanpa memeriksa file ini (R8-15). |

---

## 1. ATURAN MUTLAK

Sama seperti Round 7. Tambahan Round 8:
1. Setiap klaim "selesai" harus punya test yang GAGAL jika fiturnya dicabut (uji negatif). Test yang memock fungsi yang sedang diuji tidak dihitung.
2. Tidak ada heuristik "test environment" di kode produksi (R8-05).
3. Keputusan engine disimpan di satu tempat (router) dan dibaca semua lapisan lain. Tidak ada lapisan yang menghitung ulang `effective_engine()` dengan argumen lebih sedikit (R8-02).

---

## 2. TABEL TEMUAN

| ID | Severity | File | Ringkasan |
|---|---|---|---|
| R8-01 | Critical | `core/__init__.py` 530-543, `rtss_pacer_engine.py` 430, `session_journal.py` 495 | `get_active_game_info` tidak ada. `game_exe` selalu kosong. AC policy mati, RTSS selalu menulis profil Global. |
| R8-02 | Critical | `core/__init__.py` 579-657 | Wrapper FRTC menghitung ulang engine tanpa `game_exe`: veto fallback. `FRTC_Enable` tidak dinolkan. Backup registry diambil SETELAH nilai ditimpa. |
| R8-03 | High | `rtss_pacer_engine.py` 544-590, 728, 803-856 | Backup profil ditimpa tiap apply. `release_limit` tidak me-restore. Profil game lain tidak dirilis. |
| R8-04 | High | `pacer_backend.py`, `rtss_pacer_engine.py` | RTSS tidak pernah dihentikan saat game exit / mode amd / app exit. Hook sudah ter-inject saat game AC berikutnya start. `shutdown()` tidak dipanggil. |
| R8-05 | High | `rtss_pacer_engine.py` 57-66, `session_journal.py` 67, `core/__init__.py` 1455 | `is_test_environment()` memakai `"unittest" in sys.modules`. Jika terpicu di build rilis: RTSS tidak pernah jalan, sukses palsu. |
| R8-06 | High | `rtss_pacer_engine.py` 387-401, 775-787; `session_journal.py` 587-606 | Jurnal bukan write-ahead, race baca-ubah-tulis, orphan RTSS tak terpulihkan, AB-BA deadlock jurnal/RTSS. |
| R8-07 | High | `core/sokara_doctor.py` 433-535, 1453-1520 | Check dual_limiter dan stale selalu PASS. Repair menghapus registry tanpa backup. |
| R8-08 | Med | `pacer_backend.py` 139-159, `rtss_pacer_engine.py` 684-800 | `success` selalu True, `readback_fps` palsu, `release_limit` menimpa SyncLimiter user, `UpdateProfiles` hilang di cabang DLL. |
| R8-09 | Med | `rtss_pacer_engine.py` 345-416, 645-677 | `_RTSS_LOCK` ditahan 6 detik+, `process_iter` mahal tiap 100 ms, DLL hooks di-cache untuk direktori pertama, provisioning rapuh. |
| R8-10 | Med | `rtss_pacer_engine.py` 293-342 | Snapshot/cleanup Vulkan layer hanya view 64-bit. Tidak simpan data/type. Cleanup tidak jalan bila proses sudah mati. |
| R8-11 | Med | `rtss_pacer_engine.py` 419-505 | WM_CLOSE belum terbukti menutup RTSS (kemungkinan hanya ke tray), lalu jatuh ke `kill()`. Test graceful vakum. |
| R8-12 | Med | `ui/__init__.py` 1237-1381 | Thread per klik tanpa coalescing, fps dari spin box, `game_exe` tidak diteruskan, hasil `success` palsu, tooltip klaim tak terbukti. |
| R8-13 | Med | `pacer_backend.py` 25-65 | `effective_engine()` mencatat log tiap panggilan dari polling/watchdog. Preflight dievaluasi dua kali per panggilan. |
| R8-14 | Low | `rtss_pacer_engine.py` 863-953 | Bounds shared memory memakai konstanta 65536. Cache mengabaikan `target_pid`. Mengambil entri pertama. |
| R8-15 | Low | `RadeonBoost.spec`, `tests/*` | Spec belum diubah. Allowlist wildcard. Test packaging menyentuh registry nyata. Profil dev ikut di-provision. |

---

## 3. DETAIL TEMUAN

### R8-01 `get_active_game_info` tidak ada (Critical)

**Bukti.** Pencarian di seluruh repo: nama itu hanya dipakai (`core/__init__.py` 534-535, `rtss_pacer_engine.py` 430-431, `session_journal.py` 495-496), TIDAK didefinisikan di `core/realtime_game_sentinel.py`. Semua pemakainya membungkus impor dengan `except Exception: pass`, jadi tidak ada error terlihat.

**Dampak berantai.**
1. `_hardened_apply_hot_pacing` (core/__init__ 530-543): `game_exe` tetap `""`. Router `pacer_backend.apply(fps, game_exe="")`. `ac_policy` tidak pernah diperiksa. Game ber-anti-cheat dilimit lewat RTSS seperti game lain.
2. `get_profile_target("")` = `Global`, maka limit RTSS ditulis ke profil Global dan berlaku ke SEMUA aplikasi ter-hook (butir R7-04 nomor 1 tidak terpenuhi).
3. Guard di `stop_rtss` ("jangan hentikan saat game aktif") dan di `reconcile_startup_recovery` ("tunda jika game aktif") tidak pernah bekerja.
4. Semua test AC memanggil `effective_engine(game_exe="Valorant.exe")` langsung, melewati jalur nyata, jadi tetap hijau.

**Perbaikan.**
- Tambah di `core/realtime_game_sentinel.py` (tingkat modul):
  ```python
  def get_active_game_info() -> dict:
      inst = _SENTINEL_INSTANCE
      if inst is None or not getattr(inst, "active_pid", 0):
          return {"active": False}
      return {"active": True, "pid": inst.active_pid,
              "proc_name": inst.active_proc_name, "title": inst.active_game_title,
              "create_time": <psutil create_time, di-cache saat deteksi>}
  ```
  Atribut yang ada: `active_pid`, `active_proc_name`, `active_game_title` (baris 200-202, 350-352, 396-398). Ambil lewat salinan atomik, tanpa lock panjang.
- Di `_hardened_apply_hot_pacing`: jika `game_exe` kosong dan ada kwarg `pid`, turunkan nama via `psutil.Process(pid).name()` (AccessDenied -> catat, JANGAN dianggap bukan-AC; lihat R8-04).
- Ganti ketiga `except Exception: pass` pada pemakaian dengan log `flight_recorder` (sekali per jenis, tanpa spam).
- Jika game tidak diketahui, JANGAN menulis profil Global. Gunakan FRTC (aman) atau minta konfirmasi (R7-04).

**Test negatif** `tests/test_rtss_ac_e2e.py`: set `_SENTINEL_INSTANCE` mock dengan `active_proc_name="VALORANT-Win64-Shipping.exe"`, panggil `frame_pacer.apply_hot_pacing(144)` (jalur nyata, tanpa memock router), dan assert: `set_rtss_pacing` tidak dipanggil, tidak ada penulisan berkas profil RTSS, registry FRTC (mock `winreg`) menerima 144. Hapus fungsi dari sentinel -> test harus GAGAL.

### R8-02 Wrapper FRTC: veto fallback, `FRTC_Enable`, urutan backup (Critical)

**Bukti.** `_hardened_set_amd_hardware_pacing` (core/__init__ 579-657):
1. Baris 611-613: `if pacer_backend.effective_engine() == "rtss" and target_fps > 0: target_fps = 0`. Dipanggil TANPA `game_exe` dan tanpa mengetahui keputusan router.
   - Router memutuskan `amd` karena game AC (setelah R8-01 diperbaiki) atau karena RTSS gagal (`apply` baris 128-137). Router memanggil `_frtc_on(fps)`. Wrapper menghitung ulang dari setting `frame_pacer_engine == "rtss"` dan MENOLKAN target. Hasil: game AC / RTSS-gagal berjalan TANPA limiter apa pun, dan `apply` melaporkan `success: True`.
2. Disassembly `frame_pacer.set_amd_hardware_pacing` (pyc) menulis `FRTC_Enable=1` (HKLM tiap adapter dan HKCU\Software\AMD\DVR) bersama `KMD_EnableFlipQueue`, Chill, `AntiLag`, `KMD_EnableAntiLag`, `TurboSync` pada cabang fps>0. Wrapper hanya menolkan `FRTC_TargetFPS`, `KMD_MaxFrameRate` (HKLM) dan `FRTC_TargetFPS` (HKCU). Pada mode rtss: `FRTC_Enable=1` dengan target 0. Perilaku driver pada kombinasi itu tidak diketahui, dan `query_amd_hardware_fps_cap` hardened berbohong `frtc_enabled: False`.
3. Urutan: `res = _orig_set_amd_hardware_pacing(...)` dipanggil DULU (menulis nilai asli ke registry dengan `winreg.SetValueEx` mentah), baru `safe_registry_apply(...)`. `safe_registry_apply` membaca "nilai lama" SETELAH ditimpa orig, lalu menyimpannya sebagai backup (idempoten, tidak menimpa backup berikutnya). Backup berisi nilai buatan Sokara, bukan nilai asli pengguna. Aturan 4 ("baca nilai lama, simpan, baru tulis; restore nilai persis") tidak terpenuhi untuk kunci FRTC/Chill. Penulisan mentah HKCU (`ChillEnabled`, `FRTC_*`, `AntiLag`, `TurboSync`, `FRTC_Enable`) tidak punya backup sama sekali.

**Perbaikan.**
1. `pacer_backend` menyimpan keputusan terakhir (`_DECISION = {"engine": ..., "game_exe": ..., "ts": ...}` di bawah `_ROUTER_LOCK`) dan menyediakan `current_engine()`. Wrapper dan `verify_amd_hardware_pacing`, `query_amd_hardware_fps_cap`, `get_frame_pacer_status` memakai `current_engine()`, BUKAN `effective_engine()`. Jika `_DECISION` kosong/kedaluwarsa, hitung dengan `game_exe` dari sentinel.
2. Pada keputusan `rtss`: panggil orig dengan fps 0 (jalur uncapped menulis `FRTC_Enable=0`), jangan memanggilnya dengan fps asli lalu menimpa. Jika harus tetap memanggil orig dengan fps untuk efek samping lain (FlipQueue/telemetri), tulis eksplisit `FRTC_Enable=0` + target 0 di HKLM dan HKCU sesudahnya, lewat `safe_registry_apply`.
3. Ambil backup SEBELUM orig: pada panggilan pertama, snapshot (via `safe_registry_apply` dengan nilai tulis = nilai sekarang, atau fungsi `snapshot_registry_value` baru) semua kunci yang akan disentuh: `KMD_EnableChill`, `ChillEnabled`, `ChillMinFPS`, `ChillMaxFPS`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`, `FRTC_Enable`, `KMD_EnableFlipQueue`, `FlipQueueSize`, `AntiLag`, `KMD_EnableAntiLag`, `TurboSync` untuk setiap adapter AMD, ditambah semua nilai HKCU\Software\AMD\DVR di atas. Gunakan `NOT_PRESENT` bila tidak ada. Setelah itu orig boleh menulis.
4. Pengecualian `FRTC` tidak boleh diteruskan sebagai `except: pass`; log kegagalan.

**Test negatif** `tests/test_pacer_frtc_wrapper.py`: (a) setting `rtss`, keputusan router `amd` (AC) -> wrapper menulis target asli; (b) RTSS gagal -> FRTC aktif; (c) keputusan `rtss` -> `FRTC_Enable==0` dan target 0 di HKLM/HKCU (mock `winreg` mencatat semua `SetValueEx`); (d) backup pertama berisi nilai SEBELUM tulis (state awal dimock non-nol) dan restore mengembalikan nilai itu.

### R8-03 Backup profil, restore, profil basi (High)

**Bukti.**
- `set_rtss_pacing` baris 728 memanggil `backup_profile(...)` pada SETIAP apply. `backup_profile` menyalin ke berkas baru berstempel ms dan menimpa `settings_store["backup_rtss_profile_<file>"]` dengan path terbaru. Pada apply ke-2 yang di-backup adalah profil yang SUDAH berisi `Limit=120` dari apply ke-1. Backup asli tidak tertunjuk lagi. Akibatnya `restore_profile` (dipakai `reconcile_startup_recovery`) memulihkan limit Sokara sendiri. Berkas backup menumpuk tanpa batas (apply dipanggil ulang oleh sentinel/watchdog).
- Test `test_backup_and_restore_profile` hanya memanggil backup sekali, sehingga bug tidak terdeteksi.
- `release_limit` menolkan `Limit` lewat DLL dan `patch_profile_file(limit_fps=0)`; TIDAK memanggil `restore_profile`. Nilai asli pengguna (mis. cap sendiri di Global) hilang pada release pertama.
- `release_limit(game_exe)` hanya menyentuh profil game saat ini. Profil game lain yang pernah dilimit tetap `Limit=N` (R7-03 butir 1 meminta iterasi `touched_profiles`).
- `patch_profile_file` memiliki argumen default `sync_limiter=0` dan selalu menulis `SyncLimiter`, sehingga setiap release/patch menimpa pilihan limiter pengguna.

**Perbaikan.**
1. `backup_profile`: JANGAN menimpa jika `settings_store["backup_rtss_profile_<file>"]` sudah menunjuk berkas yang ada. Satu backup per profil sampai restore terverifikasi (pola `registry_backup`). Untuk profil yang belum ada: catat `created_by_sokara=true`, jangan hapus (aturan 2); pada restore set `Limit=0` atau pindahkan ke `backups/rtss_created_by_sokara/`.
2. Hash backup (sha256) disimpan di jurnal; restore memverifikasi hash dan memakai `_atomic_write_file`/`os.replace`.
3. `release_limit` dan `release_all`: iterasi SEMUA `touched_profiles` dari jurnal -> `restore_profile`, lalu bersihkan daftar dan `limit_active=False`. Jika mode attach (instans eksternal) dan backup tidak ada: JANGAN menulis nol ke profil milik user; tidak melakukan apa pun dan log.
4. `patch_profile_file(profile_path, limit_fps=None, sync_limiter=None, stealth_osd=None)`: hanya key yang diberikan yang diubah.
5. Retensi backup: simpan hanya yang masih ditunjuk settings; bersihkan sisanya ke `backups/` setelah restore sukses (jangan hapus).

**Test negatif**: apply 3 kali -> restore -> byte identik dengan profil asli. Tulis dua profil game, release_all -> keduanya kembali ke asli. Profil dengan `SyncLimiter=2` tetap 2 setelah release.

### R8-04 Siklus hidup RTSS vs anti-cheat (High)

**Bukti.**
- `pacer_backend.shutdown()` tidak dipanggil di mana pun (pencarian `shutdown(` dan `atexit` nihil). Setelah app ditutup normal: limit tetap di profil, `RTSS.exe` hidup, layer Vulkan tetap.
- Setelah game non-AC dimainkan dengan RTSS, `release_all` hanya menolkan limit. RTSS terus berjalan. Ketika game ber-anti-cheat start berikutnya, hook RTSS (loader/ImplicitLayer) sudah aktif di sistem dan meng-inject saat proses game dibuat. Keputusan "amd" yang baru diambil sentinel SETELAH game terdeteksi tidak melepas hook. Kebijakan AC pada praktiknya hanya melindungi sesi pertama sebelum RTSS pernah diluncurkan.
- Mode `amd` tidak menghentikan RTSS milik Sokara (butir R7-02 poin akhir tidak diimplementasikan).
- Peluncuran RTSS terjadi tanpa memeriksa apakah layanan/driver anti-cheat sedang aktif.

**Perbaikan.**
1. Wire: `atexit.register(pacer_backend.shutdown)` di `main.py` + panggilan di jalur close/quit MainWindow (non-blocking, sesuai aturan Round 5; panggil di thread pendek dengan timeout 3 s, tanpa `wait()` di GUI thread).
2. `release_all()`: jika tidak ada game aktif (`get_active_game_info()["active"] == False`) dan RTSS milik Sokara (owned) berjalan, hentikan graceful (R8-11) setelah restore profil. Mode `amd`: sama, kecuali ada game non-AC yang sedang aktif dengan opt-in.
3. `ensure_rtss_running` menolak peluncuran jika sinyal anti-cheat aktif: layanan `vgc`/`vgk`, `EasyAntiCheat`/`EasyAntiCheat_EOS`, `BEService`, driver `BEDaisy`, proses `EasyAntiCheat*.exe`, `BEService*.exe`, `vgc.exe`, atau game AC terdaftar di library pengguna dengan mode "AC-safe" menyala (setting baru, default ON). Peluncuran RTSS hanya untuk game non-AC yang jelas dikenali dan sebelum game itu jalan bila memungkinkan.
4. `AccessDenied` saat membaca proses game: perlakukan sebagai "mungkin AC" -> engine `amd`, bukan sebagai "bukan AC".
5. Cakupan `ac_policy` (jawaban pertanyaan 4):
   - Pencocokan nama persis tidak menangkap launcher hibrida (Steam -> launcher pihak ketiga -> game) maupun nama exe yang tidak ada di daftar. Contoh celah: `bf6.exe` (verifikasi nama sebenarnya di folder game), `DeltaForceClient-Win64-Shipping.exe` (verifikasi), dan seluruh judul `*-Win64-Shipping.exe` dengan EAC.
   - Tambah heuristik marker: folder/berkas di direktori exe atau induknya: `EasyAntiCheat`, `EasyAntiCheat_EOS.exe`, `BattlEye`, `BEService*.exe`, `vgc`, `ACE*`, `Anti-Cheat*`, `Javelin`/`EAAntiCheat*`. Dan pohon proses: induk/anak (psutil) yang cocok daftar AC.
   - Satukan dengan `dynamic_scheduler.STRICT_ANTICHEAT_PATTERN` (sumber kebenaran tunggal). Saat ini dua daftar berbeda.
   - `get_anti_cheat_provider` memakai `in` substring ("cod" cocok `vscode.exe`/`codemeter.exe`, "rust" cocok `rustdesk.exe`, "apex"). Hanya untuk label, tapi benahi dengan peta nama persis.
   - Entri generik `bootstrapper.exe`, `df.exe` menimbulkan false positive.
   - `cs2.exe`/`dota2.exe` ditandai AC (VAC bukan kernel AC): pastikan ini keputusan sadar. Dampaknya RTSS tidak pernah dipakai untuk CS2.

**Test negatif**: (a) `shutdown` terpanggil dari jalur quit (spy); (b) setelah apply RTSS lalu `release_all` tanpa game aktif -> `stop_rtss` dipanggil (RTSS owned); (c) layanan AC aktif (mock `psutil.win_service_get`/proses) -> `ensure_rtss_running` tidak memanggil `Popen`; (d) exe tidak dikenal dengan folder `EasyAntiCheat` di sebelahnya -> `is_anti_cheat_protected` True (gunakan `tmp_path` sintetis).

### R8-05 Heuristik test-environment di produksi (High)

**Bukti.** `is_test_environment()` (rtss engine 57-66) True jika `"unittest"` atau `"pytest"` ada di `sys.modules`, atau modul bernama `test_*` / mengandung `"tests."`. Pola yang sama di `session_journal.py` 67 dan `core/__init__.py` 1455. Jika modul apa pun di build rilis mengimpor `unittest` (banyak pustaka melakukannya secara tidak langsung), maka: `ensure_rtss_running` tidak pernah meluncurkan RTSS, runtime dir menjadi `core/rtss_test_runtime` (di dalam `_MEIPASS`), `set_rtss_pacing` memalsukan `running=True` dan melaporkan `applied=True`, dan profil/backup/jurnal pindah ke direktori uji. Tidak ada error terlihat.

**Perbaikan.** `is_test_environment()` = `os.environ.get("SOKARA_TEST") == "1" and not getattr(sys, "frozen", False)`. Hapus pengecekan `sys.modules`. Satu fungsi bersama di modul kecil `core/_env.py`, dipakai ketiga lokasi. Di jalur test, jangan memalsukan `applied=True`: kembalikan `via="test-sandbox"` yang eksplisit.

**Test negatif**: dengan `sys.modules["unittest"]` ada tetapi `SOKARA_TEST` tidak diset dan `sys.frozen=True` (monkeypatch) -> `is_test_environment()` False dan `get_rtss_runtime_dir()` mengarah ke `%LOCALAPPDATA%`.

### R8-06 Jurnal: bukan write-ahead, race, orphan, deadlock (High)

**Bukti.**
1. `ensure_rtss_running` memanggil `Popen` DULU, baru menulis jurnal. `set_rtss_pacing` menambal profil DULU, baru menulis `touched_profiles`/`limit_active`. Crash di antara keduanya meninggalkan RTSS atau limit yang tidak tercatat.
2. Dua tempat memakai `read_journal()` lalu `write_journal()` tanpa memegang `_JOURNAL_LOCK` (rtss engine 389-399, 777-785, 844-849). Thread lain (sentinel/scheduler memanggil `record_*` yang berlock) bisa menyisipkan perubahan di antara baca dan tulis; tulisan RTSS menimpa dengan snapshot basi (kehilangan `deprioritized_processes`, `services_stopped`, `gpu_floor_locked`). Jurnal itu memuat state pemulihan service/GPU: kehilangannya berarti service tetap berhenti setelah crash (gejala Round 5).
3. `ensure_rtss_running` mengganti `cur["rtss"]` seluruhnya (hilang `touched_profiles`), tidak menyetel `dirty=True`.
4. `reconcile_startup_recovery` memulihkan RTSS hanya bila `limit_active` True. Alur normal: release -> `limit_active=False` -> RTSS owned tetap hidup -> app crash -> jurnal `launched_pid` ada tetapi dilewati -> RTSS yatim dan layer Vulkan tertinggal.
5. AB-BA: `reconcile_startup_recovery` memegang `_JOURNAL_LOCK` lalu memanggil `rtss_pacer_engine.resolve_active_rtss()`/`stop_rtss()` (butuh `_RTSS_LOCK`). Sebaliknya `set_rtss_pacing`, `ensure_rtss_running`, `stop_rtss` memegang `_RTSS_LOCK` lalu `session_journal.read_journal()`/`write_journal()` (butuh `_JOURNAL_LOCK`). Dua thread dengan urutan berlawanan = deadlock. Probabilitas rendah (reconcile jalan sekali di startup), tetapi apply otomatis dari autostart/sentinel bisa tumpang tindih dengan reconcile. Jawaban pertanyaan 1: tidak ada deadlock antara `_ROUTER_LOCK` dan `_RTSS_LOCK` (urutan konsisten Router -> RTSS), tetapi ada AB-BA antara `_JOURNAL_LOCK` dan `_RTSS_LOCK`.
6. `record_rtss_limit_active`/`record_rtss_limit_released` sudah ada dan berlock, tetapi engine tidak memakainya.

**Perbaikan.**
- API jurnal atomik: `session_journal.update_rtss(mutator: Callable[[dict], None], *, intent: Optional[str] = None) -> bool`, seluruhnya di bawah `_JOURNAL_LOCK`, set `dirty=True`, `fsync`. Semua modul memakai API ini, tidak ada `read_journal()+write_journal()` manual di luar session_journal.
- Write-ahead: sebelum `Popen` tulis `intent="launch"` + stempel waktu; sebelum menambal profil tulis `intent="patch:<file>"` + hash backup. Setelah sukses, tulis hasil (pid+create_time, touched). Reconcile memperlakukan `intent` yang tidak selesai sebagai "perlu pemulihan".
- `reconcile_startup_recovery`: kondisi RTSS = `limit_active or launched_pid or intent`. Salin metadata di bawah lock, LEPAS lock, baru panggil `restore_profile`/`stop_rtss` (tidak ada pemanggilan eksternal sambil memegang `_JOURNAL_LOCK`). Perbarui jurnal sesudahnya via API atomik.
- `stop_rtss` ketika proses sudah mati: tetap jalankan cleanup Vulkan dan hapus metadata jurnal.

**Test negatif**: (a) thread A menjalankan `record_deprioritized_processes_batch` berulang sambil thread B menjalankan `set_rtss_pacing` (mock) 200 kali -> tidak ada pembaruan hilang; (b) reconcile dan `set_rtss_pacing` dari dua thread dengan timeout 5 s (deteksi deadlock); (c) jurnal `limit_active=False, launched_pid=X` -> reconcile memanggil `stop_rtss`; (d) crash di antara `Popen` dan jurnal disimulasikan (intent tersimpan) -> reconcile membersihkan.

### R8-07 Doctor R7-15 inert (High)

**Bukti.**
- `sokara_doctor.py` 436-441 memanggil `frtc_engine.read_amd_hardware_fps_cap()` dan `rtss_pacer_engine.read_profile_limit()`. Fungsi pertama tidak ada di `frtc_engine.pyc` (isinya: `set_amd_hardware_fps_cap`, `query_amd_hardware_fps_cap`, `sync_external_frtc_to_pacer`, `detect_conflicting_limiters`, `_write_vrr_global_disable`). Fungsi kedua tidak ada di rtss engine. Keduanya melempar AttributeError yang ditelan `except Exception: pass`, nilai 0. `dual_limiter` dan `rtss_stale_limit` TIDAK MUNGKIN gagal. Laporan "Dual Limiter: PASS" tidak berarti apa-apa.
- Check 3 `rtss_checks` dibungkus `try` besar: kegagalan impor membuang semua check tanpa jejak.
- `resolve_res.get("source")` tidak pernah ada.
- `repair_rtss_vk_layers` memanggil `winreg.DeleteValue` pada nilai ImplicitLayers yang berisi "rtss" dan filenya tidak ada, tanpa backup. Itu menghapus nilai milik pengguna/instalasi lain (mis. sisa RTSS sistem), melanggar aturan 4.
- `repair_dual_limiter` memakai `settings_store["target_fps"]` (default 120), padahal key aktif di kode lain `frame_pacer_target_fps`. Re-apply bisa menetapkan FPS salah.

**Perbaikan.**
- Implementasikan `read_amd_hardware_fps_cap()` (baca HKLM per adapter AMD: `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`; HKCU DVR yang sama; kembalikan efektif = enable and target>0) dan `read_profile_limit(game_exe="")` (baca `FramerateLimit` lewat `GetProfileProperty` bila RTSS jalan, atau parse berkas profil aktif; iterasi `touched_profiles`). Doctor mendeteksi konflik juga bila `FRTC_Enable=1` walau target 0 (lihat R8-02).
- Hapus `except Exception: pass` pembungkus; satu check gagal tidak boleh menggugurkan yang lain; tampilkan `status: "ERROR"` dengan pesan.
- `repair_rtss_vk_layers`: backup (hive, view, name, type, data) ke `settings_store` sebelum `DeleteValue`; hanya entri yang menunjuk direktori runtime Sokara atau yang berkas JSON-nya tidak ada DAN tidak ada di snapshot awal.
- `repair_dual_limiter`: ambil fps dari `frame_pacer_target_fps`; teruskan `game_exe` dari sentinel.

**Test negatif**: injeksi konflik (registry mock `FRTC_Enable=1,Target=120` + profil RTSS `Limit=120`) -> check HARUS `FAIL`. Hapus implementasi reader -> check berstatus `ERROR`, bukan PASS.

### R8-08 Hasil palsu dan `UpdateProfiles` (Med)

**Bukti.**
- `pacer_backend.apply` mengembalikan `"success": True` di semua cabang (baris 139-159) walau RTSS gagal dan `_frtc_on` gagal. UI (`_hardened_fix_anomaly_clicked`) menampilkan "berhasil".
- `set_rtss_pacing`: `readback_fps = int(target_fps) if applied` (baris 772) = target, bukan hasil baca. `applied = applied_via_dll or file_patched`: sukses bila berkas tertulis walau RTSS tidak memuatnya (misal instans eksternal tak terdeteksi, profiles_dir salah).
- Cabang DLL memanggil `UpdateProfiles()` sebelum patch berkas; patch `SyncLimiter` sesudahnya tidak diikuti `UpdateProfiles` (hanya cabang non-DLL). SyncLimiter tidak sampai ke RTSS yang berjalan. (Properti `SyncLimiter` memang tidak ada di tabel properti DLL; jalur berkas satu-satunya, sehingga `UpdateProfiles` wajib setelah patch.)
- `_frtc_off()` hasilnya diabaikan; dilanjutkan ke RTSS walau FRTC mungkin masih aktif.
- `r_limit != 0` hanya memeriksa `FramerateLimit`. `GetProfileProperty` diberi signature tetapi tidak dipakai.

**Perbaikan.** Readback: `dll.GetProfileProperty(b"FramerateLimit", byref(buf), 4)` dan bandingkan; `readback_fps` = nilai baca atau `None`. `applied` = readback cocok (DLL) atau (parse berkas setelah tulis cocok DAN RTSS running). `apply` mengembalikan `limiter_active: bool`, `engine_effective`, `warnings: []`, dan `success = limiter_active`. Verifikasi `_frtc_off()` dengan `read_amd_hardware_fps_cap()` sebelum mengaktifkan RTSS; jika gagal, batalkan dan log. `UpdateProfiles()` dipanggil setelah semua penulisan berkas.

**Test negatif**: DLL mock yang mengembalikan nilai berbeda saat readback -> `applied False`, `success False`. RTSS tidak berjalan, tidak ada limiter lain -> `success False`.

### R8-09 Lock panjang, scan proses mahal, DLL cache, provisioning (Med)

**Bukti.**
- `ensure_rtss_running` menahan `_RTSS_LOCK` sampai 6 detik, memanggil `provision_rtss_runtime()` (hingga 1245 file `copy2`/`copytree`) dan mem-poll `is_rtss_running()` tiap 100 ms. `is_rtss_running()` -> `resolve_active_rtss()` -> `psutil.process_iter(["name","exe","pid","create_time"])`; mengambil `exe` untuk seluruh proses (AccessDenied untuk proses terlindungi) jauh lebih mahal dari `name`. Dilakukan saat game sedang diluncurkan. `release_limit` (sentinel thread, game exit) dan pemanggil `is_rtss_running()` lain (doctor, polling) ikut tertahan bila lock dipegang.
- `resolve_active_rtss` dipanggil dari setiap `set_rtss_pacing`, `release_limit`, dan di loop poll.
- `_get_hooks_dll(bin_dir)` meng-cache DLL pertama di global `_RTSS_HOOKS_DLL`. Mode attach ke RTSS eksternal berversi lain memakai DLL runtime Sokara (versi struct/protokol berbeda) atau sebaliknya. DLL termuat mengunci berkas `RTSSHooks64.dll` di runtime dir sehingga pembaruan `provision_rtss_runtime` gagal `PermissionError` untuk seluruh batch (satu `try` di luar loop).
- Provisioning menyalin `Profiles/Config`, `Profiles/Global` dari bundel (profil dev) ke runtime pengguna (lihat R8-15).

**Perbaikan.**
- Provisioning dijalankan sekali di startup (thread latar) dan terpisah dari jalur apply; per-file `try/except` + log; tulis ke `.tmp` lalu `os.replace`; tanda versi (`runtime_version.json`).
- Deteksi proses: `psutil.process_iter(["name"])` saja, ambil `exe` hanya untuk proses yang cocok. Jangan polling `process_iter` pada loop peluncuran; tunggu `OpenFileMappingW("RTSSSharedMemoryV2")` dan `psutil.pid_exists(launched_pid)`, interval 100-250 ms.
- Jangan menahan `_RTSS_LOCK` selama menunggu. Gunakan flag `_LAUNCHING` (event) di bawah lock singkat; thread lain menunggu event dengan timeout.
- Cache DLL per `bin_dir` (dict), muat DLL dari direktori instans aktif; panggil `FreeLibrary` saat berganti.

**Test**: `ensure_rtss_running` dengan `Popen` dimock lambat -> `release_limit` dari thread lain selesai < 200 ms. `process_iter` dipanggil dengan atribut `["name"]` (spy).

### R8-10 Vulkan ImplicitLayers (Med)

**Bukti.** `_snapshot_vulkan_implicit_layers` hanya membuka `SOFTWARE\Khronos\Vulkan\ImplicitLayers` pada HKCU dan HKLM pandangan 64-bit. `RTSS.exe` 32-bit memakai `RTSSVkLayer32.json` yang ditulis ke `WOW6432Node` (pandangan 32-bit) oleh proses 32-bit; Sokara 64-bit tidak mencakupnya (doctor memeriksa `WOW6432Node` secara eksplisit, engine tidak). Snapshot menggabungkan nama dari dua hive menjadi satu list tanpa hive/type/data; entri yang sama di hive berbeda tidak terbedakan. Disimpan di jurnal dengan nama field `vk_layer_added` (isinya snapshot yang sudah ada). Cleanup hanya jalan di akhir `stop_rtss` yang sukses; tidak jalan bila proses sudah mati, atau jika `stop_rtss` ditolak (game aktif). `winreg.DeleteValue` di sini sah hanya untuk entri yang asalnya `NOT_PRESENT` (aturan 4), tetapi kondisi itu dihitung dari list gabungan.

**Perbaikan.** Snapshot per `(hive, view[KEY_WOW64_64KEY|KEY_WOW64_32KEY], name, type, data)` ke `settings_store` (`backup_rtss_vk_<hive>_<view>`) dan jurnal; ganti nama field menjadi `vk_layers_before`. Cleanup: hapus hanya entri yang tidak ada di snapshot DAN path-nya di bawah direktori runtime Sokara; jalankan juga dari `reconcile_startup_recovery` bila RTSS sudah mati. Verifikasi di PC (Section 5, butir 1) apakah RTSS benar menulis ke HKLM.

**Test**: registry dimock dengan dua view. Entri milik user di HKCU tidak dihapus walau namanya ada di HKLM snapshot. `test_vulkan_implicit_layer_cleanup_logic` saat ini memanggil fungsi pada registry Windows NYATA dengan `KEY_ALL_ACCESS`; ganti dengan mock.

### R8-11 Penutupan RTSS (Med)

**Bukti.** `stop_rtss` mengirim `WM_CLOSE` ke semua jendela PID lalu menunggu 2,5 s, dan jatuh ke `kill()` bila belum keluar. Perilaku RTSS terhadap `WM_CLOSE` pada jendela utama belum terverifikasi (aplikasi seperti ini umumnya menyembunyikan diri ke tray saat ditutup). Jika demikian, jalur nyata selalu berakhir di `kill()`. Test `test_stop_rtss_graceful_wm_close` memock seluruh `ctypes`; callback `EnumWindows` tidak pernah dipanggil; `pid_exists` di-side_effect `[True, False, False]`; `kill` tidak dipanggil karena proses "sudah mati", bukan karena WM_CLOSE bekerja. Test lulus tanpa menguji WM_CLOSE.
Jalur `target_pid is None or not pid_exists` mengembalikan `True` sebelum cleanup Vulkan dan reset jurnal.

**Perbaikan.** Verifikasi di PC apakah WM_CLOSE keluar atau menyembunyikan. Jika tidak keluar: gunakan perintah keluar bawaan RTSS bila ada (cek `RTSS.exe /?` atau menu tray; tidak terverifikasi) atau terima `kill()` sebagai kebijakan resmi untuk instans owned dan dokumentasikan risiko hook yatim. Test harus memanggil callback `EnumWindows` sungguhan (stub yang mengeksekusi callback dengan hwnd palsu) dan memeriksa `PostMessageW(hwnd, WM_CLOSE, ...)` dipanggil.

### R8-12 UI handler dan klaim tooltip (Med)

**Bukti dan perbaikan.**
- Tiap klik combo/checkbox membuat `threading.Thread(target=pacer_backend.apply)` baru. Klik cepat menumpuk thread yang masing-masing melakukan loop 16 subkey HKLM, scan proses, tulis profil. Tidak ada coalescing. Hasil akhir cenderung konsisten karena `apply` membaca setting saat dieksekusi, tetapi antrean panjang menahan `_ROUTER_LOCK` dan memperlambat respons. Perbaiki dengan satu worker + last-write-wins (satu `pending` slot, thread tunggal, `Event`).
- `fps` diambil dari `spin_quick_fps` (angka di kotak), bukan target aktif (`frame_pacer_target_fps`). Jika pacer aktif di 144 dan spin berisi 120 (nilai default), mengganti engine menerapkan 120. Gunakan nilai aktif.
- `game_exe` tidak diteruskan dari handler maupun `_hardened_fix_anomaly_clicked`, padahal `_last_detected_pid` tersedia (setelah R8-01, turunkan dari sentinel).
- `res.get("success")` selalu True (R8-08).
- Tooltip "Limiter native driver AMD FRTC di registry. Aman untuk anti-cheat." adalah klaim tidak terbukti; ganti dengan deskripsi faktual ("Limiter di driver AMD; tidak memuat hook overlay").
- Pilihan engine saat preflight gagal: item 0 dinonaktifkan, tetapi `settings["frame_pacer_engine"]` tetap `"rtss"` (hanya indeks combo diubah). Konsisten karena `effective_engine` melakukan fallback, tetapi UI tidak memberi tahu pengguna mengapa. Tampilkan alasan di label status (nama DLL yang hilang dari `preflight["missing"]`).

### R8-13 Spam log dan komputasi di `effective_engine` (Med)

**Bukti.** `effective_engine()` memanggil `flight_recorder.record_event` pada cabang AC dan cabang preflight gagal, dan memanggil `rtss_preflight_ok()` lalu `rtss_preflight()` (dua evaluasi, 4 `os.path.isfile` masing-masing). Fungsi dipanggil dari: `get_frame_pacer_status` (polling UI), `verify_amd_hardware_pacing` (watchdog), `query_amd_hardware_fps_cap`, wrapper `set_amd_hardware_pacing`, dan `apply`. Saat preflight gagal (mesin tanpa VC++) setiap polling menulis `PREFLIGHT_FAIL_AMD` WARN: ring buffer 1000 event cepat terisi sampah sehingga event kritis (crash, restore) terdesak.

**Perbaikan.** `effective_engine()` murni (tanpa logging). Cache preflight (TTL 60 s, satu evaluasi). Log hanya di `apply()` dan hanya saat keputusan berubah (`_DECISION` berbeda dari sebelumnya).

### R8-14 Shared memory (Low)

- Bounds memakai konstanta 65536. Mapping RTSS nyata hampir pasti lebih besar (jangan diasumsikan). Jika kecil/berbeda, Python `mmap` dengan panjang tetap bisa membaca di luar view nyata -> access violation fatal (faulthandler), bukan exception. Jawaban pertanyaan 5: tidak ada overflow buffer Python selama bounds check memakai ukuran view NYATA; saat ini bounds-nya konstanta, jadi tidak aman terhadap RTSS versi lain. Gunakan `OpenFileMappingW`+`MapViewOfFile`+`VirtualQuery` via ctypes dan pakai `RegionSize`.
- Cache 200 ms tidak menyertakan `target_pid`: panggilan untuk PID berbeda dalam jendela itu mendapat hasil PID lain.
- Tanpa `target_pid` mengambil entri pertama dengan `pid > 0` (bisa Discord/browser), bukan game foreground. Pilih berdasarkan sentinel `active_pid`.
- Anotasi `Optional[Dict]` tetapi selalu mengembalikan dict (rapikan).
- Layout header `dwSignature, dwVersion, dwAppEntrySize, dwAppArrOffset, dwAppArrSize` dan offset entri sekarang sesuai dugaan SDK, tetapi test memakai `BytesIO` sintetis buatan sendiri. Itu tidak membuktikan kecocokan dengan RTSS nyata. Verifikasi dengan hex dump (Section 5).

### R8-15 Packaging, test, allowlist (Low)

- `RadeonBoost.spec`: hanya menambah `core.pacer_backend` dan `core.ac_policy` ke hiddenimports. `datas` tetap `('bin/rtss','bin/rtss')` penuh (1245 file, termasuk `Profiles/Global` dan `Profiles/Config` milik dev, ekstraksi tiap start). `provision_rtss_runtime` menyalin kedua berkas profil dev ke runtime pengguna lain bila belum ada. Terapkan butir R7-07 poin 4: keluarkan `Profiles/*` dari `datas`, sediakan template bersih, pertimbangkan folder pendamping.
- `tests/test_exception_hygiene_scan.py` baris 80: `("core/rtss_pacer_engine.py", "*")` mengizinkan SEMUA silent handler di file itu. Masih ada belasan `except Exception: pass` (jurnal, DLL, `stop_rtss`, snapshot/cleanup Vulkan, `UpdateProfiles`). Hapus wildcard; buat entri per fungsi dan log yang tersisa.
- `tests/test_rtss_packaging_preflight.py`: `test_vulkan_implicit_layer_cleanup_logic` menyentuh registry asli; `test_rtss_preflight_structure` tidak memeriksa nilai; `test_runtime_dir_isolated_from_meipass` mengubah global `_RTSS_BIN_DIR` tanpa memulihkannya (mencemari test lain; set kembali di `tearDown`).
- `tests/test_rtss_ac_policy.py`: `test_unprotected_games_identified` melompati EldenRing (yang ada di daftar). Perbaiki dengan mengubah daftar atau menghapus kasus. Tidak ada kasus negatif untuk nama berisi substring ("vscode.exe" harus False untuk provider).
- `tests/test_rtss_lifecycle_journal.py`: `test_record_rtss_limit_lifecycle` dan `test_reconcile_startup_recovery_cleans_orphaned_rtss` memock `read_journal`/`write_journal`/`restore_profile`/`stop_rtss`, sehingga tidak menguji I/O dan lock nyata.

Jawaban pertanyaan 2 (non-elevated): `is_admin` False -> penulisan HKLM dilewati, HKCU\Software\AMD\DVR tetap ditulis. Driver membaca HKLM (KMD_*), HKCU DVR dibaca lapisan Adrenalin; hasilnya nilai tidak sinkron, terutama bila HKLM masih berisi nilai dari sesi elevated sebelumnya. Rilis memakai `uac_admin=True`, jadi ini hanya relevan untuk mode dev/script. Tambahkan flag `hklm_written: bool` ke hasil `set_amd_hardware_pacing`, log WARN sekali saat HKLM dilewati, dan tampilkan di Doctor.

Jawaban pertanyaan 3 (file locking `os.replace`): `os.replace` ke berkas profil yang sedang dibuka proses lain tanpa `FILE_SHARE_DELETE` dapat gagal `PermissionError` (WinError 5/32). `_atomic_write_file` menangkap dan mengembalikan False tanpa retry. Tambahkan retry 3x (50 ms) lalu fallback tulis-di-tempat; kegagalan memberi `applied=False` (R8-08). Verifikasi apakah RTSS/Afterburner membuka berkas profil dengan share delete (Section 5).

---

## 4. URUTAN KERJA

1. R8-01 (sentinel `get_active_game_info`) dan R8-05 (`is_test_environment`), keduanya kecil dan membuka jalur nyata untuk test lain.
2. R8-02 (keputusan router tunggal + wrapper FRTC + backup sebelum tulis).
3. R8-03 (backup sekali, restore, release semua profil).
4. R8-06 (API jurnal atomik, write-ahead, reconcile tanpa lock panjang).
5. R8-04 (wire shutdown/atexit, stop RTSS saat tidak perlu, sinyal AC, perluasan `ac_policy`).
6. R8-08, R8-09, R8-10, R8-11, R8-13, R8-14.
7. R8-07 (reader + doctor yang benar-benar bisa gagal).
8. R8-12, R8-15 (UI worker, spec, hygiene, perbaikan test).
9. Rebuild PyInstaller dan jalankan `python tests\run_all_tests.py`. Laporkan angka nyata dan daftar test baru yang diverifikasi bisa GAGAL saat fitur dicabut.

Jangan menghapus berkas (aturan 2): migrasi dan pembersihan memindahkan ke `backups/`.

---

## 5. VERIFIKASI MANUAL DI PC (tidak dapat dibuktikan dari kode)

1. `reg query "HKLM\SOFTWARE\Khronos\Vulkan\ImplicitLayers"`, `...\WOW6432Node\...`, dan HKCU: entri `VK_LAYER_RTSS` ada di view mana, sebelum dan sesudah RTSS Sokara dijalankan dan dihentikan.
2. Dump header `RTSSSharedMemoryV2` (128 byte) dan ukuran view saat game berjalan (konfirmasi layout dan `AppArrOffset`).
3. Tutup RTSS yang diluncurkan Sokara dengan `WM_CLOSE`: apakah proses keluar atau hanya menyembunyikan jendela.
4. Nilai registry setelah mode rtss: `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate` (HKLM tiap adapter dan HKCU DVR) harus `0/0/0`. Setelah mode amd: `1/N/N`.
5. Jalankan Sokara, mainkan game non-AC dengan RTSS, tutup game, mulai game AC (akun uji): periksa apakah `RTSS.exe` masih berjalan dan apakah `RTSSHooks64.dll` ada di modul game (hanya untuk game non-AC; untuk AC gunakan ketiadaan RTSS sebagai kriteria).
6. Nama exe asli BF6 dan Delta Force dari folder game (untuk daftar `ac_policy`).
7. Apakah RTSS membuka berkas profil dengan `FILE_SHARE_DELETE` (uji `os.replace` saat RTSS/Afterburner berjalan).
8. Selama latihan R8-02: ukur dengan PresentMon bahwa hanya satu limiter aktif (pada mode rtss FRTC nol, pada mode amd RTSS nol).

---

## 6. DEFINITION OF DONE

- `frame_pacer.apply_hot_pacing(fps)` pada jalur nyata untuk game AC: tidak ada tulisan profil RTSS, tidak ada peluncuran RTSS, FRTC = fps.
- Mode rtss: `FRTC_Enable=0`, target 0. Mode amd/AC/RTSS-gagal: FRTC = fps, RTSS limit 0 dan (jika owned dan tidak ada game aktif) RTSS dihentikan.
- App ditutup normal dan setelah crash+relaunch: profil kembali ke byte asli; RTSS owned berhenti; Vulkan layer yang ditambah dibersihkan; jurnal bersih.
- Tidak ada pembaruan jurnal yang hilang di bawah beban dua thread; tidak ada deadlock `_JOURNAL_LOCK`/`_RTSS_LOCK`.
- `apply().success` dan `set_rtss_pacing().applied` mencerminkan readback nyata.
- Doctor `dual_limiter` dan `rtss_stale_limit` gagal ketika konflik diinjeksi, dan berstatus ERROR bila pembacanya hilang.
- Tidak ada `"unittest" in sys.modules` di kode produksi.
- Allowlist hygiene tanpa wildcard untuk file RTSS.
- Setiap test baru terbukti gagal bila fitur dicabut (uji negatif didokumentasikan di PR/laporan).
- `python tests\run_all_tests.py` hijau; laporkan jumlah test sebenarnya.
