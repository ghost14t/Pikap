"""
Pikap - Modern iOS/macOS Stili Animasyonlu Toggle (Switch) Kontrolü
40x22 px, 180 ms yumuşak kayma animasyonu, dinamik vurgu rengi desteği.
"""

from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QPainter, QColor, QBrush, QPen
from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve, Property, QRectF


class AnimatedToggle(QWidget):
    """Modern animasyonlu açma/kapama düğmesi."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, accent_color: str = "#FF4D5E", parent=None):
        super().__init__(parent)
        self.setFixedSize(40, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._checked = bool(checked)
        self._thumb_position = 20.0 if self._checked else 2.0
        self._accent_color = QColor(accent_color)
        self._track_off_color = QColor("#3A3A40")

        self._anim = QPropertyAnimation(self, b"thumb_position", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

    def get_thumb_position(self) -> float:
        return self._thumb_position

    def set_thumb_position(self, pos: float):
        self._thumb_position = pos
        self.update()

    thumb_position = Property(float, get_thumb_position, set_thumb_position)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, animate: bool = True):
        if self._checked == checked:
            return
        self._checked = checked
        target = 20.0 if self._checked else 2.0
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._thumb_position)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._thumb_position = target
            self.update()
        self.toggled.emit(self._checked)

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked, animate=True)
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Arka plan rayı (Track)
        track_color = self._accent_color if self._checked else self._track_off_color
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(track_color))
        p.drawRoundedRect(QRectF(0, 0, 40, 22), 11, 11)

        # Yuvarlak tutamaç (Thumb)
        p.setBrush(QBrush(QColor("#FFFFFF")))
        p.drawEllipse(QRectF(self._thumb_position, 2.0, 18.0, 18.0))
