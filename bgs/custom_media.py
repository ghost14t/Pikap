"""
Pikap - Özel Medya Arka Planı (Custom Video / GIF)
Kullanıcının seçtiği GIF veya sessiz döngülü video arka planı.
"""

import os
from typing import Optional
from PySide6.QtGui import QPainter, QColor, QMovie, QPixmap
from PySide6.QtCore import QRect, Qt
from bgs.base import BaseBackground


class CustomMediaBackground(BaseBackground):
    def __init__(self, media_path: str = ""):
        super().__init__()
        self.media_path = media_path
        self._movie: Optional[QMovie] = None
        self._is_gif = False
        if media_path and os.path.exists(media_path):
            self.set_media(media_path)

    def set_media(self, path: str):
        self.cleanup()
        self.media_path = path
        if not path or not os.path.exists(path):
            return

        ext = os.path.splitext(path)[1].lower()
        if ext == ".gif":
            self._is_gif = True
            self._movie = QMovie(path)
            self._movie.start()
        else:
            # Normal resim veya video ilk kare
            self._is_gif = False

    def update(self, dt: float):
        pass

    def paint(self, painter: QPainter, rect: QRect):
        painter.fillRect(rect, QColor("#0E0E10"))

        if self._is_gif and self._movie and self._movie.isValid():
            pix = self._movie.currentPixmap()
            if not pix.isNull():
                painter.save()
                painter.setOpacity(min(0.5, 0.15 + (0.45 * self.intensity)))
                scaled = pix.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                dx = (rect.width() - scaled.width()) // 2
                dy = (rect.height() - scaled.height()) // 2
                painter.drawPixmap(dx, dy, scaled)
                painter.restore()

        # Hafif koyulaştırma
        painter.fillRect(rect, QColor(14, 14, 16, int(150 * (1.0 - 0.3 * self.intensity))))

    def cleanup(self):
        if self._movie:
            self._movie.stop()
            self._movie = None
