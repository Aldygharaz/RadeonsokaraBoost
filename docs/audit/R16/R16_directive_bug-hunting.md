# PANDUAN AUDIT & BUG HUNTING UNTUK CLAUDE (SOKARA BOOST RADEON)

> **Dokumen Arahan Teknis untuk Claude AI**  
> Target: Audit komprehensif, pencarian bug tersembunyi, lag / micro-stutter, race conditions, dan potensi konflik berbahaya terhadap **AMD Adrenalin Driver (`amdkmdag.sys`)** serta **Windows OS Kernel**.

---

## 0. Panduan & Batasan Mutlak Eksekusi
1. **Zero Unicode Emojis**: Dilarang keras menggunakan emoji/emoticon dalam kode, logging, UI, maupun laporan tertulis. Gunakan status tag formal: `[CRITICAL]`, `[HIGH]`, `[MEDIUM]`, `[LOW]`, `[PASS]`, `[FAIL]`.
2. **Proteksi Berkas Sistem (Zero Deletion)**: Dilarang keras menggunakan perintah penghapusan berkas (`rm`, `Remove-Item`, `del`, `unlink`, `os.remove`). Berkas cadangan atau data lama wajib dirotasi via `os.replace` / `.bak`.
3. **Integritas Test Suite**: Saat ini master test suite memiliki **528 unit & integration tests (100% PASS)**. Setiap temuan dan perbaikan tidak boleh merusak test yang sudah hijau (`python tests/run_all_tests.py`).
4. **Gaya Komunikasi**: Langsung to the point, padat, lugas, berbasis bukti kode (baris & fungsi), tanpa basa-basi.

---

## 1. PRIORITAS 1: DASHBOARD & TELEMETRY STREAMING
**Target File**:
- `ui/main_window.py`
- `ui/analytics_widget.py`
- `ui/gauges.py`
- `ui/frametime_graph.py`
- `ui/process_scanner.py`
- `core/present_telemetry_etw.py`
- `core/wddm_kernel_sync.py`

### Fokus Investigasi Bug & Lag:
1. **Stutter & Blocking pada Qt GUI Thread**:
   - Periksa apakah ada pemanggilan WMI, `psutil.cpu_percent(interval=...)` dengan blocking interval, atau pembacaan registry HKLM/HKCU langsung di main GUI thread saat dashboard me-refresh widget tiap detik/sub-detik.
   - Periksa apakah widget grafik frametime (`FrametimeGraphWidget`) melakukan alokasi memori berulang atau canvas redraw berlebihan yang memicu DWM frame drops pada game.
2. **Konflik Telemetry dengan AMD Adrenalin**:
   - AMD Adrenalin Software secara aktif memonitor sensor GPU (clocks, vram, power, temp) via ADLX / AMD Display Library.
   - Periksa apakah polling telemetri kita bentrok dengan daemon Adrenalin (`AMDRSServ.exe`, `RadeonSoftware.exe`), yang dapat memicu lockup sensor atau pembacaan 0 MHz.
3. **Process Scanner & Anti-Cheat Interference**:
   - Periksa loop pemindaian game aktif di `process_scanner.py` dan `realtime_game_sentinel.py`.
   - Pastikan pemindaian proses menggunakan `psutil.process_iter` dengan isolasi `NoSuchProcess`, `AccessDenied`, dan `ZombieProcess`.
   - Pastikan tidak ada injeksi handle atau query agresif ke proses game yang dilindungi oleh kernel anti-cheat (EasyAntiCheat, BattlEye, Riot Vanguard, ACE), yang dapat memicu pemblokiran akun atau game crash.
4. **Memory Leaks & Circular Buffer Saturation**:
   - Periksa apakah deque atau list penyimpanan frametime history dibatasi secara tegas (`maxlen`) atau berpotensi membesar tak terbatas saat aplikasi dibiarkan berjalan berjam-jam saat sesi gaming panjang.

---

## 2. PRIORITAS 2: FRAME PACER & FPS ENGINE
**Target File**:
- `core/frame_pacer.py`
- `core/precision_pacer_engine.py`
- `core/frtc_engine.py`
- `core/rtss_pacer_engine.py`
- `ui/frame_pacer_widget.py`
- `ui/frame_pacer_mini_widget.py`

### Fokus Investigasi Bug & Lag:
1. **Micro-Jitter & QPC Spinwait Drift**:
   - Periksa algoritma hybrid sleep-spinwait di `precision_pacer_engine.py`.
   - Apakah konversi QPC (`QueryPerformanceCounter`) ke interval milidetik/mikrodetik rentan terhadap clock frequency drift pada CPU AMD Ryzen (arsitektur multi-CCX)?
   - Apakah sleep timeout membebani CPU thread berlebihan (busy spin 100% pada satu core)?
2. **Desinkronisasi FRTC Registry Driver AMD**:
   - Registry path driver AMD: `HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000`.
   - Nilai FRTC (`FRTCOption`, `FRTCSustainOption`).
   - Periksa apakah engine menulis nilai FRTC saat game sedang berjalan atau saat driver sedang me-render frame Direct3D/Vulkan. Hal ini dapat memicu crash driver (`amdkmdag.sys` TDR).
   - Periksa apakah pemulihan FRTC mengembalikan nilai default pengguna (uncapped = 0) secara akurat saat pacer dimatikan.
3. **Konflik dengan AMD Anti-Lag / Radeon Boost / FreeSync**:
   - Periksa apakah sinkronisasi VBlank atau present pacing kita membingungkan driver AMD FreeSync (VRR) atau menyebabkan layar tearing / black screen / flickering pada monitor high refresh rate (144Hz, 165Hz, 240Hz, 360Hz).
4. **RTSS Injection & Hooking Clashes**:
   - Di `core/rtss_pacer_engine.py`, periksa interaksi shared memory (`RTSSSharedMemoryV2`).
   - Periksa apakah template key injection atau vulkan implicit layer injection berisiko memicu crash pada game DirectX 12 / Vulkan.

---

## 3. PRIORITAS 3: TWEAKS & ROLLBACK SUBSYSTEM
**Target File**:
- `core/optimizer.py`
- `core/registry_backup.py`
- `core/fast_zero_paging.py`
- `core/game_mode_shield.py`
- `core/dpc_optimizer.py`
- `core/esports_tuning.py`
- `core/gpu_clock_lock.py`
- `core/advanced_kernel.py`
- `core/qos_network_engine.py`

### Fokus Investigasi Bug & Risiko:
1. **Asimetri Rollback & Orphan Registry Keys**:
   - Cek setiap fungsi `apply_*` dan sandingkan dengan fungsi `restore_*` pasangannya.
   - Apakah ada kunci registry yang ditulis pada saat apply, namun terlewat atau tidak dipulihkan pada saat master rollback dijalankan?
   - Apakah ada pemanggilan `DeleteValue` yang tidak mengecek apakah kunci tersebut awalnya memang tidak ada, atau justru bernilai asli yang seharusnya dikembalikan?
2. **Nilai Registry yang Berbahaya untuk Windows OS**:
   - Periksa modifikasi pada `Win32PrioritySeparation`, `SystemResponsiveness`, `NetworkThrottlingIndex`, `Mmcss`, dan `DisablePagingExecutive`.
   - Pastikan tidak ada tweak yang melumpuhkan Windows Defender, Windows Update, atau merusak Memory Integrity (HVCI) dan Core Isolation jika pengguna mengaktifkannya.
3. **TDR & Clocks Lockout pada GPU AMD RDNA 2/3**:
   - Periksa `gpu_clock_lock.py` dan `gpu_clock_governor`.
   - Pastikan setting clock floor tidak memaksa GPU berada pada DPM state tertinggi terus menerus hingga menyebabkan overheating, fan speed lock, atau crash saat idle.
   - Pastikan flag legacy (Polaris/Vega) tidak ditulis ke driver class kartu grafis modern (RX 6000 / RX 7000 series).

---

## 4. PRIORITAS 4: SMART DIAGNOSIS WIZARD & SOKARA DOCTOR
**Target File**:
- `ui/diagnosis_wizard.py`
- `core/sokara_doctor.py`

### Fokus Investigasi Bug & Risiko:
1. **Console Flicker / `conhost.exe` Spawning**:
   - Periksa apakah perbaikan diagnosa atau query triage memanggil `subprocess.Popen` / `subprocess.run` / `powershell` tanpa flag `CREATE_NO_WINDOW = 0x08000000`.
   - Munculnya jendela hitam CMD/PowerShell berkedip saat bermain game dapat memicu game kehilangan focus (loss of exclusive fullscreen).
2. **Benturan dengan Profil WattMan Custom Pengguna**:
   - Periksa apakah triage mendeteksi clock deviation sebagai "suboptimal" padahal pengguna sengaja melakukan undervolting/overclocking kustom di software Adrenalin.
3. **Hak Akses Administrator & Silent Failures**:
   - Periksa bagaimana wizard menangani operasi registry HKLM ketika aplikasi dijalankan tanpa hak elevate administrator.
   - Pastikan UI memberi tahu pengguna dengan badge status yang jelas dan tidak memunculkan dialog error yang membingungkan.
4. **Keamanan Thread & Race Condition**:
   - Periksa `DiagnosisFixWorker` dan `DiagnosisSingleFixWorker`.
   - Pastikan saat operasi perbaikan asinkron sedang berjalan, user tidak bisa memicu proses scan ulang, rollback, atau fix ganda yang menyebabkan race condition pada registry I/O.

---

## 5. FORMAT LAPORAN YANG DIHARAPKAN DARI CLAUDE
Untuk setiap bug atau anomali yang ditemukan, berikan laporan dengan struktur berikut:

```markdown
### [KODE-PRIORITAS-NOMOR] Judul Masalah / Bug
- **Area**: Dashboard / Frame Pacer / Tweaks & Rollback / Smart Diagnosis
- **Lokasi Kode**: File path dan nomor baris / nama fungsi
- **Tingkat Risiko**: [CRITICAL] / [HIGH] / [MEDIUM] / [LOW]
- **Dampak Potensial**: (Misal: Stuttering 60Hz, Driver TDR amdkmdag.sys, Black screen, Rollback gagal, dll)
- **Akar Masalah (Root Cause)**: Penjelasan teknis mengapa kode tersebut bermasalah
- **Rekomendasi Solusi Teknis**: Kode perbaikan yang tepat dan aman
```
