# ARAHAN_STRUKTUR_FOLDER_KERJA.md

Untuk: Antigravity (eksekutor) dan Claude (auditor). Pemilik: Bos (Aldy).

Tujuan: folder `C:\Users\RDZ\Documents\ProjectAPP\Boost Radeon` rapi, mudah dicari, dan tidak ada lagi file audit yang tercecer di root. Aturan dasar tidak berubah:
- tanpa penghapusan file: semua dipindah (`Move-Item`), tidak ada `Remove-Item`/`del`/`rm`;
- file lama atau yang sudah digantikan masuk ke folder `old usang/`;
- build, runtime, dan tes harus tetap jalan persis seperti sebelumnya.

---

## 1. Kondisi sekarang (masalah yang ditemukan)

| Masalah | Bukti |
|---|---|
| Dokumen audit tersebar di empat tempat | Root (12 file `AUDIT_*`, `CLAUDE_BUG_HUNTING_DIRECTIVE.md`, `RINGKASAN_PEMBARUAN_TERBARU.md`), `Claude outputs/`, `docs/audit_history/`, `archive/audit_reports_history/` |
| Duplikat | `Claude outputs/` berisi salinan R10 dan R11 yang juga ada di root; `backups/RadeonBoost_GodTier_Backup_20261004_duplicate.rar` sama ukuran dengan aslinya (61,5 MB) |
| `.pyc` lama berdampingan dengan `.py` | Contoh: `core/gpu_clock_lock.py` + `core/gpu_clock_lock.pyc`, `ui/diagnosis_wizard.py` + `ui/diagnosis_wizard.pyc`. Python selalu memakai `.py` bila keduanya ada, jadi `.pyc` sebelahnya tidak terpakai dan membingungkan |
| Artefak tes di dalam source | `core/rtss_backup/`, `core/rtss_test_runtime/` (tes menulis ke `os.path.dirname(__file__)` bila `SOKARA_TEST_TEMP_ROOT` tidak diset) |
| Spec usang | `RadeonBoost_Setup.spec` merujuk `installer.py` dan `dist/RadeonBoost_Manual.exe`, yang tidak ada |
| `.gitignore` berbahaya bila nanti memakai git | `*.pyc` di-ignore, padahal banyak modul inti hanya ada sebagai `.pyc` (`frame_pacer.pyc`, `precision_pacer_engine.pyc`, `ui/main_window.pyc`, dll). Clone repo akan rusak |
| Tidak ada pelacak status temuan | Status R8-R16 hanya bisa dibaca dengan membuka belasan dokumen |

---

## 2. Struktur target

```
Boost Radeon/
├── main.py                       (entry app, JANGAN dipindah)
├── sokara_doctor.py              (wrapper CLI, dipakai run_diagnostic_doctor.bat)
├── RadeonBoost.spec              (build utama)
├── RadeonBoost.manifest
├── GUIDEBOOK.md                  (dibundel oleh spec: ('GUIDEBOOK.md', '.'))
├── README.md
├── CLAUDE.md
├── AGENTS.md
├── requirements.txt
├── .gitignore
├── Run_Boost_Radeon.bat          (tetap di root: dipakai teman, cari exe relatif %~dp0)
├── run_diagnostic_doctor.bat
├── run_health_check.bat
├── launcher.exe                  (tetap; fungsi perlu dicatat di README)
│
├── core/                         (kode inti, tanpa artefak tes)
├── ui/                           (kode UI)
├── tests/                        (tes)
├── assets/                       (ikon, gambar; dibundel)
├── bin/rtss/                     (runtime RTSS; dibundel)
│
├── docs/
│   ├── arsitektur/               (ARCHITECTURE.md, API_CONTRACT.md, DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md, SPESIFIKASI_DAN_FITUR_LENGKAP.md)
│   ├── pengguna/                 (CARA_PAKAI_UNTUK_TEMAN.md, PANDUAN_RINGKAS.txt)
│   ├── pengukuran/               (frame_pacer_ab_results.md + data mentah CSV/log per tanggal)
│   ├── ARAHAN_STRUKTUR_FOLDER_KERJA.md   (dokumen ini)
│   └── audit/
│       ├── STATUS_TEMUAN.md      (pelacak semua ID temuan; satu baris per ID)
│       ├── R00_pra-round/        (audit Claude sebelum penomoran round)
│       ├── R04/ ... R16/         (satu folder per round)
│       │   ├── R16_directive_<topik>.md          (arahan dari Bos/Antigravity ke Claude)
│       │   ├── R16_antigravity_report_<topik>.md (laporan implementasi Antigravity)
│       │   └── R16_claude_fix_<topik>.md         (temuan dan solusi dari Claude)
│       └── ringkasan/            (RINGKASAN_PEMBARUAN_*.md, berurutan tanggal)
│
├── backups/                      (backup asli saja, tanpa duplikat)
├── scratch/                      (kerja sementara; boleh berantakan; tidak dibundel)
├── logs/                         (log runtime saat jalan dari source)
├── build/  dist/                 (hasil build; jangan diedit manual)
│
└── old usang/
    ├── pyc_tergantikan/core/ dan /ui/   (.pyc yang sudah punya .py)
    ├── artefak_tes_core/                 (rtss_backup, rtss_test_runtime)
    ├── duplikat/                         (Claude outputs, rar duplikat)
    ├── spec_lama/                        (RadeonBoost_Setup.spec)
    └── arsip_lama/                       (isi archive/ lama: framepacer_pre_rtss, dll)
```

Alasan `old usang/` dipisah dari `docs/audit/`: dokumen audit lama masih jadi referensi riwayat keputusan, jadi tetap di `docs/audit/`. `old usang/` hanya untuk barang yang sudah tidak dipakai atau duplikat.

---

## 3. Pemetaan file (sumber -> tujuan)

### 3.1 Dokumen audit

| Sumber | Tujuan |
|---|---|
| `AUDIT_ROUND9_CLAUDE_FRAME_PACER_REPORT.md` | `docs/audit/R09/R09_antigravity_report_frame-pacer.md` |
| `AUDIT_FIX_ROUND9_FRAME_PACER_REVIEW.md` | `docs/audit/R09/R09_claude_fix_frame-pacer-review.md` |
| `AUDIT_ROUND10_CLAUDE_HARDENING_VERIFICATION.md` | `docs/audit/R10/R10_antigravity_report_hardening.md` |
| `AUDIT_FIX_ROUND10_VERIFICATION_RECHECK.md` | `docs/audit/R10/R10_claude_fix_verification-recheck.md` |
| `AUDIT_ROUND11_CLAUDE_DASHBOARD_VERIFICATION.md` | `docs/audit/R11/R11_antigravity_report_dashboard.md` |
| `AUDIT_FIX_ROUND11_DASHBOARD_FULLTHREAD.md` | `docs/audit/R11/R11_claude_fix_dashboard-fullthread.md` |
| `AUDIT_ROUND12_CLAUDE_STATIC_FPS_REPORT.md` | `docs/audit/R12/R12_antigravity_report_static-fps.md` |
| `AUDIT_FIX_ROUND12_STATIC_FPS_STABILITY.md` | `docs/audit/R12/R12_claude_fix_static-fps-stability.md` |
| `AUDIT_ROUND13_CLAUDE_TWEAKS_ROLLBACK_REPORT.md` | `docs/audit/R13/R13_antigravity_report_tweaks-rollback.md` |
| `AUDIT_ROUND14_CLAUDE_TWEAKS_ROLLBACK_REPORT.md` | `docs/audit/R14/R14_antigravity_report_tweaks-rollback.md` |
| `AUDIT_ROUND15_CLAUDE_SMART_DIAGNOSIS_REPORT.md` | `docs/audit/R15/R15_antigravity_report_smart-diagnosis.md` |
| `RINGKASAN_PEMBARUAN_TERBARU.md` | `docs/audit/ringkasan/2026-10-09_ringkasan_R13-R15.md` |
| `CLAUDE_BUG_HUNTING_DIRECTIVE.md` | `docs/audit/R16/R16_directive_bug-hunting.md` |
| `AUDIT_FIX_ROUND16_DIRECTIVE_HUNT.md` (baru) | `docs/audit/R16/R16_claude_fix_directive-hunt.md` |
| `docs/audit_history/AUDIT_FIX_ROUND4.md` | `docs/audit/R04/R04_claude_fix.md` |
| `docs/audit_history/AUDIT_FIX_ROUND5_CRASH_JITTER.md` | `docs/audit/R05/R05_claude_fix_crash-jitter.md` |
| `docs/audit_history/AUDIT_FIX_ROUND6_HARDENING.md` | `docs/audit/R06/R06_claude_fix_hardening.md` |
| `docs/audit_history/AUDIT_HANDOVER_ROUND6.md` | `docs/audit/R06/R06_antigravity_report_handover.md` |
| `archive/audit_reports_history/CLAUDE_RTSS_DUAL_PACER_AND_SYSTEM_AUDIT.md` | `docs/audit/R07/R07_directive_rtss-dual-pacer.md` |
| `archive/audit_reports_history/AUDIT_FIX_ROUND7_RTSS_DUAL_PACER.md` | `docs/audit/R07/R07_claude_fix_rtss-dual-pacer.md` |
| `archive/audit_reports_history/REPORT_AUDIT_ROUND7_FOR_CLAUDE.md` | `docs/audit/R08/R08_antigravity_report_round7.md` |
| `archive/audit_reports_history/AUDIT_FIX_ROUND8_RTSS_RECHECK.md` | `docs/audit/R08/R08_claude_fix_rtss-recheck.md` |
| `archive/audit_reports_history/CLAUDE_LOGIC_AUDIT_REPORT.md`, `CLAUDE_FRAMEPACER_STATIC_FPS_AUDIT.md`, `CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md`, `CLAUDE_DASHBOARD_STREAMING_FULLTHREAD_AUDIT.md`, `CLAUDE_DASHBOARD_AMD_WINDOWS_ROUND2_AUDIT.md` | `docs/audit/R00_pra-round/` (nama file dipertahankan) |

### 3.2 Dokumen lain

| Sumber | Tujuan |
|---|---|
| `docs/ARCHITECTURE.md`, `docs/API_CONTRACT.md`, `docs/DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md`, `SPESIFIKASI_DAN_FITUR_LENGKAP.md` | `docs/arsitektur/` |
| `CARA_PAKAI_UNTUK_TEMAN.md`, `PANDUAN_RINGKAS.txt` | `docs/pengguna/` |
| `docs/frame_pacer_ab_results.md` | `docs/pengukuran/` |

`GUIDEBOOK.md` tetap di root karena dibundel oleh `RadeonBoost.spec`. Bila ingin dipindah, ubah dulu baris `datas` di spec, lalu build ulang dan cek.

### 3.3 Ke `old usang/`

| Sumber | Tujuan |
|---|---|
| `Claude outputs/` (seluruh isi) | `old usang/duplikat/Claude outputs/` |
| `backups/RadeonBoost_GodTier_Backup_20261004_duplicate.rar` | `old usang/duplikat/` (bandingkan hash dulu, lihat langkah 4.3) |
| `core/rtss_backup/`, `core/rtss_test_runtime/` | `old usang/artefak_tes_core/` |
| `RadeonBoost_Setup.spec` | `old usang/spec_lama/` |
| `archive/framepacer_pre_rtss/` | `old usang/arsip_lama/framepacer_pre_rtss/` |
| `ui/mini_overlay_original.pyc` | `old usang/pyc_tergantikan/ui/` (tidak ada referensi di kode) |
| `.pyc` yang punya `.py` di folder yang sama (daftar 3.4) | `old usang/pyc_tergantikan/<core atau ui>/` |

### 3.4 `.pyc` yang sudah tergantikan oleh `.py` (aman dipindah setelah verifikasi langkah 4.2)

- **`core/`**: `__init__`, `affinity_arbiter`, `amd_sam_optimizer`, `anti_stutter`, `audio_latency`, `cstate_inhibitor`, `defender_control`, `dxgi_hardware_sync`, `dynamic_scheduler`, `fast_zero_paging`, `flight_recorder`, `game_art_fetcher`, `gpu_clock_governor`, `gpu_clock_lock`, `hardware_present_engine`, `io_priority_engine`, `msi_injector`, `network_traffic`, `realtime_game_sentinel`, `safe_exec`, `shader_primer`, `sound_feedback`, `streaming_zone_verifier`, `thermal_shield`, `timer_irq_lock`, `unreal_pipeline`.
- **`ui/`**: `__init__`, `core_visualizer`, `diagnosis_wizard`, `frametime_graph`, `lucide_icons`, `profile_config_dialog`, `toast`.

JANGAN memindah `.pyc` yang tidak punya `.py` (mis. `frame_pacer.pyc`, `precision_pacer_engine.pyc`, `optimizer.pyc`, `ui/main_window.pyc`, `ui/frame_pacer_widget.pyc`, `settings_store.pyc`). Itu kode yang masih dipakai.

---

## 4. Langkah eksekusi (PowerShell, dari root proyek)

1. **Snapshot sebelum mulai**: buat salinan zip seluruh folder ke `backups/pre_rapih_YYYYMMDD.zip` (ini menambah file, bukan menghapus).
2. **Verifikasi `.pyc` tergantikan**: untuk setiap modul di 3.4, jalankan
   ```powershell
   python -c "import importlib, sys; sys.path.insert(0,'.'); m=importlib.import_module('core.gpu_clock_lock'); print(m.__file__)"
   ```
   Hasil harus berakhiran `.py`. Lakukan untuk semua nama di daftar (buat skrip kecil `scratch/verify_py_origin.py` yang mengulang daftar dan gagal bila ada yang berakhiran `.pyc`).
3. **Duplikat rar**: `Get-FileHash` kedua file. Pindahkan hanya bila hash sama. Bila berbeda, jangan pindah; catat di laporan.
4. **Buat folder tujuan**: `New-Item -ItemType Directory -Force` untuk semua folder di bagian 2.
5. **Pindahkan**: `Move-Item -LiteralPath <sumber> -Destination <tujuan>` sesuai tabel 3.1-3.4. Pakai `-LiteralPath` karena ada spasi (`Claude outputs`, `old usang`).
6. **Perbaiki tes yang menulis ke source**: `tests/run_all_tests.py` menyetel `os.environ["SOKARA_TEST_TEMP_ROOT"] = tempfile.mkdtemp(prefix="sokara_test_")` sebelum menjalankan suite (R10-10).
7. **Perbarui referensi**: cari path lama di `CLAUDE.md`, `AGENTS.md`, `README.md`, `docs/**/*.md`, dan tes (mis. `Select-String -Path ... -Pattern "audit_history|Claude outputs|AUDIT_FIX_ROUND"`), lalu ubah ke path baru.
8. **Uji ulang**:
   - `python tests\run_all_tests.py` hijau, jumlah tes sama dengan sebelum dirapikan.
   - `python sokara_doctor.py --scan` tanpa kegagalan baru.
   - Build `pyinstaller RadeonBoost.spec` sukses, lalu jalankan `dist\RadeonBoost.exe` sekali.
9. **Laporan**: tulis daftar file yang dipindah (sumber, tujuan, hash untuk file > 1 MB) ke `docs/audit/R16/R16_antigravity_report_rapih-folder.md`.

---

## 5. Aturan ke depan (tambahkan ke `AGENTS.md` dan `CLAUDE.md`)

```markdown
## Aturan Folder Kerja
- Root hanya berisi: entry point, spec/manifest, README/CLAUDE/AGENTS/GUIDEBOOK, requirements, .gitignore, dan tiga file .bat. Jangan membuat file baru di root.
- Dokumen audit: docs/audit/R<NN>/R<NN>_<peran>_<jenis>_<topik>.md
  - peran: directive | antigravity | claude
  - jenis: report | fix | ringkasan
  - topik: kebab-case singkat (mis. frame-pacer, dashboard-fullthread)
- Setiap temuan baru dicatat di docs/audit/STATUS_TEMUAN.md:
  | ID | Judul | Risiko | Status (OPEN/FIXED-UNVERIFIED/VERIFIED/REJECTED) | Bukti (file:baris, tes, data) | Round ditutup |
- Data ukur mentah (CSV PresentMon, log HWiNFO) disimpan di docs/pengukuran/<YYYY-MM-DD>_<topik>/. Tabel di dokumen merujuk ke file ini.
- Barang usang/duplikat/digantikan: pindah ke "old usang/<kategori>/". Tidak ada penghapusan.
- Tes tidak boleh menulis ke core/ atau ui/. Gunakan SOKARA_TEST_TEMP_ROOT.
- scratch/ hanya untuk sementara (disassembly, skrip uji). Hasil yang dipakai dipindah ke docs/ atau tests/.
- Setelah membuat file .py dari .pyc, pindahkan .pyc lamanya ke "old usang/pyc_tergantikan/" setelah verifikasi asal modul.
```

---

## 6. Rekomendasi tambahan (opsional, keputusan Bos)

1. **Version control**: inisialisasi git di folder ini (`git init`, commit pertama setelah dirapikan). Backup `.rar` 61 MB per hari tidak lagi diperlukan untuk riwayat. Sebelum itu, ubah `.gitignore`:
   - hapus baris `*.pyc` (modul inti `.pyc`-only harus ikut tersimpan);
   - tambahkan `__pycache__/` (sudah ada), `old usang/`, `scratch/`, `logs/`, `build/`, `dist/`.
2. **Log runtime ke AppData**: log/diagnostic bundle dari app sebaiknya ditulis ke `%LOCALAPPDATA%\FPSBooster\logs`, bukan ke folder proyek, supaya folder kerja tidak membesar tiap kali app dijalankan dari source.
3. **`launcher.exe` (4,6 KB)**: catat fungsinya di README. Bila tidak dipakai, pindahkan ke `old usang/`.

---

## 7. Isi awal `docs/audit/STATUS_TEMUAN.md` (bisa disalin)

| ID | Judul | Risiko | Status | Catatan |
|---|---|---|---|---|
| R8-07 | Doctor memanggil fungsi tidak ada | HIGH | OPEN | Lihat R16-P2-04 |
| R10-04 | Efektivitas key FRTC belum dibuktikan | HIGH | OPEN | Uji V-1 R10 |
| R11-05 | Key PowerPlay multi-penulis, restore merusak | HIGH | SEBAGIAN | R16-P2-02, R16-P2-03 |
| R12-05 | Recovery balapan dengan sesi baru | HIGH | SEBAGIAN | R16-P3-05 |
| R12-08 | Hotkey Super Boost saat game | MEDIUM | REGRESI | R16-P3-01 (CRITICAL) |
| R16-P1-01 .. R16-P4-02 | Lihat R16_claude_fix_directive-hunt.md | - | OPEN | - |
| R10-01, R12-01, R12-03, R12-04, R12-07, R12-09 | Diperbaiki menurut kode | - | FIXED-UNVERIFIED | Belum diuji di mesin |


---

## 8. Addendum Pembersihan Folder Kerja Lanjutan (2026-12-02)

Menindaklanjuti audit kerapian direktori pasca Round 38, pemindahan lanjutan dilakukan dengan aturan Zero File Deletion (`old usang/2026-12-02/` & `logs/archive/`):

1. **Root Project (`Boost Radeon/`)**:
   - `.system_spec_cache.txt`, `launcher.exe` (hardcoded ke path lama, sesuai rekomendasi bagian 6.3), dan folder kosong `data/` dipindahkan ke `old usang/2026-12-02/root/`.
   - File aktif di root hanya `main.py`, `sokara_doctor.py`, `RadeonBoost.spec`, `RadeonBoost.manifest`, `requirements.txt`, `.gitignore`, `README.md`, `CLAUDE.md`, `AGENTS.md`, `GUIDEBOOK.md`, serta 3 script `.bat` (`Run_Boost_Radeon.bat`, `run_diagnostic_doctor.bat`, `run_health_check.bat`).
2. **Direktori `logs/` dan `scratch/`**:
   - 26 berkas diagnostik lama (`2026-10-08`) di `logs/` dipindahkan ke `logs/archive/`, menyisakan pasangan terbaru (`diagnostic_bundle_20261021_040423.json`, `diagnostic_report_20261021_040423.md`) agar `run_diagnostic_doctor.bat` tetap langsung menampilkan laporan terkini.
   - 17 script/folder sementara di `scratch/` (`build_artifacts`, `game_dumps`, `legacy_scripts`, `rtss_profiles_dev`, `screenshots`, `test_logs`, `archive_test_artifacts`, dan script `.py`/`.txt` lama) dipindahkan ke `old usang/2026-12-02/scratch/`, menyisakan `scratch/test_timing/` yang dipakai aktif oleh `tests/run_all_tests.py`.
3. **Konfigurasi `.gitignore` dan Dokumentasi Arsitektur**:
   - Memperbaiki prefix `\r` yang nyasar di `.gitignore` (`core/rtss_backup/`) serta mengabaikan `old usang/`, `scratch/`, `logs/`, dan `data/`.
   - Menyinkronkan `docs/arsitektur/` (`SPESIFIKASI_DAN_FITUR_LENGKAP.md`, `ARCHITECTURE.md`, `WORKFLOW.md`, `API_CONTRACT.md`), `README.md`, dan `CLAUDE.md` terhadap kondisi Round 38 (`123` file aplikasi: `55` `.py` + `68` `.pyc`, `122` modul tes + `5` harness, arsip versi lama disimpan di `old usang/2026-12-02/docs/arsitektur/`).
