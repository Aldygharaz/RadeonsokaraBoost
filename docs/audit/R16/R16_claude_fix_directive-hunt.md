# AUDIT_FIX_ROUND16_DIRECTIVE_HUNT.md

Untuk: Antigravity. Dari: Claude.

Dasar dokumen ini:
- `CLAUDE_BUG_HUNTING_DIRECTIVE.md` (prioritas P1-P4 dan format laporan);
- `RINGKASAN_PEMBARUAN_TERBARU.md` (klaim Round 13-15);
- kode yang ada di folder per 9 Okt 2026 siang.

File yang dibaca langsung:
- `core/__init__.py` (227 KB), `ui/__init__.py`, `ui/diagnosis_wizard.py`, `core/sokara_doctor.py`
- `core/memory_policy.py`, `core/pacer_backend.py`, `core/registry_backup.py`, `core/gpu_clock_governor.py`, `core/gpu_clock_lock.py`
- `core/session_journal.py`, `core/rtss_pacer_engine.py`, `core/safe_exec.py`, `main.py`

Lewat disassembly: `core/gpu_telemetry.pyc`, `core/frametime_smoother.pyc`, `core/frame_pacer.pyc`, `ui/main_window.pyc`.

Batasan: saya hanya membaca kode. Tidak ada yang saya jalankan, termasuk test suite (klaim 528/528 belum saya verifikasi). Tag risiko mengikuti directive: `[CRITICAL]`, `[HIGH]`, `[MEDIUM]`, `[LOW]`.

Aturan tetap: tanpa emoji, tanpa penghapusan file (`os.replace`/pindah), registry read -> backup -> verify -> write, restore persis, tes positif + negatif per fix.

---

## 0. Ringkasan

| Kode | Judul | Risiko |
|---|---|---|
| R16-P3-01 | Super Boost saat game aktif menjalankan ~31 tweak driver/kernel di latar belakang | [CRITICAL] |
| R16-P2-01 | RTSS tetap hidup dan menyuntik game anti-cheat walau engine dialihkan ke AMD | [CRITICAL] |
| R16-P1-01 | Suhu GPU di dashboard dikarang (`42 + load*0.32`) | [HIGH] |
| R16-P2-02 | Key PowerPlay dan clock floor tetap ditulis tiap apply pacing, di tengah game | [HIGH] |
| R16-P2-03 | Wrapper smoothness stack: patch global `winreg.SetValueEx`, snapshot tidak lengkap | [HIGH] |
| R16-P3-02 | Wizard "Safe Mode" menandai tweak sukses tanpa menjalankannya | [HIGH] |
| R16-P2-04 | Cek dual-limiter Doctor masih memanggil fungsi yang tidak ada (R8-07) | [HIGH] |
| R16-P1-02 | Celah guard purge RAM: per-perintah RAMMap, native purge, trim per-PID | [MEDIUM] |
| R16-P3-03 | Rollback wizard di GUI thread; dua worker bisa jalan bersamaan | [MEDIUM] |
| R16-P3-04 | Worker wizard bisa dihancurkan saat masih jalan (crash saat keluar) | [MEDIUM] |
| R16-P3-05 | Gerbang `wait_for_recovery_done` tidak pernah dipanggil; merge journal tidak lengkap | [MEDIUM] |
| R16-P1-03 | Sampler GPU via PDH wildcard: angka bisa salah, tanpa lock, nama GPU hard-code | [MEDIUM] |
| R16-P4-01 | Game dari Library dijalankan dengan hak Administrator | [MEDIUM] |
| R16-P1-04 | Amplifikasi tulis settings: setiap `set_setting` menulis ulang JSON + fsync | [MEDIUM] |
| R16-P3-06 | Status HPET/timer di wizard selalu "OPTIMAL" | [LOW] |
| R16-P3-07 | Backup registry disimpan dengan 3 alias; restore hanya membersihkan satu | [LOW] |
| R16-P4-02 | `safe_exec` decode teks strict, error decode menyamar sebagai kegagalan perintah | [LOW] |
| R16-P2-05 | Nama key FRTC di directive vs kode | [LOW] (catatan) |

---

## 1. Temuan

### [R16-P3-01] Super Boost saat game aktif menjalankan seluruh tweak driver/kernel
- **Area**: Tweaks & Rollback / Dashboard
- **Lokasi Kode**: `ui/__init__.py` blok "12. Round 12 ...", fungsi `_hardened_on_run_super_boost` (sekitar baris 1580-1620)
- **Tingkat Risiko**: [CRITICAL]
- **Dampak Potensial**:
  - Penulisan registry driver AMD, interrupt GPU, ULPS, TDR, flip queue, MMCSS, network stack, dan paging executive di tengah rendering 3D.
  - Kandidat langsung untuk TDR `amdkmdag.sys`, putus jaringan sesaat, dan stutter.
  - Bisa dipicu satu tombol global Ctrl+Shift+F12.
- **Akar Masalah**: Rekomendasi R12-08 adalah "tanpa UI modal atau ditolak saat game aktif". Implementasinya justru menjalankan `BoostWorker` dengan daftar 31 key (`gpu_irq_pinning`, `amd_deep_driver`, `gpu_interrupt`, `amd_ulps`, `gpu_tdr_shield`, `flipqueue`, `mmcss_tuning`, `cstate_inhibitor`, `dxgi_iflip`, `usb_polling`, `paging_executive`, `tcp_nodelay`, `dscp_qos`, dan seterusnya) diam-diam di latar belakang, memakai profil "Generic / Global Boost". Ini juga bertentangan dengan klaim ringkasan "Game-Running Guard terhadap AMD Driver TDR".
- **Rekomendasi Solusi Teknis**:
  ```python
  def _hardened_on_run_super_boost(self):
      if memory_policy.is_game_actively_running():
          if getattr(self, "toast", None):
              self.toast.show_message(
                  "Super Boost hanya bisa dijalankan sebelum game dimulai.",
                  color="#F59E0B")
          flight_recorder.record_event("BOOST", "SUPER_BOOST_REFUSED_GAME_ACTIVE",
                                       "Super Boost ditolak: game aktif", level="INFO")
          return
      return _orig_on_run_super_boost(self)
  ```
  Bila tetap ingin ada aksi saat game: hanya whitelist operasi per-proses non-driver (prioritas/I/O PID game, dengan cek `ac_policy`). Tidak boleh ada registry driver, interrupt, network, atau power. Tes negatif: game aktif (mock) -> `BoostWorker` tidak dibuat.

### [R16-P2-01] RTSS tetap hidup dan menyuntik game anti-cheat
- **Area**: Frame Pacer
- **Lokasi Kode**: `core/pacer_backend.py::apply`, cabang `MODE B: AMD DRIVER FRTC`; `core/rtss_pacer_engine.py::stop_rtss` (guard `STOP_REFUSED_ACTIVE_GAME`)
- **Tingkat Risiko**: [CRITICAL]
- **Dampak Potensial**: Game ber-anti-cheat kernel yang dialihkan ke engine `amd` tetap disuntik `RTSSHooks64.dll`, sehingga seluruh kebijakan anti-cheat (R7-R8) tidak efektif. Risiko kick/ban/crash tergantung anti-cheat-nya.
- **Akar Masalah**:
  - Untuk engine `amd`, router hanya memanggil `rtss_pacer_engine.release_limit()` (Limit=0). Proses `RTSS.exe` milik Sokara yang sudah berjalan (dari sesi/game sebelumnya) tidak dihentikan.
  - `stop_rtss` menolak berhenti selama game aktif.
  - RTSS menyuntik saat proses game dibuat (profil Global `EnableHooking=1`), sebelum sentinel Sokara sempat mendeteksi game. Jadi menghentikan RTSS setelah deteksi pun sudah terlambat untuk proses itu.
- **Rekomendasi Solusi Teknis**:
  1. Saat provisioning, buat profil per-exe untuk setiap exe di `ac_policy` (`Profiles\<exe>.cfg`) berisi `[Hooking]` `EnableHooking=0`. Verifikasi di mesin bahwa RTSS 7.3.x menghormati `EnableHooking` per profil (V-2). Bila tidak, gunakan mekanisme exclusion yang memang didukung RTSS.
  2. RTSS tidak resident: jalankan hanya saat game non-AC terdeteksi, hentikan saat game itu keluar dan tidak ada game lain.
  3. Doctor: bila `RTSS.exe` milik Sokara hidup dan game ber-AC berjalan, laporkan `[CRITICAL]`.
  4. Tes: engine `amd` + RTSS owned hidup -> router menjadwalkan stop setelah game keluar, dan profil AC berisi `EnableHooking=0` (negatif: gagal bila profil tidak dibuat).

### [R16-P1-01] Suhu GPU di dashboard dikarang
- **Area**: Dashboard & Telemetry
- **Lokasi Kode**: `core/gpu_telemetry.pyc` -> `sample_gpu_telemetry` (baris sumber 226-228): `gpu_temp_c = round(42.0 + (gpu_percent / 100.0) * 32.0, 1)`
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Gauge suhu dan `thermal_shield` menampilkan angka buatan (selalu 42-74°C). GPU yang benar-benar panas (kipas mati, debu) tidak pernah memicu peringatan.
  - Doctor dan laporan apa pun yang memakai angka ini ikut salah.
- **Akar Masalah**: Tidak ada pembacaan sensor. Nilai dihitung dari utilisasi.
- **Rekomendasi Solusi Teknis**:
  - Baca sensor nyata: ADLX (`IADLXGPUMetrics::GPUTemperature` / `GPUHotspotTemperature`) atau ADL Overdrive8 lewat ctypes (verifikasi antarmuka terhadap SDK). Bila tidak tersedia: `gpu_temp_c = None` dan UI menampilkan "N/A".
  - Wrapper sementara di `core/__init__.py`: set `gpu_temp_c = None` setelah `sample_gpu_telemetry`.
  - Tes: tidak ada nilai suhu yang diturunkan dari `gpu_percent`.

### [R16-P2-02] Key PowerPlay/clock floor tetap ditulis tiap apply pacing, di tengah game
- **Area**: Frame Pacer / Tweaks
- **Lokasi Kode**: `core/__init__.py::_hardened_apply_hot_pacing` (memanggil `gpu_clock_lock.apply_gpu_clock_floor_lock(source="pacer")` setiap apply); `core/__init__.py` blok "15.5 CACAT-TR2-05"; `core/gpu_clock_lock.py` (tidak berubah sejak R11)
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - `PP_DisablePowerGating`, `PP_DisableD3Cold`, `PP_SclkDeepSleepDisable`, `PP_MinGfxClkFreq`, dan `PP_Min*` ditulis ke class key GPU saat game berjalan. Nilai ini dibaca saat driver mulai, jadi efek live-nya diragukan, tapi tertinggal untuk boot berikutnya bila crash (R12-06).
  - Wrapper menukar `core.registry_backup.safe_registry_apply` secara global selama panggilan.
- **Akar Masalah**: Wrapper `_hardened_gpu_lock_apply` mengganti atribut modul global lalu mengembalikannya di `finally`. Dua thread yang memanggil bersamaan (sentinel + jalur UI pacing) bisa saling menyimpan versi filter sebagai "asli". Akibatnya filter terpasang permanen, dan panggilan `safe_registry_apply` modul lain selama jendela itu ikut tersaring.
- **Rekomendasi Solusi Teknis**:
  1. Jangan menukar fungsi global. Ubah `gpu_clock_lock.py` (sudah .py) supaya daftar key-nya sendiri tidak memuat key yang diblok, atau terima parameter `skip_keys`.
  2. Keluarkan `apply_gpu_clock_floor_lock` dari `_hardened_apply_hot_pacing` dan dari jalur sentinel. Jadikan tweak manual "berlaku setelah restart driver", default OFF (lanjutan R11-05).
  3. Tes: dua thread memanggil apply bersamaan -> `core.registry_backup.safe_registry_apply` setelahnya identik dengan fungsi asli (negatif wajib).

### [R16-P2-03] Wrapper ultra smoothness stack tidak aman dan snapshot tidak lengkap
- **Area**: Frame Pacer / Tweaks
- **Lokasi Kode**: `core/__init__.py` sekitar 3905-3990 (`_hardened_smoother_apply` / `_hardened_smoother_restore`); `core/frametime_smoother.pyc::apply_ultra_smoothness_stack`
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**: Value registry yatim (tidak pernah dipulihkan), restore menimpa nilai asli, dan risiko race pada penulisan registry di thread lain.
- **Akar Masalah**:
  1. `winreg.SetValueEx` diganti global (seluruh proses) selama apply. Masalah race-nya sama dengan R16-P2-02.
  2. Fungsi asli juga menulis `Memory Management\DisablePagingExecutive`, `Memory Management\LargeSystemCache`, dan `HKCU\Software\Microsoft\Windows\DWM\OverlayTestMode` (terlihat dari konstanta .pyc). Ketiganya tidak ada di daftar snapshot/restore.
  3. Nilai balik `snapshot_registry_value` (False = fail-closed) diabaikan; apply tetap jalan.
  4. Penulis ketiga untuk `PP_DisablePowerGating` / `PP_DisableD3Cold` dengan namespace backup sendiri (`backup_smoother_gpu_*`). Bila gpu_clock_lock sudah menulis lebih dulu, smoother mem-backup nilai milik Sokara, dan restore smoother mengembalikan nilai Sokara (kelas bug yang sama dengan R11-05).
  5. `LargeSystemCache=1` di desktop mengutamakan cache file di atas working set proses, sehingga paging game bisa bertambah [BELUM DIUKUR].
- **Rekomendasi Solusi Teknis**: Tulis ulang `apply/restore_ultra_smoothness_stack` sebagai .py dengan satu tabel `(hive, path, name, value, type)` yang dipakai sekaligus untuk snapshot, write, dan restore. Abort bila snapshot gagal. Jangan menulis key PP_* (satu pemilik saja), `LargeSystemCache`, atau `OverlayTestMode`. Tes: apply -> restore mengembalikan seluruh value di tabel persis, termasuk yang awalnya NOT_PRESENT.

### [R16-P3-02] Wizard "Safe Mode" menandai tweak sebagai sukses tanpa menjalankannya
- **Area**: Smart Diagnosis
- **Lokasi Kode**: `ui/diagnosis_wizard.py` `DiagnosisFixWorker.run` (cabang `is_game_active and is_gpu_sensitive`), `DiagnosisSingleFixWorker.run` (cabang `gpu_clock/amd_driver/dxgi_iflip`)
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**:
  - Scan berikutnya menampilkan OPTIMAL untuk hal yang tidak pernah diterapkan; user tidak akan menerapkannya lagi.
  - Rollback memperlakukan tweak itu seolah aktif.
  - Hanya 3-4 item yang dijaga. GPU IRQ Affinity Pinning, MSI-X, GPU MSI Interrupt Priority, MMCSS, C-State, Network DSCP/RSS, dan Storage I/O tetap diterapkan di tengah game. Perubahan network stack berpotensi mereset adaptor jaringan (putus sesaat di game online) [BELUM DIVERIFIKASI].
- **Akar Masalah**: Pada mode aman, kode memanggil `settings_store.set_setting(sk, True)`, menaikkan `success_count`, dan mencatat "Safe runtime clamp diterapkan", padahal tidak ada clamp apa pun.
- **Rekomendasi Solusi Teknis**:
  - Saat game aktif, semua item driver/kernel/network/interrupt: status "DITUNDA (game aktif)", tidak menyentuh flag, `skipped_count += 1`.
  - Opsional: antrean "jalankan setelah game keluar".
  - Teks log jujur. `fix_completed` mengirim `(success, failed, skipped)`.
  - Tes: game aktif -> tidak ada flag `*_active`/`tweak_*` yang berubah (negatif wajib).

### [R16-P2-04] Cek dual-limiter Doctor masih rusak (R8-07)
- **Area**: Frame Pacer / Smart Diagnosis
- **Lokasi Kode**: `core/sokara_doctor.py` sekitar baris 446-464
- **Tingkat Risiko**: [HIGH]
- **Dampak Potensial**: Konflik dua limiter (FRTC + RTSS) tidak pernah terdeteksi; status selalu ERROR. Ini terlihat di bundle diagnostik 8 Okt 20:32.
- **Akar Masalah**: Memanggil `frtc_engine.read_amd_hardware_fps_cap()` dan `rtss_pacer_engine.read_profile_limit()`, yang tidak ada. Fungsi yang ada: `frtc_engine.query_amd_hardware_fps_cap()`. Limit RTSS bisa dibaca dari file profil (`Profiles\Global` / `<exe>.cfg`, kunci `[Framerate] Limit`) atau `GetProfileProperty("FramerateLimit")`.
- **Rekomendasi Solusi Teknis**: Tambahkan `rtss_pacer_engine.read_profile_limit(profile_name="Global") -> int` (parser yang sama dengan `patch_profile_file`). Ganti panggilan FRTC ke `query_amd_hardware_fps_cap()`. Tes: mock keduanya > 0 -> status FAIL "dual limiter"; satu 0 -> PASS.

### [R16-P1-02] Celah guard purge RAM
- **Area**: Dashboard
- **Lokasi Kode**: `core/__init__.py` blok "13.2 R12-02" (hanya membungkus `execute_rammap_full_flush`, `purge_all_memory_native`, `purge_all_system_memory_lists`, `execute_deep_ram_compaction`, `apply_manual_ram_clean`); `core/memory_policy.py::is_game_actively_running`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Purge tetap bisa terjadi saat game, dengan hitch dan page fault.
- **Akar Masalah**:
  1. Menu RAMMap per perintah (`MainWindow._on_rammap_action` -> `optimizer.apply_rammap_command` -> `deep_ram_optimizer.execute_rammap_command`) tidak dibungkus. Perintah "Empty Working Sets" tingkat sistem tetap bisa dijalankan di tengah game.
  2. `native_api.native_purge_standby_memory` (purge standby + `EmptyWorkingSet` ke hampir semua proses) tidak dibungkus.
  3. `advanced_kernel.trim_process_working_set_by_pid` tidak memakai policy.
  4. `is_game_actively_running` hanya melihat sentinel. Game yang dikenal lewat jalur `MainWindow` (Library launch, `GameWatcherWorker`, `active_game_current`, emulator) tidak terhitung.
- **Rekomendasi Solusi Teknis**: Bungkus ketiga fungsi di atas dengan `may_purge`. Tambahkan registry status game tingkat modul (`memory_policy.mark_game_active(name, pid)` dipanggil dari `_on_game_detected`/`_on_game_exited`) yang ikut dicek. Tes: tiap jalur purge menolak saat salah satu sumber status game aktif.

### [R16-P3-03] Rollback wizard di GUI thread; operasi bisa tumpang tindih
- **Area**: Smart Diagnosis
- **Lokasi Kode**: `ui/diagnosis_wizard.py::_on_rollback_tweaks`, `_on_fix_all`, `_on_fix_single`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: UI "Not Responding" selama rollback (banyak `powercfg`/PowerShell/registry); race registry I/O (directive P4.4).
- **Akar Masalah**:
  - `optimizer.rollback_all_optimizations()` dipanggil langsung di slot UI.
  - `_on_rollback_tweaks` hanya memeriksa `_fix_worker`, tidak memeriksa `_single_worker`.
  - `_on_fix_all` tidak memeriksa `_single_worker`.
  - Tidak ada guard game aktif untuk rollback.
- **Rekomendasi Solusi Teknis**: Satu state machine `self._busy_op: Optional[str]`. Semua operasi (scan, fix all, fix single, rollback) lewat worker, ditolak bila `_busy_op` terisi; semua tombol disabled selama busy. Rollback saat game aktif: konfirmasi khusus atau ditolak.

### [R16-P3-04] Worker wizard bisa dihancurkan saat masih berjalan
- **Area**: Smart Diagnosis / Stabilitas
- **Lokasi Kode**: `ui/diagnosis_wizard.py::cleanup`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Saat app ditutup ketika Auto-Fix berjalan, Qt mengeluarkan "QThread: Destroyed while thread is still running" lalu proses abort (crash saat keluar, teardown registry tidak selesai).
- **Akar Masalah**: Worker di-parent ke widget. `quit()` tidak menghentikan `run()` yang bukan event loop. `wait(500)`/`wait(300)` bisa kembali saat thread masih jalan. `DiagnosisSingleFixWorker` tidak punya `stop()`.
- **Rekomendasi Solusi Teknis**: Cek `is_interrupted()` di antara setiap langkah (sudah ada untuk fix-all). Saat cleanup: `stop()` lalu `wait()` dengan batas wajar (mis. 5 detik). Bila masih jalan: `setParent(None)` + sambungkan `finished` ke `deleteLater`, sehingga objek QThread tidak dihancurkan bersama widget.

### [R16-P3-05] Gerbang recovery tidak tersambung; merge journal tidak lengkap
- **Area**: Stabilitas (lanjutan R12-05)
- **Lokasi Kode**: `core/session_journal.py` (`RECOVERY_DONE_EVENT`, `wait_for_recovery_done`, akhir `reconcile_startup_recovery`); `main.py::_async_startup_recovery`
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Applier (sentinel, pacer, cstate, GPU lock) tetap bisa menulis sambil recovery berjalan. Entri RTSS/powercfg/directflip milik sesi baru bisa hilang dari journal.
- **Akar Masalah**:
  1. `wait_for_recovery_done()` tidak dipanggil di mana pun.
  2. `RECOVERY_DONE_EVENT` awalnya `set()` dan baru di-`clear()` di dalam thread recovery. Applier yang jalan sebelum thread mulai lolos.
  3. Saat merge sesi baru, hanya `pending_services`, `services_stopped`, `deprioritized_processes`, `directflip_touched_exes`, `gpu_floor_locked`, dan `timer_locked` yang dipertahankan. Bagian `rtss` dan `powercfg` diambil dari journal lama.
- **Rekomendasi Solusi Teknis**:
  - `main.py` memanggil `session_journal.RECOVERY_DONE_EVENT.clear()` sebelum `Thread.start()`.
  - Panggil `wait_for_recovery_done(timeout=5)` di awal `pacer_backend.apply`, `RealtimeGameSentinel.run`, `cstate_inhibitor.apply_*`, `gpu_clock_lock.apply_*`, dan `streamer_optimizer` (wrapper).
  - Merge semua kunci journal dari sesi baru.
  - Tes: penulisan `rtss` oleh sesi baru selama recovery tetap ada setelah recovery.

### [R16-P1-03] Sampler GPU PDH: angka bisa salah, tanpa lock, nama GPU hard-code
- **Area**: Dashboard & Telemetry
- **Lokasi Kode**: `core/gpu_telemetry.pyc` (`NativeGpuSampler`)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Utilisasi GPU tidak akurat. Nama "AMD Radeon RX 6700XT" muncul di PC teman dengan GPU lain bila deteksi gagal. Ada potensi race bila dipanggil dari lebih dari satu thread.
- **Akar Masalah**:
  - Counter wildcard `\GPU Engine(*engtype_3D*)\Utilization Percentage` dijumlahkan untuk semua instance (per proses, per engine, per adapter), lalu di-clamp ke 100.
  - Konstanta default nama GPU.
  - Handle query PDH dipakai bersama tanpa lock.
- **Rekomendasi Solusi Teknis**: Kelompokkan instance per `luid_*_engtype_3D`, jumlahkan per engine, ambil maksimum antar engine (pendekatan yang dipakai Task Manager). Filter ke LUID adapter AMD. Nama GPU dari `DriverDesc`, bila gagal "GPU tidak terdeteksi". `threading.Lock` di `sample()`. Wrapper .py.

### [R16-P4-01] Game dari Library berjalan dengan hak Administrator
- **Area**: Dashboard (Library)
- **Lokasi Kode**: `ui/__init__.py` sekitar baris 621 (`subprocess.Popen(cmd, cwd=...)` dari proses Sokara yang elevated)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Overlay Steam/Discord tidak bisa menyuntik ke proses elevated, komunikasi dengan klien launcher bisa terganggu, file save/config dibuat dengan ACL admin, dan beberapa launcher/anti-cheat menolak proses elevated [BELUM DIVERIFIKASI per game].
- **Akar Masalah**: Proses anak mewarisi token admin Sokara (`uac_admin=True`).
- **Rekomendasi Solusi Teknis**:
  - Utamakan URI launcher (`steam://rungameid/<id>`, `com.epicgames.launcher://...`) yang dieksekusi lewat `os.startfile` (dijalankan oleh launcher yang tidak elevated).
  - Untuk exe langsung: buat proses dengan token tidak elevated, mis. lewat Task Scheduler sekali-jalan sebagai user interaktif, atau `CreateProcessWithTokenW` dengan token duplikat dari `explorer.exe` milik user. Verifikasi di mesin.
  - Jangan menjalankan `explorer.exe` dari Sokara (lihat R12-10).

### [R16-P1-04] Amplifikasi tulis settings
- **Area**: Dashboard / Stabilitas
- **Lokasi Kode**: `core/settings_store.pyc::set_setting` (load lalu save penuh tiap panggilan); `core/__init__.py::_hardened_save_settings` (atomic JSON + fsync); `core/registry_backup.py::snapshot_registry_value` (6 `set_setting` per snapshot)
- **Tingkat Risiko**: [MEDIUM]
- **Dampak Potensial**: Satu apply pacing/boost memicu puluhan sampai ratusan penulisan ulang file settings lengkap dengan fsync, termasuk saat game mulai. Ini berarti lonjakan I/O, latensi di thread pemanggil (kadang GUI thread), dan file settings yang terus membesar oleh kunci `backup_*`.
- **Rekomendasi Solusi Teknis**: API transaksi `settings_store.update_many(dict)` (satu load, satu save). Snapshot registry memakai satu kunci per value (lihat R16-P3-07). Pertimbangkan file backup terpisah (`registry_backups.json`) dari settings UI. Ukur: hitung jumlah `save_settings` per satu klik apply (log counter).

### [R16-P3-06] Status HPET/timer di wizard selalu OPTIMAL
- **Area**: Smart Diagnosis
- **Lokasi Kode**: `ui/diagnosis_wizard.py::run_full_scan` (item 1 dan 2)
- **Tingkat Risiko**: [LOW]
- **Akar Masalah**: `advanced_kernel.query_hpet_status` sudah diarsipkan dan selalu mengembalikan `hpet_disabled=True`. Timer dianggap OK bila resolusi sistem saat ini ≤ 1.05 ms (yang bisa berasal dari aplikasi lain) atau bila flag setting True.
- **Rekomendasi Solusi Teknis**: HPET ditampilkan "N/A (fitur diarsipkan)" dan dikeluarkan dari hitungan skor. Timer dilabeli "Timer proses Sokara" sesuai R12-07.

### [R16-P3-07] Backup registry disimpan dengan tiga alias
- **Area**: Tweaks & Rollback
- **Lokasi Kode**: `core/registry_backup.py::snapshot_registry_value` (kunci asli, `.lower()`, dan alias `PP_SCLK`/`PP_Sclk`); `safe_registry_restore` hanya membersihkan kunci yang diberikan
- **Tingkat Risiko**: [LOW]
- **Dampak Potensial**: Alias basi tertinggal. Pemulihan lewat alias di kemudian hari bisa mengembalikan nilai lama dari sesi sebelumnya. File settings membengkak.
- **Rekomendasi Solusi Teknis**: Normalisasi satu kali: `backup_key = backup_key.lower()` di `snapshot`, `apply`, dan `restore`. Migrasi sekali: gabungkan alias lama ke kunci lowercase, lalu hapus alias dari settings (penghapusan kunci JSON, bukan file).

### [R16-P4-02] `safe_exec` decode teks strict
- **Area**: Smart Diagnosis / Tweaks
- **Lokasi Kode**: `core/safe_exec.py::run_silent` (`text=True` tanpa `encoding`/`errors`)
- **Tingkat Risiko**: [LOW]
- **Akar Masalah**: Output konsol Windows memakai code page OEM. Byte yang tidak valid di encoding default memicu `UnicodeDecodeError`. Error itu ditangkap dan dikembalikan sebagai `returncode=-1`, padahal perintah sudah dieksekusi. Akibatnya pemanggil salah lapor gagal, atau parsing jatuh ke default.
- **Rekomendasi Solusi Teknis**: `encoding="oem", errors="replace"` (codec `oem` tersedia di Python Windows), dan untuk PowerShell set `[Console]::OutputEncoding = [Text.Encoding]::UTF8` lalu `encoding="utf-8"`.

### [R16-P2-05] Catatan: nama key FRTC
- **Area**: Frame Pacer
- **Lokasi Kode**: directive P2.2 menyebut `FRTCOption`/`FRTCSustainOption`; kode (`frame_pacer.pyc`, `frtc_engine.pyc`, `core/__init__.py`) memakai `FRTC_Enable`, `FRTC_TargetFPS`, `KMD_MaxFrameRate`.
- **Tingkat Risiko**: [LOW] (catatan)
- **Isi**: Kedua set nama belum pernah dibuktikan dibaca driver (R10-04 masih terbuka). Jangan menambah key baru berdasarkan directive sebelum uji V-1 R10 (engine amd, cap 90, PresentMon 60 detik) membuktikan key mana yang berefek.

---

## 2. Item lama yang masih terbuka (diverifikasi ulang)

| ID | Status | Bukti |
|---|---|---|
| R8-07 / R16-P2-04 | Terbuka | sokara_doctor masih memanggil fungsi yang tidak ada |
| R10-04 | Terbuka | Tidak ada uji efektivitas key FRTC |
| R11-05 | Sebagian | Backup kini satu namespace di governor, tapi PP_* masih ditulis per apply dan ada penulis ketiga (smoother) |
| R12-05 | Sebagian | Event ada, tidak dipakai (R16-P3-05) |
| R12-08 | Regresi | Lihat R16-P3-01 |
| Poka-Yoke di GUI thread (R11-09) | Sebagian | Kini hanya saat jendela terlihat, tapi tetap sinkron di GUI thread |

Item yang menurut kode sudah diperbaiki (belum diverifikasi di mesin): R10-01 (effective FPS diteruskan), R12-01 (VRR disable dinetralkan), R12-04 (bcdedit saat start diarsipkan), R12-07 (flag IGNORE_TIMER_RESOLUTION lewat wrapper), R12-09 (restore MPO lewat backup), R12-03 (overlay disembunyikan saat game), observer pacer default ON.

## 3. Verifikasi manual

| ID | Apa | Bukti |
|---|---|---|
| V-1 | Super Boost hotkey saat game | Log flight_recorder + export registry class key sebelum/sesudah |
| V-2 | RTSS menghormati `EnableHooking=0` per profil | Jalankan exe uji dengan profil itu; cek `RTSSHooks64.dll` tidak termuat (Process Explorer, tab DLL) |
| V-3 | Suhu GPU nyata vs dashboard | HWiNFO "GPU Temperature" dan "Hot Spot" vs gauge |
| V-4 | Jumlah `save_settings` per apply | Counter log |
| V-5 | Game dari Library elevated | Process Explorer kolom "Elevated" |
| V-6 | Network tweak di tengah game | Ping kontinu selama Auto-Fix dijalankan |

## 4. Definition of Done

- `python tests\run_all_tests.py` hijau dengan tes baru R16-* (positif + negatif).
- Tidak ada lagi penukaran fungsi global (`winreg.SetValueEx`, `registry_backup.safe_registry_apply`) di `core/__init__.py`. Tes statis memindai pola `= _guarded_` / `= _safe_filter_` pada atribut modul lain.
- Tidak ada nilai telemetri yang dikarang (suhu, FPS default, jitter default).
- Super Boost dan Wizard tidak menulis registry driver/kernel/network saat game aktif.
- Laporan penutup memisahkan: terverifikasi di mesin, dikerjakan belum terverifikasi, ditolak.
