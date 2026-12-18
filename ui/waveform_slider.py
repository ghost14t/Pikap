"""
Pikap - Dalga Formlu İlerleme Çubuğu (Waveform SeekBar)
QPainter ile 2 px genişlikte, 2 px aralıklı yuvarlak uçlu dikey çubuklar,
hover zaman balonu, sürükleyerek sarma ve 200 ms düz çizgiden solma geçişi.
"""

from typing import Optional, List
from PySide6.QtWidgets import QWidget, QStackedLayout, QSlider, QToolTip
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QMouseEvent
from PySide6.QtCore import Qt, Signal, QRectF, QPoint, QVariantAnimation, QEasingCurve


def _fmt_ms(ms: int) -> str:
    if ms <= 0:
        return "0:00"
    sec = int(ms // 1000)
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m}:{s:02d}"


class _FallbackLineSlider(QSlider):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.width() > 0:
            ratio = max(0.0, min(1.0, event.position().x() / float(self.width())))
            val = int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))
            self.setValue(val)
            self.sliderMoved.emit(val)
        super().mousePressEvent(event)


class WaveformSeekBar(QWidget):
    """
    İlerleme çubuğu:
    - style='line' veya dalga verisi henüz hazır değilse klasik ince slider gösterir.
    - style='waveform' ve dalga verisi geldiğinde 200 ms yumuşak geçişle QPainter dalga formunu çizer.
    """

    seek_requested = Signal(int)  # position_ms
    sliderPressed = Signal()
    sliderReleased = Signal()
    sliderMoved = Signal(int)

    def __init__(self, parent=None, bar_height: int = 28):
        super().__init__(parent)
        self._bar_height = bar_height
        self.setFixedHeight(bar_height)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._style_mode: str = "line"  # "line" | "waveform"
        self._waveform: Optional[List[float]] = None
        self._duration_ms: int = 0
        self._position_ms: int = 0
        self._is_dragging: bool = False
        self._hover_ratio: Optional[float] = None
        self._accent_color: QColor = QColor("#FF4D5E")
        self._wave_alpha: float = 0.0

        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setDuration(200)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        self._fade_anim.valueChanged.connect(self._on_fade_val)

        # Fallback düz çizgi slider
        self._line_slider = _FallbackLineSlider(self)
        self._line_slider.setRange(0, 1000)
        self._line_slider.sliderPressed.connect(self.sliderPressed.emit)
        self._line_slider.sliderReleased.connect(self._on_line_released)
        self._line_slider.sliderMoved.connect(self._on_line_moved)

        layout = QStackedLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._line_slider)
        self._sync_mode_visibility()

    def _on_fade_val(self, v):
        self._wave_alpha = float(v)
        self.update()

    def set_style_mode(self, mode: str):
        self._style_mode = "waveform" if mode == "waveform" else "line"
        self._sync_mode_visibility()

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self._line_slider.setStyleSheet(f"QSlider::sub-page:horizontal {{ background: {color.name()}; }}")
        self.update()

    def set_waveform_data(self, blob: Optional[bytes]):
        if blob:
            self._waveform = [b / 255.0 for b in blob]
            if self._style_mode == "waveform":
                self._line_slider.setVisible(False)
                self._fade_anim.stop()
                self._fade_anim.setStartValue(0.0)
                self._fade_anim.setEndValue(1.0)
                self._fade_anim.start()
        else:
            self._waveform = None
            self._wave_alpha = 0.0
            self._sync_mode_visibility()
        self.update()

    def _sync_mode_visibility(self):
        use_wave = (self._style_mode == "waveform" and self._waveform is not None)
        self._line_slider.setVisible(not use_wave)
        if use_wave:
            self._wave_alpha = 1.0
        self.update()

    def set_position(self, current_ms: int, total_ms: int):
        self._duration_ms = max(0, int(total_ms))
        if not self._is_dragging:
            self._position_ms = max(0, int(current_ms))
            if total_ms > 0:
                self._line_slider.blockSignals(True)
                self._line_slider.setValue(int((current_ms / total_ms) * 1000))
                self._line_slider.blockSignals(False)
            else:
                self._line_slider.setValue(0)
            self.update()

    def _on_line_moved(self, val: int):
        if self._duration_ms > 0:
            self._position_ms = int((val / 1000.0) * self._duration_ms)
        self.sliderMoved.emit(val)

    def _on_line_released(self):
        if self._duration_ms > 0:
            pos = int((self._line_slider.value() / 1000.0) * self._duration_ms)
            self.seek_requested.emit(pos)
        self.sliderReleased.emit()

    def _ratio_from_x(self, x: float) -> float:
        w = max(1, self.width())
        return max(0.0, min(1.0, x / float(w)))

    def mousePressEvent(self, event: QMouseEvent):
        if self._style_mode == "waveform" and self._waveform and event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = True
            self.sliderPressed.emit()
            ratio = self._ratio_from_x(event.position().x())
            if self._duration_ms > 0:
                self._position_ms = int(ratio * self._duration_ms)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._style_mode == "waveform" and self._waveform:
            ratio = self._ratio_from_x(event.position().x())
            self._hover_ratio = ratio
            if self._duration_ms > 0:
                hover_ms = int(ratio * self._duration_ms)
                QToolTip.showText(
                    event.globalPosition().toPoint() - QPoint(18, 38),
                    _fmt_ms(hover_ms),
                    self,
                )
            if self._is_dragging and self._duration_ms > 0:
                self._position_ms = int(ratio * self._duration_ms)
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._is_dragging and event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            ratio = self._ratio_from_x(event.position().x())
            if self._duration_ms > 0:
                pos_ms = int(ratio * self._duration_ms)
                self._position_ms = pos_ms
                self.seek_requested.emit(pos_ms)
            self.sliderReleased.emit()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        self._hover_ratio = None
        QToolTip.hideText()
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        if self._style_mode != "waveform" or not self._waveform:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setOpacity(max(0.05, min(1.0, self._wave_alpha)))

        w = self.width()
        h = self.height()
        bar_w = 2.0
        gap = 2.0
        step = bar_w + gap
        num_bars = max(1, int((w + gap) // step))

        progress = (self._position_ms / float(self._duration_ms)) if self._duration_ms > 0 else 0.0
        progress = max(0.0, min(1.0, progress))

        wf = self._waveform
        wf_len = len(wf)
        max_bar_h = max(4.0, h - 6.0)
        cy = h / 2.0

        played_color = self._accent_color
        rem_color = QColor("#FFFFFF")
        rem_color.setAlpha(38)  # #FFFFFF26
        hover_color = QColor(self._accent_color)
        hover_color.setAlpha(155)

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(num_bars):
            x = i * step
            bar_ratio = (i + 0.5) / float(num_bars)
            idx = min(wf_len - 1, int(bar_ratio * wf_len))
            amp = max(0.12, wf[idx])
            bh = max(3.0, amp * max_bar_h)
            rect = QRectF(x, cy - bh / 2.0, bar_w, bh)

            if bar_ratio <= progress:
                painter.setBrush(QBrush(played_color))
            elif self._hover_ratio is not None and bar_ratio <= self._hover_ratio:
                painter.setBrush(QBrush(hover_color))
            else:
                painter.setBrush(QBrush(rem_color))

            painter.drawRoundedRect(rect, 1.0, 1.0)
