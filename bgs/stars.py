"""
Pikap - Yıldızlı Gökyüzü Arka Planı (Starfield & Shooting Star)
Üç katmanlı parallax yıldızlar, hafif nebula sisi ve ara sıra geçen kayan yıldızlar.
"""

import math
import random
from typing import List, Optional
from PySide6.QtGui import QPainter, QColor, QPen, QRadialGradient, QBrush
from PySide6.QtCore import QRect, Qt
from bgs.base import BaseBackground


class Star:
    def __init__(self, layer: int):
        self.layer = layer  # 1, 2, 3
        self.x = random.uniform(0, 1.0)
        self.y = random.uniform(0, 1.0)
        self.radius = 0.8 * layer
        self.twinkle_speed = random.uniform(1.0, 3.0)
        self.phase = random.uniform(0, math.pi * 2)

    def update(self, dt: float):
        self.phase += dt * self.twinkle_speed


class ShootingStar:
    def __init__(self):
        self.active = False
        self.x = 0.0
        self.y = 0.0
        self.dx = 0.0
        self.dy = 0.0
        self.len = 60.0
        self.life = 0.0

    def spawn(self, w: float, h: float):
        self.active = True
        self.x = random.uniform(w * 0.1, w * 0.8)
        self.y = random.uniform(0, h * 0.4)
        angle = random.uniform(math.pi * 0.15, math.pi * 0.3)
        speed = random.uniform(500.0, 800.0)
        self.dx = math.cos(angle) * speed
        self.dy = math.sin(angle) * speed
        self.len = random.uniform(60.0, 120.0)
        self.life = random.uniform(0.6, 1.2)

    def update(self, dt: float):
        if not self.active:
            return
        self.x += self.dx * dt
        self.y += self.dy * dt
        self.life -= dt
        if self.life <= 0:
            self.active = False


class StarsBackground(BaseBackground):
    def __init__(self):
        super().__init__()
        self.stars: List[Star] = []
        for _ in range(60):
            self.stars.append(Star(layer=1))
        for _ in range(40):
            self.stars.append(Star(layer=2))
        for _ in range(20):
            self.stars.append(Star(layer=3))

        self.shooting_star = ShootingStar()
        self._shoot_timer = random.uniform(4.0, 10.0)
        self._nebula_phase = 0.0

    def update(self, dt: float):
        for s in self.stars:
            s.update(dt)

        self._nebula_phase += dt * 0.1
        self._shoot_timer -= dt
        if self._shoot_timer <= 0 and not self.shooting_star.active:
            self.shooting_star.spawn(1200.0, 800.0)
            self._shoot_timer = random.uniform(5.0, 12.0)

        self.shooting_star.update(dt)

    def paint(self, painter: QPainter, rect: QRect):
        w = float(rect.width())
        h = float(rect.height())

        painter.fillRect(rect, QColor("#09090C"))

        # 1. Hafif Nebula Gradyanı
        c = self.palette[0] if self.palette else QColor("#6366F1")
        nx = w * 0.6 + math.sin(self._nebula_phase) * (w * 0.1)
        ny = h * 0.4 + math.cos(self._nebula_phase * 0.8) * (h * 0.1)
        nebula_grad = QRadialGradient(nx, ny, max(w, h) * 0.5)
        nebula_grad.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), int(30 * self.intensity)))
        nebula_grad.setColorAt(1.0, QColor(9, 9, 12, 0))
        painter.fillRect(rect, QBrush(nebula_grad))

        # 2. Yıldızlar
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)

        for s in self.stars:
            sx = s.x * w
            sy = s.y * h
            twinkle = (math.sin(s.phase) + 1.0) * 0.5
            alpha = int((80 + 175 * twinkle) * self.intensity * (s.layer / 3.0))

            color = QColor(240, 245, 255, alpha)
            painter.setBrush(QBrush(color))
            painter.drawEllipse(sx - s.radius, sy - s.radius, s.radius * 2, s.radius * 2)

        # 3. Kayan Yıldız
        if self.shooting_star.active:
            ss = self.shooting_star
            pen = QPen(QColor(255, 255, 255, int(220 * self.intensity)), 1.8)
            painter.setPen(pen)
            tail_x = ss.x - (ss.dx / 600.0) * ss.len
            tail_y = ss.y - (ss.dy / 600.0) * ss.len
            painter.drawLine(int(tail_x), int(tail_y), int(ss.x), int(ss.y))

        painter.restore()
