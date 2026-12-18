"""
Pikap - Bildirim Banner'ı (Toast Notification)
Bozuk dosya, ekleme ve sistem bildirimlerini şık ve akıcı şekilde gösterir.
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QGraphicsOpacityEffect
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush
from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, QRectF


class ToastNotification(QWidget):
    """
    Ekranın sağ alt köşesinde veya pencere üzerinde beliren,
    kendiliğinden kaybolan zarif bildirim kutusu.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toastWidget")
        self.setFixedHeight(44)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 18, 0)
        layout.setSpacing(10)

        self.label = QLabel("", self)
        self.label.setObjectName("toastLabel")
        self.label.setStyleSheet("color: #FFFFFF; background: transparent; font-size: 13px; font-weight: 600;")
        layout.addWidget(self.label)

        self.action_btn = QPushButton("", self)
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_btn.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.14);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.22);
                border-radius: 12px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.26);
            }
        """)
        self.action_btn.hide()
        self._action_callback = None
        self.action_btn.clicked.connect(self._on_action_clicked)
        layout.addWidget(self.action_btn)

        # Görünürlük efekti ve animasyonu
        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity_effect)
        self.opacity_effect.setOpacity(0.0)

        self.anim = QPropertyAnimation(self.opacity_effect, b"opacity")
        self.anim.setDuration(220)
        self.anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

        self.dismiss_timer = QTimer(self)
        self.dismiss_timer.setSingleShot(True)
        self.dismiss_timer.timeout.connect(self._fade_out)

        self.hide()

    def show_message(self, message: str, duration_ms: int = 3200,
                     action_text: str = "", action_callback=None):
        """Bildirimi gösterir ve süre bitince kapatır."""
        self.label.setText(message)
        self._action_callback = action_callback
        if action_text and action_callback:
            self.action_btn.setText(action_text)
            self.action_btn.show()
        else:
            self.action_btn.hide()
        self.adjustSize()

        # Ebeveyn pencere boyutuna göre sağ altta konumlandır
        if self.parent():
            parent_rect = self.parent().rect()
            x = parent_rect.width() - self.width() - 28
            y = parent_rect.height() - self.height() - 96  # Alt barın hemen üstü
            self.move(max(10, x), max(10, y))

        self.show()
        self.raise_()

        # Fade in
        self.anim.stop()
        self.anim.setStartValue(self.opacity_effect.opacity())
        self.anim.setEndValue(1.0)
        self.anim.start()

        self.dismiss_timer.start(duration_ms)

    def _on_action_clicked(self):
        cb = self._action_callback
        self._action_callback = None
        self.dismiss_timer.stop()
        self._fade_out()
        if callable(cb):
            cb()

    def _fade_out(self):
        self.anim.stop()
        self.anim.setStartValue(self.opacity_effect.opacity())
        self.anim.setEndValue(0.0)
        self.anim.finished.connect(self._on_fade_out_finished)
        self.anim.start()

    def _on_fade_out_finished(self):
        try:
            self.anim.finished.disconnect(self._on_fade_out_finished)
        except Exception:
            pass
        self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(0, 0, self.width(), self.height())
        # Sıcak koyu kahve arka plan
        painter.setPen(QPen(QColor("#3d2f24"), 1.2))
        painter.setBrush(QBrush(QColor("#241c16")))
        painter.drawRoundedRect(rect, 6, 6)

        # Sol kenarda terracotta vurgu çizgisi
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#c85a32")))
        painter.drawRoundedRect(QRectF(0, 2, 4, self.height() - 4), 2, 2)
