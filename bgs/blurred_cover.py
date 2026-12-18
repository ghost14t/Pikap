"""
Pikap - Bulanık Kapak Arka Planı (Blurred Cover)
Kapak önceden bir kez yüksek kalitede bulanıklaştırılır, 20 sn'lik yavaş zoom döngüsüyle çizilir.
"""

import math
from typing import Optional
from PySide6.QtGui import QPainter, QColor, QPixmap, QImage
from PySide6.QtCore import QRect, Qt
from bgs.base import BaseBackground


class BlurredCoverBackground(BaseBackground):
    def __init__(self):
        super().__init__()
        self._cached_blur: Optional[QPixmap] = None
        self._last_cover_id: Optional[int] = None
        self._time = 0.0

    def set_cover_image(self, pixmap: Optional[QPixmap]):
        super().set_cover_image(pixmap)
        if pixmap and not pixmap.isNull():
            self._cached_blur = self._create_blur_cache(pixmap)
        else:
            self._cached_blur = None

    def _create_blur_cache(self, src: QPixmap) -> QPixmap:
        # Hızlı ve çok yumuşak blur için küçültüp büyütme tekniği
        img = src.toImage().scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        blurred = img.scaled(400, 400, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        return QPixmap.fromImage(blurred)

    def update(self, dt: float):
        self._time += dt

    def paint(self, painter: QPainter, rect: QRect):
        w = rect.width()
        h = rect.height()

        painter.fillRect(rect, QColor("#0E0E10"))

        if self._cached_blur and not self._cached_blur.isNull():
            # 20 saniyelik periyot: %1.0 -> %1.08 yavaş sinüs zoom döngüsü
            period = 20.0
            scale = 1.0 + 0.04 * (1.0 + math.sin(self._time * (2.0 * math.pi / period)))

            dw = int(w * scale)
            dh = int(h * scale)
            dx = (w - dw) // 2
            dy = (h - dh) // 2

            painter.save()
            painter.setOpacity(min(0.40, 0.15 + (0.35 * self.intensity)))
            painter.drawPixmap(dx, dy, dw, dh, self._cached_blur)
            painter.restore()

        # Hafif koyulaştırıcı karartma
        painter.fillRect(rect, QColor(14, 14, 16, int(160 * (1.0 - 0.3 * self.intensity))))
