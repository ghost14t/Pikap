"""
Pikap - Parçacıklar Arka Planı (Floating Particles)
Yavaşça yukarı süzülen, hafifçe sallanan yumuşak ışık noktacıkları.
"""

import math
import random
from typing import List
from PySide6.QtGui import QPainter, QColor, QRadialGradient, QBrush
from PySide6.QtCore import QRect, Qt
from bgs.base import BaseBackground


class Particle:
    def __init__(self, w: float, h: float):
        self.reset(w, h, initial=True)

    def reset(self, w: float, h: float, initial: bool = False):
        self.x = random.uniform(0, max(100.0, w))
        self.y = random.uniform(0, max(100.0, h)) if initial else h + random.uniform(10, 40)
        self.speed = random.uniform(18.0, 45.0)
        self.radius = random.uniform(2.5, 6.0)
        self.swing_speed = random.uniform(0.8, 2.0)
        self.swing_amp = random.uniform(10.0, 25.0)
        self.phase = random.uniform(0, math.pi * 2)
        self.base_alpha = random.uniform(0.3, 0.7)

    def update(self, dt: float, w: float, h: float):
        self.phase += dt * self.swing_speed
        self.y -= self.speed * dt
        self.x += math.sin(self.phase) * (self.swing_amp * dt)

        if self.y < -20:
            self.reset(w, h, initial=False)


class ParticlesBackground(BaseBackground):
    def __init__(self):
        super().__init__()
        self.particles: List[Particle] = []
        self._initialized = False

    def _ensure_count(self, w: float, h: float):
        target_count = int(60 + 90 * self.intensity)
        while len(self.particles) < target_count:
            self.particles.append(Particle(w, h))
        while len(self.particles) > target_count:
            self.particles.pop()

    def update(self, dt: float):
        for p in self.particles:
            p.update(dt, 1200.0, 800.0)

    def paint(self, painter: QPainter, rect: QRect):
        w = float(rect.width())
        h = float(rect.height())

        painter.fillRect(rect, QColor("#0E0E10"))
        self._ensure_count(w, h)

        accent = self.palette[0] if self.palette else QColor("#FF4D5E")
        sec_color = self.palette[1] if len(self.palette) > 1 else QColor("#6366F1")

        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        for i, p in enumerate(self.particles):
            color = accent if i % 2 == 0 else sec_color
            alpha = int(255 * p.base_alpha * self.intensity)

            grad = QRadialGradient(p.x, p.y, p.radius * 2.0)
            grad.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), alpha))
            grad.setColorAt(0.5, QColor(color.red(), color.green(), color.blue(), int(alpha * 0.4)))
            grad.setColorAt(1.0, QColor(14, 14, 16, 0))

            painter.setBrush(QBrush(grad))
            painter.drawEllipse(p.x - p.radius * 2.0, p.y - p.radius * 2.0, p.radius * 4.0, p.radius * 4.0)

        painter.restore()
