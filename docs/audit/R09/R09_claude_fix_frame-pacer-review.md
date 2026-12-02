# AUDIT_FIX_ROUND9_FRAME_PACER_REVIEW.md

Untuk: Antigravity. Dari: Claude. Sumber: `AUDIT_ROUND9_CLAUDE_FRAME_PACER_REPORT.md` (8 temuan) + verifikasi ulang ke kode terbaru (mtime 8 Okt 2026, sesudah klaim Round 8).

Aturan baku tetap berlaku (CLAUDE.md / AGENTS.md): tanpa bcdedit, tanpa hapus file (pindah ke `backups/` atau `scratch/`), tanpa emoji di UI, registry = baca nilai lama -> simpan `backup_*` di settings_store -> verifikasi -> tulis, restore persis, `DeleteValue` hanya bila aslinya NOT_PRESENT, core 14/15 = Audio Sanctuary, affinity lewat `core/affinity_arbiter.py`, subprocess lewat `core/safe_exec.py`, log lewat `flight_recorder.record_event(subsystem, event_type, message, level, data)`, tiap fix wajib punya regression test, baseline `python tests\run_all_tests.py`.

Batasan audit ini (jujur): saya hanya membaca kode (.py dan hasil disassembly .pyc untuk `frame_pacer`, `precision_pacer_engine`, `display_cadence_harmonizer`, `frame_pacer_widget`). Saya tidak menjalankan app, tidak menjalankan tes, dan tidak punya data frametime. Semua klaim dampak (ms, MHz, persen) di laporan Round 9 maupun di dokumen ini yang belum diukur ditandai [BELUM DIUKUR].

---

## 0. Verdict 8 temuan Round 9

| # | Temuan laporan | Verdict | Severity nyata | Alasan singkat |
|---|---|---|---|---|
| 1 | VRR ceiling, cap 117 | SEBAGIAN BENAR | Medium | Logika Hz-3 sudah ada (`frame_pacer.get_optimal_vrr_cap`: 120 -> 117) dan dipakai pill "Esports Reflex". Yang bocor: nilai 120 manual / pill "Auto (120Hz)" lolos tanpa clamp. Penjelasan mekanisme di laporan keliru sebagian. |
| 2 | Profil RTSS kehilangan key | BENAR secara fakta, DAMPAK TIDAK TERBUKTI | Medium | `bin/rtss/Profiles/Global` memang tidak punya 7 key itu, template punya. Belum ada bukti bahwa key yang absen = perilaku berbeda. Perlu tes empiris (lihat R9-02). |
| 3 | `AllowTearing="0"` trap | DITOLAK (placebo) | Low | `AllowTearing` bukan key Windows Graphics Preferences. Nilai 0 maupun 1 tidak melakukan apa pun. VRR windowed sudah dinyalakan oleh `VRROptimizeEnable=1` yang ditulis kode yang sama. Ada bug nyata lain di blok ini (R9-N2). |
| 4 | Thread contention PrecisionPacer | SEBAGIAN BENAR | Medium | Biaya nyata ada, tapi mekanisme di laporan (L3 thrash, saturasi Infinity Fabric) tidak terbukti dan mask yang disebut salah (efektif logical 8-11, bukan 8-9). Wrapper affinity di `core/__init__` adalah dead code. |
| 5 | Telemetri UI putus dari RTSS | BENAR | Medium | Widget hanya memanggil `PrecisionPacerEngine.get_metrics`. Koreksi: metrik itu berbasis DWM vblank + DXGI frame statistics, bukan sekadar estimasi timer. Tetap bukan frametime game. |
| 6 | Konflik Adrenaline | TIDAK BISA DIVALIDASI seperti ditulis | Medium | Beberapa klaim (XML di `%LOCALAPPDATA%\AMD\CN\`) tidak bisa saya buktikan. Fakta yang terbukti di kode: Sokara sendiri yang menulis `AntiLag=1` dan `FlipQueueSize=1`. |
| 7 | C-state inhibitor | ARAH BENAR, DETAIL SALAH, ADA CACAT LEBIH BESAR | High | Tidak ada backup nilai asli, restore memakai angka hard-code, tidak ada journal, dan dipanggil di setiap apply. Klaim "4.4 GHz vs 3.9-4.1 GHz" [BELUM DIUKUR]. |
| 8 | Deteksi VRR false-negative | BENAR, DAMPAK JAUH LEBIH KECIL dari laporan | Low | Hasil `harmonized_fps` tidak dipakai siapa pun; `switched` selalu False. Dampak hanya status/UI. Tapi detektornya memang mati dan dibutuhkan R9-01. |

Temuan baru yang tidak ada di laporan (detail di bagian 2):

| ID | Judul | Severity |
|---|---|---|
| R9-N1 | `pin_game_process_working_set(pid, 128MB, 256MB)` dijalankan ke setiap game | High (potensi sumber stutter, perlu ukur) |
| R9-N2 | `restore_console_presentation_tuning` menimpa `DirectXUserGlobalSettings` user dengan baseline buatan sendiri; `GameDVR_*` dan preferensi per-exe ditulis tanpa backup | High |
| R9-N3 | Efektivitas semua key driver AMD (FRTC/Chill/AntiLag/FlipQueue) belum pernah dibuktikan | High (risiko "80% stabil" semu) |
| R9-N4 | Wrapper affinity dead code dan melanggar aturan arbiter | Low |
| R9-N5 | Bundle `bin/rtss/Profiles/{Global,Config}` adalah salinan mesin dev | Low |
| R9-N6 | `get_optimal_vrr_cap` jatuh ke 160 Hz bila deteksi Hz gagal | Low |

---

## 1. Protokol ukur WAJIB sebelum dan sesudah tiap fix

Laporan Round 9 menyebut penyebab tanpa satu pun data frametime. Itu sebabnya sisa 20% belum tertutup. Dari sini, tidak ada fix yang boleh diklaim "memperbaiki stutter" tanpa angka.

Alat: PresentMon (atau CapFrameX) untuk frametime per-present, HWiNFO64 untuk "Effective Clock" per core + suhu, PerfMon untuk `Process(<game>)\Page Faults/sec` dan `Working Set`.

Skenario baku: game yang sama, lokasi/benchmark sama, 3 kali jalan x 3 menit, per konfigurasi. Matriks minimum:

| Kode | Konfigurasi |
|---|---|
| A | Semua fitur Sokara OFF (baseline Windows) |
| B | Kondisi sekarang (RTSS 120) |
| C | RTSS 117 |
| D | C + C-state clamp OFF |
| E | D + working set pin OFF |
| F | E + PrecisionPacer observer mode |
| G | FRTC 117 (engine amd, tanpa RTSS) |

Metrik yang dicatat: frametime stdev, p99 dan p99.9 frametime, jumlah frame > 1.5x median, jumlah frame > 2x median, 1% low dan 0.1% low FPS, rata-rata clock efektif core terpakai, suhu, Page Faults/sec.

Hasil masuk ke `docs/frame_pacer_ab_results.md` (tabel). Keputusan default (mis. C-state clamp default ON/OFF) diambil dari tabel itu, bukan dari asumsi.

---

## 2. Rincian per temuan

### R9-01 (Round9 #1) VRR cap: kebocoran di jalur Auto / 120 manual

Terverifikasi di kode:
- `frame_pacer.get_optimal_vrr_cap(monitor_hz)`: hz<=75 -> max(30,hz-2); hz<=180 -> max(60,hz-3); hz<=280 -> max(120,hz-4); selain itu max(144,hz-5). 120 -> 117.
- `_apply_hot_pacing_locked`: `if vrr_guard or target_fps == -1: target_fps = get_optimal_vrr_cap()`. Clamp hanya aktif untuk preset `esports_vrr_guard` / nilai -1. Nilai 120 langsung dari `spin_quick_fps`, combo, atau pill "Auto (120Hz)" tidak di-clamp.
- `FramePacerWidget._update_native_pills_for_hz`: pill Auto memakai Hz native; pill Esports Reflex memakai `get_optimal_vrr_cap`.

Koreksi atas laporan:
- "Frame 8.18 ms menembus batas atas FreeSync lalu terjadi 1-frame hitch 8.33 -> 16.66 ms" tidak akurat. Pada VRR + VSync, frame yang terlalu cepat menunggu panel siap (menambah latensi), bukan melompat ke 16.7 ms. Mekanisme yang benar: bila limiter berada di atau di atas Hz panel, pipeline berpindah dari rezim VRR ke rezim ter-gate VSync/tearing, dan fase limiter vs scanout menjadi acak. Rekomendasi Hz-3 tetap benar. Dampak "100% judder hilang" [BELUM DIUKUR].
- Cap 117 HANYA benar bila VRR benar-benar aktif di monitor/driver. Bila VRR mati, 117 pada 120 Hz bukan pembagi bulat dan malah menimbulkan judder periodik. Maka clamp harus tergantung status VRR yang andal (R9-08).

Perbaikan:
1. Taruh clamp di SSOT `core/pacer_backend.py::apply()` (bukan di UI), supaya semua jalur (UI, pill, sentinel, profile) kena:
   ```python
   def _vrr_clamp(fps: int, hz: int, mode: str) -> tuple[int, bool]:
       # mode: "on" | "off" | "auto"
       if fps <= 0 or hz <= 0 or mode == "off":
           return fps, False
       if mode == "auto" and vrr_status().get("supported") is not True:
           return fps, False
       cap = frame_pacer.get_optimal_vrr_cap(hz)
       if fps > cap and fps <= hz + 5:   # hanya yang mendekati/atas Hz; 60/90 dst tidak disentuh
           return cap, True
       return fps, False
   ```
   Hasil: `apply()` mengembalikan `requested_fps`, `effective_fps`, `vrr_clamped`. Log `flight_recorder.record_event("PACER_BACKEND","VRR_CLAMP",...)` sekali per perubahan (bukan per polling).
2. Setting baru `display_vrr_mode` (`auto` default / `on` / `off`) di settings_store, toggle di UI (teks tanpa emoji): "VRR / FreeSync aktif di monitor ini".
3. `get_optimal_vrr_cap`: jangan fallback ke 160 Hz bila deteksi Hz gagal (R9-N6). Wrapper di `core/__init__` yang membungkus fungsi ini harus melempar/mengembalikan 0 -> jalur pemanggil tidak meng-clamp.
4. Tooltip pill Auto: tampilkan "Auto (120Hz) -> 117 saat VRR aktif" supaya user paham.

Tes (negatif wajib):
- `mode=on, hz=120, fps=120 -> 117`; `fps=117 -> 117 tanpa flag clamped`; `fps=90 -> 90`; `fps=60 -> 60`.
- `mode=off, fps=120 -> 120`.
- `mode=auto` dan `vrr_status.supported=None -> 120` (tidak menebak).
- Tes yang HARUS GAGAL bila `_vrr_clamp` dicabut dari `apply()`.

### R9-02 (Round9 #2) Profil RTSS: key timing

Terverifikasi:
- `bin/rtss/ProfileTemplates/Global` bagian `[Framerate]` memuat `SyncFlush=1`, `Yield=2`, `PassiveWait=1`, `PassiveWaitThreshold=70`, `PassiveWaitLimit=2000`, `PassiveWaitInterleave=0`, `ActiveWaitLimit=2000`, `HighResolutionTimer=1`, dan sekitar 25 key lain.
- `bin/rtss/Profiles/Global` (yang disalin `provision_rtss_runtime` ke runtime user) hanya punya 12 key di `[Framerate]` dan ber-`[Info] Timestamp=08-10-2026 16:34:06` (artinya pernah ditulis ulang oleh RTSS sendiri lewat SaveProfile). Kesimpulan yang aman: SaveProfile milik RTSS tidak menulis key timing itu. Apakah RTSS lalu memakai default internal yang sama dengan template, tidak diketahui.
- Klaim laporan "overshoot 0.5-1.0 ms" dan target "< 0.1 ms" [BELUM DIUKUR]. Key-key itu nilainya sama dengan default template; jika default internal RTSS memang sama, menambahkannya tidak mengubah apa pun.

Perbaikan (aman terlepas dari hasil tes empiris):
1. Ganti sumber seed: bila `Profiles\Global` runtime belum ada, salin dari `ProfileTemplates\Global` (kanonik, vendor), BUKAN dari `bin/rtss/Profiles/Global` salinan dev. Lalu `patch_profile_file(limit_fps=..., stealth_osd=...)`.
2. Bila `Profiles\Global` runtime sudah ada: jangan timpa. Tambahkan HANYA key timing yang absen (whitelist: `HighResolutionTimer, SyncFlush, Yield, PassiveWaitThreshold, PassiveWaitLimit, ActiveWaitLimit`) lewat fungsi baru `ensure_template_keys(profile_path, template_path, whitelist)`. Sebelum modifikasi pertama, ambil backup tunggal (invarian single-backup dari R8-03: backup hanya ditulis bila belum ada).
3. `patch_profile_file` saat ini membangun ulang INI dan membuang komentar serta CRLF; pastikan test round-trip tidak menghilangkan key/section yang tidak disentuh.
4. Profil per-exe (`Profiles\<exe>.cfg`) yang tidak mewarisi key tersebut: dokumentasikan bahwa RTSS memakai Global sebagai dasar; jangan buat file per-exe baru tanpa alasan.

Tes empiris (M-2 di bagian 5) menentukan apakah item ini punya efek: muat RTSS dengan profil tanpa key, panggil `SaveProfile`, bandingkan file. Bila RTSS menulis balik key dengan nilai template -> default internal = template -> temuan #2 tidak berdampak, turunkan ke Low.

Tes:
- Seed dari template: file hasil mengandung semua key whitelist.
- File runtime yang sudah ada: key user lain (mis. `Limit=117`, OSD) tidak berubah; hanya key absen yang ditambah; backup dibuat sekali.
- Negatif: tes gagal bila seed masih dari `Profiles\Global` dev.

### R9-03 (Round9 #3) AllowTearing: ditolak, tapi bersihkan

Bukti dari kode:
- `apply_console_presentation_tuning` menulis ke `DirectXUserGlobalSettings`: `AutoHDREnable, FSO_Enable, WindowedOptimizations, DirectFlipEnable, VRROptimizeEnable, SwapEffectUpgradeEnable, AllowTearing, MaxFrameLatency, ConsoleCadenceLock`. Key yang saya kenal sebagai bagian nyata dari string ini di Windows: `SwapEffectUpgradeEnable`, `VRROptimizeEnable`, `AutoHDREnable` (dan `GpuPreference` pada level per-aplikasi). Key lain tidak ada di dokumentasi yang saya ketahui; tidak ada alasan Windows menafsirkannya.
- Flag tearing yang dimaksud laporan (`DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING` + `DXGI_PRESENT_ALLOW_TEARING`) diset oleh game saat membuat swapchain. Registry tidak bisa memberikannya. Artinya mengubah ke `"1"` tidak membuat VRR "kembali aktif".
- VRR pada windowed sudah diminta oleh `VRROptimizeEnable=1` di blok yang sama, jadi klaim "DWM menolak VRR" tidak terbukti.
- Kontrol: `sentinel` memanggil `enforce_process_directflip_preferences(..., allow_tearing=False)`; efeknya juga nol untuk key itu.

Tindakan:
1. JANGAN ubah ke `AllowTearing=1`.
2. Prioritas rendah: berhenti menulis key non-standar (`AllowTearing, FSO_Enable, WindowedOptimizations, DirectFlipEnable, MaxFrameLatency, ConsoleCadenceLock`) setelah M-3 (diff registry saat toggle lewat Settings > Display > Graphics) mengonfirmasi hanya 3 key standar yang ditulis Windows sendiri. Tujuan: kurangi polusi registry, bukan memperbaiki stutter.
3. Hapus teks UI/log yang menyiratkan efek: "FreeSync Dynamic Scanout (AllowTearing=0)", "Console Presentation Mode aktif (... AllowTearing=...)".
4. Variabel `is_non_integer` dihitung tetapi tidak dipakai; hapus atau pakai.

### R9-04 (Round9 #4) PrecisionPacerEngine saat RTSS aktif

Terverifikasi:
- `_hardened_apply_hot_pacing` selalu memanggil `_orig_apply_hot_pacing` sesudah `pacer_backend.apply`, jadi worker pacer berjalan juga saat engine = rtss.
- Worker asli (`PrecisionPacerEngine._pacer_worker_loop`, .pyc) sendiri yang menetapkan affinity: pada 16 logical CPU `primary_mask = 0xF00` (logical 8-11), fallback `0x3F00`. Wrapper di `core/__init__.py` (sekitar baris 2381) menetapkan `0x0300` dan prioritas 15, lalu memanggil worker asli yang menimpa affinity. Jadi mask efektif = logical 8-11, bukan 8-9; wrapper hanya dead code, dan memakai `SetThreadAffinityMask` langsung (melanggar aturan arbiter).
- Konstanta 15 (TIME_CRITICAL) memang ada di worker asli, jadi prioritas tinggi bukan dari wrapper.
- `_wait_to_deadline` (wrapper di `core/__init__`): spin akhir sepanjang 1.25-2.0 ms per frame (`spin_threshold = max(0.00125, min(0.0020, target_ms*0.15))`) lewat `native_pause_fn`. Pada 120 FPS itu sekitar 15-24% satu logical CPU, bukan 100%. Klaim laporan "polusi L3 dan saturasi Infinity Fabric" tidak didukung: loop QPC kecil tidak memukul L3. Biaya yang masuk akal: (a) satu core fisik (logical 8-11 = core fisik 4 dan 5 di CCX1) dipakai thread TIME_CRITICAL + MMCSS "Games" yang bisa memreempt thread game di logical yang sama, (b) kontensi sibling SMT, (c) core tidak masuk idle (menyuapi R9-07). Seluruhnya [BELUM DIUKUR].
- `_apply_frtc_micro_tune` hanya menyimpan state internal (`_pi_deadline_lead_ticks`, `active_correction_fps`, ...). Saya tidak menemukan jalur di worker yang menulis registry/driver atau mengubah present game. Dugaan kuat: pacer ini adalah pengamat (metrik DWM vblank + DXGI stats), bukan limiter, pada engine apa pun. Antigravity wajib memverifikasi dengan membaca seluruh worker dan menyatakan hasilnya.

Perbaikan:
1. Tambahkan flag `observer_mode` pada PrecisionPacerEngine yang diset dari wrapper start berdasarkan `pacer_backend.current_engine()` (minimal untuk `rtss`; bila verifikasi di atas menyatakan pacer memang tidak mem-pace apa pun, berlaku untuk semua engine, dikendalikan setting `pacer_observer_always`).
2. Observer mode: `_wait_to_deadline` memakai waitable timer sampai deadline tanpa spin (toleransi 0.5 ms cukup untuk metrik), prioritas thread NORMAL/ABOVE_NORMAL, tanpa MMCSS "Games".
3. Karena `kernel32` dipanggil langsung dari .pyc worker, cara menetralkan SetThreadPriority/SetThreadAffinityMask milik worker asli: ganti referensi modul `core.precision_pacer_engine.kernel32` dengan proxy tipis yang meneruskan semua atribut kecuali dua fungsi itu ketika `observer_mode` aktif (affinity diarahkan ke arbiter). Dokumentasikan risikonya; sediakan fallback bila proxy gagal (jangan crash, log `WARN`).
4. Hapus wrapper affinity yang dead (atau ganti dengan panggilan `affinity_arbiter`). Core 14/15 tidak boleh disentuh.
5. Jangan matikan thread: itu sumber telemetri (lihat R9-05).

Tes:
- Observer mode: `_wait_to_deadline` tidak memanggil `native_pause_fn` (mock), prioritas tidak 15.
- Engine non-rtss tanpa `pacer_observer_always`: perilaku lama.
- Negatif: tes gagal bila observer flag dibuang dari wrapper start.

### R9-05 (Round9 #5) Telemetri UI

Terverifikasi: `FramePacerWidget._on_telemetry_tick`, `_check_for_anomalies`, dan `FramePacerMiniWidget._on_telemetry_tick` (semua .pyc) hanya memanggil `PrecisionPacerEngine.get_metrics`. `read_rtss_shared_memory()` tidak dipanggil dari mana pun di UI.

Koreksi: `get_metrics` bukan hanya timer internal; ia menggabungkan `query_dwm_vblank_timing`, `_dxgi_sync.query_frame_statistics`, `flips_outstanding`, `frames_dropped`, `frames_missed`. Itu tetap pengukuran sisi display/pengamat, bukan frametime render game. Jadi saat ini tidak ada sumber frametime game di app.

Karena widget hanya .pyc, jangan modifikasi UI. Sambungkan di lapisan data:
1. Modul baru `core/frametime_source.py`:
   - `get_snapshot()` -> `{"source": "rtss_shm"|"etw"|"pacer", "fresh": bool, "fps":..., "frametime_ms":..., "p1_low_ms":..., "stdev_ms":..., "history":[...]}`.
   - Sampler thread hanya hidup saat game aktif dan UI terlihat; prioritas normal; tanpa spin.
2. Sumber RTSS: `read_rtss_shared_memory(pid)` (parser sekarang sudah memakai `mmap` panjang 0 dan layout offset yang konsisten dengan SDK: pid, name[260], flags, time0, time1, frames, frametime). Catatan penting: `dwFrameTime` hanya satu sampel terakhir dan `fps` adalah rata-rata periode; polling 100-200 Hz akan alias. Dari ingatan saya, SDK RTSS versi baru juga menyediakan buffer frametime sirkular (`dwStatFrameTimeBuf[]` + posisi + framerate) yang hanya terisi bila statistik frametime aktif (`[Statistics] FrametimeCalc=1`). WAJIB diverifikasi terhadap header SDK yang sebenarnya sebelum dipakai (M-4). Bila ada, baca buffer itu untuk seri per-frame.
3. Sumber non-RTSS (engine amd / game AC): `core/present_telemetry_etw` sudah ada di repo. Antigravity harus membaca modul itu, menyatakan apakah ia memberi seri present per-proses, dan memakainya sebagai sumber `etw`. Ini menutup lubang di mana game AC tidak punya RTSS sama sekali.
4. Overlay di `_hardened_get_metrics` (core/__init__.py ~2281): bila `frametime_source.get_snapshot()["fresh"]` maka timpa `instant_ms, avg_ms, jitter_ms, one_percent_low_ms, worst_ms, history` dan tambahkan `source`; bila tidak, biarkan nilai pacer dan set `source="pacer_estimate"`. Jangan mencampur sebagian field dari dua sumber.
5. Tampilkan label sumber di tempat yang bisa diubah (Doctor, tray tooltip, overlay `in_game_debug_pill.py`), karena widget .pyc tidak bisa diberi label baru.

Tes: mock shm; mock ETW; basi (stale > 500 ms) -> kembali ke pacer; PID game berbeda -> tidak tercampur; negatif: tes gagal bila overlay dicabut.

### R9-06 (Round9 #6) Konflik Adrenaline

Tidak terbukti / tidak bisa saya verifikasi:
- Klaim bahwa Adrenaline membaca konfigurasi per-game dari XML di `%LOCALAPPDATA%\AMD\CN\`. Yang saya ketahui di folder itu berbentuk basis data biner (`gmdb.blb`), bukan XML; ini dari ingatan, verifikasi di mesin (M-5).
- Mekanisme "bentrok fase Anti-Lag vs RTSS" (7.0 / 9.6 ms bergantian) tidak punya data; itu hipotesis.
- Radeon Chill, Enhanced Sync, Radeon Boost: efek buruk pada frametime memang plausibel bila aktif, tetapi aktif atau tidaknya hanya bisa dibaca dari Adrenaline/ADLX, bukan dari tebakan.

Terbukti di kode:
- `apply_console_presentation_tuning` (blok 4) menulis `AntiLag=1`, `FlipQueueSize=1`, `TurboSync=0` ke HKLM class key setiap adapter AMD dan `HKCU\Software\AMD\DVR`. Jadi "risiko Anti-Lag" adalah akibat langsung Sokara sendiri.
- Fungsi driver-level Anti-Lag (varian injeksi) pernah menimbulkan insiden dengan anti-cheat Valve pada 2023 (dari ingatan; verifikasi sebelum dijadikan alasan di UI). Ini alasan tambahan agar tidak menyalakannya diam-diam untuk semua game.

Tindakan:
1. Jadikan tulis `AntiLag`/`FlipQueueSize` opt-in (`tweak_driver_antilag`, default OFF) sampai matriks A/B (bagian 1) membuktikan manfaat. Restore tetap simetris bila pernah ditulis.
2. Jangan bangun "Adrenaline Shield" otomatis yang menulis ulang pengaturan. Buat advisory baca-saja: Doctor WARN dengan teks "Periksa di Adrenaline: Radeon Chill, Enhanced Sync, Radeon Boost harus Off untuk game ini. Sokara tidak dapat membaca status ini secara andal." Bila ADLX bisa dipanggil via ctypes (`amdadlx64.dll`, antarmuka pengaturan 3D: Chill, Anti-Lag, Enhanced Sync, Boost; verifikasi terhadap header ADLX), tambahkan pembacaan baca-saja; kalau tidak bisa, biarkan advisory teks.
3. Tidak ada klaim "aman untuk anti-cheat" pada tooltip UI sebelum ada bukti (ini sudah dicatat sejak Round 8).

### R9-07 (Round9 #7) C-state / power plan

Terverifikasi di `core/cstate_inhibitor.py` dan pemanggilnya:
- Menulis ke skema aktif (AC saja): `PROCTHROTTLEMIN=100`, `PROCTHROTTLEMAX=100`, `5d76a2ca-e8c0-402f-a133-2158492d58ad` (processor idle disable) `=1`, `PERFBOOSTMODE=2`, lalu `/setactive`.
- `restore` memakai angka hard-code: MIN=5, idle disable=0, boost mode=1. `PROCTHROTTLEMAX` tidak pernah dipulihkan. Nilai asli user (mis. skema "AMD Ryzen Balanced" atau "High performance" dengan nilai berbeda) hilang. Ini melanggar aturan "restore persis" untuk perubahan sistem.
- Dipanggil di `_hardened_apply_hot_pacing` (core/__init__.py ~571) untuk SETIAP `clean_fps > 0`, tanpa melihat engine, dan tiap panggilan menjalankan 5 proses `powercfg` berurutan (timeout 1.5 s masing-masing, jadi sampai 7.5 s sinkron di thread pemanggil).
- Tidak ada entri di `session_journal` (tidak ada referensi powercfg/cstate di sana). Crash atau kill proses = skema daya user tetap terkunci 100%/idle-disabled.

Evaluasi klaim laporan:
- Arah benar: mematikan idle OS membuat semua core terus aktif (C0), dan MIN 100% menahan frekuensi tinggi; keduanya memakan anggaran daya/termal yang dipakai Precision Boost. Angka "4.4 GHz vs 3.9-4.1 GHz" dan "turun 300-500 MHz" [BELUM DIUKUR]. Jangan dijadikan target; ukur clock efektif (HWiNFO) di matriks A/B.
- Saran laporan "pertahankan core parking unpark" tidak relevan: kode ini tidak menyentuh parking (`CPMINCORES`).
- Rujukan "C6" bergantung pada BIOS (Global C-State Control), bukan pengaturan Windows ini. Pengaturan Windows hanya menghentikan OS memasukkan core ke idle state.

Perbaikan:
1. Sebelum menulis: baca skema aktif (`powercfg /getactivescheme`, ambil GUID dengan regex), baca nilai AC saat ini untuk 4 setting (`/query <scheme> SUB_PROCESSOR <guid>`; output terlokalisasi, jadi ambil dua token `0x........` terakhir = [AC, DC]). Simpan ke `settings_store["backup_powercfg_v1"]` = `{"scheme": guid, "ac": {min,max,idle,boost}}` hanya bila belum ada (single-backup).
2. Journal write-ahead: catat niat sebelum `powercfg` pertama, hapus entri setelah restore sukses; `reconcile_startup_recovery` memulihkan bila entri tersisa. Ikuti pola journal RTSS (baca `session_journal.py` untuk API-nya).
3. Restore: tulis nilai persis dari backup ke skema bernama di backup (bukan "skema aktif sekarang"); verifikasi dengan membaca ulang; hanya setelah itu hapus backup dan flag `cstate_opt_active`.
4. Idempoten: bila `cstate_opt_active` sudah True dan backup ada, jangan jalankan ulang 5 proses.
5. Eksekusi di thread latar, bukan di jalur `apply_hot_pacing`; hasil dikembalikan async.
6. Keputusan isi clamp (apakah `IDLEDISABLE=1` dan `MIN=100` dipertahankan) diambil dari matriks A/B konfigurasi B vs D. Sampai ada data: default OFF untuk `IDLEDISABLE`, dan `tweak_cstate_opt` tetap hanya tersedia sebagai opsi manual.

Tes: backup persis (termasuk MAX bukan 100 dan boost mode bukan 1); restore persis; crash simulasi lalu `reconcile` memulihkan; panggilan kedua tidak spawn proses (mock `safe_exec`); negatif: tes gagal bila restore memakai angka hard-code.

### R9-08 (Round9 #8) Deteksi VRR

Terverifikasi: `_is_vrr_active` membaca `HKLM\...\Class\{4d36e968-...}\000N` pada adapter yang `DriverDesc` mengandung "AMD"/"Radeon", mencari value `FreeSyncEnabled`, `KMD_EnableFreeSync`, `AdaptiveSyncEnabled` == 1. Saya tidak mengenal ketiga nama itu sebagai key driver yang nyata; hampir pasti selalu False. Usulan laporan (`DAL2_DATA__2_0\DisplayPath_...`) juga tidak saya kenal; jangan diimplementasikan tanpa bukti di mesin.

Dampak sebenarnya (koreksi laporan): `_safe_harmonize_display_for_cadence` (core/__init__.py ~2411) selalu mengembalikan `switched=False`; `_apply_hot_pacing_locked` hanya membaca `switched`, `new_hz`, `message` dari hasilnya. `harmonized_fps`, `pulldown_prevented`, dan `DisplayCadenceHarmonizer.calculate_integer_divisor_fps` tidak dipakai oleh modul mana pun (saya pindai semua .py dan .pyc di `core/` dan `ui/`). Jadi snapping 80 -> 60/120 yang dibayangkan laporan TIDAK terjadi pada target pacing. Dampak nyata: status/pesan UI, `_is_harmonized`, dan (setelah R9-01) clamp VRR.

Perbaikan:
1. Modul .py baru `core/display_vrr.py` dengan fungsi `vrr_status()` -> `{"supported": True|False|None, "range": (min,max)|None, "enabled": True|False|None, "source": "override"|"edid"|"unknown"}`:
   - Override `display_vrr_mode` dari setting menang.
   - `supported` dari EDID: `HKLM\SYSTEM\CurrentControlSet\Enum\DISPLAY\<id>\<instance>\Device Parameters\EDID`, parse deskriptor Range Limits (tag 0xFD: min/max vertical rate) dan blok vendor CTA-861 AMD (OUI 00-00-1A) untuk rentang FreeSync. Detail byte offset diverifikasi terhadap spesifikasi (EDID 1.4 / CTA-861) dan sampel EDID monitor user (M-6).
   - `enabled`: EDID tidak menyatakan apakah VRR dinyalakan di Adrenaline/OSD monitor; kembalikan `None` kecuali ADLX tersedia. Jangan menebak.
2. `_is_vrr_active` memanggil `vrr_status()` dan mengembalikan `supported is True and enabled is not False`.
3. Perbaiki fallback `cur_hz = 120` pada wrapper harmonize dan restore (dipakai bila `win32api` tidak ada): gunakan `frame_pacer.get_primary_monitor_refresh_rate()` atau `ctypes EnumDisplaySettingsW`. Cek apakah `pywin32` ada di `requirements.txt` dan di bundel PyInstaller.

Tes: EDID sampel (bytes) -> `supported=True, range=(48,120)`; EDID tanpa deskriptor -> `None`; override `off` menang; negatif: tes gagal bila `_is_vrr_active` kembali ke nama value lama.

---

## 3. Temuan baru (bug hunting lanjutan)

### R9-N1 [High, potensi] Working set game dibatasi 128-256 MB

`hardware_present_engine.enforce_process_directflip_preferences(..., working_set_mb=256)` dipanggil sentinel (`realtime_game_sentinel.py` ~697) untuk setiap game, lalu `pin_game_process_working_set(pid, min_ram_mb=128, max_ram_mb=256)` memanggil `SetProcessWorkingSetSizeEx(hProc, 128MB, 256MB, QUOTA_LIMITS_HARDWS_MIN_ENABLE)`.

Masalah:
- Docstring menyatakan "mengunci working set di RAM". Efek sebenarnya kebalikannya: hanya batas bawah (128 MB) yang "keras"; batas atas 256 MB adalah batas lunak untuk proses yang aslinya memakai beberapa GB. Memanggil API dengan maksimum di bawah working set saat ini memicu trimming, dan manajer memori memperlakukan proses sebagai melebihi kuota, sehingga halaman mudah dipindah ke standby/pagefile. Hasilnya bisa berupa soft/hard page fault saat gameplay, tepat gejala micro-stutter yang dicari. Besarnya [BELUM DIUKUR]; di RAM longgar mungkin hampir tidak terasa, di tekanan memori terasa.
- `OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION)` ke proses game dengan anti-cheat kernel adalah hal yang sebaiknya dihindari; pesan fallback di fungsi itu sendiri sudah menyebut "kompatibilitas anti-cheat".

Perbaikan: default hapus pemanggilan (`working_set_mb=0` di sentinel); simpan fungsi di balik setting `tweak_pin_working_set` default OFF. Bila dipertahankan: jangan pernah menetapkan maksimum di bawah `peak working set` yang dibaca lewat `GetProcessMemoryInfo`; jangan sentuh game pada daftar `ac_policy`.

Ukur (matriks E): `Process(<game>)\Working Set`, `Page Faults/sec`, `Pages Input/sec`, jumlah frame > 2x median.

Tes: sentinel tidak memanggil pin saat setting OFF; dengan setting ON dan nama game AC, pin tidak dipanggil; negatif: tes gagal bila default kembali 256.

### R9-N2 [High] Restore DirectX menimpa nilai user; beberapa perubahan tanpa backup

Di `restore_console_presentation_tuning`:
- Bila `backup_dx_DirectXUserGlobalSettings` None (restore dipanggil tanpa apply sebelumnya: mis. `apply_hot_pacing(0)`, shutdown, sentinel restore, pemulihan awal), cabang `else` MENULIS `AutoHDREnable=0;VRROptimizeEnable=1;DirectFlipEnable=1;SwapEffectUpgradeEnable=1;` ke `DirectXUserGlobalSettings` user. Itu mengubah pengaturan Auto HDR / VRR / windowed optimizations milik user tanpa backup. Seharusnya no-op bila tidak ada backup.
- `GameDVR_FSEBehaviorMode`, `GameDVR_HonorUserFSEBehaviorMode`, `GameDVR_DXGIHonorFSEWindowsCompatible`, `GameDVR_EFSEFeatureFlags` di `HKCU\System\GameConfigStore` ditulis oleh `apply_console_presentation_tuning` tanpa backup dan tidak pernah dipulihkan.
- `enforce_process_directflip_preferences` menimpa seluruh value per-exe di `UserGpuPreferences` (termasuk `GpuPreference=2`, `AutoHDREnable=0`) dan menambah flag `~ HIGHDPIAWARE` di `AppCompatFlags\Layers`; keduanya tanpa backup dan tanpa restore. Preferensi GPU/AutoHDR per-game milik user hilang permanen.
- Entri MuMu per-exe juga tidak pernah dihapus.

Perbaikan:
1. Semua penulisan di atas lewat `registry_backup.safe_registry_apply` / pola read -> backup -> verify -> write; restore persis; `DeleteValue` hanya untuk yang asalnya NOT_PRESENT.
2. Per-exe: simpan nilai lama ke `backup_dx_perapp::<exe-lowercase-hash>` (nilai string utuh atau NOT_PRESENT); catat flag HIGHDPIAWARE hanya bila Sokara yang menambahkan, dan hapus token itu saja saat restore.
3. Restore tanpa backup = no-op + log `INFO`.
4. Journal: masukkan perubahan registry per-exe ke journal write-ahead seperti RTSS.

Tes: restore tanpa backup tidak menulis apa pun; nilai per-exe user (`GpuPreference=1;`) kembali persis; HIGHDPIAWARE yang sudah ada sebelumnya tidak dihapus; negatif: tes gagal bila cabang `else` baseline kembali.

### R9-N3 [High] Efektivitas key driver AMD tidak pernah dibuktikan

Seluruh jalur FRTC memakai key buatan sendiri (`FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`, `KMD_EnableFlipQueue`, `FlipQueueSize`, `KMD_EnableChill`, `AntiLag`, `KMD_EnableAntiLag`, `TurboSync`) di HKLM class key dan `HKCU\Software\AMD\DVR`. Saya tidak dapat memastikan satu pun key itu dibaca driver Adrenaline modern. Adrenaline menyimpan pengaturan di basis datanya sendiri dan dapat menimpa registry; bisa jadi mode "amd" sebenarnya tidak membatasi apa pun.

Verifikasi (M-1): engine amd, game AC/benchmark, PresentMon 2 menit; cap harus terlihat di FPS. Bandingkan dengan slider "Frame Rate Target Control" di Adrenaline. Bila registry tidak berefek, seluruh klaim "AMD FRTC fallback" dan kebijakan anti-cheat Round 7/8 tidak punya limiter di belakangnya. Modul `frtc_verifier` sudah ada; Antigravity harus menyatakan apakah ia mengukur efek nyata (frametime) atau hanya membaca ulang registry.

### R9-N4 [Low] Lihat R9-04 butir 4 (wrapper affinity dead code, melewati arbiter).

### R9-N5 [Low] Salinan dev ikut terbungkus

`RadeonBoost.spec` membundel seluruh `bin/rtss`, termasuk `Profiles\Global` (ber-timestamp mesin dev) dan `Profiles\Config` (`FnOffsetCache` hasil mesin dev, berisi offset fungsi dan checksum DLL Windows milik mesin Anda). `provision_rtss_runtime` menyalin keduanya ke runtime user. RTSS memvalidasi cache dengan hash sehingga kemungkinan hanya dibuang, tapi tidak ada alasan membawanya. Perbaikan: jangan bundel `Profiles\` sama sekali; seed dari `ProfileTemplates\Global` (R9-02). Catatan: ini juga mengurangi ukuran bundel. Tidak ada penghapusan file: pindahkan ke `scratch/rtss_profiles_dev/`.

### R9-N6 [Low] Fallback Hz 160

`get_optimal_vrr_cap(0)` memanggil `get_primary_monitor_refresh_rate() or 160`. Bila deteksi Hz gagal, monitor 120 Hz mendapat cap 157. Kembalikan 0 / `None` dan biarkan pemanggil tidak meng-clamp.

---

## 4. Urutan kerja

1. Bagian 1: siapkan prosedur ukur dan ambil baseline A dan B. Tanpa ini, item 2-8 tidak boleh diklaim selesai.
2. R9-N2 (backup/restore registry), R9-07 (power plan), R9-N1 (working set). Ketiganya menyangkut keamanan perubahan sistem dan kandidat penyebab nyata.
3. R9-08 lalu R9-01 (VRR status dan clamp).
4. R9-04 (observer mode) lalu R9-05 (sumber telemetri nyata).
5. R9-02 (seed template, setelah M-2).
6. R9-06 (advisory, opt-in), R9-03 (pembersihan), R9-N5, R9-N6.
7. Ulangi matriks A/B; isi `docs/frame_pacer_ab_results.md`; putuskan default dari data.

## 5. Verifikasi manual di mesin (Antigravity tidak boleh mengklaim selesai tanpa ini)

| ID | Apa | Cara |
|---|---|---|
| M-1 | Key driver AMD benar-benar membatasi FPS | Engine amd, PresentMon, bandingkan dengan slider FRTC di Adrenaline |
| M-2 | Apakah key timing RTSS yang absen = default template | Muat profil tanpa key, panggil `SaveProfile` (DLL) atau tutup RTSS bersih, diff file; ulang dengan RTSS 7.3.x yang dibundel |
| M-3 | Key apa saja yang ditulis Windows sendiri ke `DirectXUserGlobalSettings` | Toggle Settings > System > Display > Graphics, ekspor registry sebelum/sesudah |
| M-4 | Layout shared memory RTSS (buffer frametime, ukuran mapping, `dwStatFrameTimeBuf`) | Baca `RTSSSharedMemory.h` dari SDK RTSS yang sesuai versi yang dibundel; jalankan game, dump 4 KB pertama |
| M-5 | Lokasi dan format penyimpanan setting Adrenaline | Periksa `%LOCALAPPDATA%\AMD\CN\`, ubah toggle Chill, lihat file mana yang berubah |
| M-6 | EDID monitor user | Ekspor value EDID dari registry, uji parser pada sampel itu |
| M-7 | VRR benar-benar aktif saat gameplay | Indikator FreeSync pada OSD monitor atau overlay Adrenaline saat game dengan cap 117 |
| M-8 | Clock efektif dan suhu dengan/tanpa clamp C-state | HWiNFO "Effective Clock", konfigurasi B vs D |
| M-9 | Apakah worker pacer mengubah apa pun pada game | Baca seluruh `_pacer_worker_loop`; hitung CPU thread `PrecisionPacerWorker` dengan Process Explorer |

## 6. Definition of Done

- `python tests\run_all_tests.py` hijau (Antigravity yang menjalankan; saya belum menjalankannya).
- Tiap R9-xx dan R9-Nx punya tes positif DAN tes negatif (tes yang gagal bila fiturnya dicabut).
- Tabel M-1..M-9 terisi dengan hasil nyata, atau ditandai "tidak bisa diverifikasi" beserta alasan.
- `docs/frame_pacer_ab_results.md` ada dan berisi minimal matriks A, B, C, D, E.
- Tidak ada penulisan registry/powercfg/profil tanpa backup yang bisa dipulihkan persis.
- Tidak ada klaim dampak (ms, MHz, persen) di kode, tooltip, atau changelog yang tidak ada di tabel ukur.
- Laporan penutup Antigravity memisahkan: dikerjakan dan terverifikasi, dikerjakan tapi belum terverifikasi, ditolak beserta alasannya.
