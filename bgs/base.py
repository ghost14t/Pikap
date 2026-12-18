"""
Pikap - Arka Plan Sistemi Taban Sınıfı (BaseBackground)
Tüm dinamik ve statik arka plan efektlerinin ortak arayüzü.
"""

from typing import List, Optional
from PySide6.QtGui import QPainter, QColor, QPixmap
from PySide6.QtCore import QRect


class BaseBackground:
    """Tüm arka planların uygulayacağı temel sınıf."""

    def __init__(self):
        self.intensity: float = 0.6  # 0.0 - 1.0
        self.palette: List[QColor] = [
            QColor("#FF4D5E"),
            QColor("#6366F1"),
            QColor("#10B981"),
            QColor("#F59E0B")
        ]
        self.cover_pixmap: Optional[QPixmap] = None
        self.audio_bands: List[float] = [0.0] * 64

    def update(self, dt: float):
        """Animasyon adımı (dt: saniye cinsinden geçen süre)."""
        pass

    def paint(self, painter: QPainter, rect: QRect):
        """Arka plan çizimi."""
        painter.fillRect(rect, QColor("#0E0E10"))

    def set_palette(self, colors: List[QColor]):
        """Çalan şarkının renk paletini güncelle."""
        if colors:
            self.palette = list(colors)

    def set_intensity(self, intensity: float):
        """Efekt yoğunluğunu güncelle (0.1 - 1.0)."""
        self.intensity = max(0.05, min(1.0, intensity))

    def set_cover_image(self, pixmap: Optional[QPixmap]):
        """Çalan şarkının kapağını güncelle."""
        self.cover_pixmap = pixmap

    def set_audio_data(self, bands: List[float]):
        """64 bantlık frekans genlik verisini güncelle."""
        self.audio_bands = bands

    def cleanup(self):
        """Kaynakları temizle."""
        pass
