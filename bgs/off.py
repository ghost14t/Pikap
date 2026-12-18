"""
Pikap - Kapalı Arka Plan (Düz Koyu Zemin + Yumuşak Ortam Işığı)
"""

from PySide6.QtGui import QPainter, QColor, QRadialGradient, QBrush
from PySide6.QtCore import QRect, QPointF
from bgs.base import BaseBackground


class OffBackground(BaseBackground):
    """Derin grafit (#0E0E10) veya açık (#F5F5F7) zemin üzerinde hafif ortam ışığı."""

    def __init__(self):
        super().__init__()
        self.theme_mode: str = "dark"

    def paint(self, painter: QPainter, rect: QRect):
        is_light = (getattr(self, "theme_mode", "dark") == "light")
        base_col = QColor("#F5F5F7") if is_light else QColor("#0E0E10")
        painter.fillRect(rect, base_col)
        if self.palette:
            accent = self.palette[0]
            cx = rect.width() * 0.55
            cy = rect.height() * 0.12
            rad = max(rect.width(), rect.height()) * 0.65
            grad = QRadialGradient(QPointF(cx, cy), rad)
            c_top = QColor(accent)
            c_top.setAlpha(18 if is_light else 28)
            c_mid = QColor(accent)
            c_mid.setAlpha(7 if is_light else 10)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(0.45, c_mid)
            end_col = QColor(245, 245, 247, 0) if is_light else QColor(14, 14, 16, 0)
            grad.setColorAt(1.0, end_col)
            painter.fillRect(rect, QBrush(grad))
