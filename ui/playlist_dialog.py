"""
Pikap - Çalma Listesi (Playlist) Oluşturma ve Şarkı Ekleme İletişim Kutuları
"""

from typing import List, Dict, Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QListWidget, QListWidgetItem
)
from PySide6.QtCore import Qt

from db import Database


class NewPlaylistDialog(QDialog):
    """Yeni bir çalma listesi adı soran diyalog."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Yeni Çalma Listesi")
        self.setFixedSize(340, 150)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        lbl = QLabel("Çalma Listesi Adı:", self)
        layout.addWidget(lbl)

        self.txt_name = QLineEdit(self)
        self.txt_name.setObjectName("searchBox")
        self.txt_name.setPlaceholderText("Örn: Gece Dinletisi, Akustik…")
        layout.addWidget(self.txt_name)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("Vazgeç", self)
        btn_cancel.setObjectName("secondaryButtonSmall")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_ok = QPushButton("Oluştur", self)
        btn_ok.setObjectName("primaryButtonSmall")
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)

        layout.addLayout(btn_row)

    def get_playlist_name(self) -> str:
        return self.txt_name.text().strip()


class AddToPlaylistDialog(QDialog):
    """Mevcut çalma listelerinden birini seçtirip şarkıyı ekleyen diyalog."""
    def __init__(self, db: Database, song_id: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Çalma Listesine Ekle")
        self.setFixedSize(340, 280)
        self.db = db
        self.song_id = song_id
        self.selected_playlist_id: Optional[int] = None

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        lbl = QLabel("Bir çalma listesi seçin:", self)
        layout.addWidget(lbl)

        self.list_widget = QListWidget(self)
        self.list_widget.setObjectName("trackList")
        playlists = self.db.get_playlists()

        for pl in playlists:
            item = QListWidgetItem(f"{pl['name']}  ({pl['song_count']} şarkı)")
            item.setData(Qt.ItemDataRole.UserRole, pl["id"])
            self.list_widget.addItem(item)

        layout.addWidget(self.list_widget, stretch=1)

        btn_row = QHBoxLayout()
        btn_new = QPushButton("+ Yeni Liste", self)
        btn_new.setObjectName("secondaryButtonSmall")
        btn_new.clicked.connect(self._create_new_and_refresh)
        btn_row.addWidget(btn_new)

        btn_row.addStretch()

        btn_cancel = QPushButton("Vazgeç", self)
        btn_cancel.setObjectName("secondaryButtonSmall")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_add = QPushButton("Ekle", self)
        btn_add.setObjectName("primaryButtonSmall")
        btn_add.clicked.connect(self._on_confirm)
        btn_row.addWidget(btn_add)

        layout.addLayout(btn_row)

    def _create_new_and_refresh(self):
        dlg = NewPlaylistDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = dlg.get_playlist_name()
            if name:
                new_id = self.db.create_playlist(name)
                if new_id:
                    self.list_widget.clear()
                    for pl in self.db.get_playlists():
                        item = QListWidgetItem(f"{pl['name']}  ({pl['song_count']} şarkı)")
                        item.setData(Qt.ItemDataRole.UserRole, pl["id"])
                        self.list_widget.addItem(item)

    def _on_confirm(self):
        curr = self.list_widget.currentItem()
        if curr:
            pl_id = curr.data(Qt.ItemDataRole.UserRole)
            self.db.add_to_playlist(pl_id, self.song_id)
            self.accept()
