# CLAUDE_DASHBOARD_AMD_WINDOWS_ROUND2_AUDIT.md
# Laporan Audit Forensik Round 2: Profile Dashboard, Kompatibilitas AMD Adrenaline, dan Windows OS

**Tanggal Audit:** 8 Oktober 2026  
**Auditor:** Antigravity Forensic Logic & Bug Hunter  
**Target Hardware:** AMD Ryzen 7 3700X (8C/16T, Zen 2 Dual-CCX) + AMD Radeon RX 6700 XT (12GB GDDR6)  
**Target Platform:** Windows 10 & Windows 11 (23H2 / 24H2)  
**Target Driver:** AMD Software: Adrenalin Edition (Semua versi driver modern RDNA2)  

---

## 1. Executive Summary

Investigasi mendalam pada Round 2 difokuskan pada tiga domain utama:
1. **Profile Dashboard**: Alur konfigurasi profil game, pemilihan executable via file dialog, parsing launch arguments, proteksi profil root, serta integritas impor/ekspor.
2. **AMD Adrenaline Driver Harmony**: Mitigasi konflik dengan AMD Software (Adrenaline GUI, Radeon ReLive, Anti-Lag 2, Radeon Chill, FRTC, AMD Crash Defender, dan status D3Cold/PowerPlay).
3. **Windows OS Resilience**: Penanganan jalur direktori dengan spasi, eksekusi subprocess di Windows, pembatasan hak akses UAC Standard vs Administrator, serta Windows 11 EcoQoS (Power Throttling).

Hasil audit forensik menemukan **9 potensi cacat logika, bug, dan konflik lintas subsistem**.

---

## 2. Taksonomi Temuan Cacat Logika (9 Temuan)

### 2.1 Domain A: Profile Dashboard

#### [CACAT-DASH-04] Kehilangan Folder Instalasi (`install_dir`) pada Pemilihan Executable
- **Komponen:** `ui/profile_config_dialog.py` (`_browse_exe`, `get_values`), `ui/main_window.pyc` (`_orig_launch_boost`)
- **Akar Masalah:**
  Saat pengguna menekan tombol `[Browse]`, dialog hanya mengambil nama file saja (`exe_name = os.path.basename(f)`) dan membuang folder path (`os.path.dirname(f)`). Nilai `install_dir` tidak disimpan ke dalam `profile_data`.
  Ketika pengguna menekan tombol `[Launch & Boost]` di Dashboard, `_orig_launch_boost` memeriksa:
  ```python
  install_dir = prof_data.get('install_dir', '')
  full_path = os.path.join(install_dir, proc_name) if install_dir else proc_name
  if os.path.isfile(full_path):
      subprocess.Popen(...)
  ```
  Karena `install_dir` kosong dan `proc_name` hanya nama file (misal `r5apex.exe`), `os.path.isfile('r5apex.exe')` mengevaluasi ke `False`.
- **Dampak Fisik:**
  Game sama sekali tidak diluncurkan oleh tombol `[Launch & Boost]` meskipun pengguna sudah memilih berkas `.exe` lewat browse.
- **Solusi:**
  Simpan `install_dir` dan `exe_path` pada `ProfileConfigDialog`, sertakan dalam `get_values()`, dan di `_on_launch_and_boost` lakukan fallback resolusi path via registry Windows App Paths jika path absolut belum tercatat.

---

#### [CACAT-DASH-05] POSIX Backslash Mangling pada Argumen Peluncuran Game Windows
- **Komponen:** `ui/main_window.pyc` (`_orig_launch_boost`)
- **Akar Masalah:**
  Fungsi peluncuran mengeksekusi `cmd.extend(shlex.split(launch_args))` dengan default `posix=True`. Pada Windows, argumen peluncuran sering memuat path file dengan backslash (contoh: `-log C:\Games\game.log` atau `-cfg D:\game\autoexec.cfg`). POSIX mode menghapus tanda backslash menjadi `C:Gamesgame.log`. Selain itu, kutipan ganda Windows yang tidak seimbang memicu `ValueError: No closing quotation`.
- **Dampak Fisik:**
  Argumen game terpotong atau rusak saat start, menyebabkan game gagal membaca file konfigurasi atau crash saat peluncuran.
- **Solusi:**
  Gunakan Windows-compatible splitting (`shlex.split(launch_args, posix=False)`) dengan penanganan exception fallback.

---

#### [CACAT-DASH-06] Kerentanan Penghapusan & Penggantian Nama Profil Root `"Generic / Global Boost"`
- **Komponen:** `ui/main_window.pyc` (`_on_delete_profile`), `ui/profile_config_dialog.py`
- **Akar Masalah:**
  Tidak ada guard yang memvalidasi apakah profil yang dihapus/diedit namanya adalah `"Generic / Global Boost"`. Jika pengguna menghapus kartu ini, profil dasar sistem terhapus dari `profiles.json`.
- **Dampak Fisik:**
  Kartu kontrol baseline sistem hilang dari antarmuka, dan logika pembersihan lock affinity pada `MainWindow._on_boost_specific_profile` (`if prof_name == "Generic / Global Boost": ...`) menjadi tidak berfungsi.
- **Solusi:**
  Cegah penghapusan `"Generic / Global Boost"` dengan dialog peringatan, dan kunci kolom input nama menjadi read-only ketika profil yang diedit adalah profil global.

---

#### [CACAT-DASH-07] Overwrite Destruktif Tanpa Validasi Sanitasi pada Impor Profil
- **Komponen:** `core/profile_porter.pyc` (`import_profiles_from_file`)
- **Akar Masalah:**
  Impor file `.rboost` atau `.json` menimpa profil lokal secara mentah (`current[name] = pdata`) tanpa memvalidasi integritas field seperti nilai negatif pada `target_fps` atau penimpaan profil sistem.
- **Dampak Fisik:**
  Impor file yang korup dapat merusak `profiles.json` lokal.
- **Solusi:**
  Sanitasi seluruh nilai numerik dan cegah penimpaan destruktif terhadap konfigurasi default inti.

---

### 2.2 Domain B: AMD Adrenaline Compatibility

#### [CACAT-AMD-01] Hilangnya Executable Host AMD Adrenaline dari `PROTECTED_PROCESSES`
- **Komponen:** `core/optimizer.pyc` (`PROTECTED_PROCESSES`)
- **Akar Masalah:**
  Daftar proses yang dilindungi dari terminasi background belum menyertakan executable utama AMD Adrenaline:
  - `radeonsoftware.exe` (Antarmuka pengguna AMD Adrenaline)
  - `cnext.exe` (Host runtime Radeon Settings)
  - `amddvr.exe` (Layanan Radeon ReLive capture & replay)
- **Dampak Fisik:**
  Jika proses pembersihan background berjalan atau pengguna memasukkan target pembersihan yang agresif, software AMD Adrenaline tertutup, overlay Alt+R mati, dan buffer ReLive instant replay hilang.
- **Solusi:**
  Daftarkan `radeonsoftware.exe`, `cnext.exe`, dan `amddvr.exe` secara permanen ke dalam `PROTECTED_PROCESSES`.

---

#### [CACAT-AMD-02] Watchdog Resync Loop Akibat Dormant Driver FRTC di Level HKLM
- **Komponen:** `core/frtc_verifier.pyc` (`verify_frtc_sync`), `core/esports_tuning.pyc` (`AmdRegWatchdog`)
- **Akar Masalah:**
  `verify_frtc_sync()` mengecek `driver_max_fps` di registry HKLM driver grafis. Pada sesi non-Administrator, HKLM tidak dapat ditulis dan bernilai default `0`. Karena `driver_max_fps (0) != sokara_target (120)`, fungsi mengembalikan `in_sync = False` meskipun pada registry pengguna (`HKCU\Software\AMD\DVR`), konfigurasi sudah 100% tepat (`dvr_target_fps = 120`, `dvr_frtc_enabled = 1`). Hal ini memicu `AmdRegWatchdog` terbangun setiap 60 detik dan berulang kali memanggil `force_sync_frtc()`.
- **Dampak Fisik:**
  Siklus thrashing registry setiap 60 detik dan alarm anomali palsu di UI.
- **Solusi:**
  Harmonisasikan `verify_frtc_sync`: Jika konfigurasi HKCU sudah sinkron dan proses berjalan non-elevated atau driver HKLM berada pada nilai default dormant (0), nyatakan status sinkron (`in_sync = True`).

---

#### [CACAT-AMD-03] Potensi Driver Reset / TDR Timeout pada Transisi Cepat Profil
- **Komponen:** `core/anti_stutter.py`, `core/gpu_clock_lock.py`
- **Akar Masalah:**
  Perubahan beruntun pada clock floor GPU dan registry PowerPlay saat game sedang memuat shader dapat memicu TDR (Timeout Detection and Recovery) jika delay terlalu pendek.
- **Dampak Fisik:**
  Driver crash ("AMD driver timeout detected").
- **Solusi:**
  Pastikan `TdrDelay` dan `TdrDdiDelay` selalu terpasang di 8 detik (Windows 11) atau 4 detik (Windows 10) dengan debounce waktu minimal antar perubahan clock floor.

---

### 2.3 Domain C: Windows OS Compatibility & Stability

#### [CACAT-WIN-01] Normalisasi Path dan Working Directory dengan Spasi pada Peluncuran Subprocess
- **Komponen:** `ui/main_window.pyc` (`_orig_launch_boost`)
- **Akar Masalah:**
  Pada Windows, game sering diinstal di `C:\Program Files (x86)\...` atau `D:\Steam Library\...`. Jika direktori kerja `cwd` tidak dinormalisasi secara ketat menggunakan `os.path.normpath` atau file executable tidak dieksekusi dengan path absolut yang bersih, `subprocess.Popen` dapat melempar `FileNotFoundError` atau `OSError [WinError 2]`.
- **Dampak Fisik:**
  Game di direktori dengan spasi gagal diluncurkan.
- **Solusi:**
  Normalisasi seluruh path dengan `os.path.normpath` dan validasi keberadaan direktori sebelum diteruskan ke `Popen`.

---

#### [CACAT-WIN-02] Ketahanan Windows 11 EcoQoS (Power Throttling) pada Seluruh Thread Game
- **Komponen:** `core/anti_stutter.py`, `core/native_api.pyc`
- **Akar Masalah:**
  Pada Windows 11 versi 22H2/23H2/24H2, mekanisme EcoQoS secara agresif menandai thread game yang tidak berada di foreground aktif ke level efisiensi rendah, memicu stuttering saat game berpindah window.
- **Solusi:**
  Panggil `native_api.disable_process_power_throttling(pid)` secara menyeluruh pada saat launch maupun sentinel detection.

---

## 3. Matriks Rencana Implementasi

```mermaid
flowchart TD
    A["Audit Forensik Selesai"] --> B["Tahap 1: Hardening Profile Dashboard (Path Browse, Args Windows, Guard Root)"]
    B --> C["Tahap 2: Harmonisasi AMD Adrenaline (Proteksi Proses, Eliminasi Watchdog Loop)"]
    C --> D["Tahap 3: Windows Subprocess & EcoQoS Hardening"]
    D --> E["Tahap 4: Pengujian Dedicated Test Suite & Regresi 378+ Tests"]
    E --> F["Tahap 5: Kompilasi Binary Standalone Baru & Update ZIP Portabel"]
```
