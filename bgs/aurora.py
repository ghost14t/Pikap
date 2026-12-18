"""
Pikap - Aurora Arka Planı
Çalan şarkının renkleriyle Lissajous yörüngesinde dans eden yumuşak radyal ışık lekeleri.
"""

import math
from typing import List
from PySide6.QtGui import QPainter, QColor, QRadialGradient, QBrush
from PySide6.QtCore import QRect
from bgs.base import BaseBackground


class AuroraBlob:
    def __init__(self, a: float, b: float, delta: float, speed: float, radius_ratio: float):
        self.a = a
        self.b = b
        self.delta = delta
        self.speed = speed
        self.radius_ratio = radius_ratio
        self.t = 0.0

    def update(self, dt: float):
        self.t += dt * self.speed

    def get_pos(self, w: float, h: float):
        # Lissajous eğrisi
        x = (w * 0.5) + (w * 0.35) * math.sin(self.a * self.t + self.delta)
        y = (h * 0.5) + (h * 0.35) * math.sin(self.b * self.t)
        return x, y


class AuroraBackground(BaseBackground):
    def __init__(self):
        super().__init__()
        self.blobs = [
            AuroraBlob(a=1.0, b=2.0, delta=0.0, speed=0.18, radius_ratio=0.75),
            AuroraBlob(a=3.0, b=2.0, delta=math.pi / 2, speed=0.14, radius_ratio=0.85),
            AuroraBlob(a=1.0, b=3.0, delta=math.pi / 4, speed=0.16, radius_ratio=0.70),
            AuroraBlob(a=2.0, b=1.0, delta=math.pi / 3, speed=0.20, radius_ratio=0.80),
        ]
        self._target_palette: List[QColor] = list(self.palette)

    def set_palette(self, colors: List[QColor]):
        if colors:
            self._target_palette = list(colors)

    def update(self, dt: float):
        for blob in self.blobs:
            blob.update(dt)

        # Yumuşak renk geçişi (lerp)
        for i in range(min(len(self.palette), len(self._target_palette))):
            curr = self.palette[i]
            target = self._target_palette[i]
            r = int(curr.red() + (target.red() - curr.red()) * min(1.0, dt * 2.5))
            g = int(curr.green() + (target.green() - curr.green()) * min(1.0, dt * 2.5))
            b = int(curr.blue() + (target.blue() - curr.blue()) * min(1.0, dt * 2.5))
            self.palette[i] = QColor(r, g, b)

    def paint(self, painter: QPainter, rect: QRect):
        w = float(rect.width())
        h = float(rect.height())

        # Taban koyu zemin
        painter.fillRect(rect, QColor("#0E0E10"))

        base_alpha = int(75 * self.intensity)

        for i, blob in enumerate(self.blobs):
            bx, by = blob.get_pos(w, h)
            rad = max(w, h) * blob.radius_ratio * 0.7
            color = self.palette[i % len(self.palette)]

            grad = QRadialGradient(bx, by, rad)
            grad.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), base_alpha))
            grad.setColorAt(0.5, QColor(color.red(), color.green(), color.blue(), int(base_alpha * 0.35)))
            grad.setColorAt(1.0, QColor(14, 14, 16, 0))

            painter.fillRect(rect, QBrush(grad))
