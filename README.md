# Sokara Boost Radeon (10x Performance Edition)

Aplikasi optimasi performa sistem, latency, dan frame pacing presisi tinggi untuk ekosistem AMD Ryzen dan Radeon pada Windows 11.

---

## Profil Hardware Target
* **CPU**: AMD Ryzen 7 3700X (8 Cores / 16 Threads, Zen 2 Dual-CCX Architecture)
* **GPU**: AMD Radeon RX 6700 XT (12GB GDDR6, RDNA2)
* **RAM**: 16 GB DDR4 Dual-Channel
* **OS**: Windows 11 Pro 64-bit

---

## Fitur Utama

1. **Zen 2 Dual-CCX Affinity Arbiter**
   * Isolasi core game ke CCX0 (Core 0-7) untuk eliminasi inter-CCX latency penalty.
   * Isolasi background tasks, audio (`audiodg.exe`), dan streaming apps ke CCX1 (Core 8-15).
2. **Precision Frame Pacer & FRTC Verifier**
   * Sinkronisasi hardware presentation queue, DirectFlip / MPO status check.
   * Reduksi input lag dan penstabilan frametime micro-stuttering.
3. **Audio Sanctuary**
   * Peningkatan prioritas thread `audiodg.exe` ke Realtime/High priority dengan affinity core steril untuk mencegah audio glitching saat full load CPU.
4. **Kernel & DPC Latency Optimizer**
   * Global timer resolution 0.5ms lock.
   * Message Signaled Interrupts (MSI Mode) untuk GPU Radeon RX 6700 XT.
   * Auto standby list trimming (ISLC-grade memory management).
5. **Flight Recorder & Automated Blackbox Crash Dump**
   * 200-event ring buffer recording real-time foreground state, CPU affinity, dan telemetry.
6. **Sokara Doctor (Automated Health Check & Repair)**
   * Diagnostik kesehatan sistem, validasi registry, integrasi hardware, dan triage log otomatis.

---

## Struktur Folder Proyek

```
Boost Radeon/
├── assets/                     # Asset grafis, ikon aplikasi (.ico, .png, .svg)
├── backups/                    # Arsip cadangan pra-reorganisasi & bcd_tweaks_archived/
├── bin/                        # Binary runtime eksternal (rtss/)
├── build/                      # Intermediate build artifacts PyInstaller
├── core/                       # Core engine (44 .py + 55 .pyc; wrapper SSOT di __init__.py)
├── dist/                       # Binary rilis (RadeonBoost.exe & paket portabel + archive/)
├── docs/                       # Dokumentasi arsitektur, pengguna, pengukuran, dan audit R00–R38
├── logs/                       # Report diagnostic terbaru (logs/archive/ untuk riwayat lama)
├── old usang/                  # Arsip non-destruktif file usang/pindahan (Zero File Deletion)
├── scratch/                    # Timing profiling runner (test_timing/)
├── tests/                      # 122 modul unit test & isolasi harness (SOKARA_TEST_TEMP_ROOT)
├── ui/                         # Antarmuka PyQt6 (9 .py + 13 .pyc; shim lifecycle di __init__.py)
├── AGENTS.md                   # Kontrak tim & aturan kebersihan repositori
├── CLAUDE.md                   # Panduan auditor & ringkasan status kode terkini
├── GUIDEBOOK.md                # Buku panduan pengguna & teknis (dibundel di exe)
├── main.py                     # Entry point GUI aplikasi Python
├── RadeonBoost.manifest        # Manifest Windows UAC requireAdministrator v2.0.0.0
├── RadeonBoost.spec            # PyInstaller build specification
├── requirements.txt            # Dependensi Python
├── Run_Boost_Radeon.bat        # Launcher aplikasi Python sebagai Administrator
├── run_diagnostic_doctor.bat   # Script CLI interaktif untuk Sokara Doctor
├── run_health_check.bat        # Script cepat audit kesehatan sistem
└── sokara_doctor.py            # Entry point CLI Sokara Doctor & Triage
```

## Navigasi Dokumentasi Audit dan Arsitektur

Untuk melakukan audit lengkap sistem, baca dokumen berikut secara berurutan:

- [Spesifikasi Sistem dan Fitur Lengkap](docs/arsitektur/SPESIFIKASI_DAN_FITUR_LENGKAP.md) — Spesifikasi hardware target, safety guards, 9 halaman UI, 17 profil game, dan inventaris 123 modul.
- [Arsitektur Sistem](docs/arsitektur/ARCHITECTURE.md) — 6 layer sistem, pola shim `.py`/`.pyc`, modul SSOT, konkurensi thread, persistensi AppData, dan isolasi test.
- [Workflow Operasional & Pengembangan](docs/arsitektur/WORKFLOW.md) — Diagram alur startup, deteksi Sentinel/AC, Dual Frame Pacer, Streamer Dual-CCX, Rollback, Doctor, Teardown, dan Deploy.
- [Kontrak API Internal](docs/arsitektur/API_CONTRACT.md) — Signature dan kontrak API antar-modul `core/` dan `ui/`.
- [Pelacak Status Temuan Audit](docs/audit/STATUS_TEMUAN.md) — Status konsolidasi temuan audit R00–R38 (`OPEN` / `SEBAGIAN` / `RESOLVED` / `REGRESI`).
- [Laporan Audit Terakhir (R38)](docs/audit/R38/R38_antigravity_report_full-audit-dan-deploy.md) — Laporan audit 123 modul, verifikasi 818 unit test, dan deploy biner terakhir.

---

## Cara Menjalankan

### 1. Menjalankan Binary Langsung (Rekomendasi)
Jalankan file executable yang sudah terkompilasi (memerlukan hak Administrator):
```bat
dist\RadeonBoost.exe
```

### 2. Menjalankan dari Source Code (Python)
Pastikan Python 3.11+ sudah terinstall dan ada di PATH:
```bat
pip install -r requirements.txt
python main.py
```

### 3. Menjalankan Diagnostik Mandiri
```bat
run_diagnostic_doctor.bat
# atau
python sokara_doctor.py --all
```