"""
Pikap - Minimalist Koyu Cam Açılış Ekranı (Splash Screen)
Uygulama ve veritabanı yüklenirken sıfır gecikmeyle beliren modern başlangıç penceresi.
"""

import math
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import (
    QPainter, QColor, QFont, QLinearGradient, QRadialGradient,
    QPainterPath, QBrush, QPen
)
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QPropertyAnimation, QEasingCurve

from ui.icons import IconRenderer


class PikapSplashScreen(QWidget):
    """Çerçevesiz, koyu grafit & vurgu parıltılı modern Pikap açılış ekranı."""

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(360, 200)
        self._phase: float = 0.0
        self._status_text: str = "Kitaplık hazırlanıyor…"
        self._accent = QColor("#FF4D5E")
        self._logo_pix = IconRenderer.get_pixmap("album", 44, "#FFFFFF", stroke_width=2.0)

        self._timer = QTimer(self)
        self._timer.setInterval(24)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._center_on_screen()

    def _center_on_screen(self):
        scr = self.screen()
        if scr:
            geo = scr.availableGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )

    def set_status(self, text: str):
        self._status_text = text
        self.update()

    def finish_with_fade(self):
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(180)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._cleanup_close)
        self._anim.start()

    def _cleanup_close(self):
        self._timer.stop()
        self.close()
        self.deleteLater()

    def _tick(self):
        self._phase += 0.08
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w = float(self.width())
        h = float(self.height())
        card = QRectF(8.0, 8.0, w - 16.0, h - 16.0)

        # Dış yumuşak gölge
        p.setPen(Qt.PenStyle.NoPen)
        for pad, alpha in ((6.0, 26), (3.0, 52)):
            p.setBrush(QBrush(QColor(0, 0, 0, alpha)))
            p.drawRoundedRect(card.adjusted(-pad, -pad + 2, pad, pad + 3), 22.0, 22.0)

        clip = QPainterPath()
        clip.addRoundedRect(card, 18.0, 18.0)
        p.save()
        p.setClipPath(clip)

        # Koyu grafit zemin
        p.fillRect(card, QColor("#121216"))

        # Nefes alan vurgu parıltısı
        glow_r = 140.0 + math.sin(self._phase) * 16.0
        rg = QRadialGradient(QPointF(w * 0.5, h * 0.34), glow_r)
        rg.setColorAt(0.0, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 68))
        rg.setColorAt(1.0, QColor(18, 18, 22, 0))
        p.fillRect(card, QBrush(rg))

        # İkon + Başlık (2x Retina pixmap tam 44x44 hedef dikdörtgene ortalı çizilir)
        logo_rect = QRectF((w - 44.0) * 0.5, 24.0, 44.0, 44.0)
        p.drawPixmap(logo_rect, self._logo_pix, QRectF(self._logo_pix.rect()))

        p.setFont(QFont("Segoe UI", 19, QFont.Weight.ExtraBold))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(16.0, 74.0, w - 32.0, 34.0), Qt.AlignmentFlag.AlignCenter, "Pikap")

        p.setFont(QFont("Segoe UI", 9.5, QFont.Weight.Medium))
        p.setPen(QColor("#A1A1AA"))
        p.drawText(QRectF(24.0, 112.0, w - 48.0, 22.0), Qt.AlignmentFlag.AlignCenter, self._status_text)

        # Akıcı kayan ince ilerleme çubuğu
        bar_bg = QRectF(72.0, h - 32.0, w - 144.0, 4.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(255, 255, 255, 24)))
        p.drawRoundedRect(bar_bg, 2.0, 2.0)

        seg_w = bar_bg.width() * 0.38
        travel = (math.sin(self._phase * 1.15) + 1.0) * 0.5
        seg_x = bar_bg.left() + travel * (bar_bg.width() - seg_w)
        lg = QLinearGradient(seg_x, 0, seg_x + seg_w, 0)
        lg.setColorAt(0.0, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 120))
        lg.setColorAt(0.5, self._accent)
        lg.setColorAt(1.0, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 120))
        p.setBrush(QBrush(lg))
        p.drawRoundedRect(QRectF(seg_x, bar_bg.top(), seg_w, bar_bg.height()), 2.0, 2.0)

        p.restore()

        # İnce cam kenarlık
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(card, 18.0, 18.0)
        p.end()
