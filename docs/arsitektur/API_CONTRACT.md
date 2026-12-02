# Kontrak API Internal Lintas Modul — Sokara Boost Radeon

Dokumen ini merupakan kontrak resmi interface antar-subsistem internal di `core/` dan `ui/` sesuai implementasi Round 38 (R38). Semua nama simbol, argumen fungsi, dan struktur payload di bawah ini berasal langsung dari source `.py` dan shim `.py`/`.pyc`.

---

## 1. Gerbang Keamanan dan Environment (`core/mutation_gate.py`, `core/paths.py`, `core/_env.py`)

### 1.1 `core/paths.py` dan `core/_env.py`
| Fungsi | Signature | Return | Kontrak Perilaku |
|---|---|---|---|
| `is_test_environment` | `is_test_environment() -> bool` | `bool` | Mengembalikan `True` jika `SOKARA_TEST=1`, `PYTEST_CURRENT_TEST`, atau runner `unittest` aktif. |
| `app_data_dir` | `app_data_dir() -> str` | `str` | Mengembalikan `%APPDATA%\FPSBooster` di produksi, atau direktori terisolasi di bawah `SOKARA_TEST_TEMP_ROOT` saat testing. |
| `get_logs_dir` | `get_logs_dir() -> str` | `str` | Direktori log di dalam `app_data_dir()`. |
| `get_archive_dir` | `get_archive_dir(category: str = "") -> str` | `str` | Subdirektori arsip terstruktur. |
| `get_rtss_archive_dir` | `get_rtss_archive_dir() -> str` | `str` | Direktori arsip backup profil RTSS. |

### 1.2 `core/mutation_gate.py`
| Fungsi | Signature | Return | Kontrak Perilaku |
|---|---|---|---|
| `is_mutation_authorized` | `is_mutation_authorized() -> bool` | `bool` | Cek apakah sesi saat ini sudah memperoleh otorisasi eksplisit. |
| `production_mutation_allowed` | `production_mutation_allowed() -> bool` | `bool` | **Fail-closed guard**: `False` saat `is_test_environment()`, `SOKARA_BUILD=1`, atau proses non-GUI tanpa `authorize_mutations()`. |
| `authorize_mutations` | `authorize_mutations(reason: str) -> bool` | `bool` | Mengotorisasi mutasi host secara eksplisit untuk CLI terproteksi (`sokara_doctor.py --repair/--heal/--rollback`). |

---

## 2. Kebijakan Anti-Cheat (`core/ac_policy.py`)

Konstanta SSOT: `73` executable AC, `9` proses helper AC, `6` service kernel AC, `6` allowlist thread (`allow_thread_level_ops`), kapasitas cache penolakan `_PERMANENT_DENIED_PIDS` maksimum `256`.

| Fungsi | Signature | Kontrak & Guard |
|---|---|---|
| `check_directory_ac_markers` | `check_directory_ac_markers(executable_path: str) -> bool` | Mendeteksi file/folder penanda anti-cheat di direktori instalasi game. |
| `is_anti_cheat_protected` | `is_anti_cheat_protected(game_exe: str, profile_override: bool = False) -> bool` | Mengembalikan `True` jika game termasuk daftar AC atau `profile_override=True`. |
| `get_anti_cheat_provider` | `get_anti_cheat_provider(game_exe: str) -> Optional[str]` | Mengembalikan nama vendor AC (mis. Vanguard, EAC, BattlEye, ACE) atau `None`. |
| `is_anti_cheat_system_signal_active` | `is_anti_cheat_system_signal_active() -> Tuple[bool, str]` | Memeriksa apakah ada driver/service/proses anti-cheat yang sedang berjalan di OS. |
| `allow_handle_ops` | `allow_handle_ops(game_exe: str, pid: Optional[int] = None) -> bool` | Mengembalikan `False` jika `game_exe` ber-AC, `pid <= 4`, `is_ac_pid(pid)`, atau `is_pid_access_denied(pid)`. Wajib dicek sebelum `OpenProcess`, `memory_maps()`, `SetProcessAffinityMask`, `SetPriorityClass`, `EmptyWorkingSet`. |
| `allow_thread_level_ops` | `allow_thread_level_ops(game_exe: str) -> bool` | Mengembalikan `True` hanya untuk game non-AC atau 6 exe di `THREAD_LEVEL_SAFE_ALLOWLIST`. |
| `mark_ac_pid` / `is_ac_pid` / `clear_ac_pid` / `clear_all_ac_pids` | `(pid: int, ...)` | Registrasi PID proses ber-AC di runtime. |
| `record_access_denied_pid` / `is_pid_access_denied` | `(pid: int)` | Mencatat/mengecek PID yang menghasilkan `AccessDenied` pada cache bounded `256` entri. |

---

## 3. Dual-Engine Frame Pacer, Dispatch & VRR

### 3.1 `core/pacer_backend.py`
| Fungsi | Signature | Return | Kontrak |
|---|---|---|---|
| `current_engine` | `current_engine() -> str` | `"rtss"` \| `"frtc"` \| `"none"` | Engine pacer yang dipilih pada konfigurasi saat ini. |
| `effective_engine` | `effective_engine(game_exe: str = "", target_fps: int = 0) -> str` | `"rtss"` \| `"frtc"` \| `"none"` | Engine aktual setelah mempertimbangkan `rtss_preflight()` dan kebijakan AC (`ac_policy`). |
| `current_decision` | `current_decision() -> Dict[str, Any]` | `dict` | Snapshot keputusan pacing terakhir (engine, clamped fps, alasan fallback). |
| `apply` | `apply(target_fps: int, game_exe: str = "", mode: str = ..., ...)` -> `Dict[str, Any]` | `dict` | Menjamin mutual exclusivity (RTSS menetralkan FRTC via `_frtc_neutralize()`/`_frtc_off()`; FRTC melepas RTSS via `release_limit()`) dan menerapkan `_vrr_clamp(fps, hz, mode)`. |
| `has_pending_frtc_backup` | `has_pending_frtc_backup() -> bool` | `bool` | Mengecek apakah masih ada status FRTC sebelumnya yang perlu dipulihkan. |
| `release_all` | `release_all(game_exe: str = "", force: bool = False) -> Dict[str, Any]` | `dict` | Melepas limit RTSS maupun FRTC secara bersih dan membersihkan state WAL terkait. |
| `shutdown` / `reset_decision` | `shutdown() -> None` / `reset_decision() -> None` | `None` | Menghentikan dispatcher dan mereset state pacer saat exit. |

### 3.2 `core/rtss_pacer_engine.py`
| Fungsi | Signature | Kontrak |
|---|---|---|
| `rtss_preflight` / `rtss_preflight_ok` | `rtss_preflight() -> Dict[str, Any]` / `-> bool` | Memvalidasi kelengkapan bundled `bin/rtss` serta DLL VC++ x86 (`mfc140.dll`, `vcruntime140.dll`). |
| `get_rtss_runtime_dir` / `get_rtss_bundle_dir` | `() -> str` | Runtime dir di `%LOCALAPPDATA%\FPSBooster\rtss\v73x` vs folder sumber bundle. |
| `provision_rtss_runtime` | `provision_rtss_runtime(bundle_src: Optional[str] = None) -> bool` | Menyalin runtime RTSS ke AppData Local secara aman tanpa merusak template key. |
| `ensure_rtss_running` / `stop_rtss` | `(timeout: float = 6.0) -> bool` / `(expected_pid, expected_create_time) -> bool` | Menjalankan/menghentikan RTSS dengan verifikasi identitas PID + `create_time` dan cleanup Vulkan implicit layers. |
| `ensure_ac_exclusion_profiles` / `repair_non_ac_exclusion_profiles` | `(profiles_dir, extra_executables) -> List[str]` | Mengatur `InjectionDelayTriggers` / exclusion profil RTSS agar tidak menginjeksi exe anti-cheat. |
| `set_rtss_pacing` / `release_limit` | `set_rtss_pacing(...) -> Dict[str, Any]` / `release_limit(game_exe: str = "") -> Dict[str, Any]` | Menulis/memulihkan limit frame ke profil RTSS target secara atomik dengan backup terlebih dahulu. |
| `read_rtss_shared_memory` | `read_rtss_shared_memory(target_pid: Optional[int] = None) -> Dict[str, Any]` | Membaca telemetri FPS/frametime dari shared memory RTSS. |

### 3.3 `core/pacer_dispatch.py`, `core/display_vrr.py`, `core/frametime_source.py`
- **`PacerDispatcher` & `PacerJob` (`core/pacer_dispatch.py`)**: Mengelola eksekusi pacing non-blocking dengan shutdown aman tanpa race sentinel `None`; mengirim callback selesai ke GUI lewat `get_pacer_callback_bridge()` (`QueuedConnection`).
- **`display_vrr.vrr_status() -> Dict[str, Any]` & `is_vrr_active() -> bool`**: Membaca EDID display aktif (`find_active_display_edid`, cache `30s`), mengecek `has_adaptive_sync_extension` dan `parse_edid_range_limits`.
- **`frametime_source.get_snapshot(target_pid: Optional[int] = None) -> Dict[str, Any]`**: Mengembalikan metrik frametime terbaru (`avg_fps`, `p99`, `one_percent_low`, dll.) menggunakan timer resolusi tinggi `perf_counter()`.

### 3.4 Kontrak Tagging Pemanggil Pacer (`core/__init__.py`)
Wrapper di `core/__init__.py` menambahkan identifikasi pemanggil (`pacer_caller`, `pacer_kind` seperti `"user"`, `"sentinel"`, `"pacer"`) termasuk pada `_hardened_apply_hot_pacing`, `_hardened_set_amd_hardware_pacing`, `_round13_master_rollback_all`, dan `_round14_master_rollback_all` (`__pacer_kind__ = "user"`).

---

## 4. CPU Topology, Affinity Arbiter & Audio/Streamer Sanctuary

### 4.1 `core/affinity_policy.py`
| Fungsi | Signature | Kontrak |
|---|---|---|
| `get_topology_info` | `get_topology_info() -> Dict[str, Any]` | Mengembalikan topologi core/thread (ter-cache per logical thread) beserta pembagian CCX. |
| `is_streaming_active` | `is_streaming_active() -> bool` | Mengembalikan `True` jika proses streamer (OBS, TikTok Live Studio, dll.) terdeteksi aktif. |
| `decide_game_cpus` | `decide_game_cpus(game_exe: str, context: Optional[Dict[str, Any]] = None) -> List[int]` | Menentukan daftar logical CPU untuk game (`ALL_THREADS` 14T vs `CCX0_ALL` vs `ALL_PHYSICAL`). |
| `decide_streaming_cpus` | `decide_streaming_cpus(proc_name: str, is_camera: bool = False, topology: Optional[Dict[str, Any]] = None) -> List[int]` | Mengarahkan proses streaming/camera ke zona CCX1. |

### 4.2 `core/affinity_arbiter.py`
- **`PRIORITY_MAP`**: `11` requester dengan bobot prioritas terurut dari `35` hingga `100` (mencegah requester prioritas rendah meng-override lock dari `"user"` / `"sentinel"` / `"pacer"`).
- **Fungsi utama**:
  - `request_affinity(pid, cpus, caller, priority=...)` -> `dict` (dilindungi `allow_handle_ops` & `is_pid_protected`)
  - `release_affinity(pid, caller=...)` -> `bool`
  - `reset_all_affinity_locks(...)` -> `dict`
  - `get_affinity_status(pid: int | None = None) -> dict | None`
  - `get_arbiter_summary() -> str`
  - `check_and_correct_affinity_drift() -> list[dict]`
  - `start_drift_monitor(interval_s: float = 15.0)` / `stop_drift_monitor()`

### 4.3 `core/audio_latency.py` & `core/streaming_zone_verifier.py`
- **`audio_latency`**: `apply_wasapi_low_latency_audio() -> dict`, `restore_wasapi_audio() -> dict`, `enforce_audio_sanctuary_cores() -> list[dict]`, `start_audio_sanctuary_watchdog(interval_s: float = 10.0)`, `stop_audio_sanctuary_watchdog()`.
- **`streaming_zone_verifier`**: `get_active_streaming_pids() -> Dict[int, Dict[str, Any]]`, `verify_streaming_zone_assignments() -> List[Dict[str, Any]]`, `enforce_streaming_zone_assignments(...)`, `start_streaming_zone_verifier(interval_s: float = 15.0)`, `stop_streaming_zone_verifier()`.

---

## 5. Memory, GPU Governor, Present Engine, Registry & WAL

### 5.1 `core/memory_policy.py`
- `mark_game_active(name: str, pid: int = 0)`, `mark_game_exited(name: str = "", pid: int = 0)`, `clear_active_games()`
- `get_active_game_names() -> list[str]`, `get_active_game_name() -> str`, `is_game_actively_running() -> bool`
- `may_purge(reason: str = "manual") -> Tuple[bool, str]` (mengunci `_LAST_EMERGENCY_PURGE_TS`; menolak purge periodik saat game aktif kecuali RAM bebas di bawah `512MB`).

### 5.2 `core/gpu_clock_governor.py`, `core/gpu_telemetry.py`, `core/hardware_present_engine.py`
- **`gpu_clock_governor`**:
  - `detect_amd_custom_tuning_active() -> bool`
  - `lock_gpu_clock_floor(min_mhz: int = 1800, min_mem_mhz: int = 2000, source: str = "pacer", user_confirmed: bool = False) -> dict`
  - `release_gpu_clock_floor(source: str = "pacer") -> dict`
  - `start_dpm_stability_monitor(interval_s: float = 15.0)` / `stop_dpm_stability_monitor()`
  - `is_clock_floor_locked() -> bool`, `get_governor_status() -> dict`
- **`gpu_telemetry`**: `sample_gpu_telemetry() -> Dict[str, Any]` (`gpu_temp_c`, `vram_used_mb`, `vram_total_mb`, `vram_source`, dll.), `get_gpu_spec_string() -> str`, `close_gpu_telemetry() -> None`.
- **`hardware_present_engine`**:
  - `pin_game_process_working_set(pid: int, min_ram_mb: int = 256, max_ram_mb: int = 8192) -> dict`
  - `apply_directflip_hardware_scanout() -> dict`, `apply_mpo_directflip_freeze(disable_mpo_stutter: bool = False) -> dict`
  - `apply_console_presentation_tuning(target_fps: int = 60, monitor_hz: int = 0) -> dict`, `restore_console_presentation_tuning() -> dict`
  - `enforce_process_directflip_preferences(exe_path: str, direct_flip: bool = True, pid: int = 0, working_set_mb: int = 0, allow_tearing: bool = False) -> dict`, `restore_process_directflip_preferences(exe_path: str) -> dict`

### 5.3 `core/registry_backup.py`
- `snapshot_registry_value(hive, subkey, name, backup_key, ...) -> bool`: Menyimpan nilai + tipe asli atau `NOT_PRESENT` (hanya jika key backup belum ada).
- `safe_registry_apply(hive, subkey, name, new_val, reg_type, backup_key, subsystem="registry") -> bool`: Wajib snapshot pra-tulis dan patuh `production_mutation_allowed()`.
- `safe_registry_restore(hive, subkey, name, backup_key, fallback_val=None, fallback_type=None, subsystem="registry") -> bool`: Memulihkan nilai atau menghapus value jika asalnya `NOT_PRESENT` atau terdeteksi pada `_TOXIC_TARGET_VALUES`.

### 5.4 `core/session_journal.py` & `core/flight_recorder.py`
- **`session_journal`**:
  - Writer helper teratomik: `prepare_pending_services` / `confirm_services_stopped` / `record_services_resumed`, `prepare_pending_gpu_lock` / `confirm_gpu_lock`, `record_deprioritized_processes_batch` / `record_deprioritized_processes_restored`, `record_timer_locked`, `update_rtss` / `record_rtss_limit_active` / `record_rtss_limit_released`, `update_powercfg` / `record_powercfg_intent` / `record_powercfg_active` / `record_powercfg_released`, `record_directflip_touched_exe` / `clear_directflip_touched_exes`.
  - Lifecycle: `reconcile_startup_recovery() -> Dict[str, Any]`, `wait_for_recovery_done(timeout: float = 3.0) -> bool`, `mark_clean_shutdown() -> bool`.
- **`flight_recorder`**:
  - `record_event(subsystem, event_type, message, level="INFO", data=None)` (ring buffer max `1000`).
  - `get_recent_events(...)`, `dump_to_file(...)`, `trigger_anomaly_dump(...)` (`60s` coalescing, retensi max `20` file -> `archive/`).

### 5.5 Shim Tambahan `core/__init__.py` (R37 & R38)
- `native_api.is_admin()`: Mengembalikan status hak administrator melalui `ctypes.windll.shell32.IsUserAnAdmin()`.
- Section 16 (R37): Wrapper `process_api_detector.pyc` (`detect_process_graphics_api`, `get_process_bitness`, `is_gpu_workload_process`) memeriksa `ac_policy` dan cache `(pid, create_time)` max `64` entri.
- Section 17 (R38): Wrapper `tiktok_stream_optimizer.pyc` (`set_mpo_capture_fix`, `set_antilag_capture_safe_mode`, `set_mumu_mmcss_games_priority`, `set_tiktok_gpu_high_performance_preference`, `pin_mumu_and_adb_threads`, `apply_tiktok_stream_full_fix`) tunduk pada `production_mutation_allowed()`, `registry_backup`, `amd_antilag2_pipeline`, dan `ac_policy`.

---

## 6. Kontrak Sokara Doctor & UI Lifecycle

### 6.1 `core/sokara_doctor.py` (`class SokaraDoctor`)
| Method | Kontrak Return | Sifat Mutasi |
|---|---|---|
| `scan_system_integrity()` | `Dict[str, Any]` (`overall_status`, `issues`, `checks`) | Read-only |
| `diagnose_live_pipeline()` | `Dict[str, Any]` (`hardware`, `ccx_partitioning`, `pacer`, `arbiter`, ...) | Read-only (melepas `_ARBITER_LOCK` sebelum panggil `psutil.Process`) |
| `triage_errors()` | `Dict[str, Any]` (`root_causes`, `blackbox_count`, ...) | Read-only |
| `run_full_diagnostic()` | `Dict[str, Any]` (gabungan scan + live + triage) | Read-only |
| `export_diagnostic_bundle(...)` | JSON + Markdown report di `logs/` (atau target `--export`) | Write report only |
| `generate_ai_debug_prompt()` / `copy_ai_debug_prompt_to_clipboard()` | String prompt ringkasan terstruktur / `(bool, str)` | Read-only |
| `repair_all(force: bool = False)` | `Dict[str, Any]` (`repairs`, `message`) | Memerlukan `production_mutation_allowed()` / `authorize_mutations()` |
| `heal_all_drift()` / `rollback_system_tweaks()` | `Dict[str, Any]` (`success`, `message`) | Memerlukan `production_mutation_allowed()` / `authorize_mutations()` |

### 6.2 Kontrak Widget UI (`ui/`)
- **Telemetry Update (`ui/__init__.py`)**: `_on_telemetry_updated(snap: dict)` memetakan field telemetri dari `core` (`gpu_temp_c`, `vram_used_mb`, `vram_source`, CPU/RAM metrics) tanpa alokasi berlebih dan tanpa key yang hilang menyebabkan crash `KeyError`.
- **In-Game Debug Pill (`ui/in_game_debug_pill.py`)**: `get_debug_pill_instance(parent=None) -> InGameDebugPill`, `update_telemetry()`, `set_click_through(enabled: bool)`, `stop()`; menggunakan `ac_policy.is_pid_access_denied(pid)`.
- **Diagnosis Wizard (`ui/diagnosis_wizard.py`)**: `run_full_scan()`, `cleanup()`, worker `.stop()` (`DiagnosisFixWorker`, `DiagnosisSingleFixWorker`, `DiagnosisRollbackWorker`), badge Admin fallback langsung ke `native_api.is_admin` / `IsUserAnAdmin`.
- **Sokara Doctor Widget (`ui/sokara_doctor_widget.py`)**: `SokaraDoctorWidget.cleanup()` memanggil `DoctorTaskWorker.stop()`.
- **Icon Cache (`ui/lucide_icons.py`)**: `get_lucide_icon`, `get_lucide_pixmap`, `get_lucide_svg`, `clear_icon_cache()` (bounded `256` entri via `_put_bounded`).
- **Frametime Oscilloscope & Core Visualizer (`ui/frametime_graph.py`, `ui/core_visualizer.py`)**: Guard eksplisit `w <= 2` / `h <= 2` serta pengecekan `painter.isActive()` & `painter.end()` di `paintEvent`.
