"""
Pikap - Analog Retro VU Metre Bileşeni (VU Meter)
QPainter ile çizilen, yaylı ibre fiziğine sahip çift kanallı sıcak amber gösterge.
"""

import math
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QLinearGradient, QPainterPath
from PySide6.QtCore import Qt, QPointF, QRectF


class AnalogVUMeterWidget(QWidget):
    """
    Çift kanallı (Sol / Sağ) vintage ibreli analog ses seviyesi göstergesi.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(190, 76)
        self._target_l: float = 0.0
        self._target_r: float = 0.0
        self._current_l: float = 0.0
        self._current_r: float = 0.0

    def set_levels(self, left: float, right: float):
        """Seviyeleri (0.0 - 1.0) günceller ve ibre sönümlemesi uygular."""
        self._target_l = max(0.0, min(1.0, left))
        self._target_r = max(0.0, min(1.0, right))

        # Yaylı sönümleme fiziği (Spring damping)
        self._current_l += (self._target_l - self._current_l) * 0.35
        self._current_r += (self._target_r - self._current_r) * 0.35
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w = self.width()
        h = self.height()
        meter_w = (w - 12) / 2.0

        # İki kanalı yan yana çiz
        self._draw_single_meter(painter, 4, 4, meter_w, h - 8, self._current_l, "L")
        self._draw_single_meter(painter, meter_w + 8, 4, meter_w, h - 8, self._current_r, "R")

    def _draw_single_meter(self, painter: QPainter, x: float, y: float, w: float, h: float, level: float, channel: str):
        rect = QRectF(x, y, w, h)

        # 1. Sıcak Amber / Koyu Arka Plan
        bg_grad = QLinearGradient(x, y, x, y + h)
        bg_grad.setColorAt(0.0, QColor("#1e1712"))
        bg_grad.setColorAt(1.0, QColor("#14100c"))
        painter.setPen(QPen(QColor("#382b20"), 1.2))
        painter.setBrush(QBrush(bg_grad))
        painter.drawRoundedRect(rect, 4, 4)

        # 2. İbre Ölçek Yayı (Scale Arc)
        pivot_x = x + (w / 2.0)
        pivot_y = y + h + 6.0
        arm_len = h * 0.95

        # Açı aralığı: -42° (min) ile +42° (max)
        min_angle = -42.0
        max_angle = 42.0

        # Ölçek çizgileri
        painter.setPen(QPen(QColor("#7d6f5f"), 1.0))
        for deg in range(-40, 45, 10):
            rad = math.radians(deg - 90)
            p1 = QPointF(pivot_x + (arm_len * 0.82 * math.cos(rad)), pivot_y + (arm_len * 0.82 * math.sin(rad)))
            p2 = QPointF(pivot_x + (arm_len * 0.95 * math.cos(rad)), pivot_y + (arm_len * 0.95 * math.sin(rad)))

            # Kırmızı tepe bölgesi (> +15°)
            if deg > 15:
                painter.setPen(QPen(QColor("#c85a32"), 1.2))
            else:
                painter.setPen(QPen(QColor("#8a7b6a"), 1.0))
            painter.drawLine(p1, p2)

        # "VU" ve Kanal Etiketi
        painter.setFont(QFont("Georgia", 7, QFont.Weight.Bold))
        painter.setPen(QColor("#a89782"))
        painter.drawText(QRectF(x + 6, y + 6, 24, 14), Qt.AlignmentFlag.AlignLeft, f"VU {channel}")

        # +3dB Kırmızı Nokta
        painter.setBrush(QBrush(QColor("#c85a32")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(x + w - 10, y + 12), 2, 2)

        # 3. İbre (Needle)
        curr_deg = min_angle + (level * (max_angle - min_angle))
        curr_rad = math.radians(curr_deg - 90)
        tip_x = pivot_x + (arm_len * math.cos(curr_rad))
        tip_y = pivot_y + (arm_len * math.sin(curr_rad))

        needle_color = QColor("#d9683e") if level > 0.75 else QColor("#e2d6c7")
        painter.setPen(QPen(needle_color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(pivot_x, pivot_y - 2), QPointF(tip_x, tip_y))

        # İbre Mafsal Kapağı
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#2b221a")))
        painter.drawEllipse(QPointF(pivot_x, pivot_y), 5, 5)
