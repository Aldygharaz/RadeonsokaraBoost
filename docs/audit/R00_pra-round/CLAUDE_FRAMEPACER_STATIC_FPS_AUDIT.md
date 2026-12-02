# Blueprint Forensik & Panduan Optimasi Frame Pacer: Pencapaian FPS Statis (Flatline Cadence)
> **Dokumen Rekayasa Sistem & Audit Logika Tingkat Lanjut untuk Claude (Anthropic AI / Claude Code)**  
> **Repositori:** Sokara Boost Radeon  
> **Fokus Utama:** Eliminasi Jitter, Sinkronisasi Scanout Hardware, Penghapusan Micro-Stutter, dan Pencapaian Frametime 100% Flatline (Zero-Variance Static FPS) pada AMD Ryzen 7 3700X + Radeon RX 6700 XT.

---

## 1. Visi Teknis: Definisi & Kriteria Mutlak "FPS Statis"

Dalam sistem gaming kompetitif dan konsol modern (PlayStation 5 / Xbox Series X), **FPS Statis (Flatline Frametime)** BUKAN sekadar angka FPS rata-rata yang mendekati target (misalnya terbaca 59.9 atau 60.1 FPS di overlay), melainkan **keteraturan interval temporal absolut (temporal phase uniformity)** pada level perangkat keras scanout:

$$\Delta t_n = t_n - t_{n-1} = \frac{1}{\text{Target FPS}} \pm \epsilon \quad (\text{dengan } \epsilon < 0.05 \text{ ms})$$

### Kriteria Kualitas Frametime Flatline
| Metrik | Ambang Batas Ideal | Status Default PC Biasa | Target Sokara Boost Radeon |
|---|---|---|---|
| **Frametime Variance ($\sigma^2$)** | $\approx 0.00\text{ ms}^2$ | $0.40 - 2.50\text{ ms}^2$ | **$< 0.02\text{ ms}^2$** |
| **Frametime Jitter ($\sigma$)** | $< 0.05\text{ ms}$ | $0.60 - 1.80\text{ ms}$ | **$0.01 - 0.03\text{ ms}$** |
| **Phase Coherence Rate** | $100.0\%$ | $85.0\% - 94.0\%$ | **$99.8\% - 100.0\%$** |
| **1% Low Frametime** | $=$ Target Interval | $1.5\times - 3\times$ Target | **$\le 1.02\times$ Target Interval** |
| **0.1% Low Frametime** | $\le 1.05\times$ Target | $3\times - 8\times$ Target | **$\le 1.05\times$ Target Interval** |
| **DWM Compositor Buffer Delay** | $0\text{ frames}$ (0ms) | $1 - 2\text{ frames}$ (16-33ms) | **$0\text{ frames}$ (True DirectFlip)** |

---

## 2. Diagram Arsitektur Pipeline Frame Pacing

Berikut adalah interaksi multi-layer antara OS Kernel, Driver AMD, DWM, dan Sokara Pacer:

```mermaid
flowchart TD
    subgraph AppLayer ["Aplikasi Game (CCX0: Cores 0-7)"]
        GL[Game Render Loop] --> DX[DirectX D3D11 / D3D12 / Vulkan Present]
    end

    subgraph DwmDirectFlip ["Hardware Presentation Layer (DirectFlip)"]
        DX -->|DirectFlip True Hardware Scanout| DF[Hardware Scanout Plane]
        DX -.->|Compositor Blit Fallback| DWM[Windows DWM Compositor Buffer]
    end

    subgraph PacerEngine ["Sokara Precision Pacer Engine (CCX1: Cores 8-9)"]
        QPC[High-Resolution QPC Anchor] --> ACC[Phase-Continuous Accumulator]
        ACC --> TIMER[WaitableTimerEx 0.5ms Sleep]
        TIMER --> SPIN[Native x86 pause Stub SpinWait]
        SPIN --> VSYNC[DXGI Hardware VBlank Sync IDXGIOutput]
    end

    subgraph DriverLayer ["AMD Radeon Driver Engine (RDNA 2 Navi 22)"]
        FRTC[Driver Flip Queue Size = 1]
        ANTILAG[Radeon Anti-Lag Active]
        MPO[Native MPO Overlay Planes OverlayTestMode=0]
    end

    DF --> DISP[Display Monitor: 120/144/160Hz VRR]
    VSYNC -.->|VBlank Interrupt Hook| DF
    FRTC --> DF
    ANTILAG --> DX
    MPO --> DF
```

---

## 3. Investigasi Forensik: 10 Cacat Logika & Vektor Jitter pada Frame Pacer

Berikut adalah katalog lengkap cacat logika, inefisiensi matematis, dan sumber jitter pada subsistem frame pacing saat ini, beserta rekomendasi perbaikan berbasis kode.

---

### [CACAT-FP-01] Ambang Batas Sleep-to-Spin Terlalu Sempit (400µs vs 500µs Timer Quantum)
* **File & Lokasi**: `core/precision_pacer_engine.pyc` (`_wait_to_deadline`)
* **Tingkat Keparahan**: **HIGH (Pemicu Utama Sporadic Frame Drop & Overshoot)**
* **Analisis Masalah**:
  Di dalam `_wait_to_deadline`, ambang batas transisi sleep timer ke spinwait (`spin_threshold`) diatur ke:
  ```python
  spin_threshold = 0.00075 if is_esports else 0.0004  # 400 mikrodetik
  ```
  Resolusi timer multimedia kernel Windows paling presisi (`NtSetTimerResolution(5000)`) adalah **0.500 ms (500 mikrodetik)**. Jika thread tertidur via `SetWaitableTimer` atau `WaitForSingleObject`, waktu bangun thread memiliki variasi penjadwalan OS scheduler sebesar $\pm 100\mu s - 250\mu s$.
  Jika `spin_threshold = 400\mu s`, timer yang mengalami jeda bangun 450µs akan **terbangun setelah deadline terlewati (`rem_ticks < 0`)**.
  Akibatnya, frame tersebut langsung terlambat disajikan (*overshoot*), memicu *hitch* atau *stutter* pada visual monitor.
* **Solusi Perbaikan untuk Claude**:
  Terapkan ambang batas hybrid adaptif minimum **1.2 ms (1200µs)** untuk timer resolution 0.5ms:
  ```python
  # Spin threshold wajib lebih besar dari 2x timer quantum (500us * 2 = 1000us)
  spin_threshold = max(0.0012, min(0.0020, target_ms * 0.15))
  ```
  Dengan margin 1.2ms, timer dipastikan *selalu* bangun 500µs–1000µs sebelum deadline, dan sisa waktu sub-milidetik diselesaikan dengan presisi sub-mikrodetik oleh native `pause; ret` stub tanpa pernah mengalami overshoot.

---

### [CACAT-FP-02] Holt-Winters Predictive Feedforward Mendistorsi Ritme Statis
* **File & Lokasi**: `core/precision_pacer_engine.pyc` (`_hw_alpha`, `_hw_beta`, `_predicted_render_ms`)
* **Tingkat Keparahan**: **MEDIUM (Penyebab Drift Mikro-Jitter)**
* **Analisis Masalah**:
  Engine saat ini mengaktifkan algoritma *Holt-Winters double exponential smoothing*:
  ```python
  self._hw_alpha = 0.2
  self._hw_beta = 0.1
  self.predictive_feedforward_active = True
  ```
  Algoritma ini memprediksi waktu render frame berikutnya berdasarkan tren frame sebelumnya dan menggeser deadline pacer.
  **Flaw Logika**: Untuk skenario FPS statis (misal 60.00 FPS murni atau 120.00 FPS murni), waktu interval antar frame adalah konstanta mutlak ($16.6667\text{ ms}$ atau $8.3333\text{ ms}$). Jika game mengalami lonjakan render sesaat (misalnya garbage collection atau loading tekstur selama 10ms), Holt-Winters akan menganggapnya sebagai "tren pelambatan" dan menggeser deadline frame berikutnya lebih lambat, memicu fluktuasi ritme pacing yang berosilasi selama 10-20 frame setelahnya!
* **Solusi Perbaikan untuk Claude**:
  Pada mode `console_cadence_mode` atau saat target FPS statis ditetapkan, **matikan Holt-Winters predictive feedforward**:
  ```python
  if self.console_cadence_mode:
      self.predictive_feedforward_active = False
      self._predicted_render_ms = self.target_ms
      self._hw_trend = 0.0
  ```

---

### [CACAT-FP-03] Pacing Berbasis Delay Relatif vs Phase-Continuous Accumulator
* **File & Lokasi**: `core/precision_pacer_engine.pyc` (`_pacer_worker_loop`)
* **Tingkat Keparahan**: **HIGH (Penyebab FPS Drop Sistematis: 59.8 FPS bukannya 60.0 FPS)**
* **Analisis Masalah**:
  Jika kalkulasi deadline berikutnya menggunakan pola berbasis waktu sekarang:
  $$\text{Next Deadline} = \text{Current QPC} + \text{Interval Ticks}$$
  Maka setiap kali thread mengalami keterlambatan eksekusi sekecil apapun ($\delta t > 0$, misalnya $15\mu s$ karena interupsi driver atau DPC), keterlambatan $\delta t$ tersebut akan terbawa dan terakumulasi selamanya (*cumulative drift*). Akibatnya, dalam 1 detik, frame yang disajikan tidak genap 60 frame, melainkan hanya 59.7–59.9 frame!
* **Solusi Perbaikan untuk Claude**:
  Gunakan **Phase-Continuous Accumulator**:
  $$\text{Deadline}_{k+1} = \text{Deadline}_k + \text{Interval Ticks}$$
  Jika terjadi hitch besar ($\text{Current QPC} - \text{Deadline} > 2 \times \text{Interval Ticks}$), lakukan sinkronisasi ulang baseline (*leap-tick clamp*):
  ```python
  next_deadline_qpc += interval_ticks
  now_qpc = read_qpc()
  if (now_qpc - next_deadline_qpc) > (interval_ticks * 2):
      # Terjadi lag spike masif; re-anchor akumulator agar tidak melompat burst frame
      next_deadline_qpc = now_qpc + interval_ticks
  ```

---

### [CACAT-FP-04] Benturan Fase Multi-Limiter (AMD Driver FRTC vs Swapchain vs Pacer)
* **File & Lokasi**: [`core/frame_pacer.pyc`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/frame_pacer.pyc), [`core/hardware_present_engine.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py)
* **Tingkat Keparahan**: **HIGH (Pemicu Periodic Stutter / Phase Beating)**
* **Analisis Masalah**:
  Saat ini sistem mengaktifkan 3 mekanisme pembatasan frame sekaligus untuk target yang sama:
  1. Registry Driver AMD: `FRTCFpsLimit = 60`
  2. Registry DirectX: `ConsoleCadenceLock = 60`
  3. Thread Python: `PrecisionPacerEngine` interval 16.666ms
  Ketika dua atau tiga limiter berjalan dengan jam referensi yang sedikit berbeda (misal oscilator kristal GPU clock vs CPU QPC clock dengan deviasi 0.01%), terjadi fenomena **Phase Beating** (interferensi gelombang). Setiap 2–5 detik, dua limiter akan saling mengunci antrean flip secara asinkron, memicu drop sesaat ke 30–45 FPS sebelum normal kembali.
* **Solusi Perbaikan untuk Claude**:
  Terapkan **Hierarki Otoritas Limiter**:
  - Jika `PrecisionPacerEngine` aktif sebagai primary timing master, setel AMD FRTC sebagai **Safety Ceiling** pada $\text{Target FPS} + 2$ (misalnya 62 FPS untuk target 60 FPS), atau gunakan mode low-latency driver murni (`FlipQueueSize=1`, `AntiLag=1`, tanpa FRTC hard lock).
  - Biarkan DirectX DirectFlip swapchain dan `PrecisionPacerEngine` mengontrol cadence murni tanpa dihambat oleh antrean sekunder driver AMD.

---

### [CACAT-FP-05] Pulldown Snapping pada Rasio Monitor Non-Integer (160Hz vs 60 FPS)
* **File & Lokasi**: [`core/hardware_present_engine.py:196-201`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L196-L201)
* **Tingkat Keparahan**: **CRITICAL (Pemicu 3:2 Pulldown Stutter pada Layar 160Hz / 144Hz)**
* **Analisis Masalah**:
  Pada monitor 160Hz yang menjalankan game 60 FPS:
  $$\frac{160\text{ Hz}}{60\text{ FPS}} = 2.6667 \text{ refresh cycle per frame}$$
  Jika monitor tidak berada dalam mode VRR FreeSync murni dan `AllowTearing=0` dipaksakan pada DWM compositor, Windows DWM compositor akan mengunci presentasi frame ke kelipatan bulat VBlank:
  - Frame 1: ditahan selama 2 refresh (12.5ms)
  - Frame 2: ditahan selama 3 refresh (18.75ms)
  - Frame 3: ditahan selama 2 refresh (12.5ms)
  - Frame 4: ditahan selama 3 refresh (18.75ms)
  Frametime grafik akan bergigi gergaji antara 12.5ms dan 18.75ms, meskipun rata-rata tetap 60 FPS! Ini merusak konsistensi console-grade cadence.
* **Solusi Perbaikan untuk Claude**:
  1. Untuk monitor FreeSync / G-Sync (VRR): Aktifkan **Hardware DirectFlip Scanout Plane** (`DirectFlipEnable=1`, `VRROptimizeEnable=1`) dengan `AllowTearing=0`. Pada DirectFlip, display controller AMD RX 6700 XT langsung mengatur refresh cycle monitor mengikuti interval frame game (VRR scanout), meniadakan pulldown judder.
  2. Jika monitor Non-VRR Fixed Refresh: Sarankan atau harmonisasikan target FPS ke pembagi bulat (*integer divisor*):
     - Monitor 160Hz $\to$ Target 80 FPS (rasio 2:1) atau 40 FPS (rasio 4:1)
     - Monitor 144Hz $\to$ Target 72 FPS (rasio 2:1) atau 48 FPS (rasio 3:1)
     - Monitor 120Hz $\to$ Target 60 FPS (rasio 2:1 murni — Flatline Sempurna!)

---

### [CACAT-FP-06] Thread Pacer Berkeliaran Antar Core (Ketiadaan Dedicated Thread Affinity)
* **File & Lokasi**: `core/precision_pacer_engine.pyc` (`_pacer_worker_loop`)
* **Tingkat Keparahan**: **MEDIUM-HIGH (Injeksi OS Scheduler Jitter)**
* **Analisis Masalah**:
  Thread `PrecisionPacerWorker` saat ini dibuat sebagai Python thread standar tanpa memanggil `kernel32.SetThreadAffinityMask()`.
  Pada Ryzen 7 3700X (Zen 2 Dual-CCX):
  - Jika thread pacer dijadwalkan di `CCX0` (Cores 0-7), pacer akan memperebutkan cache L3 dan siklus eksekusi dengan game thread utama.
  - Jika thread pacer melompat antar CCX (misal Core 4 ke Core 12), terjadi penalti migrasi konteks thread dan potensi variasi QPC register cache.
* **Solusi Perbaikan untuk Claude**:
  Kunci thread `PrecisionPacerWorker` secara eksklusif ke **Core 8 atau Core 9 pada CCX1**:
  ```python
  # Mask untuk Core 8 & 9 (CCX1) = (1 << 8) | (1 << 9) = 0x0300
  handle = kernel32.GetCurrentThread()
  kernel32.SetThreadAffinityMask(handle, ctypes.c_size_t(0x0300))
  kernel32.SetThreadPriority(handle, 15)  # THREAD_PRIORITY_TIME_CRITICAL
  ```

---

### [CACAT-FP-07] Fluktuasi Waktu Wake-up Akibat CPU C-States (C1E / C6 Latency)
* **File & Lokasi**: [`core/cstate_inhibitor.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/cstate_inhibitor.py), `core/precision_pacer_engine.pyc`
* **Tingkat Keparahan**: **MEDIUM (Micro-Jitter Spikes 10–50µs)**
* **Analisis Masalah**:
  Saat pacer thread memanggil timer sleep (0.5ms–1.5ms), CPU core yang idle dapat masuk ke status hemat daya C-State dalam (C1E atau C6). Saat timer memicu interupsi hardware untuk membangunkan core, hardware membutuhkan waktu wake-up latency sebesar $15\mu s - 60\mu s$ untuk menaikkan voltase dan PLL clock core kembali ke frekuensi penuh.
* **Solusi Perbaikan untuk Claude**:
  Integrasikan `cstate_inhibitor` secara aktif saat frame pacer berjalan:
  - Gunakan `PowerSettingRegisterGuids` / `PowerWriteACValueIndex` untuk membatasi `Processor Idle State Maximum` ke C0/C1 saat pacing aktif.
  - Gunakan `PO_LATENCY_HINT` via `NtSetSystemPowerState` atau dummy memory spin pada interval sub-milidetik.

---

### [CACAT-FP-08] Anomali QPC Delta saat Wake from Sleep / Modern Standby
* **File & Lokasi**: `core/precision_pacer_engine.pyc` (`_wait_to_deadline`)
* **Tingkat Keparahan**: **LOW-MEDIUM (Edge Case Crash / Hang after Resume)**
* **Analisis Masalah**:
  Jika sistem masuk ke status Sleep / Hibernate saat game aktif atau pacer berjalan, nilai register TSC / QPC melompat ke angka miliaran tick setelah resume.
  Perhitungan `rem_ticks = target_qpc - now` menghasilkan bilangan negatif masif, atau sebaliknya menghasilkan timeout miliaran milidetik jika overflow terjadi.
* **Solusi Perbaikan untuk Claude**:
  Tambahkan sanitasi delta batas waktu:
  ```python
  if rem_ticks < -qpc_freq or rem_ticks > (qpc_freq * 10):
      # PC baru bangun dari sleep atau terjadi anomali counter; reset deadline
      target_qpc = now + interval_ticks
      return
  ```

---

### [CACAT-FP-09] Ketiadaan Dynamic VBlank Alignment (Phase Lead Target)
* **File & Lokasi**: [`core/dxgi_hardware_sync.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/dxgi_hardware_sync.py)
* **Tingkat Keparahan**: **MEDIUM (Missing VBlank Scanout Deadline by <0.1ms)**
* **Analisis Masalah**:
  VBlank terjadi pada titik waktu tertentu pada monitor hardware (misal setiap 6.25ms pada 160Hz). Jika game menyajikan frame tepat saat VBlank sedang berlangsung atau terlambat 0.05ms, display controller akan menolak frame tersebut dan menyajikannya pada VBlank berikutnya (menghasilkan lonjakan 1 frame latensi).
* **Solusi Perbaikan untuk Claude**:
  Gunakan **Phase Lead Alignment**:
  Pacer harus menargetkan deadline penyerahan frame berada pada **1.0 ms sebelum VBlank hardware**:
  $$\text{Target Presentation Time} = \text{Next VBlank Time} - 1.0\text{ ms}$$
  Ini memastikan frame selalu siap di front-buffer sebelum electron beam / display controller memulai scanout baris pertama piksel monitor.

---

### [CACAT-FP-10] Standby List Memory Eviction Stall
* **File & Lokasi**: `core/auto_islc.pyc`, [`core/anti_stutter.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/anti_stutter.py)
* **Tingkat Keparahan**: **MEDIUM (Pemicu Hitch Periodik saat RAM Penuh)**
* **Analisis Masalah**:
  Windows 10/11 menyimpan cache file pada Standby List RAM. Ketika alokasi RAM game meningkat dan Standby List memakan > 7GB (terlihat di diagnosa sokara doctor: 7891 MB), Windows Memory Manager melakukan synchronous standby list page trimming. Operasi ini menahan eksekusi thread sistem selama 10–30ms, menyebabkan *frame time spike* tajam (hitch besar).
* **Solusi Perbaikan untuk Claude**:
  Pastikan `auto_islc` (Intelligent Standby List Cleaner) secara otomatis membersihkan Standby List ketika Standby Cache $> 4096\text{ MB}$ dan Free RAM $< 2048\text{ MB}$ menggunakan API native `NtSetSystemInformation(SystemMemoryListInformation, MemoryEmptyWorkingSets)`.

---

## 4. Rencana Kerja Perbaikan Langkah-demi-Langkah (Execution Roadmap)

Claude harus mengikuti urutan implementasi berikut untuk memastikan tidak ada regresi pada 353 unit tests:

```
[Tahap 1: Injeksi Monkey-Patch Core Pacer]
  ├── core/__init__.py: Pasang spin_threshold 1.2ms pada PrecisionPacerEngine._wait_to_deadline
  ├── core/__init__.py: Kunci Phase-Continuous Accumulator (matikan Holt-Winters feedforward)
  └── core/__init__.py: Pasang thread affinity masking (Core 8/9 CCX1) & MMCSS priority

[Tahap 2: Harmonisasi Presentation & Driver Hierarchy]
  ├── core/hardware_present_engine.py: Pastikan DirectFlipEnable=1 & AllowTearing dinamis berbasis VRR
  └── core/frame_pacer.py: Setel AMD FRTC sebagai ceiling cadangan (+2 FPS), bukan primary blocker

[Tahap 3: Dynamic VBlank Phase Alignment]
  └── core/dxgi_hardware_sync.py: Hubungkan timing VBlank ke pacer lead time (1.0ms scanout headroom)

[Tahap 4: Unit Testing & Verifikasi Regresi]
  ├── tests/test_frame_pacer_static_fps_cadence.py: Buat test suite baru (verifikasi jitter < 0.05ms)
  └── tests/run_all_tests.py: Pastikan 100% tests PASS (353+ tests)
```

---

## 5. Protokol Verifikasi Pengujian Mutlak

Setiap perubahan wajib lulus verifikasi berikut sebelum disetujui:

1. **Pengujian Unit Regression Test Suite**:
   ```powershell
   python -X faulthandler tests/run_all_tests.py
   ```
   *Wajib: 353+ tests OK (0 failures, 0 errors).*

2. **Pengujian Presisi Cadence Flatline**:
   ```powershell
   python -m unittest tests/test_console_framepacer_flatline.py -v
   ```

3. **Diagnostik Kesehatan Sistem**:
   ```powershell
   python sokara_doctor.py --all
   ```

---
*Laporan ini disusun sebagai standar rekayasa resmi Sokara Boost Radeon untuk pemeliharaan masa depan oleh Claude.*
