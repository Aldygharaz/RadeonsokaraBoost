# AUDIT_FIX_ROUND12_STATIC_FPS_STABILITY.md

Untuk: Antigravity. Dari: Claude.

Fokus: dashboard dan frame pacer dengan tujuan FPS statis, stabilitas app, lag, serta konflik dengan Windows dan AMD.

Sumber yang saya baca:
- File .py: `main.py`, `core/__init__.py`, `core/timer_irq_lock.py`, `core/msi_injector.py`, `core/global_hotkeys.py`, `ui/in_game_debug_pill.py`, `ui/toast.py`.
- Disassembly .pyc: `ui/main_window`, `ui/mini_overlay`, `ui/frame_pacer_mini_widget`, `core/native_api`, `core/advanced_kernel`, `core/deep_ram_optimizer`, `core/auto_islc`, `core/daemon`, `core/optimizer`, `core/frtc_engine`, `core/game_mode_shield`, `core/explorer_sniper`, `core/windows_service_suspender`, `core/inspectre_stripper`, `core/telemetry_stripper`, `core/memory_compression`.

Aturan baku CLAUDE.md / AGENTS.md tetap berlaku:
- tanpa bcdedit; tanpa hapus file;
- registry/power/service: baca nilai lama -> backup -> verifikasi -> tulis, restore persis;
- affinity hanya lewat arbiter; core 14/15 untuk Audio Sanctuary;
- setiap fix punya tes positif dan negatif.

Batasan: semua temuan berasal dari kode. Saya tidak menjalankan app, tes, atau game. Angka dampak tidak ada; cara mengukurnya ada di bagian 3.

Item R10 dan R11 yang masih terbuka tetap berlaku. Dokumen ini menambah.

---

## 0. Ringkasan prioritas

| ID | Judul singkat | Area | Severity |
|---|---|---|---|
| R12-01 | VRR "Optimizations" dimatikan global oleh shield/FRTC engine, bertabrakan dengan console tuning | FPS statis / VRR | High |
| R12-02 | Purge RAM (tombol, hotkey, tray, Super Boost, AutoISLC) bisa jalan saat game | Stutter | High |
| R12-03 | Tiga overlay topmost/layered menutupi game: DirectFlip/MPO gugur | FPS statis / latensi | High |
| R12-04 | bcdedit dijalankan setiap start (impor `core`) | Windows | High |
| R12-05 | Recovery startup balapan dengan sesi baru; journal sesi baru terhapus | Stabilitas | High |
| R12-06 | Key yang dibaca saat boot (PP_*, IRQ, MSI, mitigasi, BCD) tidak tertolong recovery; shutdown Windows tidak ditangani | Windows/AMD | High |
| R12-07 | Timer 0.5 ms diklaim "global", padahal per-proses sejak Win10 2004 | FPS statis | Medium |
| R12-08 | Hotkey Super Boost membuka dialog modal, berisiko merebut fokus dari game fullscreen | Stabilitas game | Medium |
| R12-09 | `restore_mpo` menghapus OverlayTestMode tanpa backup | AMD / Windows | Medium |
| R12-10 | Explorer Sniper: dibangkitkan ulang Windows, lalu Sokara menjalankan explorer ber-admin | Windows | Medium |
| R12-11 | Service suspender / telemetry / MMAgent: restore tidak persis | Windows | Medium |
| R12-12 | Mitigasi Spectre/Meltdown dimatikan | Windows (keamanan) | Medium |
| R12-13 | Prioritas proses Sokara ABOVE_NORMAL sepanjang sesi game | FPS statis | Medium |
| R12-14 | MSI injector menyimpan backup di dalam key driver | AMD | Low |
| R12-15 | Mutex single-instance memakai `GetLastError` yang tidak andal | Stabilitas | Low |
| R12-16 | Teks dashboard yang tidak sesuai kenyataan | UX | Low |

---

## 1. Temuan

### R12-01 [High] VRR windowed dimatikan global, saling timpa dengan console tuning

Bukti:
- `core/game_mode_shield.apply_game_mode_and_capture_shield` menulis `HKCU\Software\Microsoft\DirectX\UserGpuPreferences\DirectXUserGlobalSettings = "AutoHDREnable=0;VRROptimizeEnable=0;DirectFlipEnable=1;"`. String itu menimpa seluruh nilai user tanpa backup. Teks log-nya sendiri: "VRR=0 global".
- `core/frtc_engine._write_vrr_global_disable` menulis string yang sama ke HKCU, plus `HKLM\SOFTWARE\Microsoft\DirectXUserGlobalSettings\VRROptimizeEnable=0`, juga tanpa backup.
- Pemanggil:
  - Tombol `_on_apply_game_mode_shield` (manual).
  - `AutoBoostDaemon._check_processes` saat game terdeteksi dan berkala (`_last_shield_check`). Saya tidak menemukan tempat daemon ini diinstansiasi di `main_window`/`ui/__init__`, jadi saat ini kemungkinan dorman. Tapi jalurnya ada, dan ikut aktif bila daemon dinyalakan lagi.
- `hardware_present_engine.apply_console_presentation_tuning` (jalur hot pacing) justru menulis `VRROptimizeEnable=1` lewat merge, dan menyimpan backup pada apply pertama.
- `restore_game_mode_shield` tidak memulihkan `DirectXUserGlobalSettings` sama sekali. Untuk GameDVR, ia menulis nilai default, bukan nilai asli.

Akibat:
- Setting "Variable refresh rate" (optimizations for windowed games) dan Auto HDR milik user bisa mati permanen.
- Urutan apply menentukan hasil akhir. Bila shield jalan sebelum console tuning, backup console tuning menyimpan "VRR=0", dan restore-nya mengembalikan VRR=0.
- Untuk game borderless/windowed, VRR adalah inti FPS statis tanpa judder. Fitur ini bekerja melawan tujuan app.

Perbaikan:
1. Hapus `VRROptimizeEnable=0` dan `AutoHDREnable=0` dari kedua fungsi. Jangan pernah menulis string penuh; pakai `merge_key_value_string` dan hanya key yang memang perlu.
2. Satu pemilik untuk `DirectXUserGlobalSettings` (hardware_present_engine), satu backup, restore persis. Shield dan FRTC engine tidak boleh menulis value ini.
3. `_write_vrr_global_disable`: nonaktifkan (wrapper no-op di `core/__init__.py`, karena modulnya .pyc), plus log `WARN` bila ada pemanggil.
4. `restore_game_mode_shield`: pulihkan GameDVR dari backup yang diambil saat apply.

Tes:
- Nilai awal `"SwapEffectUpgradeEnable=1;VRROptimizeEnable=1;AutoHDREnable=1;"`; jalankan shield lalu console tuning lalu restore keduanya. Hasilnya harus persis nilai awal.
- Negatif: tes gagal bila shield masih menulis `VRROptimizeEnable=0`.

### R12-02 [High] Pembersihan RAM bisa berjalan saat game, termasuk yang paling destruktif

| Pemicu | Fungsi | Isi | Guard game |
|---|---|---|---|
| Tombol RAMMap Ultimate | `execute_rammap_full_flush` | `MEMORY_EMPTY_WORKING_SETS` (seluruh proses sistem, termasuk game, DWM, audiodg), flush modified list, purge standby + low-priority standby | Tidak ada |
| Quick Purge (dashboard, tray, hotkey Ctrl+Shift+F10) | `apply_manual_ram_clean` -> `execute_deep_ram_compaction` | Purge standby + `EmptyWorkingSet` semua proses latar | Tidak ada; dijalankan sinkron di GUI thread |
| Super Boost (tombol, hotkey Ctrl+Shift+F12) | `BoostWorker._do_boost` -> `clear_standby_memory_native` | Sama seperti di atas | Tidak ada |
| AutoISLCWorker (start otomatis di `_start_threads`) | `purge_all_system_memory_lists` | Purge standby saat available < threshold, cooldown 60 detik | Tidak memeriksa sentinel; flag `gaming_mode` tidak pernah diset dari UI |
| `anti_stutter.check_and_auto_purge_standby` | purge standby | | Ada guard game + I/O |

Akibat:
- Purge standby saat game berjalan membuang cache file aset game, sehingga terjadi hard fault (baca ulang dari disk). `EmptyWorkingSet` membuat proses lain (Discord, browser, launcher) page-fault kembali sambil bersaing CPU/disk.
- `MEMORY_EMPTY_WORKING_SETS` adalah operasi tingkat sistem. Whitelist audio/browser di Sokara tidak berlaku untuknya, sehingga game, DWM, dan audiodg ikut dikosongkan. Ini kandidat kuat hitch besar dan audio putus.
- Quick Purge di GUI thread membekukan UI selama iterasi semua proses.
- Ada tiga mesin purge dengan aturan berbeda.

Perbaikan:
1. Satu `core/memory_policy.py::may_purge(reason) -> (bool, why)` yang dipakai semua jalur: tolak bila sentinel melihat game aktif (kecuali `available < 512 MB`, sama dengan anti_stutter) atau disk I/O tinggi.
2. Hapus `MEMORY_EMPTY_WORKING_SETS` sistem-wide dari UI, atau minimal blok saat game dengan dialog yang jelas.
3. AutoISLC memakai `may_purge` dan status sentinel, bukan flag lokal.
4. Semua purge dijalankan di worker thread; UI hanya menerima hasil lewat signal.
5. Hotkey purge saat game aktif: tolak, beri notifikasi singkat.

Tes:
- Sentinel aktif (mock): tombol, hotkey, Super Boost, dan AutoISLC tidak memanggil `NtSetSystemInformation` (negatif wajib).
- `available < 512 MB`: diizinkan sekali per cooldown.

### R12-03 [High] Overlay topmost/layered di atas game menggugurkan DirectFlip/MPO

`MiniHudOverlay` (`ui/mini_overlay`), `FramePacerMiniWidget`, dan `InGameDebugPill` memakai flag berikut:
- `Tool | FramelessWindowHint | WindowStaysOnTopHint`
- `WA_TranslucentBackground`
- `SetWindowLongW` / `WS_EX_LAYERED | WS_EX_TRANSPARENT`

Jendela topmost transparan yang tumpang tindih dengan game borderless/windowed umumnya memaksa DWM mengomposisi frame game (Composed Flip), bukan Hardware Independent Flip. Akibatnya bisa ada tambahan latensi satu frame dan frame pacing yang lebih kasar, kebalikan dari usaha DirectFlip/MPO di `hardware_present_engine`. Timer pembaruan overlay (1.2 detik) juga memicu repaint komposisi.

Perbaikan:
1. Default: overlay disembunyikan otomatis saat game aktif dalam mode fullscreen/borderless di monitor yang sama. Tampilkan hanya bila user menyalakannya, dengan teks "overlay dapat mengurangi DirectFlip".
2. Alternatif telemetri in-game: OSD RTSS (bila engine rtss dan game tidak AC), yang dirender di dalam swapchain game.
3. Ukur dulu (V-1) sebelum memutuskan.

Tes: sentinel aktif + game fullscreen (mock) -> ketiga overlay `isVisible() == False` kecuali `overlay_in_game_enabled=True`.

### R12-04 [High] bcdedit dijalankan setiap kali app start

`core/__init__.py` bagian "12. BCD Timer Tweak Neutralization" memanggil `advanced_kernel.restore_hpet_default()` saat modul `core` diimpor. Fungsi itu menjalankan:
- `bcdedit /deletevalue useplatformclock`
- `bcdedit /deletevalue disabledynamictick`
- `bcdedit /deletevalue tscsyncpolicy`

Jalur rollback (`core/__init__.py` ~1867 dan `optimizer.rollback_all_optimizations`) juga memanggilnya.

Masalah:
- Melanggar aturan "tanpa bcdedit".
- Menghapus nilai BCD yang mungkin diset user sendiri (bukan Sokara).
- Mengubah BCD pada mesin ber-BitLocker berisiko memicu prompt recovery pada boot berikutnya. Tergantung profil validasi; [BELUM DIVERIFIKASI], tapi alasan cukup untuk tidak menyentuh BCD.
- Tiga proses tambahan setiap start (latensi startup, terlihat mencurigakan bagi antivirus).

Perbaikan: hapus panggilan saat impor. Bila migrasi dari versi lama memang perlu: jalankan sekali, hanya bila ada marker `settings_store["hpet_optimized_by_sokara"] == True` dari versi lama, dengan dialog konfirmasi user, lalu set marker `bcd_migration_done`. Arsipkan `restore_hpet_default` sama seperti fungsi set-nya.

Tes: impor `core` (mock `safe_exec.run_silent`) tidak menjalankan perintah berisi `bcdedit` (negatif wajib); tes statis memastikan string `bcdedit` tidak ada di jalur yang dapat dipanggil.

### R12-05 [High] Recovery startup balapan dengan sesi baru

`main.py` menjalankan `session_journal.reconcile_startup_recovery()` di thread `StartupRecoveryWorker` bersamaan dengan pembuatan `MainWindow`, sentinel, worker telemetri, dan seterusnya. Akibat:
- Bila game sudah berjalan saat Sokara start, sentinel bisa menerapkan pacing/GPU lock/powercfg dan mencatat entri WAL, sementara recovery sedang memulihkan state lama.
- Di akhir, `reconcile_startup_recovery` memanggil `clear_journal()`, yang menghapus entri WAL milik sesi baru. Crash berikutnya tidak bisa dipulihkan.
- `repair_rtss_vk_layers()` (masih `DeleteValue` tanpa backup, catatan R8) ikut jalan otomatis di thread yang sama.

Perbaikan:
1. Recovery selesai lebih dulu, baru appliers boleh jalan: gunakan `threading.Event recovery_done`; sentinel, daemon, scheduler, dan pacer menunggu event itu (dengan timeout + log) sebelum menulis apa pun.
2. Journal per sesi (`session_id` + `boot_id`). `clear_journal` hanya menghapus entri sesi lama yang sudah terverifikasi pulih.
3. `repair_rtss_vk_layers` mengikuti aturan R10-02b (backup, hanya value yang path-nya `\Temp\_MEI` dan file tidak ada).

Tes: entri WAL yang ditulis setelah recovery dimulai tetap ada setelah recovery selesai (negatif wajib); sentinel tidak menulis sebelum `recovery_done`.

### R12-06 [High] Perubahan yang dibaca saat boot tidak tertolong recovery, dan shutdown Windows tidak ditangani

Daftar perubahan yang efeknya muncul saat boot atau saat driver dimulai:
- Key PowerPlay `PP_*` di class key GPU (R11-05)
- Kebijakan interrupt GPU (R11-04)
- MSI/DevicePriority (`msi_injector`)
- `FeatureSettingsOverride` (R12-12)
- BCD (R12-04)

Recovery Sokara baru berjalan setelah user login dan app start, sedangkan driver sudah membaca nilai itu saat boot. Bila PC mati mendadak, BSOD, atau user mematikan Windows saat game, boot berikutnya berjalan dengan nilai Sokara.

Selain itu `main.py` hanya mendaftarkan `atexit(pacer_backend.shutdown)`. `atexit` tidak dijamin jalan saat logoff/shutdown Windows, dan tidak ada penanganan `QGuiApplication.commitDataRequest`/`aboutToQuit`/`WM_QUERYENDSESSION` untuk restore sebelum sistem mati.

Perbaikan:
1. Prinsip: jangan pernah menulis key boot-time per sesi game. Jadikan tweak manual permanen dengan teks "berlaku setelah restart" dan restore persis yang juga manual.
2. Sambungkan `app.aboutToQuit` dan `app.commitDataRequest` ke teardown terpusat (restore registry, power, RTSS, affinity). Pastikan teardown cepat (kurang dari 2-3 detik) agar tidak diblok Windows.
3. Tambahkan field `boot_time` di journal. Bila entri berasal dari boot sebelumnya dan menyentuh key boot-time, Doctor memberi peringatan "nilai ini sudah dibaca driver pada boot sekarang; restart lagi setelah pemulihan".

Tes: sinyal `aboutToQuit` memicu teardown (mock); teardown tidak menunggu lebih dari batas waktu.

### R12-07 [Medium] Timer 0.5 ms: klaim "global" tidak benar di Windows modern

`native_api.set_microsecond_timer_resolution` (pesan: "Global Timer Resolution di-lock") dan `timer_irq_lock.lock_persistent_high_precision_timer` (pesan: "aktif global (IGNORE_TIMER_RESOLUTION unthrottled)") memanggil `NtSetTimerResolution(5000)` + `timeBeginPeriod(1)`.

Fakta:
- Sejak Windows 10 versi 2004, permintaan resolusi timer berlaku per proses. Permintaan Sokara mempercepat timer milik Sokara sendiri, bukan milik game. Game atau RTSS di dalam game memakai permintaannya sendiri.
- Pada Windows 11, permintaan dari proses yang jendelanya tidak terlihat (Sokara di tray) dapat diabaikan, kecuali proses menonaktifkan perilaku itu lewat `SetProcessInformation(ProcessPowerThrottling)` dengan flag `PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION`. `native_api.disable_process_power_throttling` hanya menyetel `EXECUTION_SPEED`, jadi pesan "IGNORE_TIMER_RESOLUTION unthrottled" keliru.
- Windows 11 menyediakan `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel\GlobalTimerResolutionRequests` (DWORD 1) untuk mengembalikan perilaku global. Verifikasi di mesin; berlaku setelah reboot.
- `timeBeginPeriod(1)` dipanggil di beberapa jalur (timer_irq_lock, native_api, hot pacing), tapi `timeEndPeriod` hanya sekali. Hitungan referensinya tidak seimbang.

Perbaikan:
1. Teks UI/log: "Timer 0.5 ms aktif untuk proses Sokara". Hapus klaim "global" dan "terkunci untuk game".
2. Bila fitur ingin berefek ke game: tweak manual opt-in `GlobalTimerResolutionRequests=1` (Windows 11 saja, backup + restore persis, teks "butuh restart").
3. Bila tetap meminta resolusi untuk Sokara: setel flag `IGNORE_TIMER_RESOLUTION` pada proses sendiri (ControlMask dan StateMask sesuai dokumentasi; verifikasi nilainya).
4. Satu modul timer dengan refcount yang benar.

Tes: refcount `timeBeginPeriod`/`timeEndPeriod` seimbang setelah N kali apply + release (mock winmm).

### R12-08 [Medium] Hotkey Super Boost membuka dialog modal saat game fullscreen

`_on_run_super_boost` (dipicu juga oleh hotkey global Ctrl+Shift+F12) membuat `BoostProgressDialog` lalu `exec()` (modal). Proses yang menerima `WM_HOTKEY` umumnya mendapat izin foreground, sehingga dialog dapat merebut fokus dari game fullscreen. Game exclusive fullscreen bisa ter-minimize atau mode switch, yang di AMD juga berarti perubahan mode tampilan dan potensi hiccup driver. Hotkey ini juga memicu purge RAM (R12-02).

Perbaikan: saat sentinel melihat game aktif, aksi hotkey berjalan tanpa UI modal (notifikasi tray singkat saja) atau ditolak. Jangan pernah `exec()` dialog dari jalur hotkey. Pertimbangkan hotkey default OFF (kombinasi Ctrl+Shift+F9..F12 dan Ctrl+Shift+O terdaftar global dan "dimakan" dari game).

Tes: hotkey saat game aktif (mock) tidak membuat `QDialog`.

### R12-09 [Medium] `restore_mpo` menghapus OverlayTestMode tanpa melihat backup

`advanced_kernel.restore_mpo` melakukan `DeleteValue("OverlayTestMode")` di `HKLM\SOFTWARE\Microsoft\Windows\Dwm` dan `HKCU\Software\Microsoft\Windows\Dwm` tanpa syarat. Dipanggil dari tombol `_on_restore_mpo`, `optimizer.rollback_all_optimizations`, dan jalur restore di `core/__init__.py` (~1866). Banyak pemilik Radeon (termasuk seri RX 6000) sengaja menyetel `OverlayTestMode=5` untuk mengatasi flicker/stutter akibat MPO. Sokara menghapusnya, dan masalah user bisa kembali.

Ada juga mekanisme backup lain untuk value yang sama: `backup_dwm_hklm_OverlayTestMode` / `backup_dwm_hkcu_OverlayTestMode` di `hardware_present_engine`. Jadi ada dua penulis.

Perbaikan: `restore_mpo` -> `safe_registry_restore` dengan backup yang sama, no-op bila tidak ada backup. Satu pemilik value.

Tes: nilai awal `OverlayTestMode=5`, rollback -> tetap 5 (negatif wajib).

### R12-10 [Medium] Explorer Sniper

- `engage_sniper` melakukan `kill()` pada `explorer.exe` saat game terdeteksi (setting `game_desktop_enabled`). Windows (Winlogon `AutoRestartShell=1` default; verifikasi di mesin) menjalankan ulang shell yang mati. Hasilnya taskbar berkedip/muncul kembali, bukan "dimatikan".
- `stand_down` menjalankan `explorer.exe` dengan `subprocess.Popen(..., shell=True)` dari Sokara yang berjalan sebagai Administrator. Explorer hasil ini mewarisi token admin, sehingga semua aplikasi yang dibuka dari desktop/Start setelahnya ikut berjalan sebagai admin. Ini lubang keamanan, dan memicu masalah drag-and-drop/aplikasi Store.
- Membunuh explorer juga mematikan ikon tray (termasuk milik Sokara sampai TaskbarCreated) dan notifikasi.

Perbaikan: hapus fitur dari UI (pindahkan modulnya ke `archive/`). Bila tetap ada: jangan pernah menjalankan explorer dari proses elevated; biarkan Winlogon yang memulai ulang shell.

Tes: `stand_down` tidak memanggil `Popen` (negatif wajib).

### R12-11 [Medium] Restore layanan, telemetri, dan MMAgent tidak persis

- `windows_service_suspender`: `net stop` lalu `net start` untuk `wuauserv`, `SysMain`, `WSearch`, `Spooler` tanpa mencatat status awal. Layanan yang awalnya berhenti (start type Manual) ikut dijalankan saat restore.
- `telemetry_stripper.restore_gaming_telemetry_defaults`: `DeleteValue` pada `AllowTelemetry`, `DoNotShowFeedbackNotifications`, `CEIPEnable` tanpa memeriksa apakah value itu sudah ada sebelumnya (mis. kebijakan kantor/sekolah), lalu `sc start` DiagTrack/WerSvc/dmwappushservice. Menghentikan `WerSvc` juga menghilangkan crash report yang berguna untuk men-debug crash Sokara dan game.
- `memory_compression`: `Disable-MMAgent -MemoryCompression`, dan restore selalu `Enable-MMAgent`. Bila user memang mematikannya, restore menyalakannya. Pada RAM 16 GB, mematikan kompresi bisa menambah paging ke disk; manfaatnya [BELUM DIUKUR].

Perbaikan: catat status awal (`psutil.win_service_get(name).as_dict()` untuk status dan start type; `Get-MMAgent` untuk kompresi; nilai registry lewat snapshot) lalu restore persis. Keluarkan `WerSvc` dari daftar. Jadikan ketiga fitur opt-in.

Tes: layanan awal "stopped" tetap stopped setelah restore; value policy yang sudah ada sebelumnya tidak dihapus.

### R12-12 [Medium] Mitigasi Spectre/Meltdown dimatikan

`inspectre_stripper.strip_cpu_mitigations` menulis `FeatureSettingsOverride=3` dan `FeatureSettingsOverrideMask=3` (dipanggil `_on_apply_inspectre`). Ini menurunkan keamanan sistem (berlaku setelah reboot). Zen 2 tidak rentan Meltdown, dan klaim "hingga 15% performa" tidak berlaku umum untuk Zen 2 [BELUM DIUKUR]. Restore menulis nilai, bukan mengembalikan kondisi awal (umumnya value tidak ada, jadi seharusnya dihapus).

Perbaikan: keluarkan fitur dari aplikasi (arsip), atau minimal opt-in tersembunyi dengan peringatan keamanan eksplisit, backup + restore persis, dan teks "butuh restart". Jangan pernah termasuk dalam Super Boost/preset.

### R12-13 [Medium] Proses Sokara berjalan ABOVE_NORMAL sepanjang waktu

`main.py` menyetel proses Sokara ke `ABOVE_NORMAL_PRIORITY_CLASS`. Ditambah thread pacer TIME_CRITICAL/MMCSS (R10-07) dan beberapa pemindai proses (R11-09), Sokara bersaing dengan game untuk CPU pada saat yang paling sensitif.

Perbaikan: proses Sokara NORMAL; saat game aktif turunkan ke BELOW_NORMAL (kecuali thread yang benar-benar butuh, yang hanya boleh mengamati). Kembalikan saat game keluar.

### R12-14 [Low] MSI injector menyimpan backup di dalam key driver

`msi_injector.apply_msi_x_overdrive` menyimpan backup sebagai value tambahan `RadeonBoostBackup_MSI` dan `RadeonBoostBackup_DevicePriority` di key perangkat (`Enum\PCI\...\Interrupt Management\...`). Value asing ini tertinggal di key driver bila app dihapus, dan berbeda dari mekanisme backup lain (settings_store). Perubahan MSI/DevicePriority berlaku setelah reboot (lihat R12-06).

Perbaikan: pindahkan backup ke settings_store + journal; jadikan tweak manual permanen dengan teks "butuh restart".

### R12-15 [Low] Mutex single-instance

`main.py` memanggil `ctypes.windll.kernel32.GetLastError()` setelah `CreateMutexW`. Lewat `windll`, last error bisa tertimpa. Pakai `kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)` lalu `ctypes.get_last_error()`. Akibat bila salah: dua instance berjalan bersamaan (dua sentinel, dua pacer, dua penulis registry), atau instance tunggal menolak start.

### R12-16 [Low] Teks dashboard yang tidak sesuai kenyataan

- `_on_game_detected` selalu menulis "CCX0 LOCKED • 0.500ms TIMER" di HUD dan notifikasi tray, apa pun affinity yang sebenarnya diterapkan (bisa 0-13 atau tidak sama sekali untuk game AC).
- `_on_game_exited` mencatat "IdleSaver: Power Plan dikembalikan ke Balanced", padahal `restore_power_plan_balanced` sekarang no-op.
- `thermal_shield` menyebut "throttling" pada CPU 85°C dan GPU 86°C. Ambang suhu Zen 2 dan hotspot RDNA2 lebih tinggi; label itu menimbulkan alarm palsu.

Perbaikan: teks dibentuk dari state nyata (hasil arbiter, hasil timer, hasil pacer). Hapus pesan untuk aksi yang tidak dilakukan.

---

## 2. Urutan kerja

1. R12-04 (bcdedit saat start) dan R12-05 (balapan recovery): dua-duanya berjalan di setiap start.
2. R12-02 (purge saat game) dan R12-01 (VRR dimatikan).
3. R12-06 (key boot-time, shutdown Windows), digabung dengan R11-04/R11-05.
4. R12-03 (overlay), R12-08 (hotkey/dialog), R12-13 (prioritas Sokara).
5. R12-09, R12-10, R12-11, R12-12, R12-07.
6. R12-14, R12-15, R12-16.

## 3. Verifikasi manual di mesin

| ID | Apa | Cara / bukti |
|---|---|---|
| V-1 | Overlay vs DirectFlip | PresentMon kolom `PresentMode`, game borderless, overlay ON vs OFF (60 detik masing-masing) |
| V-2 | Nilai `DirectXUserGlobalSettings` sebelum/sesudah tombol Game Mode Shield dan sesudah sesi pacing | Export registry |
| V-3 | Purge saat game | PresentMon + PerfMon `Page Faults/sec` saat menekan Ctrl+Shift+F10 di tengah game |
| V-4 | bcdedit saat start | Process Monitor filter `bcdedit.exe` saat membuka Sokara |
| V-5 | Super Boost hotkey saat game fullscreen exclusive | Apakah game kehilangan fokus/minimize |
| V-6 | Explorer setelah Sokara restore | Process Explorer: kolom "Elevated"/Integrity pada `explorer.exe` |
| V-7 | `AutoRestartShell` | Nilai di `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon` |
| V-8 | Efek timer untuk game | Tool timer resolution (per proses) saat game berjalan, Sokara di tray |
| V-9 | OverlayTestMode user | Nilai sebelum dan sesudah rollback |

## 4. Definition of Done

- `python tests\run_all_tests.py` hijau dengan tes baru R12-01..R12-13 (positif + negatif).
- Tes statis: tidak ada `bcdedit` di jalur yang dapat dipanggil; tidak ada `SetValueEx`/`DeleteValue`/`net start/stop`/`sc start/stop` tanpa snapshot di modul yang disebut di atas (untuk modul .pyc, lewat wrapper di `core/__init__.py`).
- Satu modul kebijakan memori, satu pemilik `DirectXUserGlobalSettings`, satu pemilik `OverlayTestMode`.
- Teks UI/log tidak menyebut "global", "locked", atau "throttling" kecuali sesuai state nyata.
- Tabel V-1..V-9 terisi data mentah, atau ditandai "belum diverifikasi" beserta alasan.
