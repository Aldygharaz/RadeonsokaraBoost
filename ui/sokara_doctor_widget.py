"""
ui/sokara_doctor_widget.py
PyQt6 UI Component for Sokara Doctor System Diagnostics, Error Triage, and Auto-Repair.
Integrates into the Debug Inspector HUD and MainWindow.
"""

import os
import sys
from datetime import datetime
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QFrame, QProgressBar, QMessageBox, QDialog,
    QScrollArea
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont

from core.sokara_doctor import SokaraDoctor


class DoctorTaskWorker(QThread):
    finished_signal = pyqtSignal(dict)
    error_signal = pyqtSignal(str)

    def __init__(self, action: str, parent=None):
        super().__init__(parent)
        self.action = action
        self.doctor = SokaraDoctor()
        self._cancelled = False

    def stop(self):
        self._cancelled = True
        self.requestInterruption()

    def run(self):
        try:
            if self._cancelled or self.isInterruptionRequested():
                return
            if self.action == "diagnose":
                data = self.doctor.run_full_diagnostic()
                md = self.doctor.generate_markdown_report(data)
                if not self._cancelled:
                    self.finished_signal.emit({"action": "diagnose", "data": data, "markdown": md})
            elif self.action == "repair":
                res = self.doctor.repair_all()
                if self._cancelled:
                    return
                data = self.doctor.run_full_diagnostic()
                md = self.doctor.generate_markdown_report(data)
                if not self._cancelled:
                    self.finished_signal.emit({"action": "repair", "result": res, "data": data, "markdown": md})
            elif self.action == "rollback":
                res = self.doctor.rollback_system_tweaks()
                if self._cancelled:
                    return
                data = self.doctor.run_full_diagnostic()
                md = self.doctor.generate_markdown_report(data)
                if not self._cancelled:
                    self.finished_signal.emit({"action": "rollback", "result": res, "data": data, "markdown": md})
            elif self.action == "export":
                paths = self.doctor.export_diagnostic_bundle()
                if not self._cancelled:
                    self.finished_signal.emit({"action": "export", "paths": paths})
        except Exception as e:
            if not self._cancelled:
                self.error_signal.emit(str(e))


class SokaraDoctorWidget(QWidget):
    """
    Interactive diagnostic HUD widget with real-time scans,
    one-click repairs, and report exporting.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doctor = SokaraDoctor()
        self.worker = None
        self._setup_ui()
        self.report_viewer.setPlainText(
            "=== SOKARA DOCTOR & DEBUG TOOLKIT ===\n\n"
            "Klik tombol 'Run Full Diagnostics' di atas untuk menjalankan audit sistem menyeluruh,\n"
            "memeriksa integritas file & bytecode, partisi Zen 2 Dual-CCX, timer 0.5ms, dan triage log error.\n\n"
            "Atau klik 'One-Click Auto-Repair' untuk memperbaiki file config/session yang corrupt dan lock timer."
        )

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 1. Header Frame
        hdr_frame = QFrame()
        hdr_frame.setStyleSheet("background-color: #1e293b; border-radius: 8px; padding: 8px;")
        hdr_layout = QHBoxLayout(hdr_frame)
        hdr_layout.setContentsMargins(12, 8, 12, 8)

        title_lbl = QLabel("Sokara System Doctor & Pipeline Diagnostics")
        title_lbl.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        title_lbl.setStyleSheet("color: #f8fafc;")
        hdr_layout.addWidget(title_lbl)

        hdr_layout.addStretch()

        self.status_badge = QLabel("STATUS: SCANNING...")
        self.status_badge.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.status_badge.setStyleSheet("color: #38bdf8; background-color: #0f172a; padding: 4px 10px; border-radius: 6px;")
        hdr_layout.addWidget(self.status_badge)

        layout.addWidget(hdr_frame)

        # 2. Action Toolbar
        btn_frame = QFrame()
        btn_layout = QHBoxLayout(btn_frame)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(8)

        self.btn_scan = QPushButton("Run Full Diagnostics")
        self.btn_scan.setStyleSheet("""
            QPushButton { background-color: #2563eb; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px; }
            QPushButton:hover { background-color: #1d4ed8; }
        """)
        self.btn_scan.clicked.connect(self._run_diagnostic_async)
        btn_layout.addWidget(self.btn_scan)

        self.btn_repair = QPushButton("One-Click Auto-Repair")
        self.btn_repair.setStyleSheet("""
            QPushButton { background-color: #10b981; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px; }
            QPushButton:hover { background-color: #059669; }
        """)
        self.btn_repair.clicked.connect(self._run_repair_async)
        btn_layout.addWidget(self.btn_repair)

        self.btn_export = QPushButton("Export Diagnostic Bundle")
        self.btn_export.setStyleSheet("""
            QPushButton { background-color: #475569; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px; }
            QPushButton:hover { background-color: #334155; }
        """)
        self.btn_export.clicked.connect(self._run_export_async)
        btn_layout.addWidget(self.btn_export)

        self.btn_rollback = QPushButton("Rollback Tweaks")
        self.btn_rollback.setStyleSheet("""
            QPushButton { background-color: #e11d48; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px; }
            QPushButton:hover { background-color: #be123c; }
        """)
        self.btn_rollback.clicked.connect(self._run_rollback_async)
        btn_layout.addWidget(self.btn_rollback)

        btn_layout.addStretch()
        layout.addWidget(btn_frame)

        # 3. Progress Bar (hidden by default)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("QProgressBar::chunk { background-color: #38bdf8; }")
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

        # 4. Report Viewer
        self.report_viewer = QTextEdit()
        self.report_viewer.setReadOnly(True)
        self.report_viewer.setFont(QFont("Consolas", 10))
        self.report_viewer.setStyleSheet("""
            QTextEdit {
                background-color: #0f172a;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 12px;
            }
        """)
        layout.addWidget(self.report_viewer)

    def _set_loading(self, is_loading: bool):
        self.btn_scan.setEnabled(not is_loading)
        self.btn_repair.setEnabled(not is_loading)
        self.btn_export.setEnabled(not is_loading)
        self.btn_rollback.setEnabled(not is_loading)
        if is_loading:
            self.progress_bar.show()
        else:
            self.progress_bar.hide()

    def _release_worker(self):
        w = getattr(self, "worker", None)
        if w is not None:
            try:
                w.deleteLater()
            except Exception:
                pass
            self.worker = None

    def _start_worker(self, action: str, on_finished) -> bool:
        if getattr(self, "worker", None) and self.worker.isRunning():
            return False
        w = DoctorTaskWorker(action, self)
        self.worker = w
        w.finished_signal.connect(on_finished)
        w.error_signal.connect(self._on_worker_error)
        w.finished.connect(self._release_worker)
        w.start()
        return True

    def _run_diagnostic_async(self):
        if getattr(self, "worker", None) and self.worker.isRunning():
            return
        self._set_loading(True)
        self.status_badge.setText("STATUS: SCANNING...")
        self.status_badge.setStyleSheet("color: #38bdf8; background-color: #0f172a; padding: 4px 10px; border-radius: 6px;")
        if not self._start_worker("diagnose", self._on_diagnose_finished):
            self._set_loading(False)

    def _run_repair_async(self):
        if getattr(self, "worker", None) and self.worker.isRunning():
            return
        reply = QMessageBox.question(
            self,
            "Konfirmasi Auto-Repair",
            "Sokara Doctor akan memulihkan profiles/sessions corrupt, mengunci resolusi timer ke 0.5ms, dan membersihkan lock arbiter mati.\n\nLanjutkan?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._set_loading(True)
            self.status_badge.setText("STATUS: REPAIRING...")
            self.status_badge.setStyleSheet("color: #f59e0b; background-color: #0f172a; padding: 4px 10px; border-radius: 6px;")
            if not self._start_worker("repair", self._on_repair_finished):
                self._set_loading(False)

    def _run_rollback_async(self):
        if getattr(self, "worker", None) and self.worker.isRunning():
            return
        reply = QMessageBox.warning(
            self,
            "Konfirmasi Rollback",
            "Apakah Anda yakin ingin mengembalikan seluruh optimasi sistem ke setelan standar Windows?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._set_loading(True)
            self.status_badge.setText("STATUS: ROLLING BACK...")
            self.status_badge.setStyleSheet("color: #e11d48; background-color: #0f172a; padding: 4px 10px; border-radius: 6px;")
            if not self._start_worker("rollback", self._on_rollback_finished):
                self._set_loading(False)

    def _run_export_async(self):
        if getattr(self, "worker", None) and self.worker.isRunning():
            return
        self._set_loading(True)
        if not self._start_worker("export", self._on_export_finished):
            self._set_loading(False)

    def _on_diagnose_finished(self, res: dict):
        self._set_loading(False)
        md = res.get("markdown", "")
        self.report_viewer.setPlainText(md)

        status = (res.get("data") or {}).get("system_integrity", {}).get("overall_status", "UNKNOWN")
        if status == "NOMINAL":
            self.status_badge.setText("STATUS: NOMINAL (ALL PASS)")
            self.status_badge.setStyleSheet("color: #10b981; background-color: #064e3b; padding: 4px 10px; border-radius: 6px;")
        elif status == "CRITICAL_FAIL":
            self.status_badge.setText("STATUS: CRITICAL ISSUES DETECTED")
            self.status_badge.setStyleSheet("color: #ef4444; background-color: #450a0a; padding: 4px 10px; border-radius: 6px;")
        else:
            self.status_badge.setText(f"STATUS: [WARNING] {status}")
            self.status_badge.setStyleSheet("color: #f59e0b; background-color: #451a03; padding: 4px 10px; border-radius: 6px;")

    def _on_repair_finished(self, res: dict):
        self._on_diagnose_finished(res)
        rep = res.get("result") or {}
        details = []
        for r in rep.get("repairs", []):
            st = "[PASS]" if r.get("success") else "[FAIL]"
            details.append(f"{st} {r.get('action')}: {r.get('message', r.get('error', ''))}")
        detail_msg = "\n".join(details)
        QMessageBox.information(
            self,
            "Sokara Doctor Auto-Repair",
            f"Prosedur perbaikan selesai!\n\n{rep.get('message', '')}\n\nDetail:\n{detail_msg}"
        )

    def _on_rollback_finished(self, res: dict):
        self._on_diagnose_finished(res)
        QMessageBox.information(
            self,
            "Rollback Optimasi Selesai",
            "Seluruh optimasi sistem telah berhasil dikembalikan ke setelan standar Windows!\nSistem kini berada dalam profil baseline."
        )

    def _on_export_finished(self, res: dict):
        self._set_loading(False)
        paths = res.get("paths") or {}
        QMessageBox.information(
            self,
            "Ekspor Selesai",
            f"Bundle diagnostik berhasil diekspor!\n\nJSON Bundle:\n{paths.get('json_bundle')}\n\nMarkdown Report:\n{paths.get('markdown_report')}"
        )

    def _on_worker_error(self, err_msg: str):
        self._set_loading(False)
        self.status_badge.setText("STATUS: ERROR")
        self.status_badge.setStyleSheet("color: #ef4444; background-color: #450a0a; padding: 4px 10px; border-radius: 6px;")
        QMessageBox.critical(self, "Error Diagnostik", f"Terjadi kesalahan saat memproses diagnostik:\n\n{err_msg}")

    def cleanup(self):
        w = getattr(self, "worker", None)
        if w is not None:
            try:
                if hasattr(w, "stop"):
                    w.stop()
                if hasattr(w, "isRunning") and w.isRunning():
                    w.wait(1500)
            except Exception:
                pass
            self.worker = None

    def closeEvent(self, event):
        self.cleanup()
        super().closeEvent(event)


class SokaraDoctorDialog(QDialog):
    """Standalone modal dialog for Sokara Doctor."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sokara Boost — Advanced System Doctor & Debug Toolkit")
        self.resize(950, 700)
        self.setStyleSheet("background-color: #090d16;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.doctor_widget = SokaraDoctorWidget(self)
        layout.addWidget(self.doctor_widget)

    def closeEvent(self, event):
        if hasattr(self, "doctor_widget") and self.doctor_widget:
            self.doctor_widget.cleanup()
        super().closeEvent(event)
