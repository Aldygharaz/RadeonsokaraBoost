# Laporan Audit Forensik & Rekomendasi Perbaikan Logika — Sokara Boost Radeon
> Dokumen ini disusun khusus sebagai bahan analisis mendalam (*deep-dive technical handover*) bagi **Claude** (Claude Code / Anthropic AI) untuk memperbaiki sisa cacat logika, mencegah *edge cases*, dan meningkatkan efisiensi arsitektur aplikasi Boost Radeon.

---

## 1. Ringkasan Eksekutif

Aplikasi **Sokara Boost Radeon** adalah software optimasi gaming low-level untuk kombinasi hardware **AMD Ryzen 7 3700X** (Zen 2 Matisse 8C/16T Dual-CCX) dan **AMD Radeon RX 6700 XT** (RDNA 2 Navi 22) pada Windows 10/11.

Saat ini aplikasi berada dalam kondisi sangat stabil:
- **345 Unit Tests PASS (100% Green, 0 Failures, 0 Errors, 2 Skipped)**.
- Memory corruption & access violation 64-bit pada Precision Pacer Engine telah **tuntas diperbaiki**.
- Poka-Yoke Banner Judder & Flight Recorder error spam telah **dieliminasi**.
- Seluruh direktori kerja telah **dirapikan**.

Namun demikian, audit forensik menemukan **7 area cacat logika dan inkonsistensi arsitektur** yang dapat disempurnakan oleh Claude untuk mencapai tingkat kesempurnaan *god-tier*.

---

## 2. Matriks Prioritas Cacat Logika (Logic Defects Matrix)

| ID | Subsistem / Modul | Tingkat Keparahan | Deskripsi Masalah | Dampak Sistemik |
|---|---|---|---|---|
| **BUG-LOGIC-01** | `core/gpu_clock_governor.py` | **MEDIUM** | `FileNotFoundError` tidak ditangkap saat scan subkey adapter `0000`–`0015` | Membanjiri *Flight Recorder* dengan 14 log `WARN` setiap 5–10 detik |
| **BUG-LOGIC-02** | `core/audio_latency.py` | **HIGH** | `apply_wasapi_low_latency_audio()` mencoba menulis 7 HKLM keys tanpa cek Admin | Memicu 7x `REGISTRY_APPLY_FAILED` error log saat user non-admin main game |
| **BUG-LOGIC-03** | `core/hardware_present_engine.py` | **HIGH** | `apply_console_presentation_tuning()` menulis HKLM driver class tanpa cek Admin | `TurboSync` & `AntiLag` gagal senyap dan melempar `PermissionError` |
| **BUG-LOGIC-04** | `core/hardware_present_engine.py` | **MEDIUM** | Destructive overwrite pada `DirectXUserGlobalSettings` | Pengaturan DirectX custom pengguna ditimpa mentah-mentah (bukan di-merge) |
| **BUG-LOGIC-05** | `core/realtime_game_sentinel.py` | **MEDIUM** | `unified_restore_system_state` tidak memulihkan Frame Pacer & DirectFlip | Sisa flag pacer & `ConsoleCadenceLock` tertinggal di registry setelah game ditutup |
| **BUG-LOGIC-06** | `core/dxgi_hardware_sync.py` | **LOW-MEDIUM** | `_init_dxgi()` mengikat output display pertama tanpa cek monitor primer | Pada setup multi-monitor, VBlank bisa mengunci ke monitor 60Hz sekunder |
| **BUG-LOGIC-07** | `core/precision_pacer_engine.pyc` | **LOW** | JIT Pause Stub menggunakan `PAGE_EXECUTE_READWRITE` (0x40) tanpa W^X | Berpotensi memicu peringatan Exploit Protection / HVCI di Windows 11 24H2 |

---

## 3. Analisis Forensik Mendalam & Usulan Solusi Teknis

---

### [BUG-LOGIC-01] Unhandled `FileNotFoundError` pada Loop Adapter `gpu_clock_governor.py`

#### Gejala & Lokasi Kode
Berkas: [`core/gpu_clock_governor.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/gpu_clock_governor.py#L126-L216)
```python
def _apply_clock_floor_registry(min_mhz: int, min_mem_mhz: int, force: bool = False) -> tuple[list[str], bool]:
    base_path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    ...
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path, 0, winreg.KEY_READ) as k_base:
        for i in range(16):
            sub_name = f"{i:04d}"
            sub_path = f"{base_path}\\{sub_name}"
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub_path, 0, winreg.KEY_READ) as k_read:
                    ...
            except Exception as e:
                flight_recorder.record_event(
                    subsystem="GPU_GOVERNOR",
                    event_type="REGISTRY_PROBE_ERROR",
                    message=f"Error probing GPU registry subkey {sub_name}: {e}",
                    level="WARN",
                )
```

#### Analisis Forensik
Windows hanya mengalokasikan subkey yang aktif untuk kartu grafis yang terpasang (biasanya hanya `0000`). Subkey `0001` hingga `0015` tidak ada di registry. Pemanggilan `winreg.OpenKey` pada subkey yang tidak ada akan melempar `FileNotFoundError` (`[WinError 2] The system cannot find the file specified`).
Karena blok `except Exception` menangkap semua error tanpa memeriksa tipe exception, **setiap siklus watchdog mencatat belasan log peringatan palsu ke Flight Recorder**, mengotori audit trail sistem.

#### Solusi yang Diusulkan untuk Claude
Tangkap `FileNotFoundError` di awal blok exception dan lakukan `continue`:
```python
            except FileNotFoundError:
                continue
            except Exception as e:
                try:
                    from core import flight_recorder
                    flight_recorder.record_event(
                        subsystem="GPU_GOVERNOR",
                        event_type="REGISTRY_PROBE_ERROR",
                        message=f"Error probing GPU registry subkey {sub_name}: {e}",
                        level="WARN",
                    )
                except Exception:
                    pass
                continue
```

---

### [BUG-LOGIC-02 & 03] Unchecked HKLM Writes pada User Non-Admin

#### Gejala & Lokasi Kode
1. [`core/audio_latency.py:41-49`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/audio_latency.py#L41-L49) (`apply_wasapi_low_latency_audio`)
2. [`core/hardware_present_engine.py:246-255`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L246-L255) (`apply_console_presentation_tuning`)
3. [`core/gpu_clock_lock.py:48-72`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/gpu_clock_lock.py#L48-L72) (`apply_gpu_clock_floor_lock`)

#### Analisis Forensik
Ketika game terdeteksi oleh `RealtimeGameSentinel`, fungsi-fungsi ini dipanggil secara otomatis. Ketiga modul tersebut mencoba membuka `winreg.HKEY_LOCAL_MACHINE` dengan flag `KEY_SET_VALUE`.
Jika aplikasi dijalankan oleh pengguna biasa (Standard User, tanpa "Run as Administrator"):
- `safe_registry_apply` atau `winreg.OpenKey` langsung melempar `PermissionError: [WinError 5] Access is denied`.
- Pada `audio_latency.py`, ini memicu pencatatan 7 event `REGISTRY_APPLY_FAILED` berlevel `ERROR` di *Flight Recorder* setiap kali game dimulai.
- Pada `hardware_present_engine.py`, modifikasi `TurboSync` dan `AntiLag` diabaikan dengan exception.

#### Solusi yang Diusulkan untuk Claude
Bungkus penulisan HKLM dengan pengecekan hak akses `is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0`.
- Jika bukan admin: lewati penulisan HKLM secara senyap (*silent bypass*).
- Pada `audio_latency.py`: tetap jalankan `enforce_audio_sanctuary_cores()` (karena pinning CPU affinity untuk `audiodg.exe` / `rnnoise` berjalan di user-mode dan tidak butuh HKLM).
- Pola ini memastikan pengguna biasa tetap mendapatkan isolasi CPU Audio Sanctuary tanpa diteror oleh log error registry.

---

### [BUG-LOGIC-04] Destructive Overwrite pada `DirectXUserGlobalSettings`

#### Gejala & Lokasi Kode
Berkas: [`core/hardware_present_engine.py:215-217`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L215-L217) & [`L287-L302`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/hardware_present_engine.py#L287-L302)

```python
with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_SET_VALUE) as k:
    cfg = f"AutoHDREnable=0;VRROptimizeEnable=1;DirectFlipEnable=1;SwapEffectUpgradeEnable=1;AllowTearing={allow_tearing};MaxFrameLatency=1;ConsoleCadenceLock={target_fps};"
    winreg.SetValueEx(k, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, cfg)
```

#### Analisis Forensik
Modul `hardware_present_engine.py` memiliki dua pendekatan yang saling bertolak belakang:
1. Pada `apply_directflip_hardware_scanout` (baris 114–118): Membaca nilai asli -> menyimpan backup -> menggunakan `merge_key_value_string(orig_dx, updates)` agar key lain milik pengguna tetap terjaga.
2. Pada `apply_console_presentation_tuning` (baris 216–217): Menimpa nilai string secara total dengan template string kaku (`cfg = ...`). Pengaturan pengguna sebelumnya (misalnya `GpuPreference`, custom DirectFlip, atau parameter AutoHDR pengguna) langsung terhapus.
3. Pada `restore_console_presentation_tuning` (baris 299–300): Jika backup tidak ada, fungsi menulis string default hardcoded `cfg = "AutoHDREnable=0;..."`.

#### Solusi yang Diusulkan untuk Claude
Satukan logika dengan menggunakan `merge_key_value_string`:
```python
from core.registry_backup import merge_key_value_string
# Baca nilai saat ini
orig_dx = ""
try:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\DirectX\UserGpuPreferences", 0, winreg.KEY_READ) as k_r:
        orig_dx, _ = winreg.QueryValueEx(k_r, "DirectXUserGlobalSettings")
except Exception:
    orig_dx = ""

updates = {
    "AutoHDREnable": "0",
    "VRROptimizeEnable": "1",
    "DirectFlipEnable": "1",
    "SwapEffectUpgradeEnable": "1",
    "AllowTearing": str(allow_tearing),
    "MaxFrameLatency": "1",
    "ConsoleCadenceLock": str(target_fps),
}
merged_cfg = merge_key_value_string(orig_dx, updates)
winreg.SetValueEx(k, "DirectXUserGlobalSettings", 0, winreg.REG_SZ, merged_cfg)
```

---

### [BUG-LOGIC-05] Asimetri Pemulihan saat Game Ditutup (`unified_restore_system_state`)

#### Gejala & Lokasi Kode
Berkas: [`core/realtime_game_sentinel.py:198-230`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/realtime_game_sentinel.py#L198-L230)

#### Analisis Forensik
Ketika game terdeteksi aktif, `RealtimeGameSentinel` mengaktifkan:
1. `optimizer.isolate_background_processes_to_ccx1([pid])`
2. `gpu_clock_lock.apply_gpu_clock_floor_lock()`
3. `frame_pacer.apply_hot_pacing()`
4. `hardware_present_engine.enforce_process_directflip_preferences()`

Namun pada fungsi pemulihan `unified_restore_system_state` saat game ditutup:
- Background processes dipulihkan: YA (`restore_isolated_background_processes`)
- GPU clock dipulihkan: YA (`restore_gpu_clock_floor`)
- Affinity dilepas: YA (`release_affinity`)
- Services di-resume: YA (`resume_background_services`)
- **Frame Pacer & DirectFlip**: **TIDAK ADA PEMULIHAN**!

Akibatnya, setelah game ditutup, status pacer dan flag `ConsoleCadenceLock` di registry tetap tertinggal sampai user melakukan aksi manual atau restart aplikasi.

#### Solusi yang Diusulkan untuk Claude
Tambahkan pemulihan simetris di dalam `_do_restore()` pada `unified_restore_system_state`:
```python
# Step 5: restore presentation tuning and frame pacer cadence lock
try:
    from core import hardware_present_engine
    hardware_present_engine.restore_console_presentation_tuning()
except Exception:
    pass
```

---

### [BUG-LOGIC-06] Asumsi Single-Monitor pada `DxgiHardwareVBlankSync`

#### Gejala & Lokasi Kode
Berkas: [`core/dxgi_hardware_sync.py:111-135`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/dxgi_hardware_sync.py#L111-L135)

#### Analisis Forensik
Fungsi `_init_dxgi()` mengiterasi output kartu grafis (`EnumOutputs`) dan langsung mengikat instance ke output pertama yang lolos pengujian `wait_fn(p_out.value) == S_OK`:
```python
test_hr = wait_fn(p_out.value)
if test_hr == S_OK:
    self._p_adapter = p_adapt
    self._p_output = p_out
    self._wait_for_vblank_fn = wait_fn
    ...
    return True
```
Pada PC dengan multi-monitor:
- Jika monitor gaming utama (160Hz) berada di DisplayPort (Output 1) dan monitor chat/Discord (60Hz) berada di HDMI (Output 0), engine akan secara keliru mengunci VBlank ke Output 0 (60Hz).
- Pacing engine akan mengalami desync pulldown judder karena menghitung interval berdasarkan refresh rate monitor sekunder.

#### Solusi yang Diusulkan untuk Claude
Gunakan struktur `DXGI_OUTPUT_DESC` melalui `GetDesc` pada COM vtable untuk memeriksa apakah output tersebut merupakan monitor primer (`DesktopCoordinates.left == 0` dan `DesktopCoordinates.top == 0`), atau bandingkan nama display device dengan monitor primer Windows (`EnumDisplaySettings(None, ...)`).

---

### [BUG-LOGIC-07] Kepatuhan W^X (Write XOR Execute) pada JIT Pause Stub

#### Gejala & Lokasi Kode
Berkas: `core/precision_pacer_engine.pyc` & [`core/__init__.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/__init__.py)

#### Analisis Forensik
Alokasi memori untuk native x86 spinwait stub (`0xF3 0x90 0xC3` = `pause; ret`) saat ini menggunakan permission `PAGE_EXECUTE_READWRITE` (0x40).
Pada Windows 11 24H2 dengan fitur **HVCI (Memory Integrity)** atau **Arbitrary Code Guard (ACG)** aktif, halaman memori yang secara simultan memiliki hak Tulis dan Eksekusi (W+X) dapat memicu peringatan Defender atau dihentikan oleh kernel Exploit Protection.

#### Solusi yang Diusulkan untuk Claude
Terapkan pola aman W^X menggunakan `VirtualProtect`:
1. Alokasikan memori dengan `PAGE_READWRITE` (0x04).
2. Salin bytecode stub ke alamat memori via `ctypes.memmove`.
3. Panggil `kernel32.VirtualProtect(addr, size, PAGE_EXECUTE_READ (0x20), byref(old_protect))` untuk mencabut hak tulis dan memberikan hak eksekusi murni.

---

## 4. Panduan Eksekusi untuk Claude

Saat Claude mengerjakan repositori ini:

1. **Jalur Implementasi Utama**:
   - Jika mengubah modul source code terbuka (`.py`), lakukan edit langsung dengan mematuhi pattern yang ada.
   - Jika mengubah modul yang hanya memiliki bytecode (`.pyc`), lakukan monkey-patching di [`core/__init__.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/core/__init__.py) atau [`ui/__init__.py`](file:///c:/Users/RDZ/Documents/ProjectAPP/Boost%20Radeon/ui/__init__.py).
2. **Kewajiban Pengujian (Mandatory Test Pass)**:
   - Setiap perbaikan wajib menyertakan unit test baru di `tests/`.
   - Jalankan seluruh test suite dengan perintah:
     ```powershell
     python -X faulthandler tests/run_all_tests.py
     ```
   - **Baseline Wajib**: 345+ tests harus berstatus **OK (0 errors, 0 failures)**.
3. **Integritas Berkas**:
   - Dilarang keras menghapus file! Seluruh file usang wajib dipindahkan ke folder arsip (`docs/audit_history/` atau `logs/archive/`).
