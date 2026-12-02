# AUDIT TEKNIS ROUND 9: FRAME PACER JITTER, MICRO-STUTTER & ECOSYSTEM AUDIT (RTSS, AMD ADRENALINE, WINDOWS DWM & ZEN 2)

Laporan ini disusun khusus untuk audit mendalam oleh Claude / Tech Lead guna membedah penyebab sisa ~20% micro-stuttering dan jitter pada arsitektur Frame Pacer Sokara Boost Radeon, serta interaksinya dengan AMD Adrenaline Software, Windows DWM, dan hardware AMD Ryzen 7 3700X + Radeon RX 6700 XT.

---

## 1. Executive Summary & Status Arsitektur

Saat ini implementasi Frame Pacer telah mencapai stabilitas fungsional dasar (~80%):
- Dual-Backend (RTSS Hook vs AMD Driver FRTC) telah terisolasi secara mutual exclusive.
- Anti-Cheat policy mengalihkan game terlindungi ke driver-level FRTC.
- Session journal, WAL, dan single-backup invariant mencegah korupsi konfigurasi.

Namun, pengujian pada skenario beban gaming nyata masih menunjukkan gejala **micro-stuttering**, **frame delivery jitter ($\pm 0.5\text{ms} - 2.0\text{ms}$)**, dan **1-frame hitching**. 

Audit forensik mendalam menemukan **8 akar penyebab teknis (Root Causes)** yang terbagi ke dalam 4 domain:
1. **Domain Timing & VRR/FreeSync** (Clash batas 120Hz & DirectFlip).
2. **Domain RTSS Engine Config** (Hilangnya atribut low-latency di runtime profile).
3. **Domain Thread & Process Contention** (Dual-loop collision di Python & Zen 2 CCX split).
4. **Domain Driver AMD & Windows DWM** (Konflik Adrenaline Chill/Anti-Lag, MPO, dan C-State boost clamp).

---

## 2. Analisis 8 Akar Penyebab (Root Causes)

```mermaid
flowchart TD
    subgraph S1["1. VRR / FreeSync Boundary Collision"]
        Hz120["Monitor 120 Hz"] --> Pacer120["Pacer Target 120.0 FPS (8.33ms)"]
        Pacer120 --> Jitter["Natural Variance (8.1ms - 8.5ms)"]
        Jitter --> Exceed["Frame < 8.33ms (> 120 FPS)"]
        Exceed --> VSyncSnap["Burst diatas VRR Ceiling -> VSync Stutter / Judder"]
    end

    subgraph S2["2. RTSS Profile Deficiencies"]
        Profile["Runtime Profiles/Global"] --> MissingKeys["Missing: HighResolutionTimer=1, SyncFlush=1, Yield=2"]
        MissingKeys --> SleepOvershoot["OS Timer Overshoot (0.5ms - 1.0ms Jitter)"]
    end

    subgraph S3["3. DirectX AllowTearing Trap"]
        DXPref["hardware_present_engine.py"] --> ForceZero["AllowTearing=0 Hardcoded"]
        ForceZero --> VRRBlocked["DWM Menonaktifkan VRR Windowed -> Forced 120Hz VSync Snapping"]
    end

    subgraph S4["4. Background Thread Inversion"]
        OrigPacer["core/__init__.py:560"] --> SpinLoop["PrecisionPacerEngine Worker Loop"]
        SpinLoop --> TimeCritical["THREAD_PRIORITY_TIME_CRITICAL di Python saat RTSS Aktif"]
    end
```

---

### Root Cause 1: VRR / FreeSync 120 Hz Ceiling Collision (Penyebab Utama 1-Frame Judder)
- **Lokasi Terkait**: `ui/frame_pacer_widget.py`, `core/__init__.py`, `core/display_cadence_harmonizer.py`.
- **Fakta Hardware**: Monitor pengguna terdeteksi berjalan pada **120 Hz** (`Primary monitor Hz: 120`).
- **Mekanisme Kegagalan**:
  1. Pengguna atau UI quick pill memilih target **120 FPS**.
  2. Target interval render adalah $\frac{1000}{120} = 8.333\text{ ms}$.
  3. Frame rate GPU dan CPU tidak pernah 100.00% konstan tanpa variansi mikroskopis. Terjadi fluktuasi normal $\pm 0.15\text{ ms}$ ($8.18\text{ ms} - 8.48\text{ ms}$).
  4. Ketika satu frame selesai dalam $8.18\text{ ms}$ ($122.2\text{ FPS}$), frame tersebut **melewati batas atas rentang FreeSync (120 Hz)**.
  5. Konsekuensi instan pada monitor:
     - Jika VSync aktif (driver/in-game): Presentation pipeline terhenti menunggu siklus refresh berikutnya ($8.33\text{ ms} \rightarrow 16.66\text{ ms}$), menghasilkan **1-frame hitch (stutter)**.
     - Jika VSync mati: Terjadi screen tearing sekilas di tepi monitor, dan modul FreeSync terputus sejenak, menghasilkan **judder visual**.
- **Standar Emas Industri (Blur Busters / AMD FreeSync Specification)**:
  - Pada monitor 120 Hz dengan FreeSync / VRR, batas limiter WAJIB diatur pada **117 FPS** ($Hz - 3\text{ FPS}$) atau **118 FPS** ($Hz - 2\text{ FPS}$).
  - Mengunci tepat di 120.0 FPS pada layar 120 Hz adalah penyebab fundamental timbulnya micro-stutter periodik.

---

### Root Cause 2: Profil RTSS Runtime Kehilangan Atribut Kritis Low-Latency
- **Lokasi Terkait**: [`core/rtss_pacer_engine.py:680-735`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/rtss_pacer_engine.py#L680-L735), `%LOCALAPPDATA%\FPSBooster\rtss\v73x\Profiles\Global`.
- **Temuan Forensik**:
  Saat memeriksa file konfigurasi runtime aktif `Profiles/Global`, isi section `[Framerate]` adalah:
  ```ini
  [Framerate]
  Limit=0
  LimitDenominator=1
  LimitTime=0
  LimitTimeDenominator=1
  SyncDisplay=0
  SyncScanline0=0
  SyncScanline1=0
  SyncPeriods=0
  SyncLimiter=0
  PassiveWait=1
  ReflexSleep=0
  ReflexSetLatencyMarker=1
  ```
  Bandingkan dengan template kanonikal resmi RTSS SDK [`bin/rtss/ProfileTemplates/Global`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/bin/rtss/ProfileTemplates/Global):
  ```ini
  HighResolutionTimer			= 1
  SyncFlush				= 1
  Yield					= 2
  PassiveWaitThreshold			= 70
  PassiveWaitLimit			= 2000
  ActiveWaitLimit				= 2000
  ```
- **Dampak Teknis**:
  1. `HighResolutionTimer=1` tidak ada: RTSS tidak memasang hook timer multimedia berpresisi tinggi di dalam game process, sehingga mengandalkan timer quantum default OS (1.0ms - 15.6ms). Ini menyebabkan RTSS sleep timer **overshoot hingga 0.5ms - 1.0ms**, menimbulkan jitter frametime langsung.
  2. `SyncFlush=1` tidak ada: RTSS tidak melakukan flush command buffer D3D/Vulkan sebelum tidur, menyebabkan antrean GPU kosong atau tersedak saat frame berikutnya dimulai.
  3. `Yield=2` dan `PassiveWaitThreshold=70` tidak ada: Transisi antara passive kernel sleep dan active QPC spinwait tidak optimal, mengakibatkan lonjakan frametime saat pergantian scene.

---

### Root Cause 3: Hardcoded `AllowTearing = "0"` di `hardware_present_engine.py` Merusak DirectFlip VRR
- **Lokasi Terkait**: [`core/hardware_present_engine.py:206-243`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L206-L243) & [`core/realtime_game_sentinel.py:701`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/realtime_game_sentinel.py#L701).
- **Kode Bermasalah**:
  ```python
  # hardware_present_engine.py
  is_non_integer = bool(target_fps > 0 and monitor_hz > 0 and (monitor_hz % target_fps != 0))
  allow_tearing = 0  # <--- HARDCODED 0
  updates = {
      ...
      "AllowTearing": str(allow_tearing),
      "MaxFrameLatency": "1",
      "ConsoleCadenceLock": str(target_fps),
  }
  ```
  ```python
  # realtime_game_sentinel.py:701
  hardware_present_engine.enforce_process_directflip_preferences(
      exe_path=exe_path, pid=pid, working_set_mb=256, allow_tearing=False
  )
  ```
- **Mekanisme Kegagalan**:
  - Pada DirectX 11/12 DXGI Modern Flip Model (`DXGI_SWAP_EFFECT_FLIP_DISCARD`), flag `DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING` adalah **syarat mutlak** dari Microsoft agar Windows DWM dan AMD display driver mengizinkan Variable Refresh Rate (FreeSync) pada mode Borderless Windowed dan DirectFlip.
  - Memaksa `AllowTearing="0"` ke dalam `HKCU\Software\Microsoft\DirectX\UserGpuPreferences` memerintahkan DWM untuk **menolak VRR tearing** dan memaksa swapchain mengunci ke interval VSync kaku (`SyncInterval = 1`).
  - Akibatnya: Jika game mengalami fluktuasi frametime sekecil apa pun, FreeSync tidak dapat menurunkan refresh rate panel secara mulus. DWM justru menduplikasi frame untuk menyesuaikan grid 120 Hz, menimbulkan stuttering visual.

---

### Root Cause 4: Eksekusi Background Worker Loop `PrecisionPacerEngine` Secara Simultan dengan RTSS
- **Lokasi Terkait**: [`core/__init__.py:553-560`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/__init__.py#L553-L560) & [`core/__init__.py:2378-2403`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/__init__.py#L2378-L2403).
- **Kode Bermasalah**:
  ```python
  # core/__init__.py:554-560
  router_res = pacer_backend.apply(clean_fps, game_exe=game_exe)
  # Memanggil _orig_apply_hot_pacing memulai thread PrecisionPacerEngine!
  res = _orig_apply_hot_pacing(clean_fps, *args, **kwargs)
  ```
  ```python
  # core/__init__.py:2381-2401
  def _hardened_pacer_worker_loop(self, *args, **kwargs):
      ...
      _k32.SetThreadPriority(cur_th, 15)  # THREAD_PRIORITY_TIME_CRITICAL
      ...
  ```
- **Mekanisme Kegagalan**:
  - Saat mode RTSS dipilih, RTSS membatasi frame langsung di dalam thread game menggunakan `RTSSHooks64.dll` pada panggilan `Present()`.
  - Namun, `_orig_apply_hot_pacing` secara bersamaan menjalankan loop internal `PrecisionPacerEngine` di proses Python.
  - Thread Python ini diprioritaskan ke `THREAD_PRIORITY_TIME_CRITICAL (15)` dan melakukan adaptive spinwait QPC pada Cores 8 & 9 (Zen 2 CCX1).
  - Ini menghasilkan:
    1. Polusi L3 cache dan saturasi bus Infinity Fabric antara CCX0 (game) dan CCX1 (python).
    2. Konsumsi thread scheduling interrupt yang tidak berguna, karena Python thread tersebut tidak dapat mengontrol swapchain DirectX game secara eksternal.

---

### Root Cause 5: Putusnya Saluran Telemetri UI dari Shared Memory RTSS
- **Lokasi Terkait**: [`core/rtss_pacer_engine.py:1028-1124`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/rtss_pacer_engine.py#L1028-L1124) & [`ui/__init__.py:1176-1186`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/ui/__init__.py#L1176-L1186).
- **Temuan**:
  - Fungsi parser berkecepatan tinggi `read_rtss_shared_memory()` tersedia di `rtss_pacer_engine.py`, tetapi **tidak pernah dipanggil** oleh `FramePacerWidget._on_telemetry_tick()`.
  - Widget UI membaca telemetri dari `PrecisionPacerEngine.get_metrics()`.
  - Saat RTSS aktif, `PrecisionPacerEngine` menghasilkan metrik internal berbasis estimasi timer loop-nya sendiri, BUKAN frametime riil yang diukur oleh hook RTSS di dalam render pipeline game.
  - Hal ini menyebabkan grafik telemetri UI memperlihatkan jitter semu (artefak internal timer Python) atau sebaliknya gagal mendeteksi micro-stutter riil yang terjadi di layar.

---

### Root Cause 6: Matriks Konflik Fitur AMD Adrenaline Software
- **Lokasi Terkait**: Driver AMD RDNA2 (Radeon RX 6700 XT) & Registry Control.
- **Konflik Spesifik**:
  1. **Radeon Chill Dynamic Throttling**:
     - Meskipun Sokara menyetel `KMD_EnableChill=0` di HKLM dan HKCU, daemon AMD Adrenaline (`AMDRSServ.exe` / `RadeonSoftware.exe`) sering membaca konfigurasi per-game dari file XML di `%LOCALAPPDATA%\AMD\CN\`.
     - Jika Chill aktif di Adrenaline, driver mendeteksi status pergerakan mouse/keyboard. Saat pengguna berhenti menggerakkan mouse (misal: scoping / holding angle), framerate dipaksa turun ke batas minimum Chill (misal: 60 FPS). Begitu mouse digerakkan, FPS melonjak kembali ke 120 FPS. Ini dirasakan pengguna sebagai **stuttering parah saat transisi bidikan**.
  2. **Radeon Anti-Lag / Anti-Lag 2 vs RTSS Limiter**:
     - Anti-Lag menahan CPU render thread agar antrean perintah GPU tidak melebihi 1 frame (`FlipQueueSize=1`).
     - RTSS menahan thread render sesaat sebelum/sesudah panggilan `Present()`.
     - Kedua mekanisme penahan thread ini dapat mengalami benturan fase: Anti-Lag menunggu GPU selesai, lalu RTSS menambahkan jeda frame pacing. Jika margin fase tidak sinkron, frametime berosilasi bergantian (contoh: frame ganjil 7.0ms, frame genap 9.6ms), menciptakan **cadence jitter kronis**.
  3. **Enhanced Sync**:
     - Enhanced Sync secara dinamis melepas VSync jika FPS melebihi refresh rate dan membuang frame jika FPS di bawah refresh rate. Digabungkan dengan RTSS cap pada 120 FPS, Enhanced Sync sering membuang buffer yang valid, memicu drop frame tak terduga.
  4. **Radeon Boost (Dynamic Resolution Scaling)**:
     - Mengubah resolusi render secara dinamis saat gerakan mouse cepat. Alokasi ulang buffer render swapchain pada AMD RDNA2 memicu lonjakan frametime mendadak (frametime spike).

---

### Root Cause 7: C-State Sleep Inhibitor Mematikan Precision Boost 2 AMD Ryzen
- **Lokasi Terkait**: [`core/cstate_inhibitor.py:28-36`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/cstate_inhibitor.py#L28-L36).
- **Kode Bermasalah**:
  ```python
  guid_idle_disable = "5d76a2ca-e8c0-402f-a133-2158492d58ad"  # Processor idle disable
  commands = [
      ["powercfg", "/setacvalueindex", "SCHEME_CURRENT", sub_processor, guid_idle_disable, "1"],
      ...
  ]
  ```
- **Mekanisme Kegagalan**:
  - GUID `5d76a2ca-e8c0-402f-a133-2158492d58ad` adalah pengaturan Windows untuk mematikan status Processor Idle (memaksa core selalu di status C0).
  - Pada arsitektur AMD Zen 2 (Ryzen 7 3700X), algoritma **Precision Boost 2 (PB2)** sangat bergantung pada C-States (khususnya status sleep C6 pada core yang tidak aktif).
  - Ketika core-core lain tidur di C6, konsumsi daya paket (PPT) dan arus (EDC/TDC) turun drastis, memungkinkan 1 atau 2 core utama yang menjalankan game melakukan boost hingga **4.4 GHz**.
  - Jika seluruh 8 core dipaksa selalu aktif (C0): Algoritma PB2 mendeteksi beban all-core dan membatasi frekuensi boost maksimum ke sekitar **3.9 - 4.1 GHz** (atau bahkan base clock 3.6 GHz).
  - Pengurangan frekuensi clock single-core sebesar 300–500 MHz pada game bergenre esports/CPU-bound (CS2, Valorant, Apex Legends) langsung menurunkan 1% Low FPS dan memicu frame drops saat pertempuran ramai.

---

### Root Cause 8: Deteksi VRR/FreeSync False-Negative di `DisplayCadenceHarmonizer`
- **Lokasi Terkait**: [`core/display_cadence_harmonizer.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/display_cadence_harmonizer.py) & [`core/__init__.py:2428-2446`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/__init__.py#L2428-L2446).
- **Temuan**:
  - `_is_vrr_active()` mencari key `FreeSyncEnabled` di root key driver `HKLM\...\Class\{...}\0000`.
  - Pada driver modern AMD Adrenaline RDNA2, status FreeSync per-display disimpan di subkey `DAL2_DATA__2_0\DisplayPath_...` atau dimanajemen via DirectX swapchain telemetry.
  - Karena pengecekan di root mengembalikan `FileNotFoundError`, `_is_vrr_active()` **selalu bernilai `False`**.
  - Dampak:
    ```python
    if clean_fps > 0 and cur_hz > 0 and not is_integer_divisor:
        if vrr_active:
            harmonized_fps = clean_fps  # <--- TIDAK PERNAH TERCAPAI
        else:
            # Memaksa pembagian integer (snapping)
            divisors = [cur_hz // d for d in range(1, 10) if cur_hz % d == 0]
            harmonized_fps = candidates[0]  # Memaksa 80 FPS atau 90 FPS menjadi 60 atau 120 FPS!
    ```
  - Ini merusak fleksibilitas pacing dan memaksakan snapping integer pembagi kaku seolah-olah monitor pengguna adalah monitor non-VRR kuno.

---

## 3. Matriks Rekomendasi Solusi & Perbaikan (Blueprint)

| No | Komponen | Perbaikan yang Direkomendasikan | Estimasi Dampak |
|---|---|---|---|
| **1** | **VRR / FreeSync 117 FPS Cap** | Tambahkan auto-offset $Hz - 3$ pada quick selector jika monitor terdeteksi VRR (contoh: opsi `117 FPS (VRR 120Hz)`). | Mengeliminasi 100% judder akibat tabrakan batas atas FreeSync. |
| **2** | **Injeksi Parameter Kunci RTSS** | Perbarui `patch_profile_file()` di `rtss_pacer_engine.py` agar selalu menyertakan `HighResolutionTimer=1`, `SyncFlush=1`, `Yield=2`, `PassiveWaitThreshold=70`. | Menstabilkan timer jitter RTSS ke level sub-milidetik ($< 0.1\text{ms}$). |
| **3** | **Enforce `AllowTearing = 1` untuk VRR** | Ubah `AllowTearing` menjadi `"1"` di `hardware_present_engine.py` untuk game Borderless Windowed saat VRR aktif. | Mengaktifkan kembali FreeSync hardware scanout tanpa VSync DWM snap. |
| **4** | **Decouple Python Pacer Worker** | Jika engine RTSS aktif, ubah status `PrecisionPacerEngine` menjadi mode pasif (matikan thread spinwait QPC `THREAD_PRIORITY_TIME_CRITICAL`). | Menghemat daya CPU, mengeliminasi cache thrashing lintas CCX Zen 2. |
| **5** | **Integrasi RTSS Shared Memory ke UI** | Sambungkan `read_rtss_shared_memory()` ke widget telemetri UI saat `engine == "rtss"`. | Menampilkan grafik frametime riil yang 100% akurat dari hook engine. |
| **6** | **Adrenaline Ecosystem Shield** | Tambahkan fungsi deteksi & panduan otomatis jika Radeon Chill, Enhanced Sync, atau Radeon Boost terdeteksi aktif di Adrenaline. | Menghilangkan konflik throttler mouse dan frametime spike. |
| **7** | **Revisi C-State Inhibitor** | Hapus pemaksaan `guid_idle_disable = 1` pada powercfg; pertahankan core parking unpark & boost mode `2` tanpa mematikan C6 sleep state. | Mengembalikan boost single-core Ryzen 7 3700X ke 4.4 GHz penuh. |
| **8** | **Perbaikan Deteksi VRR** | Perbarui `_is_vrr_active()` menggunakan enumerasi DXGI display mode capability atau query registry path modern AMD. | Mencegah snapping pembagi integer yang salah pada layar FreeSync. |

---

## 4. Format Laporan untuk Diberikan ke Claude

*Pengguna dapat langsung meng-copy teks di bawah ini dan memberikannya kepada Claude:*

> **"Halo Claude, berikut adalah laporan audit forensik mendalam (Round 9) mengenai performa Frame Pacer pada aplikasi Boost Radeon kami:**
> 
> **Kondisi Saat Ini:**
> - Spesifikasi Hardware: AMD Ryzen 7 3700X (8C/16T, Zen 2 Dual-CCX) + AMD Radeon RX 6700 XT (12GB RDNA2) + Monitor 120 Hz FreeSync.
> - Status Aplikasi: Dual-Backend Pacer (RTSS Portable Hook + AMD Driver FRTC) sudah 80% stabil, namun masih terdapat micro-stuttering dan jittering frametime kecil saat gameplay.
>
> **8 Temuan Teknis Kritis:**
> 1. **VRR Ceiling Collision**: Target pacing diatur flat pada 120 FPS pada layar 120 Hz. Variansi alami frame render melompat di atas 8.33ms (121+ FPS), memicu tabrakan batas atas FreeSync dan VSync hitching. Solusi: terapkan aturan $Hz - 3$ (117 FPS cap).
> 2. **RTSS Profile Incomplete**: Profil runtime `Profiles/Global` kehilangan key SDK penting: `HighResolutionTimer=1`, `SyncFlush=1`, `Yield=2`, `PassiveWaitThreshold=70`, menyebabkan timer sleep overshoot.
> 3. **DirectX `AllowTearing="0"` Trap**: Di `hardware_present_engine.py`, `AllowTearing` di-hardcode ke 0 pada `DirectXUserGlobalSettings`, yang mematikan VRR pada Borderless Windowed DirectFlip DWM.
> 4. **Python Thread Contention**: `PrecisionPacerEngine` tetap menjalankan loop QPC spinwait di thread `TIME_CRITICAL` pada Cores 8 & 9 meskipun RTSS sudah aktif melakukan in-process pacing.
> 5. **UI Telemetry Disconnected**: `read_rtss_shared_memory()` tidak pernah dipanggil oleh UI widget; UI membaca estimasi internal Python pacer.
> 6. **AMD Adrenaline Conflicts**: Risiko benturan dengan Radeon Chill (mouse idle drop), Anti-Lag (`FlipQueueSize=1` buffer starvation), Enhanced Sync, dan Radeon Boost.
> 7. **Ryzen C-State Over-Clamping**: `cstate_inhibitor.py` mematikan processor idle (`guid_idle_disable=1`), yang justru menggagalkan Precision Boost 2 mencapai clock 4.4 GHz pada Zen 2.
> 8. **False-Negative VRR Detection**: `DisplayCadenceHarmonizer._is_vrr_active` gagal mendeteksi FreeSync karena registry path lama, sehingga memaksakan snapping integer pembagi kaku.
>
> **Tolong review secara komprehensif seluruh temuan ini, validasi solusinya, dan berikan arahan bug hunting lanjutan!"**
