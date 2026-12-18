"""
Pikap - Yağmurlu Cam Arka Planı (Rain on Glass)
Pencere camında yavaşça süzülen yağmur damlaları ve sakin lofi atmosferi.
"""

import math
import random
from typing import List
from PySide6.QtGui import QPainter, QColor, QPen, QRadialGradient, QBrush
from PySide6.QtCore import QRect, Qt
from bgs.base import BaseBackground


class RainDrop:
    def __init__(self, w: float, h: float):
        self.reset(w, h, initial=True)

    def reset(self, w: float, h: float, initial: bool = False):
        self.x = random.uniform(0, max(100.0, w))
        self.y = random.uniform(0, max(100.0, h)) if initial else -random.uniform(5, 50)
        self.length = random.uniform(12.0, 32.0)
        self.speed = random.uniform(180.0, 340.0)
        self.alpha = random.uniform(40, 110)
        self.width = random.uniform(1.0, 1.8)

    def update(self, dt: float, w: float, h: float):
        self.y += self.speed * dt
        # Hafif rüzgar açısı
        self.x += self.speed * dt * 0.12
        if self.y > h + 40 or self.x > w + 40:
            self.reset(w, h, initial=False)


class RainBackground(BaseBackground):
    def __init__(self):
        super().__init__()
        self.drops: List[RainDrop] = []
        for _ in range(75):
            self.drops.append(RainDrop(1200.0, 800.0))

    def update(self, dt: float):
        for drop in self.drops:
            drop.update(dt, 1200.0, 800.0)

    def paint(self, painter: QPainter, rect: QRect):
        w = float(rect.width())
        h = float(rect.height())

        painter.fillRect(rect, QColor("#0B0C10"))

        # Koyu soğuk cam gradyanı
        painter.save()
        for drop in self.drops:
            alpha = int(drop.alpha * self.intensity)
            pen = QPen(QColor(180, 210, 240, alpha), drop.width)
            painter.setPen(pen)
            painter.drawLine(
                int(drop.x), int(drop.y),
                int(drop.x + drop.length * 0.12), int(drop.y + drop.length)
            )

        painter.restore()
