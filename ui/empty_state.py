"""
Pikap - Sade Karşılama Ekranı (Empty State)
İllüstrasyonsuz, Apple/Spotify tarzı minimalist büyük başlık, açıklama ve şarkı ekleme butonu.
"""

from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer


class EmptyStateWidget(QWidget):
    """Kitaplık boşken gösterilen temiz karşılama ekranı."""

    add_files_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 60, 40, 60)
        layout.setSpacing(14)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_lbl = QLabel("Müziğinizi Ekleyin", self)
        self.title_lbl.setStyleSheet("font-size: 26px; font-weight: 700; color: #FFFFFF;")
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_lbl)

        self.desc_lbl = QLabel(
            "Pikap bilgisayarınızdaki şarkıları çevrim dışı ve en yüksek kalitede çalar.\n"
            "Başlamak için birkaç ses dosyası seçin veya sürükleyip bırakın.",
            self
        )
        self.desc_lbl.setStyleSheet("font-size: 13.5px; color: #A1A1AA; line-height: 1.5;")
        self.desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.desc_lbl)

        layout.addSpacing(10)

        self.btn_add = QPushButton("  Şarkı Ekle", self)
        self.btn_add.setIcon(IconRenderer.get_icon("plus", 16, "#0E0E10"))
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #0E0E10;
                border: none;
                border-radius: 20px;
                font-size: 13.5px;
                font-weight: 700;
                padding: 10px 24px;
            }
            QPushButton:hover {
                background-color: #F5F5F7;
            }
            QPushButton:pressed {
                background-color: #E5E5E7;
            }
        """)
        self.btn_add.clicked.connect(self.add_files_clicked.emit)
        layout.addWidget(self.btn_add, alignment=Qt.AlignmentFlag.AlignCenter)

    def retranslate_ui(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.title_lbl.setText("Add Your Music" if is_en else "Müziğinizi Ekleyin")
        self.desc_lbl.setText(
            "Pikap plays the songs on your computer offline in the highest quality.\n"
            "Select a few audio files or drag and drop them to get started."
            if is_en else
            "Pikap bilgisayarınızdaki şarkıları çevrim dışı ve en yüksek kalitede çalar.\n"
            "Başlamak için birkaç ses dosyası seçin veya sürükleyip bırakın."
        )
        self.btn_add.setText("  Add Song" if is_en else "  Şarkı Ekle")
