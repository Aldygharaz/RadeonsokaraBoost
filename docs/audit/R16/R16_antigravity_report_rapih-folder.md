# LAPORAN RAPAT STRUKTUR FOLDER KERJA (ROUND 16)

> Dokumen ini mencatat seluruh file dan direktori yang dipindahkan sesuai instruksi ARAHAN_STRUKTUR_FOLDER_KERJA.md.

## 1. Ringkasan Eksekusi

- Total berkas/direktori dipindahkan: 78
- Metode: Move-Item / shutil.move non-destruktif (ZERO file deletions).
- Backup pra-migrasi: ackups/pre_rapih_20261009.zip (SHA256 verified).
- Verifikasi hash duplikat: ackups/RadeonBoost_GodTier_Backup_20261004_duplicate.rar identik dengan aslinya (SHA256: DEF83947CB0792FE9A4AD99228494C91DACEF68A0F548C815E06D355F557C9F2).
- Verifikasi .py vs .pyc: 33 modul verified memuat langsung dari source .py sebelum .pyc dipindahkan ke old usang/pyc_tergantikan/.

## 2. Tabel Pemindahan Berkas Lengkap

| No | Berkas Sumber | Tujuan Baru | Ukuran (Bytes) | Hash SHA256 (>1MB) |
|---|---|---|---|---|
| 1 | AUDIT_ROUND9_CLAUDE_FRAME_PACER_REPORT.md | docs\audit\R09\R09_antigravity_report_frame-pacer.md | 19066 | - |
| 2 | AUDIT_FIX_ROUND9_FRAME_PACER_REVIEW.md | docs\audit\R09\R09_claude_fix_frame-pacer-review.md | 34115 | - |
| 3 | AUDIT_ROUND10_CLAUDE_HARDENING_VERIFICATION.md | docs\audit\R10\R10_antigravity_report_hardening.md | 19909 | - |
| 4 | AUDIT_FIX_ROUND10_VERIFICATION_RECHECK.md | docs\audit\R10\R10_claude_fix_verification-recheck.md | 25086 | - |
| 5 | AUDIT_ROUND11_CLAUDE_DASHBOARD_VERIFICATION.md | docs\audit\R11\R11_antigravity_report_dashboard.md | 11212 | - |
| 6 | AUDIT_FIX_ROUND11_DASHBOARD_FULLTHREAD.md | docs\audit\R11\R11_claude_fix_dashboard-fullthread.md | 20985 | - |
| 7 | AUDIT_ROUND12_CLAUDE_STATIC_FPS_REPORT.md | docs\audit\R12\R12_antigravity_report_static-fps.md | 13603 | - |
| 8 | AUDIT_FIX_ROUND12_STATIC_FPS_STABILITY.md | docs\audit\R12\R12_claude_fix_static-fps-stability.md | 24188 | - |
| 9 | AUDIT_ROUND13_CLAUDE_TWEAKS_ROLLBACK_REPORT.md | docs\audit\R13\R13_antigravity_report_tweaks-rollback.md | 8946 | - |
| 10 | AUDIT_ROUND14_CLAUDE_TWEAKS_ROLLBACK_REPORT.md | docs\audit\R14\R14_antigravity_report_tweaks-rollback.md | 7627 | - |
| 11 | AUDIT_ROUND15_CLAUDE_SMART_DIAGNOSIS_REPORT.md | docs\audit\R15\R15_antigravity_report_smart-diagnosis.md | 6884 | - |
| 12 | RINGKASAN_PEMBARUAN_TERBARU.md | docs\audit\ringkasan\2026-10-09_ringkasan_R13-R15.md | 4123 | - |
| 13 | CLAUDE_BUG_HUNTING_DIRECTIVE.md | docs\audit\R16\R16_directive_bug-hunting.md | 8236 | - |
| 14 | AUDIT_FIX_ROUND16_DIRECTIVE_HUNT.md | docs\audit\R16\R16_claude_fix_directive-hunt.md | 25953 | - |
| 15 | docs\audit_history\AUDIT_FIX_ROUND4.md | docs\audit\R04\R04_claude_fix.md | 17945 | - |
| 16 | docs\audit_history\AUDIT_FIX_ROUND5_CRASH_JITTER.md | docs\audit\R05\R05_claude_fix_crash-jitter.md | 21743 | - |
| 17 | docs\audit_history\AUDIT_FIX_ROUND6_HARDENING.md | docs\audit\R06\R06_claude_fix_hardening.md | 35880 | - |
| 18 | docs\audit_history\AUDIT_HANDOVER_ROUND6.md | docs\audit\R06\R06_antigravity_report_handover.md | 17466 | - |
| 19 | archive\audit_reports_history\CLAUDE_RTSS_DUAL_PACER_AND_SYSTEM_AUDIT.md | docs\audit\R07\R07_directive_rtss-dual-pacer.md | 16195 | - |
| 20 | archive\audit_reports_history\AUDIT_FIX_ROUND7_RTSS_DUAL_PACER.md | docs\audit\R07\R07_claude_fix_rtss-dual-pacer.md | 37452 | - |
| 21 | archive\audit_reports_history\REPORT_AUDIT_ROUND7_FOR_CLAUDE.md | docs\audit\R08\R08_antigravity_report_round7.md | 15065 | - |
| 22 | archive\audit_reports_history\AUDIT_FIX_ROUND8_RTSS_RECHECK.md | docs\audit\R08\R08_claude_fix_rtss-recheck.md | 40161 | - |
| 23 | archive\audit_reports_history\CLAUDE_LOGIC_AUDIT_REPORT.md | docs\audit\R00_pra-round\CLAUDE_LOGIC_AUDIT_REPORT.md | 14225 | - |
| 24 | archive\audit_reports_history\CLAUDE_FRAMEPACER_STATIC_FPS_AUDIT.md | docs\audit\R00_pra-round\CLAUDE_FRAMEPACER_STATIC_FPS_AUDIT.md | 17816 | - |
| 25 | archive\audit_reports_history\CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md | docs\audit\R00_pra-round\CLAUDE_FRAMEPACER_STATIC_FPS_ROUND2_AUDIT.md | 23794 | - |
| 26 | archive\audit_reports_history\CLAUDE_DASHBOARD_STREAMING_FULLTHREAD_AUDIT.md | docs\audit\R00_pra-round\CLAUDE_DASHBOARD_STREAMING_FULLTHREAD_AUDIT.md | 13641 | - |
| 27 | archive\audit_reports_history\CLAUDE_DASHBOARD_AMD_WINDOWS_ROUND2_AUDIT.md | docs\audit\R00_pra-round\CLAUDE_DASHBOARD_AMD_WINDOWS_ROUND2_AUDIT.md | 9155 | - |
| 28 | docs\ARCHITECTURE.md | docs\arsitektur\ARCHITECTURE.md | 10854 | - |
| 29 | docs\API_CONTRACT.md | docs\arsitektur\API_CONTRACT.md | 7225 | - |
| 30 | docs\DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md | docs\arsitektur\DASHBOARD_FULL_THREAD_GAMING_EXPLAINER.md | 12376 | - |
| 31 | SPESIFIKASI_DAN_FITUR_LENGKAP.md | docs\arsitektur\SPESIFIKASI_DAN_FITUR_LENGKAP.md | 2670 | - |
| 32 | CARA_PAKAI_UNTUK_TEMAN.md | docs\pengguna\CARA_PAKAI_UNTUK_TEMAN.md | 4230 | - |
| 33 | PANDUAN_RINGKAS.txt | docs\pengguna\PANDUAN_RINGKAS.txt | 2010 | - |
| 34 | docs\frame_pacer_ab_results.md | docs\pengukuran\frame_pacer_ab_results.md | 4488 | - |
| 35 | ARAHAN_STRUKTUR_FOLDER_KERJA.md | docs\ARAHAN_STRUKTUR_FOLDER_KERJA.md | 14375 | - |
| 36 | Claude outputs | old usang\duplikat\Claude outputs | 0 | - |
| 37 | backups\RadeonBoost_GodTier_Backup_20261004_duplicate.rar | old usang\duplikat\RadeonBoost_GodTier_Backup_20261004_duplicate.rar | 61519119 | def83947cb0792fe9a4ad99228494c91dacef68a0f548c815e06d355f557c9f2 |
| 38 | core\rtss_backup | old usang\artefak_tes_core\rtss_backup | 0 | - |
| 39 | core\rtss_test_runtime | old usang\artefak_tes_core\rtss_test_runtime | 0 | - |
| 40 | RadeonBoost_Setup.spec | old usang\spec_lama\RadeonBoost_Setup.spec | 874 | - |
| 41 | archive\framepacer_pre_rtss | old usang\arsip_lama\framepacer_pre_rtss | 0 | - |
| 42 | ui\mini_overlay_original.pyc | old usang\pyc_tergantikan\ui\mini_overlay_original.pyc | 3429 | - |
| 43 | archive\audit_reports_history | old usang\arsip_lama\audit_reports_history | 0 | - |
| 44 | archive | old usang\arsip_lama\archive | 0 | - |
| 45 | docs\audit_history | old usang\arsip_lama\docs_audit_history | 0 | - |
| 46 | core\__init__.pyc | old usang\pyc_tergantikan\core\__init__.pyc | 125 | - |
| 47 | core\affinity_arbiter.pyc | old usang\pyc_tergantikan\core\affinity_arbiter.pyc | 14616 | - |
| 48 | core\amd_sam_optimizer.pyc | old usang\pyc_tergantikan\core\amd_sam_optimizer.pyc | 6804 | - |
| 49 | core\anti_stutter.pyc | old usang\pyc_tergantikan\core\anti_stutter.pyc | 13570 | - |
| 50 | core\audio_latency.pyc | old usang\pyc_tergantikan\core\audio_latency.pyc | 11972 | - |
| 51 | core\cstate_inhibitor.pyc | old usang\pyc_tergantikan\core\cstate_inhibitor.pyc | 3921 | - |
| 52 | core\defender_control.pyc | old usang\pyc_tergantikan\core\defender_control.pyc | 3501 | - |
| 53 | core\dxgi_hardware_sync.pyc | old usang\pyc_tergantikan\core\dxgi_hardware_sync.pyc | 12513 | - |
| 54 | core\dynamic_scheduler.pyc | old usang\pyc_tergantikan\core\dynamic_scheduler.pyc | 22547 | - |
| 55 | core\fast_zero_paging.pyc | old usang\pyc_tergantikan\core\fast_zero_paging.pyc | 3940 | - |
| 56 | core\flight_recorder.pyc | old usang\pyc_tergantikan\core\flight_recorder.pyc | 8507 | - |
| 57 | core\game_art_fetcher.pyc | old usang\pyc_tergantikan\core\game_art_fetcher.pyc | 8125 | - |
| 58 | core\gpu_clock_governor.pyc | old usang\pyc_tergantikan\core\gpu_clock_governor.pyc | 24061 | - |
| 59 | core\gpu_clock_lock.pyc | old usang\pyc_tergantikan\core\gpu_clock_lock.pyc | 10345 | - |
| 60 | core\hardware_present_engine.pyc | old usang\pyc_tergantikan\core\hardware_present_engine.pyc | 30767 | - |
| 61 | core\io_priority_engine.pyc | old usang\pyc_tergantikan\core\io_priority_engine.pyc | 4421 | - |
| 62 | core\msi_injector.pyc | old usang\pyc_tergantikan\core\msi_injector.pyc | 16671 | - |
| 63 | core\network_traffic.pyc | old usang\pyc_tergantikan\core\network_traffic.pyc | 15134 | - |
| 64 | core\realtime_game_sentinel.pyc | old usang\pyc_tergantikan\core\realtime_game_sentinel.pyc | 23914 | - |
| 65 | core\safe_exec.pyc | old usang\pyc_tergantikan\core\safe_exec.pyc | 2717 | - |
| 66 | core\shader_primer.pyc | old usang\pyc_tergantikan\core\shader_primer.pyc | 2634 | - |
| 67 | core\sound_feedback.pyc | old usang\pyc_tergantikan\core\sound_feedback.pyc | 1033 | - |
| 68 | core\streaming_zone_verifier.pyc | old usang\pyc_tergantikan\core\streaming_zone_verifier.pyc | 13599 | - |
| 69 | core\thermal_shield.pyc | old usang\pyc_tergantikan\core\thermal_shield.pyc | 1722 | - |
| 70 | core\timer_irq_lock.pyc | old usang\pyc_tergantikan\core\timer_irq_lock.pyc | 2489 | - |
| 71 | core\unreal_pipeline.pyc | old usang\pyc_tergantikan\core\unreal_pipeline.pyc | 2516 | - |
| 72 | ui\__init__.pyc | old usang\pyc_tergantikan\ui\__init__.pyc | 123 | - |
| 73 | ui\core_visualizer.pyc | old usang\pyc_tergantikan\ui\core_visualizer.pyc | 16883 | - |
| 74 | ui\diagnosis_wizard.pyc | old usang\pyc_tergantikan\ui\diagnosis_wizard.pyc | 41232 | - |
| 75 | ui\frametime_graph.pyc | old usang\pyc_tergantikan\ui\frametime_graph.pyc | 11672 | - |
| 76 | ui\lucide_icons.pyc | old usang\pyc_tergantikan\ui\lucide_icons.pyc | 12654 | - |
| 77 | ui\profile_config_dialog.pyc | old usang\pyc_tergantikan\ui\profile_config_dialog.pyc | 10654 | - |
| 78 | ui\toast.pyc | old usang\pyc_tergantikan\ui\toast.pyc | 5103 | - |