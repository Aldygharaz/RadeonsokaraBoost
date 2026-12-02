"""
Profile Configuration Dialog for Radeon Boost.
Provides per-game configuration for CPU Affinity, Driver & Latency Overrides,
and background process cleanup.
"""

import os
import psutil
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QGroupBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QComboBox,
    QCheckBox,
    QDialogButtonBox,
    QFileDialog,
)


class ProfileConfigDialog(QDialog):
    """Dialog for customizing per-game optimization profiles."""

    def __init__(self, profile_name: str, profile_data: dict = None, parent=None):
        super().__init__(parent)
        self.profile_name = profile_name
        self.profile_data = profile_data or {}
        self.install_dir = self.profile_data.get("install_dir", "")
        self.exe_path = self.profile_data.get("exe_path", "")

        # CACAT-DASH-01: Sanitize window title without \ufffd replacement character
        self.setWindowTitle(f"Konfigurasi Tingkat Lanjut — {profile_name}")
        self.setMinimumWidth(540)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        # 1. Game Identification & Executable
        id_group = QGroupBox("IDENTIFIKASI & EXECUTABLE GAME")
        id_l = QGridLayout(id_group)
        id_l.setSpacing(8)

        id_l.addWidget(QLabel("Nama Game:"), 0, 0)
        self.input_name = QLineEdit(self.profile_name)
        if self.profile_name == "Generic / Global Boost":
            self.input_name.setReadOnly(True)
            self.input_name.setToolTip("Nama profil root Generic / Global Boost tidak dapat diubah demi stabilitas sistem.")
        id_l.addWidget(self.input_name, 0, 1, 1, 2)

        id_l.addWidget(QLabel("Executable (.exe):"), 1, 0)
        self.input_proc = QLineEdit(self.profile_data.get("process_name", ""))
        id_l.addWidget(self.input_proc, 1, 1)

        btn_browse = QPushButton("Browse")
        btn_browse.setObjectName("SecondaryButton")
        btn_browse.clicked.connect(self._browse_exe)
        id_l.addWidget(btn_browse, 1, 2)

        id_l.addWidget(QLabel("Launch Arguments:"), 2, 0)
        self.input_args = QLineEdit(self.profile_data.get("launch_args", "-high -novid"))
        self.input_args.setPlaceholderText("Contoh: -high -novid -threads 8")
        id_l.addWidget(self.input_args, 2, 1, 1, 2)

        layout.addWidget(id_group)

        # 2. CPU Topology & Dual-CCX Affinity Lock (CACAT-DASH-01 Dynamic Detection)
        total_threads = psutil.cpu_count(logical=True) or 16
        physical_cores = psutil.cpu_count(logical=False) or (total_threads // 2)
        ccx0_threads = max(2, min(8, total_threads // 2))
        ccx0_physical = max(1, min(4, physical_cores // 2))

        ryzen_group = QGroupBox(f"CPU AFFINITY LOCK ({physical_cores}C/{total_threads}T)")
        ryz_l = QVBoxLayout(ryzen_group)
        ryz_l.setSpacing(8)

        self.combo_aff = QComboBox()
        self.combo_aff.addItems([
            f"CCX0_ALL (Threads 0-{ccx0_threads - 1}) — Zero Inter-CCX Latency (Recommended)",
            f"CCX0_PHYSICAL (Cores 0-{ccx0_physical - 1} No-SMT)",
            f"ALL_PHYSICAL ({physical_cores} Physical Cores No-SMT)",
            f"ALL_THREADS (All {total_threads} Threads)",
        ])

        current_aff = self.profile_data.get("affinity_mode", "CCX0_ALL")
        aff_keys = ["CCX0_ALL", "CCX0_PHYSICAL", "ALL_PHYSICAL", "ALL_THREADS"]
        if current_aff in aff_keys:
            self.combo_aff.setCurrentIndex(aff_keys.index(current_aff))

        ryz_l.addWidget(self.combo_aff)
        layout.addWidget(ryzen_group)

        # 3. Pipeline & Driver Overrides
        drv_group = QGroupBox("PIPELINE & DRIVER OVERRIDES")
        drv_l = QGridLayout(drv_group)
        drv_l.setSpacing(8)

        self.cb_timer = QCheckBox("Lock Timer Resolution ke 0.500 ms")
        self.cb_timer.setChecked(bool(self.profile_data.get("timer_resolution_05ms", True)))
        drv_l.addWidget(self.cb_timer, 0, 0)

        self.cb_delag = QCheckBox("AMD Radeon DeLag & TurboSync Mode")
        self.cb_delag.setChecked(bool(self.profile_data.get("amd_delag", True)))
        drv_l.addWidget(self.cb_delag, 0, 1)

        self.cb_iflip = QCheckBox("DirectX Independent Flip (iFlip)")
        self.cb_iflip.setChecked(bool(self.profile_data.get("dxgi_iflip", True)))
        drv_l.addWidget(self.cb_iflip, 1, 0)

        self.cb_audio = QCheckBox("AudioDG Sanctuary Isolation (Cores 14-15)")
        self.cb_audio.setChecked(bool(self.profile_data.get("audiodg_isolation", True)))
        drv_l.addWidget(self.cb_audio, 1, 1)

        self.cb_prewarm = QCheckBox("Pre-Warm AMD Shader DxCache")
        self.cb_prewarm.setChecked(bool(self.profile_data.get("shader_prewarm", True)))
        drv_l.addWidget(self.cb_prewarm, 2, 0)

        self.cb_islc = QCheckBox("Real-Time ISLC Standby RAM Purge")
        self.cb_islc.setChecked(bool(self.profile_data.get("islc_purge", True)))
        drv_l.addWidget(self.cb_islc, 2, 1)

        layout.addWidget(drv_group)

        # 4. Background Noise Elimination
        kill_group = QGroupBox("BACKGROUND NOISE ELIMINATION")
        k_l = QVBoxLayout(kill_group)

        self.input_kill = QLineEdit(", ".join(self.profile_data.get("extra_kill_targets", [])))
        self.input_kill.setPlaceholderText("Pisahkan koma, contoh: onedrive.exe, teams.exe, edgeupdate.exe")
        k_l.addWidget(self.input_kill)

        layout.addWidget(kill_group)

        # 5. Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_exe(self):
        f, _ = QFileDialog.getOpenFileName(
            self,
            "Pilih Game Executable",
            "C:\\Program Files",
            "Executables (*.exe)",
        )
        if f:
            clean_f = os.path.normpath(f)
            exe_name = os.path.basename(clean_f)
            self.install_dir = os.path.dirname(clean_f)
            self.exe_path = clean_f
            self.input_proc.setText(exe_name)
            if not self.input_name.text() or not self.input_name.text().strip():
                self.input_name.setText(os.path.splitext(exe_name)[0].capitalize())

    def get_values(self):
        aff_keys = ["CCX0_ALL", "CCX0_PHYSICAL", "ALL_PHYSICAL", "ALL_THREADS"]
        extra = [p.strip() for p in self.input_kill.text().split(",") if p.strip()]
        proc_text = self.input_proc.text().strip()

        # Check if user typed or pasted an absolute path into process_name
        install_dir = self.install_dir
        exe_path = self.exe_path
        if os.path.isabs(proc_text) and proc_text.lower().endswith(".exe"):
            norm_proc = os.path.normpath(proc_text)
            install_dir = os.path.dirname(norm_proc)
            exe_path = norm_proc
            process_name = os.path.basename(norm_proc)
        else:
            process_name = os.path.basename(proc_text) if proc_text else ""
            if not exe_path and install_dir and process_name:
                exe_path = os.path.normpath(os.path.join(install_dir, process_name))

        name = self.input_name.text().strip()
        # Protect root profile name
        if self.profile_name == "Generic / Global Boost":
            name = "Generic / Global Boost"

        return {
            "name": name,
            "process_name": process_name,
            "install_dir": install_dir,
            "exe_path": exe_path,
            "launch_args": self.input_args.text().strip(),
            "affinity_mode": aff_keys[self.combo_aff.currentIndex()],
            "timer_resolution_05ms": self.cb_timer.isChecked(),
            "amd_delag": self.cb_delag.isChecked(),
            "dxgi_iflip": self.cb_iflip.isChecked(),
            "audiodg_isolation": self.cb_audio.isChecked(),
            "shader_prewarm": self.cb_prewarm.isChecked(),
            "islc_purge": self.cb_islc.isChecked(),
            "extra_kill_targets": extra,
        }
