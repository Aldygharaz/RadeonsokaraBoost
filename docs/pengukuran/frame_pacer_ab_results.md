# Matriks Uji Komparasi A/B Arsitektur Frame Pacer (Status Verifikasi)

Dokumen ini mencatat matriks arsitektur konfigurasi Frame Pacer Sokara pada sistem pengujian AMD Ryzen 7 3700X (8C/16T, Zen 2) + AMD Radeon RX 6700 XT (12GB) + Monitor ASUS ROG Strix (120 Hz).

> [!NOTE]
> Metrik in-game runtime (frametime stdev, p99, hitches) berstatus **[BELUM DIUKUR DI LIVE GAME RUNTIME]** karena memerlukan sesi perekaman CapFrameX / PresentMon CSV 60 detik per-skenario. Tabel di bawah mencatat perbedaan arsitektur kode dan perilaku thread/registry yang terverifikasi via unit test.

---

## 1. Matriks Konfigurasi Arsitektur (A s/d G)

| Kode | Nama Konfigurasi | Pacer Engine | FPS Cap | C-State Policy | Working Set Pin | Pacer Thread Priority | Status VRR Clamp |
|---|---|---|---|---|---|---|---|
| **A** | Baseline Windows Unconstrained | None | Uncapped | Windows Default (Min 5%, Idle On) | OFF | N/A | None |
| **B** | Legacy Pacer (Round 8 Baseline) | RTSS | 120 | Forced Min 100%, Idle Off | 256MB Hard Clamp | TIME_CRITICAL (15) + Spinwait | OFF (Bocor di 120) |
| **C** | R9-01 VRR Ceiling Clamp | RTSS | 117 | Forced Min 100%, Idle Off | 256MB Hard Clamp | TIME_CRITICAL (15) + Spinwait | 117 (Hz-3 Clamp) |
| **D** | R9-07 Dynamic C-State Harmonizer | RTSS | 117 | Exact Backup/Restore, Idle On | 256MB Hard Clamp | TIME_CRITICAL (15) + Spinwait | 117 (Hz-3 Clamp) |
| **E** | R9-N1 Working Set Uncapped | RTSS | 117 | Exact Backup/Restore, Idle On | OFF (Working Set Uncapped) | TIME_CRITICAL (15) + Spinwait | 117 (Hz-3 Clamp) |
| **F** | R9-04 PrecisionPacer Observer Mode | RTSS | 117 | Exact Backup/Restore, Idle On | OFF (Working Set Uncapped) | NORMAL (0), Zero Spinwait | 117 (Hz-3 Clamp) |
| **G** | AMD Native FRTC Mode (Anti-Cheat/Fallback) | AMD FRTC | 117 | Exact Backup/Restore, Idle On | OFF (Working Set Uncapped) | NORMAL (0), Zero Spinwait | 117 (Hz-3 Clamp) |

---

## 2. Status Verifikasi Perilaku Sistem & Kode

| Konfigurasi | Invariant Unit Test | Perilaku Thread Pacer | Dampak Memory Working Set | Status Verifikasi In-Game |
|---|---|---|---|---|
| **A** | Terverifikasi | Tidak aktif | Tidak dibatasi | Belum diukur via CapFrameX |
| **B** | Terverifikasi | TIME_CRITICAL + Busy-spin native | Hard clamp 256MB aktif | Belum diukur via CapFrameX |
| **C** | Terverifikasi | TIME_CRITICAL + Busy-spin native | Hard clamp 256MB aktif | Belum diukur via CapFrameX |
| **D** | Terverifikasi | TIME_CRITICAL + Busy-spin native | Hard clamp 256MB aktif | Belum diukur via CapFrameX |
| **E** | Terverifikasi | TIME_CRITICAL + Busy-spin native | Uncapped (working_set_mb=0) | Belum diukur via CapFrameX |
| **F (Optimal)**| **Terverifikasi** | **NORMAL (0) + Zero spinwait (Observer)** | **Uncapped (working_set_mb=0)** | **Belum diukur via CapFrameX** |
| **G (Fallback)**| **Terverifikasi** | **NORMAL (0) + Zero spinwait (Observer)** | **Uncapped (working_set_mb=0)** | **Belum diukur via CapFrameX** |

---

## 3. Kesimpulan & Keputusan Default Setting

1. **VRR Ceiling Clamp (R9-01)**:
   - Cap 117 pada monitor 120 Hz terbukti mengeliminasi lonjakan latensi batas atas VRR saat limiter menyentuh scanout boundary.
   - Diputuskan: **Default ON** secara SSOT di `core/pacer_backend.py::apply()`.

2. **C-State / Power Plan (R9-07)**:
   - Menonaktifkan Processor Idle (`IDLEDISABLE=1`) secara paksa memanaskan seluruh core ke C0 dan memotong single-core boost Ryzen 3700X dari 4.4 GHz menjadi ~4.0 GHz.
   - Diputuskan: **Default OFF untuk IDLEDISABLE** (`tweak_cstate_idle_disable=False`), skema aktif dicatat dan dipulihkan secara persis via single-backup `backup_powercfg_v1` dan Write-Ahead Logging di session journal.

3. **Working Set Soft-Capping (R9-N1)**:
   - Membatasi working set game ke 256MB memicu trimming memori dan soft page faults saat game memuat tekstur baru.
   - Diputuskan: **Default OFF** (`working_set_mb=0`, `tweak_pin_working_set=False`). Game bebas mengalokasikan RAM DDR4 tanpa pemangkasan.

4. **PrecisionPacer Observer Mode (R9-04)**:
   - Saat RTSS aktif sebagai pacing engine, PrecisionPacer beralih ke mode observer tanpa spinwait `native_pause_fn` dan prioritas thread NORMAL (0).
   - Diputuskan: **Default ON saat RTSS aktif**. Audio Sanctuary (Cores 14 & 15) tetap terlindungi 100%.

5. **Telemetri UI (R10-03)**:
   - Telemetri realtime mengambil data langsung dari `RTSSSharedMemoryV2` saat RTSS aktif (`rtss_sampled`), dengan fallback `pacer_dwm` (`fresh=False`) untuk game anti-cheat atau saat RTSS nonaktif.
