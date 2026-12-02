# PANDUAN PENGGUNAAN SOKARA BOOST RADEON (UNTUK PC TEMAN)

Aplikasi ini sudah dikemas secara portabel (*standalone binary*). **Tidak memerlukan instalasi Python**, dependensi eksternal, maupun konfigurasi manual.

---

## 1. Persyaratan Sistem
- **Sistem Operasi**: Windows 10 (20H1 / 21H2 / 22H2) atau Windows 11 (21H2 / 22H2 / 23H2 / 24H2) 64-bit.
- **Hak Akses**: Wajib **Run as Administrator** (diperlukan untuk sinkronisasi kernel timer 0.5ms, manajemen CPU Affinity, dan pembersihan Standby RAM).
- **Hardware**:
  - **CPU**: AMD Ryzen (Zen 1/+/2/3/4/5) atau Intel Core (Gen 4 s.d. Gen 14 / Ultra) dengan topologi berapapun (4-core, 6-core, 8-core, 12-core, 16-core).
  - **GPU**: AMD Radeon (RDNA / GCN) atau NVIDIA GeForce / Intel Arc (fitur khusus driver AMD otomatis menyesuaikan diri secara fail-safe).
  - **RAM**: Minimal 8 GB (Rekomendasi 16 GB atau lebih).

---

## 2. Cara Menjalankan

1. Ekstrak folder `Sokara_Boost_Radeon_Portable` ke lokasi yang diinginkan (contoh: `D:\Games\BoostRadeon` atau Desktop).
2. Jalankan salah satu cara berikut:
   - **Cara A (Rekomendasi)**: Klik kanan file `Run_Boost_Radeon.bat` -> pilih **Run as Administrator**.
   - **Cara B**: Klik kanan file `RadeonBoost.exe` -> pilih **Run as Administrator**.
3. Jika muncul notifikasi *User Account Control (UAC)*, pilih **Yes**.
4. Aplikasi akan otomatis mendeteksi hardware (tipe CPU, jumlah thread, tipe GPU, dan monitor) dan membuka jendela dashboard utama.

---

## 3. Fitur Utama & Rekomendasi Pengaturan

### A. Frame Pacer (Target FPS Statis & Frametime Datar)
- **Tujuan**: Menghilangkan mikro-stutter dan fluktuasi frametime (menghasilkan grafik frametime garis lurus seperti konsol).
- **Pengaturan**:
  - Masukkan target FPS yang diinginkan (contoh: `120`, `144`, `165`, atau `240` sesuai refresh rate monitor Anda).
  - Klik **Start Pacing**.
  - Sensor pacer otomatis menyinkronkan present cadance dengan monitor tanpa menembus batas hardware.

### B. Mode Profil (Dashboard)
- **Esports Mode**: Fokus latensi ultra-rendah dan prioritas render game.
- **Streamer Mode**: Membagi thread game ke kluster utama dan software streaming (OBS / TikTok Live Studio) ke kluster sekunder agar streaming tidak memicu drop FPS game.
- **Normal Mode**: Mengembalikan penjadwalan CPU ke alokasi standar Windows saat tidak bermain game.

### C. Audio Sanctuary Guard (Anti-Kresek / Anti-Crackling)
- Aplikasi secara otomatis mengisolasi proses audio Windows (`audiodg.exe` dan filter noise) ke 2 thread tertinggi CPU.
- Fitur ini mencegah game berat merebut CPU dari audio driver, meniadakan suara pecah/kresek secara tuntas.

### D. ISLC Smart Standby List Purge
- Membersihkan memori standby cache Windows saat sisa RAM bebas rendah secara otomatis.
- Dilengkapi pengaman I/O: Pembersihan otomatis ditunda jika disk sedang aktif membaca/menulis game di atas 5 MB/s agar tidak memicu freeze in-game.

---

## 4. Pertanyaan Umum & Troubleshooting (FAQ)

### Q: Windows SmartScreen atau Defender menampilkan peringatan "Unknown Publisher"?
> **Penyebab**: File exe ini baru dikompilasi secara lokal dan belum memiliki sertifikat komersial EV Microsoft berbayar.  
> **Solusi**: Klik **More Info** (*Info selengkapnya*) -> Klik **Run anyway** (*Tetap jalankan*). File ini 100% aman dan bersih.

### Q: Apakah aman digunakan bersama game ber-Anti-Cheat (Valorant Vanguard, Easy Anti-Cheat, BattlEye)?
> **Ya, 100% Aman**. Aplikasi ini tidak menginjeksi DLL ke memori game (Zero DLL Injection) dan tidak memodifikasi file game. Pengaturan hanya dilakukan pada level sistem operasi Windows (process priority, CPU affinity mask, dan multimedia timer scheduler).

### Q: Jika PC teman saya memakai kartu grafis NVIDIA, apakah ada error?
> **Tidak ada error**. Engine pendeteksi hardware otomatis membaca ID kartu grafis. Pengaturan spesifik AMD (seperti Radeon Clock Floor dan DPM override) akan dinonaktifkan secara otomatis tanpa mengganggu fitur optimasi CPU, RAM, Timer, dan Frame Pacer.

### Q: Bagaimana cara mengembalikan semua pengaturan ke kondisi awal?
> Di menu dashboard, pilih profil **Normal** atau tutup aplikasi. Anda juga dapat menggunakan tombol **Rollback All** untuk memulihkan seluruh registry ke backup awal secara instan.
