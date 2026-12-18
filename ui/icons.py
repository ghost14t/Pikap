"""
Pikap - Vektörel İkon Kütüphanesi
Apple Music & Spotify standartlarında, 1.75 px ince çizgili (stroke),
yüksek DPI uyumlu, saf vektörel QPainter ikon seti.
"""

from typing import Dict, Tuple, Optional, Any
from PySide6.QtGui import (
    QPixmap, QPainter, QColor, QPen, QBrush, QPainterPath,
    QPolygonF, QIcon
)
from PySide6.QtCore import Qt, QRectF, QPointF, QSize


class IconRenderer:
    """Tüm arayüz için tutarlı vektör ikonları çizen sınıf."""

    _cache: Dict[Tuple[str, int, str, float], QPixmap] = {}

    @classmethod
    def get_pixmap(cls, name: str, size: int = 20, color: Any = "#F5F5F7", stroke_width: float = 1.75) -> QPixmap:
        if isinstance(color, str):
            c = QColor(color)
        elif isinstance(color, QColor):
            c = color
        else:
            c = QColor("#F5F5F7")

        cache_key = (name, size, c.name(QColor.NameFormat.HexArgb), stroke_width)
        if cache_key in cls._cache:
            return cls._cache[cache_key]

        pix = QPixmap(size * 2, size * 2)  # Retina / High-DPI için 2x
        pix.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(2.0, 2.0)

        # Çizim alanı: 0..size
        s = float(size)
        pen = QPen(c, stroke_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cls._draw_icon(painter, name, s, c, stroke_width)
        painter.end()

        cls._cache[cache_key] = pix
        return pix

    @classmethod
    def get_icon(cls, name: str, size: int = 20, color: Any = "#F5F5F7") -> QIcon:
        return QIcon(cls.get_pixmap(name, size, color))

    @staticmethod
    def _draw_icon(p: QPainter, name: str, s: float, color: QColor, stroke: float):
        m = s * 0.15  # Margin
        w = s - (2 * m)
        cx = s / 2.0
        cy = s / 2.0

        if name == "play":
            p.setBrush(QBrush(color))
            tri = QPolygonF([
                QPointF(cx - w * 0.28, cy - w * 0.40),
                QPointF(cx + w * 0.38, cy),
                QPointF(cx - w * 0.28, cy + w * 0.40)
            ])
            p.drawPolygon(tri)

        elif name == "pause":
            p.setBrush(QBrush(color))
            bw = w * 0.24
            bh = w * 0.75
            p.drawRoundedRect(QRectF(cx - w * 0.32, cy - bh / 2, bw, bh), 1.5, 1.5)
            p.drawRoundedRect(QRectF(cx + w * 0.08, cy - bh / 2, bw, bh), 1.5, 1.5)

        elif name == "next":
            p.setBrush(QBrush(color))
            tri = QPolygonF([
                QPointF(cx - w * 0.36, cy - w * 0.34),
                QPointF(cx + w * 0.14, cy),
                QPointF(cx - w * 0.36, cy + w * 0.34)
            ])
            p.drawPolygon(tri)
            p.drawLine(QPointF(cx + w * 0.28, cy - w * 0.34), QPointF(cx + w * 0.28, cy + w * 0.34))

        elif name == "prev":
            p.setBrush(QBrush(color))
            tri = QPolygonF([
                QPointF(cx + w * 0.36, cy - w * 0.34),
                QPointF(cx - w * 0.14, cy),
                QPointF(cx + w * 0.36, cy + w * 0.34)
            ])
            p.drawPolygon(tri)
            p.drawLine(QPointF(cx - w * 0.28, cy - w * 0.34), QPointF(cx - w * 0.28, cy + w * 0.34))

        elif name == "shuffle":
            p1 = QPainterPath()
            p1.moveTo(cx - w * 0.45, cy - w * 0.25)
            p1.cubicTo(cx - w * 0.05, cy - w * 0.25, cx + w * 0.05, cy + w * 0.25, cx + w * 0.45, cy + w * 0.25)
            p.drawPath(p1)

            p2 = QPainterPath()
            p2.moveTo(cx - w * 0.45, cy + w * 0.25)
            p2.cubicTo(cx - w * 0.05, cy + w * 0.25, cx + w * 0.05, cy - w * 0.25, cx + w * 0.45, cy - w * 0.25)
            p.drawPath(p2)

            # Ok uçları
            p.drawLine(QPointF(cx + w * 0.25, cy - w * 0.25), QPointF(cx + w * 0.45, cy - w * 0.25))
            p.drawLine(QPointF(cx + w * 0.32, cy - w * 0.40), QPointF(cx + w * 0.45, cy - w * 0.25))

        elif name == "repeat":
            path = QPainterPath()
            path.arcMoveTo(QRectF(cx - w * 0.42, cy - w * 0.42, w * 0.84, w * 0.84), 45)
            path.arcTo(QRectF(cx - w * 0.42, cy - w * 0.42, w * 0.84, w * 0.84), 45, 275)
            p.drawPath(path)
            # Ok ucu
            p.drawLine(QPointF(cx + w * 0.30, cy - w * 0.35), QPointF(cx + w * 0.05, cy - w * 0.45))
            p.drawLine(QPointF(cx + w * 0.30, cy - w * 0.35), QPointF(cx + w * 0.32, cy - w * 0.08))

        elif name == "repeat_one":
            IconRenderer._draw_icon(p, "repeat", s, color, stroke)
            # Ortaya küçük "1" çiz
            p.drawLine(QPointF(cx - 1, cy - 2.5), QPointF(cx, cy - 3.5))
            p.drawLine(QPointF(cx, cy - 3.5), QPointF(cx, cy + 3.5))

        elif name == "heart":
            # Boş kalp
            path = QPainterPath()
            path.moveTo(cx, cy + w * 0.36)
            path.cubicTo(cx - w * 0.50, cy, cx - w * 0.50, cy - w * 0.36, cx - w * 0.22, cy - w * 0.36)
            path.cubicTo(cx - w * 0.06, cy - w * 0.36, cx, cy - w * 0.16, cx, cy - w * 0.16)
            path.cubicTo(cx, cy - w * 0.16, cx + w * 0.06, cy - w * 0.36, cx + w * 0.22, cy - w * 0.36)
            path.cubicTo(cx + w * 0.50, cy - w * 0.36, cx + w * 0.50, cy, cx, cy + w * 0.36)
            p.drawPath(path)

        elif name == "heart_filled":
            # Dolu kalp
            p.setBrush(QBrush(color))
            path = QPainterPath()
            path.moveTo(cx, cy + w * 0.36)
            path.cubicTo(cx - w * 0.50, cy, cx - w * 0.50, cy - w * 0.36, cx - w * 0.22, cy - w * 0.36)
            path.cubicTo(cx - w * 0.06, cy - w * 0.36, cx, cy - w * 0.16, cx, cy - w * 0.16)
            path.cubicTo(cx, cy - w * 0.16, cx + w * 0.06, cy - w * 0.36, cx + w * 0.22, cy - w * 0.36)
            path.cubicTo(cx + w * 0.50, cy - w * 0.36, cx + w * 0.50, cy, cx, cy + w * 0.36)
            p.drawPath(path)

        elif name == "volume":
            # Hoparlör
            p.setBrush(QBrush(color))
            spk = QPolygonF([
                QPointF(cx - w * 0.42, cy - w * 0.18),
                QPointF(cx - w * 0.20, cy - w * 0.18),
                QPointF(cx + w * 0.05, cy - w * 0.38),
                QPointF(cx + w * 0.05, cy + w * 0.38),
                QPointF(cx - w * 0.20, cy + w * 0.18),
                QPointF(cx - w * 0.42, cy + w * 0.18)
            ])
            p.drawPolygon(spk)
            # Dalgalar
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(cx - w * 0.10, cy - w * 0.24, w * 0.35, w * 0.48), -50 * 16, 100 * 16)
            p.drawArc(QRectF(cx - w * 0.05, cy - w * 0.42, w * 0.55, w * 0.84), -55 * 16, 110 * 16)

        elif name == "volume_mute":
            # Sessiz (X ile)
            p.setBrush(QBrush(color))
            spk = QPolygonF([
                QPointF(cx - w * 0.42, cy - w * 0.18),
                QPointF(cx - w * 0.20, cy - w * 0.18),
                QPointF(cx + w * 0.05, cy - w * 0.38),
                QPointF(cx + w * 0.05, cy + w * 0.38),
                QPointF(cx - w * 0.20, cy + w * 0.18),
                QPointF(cx - w * 0.42, cy + w * 0.18)
            ])
            p.drawPolygon(spk)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(cx + w * 0.20, cy - w * 0.18), QPointF(cx + w * 0.45, cy + w * 0.18))
            p.drawLine(QPointF(cx + w * 0.45, cy - w * 0.18), QPointF(cx + w * 0.20, cy + w * 0.18))

        elif name == "search":
            r = w * 0.30
            p.drawEllipse(QPointF(cx - w * 0.08, cy - w * 0.08), r, r)
            p.drawLine(QPointF(cx + w * 0.13, cy + w * 0.13), QPointF(cx + w * 0.42, cy + w * 0.42))

        elif name == "home":
            path = QPainterPath()
            path.moveTo(cx - w * 0.40, cy + w * 0.40)
            path.lineTo(cx - w * 0.40, cy - w * 0.05)
            path.lineTo(cx, cy - w * 0.42)
            path.lineTo(cx + w * 0.40, cy - w * 0.05)
            path.lineTo(cx + w * 0.40, cy + w * 0.40)
            path.closeSubpath()
            p.drawPath(path)
            # Kapı
            p.drawRect(QRectF(cx - w * 0.12, cy + w * 0.12, w * 0.24, w * 0.28))

        elif name == "library":
            # 3 Kitap / Kaset
            p.drawRoundedRect(QRectF(cx - w * 0.42, cy - w * 0.38, w * 0.22, w * 0.76), 2, 2)
            p.drawRoundedRect(QRectF(cx - w * 0.11, cy - w * 0.38, w * 0.22, w * 0.76), 2, 2)
            # Eğik üçüncü kitap
            p.save()
            p.translate(cx + w * 0.25, cy + w * 0.05)
            p.rotate(14)
            p.drawRoundedRect(QRectF(-w * 0.11, -w * 0.38, w * 0.22, w * 0.76), 2, 2)
            p.restore()

        elif name == "artist":
            # İnsan silüeti
            p.drawEllipse(QPointF(cx, cy - w * 0.16), w * 0.24, w * 0.24)
            path = QPainterPath()
            path.arcMoveTo(QRectF(cx - w * 0.42, cy + w * 0.02, w * 0.84, w * 0.70), 0)
            path.arcTo(QRectF(cx - w * 0.42, cy + w * 0.02, w * 0.84, w * 0.70), 0, 180)
            p.drawPath(path)

        elif name == "album":
            # Plak / CD
            p.drawEllipse(QPointF(cx, cy), w * 0.44, w * 0.44)
            p.drawEllipse(QPointF(cx, cy), w * 0.16, w * 0.16)
            p.drawPoint(QPointF(cx, cy))

        elif name == "clock":
            p.drawEllipse(QPointF(cx, cy), w * 0.44, w * 0.44)
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy - w * 0.24))
            p.drawLine(QPointF(cx, cy), QPointF(cx + w * 0.18, cy))

        elif name == "queue":
            p.drawLine(QPointF(cx - w * 0.42, cy - w * 0.28), QPointF(cx + w * 0.42, cy - w * 0.28))
            p.drawLine(QPointF(cx - w * 0.42, cy), QPointF(cx + w * 0.42, cy))
            p.drawLine(QPointF(cx - w * 0.42, cy + w * 0.28), QPointF(cx + w * 0.15, cy + w * 0.28))
            # Sağ altta küçük müzik notası/ok
            p.drawLine(QPointF(cx + w * 0.28, cy + w * 0.18), QPointF(cx + w * 0.42, cy + w * 0.28))
            p.drawLine(QPointF(cx + w * 0.42, cy + w * 0.28), QPointF(cx + w * 0.28, cy + w * 0.38))

        elif name == "lyrics":
            # Konuşma / şarkı sözü baloncuğu
            path = QPainterPath()
            path.addRoundedRect(QRectF(cx - w * 0.42, cy - w * 0.38, w * 0.84, w * 0.62), 4, 4)
            path.moveTo(cx - w * 0.15, cy + w * 0.24)
            path.lineTo(cx - w * 0.25, cy + w * 0.44)
            path.lineTo(cx + w * 0.05, cy + w * 0.24)
            p.drawPath(path)
            # İki satır
            p.drawLine(QPointF(cx - w * 0.24, cy - w * 0.15), QPointF(cx + w * 0.24, cy - w * 0.15))
            p.drawLine(QPointF(cx - w * 0.24, cy + w * 0.05), QPointF(cx + w * 0.12, cy + w * 0.05))

        elif name == "equalizer":
            # 3 EQ çubuğu
            p.drawLine(QPointF(cx - w * 0.30, cy - w * 0.40), QPointF(cx - w * 0.30, cy + w * 0.40))
            p.drawLine(QPointF(cx, cy - w * 0.40), QPointF(cx, cy + w * 0.40))
            p.drawLine(QPointF(cx + w * 0.30, cy - w * 0.40), QPointF(cx + w * 0.30, cy + w * 0.40))
            # Slayder düğmeleri
            p.setBrush(QBrush(color))
            p.drawEllipse(QPointF(cx - w * 0.30, cy - w * 0.10), 3.0, 3.0)
            p.drawEllipse(QPointF(cx, cy + w * 0.15), 3.0, 3.0)
            p.drawEllipse(QPointF(cx + w * 0.30, cy - w * 0.20), 3.0, 3.0)

        elif name == "plus":
            p.drawLine(QPointF(cx - w * 0.38, cy), QPointF(cx + w * 0.38, cy))
            p.drawLine(QPointF(cx, cy - w * 0.38), QPointF(cx, cy + w * 0.38))

        elif name == "close":
            p.drawLine(QPointF(cx - w * 0.32, cy - w * 0.32), QPointF(cx + w * 0.32, cy + w * 0.32))
            p.drawLine(QPointF(cx + w * 0.32, cy - w * 0.32), QPointF(cx - w * 0.32, cy + w * 0.32))

        elif name == "folder":
            path = QPainterPath()
            path.moveTo(cx - w * 0.44, cy - w * 0.25)
            path.lineTo(cx - w * 0.15, cy - w * 0.25)
            path.lineTo(cx - w * 0.05, cy - w * 0.12)
            path.lineTo(cx + w * 0.44, cy - w * 0.12)
            path.lineTo(cx + w * 0.44, cy + w * 0.35)
            path.lineTo(cx - w * 0.44, cy + w * 0.35)
            path.closeSubpath()
            p.drawPath(path)

        elif name == "more":
            p.setBrush(QBrush(color))
            p.drawEllipse(QPointF(cx - w * 0.32, cy), 2.2, 2.2)
            p.drawEllipse(QPointF(cx, cy), 2.2, 2.2)
            p.drawEllipse(QPointF(cx + w * 0.32, cy), 2.2, 2.2)

        elif name == "chevron_down":
            p.drawLine(QPointF(cx - w * 0.30, cy - w * 0.15), QPointF(cx, cy + w * 0.15))
            p.drawLine(QPointF(cx, cy + w * 0.15), QPointF(cx + w * 0.30, cy - w * 0.15))

        elif name == "expand":
            p.drawLine(QPointF(cx - w * 0.38, cy + w * 0.15), QPointF(cx - w * 0.38, cy - w * 0.38))
            p.drawLine(QPointF(cx - w * 0.38, cy - w * 0.38), QPointF(cx + w * 0.15, cy - w * 0.38))
            p.drawLine(QPointF(cx - w * 0.38, cy - w * 0.38), QPointF(cx + w * 0.38, cy + w * 0.38))
            p.drawLine(QPointF(cx + w * 0.38, cy - w * 0.15), QPointF(cx + w * 0.38, cy + w * 0.38))
            p.drawLine(QPointF(cx + w * 0.38, cy + w * 0.38), QPointF(cx - w * 0.15, cy + w * 0.38))

        elif name == "settings":
            p.drawEllipse(QPointF(cx, cy), w * 0.20, w * 0.20)
            path = QPainterPath()
            path.addEllipse(QPointF(cx, cy), w * 0.42, w * 0.42)
            p.drawPath(path)

        elif name == "mic":
            # Apple Music Sing Mikrofon İkonu
            p.drawRoundedRect(QRectF(cx - w * 0.16, cy - w * 0.42, w * 0.32, w * 0.50), w * 0.16, w * 0.16)
            path = QPainterPath()
            path.arcMoveTo(QRectF(cx - w * 0.28, cy - w * 0.24, w * 0.56, w * 0.50), 0)
            path.arcTo(QRectF(cx - w * 0.28, cy - w * 0.24, w * 0.56, w * 0.50), 0, -180)
            p.drawPath(path)
            p.drawLine(QPointF(cx, cy + w * 0.26), QPointF(cx, cy + w * 0.42))
            p.drawLine(QPointF(cx - w * 0.20, cy + w * 0.42), QPointF(cx + w * 0.20, cy + w * 0.42))

        elif name == "share":
            # Spotify / Apple Music Paylaşım İkonu
            p.drawEllipse(QPointF(cx + w * 0.28, cy - w * 0.28), 3.0, 3.0)
            p.drawEllipse(QPointF(cx + w * 0.28, cy + w * 0.28), 3.0, 3.0)
            p.drawEllipse(QPointF(cx - w * 0.28, cy), 3.0, 3.0)
            p.drawLine(QPointF(cx - w * 0.24, cy - 2), QPointF(cx + w * 0.24, cy - w * 0.26))
            p.drawLine(QPointF(cx - w * 0.24, cy + 2), QPointF(cx + w * 0.24, cy + w * 0.26))

        elif name == "mini_player":
            # Floating Mini Player İkonu
            p.drawRoundedRect(QRectF(cx - w * 0.42, cy - w * 0.35, w * 0.84, w * 0.70), 3, 3)
            p.drawRoundedRect(QRectF(cx - w * 0.05, cy, w * 0.40, w * 0.28), 2, 2)
            p.drawLine(QPointF(cx - w * 0.32, cy - w * 0.15), QPointF(cx + w * 0.15, cy - w * 0.15))

        elif name == "trash":
            # Çöp kutusu
            p.drawLine(QPointF(cx - w * 0.35, cy - w * 0.25), QPointF(cx + w * 0.35, cy - w * 0.25))
            p.drawRoundedRect(QRectF(cx - w * 0.25, cy - w * 0.25, w * 0.50, w * 0.65), 2, 2)
            p.drawLine(QPointF(cx - w * 0.10, cy - w * 0.12), QPointF(cx - w * 0.10, cy + w * 0.25))
            p.drawLine(QPointF(cx + w * 0.10, cy - w * 0.12), QPointF(cx + w * 0.10, cy + w * 0.25))
            p.drawLine(QPointF(cx - w * 0.14, cy - w * 0.38), QPointF(cx + w * 0.14, cy - w * 0.38))

        elif name == "edit":
            # Kalem (Düzenle) ikonu
            path = QPainterPath()
            path.moveTo(cx - w * 0.36, cy + w * 0.36)
            path.lineTo(cx - w * 0.32, cy + w * 0.12)
            path.lineTo(cx + w * 0.18, cy - w * 0.38)
            path.lineTo(cx + w * 0.38, cy - w * 0.18)
            path.lineTo(cx - w * 0.12, cy + w * 0.32)
            path.closeSubpath()
            p.drawPath(path)
            p.drawLine(QPointF(cx + w * 0.06, cy - w * 0.26), QPointF(cx + w * 0.26, cy - w * 0.06))

        else:
            # Yedek nokta
            p.drawEllipse(QPointF(cx, cy), 3.0, 3.0)
