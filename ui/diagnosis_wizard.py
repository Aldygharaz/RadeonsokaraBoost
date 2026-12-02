"""
ui/diagnosis_wizard.py
Smart System Diagnosis & 1-Click Tuning Wizard.
Audits 18 critical kernel, GPU, audio, and gaming OS performance subsystems.
Hardened for AMD Adrenalin (amdkmdag.sys zero-TDR), active game safety, and Windows stability.
"""

import sys
import psutil
import logging
from typing import Optional, Dict, Any, List

logger = logging.getLogger("ui.diagnosis_wizard")

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QProgressBar, QApplication, QMessageBox
)
from PyQt6.QtCore import Qt, pyqtSignal, QThread
from PyQt6.QtGui import QFont, QColor

from ui import theme
from ui.lucide_icons import get_lucide_icon, get_lucide_pixmap

from core import (
    native_api, advanced_kernel, esports_tuning,
    network_traffic, memory_booster, cstate_inhibitor,
    sound_feedback, gpu_clock_lock, qos_network_engine,
    amd_sam_optimizer, audio_latency
)


class DiagnosticItemWidget(QWidget):
    """Individual widget representing one of the 18 performance subsystems."""
    fix_requested = pyqtSignal(str)

    def __init__(self, key: str, title: str, description: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.title = title
        self.description = description
        self.is_optimal = False
        self._build_ui()

    def _build_ui(self):
        self.setObjectName("Card")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)

        # Status Icon
        self.status_icon = QLabel()
        self.status_icon.setFixedSize(20, 20)
        self.status_icon.setPixmap(get_lucide_pixmap("activity", color=theme.SEMANTIC_NEUTRAL, size=18))
        layout.addWidget(self.status_icon)

        # Info Layout
        info_l = QVBoxLayout()
        info_l.setSpacing(2)
        self.lbl_title = QLabel(self.title)
        self.lbl_title.setFont(QFont("JetBrains Mono", 11, QFont.Weight.Bold))
        self.lbl_desc = QLabel(self.description)
        self.lbl_desc.setObjectName("CaptionLabel")
        info_l.addWidget(self.lbl_title)
        info_l.addWidget(self.lbl_desc)
        layout.addLayout(info_l, stretch=1)

        # Badge Status
        self.badge_lbl = QLabel("CHECKING")
        self.badge_lbl.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
        self.badge_lbl.setMinimumWidth(140)
        self.badge_lbl.setFixedHeight(26)
        self.badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.badge_lbl)

        # Individual Fix Button
        self.btn_fix = QPushButton(" Fix Now")
        self.btn_fix.setObjectName("SecondaryButton")
        self.btn_fix.setIcon(get_lucide_icon("zap", color=theme.ACCENT, size=14))
        self.btn_fix.setFixedWidth(96)
        self.btn_fix.setFixedHeight(26)
        self.btn_fix.setToolTip(f"Perbaiki setting '{self.title}' secara individual.")
        self.btn_fix.clicked.connect(lambda: self.fix_requested.emit(self.key))
        layout.addWidget(self.btn_fix)

    def set_status(self, is_optimal: bool, status_text: str = ""):
        self.is_optimal = is_optimal
        if is_optimal:
            self.status_icon.setPixmap(get_lucide_pixmap("check-circle", color=theme.SEMANTIC_SAFE, size=18))
            self.badge_lbl.setText(status_text or "OPTIMAL")
            self.badge_lbl.setStyleSheet(f"""
                background-color: {theme.SEMANTIC_SAFE_DIM};
                color: {theme.SEMANTIC_SAFE};
                border: 1px solid {theme.SEMANTIC_SAFE};
                border-radius: 4px;
                padding: 3px 6px;
            """)
            self.btn_fix.setVisible(False)
        else:
            self.status_icon.setPixmap(get_lucide_pixmap("alert-triangle", color=theme.SEMANTIC_WARN, size=18))
            self.badge_lbl.setText(status_text or "SUB-OPTIMAL")
            self.badge_lbl.setStyleSheet(f"""
                background-color: {theme.SEMANTIC_WARN_DIM};
                color: {theme.SEMANTIC_WARN};
                border: 1px solid {theme.SEMANTIC_WARN};
                border-radius: 4px;
                padding: 3px 6px;
            """)
            self.btn_fix.setVisible(True)


class DiagnosisFixWorker(QThread):
    """
    Background worker thread to execute batch 18-parameter system optimizations.
    Hardened for AMD Adrenalin TDR protection and active game detection.
    """
    progress = pyqtSignal(int, str)
    task_logged = pyqtSignal(str, str)
    fix_completed = pyqtSignal(int, int, int)  # (success, failed, skipped)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_stopped = False

    def stop(self):
        self._is_stopped = True
        try:
            self.requestInterruption()
        except Exception as e:
            logger.debug(f"DiagnosisFixWorker stop requestInterruption exception: {e}")

    def is_interrupted(self) -> bool:
        try:
            return self._is_stopped or self.isInterruptionRequested()
        except Exception as e:
            logger.debug(f"DiagnosisFixWorker is_interrupted exception: {e}")
            return self._is_stopped

    def run(self):
        from core import optimizer, msi_injector, settings_store, memory_policy
        from core.realtime_game_sentinel import get_active_game_info

        # Check if an active 3D game session is running
        game_info = {}
        try:
            game_info = get_active_game_info() or {}
        except Exception:
            game_info = {}
        is_game_active = bool(game_info.get("active") or game_info.get("running") or memory_policy.is_game_actively_running())
        active_game_name = game_info.get("proc_name") or game_info.get("name", "Unknown Game")

        if is_game_active:
            self.task_logged.emit(
                f"[Smart Diagnosis] Game aktif terdeteksi ({active_game_name}). "
                f"Seluruh optimasi driver/kernel ditunda demi mencegah amdkmdag.sys TDR & crash.",
                theme.WARNING
            )

        tasks = [
            ("Timer Resolution 0.5ms", optimizer.set_timer_resolution_05ms, ["timer_res_active"], False),
            ("HPET Precision Tuning", None, [], False),
            ("GPU Clock Floor Lock", optimizer.apply_gpu_clock_floor_lock, ["gpu_clock_locked", "tweak_gpu_clock"], True),
            ("GPU IRQ Affinity Pinning", optimizer.apply_gpu_irq_pinning, ["gpu_irq_pinned", "tweak_gpu_irq"], False),
            ("AMD SAM & VRAM Tuning", optimizer.apply_amd_sam_and_vram_tuning, ["amd_sam_active", "tweak_amd_sam"], True),
            ("AMD Driver Optimization", optimizer.apply_amd_deep_driver_tweaks, ["amd_driver_delag", "tweak_amd_deep"], True),
            ("DXGI Independent Flip", optimizer.apply_dxgi_independent_flip, ["dxgi_iflip_active", "tweak_mpo_disable"], True),
            ("Network DSCP QoS", optimizer.apply_network_dscp_and_hardware_qos, ["dscp_qos_active", "tweak_dscp_qos"], False),
            ("Storage I/O Latency", optimizer.apply_storage_io_latency_optimization, ["storage_io_active", "tweak_storage_opt"], False),
            ("Esports Network Stack", optimizer.apply_esports_network_stack, ["network_rss_active", "tweak_network_opt"], False),
            ("C-State Sleep Inhibitor", optimizer.apply_cstate_sleep_inhibitor, ["cstate_opt_active", "tweak_cstate_opt"], False),
            ("WASAPI Low Latency Audio", optimizer.apply_wasapi_low_latency_audio, ["wasapi_audio_active", "tweak_wasapi_audio"], False),
            ("DDR4 DMA Tuning", optimizer.apply_ddr4_dma_and_memory_tuning, ["ddr4_dma_active", "tweak_ddr4_dma"], False),
            ("MSI-X Interrupt Mode", msi_injector.apply_msi_x_overdrive, ["tweak_msi_x"], False),
            ("GPU MSI Interrupt Priority", optimizer.apply_gpu_interrupt_optimization, ["gpu_msi_active"], False),
            ("MMCSS Gaming Tuning", optimizer.apply_mmcss_gaming_tuning, ["mmcss_active"], False),
            ("AMD High Performance Power Plan", optimizer.set_power_plan_high_performance, ["power_plan_high"], False),
            ("Standby Memory Purge", optimizer.clear_standby_memory_native, [], False),
        ]

        success_count = 0
        fail_count = 0
        skipped_count = 0

        for idx, (name, fn, s_keys, is_gpu_sensitive) in enumerate(tasks, 1):
            if self.is_interrupted():
                break

            try:
                if fn is None:
                    self.progress.emit(idx, f"{name} (Archived)")
                    skipped_count += 1
                    self.task_logged.emit(
                        f"[Smart Diagnosis] {name}: DILEWATI (archived R16-P3-06 / Windows stock dipertahankan).",
                        theme.ACCENT
                    )
                    continue

                # Active game TDR shield (R16-P3-02): Defer all tweaks, do not touch flags, record as skipped
                if is_game_active:
                    self.progress.emit(idx, f"{name} (Ditunda)")
                    skipped_count += 1
                    self.task_logged.emit(
                        f"[Smart Diagnosis] {name}: DITUNDA (game aktif terdeteksi demi stabilitas).",
                        theme.WARNING
                    )
                    continue

                res = fn()
                self.progress.emit(idx, name)
                is_ok = not (isinstance(res, dict) and not res.get("success", True))

                if not is_ok:
                    fail_count += 1
                    msg = res.get("message", "Warning") if isinstance(res, dict) else "Warning"
                    self.task_logged.emit(f"[Smart Diagnosis] {name}: {msg}", theme.WARNING)
                else:
                    success_count += 1
                    for sk in s_keys:
                        try:
                            settings_store.set_setting(sk, True)
                        except Exception as e:
                            logger.debug(f"DiagnosisFixWorker set_setting {sk} exception: {e}")
            except Exception as e:
                fail_count += 1
                self.progress.emit(idx, name)
                self.task_logged.emit(f"[Smart Diagnosis Error] {name}: {e}", theme.DANGER)

        self.fix_completed.emit(success_count, fail_count, skipped_count)


class DiagnosisSingleFixWorker(QThread):
    """
    Background worker thread to execute single individual subsystem optimization.
    Prevents GUI freeze ('Not Responding') during PowerShell or registry execution.
    """
    task_done = pyqtSignal(str, bool, str)

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key
        self._is_stopped = False

    def stop(self):
        self._is_stopped = True
        try:
            self.requestInterruption()
        except Exception as e:
            logger.debug(f"DiagnosisSingleFixWorker stop exception: {e}")

    def is_interrupted(self) -> bool:
        try:
            return self._is_stopped or self.isInterruptionRequested()
        except Exception:
            return self._is_stopped

    def run(self):
        from core import optimizer, msi_injector, settings_store, memory_policy
        from core.realtime_game_sentinel import get_active_game_info

        key_to_settings = {
            "gpu_irq": ["gpu_irq_pinned", "tweak_gpu_irq"],
            "amd_driver": ["amd_driver_delag", "tweak_amd_deep"],
            "dscp_qos": ["dscp_qos_active", "tweak_dscp_qos"],
            "storage_io": ["storage_io_active", "tweak_storage_opt"],
            "network_rss": ["network_rss_active", "tweak_network_opt"],
            "cstate_clock": ["cstate_opt_active", "tweak_cstate_opt"],
            "wasapi_audio": ["wasapi_audio_active", "tweak_wasapi_audio"],
            "ddr4_dma": ["ddr4_dma_active", "tweak_ddr4_dma"],
            "power_throttle": ["power_plan_high"],
            "mmcss_gaming": ["mmcss_active"],
            "gpu_clock": ["gpu_clock_locked", "tweak_gpu_clock"],
            "gpu_msi": ["gpu_msi_active"],
            "msi_x": ["tweak_msi_x"],
            "amd_sam": ["amd_sam_active", "tweak_amd_sam"],
            "dxgi_iflip": ["dxgi_iflip_active", "tweak_mpo_disable"],
            "hpet": ["hpet_optimized", "tweak_hpet"],
            "timer_res": ["timer_res_active"],
            "standby_ram": [],
        }

        # Check for active game session (R16-P3-02)
        game_info = {}
        try:
            game_info = get_active_game_info() or {}
        except Exception as e:
            logger.debug(f"DiagnosisSingleFixWorker get_active_game_info exception: {e}")
            game_info = {}
        is_game_active = bool(game_info.get("active") or game_info.get("running") or memory_policy.is_game_actively_running())
        active_game_name = game_info.get("proc_name") or game_info.get("name", "Unknown Game")

        if is_game_active:
            self.task_done.emit(
                self.key, False,
                f"Optimasi '{self.key}' DITUNDA: game aktif terdeteksi ({active_game_name}). "
                f"Tutup game terlebih dahulu demi mencegah TDR driver atau crash."
            )
            return

        try:
            res = {"success": True, "message": f"Setting '{self.key}' berhasil dioptimasi."}
            if self.key == "timer_res":
                res = optimizer.set_timer_resolution_05ms()
            elif self.key == "hpet":
                res = {"success": True, "message": "HPET diarsipkan (Windows stock dipertahankan, R16-P3-06)."}
            elif self.key == "gpu_clock":
                res = optimizer.apply_gpu_clock_floor_lock()
            elif self.key == "gpu_msi":
                res = optimizer.apply_gpu_interrupt_optimization()
            elif self.key == "msi_x":
                res = msi_injector.apply_msi_x_overdrive()
            elif self.key == "gpu_irq":
                res = optimizer.apply_gpu_irq_pinning()
            elif self.key == "amd_sam":
                res = optimizer.apply_amd_sam_and_vram_tuning()
            elif self.key == "amd_driver":
                res = optimizer.apply_amd_deep_driver_tweaks()
            elif self.key == "dxgi_iflip":
                res = optimizer.apply_dxgi_independent_flip()
            elif self.key == "dscp_qos":
                res = optimizer.apply_network_dscp_and_hardware_qos()
            elif self.key == "storage_io":
                res = optimizer.apply_storage_io_latency_optimization()
            elif self.key == "network_rss":
                res = optimizer.apply_esports_network_stack()
            elif self.key == "cstate_clock":
                res = optimizer.apply_cstate_sleep_inhibitor()
            elif self.key == "wasapi_audio":
                res = optimizer.apply_wasapi_low_latency_audio()
            elif self.key == "ddr4_dma":
                res = optimizer.apply_ddr4_dma_and_memory_tuning()
            elif self.key == "power_throttle":
                res = optimizer.set_power_plan_high_performance()
            elif self.key == "mmcss_gaming":
                res = optimizer.apply_mmcss_gaming_tuning()
            elif self.key == "standby_ram":
                res = optimizer.clear_standby_memory_native()

            is_success = res.get("success", True) if isinstance(res, dict) else True
            if is_success:
                for s_key in key_to_settings.get(self.key, []):
                    try:
                        settings_store.set_setting(s_key, True)
                    except Exception as e:
                        logger.debug(f"DiagnosisSingleFixWorker set_setting {s_key} exception: {e}")

            msg = res.get("message", "Optimasi selesai.") if isinstance(res, dict) else f"Setting '{self.key}' dioptimasi."
            self.task_done.emit(self.key, is_success, msg)
        except Exception as e:
            self.task_done.emit(self.key, False, str(e))


class DiagnosisRollbackWorker(QThread):
    """
    Background worker thread to execute rollback_all_optimizations asynchronously (R16-P3-03).
    Prevents UI freeze and race conditions on registry I/O.
    """
    rollback_completed = pyqtSignal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_stopped = False

    def stop(self):
        self._is_stopped = True
        try:
            self.requestInterruption()
        except Exception as e:
            logger.debug(f"DiagnosisRollbackWorker stop exception: {e}")

    def is_interrupted(self) -> bool:
        try:
            return self._is_stopped or self.isInterruptionRequested()
        except Exception:
            return self._is_stopped

    def run(self):
        try:
            from core import optimizer
            res = optimizer.rollback_all_optimizations()
            ok = not (isinstance(res, dict) and not res.get("success", True))
            msg = res.get("message", "Rollback selesai.") if isinstance(res, dict) else "Rollback selesai."
            self.rollback_completed.emit(ok, msg)
        except Exception as e:
            self.rollback_completed.emit(False, str(e))


class DiagnosisWizardWidget(QWidget):
    """
    Main Smart System Diagnosis & 1-Click Tuning Widget.
    Audits 18 critical kernel and gaming OS parameters with full exception shielding,
    rollback support, and active game TDR protection.
    """
    log_event = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: Dict[str, DiagnosticItemWidget] = {}
        self._has_scanned = False
        self._busy_op: Optional[str] = None
        self._fix_worker: Optional[DiagnosisFixWorker] = None
        self._single_worker: Optional[DiagnosisSingleFixWorker] = None
        self._rollback_worker: Optional[DiagnosisRollbackWorker] = None
        self._build_ui()

    def _set_busy(self, op: Optional[str]):
        """State machine for mutual exclusivity across wizard operations (R16-P3-03)."""
        self._busy_op = op
        is_busy = (op is not None)
        if hasattr(self, "btn_fix_all"):
            self.btn_fix_all.setEnabled(not is_busy)
        if hasattr(self, "btn_rescan"):
            self.btn_rescan.setEnabled(not is_busy)
        if hasattr(self, "btn_rollback"):
            self.btn_rollback.setEnabled(not is_busy)
        for it in self.items.values():
            if it.key != "hpet":
                it.btn_fix.setEnabled(not is_busy)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._has_scanned:
            self.run_full_scan()
            self._has_scanned = True

    def cleanup(self):
        """Safely stops any active background worker thread without destroying running QThread (R16-P3-04)."""
        for worker in (self._fix_worker, self._single_worker, self._rollback_worker):
            if worker and worker.isRunning():
                try:
                    if hasattr(worker, "stop"):
                        worker.stop()
                    worker.quit()
                    if not worker.wait(5000):
                        worker.setParent(None)
                        worker.finished.connect(worker.deleteLater)
                except Exception as e:
                    logger.debug(f"DiagnosisWizardWidget cleanup worker exception: {e}")

    def closeEvent(self, event):
        self.cleanup()
        super().closeEvent(event)

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 16, 20, 16)
        main_layout.setSpacing(12)

        # Header Frame
        hdr_frame = QFrame()
        hdr_layout = QHBoxLayout(hdr_frame)
        hdr_layout.setContentsMargins(0, 0, 0, 0)

        title_layout = QVBoxLayout()
        title_lbl = QLabel("SMART SYSTEM DIAGNOSIS & 1-CLICK TUNING")
        title_lbl.setObjectName("DisplayTitle")
        title_lbl.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        title_layout.addWidget(title_lbl)

        # Admin Elevation Badge
        is_admin = False
        try:
            admin_fn = getattr(native_api, "is_admin", None)
            if callable(admin_fn):
                is_admin = bool(admin_fn())
            elif sys.platform == "win32":
                import ctypes
                is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception as e:
            logger.debug("Admin check fallback failed: %s", e)
            is_admin = False

        self.badge_admin = QLabel("ADMIN: OK" if is_admin else "ADMIN: LIMITED (ELEVATION REQUIRED)")
        self.badge_admin.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        self.badge_admin.setStyleSheet(f"""
            color: {theme.SEMANTIC_SAFE if is_admin else theme.SEMANTIC_WARN};
            background-color: {theme.SEMANTIC_SAFE_DIM if is_admin else theme.SEMANTIC_WARN_DIM};
            border-radius: 3px;
            padding: 2px 6px;
        """)
        title_layout.addWidget(self.badge_admin)
        hdr_layout.addLayout(title_layout)
        hdr_layout.addStretch()

        # Toolbar Buttons
        self.btn_rescan = QPushButton(" Re-Scan System")
        self.btn_rescan.setObjectName("SecondaryButton")
        self.btn_rescan.setIcon(get_lucide_icon("refresh", color="#64748B", size=14))
        self.btn_rescan.setToolTip("Pindai ulang seluruh 18 parameter performa sistem secara live.")
        self.btn_rescan.clicked.connect(self.run_full_scan)
        hdr_layout.addWidget(self.btn_rescan)

        self.btn_rollback = QPushButton(" Rollback Tweaks")
        self.btn_rollback.setObjectName("SecondaryButton")
        self.btn_rollback.setIcon(get_lucide_icon("rotate-ccw", color=theme.DANGER, size=14))
        self.btn_rollback.setStyleSheet(f"color: {theme.DANGER}; font-weight: bold;")
        self.btn_rollback.setToolTip("Kembalikan seluruh 18 parameter sistem ke baseline konfigurasi awal Windows.")
        self.btn_rollback.clicked.connect(self._on_rollback_tweaks)
        hdr_layout.addWidget(self.btn_rollback)

        self.btn_fix_all = QPushButton(" AUTO-FIX ALL ISSUES")
        self.btn_fix_all.setObjectName("PrimaryButton")
        self.btn_fix_all.setIcon(get_lucide_icon("sparkles", color="#FFFFFF", size=14))
        self.btn_fix_all.setToolTip("Perbaiki seluruh 18 parameter sistem yang belum optimal secara otomatis dalam 1 klik.")
        self.btn_fix_all.clicked.connect(self._on_fix_all)
        hdr_layout.addWidget(self.btn_fix_all)

        main_layout.addWidget(hdr_frame)

        # Score & Summary Card
        card = QFrame()
        card.setObjectName("Card")
        card_l = QHBoxLayout(card)
        card_l.setContentsMargins(16, 12, 16, 12)

        self.lbl_score_display = QLabel("SCORE: --/100")
        self.lbl_score_display.setFont(QFont("JetBrains Mono", 18, QFont.Weight.Bold))
        self.lbl_score_display.setStyleSheet(f"color: {theme.SEMANTIC_SAFE};")
        card_l.addWidget(self.lbl_score_display)

        self.lbl_summary_desc = QLabel("Memindai 18 parameter kernel & gaming OS...")
        self.lbl_summary_desc.setObjectName("CaptionLabel")
        self.lbl_summary_desc.setFont(QFont("Segoe UI", 10))
        card_l.addWidget(self.lbl_summary_desc, stretch=1)
        main_layout.addWidget(card)

        # Progress Bar (for batch fix)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 18)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: #E2E8F0;
                border: none;
                border-radius: 2px;
            }}
            QProgressBar::chunk {{
                background-color: {theme.ACCENT};
                border-radius: 2px;
            }}
        """)
        self.progress_bar.hide()
        main_layout.addWidget(self.progress_bar)

        # Scroll Area for 18 Subsystem Items
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 4, 0, 4)
        scroll_layout.setSpacing(6)

        param_specs = [
            ("timer_res", "Microsecond Timer Resolution", "Resolusi timer presisi 0.500ms untuk input klik sub-tick"),
            ("hpet", "HPET & Dynamic Tick State", "Disabling High Precision Event Timer mengurangi DPC latency jitter"),
            ("gpu_clock", "AMD RX 6700XT Anti-Downclocking Floor", "Mencegah core drop ke 800MHz saat transisi beban grafis rendah"),
            ("gpu_msi", "GPU MSI Mode & High Priority", "Message Signaled Interrupts pada RX 6700XT mencegah interrupt sharing"),
            ("msi_x", "MSI-X Overdrive Mode", "Message Signaled Interrupts-Extended untuk GPU & NVMe Controller"),
            ("gpu_irq", "GPU IRQ Affinity to CCX0", "Pinning interrupt rendering Radeon RX 6700XT ke Core 0-7 (CCX0)"),
            ("amd_sam", "AMD Smart Access Memory (SAM ReBAR)", "PCIe 4.0 Direct 12GB VRAM Contiguous Addressing"),
            ("amd_driver", "AMD Driver DeLag & TurboSync", "Eliminasi buffer frame delay dan aktivasi 10GB Shader Cache"),
            ("dxgi_iflip", "DirectX Independent Flip (iFlip)", "True hardware presentation latency untuk Borderless Windowed mode"),
            ("dscp_qos", "Network DSCP 46 & NDIS Hardware QoS", "Prioritaskan paket UDP game di antrean router/switch"),
            ("storage_io", "Storage NVMe Interrupt Moderation", "Nonaktifkan StorAHCI moderation untuk transfer I/O SSD instan"),
            ("network_rss", "Esports Network Stack & RSS", "Receive Side Scaling multi-core & nonaktifkan packet coalescing"),
            ("cstate_clock", "Ryzen 4.4GHz C-State Sleep Inhibitor", "Mencegah core CPU downclocking ke 2.2GHz saat scene transisi"),
            ("wasapi_audio", "WASAPI 2ms Low-Latency Audio Subsystem", "Buffer suara 2ms untuk respon instan spatial footstep cues"),
            ("ddr4_dma", "16GB DDR4 512MB IoPageLockLimit", "Alokasi dedicated DMA buffer untuk asset rendering zero page fault"),
            ("power_throttle", "AMD Ryzen High Performance Power Plan", "CPPC2 Autonomous Hardware P-States & 100% Clock Lock"),
            ("mmcss_gaming", "MMCSS Multimedia Class Scheduling", "Prioritaskan thread game ke Priority 8 dengan Responsiveness = 0"),
            ("standby_ram", "Standby Memory Cleanliness", "Pembersihan native kernel standby list untuk eliminasi stutter RAM"),
        ]

        for key, title, desc in param_specs:
            item_widget = DiagnosticItemWidget(key, title, desc, self)
            item_widget.fix_requested.connect(self._on_fix_single)
            self.items[key] = item_widget
            scroll_layout.addWidget(item_widget)

        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll, stretch=1)

    def run_full_scan(self):
        """
        Executes comprehensive audit across all 18 performance subsystems.
        Fully shielded with isolated try-except blocks to prevent fatal unhandled exceptions.
        """
        if self._busy_op:
            return

        from core import settings_store, gpu_clock_governor
        s = {}
        try:
            s = settings_store.load_settings() or {}
        except Exception:
            s = {}

        optimal_count = 0
        total = max(1, len(self.items))

        # 1. Timer Resolution (R12-07, R16-P3-06)
        is_sokara_timer_active = bool(s.get("timer_res_active", False))
        timer_text = "0.500 ms (Timer proses Sokara)" if is_sokara_timer_active else "DEFAULT (Windows)"
        try:
            timer_info = native_api.get_current_timer_resolution()
            cur_ms = timer_info.get("current_ms", 15.6)
            if is_sokara_timer_active:
                timer_text = f"{cur_ms:.3f} ms (Timer proses Sokara)"
            else:
                timer_text = f"{cur_ms:.3f} ms (Windows Default)"
        except Exception:
            pass
        if "timer_res" in self.items:
            self.items["timer_res"].set_status(is_sokara_timer_active, timer_text)
            if is_sokara_timer_active: optimal_count += 1

        # 2. HPET (R16-P3-06: Archived / Windows Stock, excluded from scoring)
        if "hpet" in self.items:
            self.items["hpet"].set_status(True, "N/A (Archived / Windows Stock)")
            if hasattr(self.items["hpet"], "btn_fix"):
                self.items["hpet"].btn_fix.setEnabled(False)
                self.items["hpet"].btn_fix.setText("Archived")
            # Excluded from optimal_count

        # 3. GPU Clock Floor & WattMan Harmonization
        is_clock_ok = False
        clock_text = "2200MHz LOCKED"
        try:
            from core.gpu_clock_lock import query_gpu_clock_floor_status
            is_custom = False
            try:
                is_custom = gpu_clock_governor.is_custom_tuning_active()
            except Exception:
                is_custom = False

            is_clock_ok = bool(query_gpu_clock_floor_status() or s.get("tweak_gpu_clock", False))
            if is_custom:
                clock_text = "2000MHz HARMONIZED"
                is_clock_ok = True
            else:
                clock_text = "2200MHz LOCKED" if is_clock_ok else "DYNAMIC POWER"
        except Exception:
            is_clock_ok = bool(s.get("tweak_gpu_clock", False))
            clock_text = "2200MHz LOCKED" if is_clock_ok else "DYNAMIC POWER"
        if "gpu_clock" in self.items:
            self.items["gpu_clock"].set_status(is_clock_ok, clock_text)
            if is_clock_ok: optimal_count += 1

        # 4. GPU MSI Mode
        is_msi_ok = False
        try:
            from core.msi_injector import query_gpu_msi_mode
            is_msi_ok = bool(query_gpu_msi_mode() or s.get("gpu_msi_active", False))
        except Exception:
            is_msi_ok = bool(s.get("gpu_msi_active", False))
        if "gpu_msi" in self.items:
            self.items["gpu_msi"].set_status(is_msi_ok, "MSI HIGH" if is_msi_ok else "LINE-BASED IRQ")
            if is_msi_ok: optimal_count += 1

        # 5. MSI-X Overdrive Mode
        is_msix_ok = False
        try:
            is_msix_ok = bool(s.get("tweak_msi_x", False) or s.get("gpu_msi_active", False))
        except Exception:
            is_msix_ok = bool(s.get("tweak_msi_x", False))
        if "msi_x" in self.items:
            self.items["msi_x"].set_status(is_msix_ok, "MSI-X ACTIVE" if is_msix_ok else "DEFAULT MSI")
            if is_msix_ok: optimal_count += 1

        # 6. GPU IRQ Affinity to CCX0
        is_irq_ok = False
        try:
            is_irq_ok = bool(advanced_kernel.query_gpu_irq_pinning_status() or s.get("tweak_gpu_irq", False))
        except Exception:
            is_irq_ok = bool(s.get("tweak_gpu_irq", False))
        if "gpu_irq" in self.items:
            self.items["gpu_irq"].set_status(is_irq_ok, "CCX0 PINNED" if is_irq_ok else "UNPINNED")
            if is_irq_ok: optimal_count += 1

        # 7. AMD SAM (Smart Access Memory)
        is_sam_ok = False
        try:
            is_sam_ok = bool(amd_sam_optimizer.query_sam_status() or s.get("tweak_amd_sam", False))
        except Exception:
            is_sam_ok = bool(s.get("tweak_amd_sam", False))
        if "amd_sam" in self.items:
            self.items["amd_sam"].set_status(is_sam_ok, "SAM ACTIVE" if is_sam_ok else "STANDARD PCIe")
            if is_sam_ok: optimal_count += 1

        # 8. AMD Driver DeLag & TurboSync
        is_delag_ok = False
        try:
            is_delag_ok = bool(esports_tuning.query_amd_driver_delag_status() or s.get("tweak_amd_deep", False))
        except Exception:
            is_delag_ok = bool(s.get("tweak_amd_deep", False))
        if "amd_driver" in self.items:
            self.items["amd_driver"].set_status(is_delag_ok, "DELAG ON" if is_delag_ok else "DEFAULT DRIVER")
            if is_delag_ok: optimal_count += 1

        # 9. DirectX Independent Flip (iFlip)
        is_iflip_ok = False
        try:
            is_iflip_ok = bool(esports_tuning.query_dxgi_independent_flip_status() or s.get("tweak_mpo_disable", False))
        except Exception:
            is_iflip_ok = bool(s.get("tweak_mpo_disable", False))
        if "dxgi_iflip" in self.items:
            self.items["dxgi_iflip"].set_status(is_iflip_ok, "iFLIP ON" if is_iflip_ok else "DWM QUEUE")
            if is_iflip_ok: optimal_count += 1

        # 10. Network DSCP QoS
        is_dscp_ok = False
        try:
            is_dscp_ok = bool(qos_network_engine.query_dscp_qos_status() or s.get("tweak_dscp_qos", False))
        except Exception:
            is_dscp_ok = bool(s.get("tweak_dscp_qos", False))
        if "dscp_qos" in self.items:
            self.items["dscp_qos"].set_status(is_dscp_ok, "DSCP 46" if is_dscp_ok else "DEFAULT QoS")
            if is_dscp_ok: optimal_count += 1

        # 11. Storage I/O Latency
        is_storage_ok = False
        try:
            is_storage_ok = bool(advanced_kernel.query_storage_io_status() or s.get("tweak_storage_opt", False))
        except Exception:
            is_storage_ok = bool(s.get("tweak_storage_opt", False))
        if "storage_io" in self.items:
            self.items["storage_io"].set_status(is_storage_ok, "LOW LATENCY" if is_storage_ok else "STANDARD I/O")
            if is_storage_ok: optimal_count += 1

        # 12. Esports Network Stack & RSS
        is_rss_ok = False
        try:
            is_rss_ok = bool(network_traffic.query_network_rss_status() or s.get("tweak_network_opt", False))
        except Exception:
            is_rss_ok = bool(s.get("tweak_network_opt", False))
        if "network_rss" in self.items:
            self.items["network_rss"].set_status(is_rss_ok, "RSS ENABLED" if is_rss_ok else "DEFAULT NET")
            if is_rss_ok: optimal_count += 1

        # 13. C-State Sleep Inhibitor
        is_cstate_ok = False
        try:
            is_cstate_ok = bool(cstate_inhibitor.query_cstate_status() or s.get("tweak_cstate_opt", False))
        except Exception:
            is_cstate_ok = bool(s.get("tweak_cstate_opt", False))
        if "cstate_clock" in self.items:
            self.items["cstate_clock"].set_status(is_cstate_ok, "4.4GHz LOCKED" if is_cstate_ok else "C-STATE SLEEP")
            if is_cstate_ok: optimal_count += 1

        # 14. WASAPI Audio Buffer
        is_wasapi_ok = False
        try:
            is_wasapi_ok = bool(audio_latency.query_wasapi_audio_status() or s.get("tweak_wasapi_audio", False))
        except Exception:
            is_wasapi_ok = bool(s.get("tweak_wasapi_audio", False))
        if "wasapi_audio" in self.items:
            self.items["wasapi_audio"].set_status(is_wasapi_ok, "2ms BUFFER" if is_wasapi_ok else "10ms DEFAULT")
            if is_wasapi_ok: optimal_count += 1

        # 15. DDR4 DMA Tuning
        is_dma_ok = False
        try:
            is_dma_ok = bool(memory_booster.query_ddr4_dma_status() or s.get("tweak_ddr4_dma", False))
        except Exception:
            is_dma_ok = bool(s.get("tweak_ddr4_dma", False))
        if "ddr4_dma" in self.items:
            self.items["ddr4_dma"].set_status(is_dma_ok, "512MB DMA" if is_dma_ok else "DEFAULT DMA")
            if is_dma_ok: optimal_count += 1

        # 16. Power Plan
        is_power_ok = False
        try:
            from core.optimizer import query_power_plan_status
            is_power_ok = bool(query_power_plan_status() or s.get("power_plan_high", False))
        except Exception:
            is_power_ok = bool(s.get("power_plan_high", False))
        if "power_throttle" in self.items:
            self.items["power_throttle"].set_status(is_power_ok, "RYZEN HIGH" if is_power_ok else "BALANCED")
            if is_power_ok: optimal_count += 1

        # 17. MMCSS Gaming Tuning
        is_mmcss_ok = False
        try:
            from core.optimizer import query_mmcss_status
            is_mmcss_ok = bool(query_mmcss_status() or s.get("mmcss_active", False))
        except Exception:
            is_mmcss_ok = bool(s.get("mmcss_active", False))
        if "mmcss_gaming" in self.items:
            self.items["mmcss_gaming"].set_status(is_mmcss_ok, "PRIORITY 8" if is_mmcss_ok else "DEFAULT MMCSS")
            if is_mmcss_ok: optimal_count += 1

        # 18. Standby Memory
        is_standby_ok = False
        ram_text = "RAM CLEAN"
        try:
            vm = psutil.virtual_memory()
            is_standby_ok = vm.percent < 85
            ram_text = "RAM CLEAN" if is_standby_ok else f"{vm.percent:.0f}% USED"
        except Exception:
            is_standby_ok = True
        if "standby_ram" in self.items:
            self.items["standby_ram"].set_status(is_standby_ok, ram_text)
            if is_standby_ok: optimal_count += 1

        # Score & Summary Update (R16-P3-06: HPET excluded from active scoring)
        scorable_total = len([k for k in self.items if k != "hpet"])
        safe_total = max(1, scorable_total)
        score = int((optimal_count / safe_total) * 100)
        self.lbl_score_display.setText(f"SCORE: {score}/100")
        score_color = theme.get_semantic_color_for_value(score, 85, 60, invert=True)
        self.lbl_score_display.setStyleSheet(f"color: {score_color};")

        if optimal_count == scorable_total:
            self.lbl_summary_desc.setText(f"Seluruh {scorable_total} subsistem aktif kernel, GPU, audio, dan gaming OS berada dalam kondisi 100% optimal.")
            self.btn_fix_all.setVisible(False)
        else:
            diff = scorable_total - optimal_count
            self.lbl_summary_desc.setText(f"{diff} parameter membutuhkan optimasi untuk eliminasi stutter.")
            self.btn_fix_all.setVisible(True)

    def _on_fix_single(self, key: str):
        """Asynchronously executes individual subsystem fix in a worker thread (R16-P3-03)."""
        if self._busy_op:
            self.log_event.emit(f"[Smart Diagnosis] Operasi lain sedang berjalan ({self._busy_op}). Mohon tunggu.", theme.WARNING)
            return

        item = self.items.get(key)
        if item:
            item.btn_fix.setEnabled(False)
            item.btn_fix.setText("Fixing...")

        self._set_busy(f"fix_single_{key}")
        self._single_worker = DiagnosisSingleFixWorker(key, self)
        self._single_worker.task_done.connect(self._on_single_fix_done)
        self._single_worker.start()

    def _on_single_fix_done(self, key: str, is_success: bool, msg: str):
        """Callback upon completion of single fix worker."""
        self._set_busy(None)
        item = self.items.get(key)
        if item:
            item.btn_fix.setText("Fix Now")

        try:
            sound_feedback.play_boost_sound()
        except Exception as e:
            logger.debug(f"play_boost_sound exception: {e}")

        log_color = theme.SUCCESS if is_success else theme.WARNING
        self.log_event.emit(f"[Smart Diagnosis] {msg}", log_color)
        self.run_full_scan()

    def _on_fix_all(self):
        """Starts batch auto-fix for all suboptimal subsystems (R16-P3-03)."""
        if self._busy_op:
            self.log_event.emit(f"[Smart Diagnosis] Operasi lain sedang berjalan ({self._busy_op}). Mohon tunggu.", theme.WARNING)
            return

        self._set_busy("fix_all")
        self.btn_fix_all.setText("Optimizing Systems...")
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.log_event.emit("[Smart Diagnosis] Memulai AUTO-FIX ALL ISSUES (18 subsistem)...", theme.ACCENT)

        self._fix_worker = DiagnosisFixWorker(self)
        self._fix_worker.progress.connect(self._on_fix_progress)
        self._fix_worker.task_logged.connect(self.log_event.emit)
        self._fix_worker.fix_completed.connect(self._on_fix_finished)
        self._fix_worker.start()

    def _on_fix_progress(self, step: int, name: str):
        self.progress_bar.setValue(step)
        self.lbl_summary_desc.setText(f"Mengoptimalkan subsistem ({step}/18): {name}...")

    def _on_fix_finished(self, success_count: int = 0, fail_count: int = 0, skipped_count: int = 0):
        self._set_busy(None)
        self.btn_fix_all.setText("AUTO-FIX ALL ISSUES")
        self.progress_bar.hide()
        try:
            sound_feedback.play_boost_sound()
        except Exception as e:
            logger.debug(f"play_boost_sound exception: {e}")

        self.run_full_scan()
        if skipped_count > 0:
            summary = f"[Smart Diagnosis] Auto-Fix selesai: {success_count} subsistem optimal, {skipped_count} ditunda (game aktif), {fail_count} gagal/warning."
            self.log_event.emit(summary, theme.WARNING)
        else:
            summary = f"[Smart Diagnosis] Auto-Fix selesai: {success_count} subsistem optimal, {fail_count} dilewati/warning."
            self.log_event.emit(summary, theme.SUCCESS if fail_count == 0 else theme.WARNING)

    def _on_rollback_tweaks(self):
        """Safely rolls back all applied system optimizations to baseline defaults asynchronously (R16-P3-03)."""
        if self._busy_op:
            self.log_event.emit(f"[Smart Diagnosis] Operasi lain sedang berjalan ({self._busy_op}). Mohon tunggu.", theme.WARNING)
            return

        # Active game guard against rollback (R16-P3-03)
        try:
            from core import memory_policy
            if memory_policy.is_game_actively_running():
                self.log_event.emit("[Smart Diagnosis] Rollback ditolak: Game sedang aktif berjalan. Tutup game terlebih dahulu.", theme.WARNING)
                QMessageBox.warning(self, "Rollback Ditolak", "Rollback sistem tidak dapat dijalankan saat game aktif berjalan demi mencegah instabilitas driver atau crash game.")
                return
        except Exception:
            pass

        reply = QMessageBox.question(
            self,
            "Konfirmasi Rollback",
            "Apakah Anda yakin ingin mengembalikan seluruh subsistem ke kondisi baseline awal Windows?\n\n"
            "Seluruh tweak registry, timer resolution, dan DPC priority akan dipulihkan secara aman.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._set_busy("rollback")
        self.btn_rollback.setText("Rolling Back...")
        self.log_event.emit("[Smart Diagnosis] Menjalankan Rollback Tweaks ke baseline default...", theme.ACCENT)

        self._rollback_worker = DiagnosisRollbackWorker(self)
        self._rollback_worker.rollback_completed.connect(self._on_rollback_finished)
        self._rollback_worker.start()

    def _on_rollback_finished(self, success: bool, msg: str):
        self._set_busy(None)
        self.btn_rollback.setText("ROLLBACK ALL TWEAKS")
        self.run_full_scan()
        try:
            sound_feedback.play_boost_sound()
        except Exception as e:
            logger.debug(f"play_boost_sound exception: {e}")
        if success:
            self.log_event.emit(f"[Smart Diagnosis] {msg}", theme.SUCCESS)
        else:
            self.log_event.emit(f"[Smart Diagnosis Error] Gagal menjalankan rollback: {msg}", theme.DANGER)
