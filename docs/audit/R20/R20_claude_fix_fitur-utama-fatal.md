# R20 - Bug Fatal pada Fitur Utama (Prioritas Direktif P1-P4)

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R20/R20_claude_fix_fitur-utama-fatal.md`
Basis: kode setelah `docs/audit/R19/R19_antigravity_report_verifikasi-r18.md`, ditambah data ASLI dari mesin Bos:
- `%APPDATA%\FPSBooster\logs\fault.log`
- `%APPDATA%\FPSBooster\settings.json`
- `%APPDATA%\FPSBooster\session_journal.json`
- `%APPDATA%\FPSBooster\profiles.json`

Metode: baca `.py` + disassembly `.pyc` (python3.11 `dis`) + cocokkan dengan jejak runtime di atas. Test suite TIDAK dijalankan oleh Claude.

Aturan mutlak tetap berlaku: tanpa bcdedit, Zero Deletion, Zero Unicode Emoji, registry backup-verify-restore exact, core 14/15 Audio Sanctuary, affinity hanya lewat `core/affinity_arbiter.py`, subprocess hanya lewat `core/safe_exec.py`, setiap fix wajib regression test positif + negatif.

Fokus round ini: BUKAN bug kosmetik. Hanya hal yang membuat fitur utama tidak bekerja, membuat app/game crash, atau berisiko anti-cheat.

---

## 0. Apakah bug sudah menyempit? (jawaban berbasis data)

| Indikator | Hasil |
|---|---|
| Native crash (`Windows fatal exception: access violation`) di `fault.log` | 7 kali, SEMUA tanggal 2026-10-07 (VirtualAlloc tanpa `restype` di `precision_pacer_engine.pyc` baris 286/648). Setelah shield `restype` di `core/__init__.py` baris 13-38, NOL kejadian dari 2026-10-08 sampai 2026-10-09 19:03 (sekitar 12 sesi app). [PASS] |
| App keluar normal | Setiap sesi diakhiri `QThreadStorage ... destroyed` = shutdown normal, bukan crash. [PASS] |
| Tingkat keparahan temuan per round | R16: CRITICAL; R17-R19: HIGH (sebagian besar regresi dari fix sebelumnya). Round ini: 1 CRITICAL baru ditemukan, tapi di logika fitur, bukan crash. |
| Status `VERIFIED-MACHINE` | Masih 0. Belum ada satu fitur utama pun yang dibuktikan bekerja di mesin. |

Kesimpulan: crash dan error kasar sudah menyempit. Masalah yang tersisa sekarang ada di LOGIKA fitur utama, terutama Frame Pacer, yang ternyata tidak mempertahankan pilihan FPS user.

---

## 1. Temuan

### [R20-P2-01] Setting FPS user di-reset otomatis setiap game dibuka/ditutup (FPS statis tidak bertahan)
- **Area**: Frame Pacer (P2) - fitur utama
- **Lokasi Kode**:
  - `ui/main_window.pyc::MainWindow._on_game_detected` (baris sumber 3503-3508): `rec = frame_pacer.get_target_recommended_pacing(proc_name)` lalu `frame_pacer.apply_hot_pacing(rec["target_fps"], pid=pid, is_console=..., preset_id=...)`. TANPA cek `frame_pacer_enabled`, TANPA memakai target user.
  - `core/frame_pacer.pyc::get_target_recommended_pacing` (baris 342-444): default untuk game tanpa `target_fps` di profil dan bukan esports = `{"target_fps": 0, "preset_id": "uncapped"}`.
  - `core/__init__.py::_hardened_apply_hot_pacing` (sekitar baris 552-578): `clean_fps <= 0` -> `frame_pacer.disable_frame_pacing()` + `pacer_backend.release_all()`.
  - `core/frame_pacer.pyc::disable_frame_pacing`: `set_setting("frame_pacer_enabled", False)`, `set_setting("frame_pacer_preset", "uncapped")`, `set_setting("frame_pacer_target_fps", 0)`.
  - `core/frame_pacer.pyc::_apply_hot_pacing_locked` baris 1863-1865: `frame_pacer_enabled=True`, `frame_pacer_target_fps=<fps yang sedang diterapkan>` (menimpa pilihan user).
  - `core/realtime_game_sentinel.py:251-260` (`unified_restore_system_state`) memanggil `frame_pacer.disable_frame_pacing()` saat game keluar -> setting user ikut jadi OFF.
  - Pemanggil `apply_hot_pacing` otomatis lain (dari disassembly): `MainWindow._on_game_exited`, `_on_global_afk_15m`, `_on_boost_specific_profile` (dipanggil 4x saat launch dari Library: 0 ms, 1.5 s, 3 s, 5 s), `MasterProfileWorker.run`, `FramePacerWidget._poll_active_target_v2` (jalan saat halaman Frame Pacer dibuka).
- **Tingkat Risiko**: [CRITICAL]
- **Dampak Potensial**:
  - Urutan saat game terdeteksi: sentinel (thread sendiri) menerapkan target user (misal 117), LALU sinyal `game_focused` sampai ke GUI dan `_on_game_detected` menerapkan target "rekomendasi". GUI selalu terakhir, jadi GUI yang menang.
  - Game non-esports tanpa `target_fps` di profil (contoh dari `profiles.json` Bos: Crimson Desert, GTA V, Warzone, Roblox, MuMu): rekomendasi = 0 -> pacing dimatikan dan `frame_pacer_enabled` di-set False. Cap FPS hilang tepat saat game mulai.
  - Game esports (Valorant, CS2, Apex, Dota 2): cap diganti VRR cap (Hz-3), bukan angka user.
  - Delta Force: profil `target_fps=160`, sedangkan monitor 120 Hz. `_vrr_clamp` tidak meng-clamp karena `160 > hz + 5`, jadi cap 160 di atas refresh rate dan keluar dari rentang FreeSync (judder/tearing).
  - Saat game keluar, `disable_frame_pacing()` mematikan setting user, jadi di game berikutnya sentinel melihat `frame_pacer_enabled=False` dan tidak menerapkan apa-apa.
  - Bukti di mesin Bos (`settings.json`): `frame_pacer_enabled=false`, `frame_pacer_preset="uncapped"`, `frame_pacer_target_fps=0`, padahal `frame_pacer_requested_fps=117`. `requested_fps` hanya ditulis wrapper saat fps > 0, jadi angka 117 adalah jejak pilihan user yang kemudian dihapus oleh jalur otomatis.
  - Dashboard ikut menyesatkan: `_hardened_get_frame_pacer_status` menampilkan `frame_pacer_target_fps` dari settings, bukan cap yang benar-benar aktif.
- **Akar Masalah**: Preferensi user dan status runtime disimpan di key yang SAMA (`frame_pacer_enabled/preset/target_fps`). Selain itu ada lebih dari 8 pemanggil otomatis yang masing-masing memutuskan target FPS sendiri, tanpa satu pemilik keputusan.
- **Rekomendasi Solusi Teknis**:
  1. Pisahkan preferensi user dari status runtime. Key baru yang HANYA ditulis oleh aksi user (klik Apply, toggle master, pilih combo, mini widget, tray):
     - `pacer_user_enabled: bool`
     - `pacer_user_target_fps: int`
     - `pacer_user_preset: str`
     Key lama (`frame_pacer_*`) tetap dipakai `.pyc` sebagai status runtime.
  2. Konteks pemanggil via thread-local di `core/__init__.py`:
     ```python
     import threading, contextlib
     _PACER_CTX = threading.local()

     @contextlib.contextmanager
     def pacer_caller(kind):  # "user" | "auto"
         prev = getattr(_PACER_CTX, "kind", None)
         _PACER_CTX.kind = kind
         try:
             yield
         finally:
             _PACER_CTX.kind = prev

     def _current_kind():
         return getattr(_PACER_CTX, "kind", None) or "user"
     ```
  3. Di `_hardened_apply_hot_pacing` dan `_hardened_disable_frame_pacing`:
     - kind `"user"`: jalankan seperti sekarang, lalu tulis `pacer_user_*` sesuai fps yang diminta (0 berarti `pacer_user_enabled=False`).
     - kind `"auto"`: ABAIKAN fps dari pemanggil. Kalau `pacer_user_enabled` True dan `pacer_user_target_fps > 0`, terapkan angka user. Kalau tidak, jangan sentuh apa pun (no-op), dan jangan memanggil `disable_frame_pacing` hanya karena rekomendasi = 0. Setelah selesai, kembalikan snapshot `pacer_user_*` (pastikan tidak berubah).
  4. Bungkus semua pemanggil otomatis dengan `pacer_caller("auto")` di `ui/__init__.py` (sudah ada pola monkey-patch di file ini):
     - `MainWindow._on_game_detected`, `_on_game_exited`, `_on_global_afk_15m`, `_on_boost_specific_profile`
     - `MasterProfileWorker.run`
     - `FramePacerWidget._poll_active_target_v2`
     - `realtime_game_sentinel._apply_instant_game_lock` dan `unified_restore_system_state` (di `.py`, langsung)
     Pemanggil user (`_on_quick_apply_clicked`, `_toggle_master_pacer`, `_on_combo_target_changed`, `_on_lock_selected_target`, `_on_apply_advisory_clicked`, `FramePacerMiniWidget._on_apply_clicked`, `MainWindow._apply_tray_pacer_fps`, `_on_apply_fps_cap`) dibungkus `pacer_caller("user")`.
  5. Pemilik tunggal saat game mulai: sentinel. `_on_game_detected` versi GUI cukup memperbarui tampilan (`sync_target_fps`, `_load_status`), tanpa menerapkan pacing lagi. Hapus pengulangan 4x `_on_boost_specific_profile` di `_polling_launch_and_boost` (cukup sekali; sentinel yang menerapkan pacing saat PID asli muncul).
  6. Clamp VRR: kalau VRR aktif dan `fps > hz`, clamp ke `get_optimal_vrr_cap(hz)` dan catat `VRR_CLAMP_ABOVE_REFRESH`. Kalau user memang ingin di atas refresh rate, sediakan opt-in eksplisit `pacer_allow_above_refresh`.
  7. Migrasi sekali jalan saat startup: kalau `pacer_user_*` belum ada dan `frame_pacer_requested_fps > 0`, isi `pacer_user_target_fps` dari situ, dengan `pacer_user_enabled=False` (biar user menyalakan sendiri, tanpa kejutan).
  8. Regression test:
     - Positif: user apply 117 -> simulasi `_on_game_detected("Crimson Desert", "crimsondesert.exe", 1234)` -> `pacer_backend.apply` terakhir dipanggil dengan 117, `pacer_user_target_fps == 117`, `pacer_user_enabled is True`.
     - Positif: setelah `unified_restore_system_state()`, `pacer_user_enabled` tetap True dan game berikutnya kembali di-cap 117.
     - Negatif: `pacer_user_enabled=False` -> `_on_game_detected` untuk game esports TIDAK memanggil `pacer_backend.apply` dengan fps > 0.
     - Negatif: `_poll_active_target_v2` tidak mengubah `pacer_user_*`.
     - Negatif: monitor 120 Hz, VRR aktif, request 160 -> efektif 117.
     - Mutation check: hapus pembungkus `pacer_caller("auto")` di `_on_game_detected` -> test positif pertama HARUS merah.

### [R20-P2-02] Regresi R19-08: frame pacer sekarang mengubah CPU affinity game anti-cheat
- **Area**: Frame Pacer / Anti-cheat (P1.3, P2)
- **Lokasi Kode**:
  - `core/__init__.py::_hardened_apply_hot_pacing` baris 631-632 (R19-08): `orig_kwargs['pid'] = pid_arg`.
  - `core/frame_pacer.pyc::_apply_hot_pacing_locked` baris 1779-1798: `if pid > 4:` -> `enforce_process_directflip_preferences(...)` -> `pin_target_to_ccx(effective_pid, ...)`.
  - `core/frame_pacer.pyc::pin_target_to_ccx` baris 1018-1135: `affinity_arbiter.request_affinity(pid, cores, "frame_pacer")`, kalau gagal fallback LANGSUNG `p.cpu_affinity(cores)` (baris 1103/1108/1111), lalu `anti_stutter.enforce_all_threads_affinity`. Variabel `is_strict_ac` hanya dipakai untuk melewati `nice()` (baris 1123) dan proses anak (baris 1130), BUKAN untuk affinity.
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Sebelum R19-08, `pid` dibuang wrapper sehingga blok ini tidak pernah jalan. Sekarang, setiap game terdeteksi (jalur GUI selalu mengirim `pid`), pacer memanggil SetProcessAffinityMask pada proses game. Termasuk Valorant, Apex, CS2, PUBG, dan Delta Force, yang semuanya ada di `profiles.json` Bos.
  - Sentinel sengaja tidak mem-pin game strict anti-cheat (`realtime_game_sentinel.py:616` `if not is_strict_ac`). Pacer memakai prioritas `frame_pacer = 80`, lebih tinggi dari `sentinel = 60`, jadi keputusan sentinel dikalahkan.
  - Risiko: deteksi/kick oleh anti-cheat yang ketat terhadap handle akses (ACE, Byfron), dan untuk game non-AC non-esports affinity menyempit ke core 0-7 walaupun sentinel memilih 0-13 (potensi FPS turun di game AAA yang berat CPU).
- **Akar Masalah**: R19-08 meneruskan `pid` tanpa memeriksa apa yang dilakukan `.pyc` dengan `pid` itu.
- **Rekomendasi Solusi Teknis**:
  1. Sentinel adalah satu-satunya pemilik affinity game. Monkey-patch di `core/__init__.py`:
     ```python
     _orig_pin = frame_pacer.pin_target_to_ccx
     def _guarded_pin(pid, cores=None, physical_cores_only=False, **kw):
         from core import ac_policy, affinity_arbiter
         try:
             name = psutil.Process(int(pid)).name()
         except Exception:
             return {"success": False, "message": "PID tidak bisa dibaca; pin dilewati"}
         if ac_policy.is_anti_cheat_protected(name):
             flight_recorder.record_event("PACER", "PIN_SKIPPED_AC", f"Pin dilewati untuk game AC {name}", level="INFO")
             return {"success": True, "skipped": True, "message": "Game anti-cheat: affinity tidak disentuh"}
         st = affinity_arbiter.get_affinity_status(pid)
         if st and st.get("requester") == "sentinel":
             return {"success": True, "skipped": True, "message": "Affinity dikelola sentinel"}
         return _orig_pin(pid, cores, physical_cores_only=physical_cores_only, **kw)
     frame_pacer.pin_target_to_ccx = _guarded_pin
     ```
     (Cek signature asli `pin_target_to_ccx(pid, cores, physical_cores_only)` dan bentuk return `get_affinity_status` sebelum menerapkan.)
  2. Larang fallback `p.cpu_affinity()` langsung: semua affinity lewat `affinity_arbiter` (aturan mutlak). Kalau arbiter menolak, berhenti.
  3. Regression test:
     - Negatif: `apply_hot_pacing(117, pid=<pid mock valorant.exe>)` -> `request_affinity` dan `psutil.Process.cpu_affinity` (mode set) TIDAK terpanggil.
     - Negatif: PID sudah di-pin sentinel -> pin pacer dilewati.
     - Positif: game non-AC tanpa pin sentinel -> pin berjalan lewat arbiter.
  4. Update `STATUS_TEMUAN.md`: `R19-08` -> `OPEN` (regresi).

### [R20-P2-03] Cap FPS untuk game anti-cheat bergantung pada AMD FRTC yang belum terbukti bekerja
- **Area**: Frame Pacer / AMD driver (P2.2)
- **Lokasi Kode**: `core/pacer_backend.py::effective_engine` (AC -> `"amd"`), `_frtc_on` -> `frame_pacer.set_amd_hardware_pacing` -> `core/frtc_engine.pyc::set_amd_hardware_fps_cap` (menulis `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_EnableChill`/`ChillEnabled` di `Class\{4d36e968...}\0000`).
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Semua game anti-cheat (Valorant, Apex, PUBG, Delta Force, Warzone) diarahkan ke engine AMD, dan RTSS yang gagal jalan juga jatuh ke AMD. Jadi untuk game yang paling sering dimainkan, satu-satunya pembatas FPS adalah tulisan registry FRTC.
  - FRTC sudah hilang dari UI Adrenalin modern (diganti Radeon Chill). Nilai di registry dibaca driver saat inisialisasi device, bukan live. Kalau ditulis saat game sudah jalan (jalur sentinel/GUI di atas), kemungkinan besar tidak berefek untuk sesi itu, atau malah diabaikan driver RDNA2 sepenuhnya.
  - Ini R10-04 yang sejak awal belum pernah diuji di mesin. Sekarang menjadi penentu apakah fitur utama bekerja untuk game AC.
- **Akar Masalah**: Efektivitas engine AMD diasumsikan, belum diukur.
- **Rekomendasi Solusi Teknis**:
  1. Jangan ubah kode dulu. Jalankan uji mesin di bagian 3 langkah 3. Hasilnya menentukan arah:
     - Kalau cap bekerja walau ditulis saat game jalan: tandai `R10-04` `VERIFIED-MACHINE` dengan bukti CSV.
     - Kalau bekerja hanya setelah game di-restart: terapkan FRTC SEBELUM launch (di `_polling_launch_and_boost` untuk profil AC, dan sebagai nilai global saat user menyalakan pacer), lalu tampilkan di UI "Cap berlaku setelah game dibuka ulang".
     - Kalau tidak bekerja sama sekali: tampilkan jujur di UI "Cap FPS untuk game anti-cheat tidak didukung, gunakan Radeon Chill / limiter in-game", dan arahkan user ke pengaturan in-game.
  2. Status pacer untuk engine AMD harus berasal dari readback + pengukuran (`frtc_verifier.pyc`), bukan dari angka yang diminta.

### [R20-P1-01] GUI bisa "Not Responding" sampai 11 detik saat apply FPS pertama atau saat game mulai
- **Area**: Dashboard / Frame Pacer UI (P1.1)
- **Lokasi Kode**:
  - `ui/frame_pacer_widget.pyc::_on_quick_apply_clicked` dan `ui/main_window.pyc::_on_game_detected` memanggil `apply_hot_pacing` di GUI thread (terbukti dari stack di `fault.log` 2026-10-07: `main.py line 394 in main` -> `_on_quick_apply_clicked` -> `apply_hot_pacing`).
  - `core/pacer_backend.py::apply`: `wait_for_recovery_done(timeout=5.0)` di dalam `_ROUTER_LOCK`.
  - `core/rtss_pacer_engine.py::ensure_rtss_running` baris 506-591: `provision_rtss_runtime()` (salin file) + loop tunggu sampai `timeout=6.0`.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Klik Apply pertama setelah app dibuka (RTSS belum jalan) membekukan jendela sampai 6 detik, atau lebih kalau recovery belum selesai. Saat game mulai, GUI thread ikut menunggu `_ROUTER_LOCK` yang sedang dipegang sentinel, jadi app beku tepat saat game loading. Kalau user klik berulang karena mengira tidak merespons, apply menumpuk.
- **Akar Masalah**: Operasi I/O dan proses eksternal dijalankan sinkron di GUI thread.
- **Rekomendasi Solusi Teknis**:
  1. Buat `core/pacer_dispatch.py`: satu worker thread (`queue.Queue`, maksimal 1 job pending; job baru menggantikan yang lama) yang menjalankan `apply_hot_pacing`/`disable_frame_pacing`. Hasil dikirim ke UI lewat `pyqtSignal` (QObject di thread utama).
  2. Di `ui/__init__.py`, patch tombol-tombol user dari R20-P2-01 poin 4 supaya memanggil dispatcher, dengan tombol dinonaktifkan sampai hasil datang.
  3. Regression test: mock `ensure_rtss_running` tidur 3 detik -> pemanggilan dari thread utama kembali < 50 ms; 5 klik beruntun -> `pacer_backend.apply` dijalankan maksimal 2 kali (job berjalan + job terakhir).

### [R20-P3-01] Migrasi profil RTSS menulis ke folder relatif (bisa jadi `C:\Windows\System32\old usang`)
- **Area**: Tweaks & Rollback / RTSS (P3)
- **Lokasi Kode**: `core/rtss_pacer_engine.py::repair_non_ac_exclusion_profiles`: `archive_dir = os.path.join("old usang", "rtss_profil_salah")`. Hal yang sama ada di `core/flight_recorder.py::dump_to_file` (baris 109, `os.path.join("logs", ...)`) dan `trigger_anomaly_dump` (baris 148).
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: `main.py` me-relaunch diri sebagai admin lewat `ShellExecuteW(..., 'runas', ...)` tanpa `lpDirectory`, dan proses yang di-elevate (juga lewat Task Scheduler/autostart) biasanya mulai dengan working directory `C:\Windows\System32`. Profil RTSS yang dipindah dan dump flight recorder akan tercecer di folder sistem Windows, sulit ditemukan, dan mengotori System32.
- **Akar Masalah**: Path relatif terhadap CWD, bukan terhadap folder data app.
- **Rekomendasi Solusi Teknis**:
  1. Helper `core/paths.py::app_data_dir()` = `%APPDATA%\FPSBooster` (sudah dipakai `main.py` untuk logs). Arsip profil: `%APPDATA%\FPSBooster\arsip\rtss_profil_salah\`. Dump: `%APPDATA%\FPSBooster\logs\`.
  2. Di `main()` setelah elevasi: `os.chdir(os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)))` sebagai pengaman tambahan.
  3. Regression test: `os.chdir(tmp_system_like_dir)` lalu jalankan repair -> tidak ada folder baru di CWD; file berpindah ke folder APPDATA (pakai `SOKARA_TEST_TEMP_ROOT`).

### [R20-P3-02] Journal sesi tidak pernah "bersih" setelah keluar normal
- **Area**: Rollback / Recovery (P3)
- **Lokasi Kode**: `core/session_journal.py::update_rtss` baris 433-450 dan `update_powercfg` baris 492-507 selalu menulis `dirty=True`, termasuk saat intent `released`/`stopped`. Tidak ada jalur shutdown yang menulis `dirty=False`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: `session_journal.json` di mesin Bos: `dirty: true` sejak 14:43, padahal app ditutup normal 19:03 dan semua komponen bersih. Setiap startup dianggap pemulihan crash (`CRASH_RECONCILE` dicatat tiap kali), sehingga crash asli tidak bisa dibedakan dari keluar normal di log diagnosa.
- **Akar Masalah**: Flag `dirty` dipakai sebagai "pernah menulis", bukan "ada state yang belum dipulihkan".
- **Rekomendasi Solusi Teknis**:
  1. Helper `_recompute_dirty(cur)`: True hanya kalau ada `services_stopped`, `pending_services`, `gpu_floor_locked`, `pending_gpu_lock`, `deprioritized_processes`, `powercfg.active`, `rtss.limit_active`, atau `directflip_touched_exes`. Panggil di setiap writer, ganti `cur["dirty"] = True`.
  2. Di `fast_teardown` (main.py), setelah release, panggil `session_journal.mark_clean_shutdown()` yang menulis `dirty` hasil `_recompute_dirty` + `clean_exit_at`.
  3. Regression test: `update_rtss(intent="released")` dengan semua komponen kosong -> `dirty False`; `record_rtss_limit_active(...)` -> `dirty True`.

### [R20-P1-02] Burst 159 warning QPainter setiap startup sejak build 17:35
- **Area**: Dashboard (P1)
- **Lokasi Kode**: belum terlokalisasi. Pola log: `QPainter::begin: Paint device returned engine == 0, type: 2` (tipe 2 = QPixmap null) lalu `drawPath`, `setOpacity`, `Unbalanced save/restore`. Muncul pertama kali 2026-10-09 17:35:22 dan 19:02:53, tidak ada di sesi 14:30. `ui/main_window.pyc` memakai `QGraphicsDropShadowEffect`; efek ini me-render widget ke pixmap offscreen, dan menghasilkan warning ini kalau widget berukuran 0x0 saat pertama dilukis.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Tidak crash. Satu kali di startup (sekitar 1 ms), tapi menandakan ada widget berukuran 0 yang dilukis dengan efek bayangan, dan perubahan UI antara 14:30 dan 17:35 yang memicunya.
- **Akar Masalah**: Belum pasti; kandidat perubahan UI di R16/R17 (`ui/__init__.py`, `ui/frametime_graph.py`, `ui/diagnosis_wizard.py`).
- **Rekomendasi Solusi Teknis**:
  1. Tambahkan sementara di `_qt_message_handler` (main.py): saat pesan mengandung `engine == 0`, tulis `traceback.format_stack()` sekali ke `fault.log` untuk menemukan widget pemicunya.
  2. Fix umum: jangan pasang `QGraphicsEffect` sebelum widget punya ukuran (`showEvent`/`resizeEvent`), atau lewati paint kalau `self.width() <= 0 or self.height() <= 0`.

---

## 2. Koreksi `STATUS_TEMUAN.md`

- `R19-08` -> `OPEN` (regresi R20-P2-02).
- `R10-04` -> tetap `FIXED-UNIT`, beri catatan "PRIORITAS UJI MESIN #1" (R20-P2-03).
- Tambah `R20-P2-01`, `R20-P2-02`, `R20-P2-03`, `R20-P1-01`, `R20-P3-01`, `R20-P3-02`, `R20-P1-02` dengan status `OPEN`.
- Catat bukti positif yang SUDAH ada dari mesin: "Tidak ada access violation sejak 2026-10-08 (fault.log)". Ini boleh jadi baris `VERIFIED-MACHINE` pertama untuk perbaikan `restype` VirtualAlloc, dengan bukti salinan `fault.log` yang diberi header sesuai `docs/pengukuran/README.md`.

## 3. Uji mesin fitur utama (Bos, sekitar 20 menit, urut prioritas)

Siapkan: overlay metrik Adrenalin (Alt+R > Performance > Metrics, tampilkan FPS) atau CapFrameX/PresentMon.

1. **P2 - FPS statis game non-AC (setelah R20-P2-01 selesai)**
   - Buka Sokara, Frame Pacer, set 117, Apply.
   - Jalankan game non-AC (contoh: Crimson Desert atau GTA V).
   - Harapan: FPS terkunci di sekitar 117, dan setelah game ditutup lalu dibuka lagi, masih 117 tanpa perlu Apply ulang.
   - Cek `%APPDATA%\FPSBooster\settings.json`: `pacer_user_enabled` true, `pacer_user_target_fps` 117.
2. **P2 - Tidak menyentuh game saat pacer OFF**
   - Matikan Frame Pacer, jalankan game esports. Harapan: FPS tidak di-cap.
3. **P2 - Game anti-cheat (R20-P2-03)**
   - Set 100 (angka yang jelas beda dari 117 dan refresh rate), jalankan Valorant atau Apex.
   - Catat FPS di menu dan in-match. Lalu tutup game, buka lagi, catat lagi.
   - Hasil "langsung kena", "baru kena setelah restart game", atau "tidak kena sama sekali" dikirim ke Antigravity untuk menentukan arah fix.
4. **P1 - Dashboard**
   - Biarkan dashboard terbuka 2 menit saat game jalan. Harapan: angka GPU% dan VRAM bergerak dan mendekati overlay Adrenalin, jendela tidak "Not Responding".
5. **P3 - Rollback**
   - Klik rollback/reset sistem saat game TIDAK jalan, restart PC, buka Sokara.
   - Harapan: tidak ada pesan pemulihan aneh; `session_journal.json` `dirty: false` (setelah R20-P3-02).
6. **P4 - Wizard**
   - Jalankan Diagnosis Wizard saat game jalan. Harapan: semua perbaikan ditunda (DITUNDA), tidak ada jendela CMD berkedip.

## 4. Checklist untuk Antigravity (urut kerjakan)

- [ ] R20-P2-01 Pisah preferensi user vs runtime, konteks `auto`/`user`, sentinel jadi pemilik tunggal saat game mulai, clamp VRR di atas refresh rate
- [ ] R20-P2-02 Guard `pin_target_to_ccx` (AC + sentinel owner), larang fallback `cpu_affinity` langsung
- [ ] R20-P1-01 Dispatcher worker untuk apply pacer dari UI
- [ ] R20-P3-01 Path absolut APPDATA untuk arsip profil dan dump
- [ ] R20-P3-02 `dirty` dihitung ulang, `mark_clean_shutdown`
- [ ] R20-P1-02 Lokalisasi widget pemicu warning QPainter
- [ ] R20-P2-03 TUNGGU hasil uji mesin langkah 3 sebelum mengubah kode FRTC
- [ ] Update `STATUS_TEMUAN.md` sesuai bagian 2
- [ ] Mutation check untuk R20-P2-01 dan R20-P2-02 (output merah-lalu-hijau ditempel di laporan)
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` setelah semua item selesai
- [ ] Laporan: `docs/audit/R20/R20_antigravity_report_fitur-utama-fatal.md`, tanpa emoji
