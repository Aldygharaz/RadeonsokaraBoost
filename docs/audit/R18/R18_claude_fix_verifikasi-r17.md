# R18 - Claude Verifikasi R17 + Temuan Lanjutan

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R18/R18_claude_fix_verifikasi-r17.md`
Basis: kode setelah laporan `docs/audit/R17/R17_antigravity_report_round2-hunt.md` (build 2026-10-09 17:33)
Metode: baca langsung `.py` + disassembly `.pyc` (python3.11 `dis`). Test suite TIDAK dijalankan oleh Claude; angka 565 PASS adalah klaim Antigravity.

Aturan mutlak tetap berlaku: tanpa bcdedit, Zero Deletion, Zero Unicode Emoji, registry backup-verify-restore exact, core 14/15 Audio Sanctuary, affinity hanya lewat `core/affinity_arbiter.py`, subprocess hanya lewat `core/safe_exec.py`, setiap fix wajib regression test positif + negatif.

---

## 0. Hasil Verifikasi R17

| Item | Status Claude | Catatan singkat |
|---|---|---|
| R17-01 Mini HUD None | [PASS] dengan koreksi | Lihat R18-05: diagnosis awal Claude salah, tapi fix-nya tetap benar |
| R17-02 VRAM PDH | [PASS] | Counter `Dedicated Usage` asli, None kalau gagal. Sisa: belum filter LUID (R18-09) |
| R17-03 memory_policy | [PASS] | Key pid/nama dipisah, lock, grace 15 dtk, sentinel kirim pid asli. Sisa kecil: PID reuse (R18-06) |
| R17-04 PP_* dari sentinel | [FAIL] | Panggilan langsung dicabut, tapi jalur frame pacer `.pyc` masih menulis PP_* saat game mulai (R18-01) |
| R17-05 AC profile RTSS | [PASS sebagian] | Exe dinamis masuk; tapi profil dibuat setelah game sudah jalan, dan kunci `HookingLevel=0` belum dibuktikan (R18-07) |
| R17-06 STATUS_TEMUAN | [PASS] | 4 status sudah dipakai jujur. Perlu dibuka ulang beberapa baris (bagian 2) |
| R17-07 `_NullTemp` dihapus | [PASS] | Shim thread-local di `core/__init__.py` jalan karena `optimizer.pyc` memanggil `gpu_telemetry.sample_gpu_telemetry` lewat atribut modul |
| R17-08 Pilih dGPU, hapus 12272 | [PASS] | |
| R17-09 GUI tidak diblok | [PASS] | Sisa: blok WAL dibungkus `except: pass` (R18-10) |
| R17-10 Launch tanpa Popen elevated | [PASS] | Sisa label hardcode (R18-05) |
| R17-11 `.gitignore` | [PASS] | |

---

## 1. Temuan

### [R18-01] Frame pacer masih menulis PowerPlay `PP_*` saat game mulai dan selama sesi
- **Area**: GPU / AMD driver / Registry / Frame pacer
- **Lokasi Kode**:
  - `core/frame_pacer.pyc` -> `_apply_hot_pacing_locked` (offset bytecode sekitar 3034-3090): `from core.gpu_clock_governor import lock_gpu_clock_floor` lalu `lock_gpu_clock_floor(2000 if target_fps <= 120 else 1800, 2000, source="pacer")`, tanpa syarat.
  - Dipanggil dari `core/__init__.py::_hardened_apply_hot_pacing` (baris sekitar 609, `_orig_apply_hot_pacing(...)`). Komentar R16-P2-02 di baris 611 hanya menghapus panggilan TAMBAHAN di wrapper, bukan panggilan di dalam `.pyc`.
  - Dipicu otomatis oleh `core/realtime_game_sentinel.py:700` (`frame_pacer.apply_hot_pacing(...)` saat game terdeteksi, kalau `frame_pacer_enabled`).
  - `core/gpu_clock_governor.py::lock_gpu_clock_floor` menulis `PP_OverridePowerProfile`, `PP_SclkDeepSleepDisable`, `PP_MinGpuClockMHz`, `PP_MinGfxClkFreq`, `PP_MinMemClockMHz` (force=True), lalu `start_dpm_stability_monitor(15s)` yang MENULIS ULANG registry tiap 15 detik kalau Adrenaline mereset nilainya.
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Inti R16-P2-02 dan R17-04 belum tertutup: setiap game terdeteksi dengan pacer aktif, key PowerPlay tetap ditulis di tengah sesi, plus watchdog yang bisa "berebut" dengan Adrenaline tiap 15 detik.
  - `PP_MinMemClockMHz=2000` = memori RX 6700 XT dipaksa di clock maksimum. Kalau app crash sebelum restore, setelah reboot GPU idle tetap di clock memori penuh (panas dan daya idle naik) sampai WAL recovery jalan.
  - Klaim laporan "flag `gpu_clock_floor_mode = off`" tidak ada di kode: `grep` di seluruh `core/`, `ui/`, `main.py` tidak menemukan pembacaan setting itu (hanya ada di test).
- **Akar Masalah**: Fix sebelumnya memotong cabang di file `.py`, sementara panggilan sebenarnya ada di `.pyc` yang tidak disentuh. Test R17-04 hanya mem-patch `gpu_clock_lock.apply_gpu_clock_floor_lock`, bukan `gpu_clock_governor.lock_gpu_clock_floor`, jadi tidak menangkap jalur ini.
- **Rekomendasi Solusi Teknis**:
  1. Di `core/__init__.py` (sebelum `frame_pacer` dipakai), bungkus governor:
     ```python
     from . import gpu_clock_governor as _gov
     _orig_lock_floor = _gov.lock_gpu_clock_floor
     def _guarded_lock_floor(min_mhz=1800, min_mem_mhz=2000, source="pacer"):
         mode = settings_store.get_setting("gpu_clock_floor_mode", "off")
         if source == "pacer" or mode != "manual":
             flight_recorder.record_event("GPU_GOVERNOR", "CLOCK_FLOOR_SKIPPED",
                 f"Clock floor dilewati (source={source}, mode={mode})", level="INFO")
             return {"success": False, "skipped": True, "source": source, "mode": mode}
         return _orig_lock_floor(min_mhz, min_mem_mhz, source=source)
     _gov.lock_gpu_clock_floor = _guarded_lock_floor
     ```
     Karena `.pyc` melakukan `from core.gpu_clock_governor import lock_gpu_clock_floor` DI DALAM fungsi (saat dipanggil), patch atribut modul ini akan terbaca.
  2. `start_dpm_stability_monitor`: jangan pernah re-apply registry kalau `memory_policy.is_game_actively_running()` True; cukup catat event `CLOCK_FLOOR_DRIFT_DURING_GAME`.
  3. Implementasikan beneran `gpu_clock_floor_mode` (default `off`) dan baca di `gpu_clock_lock.apply_gpu_clock_floor_lock` juga. Tombol manual di dashboard / wizard harus menjelaskan "berlaku setelah restart driver/PC".
  4. Regression test:
     - Positif: panggil `frame_pacer.apply_hot_pacing(target_fps=117)` asli dengan `winreg` dan `registry_backup.safe_registry_apply` di-mock -> `safe_registry_apply` TIDAK terpanggil, `_DPM_MONITOR_RUNNING` tetap False.
     - Negatif: mode `manual` + `source="dashboard"` -> `safe_registry_apply` terpanggil, backup tercatat.
     - Negatif: watchdog dengan game aktif + nilai registry drift -> tidak ada tulisan registry.

### [R18-02] Gauge GPU di dashboard bisa error tiap tick kalau VRAM None
- **Area**: UI / Dashboard / Telemetri
- **Lokasi Kode**: `ui/__init__.py::_optimized_on_telemetry_updated` sekitar baris 897-915: `vram_used = data.get("vram_used_gb", 0.0)`, `vram_pct = data.get("vram_percent", 0.0)`, lalu `f"VRAM {vram_used:.1f}G ({vram_pct:.0f}%)"`.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Sejak R17-02, `vram_used_gb` = None kalau PDH gagal, dan `vram_percent` = None kalau total VRAM tidak terbaca dari `HardwareInformation.qwMemorySize` (walau PDH sukses). `.get(key, 0.0)` tidak menolong karena key ADA dengan nilai None.
  - Hasilnya `TypeError` tiap tick selama jendela utama tampil: gauge, label spec, core visualizer, Mini HUD, dan tooltip tray di bawahnya ikut tidak ter-update. Crash dump sekarang sudah di-rate-limit, jadi tidak banjir file, tapi dashboard "beku".
  - Ini pola bug yang sama dengan yang dicegah R17-01, cuma pindah tempat.
- **Akar Masalah**: Kontrak `float | None` baru diterapkan di Mini HUD, belum di semua konsumen.
- **Rekomendasi Solusi Teknis**:
  1. Helper tunggal di `ui/__init__.py`:
     ```python
     def _fmt(v, spec, na="N/A"):
         return format(v, spec) if isinstance(v, (int, float)) else na
     ```
     lalu `f"VRAM {_fmt(vram_used, '.1f')}G ({_fmt(vram_pct, '.0f')}%)"`, dan `secondary_value=vram_pct if isinstance(vram_pct,(int,float)) else 0.0`.
  2. Audit cepat: `grep` semua f-string `:.0f` / `:.1f` di `ui/__init__.py` dan `core/__init__.py` yang memakai `vram_*`, `gpu_temp*`, `cpu_temp*`; terapkan `_fmt`.
  3. Regression test:
     - Positif: `_optimized_on_telemetry_updated` dengan `vram_used_gb=None, vram_percent=None` -> tidak raise, label mengandung `N/A`.
     - Negatif: `vram_used_gb=4.5, vram_percent=37.0` -> label `VRAM 4.5G (37%)`.

### [R18-03] Auto-hide Mini HUD saat game (R12-03) ternyata tidak pernah jalan
- **Area**: UI / Overlay / DWM-MPO
- **Lokasi Kode**: `ui/__init__.py::_hardened_on_game_detected` baris 1572-1574 dan `_hardened_on_game_exited` baris 1646-1649 memakai `self.mini_overlay`. Atribut sebenarnya di `ui/main_window.pyc` adalah `self.mini_hud` (dibuat di `_toggle_mini_hud`, dipakai di `_on_telemetry_updated`). Tidak ada satu pun kode yang membuat atribut `mini_overlay`.
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - Mini HUD (jendela topmost) tetap di atas game walaupun `overlay_in_game_enabled=False`. Tujuan R12-03, yaitu menjaga game tetap bisa memakai jalur present langsung (independent flip / MPO) tanpa komposisi DWM, tidak tercapai.
  - Di jalur keluar game, HUD juga tidak pernah dikembalikan karena flag-nya tidak pernah diset.
- **Akar Masalah**: Salah nama atribut; `hasattr` membuat kesalahan ini diam-diam lolos.
- **Rekomendasi Solusi Teknis**:
  1. Ganti ke `self.mini_hud` (fallback cek `mini_overlay` boleh dipertahankan).
  2. Catat event `OVERLAY_AUTO_HIDDEN` / `OVERLAY_RESTORED` ke flight_recorder supaya bisa dibuktikan di log.
  3. Regression test:
     - Positif: MainWindow mock dengan `mini_hud.isVisible()=True` -> setelah `_on_game_detected`, `mini_hud.hide` terpanggil; setelah `_on_game_exited`, `mini_hud.show` terpanggil.
     - Negatif: `overlay_in_game_enabled=True` -> `hide` tidak terpanggil.
  4. Uji mesin: aktifkan Mini HUD, jalankan game, pastikan HUD hilang. Cek mode present lewat PresentMon (kolom `PresentMode`), simpan CSV di `docs/pengukuran/`.

### [R18-04] Beberapa test R17 tidak menguji apa-apa, dan ada yang menyentuh sistem asli
- **Area**: Test suite / proses audit
- **Lokasi Kode**: `tests/test_round17_claude_hunt.py`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**:
  - `test_r17_04_manual_trigger_allowed_positive` mem-patch `apply_gpu_clock_floor_lock`, lalu memanggil mock-nya sendiri dan mengecek mock terpanggil. Test ini selalu lulus apa pun isi kodenya.
  - Test yang sama memanggil `settings_store.set_setting("gpu_clock_floor_mode", "manual")` ke settings ASLI di mesin Bos dan tidak dikembalikan.
  - `test_r17_04_sentinel_game_start_no_gpu_lock_positive` memanggil `_apply_instant_game_lock(os.getpid())` asli. Kalau `frame_pacer_enabled=True` di settings mesin Bos, test ini menjalankan `apply_hot_pacing` sungguhan, yang lewat R18-01 bisa menulis key `PP_*` ke registry asli saat test.
  - `test_r17_02_vram_pdh_positive` lulus tanpa assert apa pun kalau PDH tidak tersedia.
  - Test memakai `shutil.rmtree(temp_dir)`. Ini bertentangan dengan aturan Zero Deletion dan klaim laporan "tidak ada berkas yang dihapus".
  - Akibatnya angka "565 PASS" memberi rasa aman palsu, persis seperti masalah label VERIFIED di R17-06.
- **Akar Masalah**: Test ditulis untuk memastikan lulus, bukan untuk bisa gagal kalau bug kembali.
- **Rekomendasi Solusi Teknis**:
  1. Aturan baru di `tests/`: setiap test yang menyentuh `settings_store`, `winreg`, `safe_exec`, atau `psutil.Process().nice/cpu_affinity` WAJIB memakai fixture isolasi (settings path ke folder temp, `winreg` di-mock). Tambah `tests/conftest_guard.py` yang gagal kalau `winreg.SetValueEx` asli terpanggil selama test.
  2. Tulis ulang `test_r17_04_*` sesuai R18-01 poin 4.
  3. `test_r17_02_vram_pdh_positive`: mock `pdh.PdhGetFormattedCounterArrayW` agar mengembalikan item 8_589_934_592 byte, assert `vram_used_mb == 8192.0`.
  4. Ganti `shutil.rmtree` dengan memindahkan folder temp ke `old usang/artefak_tes_core/` atau biarkan di `%TEMP%` dengan nama unik (pakai `tempfile.mkdtemp`, tidak dihapus).
  5. "Mutation check" sederhana untuk setiap item round ini: kembalikan sementara baris bug-nya, pastikan test-nya MERAH, lalu kembalikan fix. Catat hasilnya di laporan R18.

### [R18-05] Koreksi diagnosis R17-01 + label HUD yang masih hardcode
- **Area**: Dokumentasi audit / UI
- **Lokasi Kode**: `ui/mini_overlay.pyc::MiniHudOverlay.update_telemetry` (baris sumber 293-348), `ui/__init__.py::_safe_hud_update` baris 372, `ui/__init__.py` baris 158 dan 1613-1617.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Koreksi dari Claude: `update_telemetry` asli punya helper `_num(val, default)` yang mengubah None jadi default (`gpu_temp_c` -> 45.0). Jadi di R17-01 Mini HUD sebenarnya TIDAK crash. Bug aslinya adalah HUD menampilkan suhu palsu "45C". Fix Antigravity (tampil `N/A`) tetap benar, tapi judul baris R17-01 di STATUS_TEMUAN perlu dikoreksi supaya catatan sejarah akurat.
  - Label masih hardcode: `"GPU: RX 6700XT (...)"` di `_safe_hud_update`, `"CPU: Ryzen 7 3700X (... CCX0 Gaming Core)"` di `.pyc`, `"CCX0 DEDICATED (CORES 0-7)"` dari `profiles.DEFAULT_PROFILES` (bukan profil user), dan toast Force Re-pin "CCX0 & Cores 14-15". Bisa tidak sesuai kenyataan kalau affinity diputuskan dinamis oleh arbiter atau profil user berbeda.
  - `ui/__init__.py:988` memanggil `update_telemetry(data)` tanpa argumen `active_game`, padahal `.pyc` asli mengirim `self.active_game_current`. Badge game di HUD bisa selalu "DESKTOP DWM" kecuali `data` membawa `is_game_running`/`active_game_name`.
- **Akar Masalah**: Claude salah membaca jalur None di round sebelumnya; label UI tidak diturunkan dari sumber data.
- **Rekomendasi Solusi Teknis**:
  1. Ubah judul R17-01 di STATUS_TEMUAN menjadi "Mini HUD menampilkan suhu GPU palsu 45C saat sensor None" dan beri catatan koreksi.
  2. `_safe_hud_update`: nama GPU dari `data["gpu_name"]` (disingkat, buang "AMD "), teks CPU dari `cpu_name` + ringkasan dari `affinity_arbiter` (fungsi status yang sudah ada, kalau tidak ada buat getter read-only).
  3. Baris 988: `self.mini_hud.update_telemetry(data, getattr(self, "active_game_current", ""))` dan sesuaikan signature wrapper `_safe_hud_update(self, data, active_game="")`.
  4. Regression test: payload `gpu_name="AMD Radeon RX 7800 XT"` -> label mengandung `RX 7800 XT`; dengan `active_game="valorant"` -> badge bukan `DESKTOP DWM`.

### [R18-06] `memory_policy`: PID bisa dipakai ulang Windows
- **Area**: Memory policy
- **Lokasi Kode**: `core/memory_policy.py::is_game_actively_running` (cek `psutil.pid_exists` saja); `_get_running_process_names()` dipanggil sambil memegang `_POLICY_LOCK`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Kalau game mati tanpa event exit dan PID-nya dipakai proses lain, status "game aktif" bisa bertahan. Peluangnya kecil, tapi akibatnya sama dengan bug R17-03. `process_iter` di bawah lock (puluhan sampai ratusan ms) bisa menahan GUI thread yang memanggil `mark_game_active` bersamaan.
- **Akar Masalah**: Identitas proses hanya PID, tanpa waktu buat proses.
- **Rekomendasi Solusi Teknis**:
  1. Simpan `(name, create_time)` per PID; valid hanya kalau `psutil.Process(pid).create_time()` sama (toleransi 0,5 dtk) dan nama sama.
  2. Ambil snapshot nama proses di luar `_POLICY_LOCK`, baru kunci untuk evaluasi.
  3. Regression test: mock PID hidup tapi `create_time` beda -> False dan entri dibuang; PID cocok -> True.

### [R18-07] Profil AC RTSS dibuat terlambat dan kuncinya belum terbukti
- **Area**: Frame pacer / RTSS / Anti-cheat
- **Lokasi Kode**: `core/pacer_backend.py` baris 274-279 (`ensure_ac_exclusion_profiles(extra_executables=[game_exe])`), `core/rtss_pacer_engine.py::ensure_ac_exclusion_profiles` baris 904-960.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - Profil dinamis dibuat saat pacer merouting, yaitu setelah proses game sudah berjalan. RTSS meng-hook saat proses dibuat, jadi untuk game AC yang baru pertama kali terdeteksi lewat regex, sesi pertama tetap ter-hook. Profil baru efektif di peluncuran berikutnya.
  - Klaim "`HookingLevel=0` adalah representasi resmi RTSS untuk Application detection level: None" belum ada buktinya. Langkah perbandingan dengan profil buatan UI RTSS (R17-05 poin 2) tidak dikerjakan.
  - `ac_policy.is_anti_cheat_protected(game_exe)` hanya bisa memakai marker direktori kalau `game_exe` path absolut; perlu dipastikan pacer_backend menerima path penuh, bukan cuma nama exe.
- **Akar Masalah**: Titik pemanggilan dipilih di tempat yang mudah, bukan sebelum game diluncurkan.
- **Rekomendasi Solusi Teknis**:
  1. Panggil `ensure_ac_exclusion_profiles` juga (a) saat profil game disimpan/di-scan di Library, dan (b) di `_polling_launch_and_boost` sebelum `os.startfile` / `ShellExecute`, dengan path exe lengkap.
  2. Kirim `p.exe()` (path penuh) dari sentinel ke pacer_backend agar marker direktori berfungsi.
  3. Bukti mesin: buat profil manual di RTSS untuk satu exe dengan detection level None, salin isi `.cfg`-nya ke `docs/pengukuran/rtss_profile_reference.cfg`, lalu sesuaikan `patch_profile_file`. Jalankan game EAC: `tasklist /m RTSSHooks64.dll` tidak boleh menampilkan proses game.
  4. Regression test: launch handler dengan profil AC -> `ensure_ac_exclusion_profiles` terpanggil SEBELUM `os.startfile`.

### [R18-08] Rotasi crash dump hanya kosmetik
- **Area**: Logging / disk
- **Lokasi Kode**: `main.py::dump_blackbox_crash` baris 165-180.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: File tertua di-rename ke `.bak`, tapi `.bak` tidak pernah dibatasi, jadi total file tetap tumbuh tanpa batas. Nama file hanya sampai detik (`%Y%m%d_%H%M%S`); dua exception berbeda di detik yang sama saling menimpa (`open(..., "w")`), satu dump hilang.
- **Akar Masalah**: Rotasi diimplementasikan sebagai rename satu langkah, bukan ring berslot.
- **Rekomendasi Solusi Teknis**:
  1. Pakai nama unik: `blackbox_crash_{ts}_{ms:03d}_{hash(sig)&0xffff:04x}.json`.
  2. Kalau jumlah dump > 10, pindahkan yang tertua ke `logs/arsip_crash/` dengan `os.replace` (tidak dihapus, tidak menimpa). Tampilkan ukuran folder arsip di menu Diagnostics supaya Bos bisa bersihkan sendiri.
  3. Regression test: dua exception berbeda dalam detik yang sama -> 2 file; 12 dump -> 10 di `logs/`, 2 di `logs/arsip_crash/`.

### [R18-09] Angka GPU% dan VRAM belum difilter per adapter
- **Area**: Telemetri GPU
- **Lokasi Kode**: `core/gpu_telemetry.py::NativeGpuSampler.sample` baris 145-203.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**:
  - GPU% = nilai MAKSIMUM satu instance `engtype_3D`. Instance PDH itu per proses per engine, jadi kalau game + browser + Discord sama-sama pakai 3D, angkanya lebih rendah dari Task Manager (yang menjumlah per engine lintas proses).
  - VRAM = maksimum lintas adapter, tanpa filter LUID. Di mesin Bos (satu GPU) aman; di PC dengan iGPU bisa salah adapter.
- **Akar Masalah**: Nama instance PDH (`pid_X_luid_0x..._phys_0_eng_N_engtype_3D`) tidak di-parse.
- **Rekomendasi Solusi Teknis**:
  1. Parse `szName`, kelompokkan per `(luid, eng_N)`, jumlahkan antar proses, lalu ambil maksimum antar engine, dibatasi 100.
  2. Simpan LUID adapter terpilih (dari R17-08) dan pakai sebagai filter untuk counter 3D dan VRAM.
  3. Regression test: dua instance proses berbeda di engine yang sama 30% + 25% -> 55%; instance dari LUID iGPU diabaikan.

### [R18-10] Penulisan WAL sebelum clock lock bisa gagal diam-diam
- **Area**: Registry safety / WAL
- **Lokasi Kode**: `core/gpu_clock_lock.py::apply_gpu_clock_floor_lock` baris 34-57: blok `session_journal.prepare_pending_gpu_lock()` dibungkus `try: ... except Exception: pass`.
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Kalau `session_journal` melempar exception (bukan return False), registry PP_* tetap ditulis tanpa catatan WAL. Kalau app crash setelahnya, recovery tidak tahu harus mengembalikan apa.
- **Akar Masalah**: Pola `except: pass` yang terlalu lebar menelan kegagalan yang seharusnya membatalkan operasi.
- **Rekomendasi Solusi Teknis**:
  1. Exception di blok WAL -> `return {"success": False, "message": "WAL error; GPU lock dibatalkan"}` + flight_recorder level ERROR.
  2. Regression test: mock `prepare_pending_gpu_lock` raise -> `safe_registry_apply` tidak terpanggil.

---

## 2. Koreksi `STATUS_TEMUAN.md`

- `R16-P2-02` -> `OPEN` (lihat R18-01; bukti test lama hanya menguji `frametime_smoother.py`).
- `R17-04` -> `OPEN` (lihat R18-01).
- `R17-01` -> judul diganti sesuai R18-05, status tetap `FIXED-UNIT`.
- Tambah baris `R12-03` -> `OPEN` (lihat R18-03).
- Tambah `R18-01` s/d `R18-10` dengan status `OPEN`.
- Belum ada satu pun `VERIFIED-MACHINE`. Itu wajar, tapi jangan ada klaim "terbukti" di laporan sebelum file bukti ada di `docs/pengukuran/`.

## 3. Checklist untuk Antigravity

- [ ] R18-01 Guard `lock_gpu_clock_floor` untuk source pacer, watchdog tidak menulis saat game aktif, `gpu_clock_floor_mode` benar-benar dibaca
- [ ] R18-02 Format aman untuk semua nilai `float | None` di dashboard
- [ ] R18-03 Auto-hide memakai `self.mini_hud`
- [ ] R18-04 Perbaiki test tautologis, isolasi settings/registry di test, tanpa `rmtree`
- [ ] R18-05 Koreksi judul R17-01, label HUD dari data, kirim `active_game`
- [ ] R18-06 PID + create_time
- [ ] R18-07 Profil AC dibuat sebelum launch + bukti kunci profil RTSS
- [ ] R18-08 Nama dump unik + arsip, bukan `.bak` tanpa batas
- [ ] R18-09 Agregasi PDH per LUID/engine
- [ ] R18-10 WAL error membatalkan GPU lock
- [ ] Update `STATUS_TEMUAN.md` sesuai bagian 2
- [ ] Mutation check per item (test harus merah saat bug dikembalikan), hasil dicatat
- [ ] `python tests/run_all_tests.py` hijau, build ulang `dist/` setelah semua item selesai
- [ ] Laporan: `docs/audit/R18/R18_antigravity_report_verifikasi-r17.md`, tanpa emoji

## 4. Uji mesin untuk Bos (5-10 menit)

1. Nyalakan frame pacer, jalankan game, lalu buka `regedit` di `HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000` (atau nomor folder yang `DriverDesc`-nya Radeon). Setelah R18-01 selesai, nilai `PP_MinGfxClkFreq` / `PP_MinMemClockMHz` TIDAK boleh muncul atau berubah.
2. Nyalakan Mini HUD, jalankan game: HUD harus hilang sendiri, dan muncul lagi setelah game ditutup.
3. Buka dashboard 2 menit: angka VRAM muncul (bukan N/A) dan mendekati angka di overlay Adrenaline; folder `%APPDATA%\FPSBooster\logs` tidak bertambah file `blackbox_crash_*`.
