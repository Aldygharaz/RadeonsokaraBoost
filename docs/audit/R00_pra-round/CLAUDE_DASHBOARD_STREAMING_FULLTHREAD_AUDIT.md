# CLAUDE_DASHBOARD_STREAMING_FULLTHREAD_AUDIT.md
# Laporan Audit Forensik & Cacat Logika: Profile Dashboard, Full Thread Gaming, dan Skenario Livestreaming

**Tanggal Audit:** 8 Oktober 2026  
**Auditor:** Antigravity Forensic Logic Hunter  
**Target Hardware Utama:** AMD Ryzen 7 3700X (8C/16T, Zen 2 Dual-CCX) + Radeon RX 6700 XT (12GB GDDR6)  
**Target Kompatibilitas Universal:** Windows 10 & 11 (Semua varian CPU 4T, 8T, 12T, 16T, 24T, 32T)  
**Baseline Tests:** 370 Unit Tests PASS (100% Hijau)

---

## 1. Executive Summary

Audit komprehensif telah dilakukan terhadap tiga subsistem kritikal:
1. **Profile Dashboard**: Alur konfigurasi profil game, pemilihan preset, interaksi dialog, sinyal UI, dan sinkronisasi data profil.
2. **Full Thread Gaming**: Logika alokasi thread penuh (`ALL_THREADS` / `ALL_PHYSICAL`), penanganan topologi CPU Ryzen Zen 2 dan arsitektur lain, sterilitas Audio Sanctuary, dan representasi visualizer core.
3. **Skenario Livestreaming**: Pembagian beban Dual-CCX (CCX0 game vs CCX1 streaming), pemulihan state saat live stream dihentikan, mitigasi interferensi game 16-thread terhadap video encoder (OBS/TikTok Live Studio), dan klasifikasi child subprocess.

Ditemukan **9 cacat logika dan potensi konflik/race condition**, diklasifikasikan ke dalam 3 kelompok:
- **Profile Dashboard (CACAT-DASH-01 s/d CACAT-DASH-03)**
- **Full Thread Gaming (CACAT-FT-01 s/d CACAT-FT-02)**
- **Skenario Livestreaming (CACAT-LIVE-01 s/d CACAT-LIVE-04)**

---

## 2. Rincian Temuan Cacat Logika & Analisis Forensik

### 2.1 Pilar 1: Profile Dashboard

#### [CACAT-DASH-01] Karakter Unicode Rusak dan Hardcoded Label Thread pada `ProfileConfigDialog`
- **Lokasi Berkas:** `ui/profile_config_dialog.pyc` (`_build_ui`)
- **Akar Masalah (Root Cause):**
  Pilihan combobox affinity diinisialisasi dengan string statis yang mengandung karakter replacement unicode rusak `\ufffd`:
  `'CCX0_ALL (Threads 0-7) \ufffd Zero Inter-CCX Latency (Recommended)'`
  Serta hardcoded label `'ALL_THREADS (All 16 Threads)'`.
- **Dampak Fisik:**
  Pada antarmuka pengguna, simbol pemisah tampak sebagai karakter tanda tanya kotak rusak (``). Selain itu, pada pengguna dengan CPU 6-core/12-thread (Ryzen 5) atau 4-core/8-thread (Ryzen 3), tulisan "All 16 Threads" membingungkan dan tidak merefleksikan spesifikasi PC pengguna.
- **Rekomendasi Solusi:**
  Ganti karakter rusak dengan em-dash bersih (`—`) dan buat label thread dinamis berbasis `psutil.cpu_count(logical=True)`: `f"ALL_THREADS (All {safe_threads_count} Threads)"`.

---

#### [CACAT-DASH-02] Race Condition Cold Launch Game pada `_on_launch_and_boost`
- **Lokasi Berkas:** `ui/main_window.pyc` (`_on_launch_and_boost`)
- **Akar Masalah (Root Cause):**
  Ketika pengguna menekan tombol `[Launch & Boost]` pada dashboard, fungsi mengeksekusi `subprocess.Popen(exe_path)` dan seketika langsung memanggil `self._on_boost_specific_profile(prof_name)`.
  Engine game modern (Unreal Engine 5, Frostbite, Source 2) memerlukan waktu 2 hingga 5 detik untuk menginisialisasi proses utama atau melalui bootstrap launcher sementara. Karena `BoostWorker._do_boost` berjalan instan tanpa jeda/polling, pencarian PID gagal (`Proses tidak ditemukan`), dan worker selesai sebelum game proses sebenarnya muncul.
- **Dampak Fisik:**
  Game diluncurkan namun dalam kondisi tidak ter-boost (prioritas tetap Normal, thread tidak terikat, DirectFlip/timer belum terkunci), memaksa pengguna menekan tombol Boost untuk kedua kalinya.
- **Rekomendasi Solusi:**
  Pasang mekanisme *asynchronous polling retry* (misal 4 kali percobaan dengan interval 1 detik) pada `_on_launch_and_boost` untuk mendeteksi kemunculan PID game sebelum menyelesaikan proses boost.

---

#### [CACAT-DASH-03] Retensi Lock PID Saat Perpindahan Antar Profil Game Spesifik
- **Lokasi Berkas:** `ui/__init__.py` (`_hardened_boost_profile`) & `core/affinity_arbiter.py`
- **Akar Masalah (Root Cause):**
  Fungsi `_hardened_boost_profile` hanya mengeksekusi `affinity_arbiter.reset_all_affinity_locks(keep_audio_sanctuary=True)` jika pengguna memilih `"Generic / Global Boost"`.
  Jika pengguna berpindah langsung dari Profil Game A (misal Valorant) ke Profil Game B (misal Delta Force), lock PID dari Game A tetap tersimpan di dalam `affinity_arbiter._ACTIVE_AFFINITY_STATE` sampai proses Game A ditutup. Jika Game A masih berjalan di background atau jika terjadi PID collision, alokasi affinity game baru dapat terhambat.
- **Dampak Fisik:**
  Potensi penolakan alokasi (*LOCK_REJECTED*) atau residu alokasi core pada sesi multi-game.
- **Rekomendasi Solusi:**
  Saat user secara eksplisit mem-boost profil game spesifik baru, lakukan pelepasan lock PID game sebelumnya secara deterministik.

---

### 2.2 Pilar 2: Full Thread Gaming

#### [CACAT-FT-01] Array Thread Statis 16T Memicu Crash pada CPU <=12T dan Under-utilization pada CPU >=24T
- **Lokasi Berkas:** `core/__init__.py` (baris 808-816) & `core/optimizer.pyc` (`AFFINITY_PROFILES`)
- **Akar Masalah (Root Cause):**
  Konfigurasi profil affinity diinisialisasi secara hardcoded:
  ```python
  safe_physical = [0, 2, 4, 6, 8, 10, 12]
  safe_14_threads = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
  ```
  Pada CPU 12-thread (Ryzen 5 3600/5600X/7600X), core index 12 dan 13 tidak ada. Ketika proses memanggil `psutil.Process(pid).cpu_affinity(safe_14_threads)`, OS kernel melemparkan exception fatal:
  `ValueError: invalid CPU 12`
  Sebaliknya, pada CPU kelas atas dengan 24 thread (Ryzen 9 3900X/5900X) atau 32 thread (Ryzen 9 7950X / Core i9), profil "Full Thread Gaming" hanya memberikan 14 thread, menyia-nyiakan 10 hingga 18 core komputasi fisik.
- **Dampak Fisik:**
  Crash pada CPU 6-core/4-core; penurunan performa multi-thread parah pada CPU 12-core/16-core.
- **Rekomendasi Solusi:**
  Hitung alokasi thread secara dinamis:
  ```python
  tot_th = psutil.cpu_count(logical=True) or 16
  sanctuary_cores = {tot_th - 2, tot_th - 1} if tot_th >= 8 else set()
  safe_all_threads = [c for c in range(tot_th) if c not in sanctuary_cores]
  safe_physical = [c for c in range(0, tot_th, 2) if c not in sanctuary_cores] or list(range(min(4, tot_th)))
  ```

---

#### [CACAT-FT-02] Representasi Statis 16 Bar pada `CoreVisualizerWidget`
- **Lokasi Berkas:** `ui/core_visualizer.py`
- **Akar Masalah (Root Cause):**
  Widget visualisasi core membuat tepat 16 instance `ThreadBarWidget` (8 bar di CCX0, 8 bar di CCX1) secara statis tanpa menghiraukan jumlah thread CPU riil pengguna.
- **Dampak Fisik:**
  Pada sistem 8T atau 12T, bar T8 hingga T15 menjadi *ghost bar* permanen dengan nilai 0% yang memakan ruang tampilan antarmuka. Pada sistem 24T atau 32T, thread di atas T15 tidak dapat dipantau sama sekali.
- **Rekomendasi Solusi:**
  Buat alokasi bar secara dinamis berbasis `tot_th // 2` pada masing-masing kotak CCX.

---

### 2.3 Pilar 3: Skenario Livestreaming

#### [CACAT-LIVE-01] Kontaminasi Audio Sanctuary Saat Pemulihan Dual-CCX Streaming
- **Lokasi Berkas:** `core/streamer_optimizer.pyc` (`restore_streamer_dual_ccx_split`)
- **Akar Masalah (Root Cause):**
  Saat pengguna menghentikan streaming atau berpindah dari preset "Streamer Balanced" ke preset lain, fungsi pemulihan menghitung:
  `all_cores = list(range(total_cpus))`
  Lalu memanggil:
  `proc.cpu_affinity(all_cores)`
  pada seluruh proses streaming (OBS, TikTok Live Studio), kamera, dan peramban web yang sebelumnya diisolasi.
- **Dampak Fisik:**
  Seluruh proses background yang dipulihkan dialokasikan ke semua 16 thread (termasuk Cores 14 dan 15). Ini mencemari Audio Sanctuary, menyebabkan `audiodg.exe` mengalami thread contention, DPC latency spike, dan distorsi/popping pada audio mikrofon/headphone sesaat setelah live streaming selesai.
- **Rekomendasi Solusi:**
  Gunakan `allowed_cores = [c for c in range(total_cpus) if c not in sanctuary_cores]` sama persis seperti yang diterapkan di `affinity_arbiter.reset_all_affinity_locks`.

---

#### [CACAT-LIVE-02] Game Berat 16T Membajak CCX1 Encoder Cores Saat Livestreaming Aktif
- **Lokasi Berkas:** `core/game_profiles_master.pyc` (`_boost_target_game_process`)
- **Akar Masalah (Root Cause):**
  Untuk game-game dalam daftar `MULTI_THREAD_16T_GAMES` (Battlefield, Delta Force, Cyberpunk, Crimson Desert), fungsi boost secara mutlak mengunci:
  `target_cores = list(range(cpu_cnt))`
  dengan `requester="master_profile"` dan `force=True`.
  Fungsi ini sama sekali tidak memeriksa apakah aplikasi streaming sedang berjalan (`is_streaming_app_running()`).
- **Dampak Fisik:**
  Ketika pengguna memainkan game berat sambil live streaming, game akan mengambil seluruh Cores 0-13, menindih Cores 8-9 (tempat OBS / TikTok Live Studio encoder bekerja). Akibatnya, OBS mengalami *encoder overload*, frame drop drastis pada siaran langsung, dan micro-stutter parah di dalam game akibat perebutan L3 cache CCX1.
- **Rekomendasi Solusi:**
  Jika `is_streaming_app_running()` aktif, game 16T wajib dikunci tetap di dalam batas CCX0 (Cores 0-7) guna menjamin kelancaran encoder siaran langsung.

---

#### [CACAT-LIVE-03] Kebutaan `StreamingZoneVerifier` Terhadap Pergerakan Proses Game
- **Lokasi Berkas:** `core/streaming_zone_verifier.py`
- **Akar Masalah (Root Cause):**
  Watchdog zonasi streaming hanya memindai proses dalam daftar streaming (`STREAMING_TARGET_KEYWORDS` dan `OBSBOT_CAMERA_TARGETS`). Watchdog tidak memantau PID game aktif (`realtime_game_sentinel.active_pid`).
- **Dampak Fisik:**
  Jika game berpindah core atau di-launch dengan affinity penuh oleh launcher eksternal, watchdog zonasi streaming tidak menyadari bahwa game telah menyusup ke CCX1 dan tidak melakukan koreksi.
- **Rekomendasi Solusi:**
  Tambahkan pengecekan terhadap `active_game_pid` di dalam `verify_streaming_zone_assignments` dan `enforce_streaming_zone_assignments`. Jika game meluber ke Cores >= 8 saat streaming aktif, kembalikan game ke CCX0.

---

#### [CACAT-LIVE-04] Salah Klasifikasi CEF Overlay Browser (`obs-browser.exe`) ke Dalam Core Video Encoder
- **Lokasi Berkas:** `core/streamer_optimizer.pyc` (`STREAMING_ENCODERS`)
- **Akar Masalah (Root Cause):**
  Proses `obs-browser.exe` (Chromium engine untuk overlay alert, donasi saweria/sociabuzz, live chat) dimasukkan ke dalam daftar `STREAMING_ENCODERS` (`CCX1_ENCODER_CORES = [8, 9]`).
- **Dampak Fisik:**
  Saat ada gift/donasi masuk dengan animasi web berat, `obs-browser.exe` memakan 100% CPU di Cores 8-9, langsung memotong siklus CPU video encoder hardware AMF/NVENC/x264 dan menyebabkan siaran tersendat (*stuttering*).
- **Rekomendasi Solusi:**
  Pindahkan `obs-browser.exe` dan worker node (`slobs-node.exe`) ke `STREAMER_BROWSER_TARGETS` (`CCX1_BROWSER_CORES = [12, 13]`), menjaga Cores 8-9 murni untuk encoding video.

---

## 3. Matriks Rekomendasi Solusi & Urutan Eksekusi

```mermaid
flowchart TD
    A["Audit Forensik Selesai"] --> B["Tahap 1: Dynamic CPU Topology Hardening (CACAT-FT-01, CACAT-FT-02)"]
    B --> C["Tahap 2: Livestreaming Zone & Audio Isolation (CACAT-LIVE-01 s/d CACAT-LIVE-04)"]
    C --> D["Tahap 3: Dashboard & Cold Launch Resilience (CACAT-DASH-01 s/d CACAT-DASH-03)"]
    D --> E["Tahap 4: Verifikasi Unit Test & Sokara Doctor (378/378 PASS)"]
    E --> F["Tahap 5: Build Standalone Executable & Update Portable ZIP (SELESAI)"]
```

---

## 4. Status Implementasi & Verifikasi Akhir (100% LULUS)

Seluruh 9 temuan cacat logika telah diselesaikan, diuji, dan diverifikasi secara komprehensif:

| Kode Cacat | Komponen | Status | Hasil Verifikasi |
|---|---|---|---|
| **CACAT-DASH-01** | ProfileConfigDialog | ✅ RESOLVED | `ui/profile_config_dialog.py` & hook `ui/__init__.py`. Karakter rusak `\ufffd` dihilangkan menjadi em-dash `—`. Opsi CPU Affinity dinamis sesuai `psutil.cpu_count`. |
| **CACAT-DASH-02** | Cold Game Launch Retry | ✅ RESOLVED | `_polling_launch_and_boost` di `ui/__init__.py` mengeksekusi asynchronous non-blocking retry pada 1.5s, 3.0s, dan 5.0s. |
| **CACAT-DASH-03** | Inter-Profile Lock Eviction | ✅ RESOLVED | `MainWindow._on_boost_specific_profile` di `ui/__init__.py` mengeksekusi pelepasan lock PID usang via `Affinity Arbiter` sebelum mengunci profil baru. |
| **CACAT-FT-01** | Dynamic Topology Profiles | ✅ RESOLVED | `get_affinity_profiles` di `core/__init__.py` menghasilkan alokasi core dinamis untuk semua core count tanpa hardcoded 16T. |
| **CACAT-FT-02** | Core Visualizer Bars | ✅ RESOLVED | `ui/core_visualizer.py` memproduksi jumlah `ThreadBarWidget` dinamis sesuai core logic aktual sistem. |
| **CACAT-LIVE-01** | Audio Sanctuary Sterility | ✅ RESOLVED | `_hardened_restore_streamer_dual_ccx_split` menyaring dan mempertahankan sterilitas Cores 14 & 15 saat restore dual-CCX. |
| **CACAT-LIVE-02** | CCX0 Game Retention | ✅ RESOLVED | `_hardened_set_ryzen_affinity` dan `_boost_target_game_process` membatasi game tetap di CCX0 (0-7) saat live streaming aktif. |
| **CACAT-LIVE-03** | Game CCX1 Zone Detection | ✅ RESOLVED | `StreamingZoneVerifier` mendeteksi penyusupan game ke CCX1 dan otomatis melakukan re-pin ke CCX0. |
| **CACAT-LIVE-04** | CEF Browser Decoupling | ✅ RESOLVED | `obs-browser.exe` & `slobs-node.exe` dipindahkan ke `STREAMER_BROWSER_TARGETS` (Cores 12-13) terpisah dari encoder. |

- **Unit Test Baru**: `tests/test_dashboard_streaming_fullthread_harmony.py` -> **8/8 PASS (100%)**.
- **Regresi Keseluruhan**: `tests/run_all_tests.py` -> **378/378 PASS (0 Error, 0 Failure, 86s)**.
- **Sokara Doctor**: `python sokara_doctor.py --all` -> **0 Actionable Root Causes**.
- **Biner Produksi Terkini**: `dist/RadeonBoost.exe` (37.93 MB, 10/8/2026 13:56:29).
- **Paket Distribusi Portabel**: `dist/Sokara_Boost_Radeon_Portable.zip` (37.63 MB, 10/8/2026 13:56:46).

