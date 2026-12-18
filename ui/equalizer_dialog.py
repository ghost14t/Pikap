"""
Pikap - Apple & Spotify Standartlarında 10-Bant Grafik Ekolayzer
32Hz, 64Hz, 125Hz, 250Hz, 500Hz, 1kHz, 2kHz, 4kHz, 8kHz, 16kHz
Akıcı spline görselleştiricisi ve hazır ses profilleri.
"""

from typing import List, Dict, Tuple
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QSlider, QWidget, QFrame
)
from PySide6.QtGui import (
    QPainter, QColor, QPen, QBrush, QFont, QPainterPath,
    QLinearGradient
)
from PySide6.QtCore import Qt, Signal, QRectF, QPointF

BAND_LABELS = ["32 Hz", "64 Hz", "125 Hz", "250 Hz", "500 Hz", "1 kHz", "2 kHz", "4 kHz", "8 kHz", "16 kHz"]

SPOTIFY_10_PRESETS: Dict[str, List[int]] = {
    "Düz (Flat)": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    "Bas Güçlendirici (Bass Boost)": [7, 6, 5, 3, 1, 0, 0, 0, 0, 0],
    "Bas Azaltıcı (Bass Reducer)": [-6, -5, -4, -2, 0, 0, 0, 0, 0, 0],
    "Akustik (Acoustic)": [4, 3, 2, 1, 2, 3, 3, 4, 4, 3],
    "Elektronik (Electronic)": [5, 4, 2, 0, -1, 1, 2, 3, 5, 4],
    "Hip-Hop": [6, 5, 3, 1, 0, 1, 2, 3, 2, 1],
    "Caz (Jazz)": [3, 2, 1, 1, 2, 2, 3, 3, 2, 2],
    "Pop": [-1, 1, 3, 4, 3, 1, 0, -1, -1, -2],
    "R&B": [4, 6, 4, 1, -1, 1, 2, 3, 3, 2],
    "Rock": [5, 4, 2, -1, 0, 1, 2, 3, 5, 5],
    "Vokal Güçlendirici (Vocal Boost)": [-2, -2, -1, 2, 5, 5, 4, 2, 1, 0],
    "Tiz Güçlendirici (Treble Boost)": [0, 0, 0, 0, 1, 2, 4, 6, 7, 8],
    "Tiz Azaltıcı (Treble Reducer)": [0, 0, 0, 0, -1, -2, -4, -5, -7, -8],
    "Kulaklık Optimizasyonu": [3, 2, 1, 0, 1, 2, 3, 4, 3, 2],
}


class EQCurveWidget10(QWidget):
    """10 bantlı akıcı spline eğrisi görselleştiricisi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(120)
        self._values: List[int] = [0] * 10
        self._enabled: bool = True
        self._accent_color = QColor("#FF4D5E")

    def set_values(self, values: List[int], enabled: bool = True, accent_color: QColor = None):
        self._values = list(values)
        self._enabled = enabled
        if accent_color:
            self._accent_color = accent_color
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        margin_x = 32.0
        margin_y = 14.0
        plot_w = w - (margin_x * 2)
        plot_h = h - (margin_y * 2)
        center_y = margin_y + (plot_h / 2.0)

        # Arka plan
        painter.fillRect(QRectF(0, 0, w, h), QColor("#141416"))

        # Izgara çizgileri
        painter.setPen(QPen(QColor(255, 255, 255, 14), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(margin_x - 10, margin_y), QPointF(w - margin_x + 10, margin_y))
        painter.drawLine(QPointF(margin_x - 10, margin_y + plot_h), QPointF(w - margin_x + 10, margin_y + plot_h))

        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        painter.drawLine(QPointF(margin_x - 10, center_y), QPointF(w - margin_x + 10, center_y))

        # dB Etiketleri
        painter.setFont(QFont("Segoe UI", 8))
        painter.setPen(QColor("#6B6B73"))
        painter.drawText(QRectF(2, margin_y - 6, 24, 12), Qt.AlignmentFlag.AlignRight, "+12")
        painter.drawText(QRectF(2, center_y - 6, 24, 12), Qt.AlignmentFlag.AlignRight, "0")
        painter.drawText(QRectF(2, margin_y + plot_h - 6, 24, 12), Qt.AlignmentFlag.AlignRight, "-12")

        # Noktalar
        num_points = len(self._values)
        step_x = plot_w / float(num_points - 1)
        points: List[QPointF] = []

        for i, val in enumerate(self._values):
            px = margin_x + (i * step_x)
            ratio = (-val + 12.0) / 24.0
            py = margin_y + (ratio * plot_h)
            points.append(QPointF(px, py))

        # Spline Eğrisi
        curve_path = QPainterPath()
        curve_path.moveTo(points[0])

        for i in range(len(points) - 1):
            p0 = points[i]
            p1 = points[i + 1]
            ctrl_dist = (p1.x() - p0.x()) / 2.0
            c1 = QPointF(p0.x() + ctrl_dist, p0.y())
            c2 = QPointF(p1.x() - ctrl_dist, p1.y())
            curve_path.cubicTo(c1, c2, p1)

        # Gradyan dolgu
        fill_path = QPainterPath(curve_path)
        fill_path.lineTo(points[-1].x(), center_y)
        fill_path.lineTo(points[0].x(), center_y)
        fill_path.closeSubpath()

        accent = self._accent_color if self._enabled else QColor("#6B6B73")
        grad = QLinearGradient(0, margin_y, 0, margin_y + plot_h)
        grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 70))
        grad.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 25))
        grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawPath(fill_path)

        # Çizgi ve noktalar
        painter.setPen(QPen(accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(curve_path)

        for pt in points:
            painter.setPen(QPen(QColor("#141416"), 2))
            painter.setBrush(QBrush(accent))
            painter.drawEllipse(pt, 4.0, 4.0)


class EqualizerDialog(QDialog):
    """10-Bant Grafik Ekolayzer Penceresi."""

    eq_settings_changed = Signal(bool, list, str)

    def __init__(self, current_gains: List[int] = None, is_enabled: bool = True,
                 current_preset: str = "Düz (Flat)", accent_color: QColor = None, parent=None):
        super().__init__(parent)
        from i18n import get_language
        self._is_en = (get_language() == "en")
        self.setWindowTitle("Equalizer — 10-Band DSP Audio" if self._is_en else "Ekolayzer — 10 Bant DSP Ses Motoru")
        self.setFixedSize(620, 470)
        self.setStyleSheet("""
            QDialog {
                background-color: #141416;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }
        """)

        self._gains = list(current_gains) if current_gains and len(current_gains) == 10 else [0] * 10
        self._is_enabled = is_enabled
        self._current_preset = current_preset
        self._accent_color = accent_color or QColor("#FF4D5E")
        self._sliders: List[QSlider] = []
        self._val_labels: List[QLabel] = []

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # 1. Başlık ve Açma/Kapama Butonu
        top_row = QHBoxLayout()
        title_lbl = QLabel("10-Band DSP Equalizer" if self._is_en else "10-Bant DSP Ekolayzer", self)
        title_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #FFFFFF;")
        top_row.addWidget(title_lbl)

        dsp_badge = QLabel("LIVE DSP", self)
        dsp_badge.setStyleSheet(
            f"color: {self._accent_color.name()}; background: rgba(255,255,255,0.06); "
            "border: 1px solid rgba(255,255,255,0.12); border-radius: 5px; font-size: 9.5px; "
            "font-weight: 800; padding: 2px 7px; letter-spacing: 0.6px;"
        )
        top_row.addWidget(dsp_badge)

        top_row.addStretch()

        on_txt = ("On" if self._is_en else "Açık") if self._is_enabled else ("Off" if self._is_en else "Kapalı")
        self.btn_toggle = QPushButton(on_txt, self)
        self.btn_toggle.setCheckable(True)
        self.btn_toggle.setChecked(self._is_enabled)
        self.btn_toggle.setFixedWidth(80)
        self.btn_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle.setStyleSheet("""
            QPushButton {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                color: #FFFFFF;
                font-weight: 600;
                padding: 6px;
            }
            QPushButton:checked {
                background-color: #FFFFFF;
                color: #0E0E10;
            }
        """)
        self.btn_toggle.clicked.connect(self._on_toggle_clicked)
        top_row.addWidget(self.btn_toggle)

        root.addLayout(top_row)

        # 2. Hazır Ayar (Preset) Seçici
        preset_row = QHBoxLayout()
        preset_row.setSpacing(10)

        p_lbl = QLabel("Preset:" if self._is_en else "Profil:", self)
        p_lbl.setStyleSheet("color: #A1A1AA; font-weight: 500;")
        preset_row.addWidget(p_lbl)

        self.combo_presets = QComboBox(self)
        self.combo_presets.setObjectName("modernSortCombo")
        for name in SPOTIFY_10_PRESETS.keys():
            self.combo_presets.addItem(name)
        self.combo_presets.addItem("Özel (Custom)")

        idx = self.combo_presets.findText(self._current_preset)
        if idx >= 0:
            self.combo_presets.setCurrentIndex(idx)
        else:
            self.combo_presets.setCurrentText("Özel (Custom)")

        self.combo_presets.currentTextChanged.connect(self._on_preset_changed)
        preset_row.addWidget(self.combo_presets, stretch=1)

        btn_reset = QPushButton("Reset" if self._is_en else "Sıfırla", self)
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                color: #A1A1AA;
                font-size: 12px;
                padding: 5px 12px;
            }
            QPushButton:hover {
                background: #1B1B1F;
                color: #FFFFFF;
            }
        """)
        btn_reset.clicked.connect(lambda: self.combo_presets.setCurrentText("Düz (Flat)"))
        preset_row.addWidget(btn_reset)

        root.addLayout(preset_row)

        # 3. Görsel Eğri
        self.curve_widget = EQCurveWidget10(self)
        self.curve_widget.set_values(self._gains, self._is_enabled, self._accent_color)
        root.addWidget(self.curve_widget)

        # 4. 10 Dikey Kaydırıcı
        sliders_frame = QFrame(self)
        sliders_frame.setStyleSheet("""
            QFrame {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
            }
        """)
        sliders_layout = QHBoxLayout(sliders_frame)
        sliders_layout.setContentsMargins(12, 10, 12, 10)
        sliders_layout.setSpacing(10)

        for i, label in enumerate(BAND_LABELS):
            col = QVBoxLayout()
            col.setSpacing(4)
            col.setAlignment(Qt.AlignmentFlag.AlignCenter)

            val_lbl = QLabel(self._format_db(self._gains[i]), sliders_frame)
            val_lbl.setStyleSheet("color: #FFFFFF; font-size: 9.5px; font-weight: 600;")
            val_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._val_labels.append(val_lbl)
            col.addWidget(val_lbl)

            slider = QSlider(Qt.Orientation.Vertical, sliders_frame)
            slider.setRange(-12, 12)
            slider.setValue(self._gains[i])
            slider.setFixedHeight(110)
            slider.setCursor(Qt.CursorShape.PointingHandCursor)
            slider.valueChanged.connect(lambda val, idx=i: self._on_slider_moved(idx, val))
            self._sliders.append(slider)
            col.addWidget(slider, alignment=Qt.AlignmentFlag.AlignCenter)

            freq_lbl = QLabel(label, sliders_frame)
            freq_lbl.setStyleSheet("color: #6B6B73; font-size: 9px; font-weight: 500;")
            freq_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(freq_lbl)

            sliders_layout.addLayout(col)

        root.addWidget(sliders_frame)

        # 5. Kapat Butonu
        btn_ok = QPushButton("Close" if self._is_en else "Kapat", self)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #0E0E10;
                border: none;
                border-radius: 6px;
                font-size: 13px;
                font-weight: 600;
                padding: 8px 24px;
            }
            QPushButton:hover {
                background-color: #F5F5F7;
            }
        """)
        btn_ok.clicked.connect(self.accept)
        root.addWidget(btn_ok, alignment=Qt.AlignmentFlag.AlignRight)

    def _format_db(self, val: int) -> str:
        return f"+{val}" if val > 0 else f"{val}"

    def _on_toggle_clicked(self):
        self._is_enabled = self.btn_toggle.isChecked()
        self.btn_toggle.setText(("On" if self._is_en else "Açık") if self._is_enabled else ("Off" if self._is_en else "Kapalı"))
        self.curve_widget.set_values(self._gains, self._is_enabled, self._accent_color)
        self.eq_settings_changed.emit(self._is_enabled, self._gains, self.combo_presets.currentText())

    def _on_preset_changed(self, preset_name: str):
        if preset_name in SPOTIFY_10_PRESETS:
            new_vals = SPOTIFY_10_PRESETS[preset_name]
            self._gains = list(new_vals)
            for i, val in enumerate(new_vals):
                self._sliders[i].blockSignals(True)
                self._sliders[i].setValue(val)
                self._sliders[i].blockSignals(False)
                self._val_labels[i].setText(self._format_db(val))

            self.curve_widget.set_values(self._gains, self._is_enabled, self._accent_color)
            self.eq_settings_changed.emit(self._is_enabled, self._gains, preset_name)

    def _on_slider_moved(self, index: int, value: int):
        self._gains[index] = value
        self._val_labels[index].setText(self._format_db(value))
        self.curve_widget.set_values(self._gains, self._is_enabled, self._accent_color)

        self.combo_presets.blockSignals(True)
        self.combo_presets.setCurrentText("Özel (Custom)")
        self.combo_presets.blockSignals(False)

        self.eq_settings_changed.emit(self._is_enabled, self._gains, "Özel (Custom)")
