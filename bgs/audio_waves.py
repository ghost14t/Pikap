"""
Pikap - Ses Duyarlı Dalgalar Arka Planı (Audio Waves)
Alt kenarda 64 adet yarı saydam ses spektrum çubuğu ve akan neon dalga çizgisi.
"""

import math
from typing import List
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QLinearGradient, QPainterPath
from PySide6.QtCore import QRect, QPointF
from bgs.base import BaseBackground


class AudioWavesBackground(BaseBackground):
    def __init__(self):
        super().__init__()
        self._time = 0.0
        self._smooth_bands = [0.0] * 64

    def update(self, dt: float):
        self._time += dt
        # Ses verisini yumuşat (smoothing)
        for i in range(64):
            # Eğer gerçek veri varsa onu yumuşat, yoksa hafif sinüs dalgası simüle et
            raw = self.audio_bands[i] if i < len(self.audio_bands) and self.audio_bands[i] > 0 else (
                0.25 + 0.20 * math.sin(self._time * 3.0 + (i * 0.25)) + 0.15 * math.sin(self._time * 1.5 + (i * 0.1))
            )
            self._smooth_bands[i] += (raw - self._smooth_bands[i]) * min(1.0, dt * 10.0)

    def paint(self, painter: QPainter, rect: QRect):
        w = float(rect.width())
        h = float(rect.height())

        painter.fillRect(rect, QColor("#0E0E10"))

        accent = self.palette[0] if self.palette else QColor("#FF4D5E")
        bar_count = 64
        bar_w = w / bar_count
        max_h = h * 0.28 * self.intensity

        # 1. Spektrum Çubukları
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        for i in range(bar_count):
            bh = max(4.0, self._smooth_bands[i] * max_h)
            bx = i * bar_w
            by = h - bh

            grad = QLinearGradient(bx, by, bx, h)
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(140 * self.intensity)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 10))

            painter.setBrush(QBrush(grad))
            painter.drawRoundedRect(bx + 1, by, bar_w - 2, bh, 2.0, 2.0)

        # 2. Üstten Akıcı Dalga Çizgisi
        path = QPainterPath()
        path.moveTo(0, h - (self._smooth_bands[0] * max_h))
        for i in range(1, bar_count):
            cx = (i - 0.5) * bar_w
            cy = h - (self._smooth_bands[i - 1] * max_h)
            x2 = i * bar_w
            y2 = h - (self._smooth_bands[i] * max_h)
            path.quadTo(cx, cy, x2, y2)

        pen = QPen(QColor(accent.red(), accent.green(), accent.blue(), int(220 * self.intensity)), 2.0)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        painter.restore()
