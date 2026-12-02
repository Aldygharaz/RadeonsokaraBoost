"""
ui/toast.py
Floating In-App Notification Toast Banner (Enterprise Modern Light Mode).
Pops up in the top-right corner of the application with zero emojis.
"""

from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from ui import theme
from ui.lucide_icons import get_lucide_pixmap


class ToastNotification(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setVisible(False)
        self.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 14, 6)
        layout.setSpacing(8)

        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(18, 18)
        layout.addWidget(self.icon_lbl)

        self.msg_lbl = QLabel("Notification message")
        self.msg_lbl.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
        self.msg_lbl.setStyleSheet(f"color: {theme.TEXT_PRIMARY};")
        layout.addWidget(self.msg_lbl)
        layout.addStretch()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)

    def show_message(self, message: str, icon: str = "", color: str = theme.ACCENT, duration_ms: int = 2500):
        self.msg_lbl.setText(message)
        
        # Select appropriate Lucide SVG icon
        icon_name = "check-circle" if color in (theme.SUCCESS, theme.SEMANTIC_SAFE) else (
            "alert-triangle" if color in (theme.WARNING, theme.SEMANTIC_WARN) else (
                "x-circle" if color in (theme.DANGER, theme.SEMANTIC_DANGER) else "sparkles"
            )
        )
        self.icon_lbl.setPixmap(get_lucide_pixmap(icon_name, color, 18))

        self.setStyleSheet(f"""
            QWidget {{
                background-color: #FFFFFF;
                border: 1.5px solid {color};
                border-radius: 8px;
            }}
        """)
        self.setFixedHeight(38)
        self.setMinimumWidth(260)
        self.adjustSize()

        # Position in top-right of parent
        if self.parentWidget():
            pw = self.parentWidget().width()
            self.move(pw - self.width() - 20, 60)

        self.show()
        self.raise_()
        self._timer.start(duration_ms)

    def _fade_out(self):
        self.hide()

