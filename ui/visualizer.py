"""
Pikap - Hi-Fi Gerçek Zamanlı FFT Ses Spektrum Analizörü (Audio Spectrum Visualizer)
QAudioBufferOutput'tan gelen gerçek zamanlı 24-bant FFT frekans verileriyle
müziğin bas, vokal ve tiz vuruşlarına birebir tepki verir; tampon gelmeyen
akışlarda ise akıcı harmonik yedek moda düşer.
"""

import math
import time
import random
from typing import List
from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtGui import QPainter, QColor, QBrush, QLinearGradient
from PySide6.QtCore import Qt, QTimer, QRectF


class SpectrumVisualizerWidget(QWidget):
    """Gerçek zamanlı FFT destekli Hi-Fi ses spektrum analizörü."""

    def __init__(self, bar_count: int = 18, parent=None):
        super().__init__(parent)
        self.bar_count = max(4, int(bar_count))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(34)
        self.setMinimumWidth(50)

        self._is_playing: bool = False
        self._accent_color = QColor("#FF4D5E")
        self._energy_phase: float = 0.0

        # Gerçek FFT hedef seviyeleri ve son veri zaman damgası
        self._live_targets: List[float] = [0.04] * self.bar_count
        self._last_live_ts: float = 0.0

        # Bar yükseklikleri (0.0 - 1.0) ve yüzen tepe noktaları
        self._bars: List[float] = [0.04] * self.bar_count
        self._peaks: List[float] = [0.04] * self.bar_count
        self._peak_decay: List[float] = [0.0] * self.bar_count

        self._timer = QTimer(self)
        self._timer.setInterval(28)
        self._timer.timeout.connect(self._on_tick)

    def set_playing(self, is_playing: bool):
        self._is_playing = bool(is_playing)
        if self._is_playing and not self._timer.isActive():
            self._timer.start()
        self.update()

    def set_playback_state(self, is_playing: bool):
        self.set_playing(is_playing)

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self.update()

    def set_spectrum_levels(self, bands: List[float]):
        """PlayerController.spectrum_updated sinyalinden gelen gerçek FFT bantlarını uygular."""
        if not bands:
            return
        n_src = len(bands)
        if n_src == self.bar_count:
            mapped = [float(v) for v in bands]
        else:
            mapped = []
            for i in range(self.bar_count):
                pos = (i / float(max(1, self.bar_count - 1))) * (n_src - 1)
                lo = int(math.floor(pos))
                hi = min(n_src - 1, lo + 1)
                frac = pos - lo
                val = bands[lo] * (1.0 - frac) + bands[hi] * frac
                mapped.append(max(0.03, min(1.0, float(val))))
        self._live_targets = mapped
        self._last_live_ts = time.perf_counter()
        if self._is_playing and not self._timer.isActive():
            self._timer.start()

    def _on_tick(self):
        self._energy_phase += 0.12
        has_live_fft = (time.perf_counter() - self._last_live_ts) < 0.28

        all_idle = True
        for i in range(self.bar_count):
            if self._is_playing:
                all_idle = False
                if has_live_fft:
                    target = self._live_targets[i]
                    # Hızlı bas hücumu (attack), doğal yerçekimi düşüşü (release)
                    if target > self._bars[i]:
                        self._bars[i] += (target - self._bars[i]) * 0.72
                    else:
                        self._bars[i] += (target - self._bars[i]) * 0.28
                else:
                    freq = 0.8 + (i * 0.45)
                    wave1 = math.sin(self._energy_phase * freq + i * 0.6)
                    wave2 = math.cos(self._energy_phase * 1.8 - i * 0.4)
                    bass_boost = 1.30 if i < 5 else (1.08 if i < 10 else 0.85)
                    jitter = random.uniform(-0.10, 0.10)
                    raw_target = ((wave1 * 0.45 + wave2 * 0.35 + 0.8) * 0.5) * bass_boost + jitter
                    target = max(0.06, min(0.95, raw_target))
                    if target > self._bars[i]:
                        self._bars[i] += (target - self._bars[i]) * 0.55
                    else:
                        self._bars[i] -= 0.055
            else:
                self._bars[i] = max(0.02, self._bars[i] - 0.08)
                if self._bars[i] > 0.025:
                    all_idle = False

            self._bars[i] = max(0.02, min(1.0, self._bars[i]))

            if self._bars[i] >= self._peaks[i]:
                self._peaks[i] = self._bars[i]
                self._peak_decay[i] = 0.0
            else:
                self._peak_decay[i] += 0.0032
                self._peaks[i] = max(self._bars[i], self._peaks[i] - self._peak_decay[i])

        if not self._is_playing and all_idle:
            self._timer.stop()

        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = self.width()
        h = self.height()
        if w <= 10 or h <= 4:
            return

        spacing = 2.5 if w < 90 else 3.0
        total_spacing = spacing * (self.bar_count - 1)
        bar_w = max(2.0, (w - total_spacing) / float(self.bar_count))

        c_top = self._accent_color
        c_bottom = QColor(self._accent_color)
        c_bottom.setAlpha(115)

        for i in range(self.bar_count):
            bx = i * (bar_w + spacing)
            bar_val = self._bars[i]
            bar_h = max(2.5, (h - 4) * bar_val)
            by = h - bar_h

            grad = QLinearGradient(bx, by, bx, h)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bottom)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawRoundedRect(QRectF(bx, by, bar_w, bar_h), bar_w / 2.0, bar_w / 2.0)

            peak_val = self._peaks[i]
            if peak_val > 0.10:
                peak_y = max(1.0, h - (h - 4) * peak_val - 2.0)
                painter.setBrush(QBrush(QColor(255, 255, 255, 210)))
                painter.drawRoundedRect(QRectF(bx, peak_y, bar_w, 1.8), 0.9, 0.9)
        painter.end()
