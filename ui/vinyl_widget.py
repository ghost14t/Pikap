"""
Pikap - Dönen Plak (Vinil), İğne Kolu (Tonearm) ve Vitrin Bileşeni
Plak temaları (Klasik Siyah, Amber, Terracotta), hareketli pikap kolu ve zarif tipografi.
"""

import math
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSizePolicy
)
from PySide6.QtGui import (
    QPainter, QPixmap, QColor, QFont, QPen, QBrush,
    QPainterPath, QConicalGradient, QLinearGradient
)
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF


class VinylRecordWidget(QWidget):
    """
    QPainter ile çizilen; temalı, oluklu yüzeye sahip ve çaldıkça dönen,
    şarkı ilerledikçe iğnesi merkeze doğru ilerleyen vinil pikap tablası.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(190, 190)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

        self._angle: float = 0.0
        self._is_playing: bool = False
        self._cover_pixmap: Optional[QPixmap] = None
        self._theme: str = "classic"  # 'classic', 'amber', 'terracotta'
        self._progress_ratio: float = 0.0  # 0.0 (dış oluk) - 1.0 (iç oluk)
        self._arm_engaged: float = 0.0  # 0.0 = park halinde, 1.0 = plak üzerinde
        self._arm_target: float = 0.0

        # Dönme animasyonu zamanlayıcısı (~30 FPS)
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(33)
        self._spin_timer.timeout.connect(self._on_tick)

        # İğne kolu fiziksel kalkıp inme animasyonu
        self._arm_timer = QTimer(self)
        self._arm_timer.setInterval(20)
        self._arm_timer.timeout.connect(self._on_arm_tick)

        self._last_cover_path: Optional[str] = None

    def set_playing(self, is_playing: bool):
        self._is_playing = is_playing
        self._arm_target = 1.0 if is_playing else 0.0
        if not self._arm_timer.isActive():
            self._arm_timer.start()
        if is_playing:
            if not self._spin_timer.isActive():
                self._spin_timer.start()
        else:
            if self._spin_timer.isActive():
                self._spin_timer.stop()
        self.update()

    def _on_arm_tick(self):
        diff = self._arm_target - self._arm_engaged
        if abs(diff) < 0.02:
            self._arm_engaged = self._arm_target
            self._arm_timer.stop()
        else:
            self._arm_engaged += diff * 0.16
        self.update()

    def set_progress(self, ratio: float):
        """Şarkının çalma ilerlemesini (0.0 - 1.0) günceller (iğne hareketi için)."""
        self._progress_ratio = max(0.0, min(1.0, ratio))
        self.update()

    def set_theme(self, theme_name: str):
        """Plak rengi temasını değiştirir ('classic', 'amber', 'terracotta')."""
        if theme_name in ("classic", "amber", "terracotta"):
            self._theme = theme_name
            self.update()

    def set_cover(self, cover_path: Optional[str]):
        if cover_path == self._last_cover_path:
            return
        self._last_cover_path = cover_path
        if cover_path and QPixmap(cover_path).isNull() is False:
            self._cover_pixmap = QPixmap(cover_path)
        else:
            self._cover_pixmap = None
        # Yeni şarkıda iğneyi hafifçe kaldırıp plağın kenarına geri indir
        if self._is_playing:
            self._arm_engaged = 0.25
            self._arm_target = 1.0
            if not self._arm_timer.isActive():
                self._arm_timer.start()
        self.update()

    def _on_tick(self):
        self._angle = (self._angle + 0.9) % 360.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        width = self.width()
        height = self.height()
        size = min(width, height) - 20
        if size < 40:
            return

        center_x = (width / 2.0) - 8  # İğne kolu için hafif sola kaydır
        center_y = height / 2.0
        radius = size / 2.0

        # Koordinat sistemini plaka merkezine taşı ve döndür
        painter.save()
        painter.translate(center_x, center_y)
        painter.rotate(self._angle)

        # ---------------------------------------------------------
        # 1. Plak Gövdesi (Tema Rengine Göre)
        # ---------------------------------------------------------
        body_rect = QRectF(-radius, -radius, radius * 2, radius * 2)

        if self._theme == "amber":
            base_color = QColor("#381e0c")
            rim_color = QColor("#d4883b")
            groove_accent = QColor(225, 155, 65, 18)
        elif self._theme == "terracotta":
            base_color = QColor("#361710")
            rim_color = QColor("#c85a32")
            groove_accent = QColor(200, 90, 50, 22)
        else:  # 'classic'
            base_color = QColor("#0e0c0a")
            rim_color = QColor("#1f1a15")
            groove_accent = QColor(200, 90, 50, 10)

        painter.setPen(QPen(rim_color, 1.5))
        painter.setBrush(QBrush(base_color))
        painter.drawEllipse(body_rect)

        # ---------------------------------------------------------
        # 2. Vinil Olukları
        # ---------------------------------------------------------
        groove_pen_faint = QPen(QColor(255, 255, 255, 10), 0.75)
        groove_pen_dark = QPen(QColor(0, 0, 0, 100), 1.0)
        groove_pen_accent = QPen(groove_accent, 0.75)

        painter.setPen(groove_pen_dark)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(0, 0), radius - 6, radius - 6)

        step = (radius * 0.55) / 28.0
        for i in range(28):
            r = radius - 10 - (i * step)
            if r <= radius * 0.40:
                break
            if i % 3 == 0:
                painter.setPen(groove_pen_faint)
            elif i % 5 == 0:
                painter.setPen(groove_pen_accent)
            else:
                painter.setPen(groove_pen_dark)
            painter.drawEllipse(QPointF(0, 0), r, r)

        # ---------------------------------------------------------
        # 3. Anizotropik Vinil Parlaması
        # ---------------------------------------------------------
        spec_grad = QConicalGradient(0, 0, 45)
        sheen_alpha = 24 if self._theme == "classic" else 35
        spec_grad.setColorAt(0.00, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(0.12, QColor(255, 245, 235, sheen_alpha))
        spec_grad.setColorAt(0.25, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(0.50, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(0.62, QColor(255, 245, 235, sheen_alpha))
        spec_grad.setColorAt(0.75, QColor(255, 255, 255, 0))
        spec_grad.setColorAt(1.00, QColor(255, 255, 255, 0))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(spec_grad))
        sheen_path = QPainterPath()
        sheen_path.addEllipse(QPointF(0, 0), radius - 4, radius - 4)
        label_cutout = QPainterPath()
        label_cutout.addEllipse(QPointF(0, 0), radius * 0.38, radius * 0.38)
        sheen_path = sheen_path.subtracted(label_cutout)
        painter.drawPath(sheen_path)

        # ---------------------------------------------------------
        # 4. Merkez Etiketi (Kapak veya Pikap Amblemi)
        # ---------------------------------------------------------
        label_radius = radius * 0.38
        label_rect = QRectF(-label_radius, -label_radius, label_radius * 2, label_radius * 2)

        painter.save()
        clip_path = QPainterPath()
        clip_path.addEllipse(label_rect)
        painter.setClipPath(clip_path)

        if self._cover_pixmap and not self._cover_pixmap.isNull():
            scaled_cover = self._cover_pixmap.scaled(
                int(label_radius * 2), int(label_radius * 2),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation
            )
            offset_x = (scaled_cover.width() - (label_radius * 2)) / 2.0
            offset_y = (scaled_cover.height() - (label_radius * 2)) / 2.0
            painter.drawPixmap(
                int(-label_radius - offset_x),
                int(-label_radius - offset_y),
                scaled_cover
            )
        else:
            lbl_grad = QLinearGradient(-label_radius, -label_radius, label_radius, label_radius)
            lbl_grad.setColorAt(0.0, QColor("#c85a32"))
            lbl_grad.setColorAt(1.0, QColor("#8e391b"))
            painter.fillRect(label_rect, QBrush(lbl_grad))

            painter.setPen(QColor("#f4eee6"))
            brand_font = QFont("Georgia", max(8, int(label_radius * 0.22)))
            brand_font.setBold(True)
            brand_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
            painter.setFont(brand_font)
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, "PİKAP")

        # Vintage kağıt etiket dokusu & hafif ışık yansıması
        label_sheen = QLinearGradient(-label_radius, -label_radius, label_radius, label_radius)
        label_sheen.setColorAt(0.0, QColor(255, 250, 240, 26))
        label_sheen.setColorAt(0.45, QColor(255, 255, 255, 0))
        label_sheen.setColorAt(0.75, QColor(0, 0, 0, 28))
        label_sheen.setColorAt(1.0, QColor(255, 245, 230, 18))
        painter.fillRect(label_rect, QBrush(label_sheen))

        painter.setPen(QPen(QColor(255, 255, 255, 30), 0.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(0, 0), label_radius * 0.86, label_radius * 0.86)
        painter.setPen(QPen(QColor(0, 0, 0, 55), 1.0))
        painter.drawEllipse(QPointF(0, 0), label_radius * 0.48, label_radius * 0.48)

        painter.restore()

        painter.setPen(QPen(QColor("#3a2f26"), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(label_rect)

        # 5. Mil Deliği ve Pirinç Halka
        hole_radius = max(5.0, radius * 0.065)
        brass_grad = QLinearGradient(-hole_radius * 1.5, -hole_radius * 1.5, hole_radius * 1.5, hole_radius * 1.5)
        brass_grad.setColorAt(0.0, QColor("#e8c07d"))
        brass_grad.setColorAt(1.0, QColor("#99763d"))
        painter.setBrush(QBrush(brass_grad))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(0, 0), hole_radius * 1.35, hole_radius * 1.35)

        painter.setBrush(QBrush(QColor("#16130f")))
        painter.drawEllipse(QPointF(0, 0), hole_radius, hole_radius)

        # Vintage kağıt etiket dokusu & hafif ışık yansıması
        label_sheen = QLinearGradient(-label_radius, -label_radius, label_radius, label_radius)
        label_sheen.setColorAt(0.0, QColor(255, 250, 240, 26))
        label_sheen.setColorAt(0.45, QColor(255, 255, 255, 0))
        label_sheen.setColorAt(0.75, QColor(0, 0, 0, 28))
        label_sheen.setColorAt(1.0, QColor(255, 245, 230, 18))
        painter.fillRect(label_rect, QBrush(label_sheen))

        painter.setPen(QPen(QColor(255, 255, 255, 30), 0.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(0, 0), label_radius * 0.86, label_radius * 0.86)
        painter.setPen(QPen(QColor(0, 0, 0, 55), 1.0))
        painter.drawEllipse(QPointF(0, 0), label_radius * 0.48, label_radius * 0.48)

        painter.restore()

        # ---------------------------------------------------------
        # 6. Gerçekçi Pikap İğne Kolu (Tonearm)
        # ---------------------------------------------------------
        self._draw_tonearm(painter, center_x, center_y, radius, width, height)

    def _draw_tonearm(self, painter: QPainter, cx: float, cy: float, r: float, w: float, h: float):
        """Pikap kolunu ve iğneyi çizer."""
        painter.save()
        pivot_x = w - 16.0
        pivot_y = 22.0

        # Kol mafsalı (Pivot Gimbal)
        painter.setPen(QPen(QColor("#241c16"), 1.5))
        painter.setBrush(QBrush(QColor("#3a2f26")))
        painter.drawEllipse(QPointF(pivot_x, pivot_y), 9.0, 9.0)

        # Karşı ağırlık (Counterweight)
        painter.setBrush(QBrush(QColor("#c89658")))
        painter.drawRoundedRect(QRectF(pivot_x - 3, pivot_y - 14, 6, 8), 2, 2)

        # İğne ucu hedef konumu (park hali <-> plak üzeri yumuşak geçiş)
        rest_x = pivot_x - 6.0
        rest_y = pivot_y + 80.0

        # Dinlenme tutacağı (Rest post)
        painter.setPen(QPen(QColor("#4a3b2c"), 2))
        painter.drawLine(QPointF(rest_x - 4, rest_y + 2), QPointF(rest_x + 4, rest_y + 2))

        needle_r = (r * 0.88) - (self._progress_ratio * (r * 0.46))
        play_x = cx + (needle_r * math.cos(math.radians(35)))
        play_y = cy + (needle_r * math.sin(math.radians(35)))

        t = max(0.0, min(1.0, self._arm_engaged))
        needle_x = rest_x + (play_x - rest_x) * t
        needle_y = rest_y + (play_y - rest_y) * t
        lift_offset = (1.0 - abs(t - 0.5) * 2.0) * 5.0  # Hareket ortasında hafifçe havaya kalkar

        # Metal Kol Borusu (Gölge + Kavisli metalik gövde)
        arm_path = QPainterPath()
        arm_path.moveTo(pivot_x, pivot_y)
        mid_x = (pivot_x + needle_x) / 2.0 + 8.0
        mid_y = (pivot_y + needle_y) / 2.0 - 6.0 - lift_offset
        arm_path.quadTo(QPointF(mid_x, mid_y), QPointF(needle_x, needle_y - lift_offset))

        shadow_path = QPainterPath()
        shadow_path.moveTo(pivot_x + 2, pivot_y + 4)
        shadow_path.quadTo(QPointF(mid_x + 3, mid_y + 6 + lift_offset), QPointF(needle_x + 3, needle_y + 5))
        painter.setPen(QPen(QColor(0, 0, 0, 65), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shadow_path)

        arm_pen = QPen(QColor("#d4be9f"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(arm_pen)
        painter.drawPath(arm_path)

        # İğne Kafası (Headshell & Cartridge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#c85a32")))  # Terracotta kartuş
        painter.drawRoundedRect(QRectF(needle_x - 3.5, needle_y - 2 - lift_offset, 7, 10), 1.5, 1.5)

        # İğne Ucu
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.drawEllipse(QPointF(needle_x, needle_y + 8 - lift_offset), 1.0, 1.0)

        # Vintage kağıt etiket dokusu & hafif ışık yansıması
        label_sheen = QLinearGradient(-label_radius, -label_radius, label_radius, label_radius)
        label_sheen.setColorAt(0.0, QColor(255, 250, 240, 26))
        label_sheen.setColorAt(0.45, QColor(255, 255, 255, 0))
        label_sheen.setColorAt(0.75, QColor(0, 0, 0, 28))
        label_sheen.setColorAt(1.0, QColor(255, 245, 230, 18))
        painter.fillRect(label_rect, QBrush(label_sheen))

        painter.setPen(QPen(QColor(255, 255, 255, 30), 0.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(0, 0), label_radius * 0.86, label_radius * 0.86)
        painter.setPen(QPen(QColor(0, 0, 0, 55), 1.0))
        painter.drawEllipse(QPointF(0, 0), label_radius * 0.48, label_radius * 0.48)

        painter.restore()


class VinylShowcaseWidget(QWidget):
    """
    Dönen plak, şarkı bilgileri, tema seçimi ve vitrin bileşeni.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("vinylShowcase")
        self.setFixedHeight(186)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 24, 8)
        layout.setSpacing(24)

        # Plak
        self.vinyl = VinylRecordWidget(self)
        self.vinyl.setFixedSize(176, 170)
        layout.addWidget(self.vinyl, alignment=Qt.AlignmentFlag.AlignVCenter)

        # Şarkı Bilgileri
        info_layout = QVBoxLayout()
        info_layout.setContentsMargins(0, 8, 0, 8)
        info_layout.setSpacing(6)
        info_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.status_label = QLabel("PİKAP ÇALAR", self)
        self.status_label.setObjectName("trackStatusBadge")
        info_layout.addWidget(self.status_label)

        self.title_label = QLabel("Bir şarkı seçin", self)
        self.title_label.setObjectName("showcaseTitle")
        self.title_label.setWordWrap(True)
        info_layout.addWidget(self.title_label)

        self.artist_label = QLabel("Müzik koleksiyonunuz çalınmaya hazır", self)
        self.artist_label.setObjectName("showcaseArtist")
        info_layout.addWidget(self.artist_label)

        info_layout.addStretch()
        layout.addLayout(info_layout, stretch=1)

    def update_track(self, song: Optional[dict], is_playing: bool = False):
        if not song:
            self.title_label.setText("Bir şarkı seçin")
            self.artist_label.setText("Müzik koleksiyonunuz çalınmaya hazır")
            self.status_label.setText("PİKAP ÇALAR")
            self.vinyl.set_cover(None)
            self.vinyl.set_playing(False)
            self.vinyl.set_progress(0.0)
            return

        title = song.get("title") or "Bilinmeyen Başlık"
        artist = song.get("artist") or "Bilinmeyen Sanatçı"
        album = song.get("album")

        self.title_label.setText(title)
        sub_text = artist
        if album and album != "Bilinmeyen Albüm":
            sub_text += f"  —  {album}"
        self.artist_label.setText(sub_text)

        status_text = "ŞU AN ÇALIYOR" if is_playing else "DURAKLATILDI"
        self.status_label.setText(status_text)

        self.vinyl.set_cover(song.get("cover_path"))
        self.vinyl.set_playing(is_playing)

    def set_playing_state(self, is_playing: bool):
        self.vinyl.set_playing(is_playing)
        current_text = self.status_label.text()
        if "ÇAL" in current_text or "DURAKLAT" in current_text:
            self.status_label.setText("ŞU AN ÇALIYOR" if is_playing else "DURAKLATILDI")

    def set_progress(self, current_ms: int, total_ms: int):
        ratio = (current_ms / float(total_ms)) if total_ms > 0 else 0.0
        self.vinyl.set_progress(ratio)

    def set_vinyl_theme(self, theme: str):
        self.vinyl.set_theme(theme)
