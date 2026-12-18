"""
Pikap - Arka Plan Yöneticisi ve Arka Plan Widget'ı (BackgroundManager & BackgroundWidget)
"""

import time
from typing import Dict, Optional, List
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QPainter, QColor, QPixmap
from PySide6.QtCore import QTimer, Qt, QRect

from bgs.base import BaseBackground
from bgs.off import OffBackground
from bgs.aurora import AuroraBackground
from bgs.blurred_cover import BlurredCoverBackground
from bgs.audio_waves import AudioWavesBackground
from bgs.particles import ParticlesBackground
from bgs.stars import StarsBackground
from bgs.rain import RainBackground
from bgs.custom_media import CustomMediaBackground


BG_TYPES = {
    "off": "Kapalı (Düz Koyu)",
    "aurora": "Aurora (Renkli Işık Dalgası)",
    "blurred_cover": "Bulanık Kapak (Yavaş Zoom)",
    "audio_waves": "Ses Dalgaları (Spektrum)",
    "particles": "Partiküller (Yüzen Işıklar)",
    "stars": "Yıldızlı Gökyüzü",
    "rain": "Yağmurlu Cam",
    "custom": "Özel GIF / Medya"
}


class BackgroundWidget(QWidget):
    """Pencerenin en arkasında duran, tüm çizimi yöneten bileşen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

        self._active_type: str = "off"
        self._current_bg: BaseBackground = OffBackground()
        self._media_path: str = ""

        # Animasyon zamanlayıcısı
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._fps: int = 30
        self._last_time = time.time()

        self._cover_pixmap: Optional[QPixmap] = None
        self._palette: List[QColor] = [QColor("#FF4D5E")]
        self._theme_mode: str = "dark"

    def set_theme_mode(self, theme: str):
        self._theme_mode = "light" if theme == "light" else "dark"
        if self._current_bg is not None:
            setattr(self._current_bg, "theme_mode", self._theme_mode)
        self.update()

    def set_type(self, bg_type: str, custom_path: str = ""):
        self._active_type = bg_type
        if custom_path:
            self._media_path = custom_path

        # Eski efekti temizle
        if self._current_bg:
            self._current_bg.cleanup()

        if bg_type == "aurora":
            self._current_bg = AuroraBackground()
        elif bg_type == "blurred_cover":
            self._current_bg = BlurredCoverBackground()
        elif bg_type == "audio_waves":
            self._current_bg = AudioWavesBackground()
        elif bg_type == "particles":
            self._current_bg = ParticlesBackground()
        elif bg_type == "stars":
            self._current_bg = StarsBackground()
        elif bg_type == "rain":
            self._current_bg = RainBackground()
        elif bg_type == "custom":
            self._current_bg = CustomMediaBackground(self._media_path)
        else:
            self._current_bg = OffBackground()

        # Durumları aktar
        if self._current_bg is not None:
            setattr(self._current_bg, "theme_mode", self._theme_mode)
        self._current_bg.set_palette(self._palette)
        if self._cover_pixmap:
            self._current_bg.set_cover_image(self._cover_pixmap)

        if bg_type == "off":
            self._timer.stop()
            self.update()
        else:
            self._last_time = time.time()
            interval = int(1000 / self._fps)
            if not self._timer.isActive():
                self._timer.start(interval)

    def set_fps(self, fps: int):
        self._fps = max(15, min(60, fps))
        if self._timer.isActive():
            self._timer.setInterval(int(1000 / self._fps))

    def pause_animation(self):
        """Pencere küçüldüğünde veya gizlendiğinde GPU/CPU harcamasını sıfırlamak için timer'ı durdurur."""
        if self._timer.isActive():
            self._timer.stop()

    def resume_animation(self):
        """Pencere tekrar göründüğünde animasyonu kaldığı yerden devam ettirir."""
        if self._active_type != "off" and not self._timer.isActive():
            self._last_time = time.time()
            self._timer.start(int(1000 / self._fps))
            self.update()

    def set_intensity(self, val: float):
        if self._current_bg:
            self._current_bg.set_intensity(val)
        self.update()

    def set_palette(self, colors: List[QColor]):
        self._palette = list(colors)
        if self._current_bg:
            self._current_bg.set_palette(colors)

    def set_cover_image(self, pixmap: Optional[QPixmap]):
        self._cover_pixmap = pixmap
        if self._current_bg:
            self._current_bg.set_cover_image(pixmap)

    def set_audio_data(self, bands: List[float]):
        if self._current_bg:
            self._current_bg.set_audio_data(bands)

    def _on_tick(self):
        now = time.time()
        dt = min(0.1, now - self._last_time)
        self._last_time = now

        if self._current_bg and self._active_type != "off":
            self._current_bg.update(dt)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.rect()
        if self._current_bg:
            setattr(self._current_bg, "theme_mode", self._theme_mode)
            self._current_bg.paint(painter, rect)
            if self._theme_mode == "light" and self._active_type != "off":
                painter.fillRect(rect, QColor(245, 245, 247, 195))
        else:
            painter.fillRect(rect, QColor("#F5F5F7") if self._theme_mode == "light" else QColor("#0E0E10"))

        painter.end()
