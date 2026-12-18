"""
Pikap - Şarkı Bilgileri ve Kapak Resmi Düzenleyici (Tag Editor)
Başlık, sanatçı, albüm ve kapak resmi değiştirme penceresi.
"""

from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QFileDialog, QFrame
)
from PySide6.QtGui import QPixmap, QColor
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer


class TagEditorDialog(QDialog):
    """Modern ID3 / Meta Veri Düzenleme Penceresi."""

    tags_updated = Signal(dict)

    def __init__(self, song: dict, covers_dir: Path, parent=None):
        super().__init__(parent)
        self.song = dict(song)
        self.covers_dir = covers_dir
        self.new_cover_path = self.song.get("cover_path")

        self.setWindowTitle("Şarkı Bilgilerini Düzenle")
        self.setFixedSize(480, 420)
        self.setStyleSheet("""
            QDialog {
                background-color: #141416;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }
            QLabel {
                color: #A1A1AA;
                font-size: 12px;
                font-weight: 500;
            }
            QLineEdit {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 6px;
                padding: 8px 12px;
                color: #FFFFFF;
                font-size: 13px;
            }
            QLineEdit:focus {
                border-color: rgba(255, 255, 255, 0.25);
                background-color: #232328;
            }
        """)

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title_lbl = QLabel("Şarkı Bilgilerini Düzenle", self)
        title_lbl.setStyleSheet("font-size: 18px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(title_lbl)

        # Kapak Seçimi ve Form Satırı
        top_row = QHBoxLayout()
        top_row.setSpacing(18)

        # Kapak Önizleme & Değiştir Butonu
        cover_col = QVBoxLayout()
        cover_col.setSpacing(8)

        self.lbl_cover = QLabel(self)
        self.lbl_cover.setFixedSize(110, 110)
        self.lbl_cover.setStyleSheet("border-radius: 8px; background-color: #1B1B1F;")
        self._load_cover_pixmap(self.new_cover_path)
        cover_col.addWidget(self.lbl_cover)

        btn_change_cover = QPushButton("Kapak Değiştir", self)
        btn_change_cover.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_change_cover.setStyleSheet("""
            QPushButton {
                background: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                color: #A1A1AA;
                font-size: 11.5px;
                padding: 6px;
            }
            QPushButton:hover {
                background: #232328;
                color: #FFFFFF;
            }
        """)
        btn_change_cover.clicked.connect(self._choose_cover)
        cover_col.addWidget(btn_change_cover)
        top_row.addLayout(cover_col)

        # Form Alanları
        form_col = QVBoxLayout()
        form_col.setSpacing(8)

        form_col.addWidget(QLabel("Başlık:"))
        self.txt_title = QLineEdit(self)
        self.txt_title.setText(self.song.get("title", ""))
        form_col.addWidget(self.txt_title)

        form_col.addWidget(QLabel("Sanatçı:"))
        self.txt_artist = QLineEdit(self)
        self.txt_artist.setText(self.song.get("artist", ""))
        form_col.addWidget(self.txt_artist)

        top_row.addLayout(form_col)
        layout.addLayout(top_row)

        layout.addWidget(QLabel("Albüm:"))
        self.txt_album = QLineEdit(self)
        self.txt_album.setText(self.song.get("album", ""))
        layout.addWidget(self.txt_album)

        layout.addStretch()

        # Alt Butonlar
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("İptal", self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                color: #A1A1AA;
                padding: 7px 16px;
            }
            QPushButton:hover {
                color: #FFFFFF;
            }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_save = QPushButton("Kaydet", self)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #0E0E10;
                border: none;
                border-radius: 6px;
                font-weight: 700;
                padding: 7px 22px;
            }
            QPushButton:hover {
                background-color: #F5F5F7;
            }
        """)
        btn_save.clicked.connect(self._save_changes)
        btn_row.addWidget(btn_save)

        layout.addLayout(btn_row)

    def _load_cover_pixmap(self, path):
        if path:
            p = QPixmap(path)
            if not p.isNull():
                self.lbl_cover.setPixmap(p.scaled(110, 110, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
                return
        self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 44, "#232328"))

    def _choose_cover(self):
        f, _ = QFileDialog.getOpenFileName(self, "Kapak Resmi Seç", "", "Resim Dosyaları (*.jpg *.jpeg *.png *.webp)")
        if f:
            self.new_cover_path = f
            self._load_cover_pixmap(f)

    def _save_changes(self):
        self.song["title"] = self.txt_title.text().strip() or "Bilinmeyen Başlık"
        self.song["artist"] = self.txt_artist.text().strip()
        self.song["album"] = self.txt_album.text().strip()
        self.song["cover_path"] = self.new_cover_path
        self.tags_updated.emit(self.song)
        self.accept()
