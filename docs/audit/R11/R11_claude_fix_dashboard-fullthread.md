# AUDIT_FIX_ROUND11_DASHBOARD_FULLTHREAD.md

Untuk: Antigravity. Dari: Claude.

Input: `docs/DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md`, plus kode yang saya baca langsung:
- `core/affinity_arbiter.py`, `core/streaming_zone_verifier.py`, `core/dynamic_scheduler.py`, `core/gpu_clock_lock.py`, `core/gpu_clock_governor.py`, `ui/core_visualizer.py`
- disassembly dari `ui/main_window.pyc`, `core/streamer_optimizer.pyc`, `core/frame_pacer.pyc`, `core/poka_yoke_guardian.pyc`, `core/telemetry_worker.pyc`

Aturan baku CLAUDE.md / AGENTS.md tetap berlaku:
- registry: read -> backup -> verify -> write; restore persis; `DeleteValue` hanya untuk yang aslinya NOT_PRESENT
- tanpa hapus file
- affinity hanya lewat arbiter
- core 14/15 = Audio Sanctuary
- setiap fix punya tes positif dan negatif

Batasan: saya hanya membaca kode. Tidak ada yang saya jalankan, dan tidak ada data ukur. Tiap klaim dampak di bawah adalah mekanisme dari kode, bukan angka.

Item Round 10 (R10-01..R10-10) masih terbuka dan tetap berlaku. Dokumen ini menambah, tidak mengganti.

---

## 0. Verdict klaim explainer

| Klaim | Verdict | Dasar |
|---|---|---|
| Full-Thread Gaming 14T (0x3FFF) adaptif | SEBAGIAN | Hanya berlaku di `dynamic_scheduler` bila game ada di `MULTI_THREAD_16T_GAMES` atau pacer mati. Game AAA lain + pacer aktif = 8T (0x00FF). Modul lain memakai kebijakan berbeda (R11-01). |
| Saat streaming: Game 0-7, Encoder 8-9, Camera 10-11, Browser 12-13 | BENAR di kode, tapi merugikan | Game AAA dikunci 8T (kontradiksi dengan alasan explainer sendiri). OBS dikunci 2 logical thread (R11-03). |
| Cores 14/15 "strictly STERILE" | TIDAK BENAR | Hanya proses yang disentuh Sokara yang dijauhkan. Proses Windows lain, DPC, dan ISR tetap bisa jalan di 14/15 (R11-08). |
| "Tidak pernah terjadi audio stutter/crackling saat CPU spike" | TIDAK TERBUKTI | Tidak ada data. audiodg dan RNNoise berbagi satu core fisik (R11-08). |
| StreamingZoneVerifier mencegah rembesan, auto-heal | BENAR, tapi | Deteksi berbasis substring nama terlalu lebar (R11-02); memaksa game CCX0 dengan `force=True` (R11-01); tanpa pengecekan anti-cheat (R11-07). |
| "0ns Inter-CCX" | TIDAK AKURAT | Ini label pemasaran; akses L3 intra-CCX tetap punya latensi. Hapus dari UI. |
| 456 tes lulus | TIDAK SAYA VERIFIKASI | Laporan R10 menyebut 442. |
| "Sesi BF6 21.9 menit, 0 access violation" | BUKAN BUKTI | Tidak menyatakan apa pun tentang stutter, audio, atau keamanan anti-cheat. |

---

## 1. Temuan

### R11-01 [High] Empat sumber kebenaran affinity yang saling bertentangan

| Modul | Kebijakan untuk game AAA (mis. BF6) |
|---|---|
| `core/__init__.get_affinity_profiles` (explainer) | ALL_THREADS 0-13 |
| `dynamic_scheduler._apply_dynamic_priorities` | 0-13 bila di daftar multi-thread atau pacer mati; 0-7 bila pacer aktif dan game tidak di daftar; 0-7 bila streaming |
| `streamer_optimizer.optimize_streamer_dual_ccx_split` | 12T "Stream-Safe Headroom" untuk `battlefield/bf6/bf2042/deltaforce/cyberpunk/starfield` |
| `streaming_zone_verifier.enforce_streaming_zone_assignments` | Bila affinity game menyentuh 8-15, paksa ke 0-7 dengan `requester="streamer_optimizer", force=True`, setiap 5 detik |
| `poka_yoke_guardian` (teks aturan) | Menyebut profil AAA "membuka seluruh 16 core (0xFFFF)" |

Konflik konkret: saat mode streamer aktif, optimizer memberi BF6 thread 0-11. Dalam 5 detik verifier melihat 8-11 (CCX1) dan memaksa 0-7. Hasil akhirnya persis "8T saturation choke" yang menurut explainer adalah masalah utama. Karena lock memakai prioritas 100 (`streamer_optimizer`), master_profile (95) dan sentinel tidak bisa mengoreksinya sampai streaming dimatikan.

Daftar `MULTI_THREAD_16T_GAMES` (BF, Cyberpunk, RDR2, Starfield, COD, Delta Force, Crimson Desert) juga menentukan apakah game lain dapat 14T. Game AAA/UE5 di luar daftar, saat pacer aktif, dapat 8T tanpa pemberitahuan.

Perbaikan:
1. Satu fungsi kebijakan: `core/affinity_policy.py::decide_game_cpus(game_exe, context) -> list[int]` dengan `context = {streaming, pacer_engine, ac_protected, topology}`. Semua modul (dynamic_scheduler, streamer_optimizer, verifier, sentinel, frame_pacer.pin_target_to_ccx) memanggilnya. Tidak ada mask hard-code di tempat lain.
2. Verifier hanya menegakkan hasil `decide_game_cpus`, bukan "0-7 bila menyentuh CCX1".
3. Default game saat streaming: jangan kunci AAA ke 8T. Biarkan game 0-13 dan batasi aplikasi streaming saja, atau buat keputusan ini opsi user dengan teks jujur ("eksperimental, belum diukur").
4. Perbarui teks Poka-Yoke supaya sesuai kebijakan nyata.

Tes:
- Streaming aktif + BF6: hasil verifier sama dengan hasil `decide_game_cpus` (negatif: gagal bila verifier kembali hard-code 0-7).
- Satu-satunya pemanggil `request_affinity` untuk PID game adalah jalur kebijakan (tes statis grep).

### R11-02 [High] Deteksi aplikasi streaming berbasis substring terlalu lebar

`streaming_zone_verifier.STREAMING_TARGET_KEYWORDS` dicocokkan dengan `any(k in pname)`. Kata kunci yang berbahaya:
- `"obs"` cocok dengan `obsidian.exe` dan nama lain yang mengandung "obs".
- `"colorpicker"` cocok dengan PowerToys ColorPicker.
- `"aiengine"`, `"voiceassistant"`, `"task_server"`, `"push_detect"` adalah nama generik.

Proses yang cocok, beserta seluruh child rekursifnya, lalu:
- dipindah ke core 8-9 / 8,9,12,13;
- dinaikkan ke ABOVE_NORMAL setiap siklus 5 detik selama mode streamer aktif;
- ikut menentukan bahwa "streaming aktif", sehingga game dipaksa ke CCX0.

Perbaikan: cocokkan nama exe persis (set eksak, lowercase), mis. `obs64.exe`, `obs-browser-page.exe`, `obs-ffmpeg-mux.exe`, nama exe TikTok LIVE Studio yang diverifikasi di mesin, `streamlabs obs.exe`. Child hanya dimasukkan bila parent ada di set eksak. Satukan daftar dengan `streamer_optimizer.STREAMING_ENCODERS` dan `is_streaming_app_running` (sekarang ada dua daftar berbeda).

Tes: `obsidian.exe` dan `PowerToys.ColorPickerUI.exe` tidak terdeteksi (negatif wajib); `obs64.exe` dan child-nya terdeteksi.

### R11-03 [High] OBS dikunci ke 2 logical thread (1 core fisik)

Parent proses streaming (`obs64.exe`, proses utama TikTok LIVE Studio) masuk `encoder_zone = [8, 9]`, yaitu dua thread SMT dari satu core fisik. Child masuk `[8, 9, 12, 13]`. Proses utama OBS menjalankan thread grafis/compositing, thread video, thread audio mixer, dan encoder software. Dengan x264 jelas tidak cukup. Dengan AMF pun thread compositing dan audio berebut satu core. Gejala yang diharapkan: "Encoding overloaded", "frames missed due to rendering lag", dan audio siaran putus-putus, justru di aplikasi yang ingin dilindungi. Thread audio OBS juga tidak ada di sanctuary.

Perbaikan: hapus micro-zoning 2 thread. Bila partisi tetap dipakai: semua proses streaming mendapat seluruh CCX1 non-sanctuary (8-13) sebagai satu kelompok, tanpa memisah encoder/camera/browser. Jadikan opsi yang bisa dimatikan, dan ukur sebelum dijadikan default (OBS Stats: rendering lag, encoding lag, dropped frames).

Tes: parent OBS mendapat lebih dari 2 thread; tidak ada zona 2-thread untuk proses streaming.

### R11-04 [High] Mode streamer mengubah sistem permanen tanpa backup

`streamer_optimizer.optimize_streamer_dual_ccx_split` (disassembly):
- Menulis `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile\Tasks\{Games,Capture,DisplayPostProcessing}` (`GPU Priority`, `Priority`, `Scheduling Category`, `SFIO Priority`) lewat `winreg.CreateKeyEx/SetValueEx` langsung. Tidak ada backup. `restore_streamer_dual_ccx_split` tidak menyentuh registry sama sekali, jadi nilai MMCSS sistem berubah permanen. Task "Games" dipakai semua aplikasi yang mendaftar MMCSS, termasuk PrecisionPacer.
- Memanggil `frame_pacer.set_gpu_interrupt_affinity`, yang menulis `Enum\PCI\<GPU>\Device Parameters\Interrupt Management\Affinity Policy` (`DevicePolicy=4`, `DevicePriority=3`, `AssignmentSetOverride`) untuk semua perangkat kelas display, juga tanpa backup. Kebijakan interrupt ini dibaca saat perangkat dimulai; menulisnya di tengah sesi tidak berefek sampai restart driver/reboot, tapi efeknya tetap ada sesudahnya.
- Kontradiksi internal: tombol `_on_restore_gpu_irq` menolak restore saat game berjalan dengan alasan "dapat menyebabkan interrupt storm dan TDR", padahal mode streamer menulis kebijakan yang sama saat game/stream berjalan. Salah satu dari dua klaim itu keliru.

Perbaikan:
1. Kedua penulisan lewat `safe_registry_apply` dengan backup per value; masukkan ke `restore_streamer_dual_ccx_split` dan ke journal untuk reconcile setelah crash.
2. Interrupt affinity: keluarkan dari jalur otomatis streamer. Jadikan tweak manual yang jelas menyatakan "berlaku setelah reboot", dengan restore persis.
3. Samakan teks peringatan dengan perilaku nyata.

Tes: apply + restore streamer -> keempat value MMCSS sama persis dengan sebelum (termasuk NOT_PRESENT); tes negatif gagal bila restore tidak memulihkan MMCSS.

### R11-05 [High] GPU clock lock: dua penulis, urutan restore merusak nilai asli, dan risiko driver

`gpu_clock_lock.apply_gpu_clock_floor_lock` menulis ke class key adapter AMD lewat `safe_registry_apply`:
- `PP_DisableD3Cold`, `PP_DisablePowerGating`, `PP_GfxOffControl=0`, `PP_PhmUseDummyPstates=1`
- `KMD_EnableCrossAdapterCopyEngine`, `PP_MinGfxClkFreq`, `PP_SclkDeepSleepDisable`

Lalu ia memanggil `gpu_clock_governor.lock_gpu_clock_floor`, yang menulis `PP_OverridePowerProfile`, `PP_SCLKDeepSleepDisable`, `KMD_DeLag`, `PP_MinGpuClockMHz`, `PP_MinGfxClkFreq`, dan `PP_MinMemClockMHz` dengan mekanisme backup terpisah.

Masalah:
1. **Nama value registry tidak case-sensitive.** `PP_SclkDeepSleepDisable` dan `PP_SCLKDeepSleepDisable` adalah value yang sama, dan `PP_MinGfxClkFreq` ditulis kedua modul. Bila `settings_store` menyimpan key backup secara case-sensitive (dict biasa), kunci backupnya berbeda. Urutan apply: lock menyimpan nilai asli lalu menulis 1; governor kemudian "membackup" nilai 1 milik Sokara.
2. **Urutan restore merusak.** `restore_gpu_clock_floor`:
   - lock memulihkan nilai asli;
   - governor lalu menulis "backup"-nya (1) untuk deep sleep, atau menulis 0 bila NOT_PRESENT;
   - governor menghapus `PP_MinGfxClkFreq` / `PP_MinGpuClockMHz` / `PP_MinMemClockMHz` tanpa syarat.

   Hasil akhirnya: deep sleep tetap dimatikan, dan nilai min clock milik user (mis. dari MorePowerTool) hilang.
3. Governor menulis `PP_Min*` tanpa backup sama sekali dan menghapusnya tanpa syarat. Saat backup NOT_PRESENT, governor menulis 0, bukan menghapus. Ini pelanggaran aturan restore.
4. **Efek nyata belum diketahui dan berisiko.** Key `PP_*` umumnya dibaca driver saat inisialisasi, bukan live. Menulisnya per game kemungkinan tidak berefek pada sesi itu. Bila app crash sebelum restore, sesi boot berikutnya berjalan dengan power gating, GfxOff, D3Cold, dan deep sleep dimatikan, ditambah `PP_PhmUseDummyPstates=1`. Kombinasi ini adalah kandidat nyata untuk daya idle tinggi, panas, dan ketidakstabilan driver (black screen/TDR, atau reset tuning Adrenaline). Semua [BELUM DIVERIFIKASI].
5. Dipanggil dari banyak jalur: apply_hot_pacing, start pacer, sentinel saat game terdeteksi, dan mode streamer. Sumber (`pacer`, `dashboard`, `sentinel`, `recovery`, `streamer`) tidak semuanya dikenali governor; hanya `pacer/dashboard/force` yang punya refcount.

Perbaikan:
1. Satu modul penulis (gabung ke governor), satu set backup, nama value dinormalisasi lowercase untuk key backup.
2. Keluarkan semua `PP_*` / `KMD_*` dari jalur otomatis. Jadikan tweak manual, default OFF, dengan teks "berlaku setelah restart driver; berisiko". Restore persis via `safe_registry_restore`.
3. Refcount per sumber yang lengkap, atau hilangkan multi-sumber.
4. Verifikasi di mesin (lihat V-3) apakah ada efek clock nyata. Bila tidak ada, hapus fiturnya dari UI.

Tes:
- apply lalu restore dengan nilai awal user `PP_SclkDeepSleepDisable=0` dan `PP_MinGfxClkFreq=500` menghasilkan kedua nilai persis kembali (negatif wajib: tes ini gagal pada kode sekarang).
- Nilai awal NOT_PRESENT dihapus, bukan ditulis 0.

### R11-06 [Medium] Arbiter tidak pernah mengembalikan affinity/priority asli

- `request_affinity` tidak menyimpan affinity dan priority asli proses.
- `release_affinity` hanya menghapus state; proses tetap terkunci.
- `reset_all_affinity_locks` mengatur semua proses tercatat ke 0-13 (bukan affinity asli) dan memaksa `NORMAL_PRIORITY_CLASS` (bukan priority asli).
- `_on_game_exited` memanggil `reset_all_affinity_locks`, termasuk untuk lock streaming yang masih hidup. Verifier lalu menguncinya ulang dalam 5 detik (flip-flop affinity OBS tiap game keluar).
- `pin_audiodg_process` menyetel audiodg ke HIGH + core 14/15 dan sengaja tidak dipulihkan oleh `restore_streamer_dual_ccx_split`. audiodg tetap begitu sampai reboot, walau Sokara sudah ditutup.

Perbaikan: simpan `{orig_cpus, orig_nice}` saat lock pertama per (pid, create_time). Release/reset mengembalikan nilai asli bila proses masih sama. `_on_game_exited` hanya melepas lock milik requester game (`sentinel/dynamic_scheduler/frame_pacer/master_profile`), bukan semua. audiodg dipulihkan saat mode streamer dimatikan dan saat Sokara keluar.

Tes: proses dengan affinity awal 0-15 dan priority BELOW_NORMAL kembali persis setelah release; game exit tidak menyentuh lock `streamer_optimizer`.

### R11-07 [Medium] Kebijakan anti-cheat untuk affinity tidak konsisten

- `dynamic_scheduler` memakai regex daftar-tolak sendiri (`STRICT_ANTICHEAT_PATTERN`). Untuk semua game di luar regex, `anti_stutter.enforce_all_threads_affinity` membuka handle ke setiap thread game (OpenThread + SetThreadAffinityMask). Banyak game ber-EAC/BattlEye/ACE tidak ada di regex (contoh yang perlu diverifikasi namanya: The Finals, Naraka, Dead by Daylight, Hunt: Showdown, Marvel Rivals, Arena Breakout).
- `streaming_zone_verifier` dan `streamer_optimizer` menyetel affinity proses game tanpa memeriksa `ac_policy` sama sekali. Setelah AccessDenied, arbiter mencoba lagi setiap cooldown 60 detik.
- Ada tiga daftar anti-cheat berbeda: `ac_policy`, regex di dynamic_scheduler, dan pola di streamer_optimizer.

Perbaikan: semua operasi handle ke proses/thread game lewat satu gerbang `ac_policy.allow_handle_ops(game_exe)`. Operasi level-thread memakai allowlist (hanya game yang diketahui aman), bukan denylist. Setelah AccessDenied pada PID game, jangan retry sampai PID berubah.

Tes: game AC (mock) tidak pernah menerima `cpu_affinity()` set dari verifier, streamer, atau scheduler; game di luar allowlist tidak menerima operasi level-thread.

### R11-08 [Medium] Audio Sanctuary dan topologi CPU hard-code

- "Steril" hanya berarti proses yang disentuh Sokara dijauhkan dari 14/15. Proses lain, layanan Windows, DPC, dan ISR tetap bisa dijadwalkan di sana. Lokasi DPC/ISR audio ditentukan routing interrupt perangkat, bukan affinity game.
- Pada 3700X, logical 14 dan 15 adalah dua thread SMT dari satu core fisik (core 7). audiodg (HIGH) dan RNNoise berbagi core itu, sehingga kontensi DSP terjadi di core yang sama.
- Pada CPU 8 thread, sanctuary memakan 25% thread.
- Semua zona memakai asumsi "setengah pertama = CCX0" dan "16 thread = 3700X". Ini salah untuk Intel hybrid (P/E core) dan rapuh untuk CPU lain. Aplikasi ini juga dibagikan ke teman (`CARA_PAKAI_UNTUK_TEMAN.md`).
- Core terbaik CPPC (preferred cores) pada 3700X bisa saja ada di CCX1. Mengunci game ke CCX0 bisa membuang core tercepat.

Perbaikan:
1. Turunkan topologi dari `GetLogicalProcessorInformationEx(RelationCache)`, kelompokkan L3 per CCX. Untuk preferred core, coba `GetSystemCpuSetInformation` (`SchedulingClass`/`EfficiencyClass`; verifikasi perilakunya di 3700X). Simpan hasil di satu modul topologi.
2. Ganti teks "steril/tidak pernah stutter" di UI dan dokumen menjadi "dikurangi kontensi dari proses yang dikelola Sokara".
3. Sanctuary opsional dan otomatis OFF untuk CPU kurang dari 12 thread.

### R11-09 [Medium] Kerja berat di GUI thread dan scanner proses ganda

- `MainWindow._on_telemetry_updated` (setiap tick telemetri, kira-kira 1 detik) membuka registry HKLM, membaca nama CPU, menjalankan regex, dan `setText` label spesifikasi setiap kali. Cukup dilakukan sekali saat start.
- Setiap 2 tick, `_on_telemetry_updated` memanggil `_refresh_poka_yoke` -> `PokaYokeGuardian.inspect_system_conflicts()` di GUI thread. Fungsi ini memakai snapshot proses (TTL 1.5 detik; bila kadaluarsa, `process_iter`), `get_frame_pacer_status`, dan `psutil.Process(...).name()`. Ini kandidat micro-freeze UI berkala.
- `MainWindow._check_game_running_status` menjalankan `process_iter` di GUI thread dan dipanggil 12 handler (restore tweak, rollback, AFK, DNS).
- Pemindai proses paralel: GameWatcherWorker, realtime_game_sentinel, ProActiveScheduler, ProBalance, StreamingZoneVerifier (5 detik saat streaming, plus `children(recursive=True)` per proses cocok), PokaYoke, dan AutoISLC. Masing-masing iterasi seluruh tabel proses sendiri-sendiri.

Perbaikan: satu `ProcessSnapshotService` (thread latar, 1-2 detik) yang dibaca semua modul; Poka-Yoke dan cek game jalan di worker, hasil dikirim lewat signal. Label spesifikasi dibuat sekali. Ukur sebelum/sesudah dengan durasi handler (`time.perf_counter` di sekitar slot, log bila lebih dari 16 ms).

### R11-10 [Low] Daftar "background noise" mengenai komponen penting

`dynamic_scheduler` menurunkan `steamwebhelper.exe` (yang juga menjalankan overlay Steam in-game) dan `riotclientservices.exe` ke BELOW_NORMAL + I/O very low saat game berjalan. Untuk game Steam, overlay bisa lambat; untuk game Riot, ini menyentuh proses klien anti-cheat. Keluarkan keduanya dari daftar, juga semua proses launcher/anti-cheat yang ada di `ac_policy`.

### R11-11 [Low] Teks dan data menyesatkan di UI/dokumen

- Label CCX "0ns Inter-CCX" di `core_visualizer`.
- Poka-Yoke memakai default refresh 160 Hz dan teks "0xFFFF" untuk profil AAA.
- Explainer: jumlah tes (456 vs 442 di laporan R10), klaim "tidak pernah stutter", dan "terverifikasi pada hardware nyata" tanpa data.

Ganti dengan teks yang sesuai kode dan hapus klaim tanpa data.

---

## 2. Konflik Windows / AMD Adrenaline (ringkasan untuk crash risk)

| Sumber risiko | Modul | Kenapa | Status |
|---|---|---|---|
| Key PowerPlay `PP_*` (power gating, GfxOff, D3Cold, dummy pstates, deep sleep) | gpu_clock_lock, governor | Dibaca driver saat init; bisa tertinggal setelah crash; restore merusak nilai asli | R11-05 |
| Interrupt affinity GPU + `DevicePriority=3` | streamer_optimizer / frame_pacer | Permanen, tanpa backup, berlaku setelah reboot | R11-04 |
| MMCSS SystemProfile Tasks | streamer_optimizer | Permanen, tanpa backup, memengaruhi semua game | R11-04 |
| FRTC / Chill / AntiLag key di class key | wrapper FRTC | Efek belum terbukti; ditulis tiap apply | R10-04 |
| Layer Vulkan RTSS menggantung di HKLM | RTSS (build lama) | Sisa di mesin; Doctor FAIL | R10-02b |
| Handle ke proses/thread game ber-AC | scheduler, verifier, streamer | Akses ditolak/diaudit | R11-07 |

Prinsip untuk semua baris di atas: tidak ada penulisan driver/kernel-level otomatis per game. Semuanya tweak manual, default OFF, restore persis, masuk journal.

---

## 3. Urutan kerja

1. R11-05 dan R11-04 (restore yang merusak dan perubahan permanen tanpa backup), bersamaan dengan R10-08 (fail-closed snapshot).
2. R11-01 + R11-02 + R11-03 (satu kebijakan affinity, deteksi streaming eksak, buang zona 2-thread).
3. R11-07 (gerbang anti-cheat tunggal).
4. R11-06 (restore affinity/priority asli).
5. R11-09 (GUI thread), R11-08 (topologi), R11-10, R11-11.

## 4. Verifikasi manual di mesin

| ID | Apa | Bukti |
|---|---|---|
| V-1 | Nama exe nyata TikTok LIVE Studio dan child-nya, serta OBS (`obs-browser-page.exe`, dll.) | Daftar dari Task Manager/Process Explorer saat live |
| V-2 | OBS dengan zona 8-9 vs 8-13 vs tanpa pin | OBS Stats: rendering lag, encoding lag, dropped frames, 10 menit masing-masing |
| V-3 | Apakah `PP_MinGfxClkFreq` / `PP_*` berefek tanpa reboot | Log HWiNFO clock GPU sebelum/sesudah apply, lalu sesudah reboot |
| V-4 | Nilai MMCSS SystemProfile dan Affinity Policy GPU sebelum/sesudah mode streamer | Export registry kedua key |
| V-5 | Durasi slot GUI (`_on_telemetry_updated`, `_refresh_poka_yoke`) | Log perf_counter, 5 menit idle + 5 menit game |
| V-6 | Preferred core CPPC pada 3700X user | Ryzen Master / HWiNFO; bandingkan dengan zona CCX0 |
| V-7 | Status audiodg setelah Sokara ditutup | Process Explorer: affinity dan priority |

## 5. Definition of Done

- `python tests\run_all_tests.py` hijau, dengan tes baru R11-01..R11-07 (positif + negatif).
- Tidak ada `winreg.SetValueEx` langsung tanpa backup di streamer_optimizer, frame_pacer (IRQ), dan gpu_clock_governor. Buktikan dengan tes statis yang memindai sumber `.py` dan, untuk modul `.pyc`, dengan wrapper di `core/__init__.py`.
- Satu modul kebijakan affinity, satu modul topologi, satu daftar aplikasi streaming, satu gerbang anti-cheat.
- Dokumen dan UI tidak lagi memuat klaim "steril", "tidak pernah stutter", atau "0ns".
- Tabel V-1..V-7 terisi data mentah, atau ditandai "belum diverifikasi" beserta alasan.
