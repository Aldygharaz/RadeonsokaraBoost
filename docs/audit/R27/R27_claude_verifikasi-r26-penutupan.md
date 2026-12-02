# R27 - Verifikasi R26 dan Penutupan Audit Kode

Penulis: Claude (auditor) | Pelaksana: Antigravity
Lokasi simpan: `docs/audit/R27/R27_claude_verifikasi-r26-penutupan.md`
Basis: kode setelah `docs/audit/R26/R26_antigravity_report_verifikasi-r25.md` (build `dist/RadeonBoost.exe` 2026-10-11 15:01), di-diff terhadap salinan sebelum R26.
Metode: diff `.py`, disassembly `.pyc`. Test suite TIDAK dijalankan oleh Claude; angka 692 PASS adalah klaim Antigravity.

---

## 1. Hasil Verifikasi R26

| Item | Status Claude | Catatan |
|---|---|---|
| R26-01 Poll di bawah `auto_skip` | [PASS] | Early-return hilang. Poll asli selalu jalan; konteks `auto_skip` kalau dedup cocok, `auto_start` kalau tidak atau kalau terjadi exception. `_sync_ui_elements` dihapus. Test mengecek poll asli terpanggil sekali dengan konteks yang benar |
| R26-02 `record_timer_locked(False)` | [PASS] | Ada scan statis atribut `session_journal` |
| R26-03 Cabang Mock dihapus | [PASS] | Ada test dengan widget Qt asli + scan `call_args` |
| R26-04 Syarat `called` | [PASS] | Reset kedua di Rollback sudah dihapus. Ada test negatif |
| R26-05 Tingkat risiko | [PASS] | R25-01 `[MEDIUM]`, R25-02 s/d R25-06 `[LOW]` |
| Build | [PASS] | `RadeonBoost.exe` 15:01, setelah semua perubahan kode (14:57) |

## 2. Perubahan yang TIDAK tercantum di laporan R26

Diff menemukan dua perubahan lain. Keduanya benar, tapi wajib dicatat di laporan:

1. **`core/__init__.py::_hardened_boost_target_game_process`** (sekitar baris 1676-1688). Ini perbaikan bug nyata. `game_profiles_master._boost_target_game_process(game_proc, affinity_cores)` dipanggil dengan `affinity_cores` POSISIONAL oleh `apply_competitive_esports_profile` dan `apply_aaa_cinematic_profile`. Wrapper lama menambah `kwargs["affinity_cores"]` saat aplikasi streaming jalan, sehingga muncul `TypeError: got multiple values for argument 'affinity_cores'`. Akibatnya preset Esports/AAA gagal setiap kali OBS atau aplikasi streaming lain terbuka. Versi baru mengganti argumen posisional. [PASS], tapi:
   - belum ada test regresi (tidak ada `_boost_target_game_process` di `tests/`);
   - tambahkan ke laporan dan STATUS_TEMUAN sebagai temuan Antigravity sendiri (misal `R26-AG-01 [MEDIUM]`).
2. **`ui/__init__.py::_hardened_on_global_afk_15m`**: inisialisasi `active_game_current` kalau belum ada. Atribut ini sudah dibuat di `MainWindow.__init__`, jadi perubahan ini hanya jaring pengaman. Aman, cukup dicatat.

## 3. Satu-satunya pekerjaan tersisa (tanpa ubah perilaku)

- [ ] Test regresi untuk poin 2.1:
  - Positif: streaming jalan, `_boost_target_game_process("game.exe", [0..15])` diteruskan ke fungsi asli dengan `affinity_cores == CCX0_GAME_CORES`, tanpa `TypeError`.
  - Negatif: streaming tidak jalan, argumen asli diteruskan apa adanya.
- [ ] Catat 2.1 dan 2.2 di laporan R26 dan STATUS_TEMUAN.
- [ ] Tidak perlu build ulang, karena hanya test dan dokumen yang berubah.

## 4. Status Akhir

| Indikator | R24 | R25 | R26 | R27 |
|---|---|---|---|---|
| Temuan CRITICAL / HIGH terbuka | 2 | 0 | 0 | 0 |
| Temuan MEDIUM terbuka | 4 | 1 | 1 | 0 |
| Crash baru di mesin | 2 jenis (FIXED) | 0 | 0 | 0 |

**Audit kode ditutup. Kode dibekukan.** Round berikutnya hanya dibuka kalau uji mesin Bos menemukan sesuatu. Dasarnya log dan screenshot, bukan baca kode lagi.

## 5. Uji mesin untuk Bos (build 15:01, sekitar 15 menit)

1. Toggle pacer ON/OFF: teks dan warna tombol berubah, tanpa simbol petir.
2. Set 117, jalankan game. Di halaman Frame Pacer, nama game dan badge muncul (bukan STANDBY). Angka FPS di halaman, mini widget, dan dashboard sama.
3. Quick Apply ke 100 saat main: overlay Adrenalin turun ke sekitar 100.
4. Game anti-cheat (Valorant/Apex) 3 menit, lalu keluar.
5. Setelah keluar game: label Standby, tray "MODE: NORMAL".
6. Preset Esports lalu Normal: GPU "DYNAMIC POWERPLAY", Timer "[15.6ms DEFAULT]".
7. **Buka OBS**, lalu pilih preset Esports. Preset harus selesai tanpa error (ini menguji poin 2.1).
8. Panel lipat di halaman Frame Pacer: ikon panah berganti saat diklik.
9. Exit lewat tray, lalu kirim `settings.json`, `session_journal.json`, `logs\crash.log`, `logs\fault.log`.
