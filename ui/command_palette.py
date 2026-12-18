"""
Pikap - Hızlı Arama Paleti (Command Palette / Spotlight)
Ctrl+K ile açılan, tüm şarkı, sanatçı, albüm ve listelerde anında arama yapan palet.
"""

from typing import List, Dict, Any, Callable
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QLabel, QFrame
)
from PySide6.QtGui import QColor, QFont
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer


class CommandPaletteDialog(QDialog):
    """Modern Ctrl+K Hızlı Komut & Arama Penceresi."""

    item_selected = Signal(str, object)  # (action_type, data)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(540, 380)

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)

        card = QFrame(self)
        card.setStyleSheet("""
            QFrame {
                background-color: #141416;
                border: 1px solid rgba(255, 255, 255, 0.16);
                border-radius: 12px;
            }
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 1. Arama Kutusu
        search_box = QHBoxLayout()
        icon_lbl = QLabel(card)
        icon_lbl.setPixmap(IconRenderer.get_pixmap("search", 18, "#A1A1AA"))
        search_box.addWidget(icon_lbl)

        self.input = QLineEdit(card)
        self.input.setPlaceholderText("Şarkı, sanatçı, albüm veya liste ara… (Esc ile kapat)")
        self.input.setStyleSheet("""
            QLineEdit {
                background: transparent;
                border: none;
                color: #FFFFFF;
                font-size: 15px;
                padding: 4px;
            }
        """)
        self.input.textChanged.connect(self._on_search)
        search_box.addWidget(self.input, stretch=1)
        layout.addLayout(search_box)

        sep = QFrame(card)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("background-color: rgba(255, 255, 255, 0.08);")
        layout.addWidget(sep)

        # 2. Sonuç Listesi
        self.result_list = QListWidget(card)
        self.result_list.setStyleSheet("""
            QListWidget {
                background: transparent;
                border: none;
                outline: none;
            }
            QListWidget::item {
                background-color: transparent;
                border-radius: 6px;
                padding: 8px 10px;
                color: #FFFFFF;
                font-size: 13px;
            }
            QListWidget::item:hover {
                background-color: #1B1B1F;
            }
            QListWidget::item:selected {
                background-color: #232328;
            }
        """)
        self.result_list.itemActivated.connect(self._on_item_activated)
        layout.addWidget(self.result_list, stretch=1)

        root.addWidget(card)

    def showEvent(self, event):
        super().showEvent(event)
        self.input.setFocus()
        self.input.clear()
        self._on_search("")

    def _on_search(self, text: str):
        self.result_list.clear()
        query = text.strip()

        # Şarkılar
        songs = self.db.get_songs(query=query)
        for s in songs[:15]:
            title = s.get("title") or "Bilinmeyen Başlık"
            artist = s.get("artist") or "Bilinmeyen sanatçı"
            item = QListWidgetItem(f"🎵  {title} — {artist}")
            item.setData(Qt.ItemDataRole.UserRole, ("song", s))
            self.result_list.addItem(item)

        # Sanatçılar
        if query:
            all_artists = self.db.get_artists()
            matching_artists = [a for a in all_artists if query.lower() in a["artist_name"].lower()]
            for a in matching_artists[:5]:
                item = QListWidgetItem(f"🎤  Sanatçı: {a['artist_name']}")
                item.setData(Qt.ItemDataRole.UserRole, ("artist", a["artist_name"]))
                self.result_list.addItem(item)

        # Albümler
        if query:
            all_albums = self.db.get_albums()
            matching_albums = [al for al in all_albums if query.lower() in al["album_name"].lower()]
            for al in matching_albums[:5]:
                item = QListWidgetItem(f"💿  Albüm: {al['album_name']}")
                item.setData(Qt.ItemDataRole.UserRole, ("album", al["album_name"]))
                self.result_list.addItem(item)

        if self.result_list.count() > 0:
            self.result_list.setCurrentRow(0)

    def _on_item_activated(self, item: QListWidgetItem):
        data = item.data(Qt.ItemDataRole.UserRole)
        if data:
            action_type, payload = data
            self.item_selected.emit(action_type, payload)
            self.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)
