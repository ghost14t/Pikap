"""
Pikap - Özel Koyu Pencere Başlık Çubuğu (Custom Frameless Title Bar)
Windows 11 koyu tema ile bütünleşen, sürüklenebilir, çift tıkla büyütülebilir başlık çubuğu.
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton
from PySide6.QtGui import QPainter, QColor, QPen, QMouseEvent
from PySide6.QtCore import Qt, QEvent


class _WindowControlButton(QPushButton):
    """Minimalist Windows pencere kontrol butonu (Küçült, Büyüt, Kapat)."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self._kind = kind  # "min", "max", "close"
        self._is_maximized = False
        self._hovered = False
        self._is_light = False
        self.setFixedSize(44, 34)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFlat(True)
        self.setStyleSheet("background: transparent; border: none;")

    def set_maximized_state(self, maximized: bool):
        if self._is_maximized != maximized:
            self._is_maximized = maximized
            self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        if self._hovered:
            if self._kind == "close":
                painter.fillRect(0, 0, w, h, QColor("#E81123"))
            else:
                hover_bg = QColor(0, 0, 0, 18) if self._is_light else QColor(255, 255, 255, 20)
                painter.fillRect(0, 0, w, h, hover_bg)

        if self._hovered and self._kind == "close":
            icon_col = QColor("#FFFFFF")
        elif self._is_light:
            icon_col = QColor("#1C1C1E") if self._hovered else QColor("#636366")
        else:
            icon_col = QColor("#FFFFFF") if self._hovered else QColor("#A1A1AA")
        pen = QPen(icon_col, 1.25)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)

        cx, cy = w / 2.0, h / 2.0

        if self._kind == "min":
            painter.drawLine(int(cx - 5), int(cy), int(cx + 5), int(cy))
        elif self._kind == "max":
            if self._is_maximized:
                # Çift kare (Restore)
                painter.drawRect(int(cx - 5), int(cy - 3), 8, 8)
                painter.drawLine(int(cx - 3), int(cy - 5), int(cx + 5), int(cy - 5))
                painter.drawLine(int(cx + 5), int(cy - 5), int(cx + 5), int(cy + 3))
            else:
                painter.drawRect(int(cx - 5), int(cy - 5), 10, 10)
        elif self._kind == "close":
            painter.drawLine(int(cx - 4.5), int(cy - 4.5), int(cx + 4.5), int(cy + 4.5))
            painter.drawLine(int(cx + 4.5), int(cy - 4.5), int(cx - 4.5), int(cy + 4.5))


class CustomTitleBar(QWidget):
    """34 px yüksekliğinde özel koyu başlık çubuğu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(34)
        self.setObjectName("customTitleBar")
        self._theme_mode = "dark"
        self.setStyleSheet("QWidget#customTitleBar { background-color: #0E0E10; }")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 0, 0)
        layout.setSpacing(0)

        self.lbl_title = QLabel("Pikap", self)
        self.lbl_title.setStyleSheet(
            "color: #71717A; font-size: 11.5px; font-weight: 600; background: transparent; border: none;"
        )
        self.lbl_title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.lbl_title)

        layout.addStretch(1)

        self.btn_min = _WindowControlButton("min", self)
        self.btn_min.setToolTip("Küçült")
        self.btn_min.clicked.connect(self._on_minimize)
        layout.addWidget(self.btn_min)

        self.btn_max = _WindowControlButton("max", self)
        self.btn_max.setToolTip("Büyüt / Geri Yükle")
        self.btn_max.clicked.connect(self._on_maximize_restore)
        layout.addWidget(self.btn_max)

        self.btn_close = _WindowControlButton("close", self)
        self.btn_close.setToolTip("Kapat")
        self.btn_close.clicked.connect(self._on_close)
        layout.addWidget(self.btn_close)

    def set_theme_mode(self, theme: str):
        is_light = (theme == "light")
        self._theme_mode = "light" if is_light else "dark"
        bg = "#F5F5F7" if is_light else "#0E0E10"
        txt = "#636366" if is_light else "#71717A"
        self.setStyleSheet(f"QWidget#customTitleBar {{ background-color: {bg}; }}")
        self.lbl_title.setStyleSheet(
            f"color: {txt}; font-size: 11.5px; font-weight: 600; background: transparent; border: none;"
        )
        for btn in self.findChildren(_WindowControlButton):
            btn._is_light = is_light
            btn.update()

    def set_title(self, text: str):
        self.lbl_title.setText(text or "Pikap")

    def sync_maximized_state(self):
        win = self.window()
        if win:
            self.btn_max.set_maximized_state(win.isMaximized())

    def _on_minimize(self):
        win = self.window()
        if win:
            win.showMinimized()

    def _on_maximize_restore(self):
        win = self.window()
        if not win:
            return
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()
        self.sync_maximized_state()

    def _on_close(self):
        win = self.window()
        if win:
            win.close()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win and win.windowHandle():
                win.windowHandle().startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_maximize_restore()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
