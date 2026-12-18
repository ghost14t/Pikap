"""
Pikap - Ayarlar Özel Kontrolleri
Segmentli kontrol, Tema seçim kartları, Vurgu rengi seçici, Arka plan ızgarası.
"""

from typing import List, Tuple, Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel,
    QColorDialog, QFrame, QGridLayout
)
from PySide6.QtGui import QColor, QPainter, QBrush, QPen, QLinearGradient, QPixmap
from PySide6.QtCore import Qt, Signal, QRectF, QPointF

from ui.icons import IconRenderer


class SegmentedControl(QFrame):
    """Modern segmentli seçenek kontrolü (örn: Türkçe | English)."""

    selection_changed = Signal(str)

    def __init__(self, options: List[Tuple[str, str]], current_key: str = "", accent_color: str = "#FF4D5E", parent=None):
        super().__init__(parent)
        self._options = options  # [(key, label), ...]
        self._current_key = current_key or (options[0][0] if options else "")
        self._accent_color = QColor(accent_color)
        self._buttons = {}

        self.setFixedHeight(36)
        self.setStyleSheet("""
            QFrame {
                background-color: #232328;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(4)

        for key, label in self._options:
            btn = QPushButton(label, self)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda _, k=key: self.set_selected(k))
            self._buttons[key] = btn
            layout.addWidget(btn)

        self._update_styles()

    def set_selected(self, key: str):
        if key in self._buttons:
            self._current_key = key
            self._update_styles()
            self.selection_changed.emit(key)

    def get_selected(self) -> str:
        return self._current_key

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self._update_styles()

    def set_theme_mode(self, theme: str):
        is_light = (theme == "light")
        self._is_light = is_light
        bg = "#E5E5EA" if is_light else "#232328"
        bd = "rgba(0, 0, 0, 0.08)" if is_light else "rgba(255, 255, 255, 0.08)"
        self.setStyleSheet(f"""
            QFrame {{
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 8px;
            }}
        """)
        self._update_styles()

    def _update_styles(self):
        is_light = getattr(self, "_is_light", False)
        sel_bg = "#FFFFFF" if is_light else "#323238"
        sel_bd = "rgba(0, 0, 0, 0.12)" if is_light else "rgba(255, 255, 255, 0.16)"
        sel_fg = "#1C1C1E" if is_light else "#FFFFFF"
        unsel_fg = "#636366" if is_light else "#A1A1AA"
        for key, btn in self._buttons.items():
            if key == self._current_key:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {sel_bg};
                        border: 1px solid {sel_bd};
                        border-radius: 6px;
                        color: {sel_fg};
                        font-size: 12.5px;
                        font-weight: 700;
                        padding: 0 16px;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: transparent;
                        border: none;
                        border-radius: 6px;
                        color: {unsel_fg};
                        font-size: 12.5px;
                        font-weight: 500;
                        padding: 0 16px;
                    }}
                    QPushButton:hover {{
                        color: {sel_fg};
                        background-color: {"rgba(0, 0, 0, 0.05)" if is_light else "rgba(255, 255, 255, 0.05)"};
                    }}
                """)


class ThemeCard(QFrame):
    """Tema seçim kartı (Koyu, Açık, Sistem)."""

    clicked = Signal(str)

    def __init__(self, key: str, label: str, mode: str, accent_color: str = "#FF4D5E", parent=None):
        super().__init__(parent)
        self.key = key
        self.label = label
        self.mode = mode  # "dark", "light", "system"
        self._is_selected = False
        self._accent_color = QColor(accent_color)

        self.setFixedSize(140, 95)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_selected(self, selected: bool):
        self._is_selected = selected
        self.update()

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()

        # Kart zemini ve seçili çerçeve
        if self._is_selected:
            p.setPen(QPen(self._accent_color, 2.0))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))

        card_bg = QColor("#1B1B1F") if self.mode != "light" else QColor("#2A2A30")
        p.setBrush(QBrush(card_bg))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)

        # Mini Arayüz İllüstrasyonu (55 px yükseklik)
        mini_rect = QRectF(10, 10, w - 20, 52)
        p.setPen(Qt.PenStyle.NoPen)
        if self.mode == "light":
            p.setBrush(QBrush(QColor("#F5F5F7")))
            p.drawRoundedRect(mini_rect, 6, 6)
            # Sol sidebar çizgisi
            p.setBrush(QBrush(QColor("#E5E5EA")))
            p.drawRoundedRect(QRectF(10, 10, 24, 52), 6, 6)
            # İçerik çubukları
            p.setBrush(QBrush(QColor("#D1D1D6")))
            p.drawRoundedRect(QRectF(40, 18, 48, 5), 2.5, 2.5)
            p.drawRoundedRect(QRectF(40, 28, 64, 4), 2, 2)
            p.drawRoundedRect(QRectF(40, 36, 52, 4), 2, 2)
        elif self.mode == "dark":
            p.setBrush(QBrush(QColor("#0E0E10")))
            p.drawRoundedRect(mini_rect, 6, 6)
            # Sol sidebar çizgisi
            p.setBrush(QBrush(QColor("#18181C")))
            p.drawRoundedRect(QRectF(10, 10, 24, 52), 6, 6)
            # İçerik çubukları
            p.setBrush(QBrush(QColor("#383842")))
            p.drawRoundedRect(QRectF(40, 18, 48, 5), 2.5, 2.5)
            p.drawRoundedRect(QRectF(40, 28, 64, 4), 2, 2)
            p.drawRoundedRect(QRectF(40, 36, 52, 4), 2, 2)
        else:  # system (yarı koyu yarı açık)
            p.setBrush(QBrush(QColor("#0E0E10")))
            p.drawRoundedRect(mini_rect, 6, 6)
            p.setBrush(QBrush(QColor("#F5F5F7")))
            p.drawRoundedRect(QRectF(w / 2, 10, (w - 20) / 2, 52), 0, 0)

        # Onay İmi (Sağ üst)
        if self._is_selected:
            p.setBrush(QBrush(self._accent_color))
            p.drawEllipse(QPointF(w - 18, 18), 7, 7)
            p.setPen(QPen(QColor("#FFFFFF"), 1.8))
            p.drawLine(QPointF(w - 21, 18), QPointF(w - 19, 20))
            p.drawLine(QPointF(w - 19, 20), QPointF(w - 15, 16))

        # Alt Etiket
        p.setPen(QColor("#FFFFFF" if self._is_selected else "#A1A1AA"))
        font = p.font()
        font.setPointSize(9)
        font.setBold(self._is_selected)
        p.setFont(font)
        p.drawText(QRectF(0, h - 25, w, 20), Qt.AlignmentFlag.AlignCenter, self.label)


class ThemeSelectorWidget(QWidget):
    """Üçlü tema kartı seçici."""

    theme_selected = Signal(str)

    def __init__(self, current_theme: str = "dark", accent_color: str = "#FF4D5E", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        from i18n import get_language
        is_en = (get_language() == "en")
        self._cards = {}
        themes = [
            ("dark", "Dark" if is_en else "Koyu (Dark)", "dark"),
            ("light", "Light" if is_en else "Açık (Light)", "light"),
            ("system", "System (Auto)" if is_en else "Sistem (Auto)", "system"),
        ]

        for key, label, mode in themes:
            card = ThemeCard(key, label, mode, accent_color, self)
            card.clicked.connect(self._on_card_clicked)
            self._cards[key] = card
            layout.addWidget(card)

        self.set_current_theme(current_theme)

    def set_current_theme(self, key: str):
        for k, card in self._cards.items():
            card.set_selected(k == key)

    def set_accent_color(self, color: QColor):
        for card in self._cards.values():
            card.set_accent_color(color)

    def _on_card_clicked(self, key: str):
        self.set_current_theme(key)
        self.theme_selected.emit(key)


class AccentColorPickerWidget(QWidget):
    """Vurgu rengi: 'Kapaktan otomatik' kartı + 8 renk halkası + '+' özel renk."""

    color_changed = Signal(str)

    PRESET_COLORS = [
        ("#FF4D5E", "Kırmızı"),
        ("#FF6A00", "Turuncu"),
        ("#F59E0B", "Sarı"),
        ("#10B981", "Yeşil"),
        ("#06B6D4", "Turkuaz"),
        ("#0071E3", "Mavi"),
        ("#8B5CF6", "Mor"),
        ("#EC4899", "Pembe"),
    ]

    def __init__(self, current_accent: str = "auto", parent=None):
        super().__init__(parent)
        self._current_mode = current_accent

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        from i18n import get_language
        is_en = (get_language() == "en")
        # "Kapaktan otomatik" butonu
        self.btn_auto = QPushButton("Auto" if is_en else "Otomatik", self)
        self.btn_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto.setFixedHeight(30)
        self.btn_auto.clicked.connect(lambda: self._select("auto"))
        layout.addWidget(self.btn_auto)

        # 8 adet yuvarlak renk
        en_names = {
            "#FF4D5E": "Red", "#FF6A00": "Orange", "#F59E0B": "Yellow", "#10B981": "Green",
            "#06B6D4": "Cyan", "#0071E3": "Blue", "#8B5CF6": "Purple", "#EC4899": "Pink",
        }
        self._color_buttons = {}
        for hex_code, name in self.PRESET_COLORS:
            btn = QPushButton(self)
            btn.setFixedSize(26, 26)
            btn.setToolTip(en_names.get(hex_code, name) if is_en else name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, c=hex_code: self._select(c))
            self._color_buttons[hex_code] = btn
            layout.addWidget(btn)

        # "+" Özel Renk Butonu
        self.btn_custom = QPushButton("+", self)
        self.btn_custom.setFixedSize(26, 26)
        self.btn_custom.setToolTip("Choose Custom Color…" if is_en else "Özel Renk Seç…")
        self.btn_custom.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_custom.clicked.connect(self._open_custom_picker)
        layout.addWidget(self.btn_custom)

        self._update_appearance()

    def set_current(self, val: str):
        self._current_mode = val
        self._update_appearance()

    def _select(self, val: str):
        self._current_mode = val
        self._update_appearance()
        self.color_changed.emit(val)

    def _open_custom_picker(self):
        c = QColorDialog.getColor(QColor("#FF4D5E"), self, "Vurgu Rengi Seçin")
        if c.isValid():
            self._select(c.name())

    def set_theme_mode(self, theme: str):
        self._is_light = (theme == "light")
        self._update_appearance()

    def _update_appearance(self):
        is_auto = (self._current_mode == "auto")
        is_light = getattr(self, "_is_light", False)
        auto_bg = ("#FFFFFF" if is_auto else "#EFEFF4") if is_light else ("#323238" if is_auto else "#1B1B1F")
        auto_bd = ("#1C1C1E" if is_auto else "rgba(0,0,0,0.12)") if is_light else ("#FFFFFF" if is_auto else "rgba(255,255,255,0.12)")
        auto_fg = "#1C1C1E" if is_light else "#FFFFFF"
        self.btn_auto.setStyleSheet(f"""
            QPushButton {{
                background-color: {auto_bg};
                border: 1.5px solid {auto_bd};
                border-radius: 6px;
                color: {auto_fg};
                font-size: 11.5px;
                font-weight: 600;
                padding: 0 10px;
            }}
        """)

        for hex_c, btn in self._color_buttons.items():
            is_sel = (self._current_mode.lower() == hex_c.lower())
            sel_ring = "#1C1C1E" if is_light else "#FFFFFF"
            unsel_ring = "rgba(0,0,0,0.15)" if is_light else "rgba(255,255,255,0.15)"
            border_style = f"2px solid {sel_ring}" if is_sel else f"1px solid {unsel_ring}"
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {hex_c};
                    border: {border_style};
                    border-radius: 13px;
                }}
            """)

        is_custom_hex = (not is_auto and self._current_mode not in [c[0] for c in self.PRESET_COLORS])
        self.btn_custom.setStyleSheet(f"""
            QPushButton {{
                background-color: {self._current_mode if is_custom_hex else "#232328"};
                border: {"2px solid #FFFFFF" if is_custom_hex else "1px solid rgba(255,255,255,0.18)"};
                border-radius: 13px;
                color: #FFFFFF;
                font-size: 14px;
                font-weight: 700;
            }}
        """)
