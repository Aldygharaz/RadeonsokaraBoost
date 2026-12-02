# Buku Panduan Operasional & Teknis — Sokara Boost Radeon

## 1. Pendahuluan
Sokara Boost Radeon adalah sistem optimasi hardware-level dan OS tuning yang dirancang secara khusus untuk ekosistem **AMD Ryzen 7 3700X + AMD Radeon RX 6700 XT + 16GB DDR4** pada sistem operasi Windows 11.

Tujuan utama sistem ini adalah menghasilkan latensi input serendah mungkin (*lowest input lag*), stabilitas frametime konsisten (0.1% low framerate optimization), serta isolasi proses cerdas antar-CCX pada arsitektur prosesor Zen 2.

---

## 2. Arsitektur Komponen

### A. Core Engine (`core/`)
* **`affinity_arbiter.py`**: Manajemen pembagian thread secara matematis. Mengelompokkan game pada CCD/CCX0 (Thread 0–7) dan memindahkan background services/OBS/audio ke CCX1 (Thread 8–15).
* **`precision_pacer_engine.py`**: Mengontrol frame cadence, sinkronisasi presentasi hardware, dan eliminasi judder.
* **`audio_latency.py`**: Memastikan subsistem audio Windows (`audiodg.exe`) tidak mengalami buffer underrun dengan pin core mandiri dan prioritas tinggi.
* **`cstate_inhibitor.py`**: Mengontrol transisi daya C-State processor selama sesi gaming aktif untuk mencegah latensi bangun core (*core wake latency*).
* **`msi_injector.py`**: Mengaktifkan Message Signaled Interrupts (MSI) pada GPU Radeon RX 6700 XT guna meminimalkan konflik IRQ sharing dengan perangkat periferal lainnya.
* **`sokara_doctor.py`**: Engine verifikasi integritas, diagnosis sistem, dan pemulihan otomatis jika terjadi anomali.

### B. User Interface (`ui/`)
* **`main_window.py`**: Dashboard utama berbasis PyQt6 dengan tema visual futuristik gelap (*dark glass aesthetic*).
* **`frame_pacer_widget.py`**: Grafik telemetri frametime real-time dan indikator kelancaran.
* **`sokara_doctor_widget.py`**: Panel diagnostik visual interaktif untuk audit sistem langsung dari GUI.
* **`telemetry_graph.py`**: Visualisasi beban GPU, clock frekuensi, DPM state, dan VRAM footprint.

---

## 3. Prosedur Operasional Pasca Reinstall Windows

Saat Windows 11 diinstal ulang, lakukan tahapan berikut secara berurutan:

1. **Instalasi Driver Resmi**:
   * Unduh dan instal **AMD Software: Adrenalin Edition** terbaru dari situs resmi AMD.
   * Unduh dan instal **AMD Ryzen Chipset Drivers** (khusus driver chipset B450/B550/X570) agar power plan AMD Ryzen High Performance tersedia.
2. **Aktifkan System Restore (System Protection)**:
   * Buka menu *System Properties* -> Tab *System Protection*.
   * Pilih drive `C:` dan klik *Configure* -> *Turn on system protection*.
   * Buat restore point manual bernama `Fresh_Win11_Pre_Boost`.
3. **Eksekusi Aplikasi**:
   * Jalankan `dist/RadeonBoost.exe` dengan klik kanan -> *Run as administrator*.
   * Klik tombol *Diagnose / Health Check* untuk memverifikasi bahwa seluruh subsistem telah terdeteksi dengan benar.

---

## 4. Mekanisme Rollback & Pemulihan
Jika terjadi ketidakstabilan atau pembaruan Windows besar:
1. Jalankan `run_diagnostic_doctor.bat` dan pilih opsi `1` (One-Click Self-Repair).
2. Atau jalankan fungsi rollback pada dashboard untuk mengembalikan nilai registry dan scheduler ke standar bawaan Windows.