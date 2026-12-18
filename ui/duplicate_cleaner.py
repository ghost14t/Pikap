"""
Pikap - Kopya Şarkı Temizleyici Diyaloğu
Kitaplıktaki kopya şarkıları tespit eder ve kullanıcının seçimiyle siler.
"""

from typing import List, Dict, Any
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QCheckBox, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer


class DuplicateGroup(QWidget):
    """Bir kopya grubu widget'ı."""

    def __init__(self, songs: List[Dict[str, Any]], parent=None):
        super().__init__(parent)
        self.songs = songs
        self.checkboxes: List[QCheckBox] = []
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(4)

        title_lbl = QLabel(f"Kopya Grup: {self.songs[0].get('title', '?')}")
        title_lbl.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 600;")
        layout.addWidget(title_lbl)

        for i, song in enumerate(self.songs):
            row = QHBoxLayout()
            row.setContentsMargins(8, 0, 0, 0)

            cb = QCheckBox()
            cb.setChecked(i > 0)
            self.checkboxes.append(cb)
            row.addWidget(cb)

            info = QLabel(f"{song.get('title', '?')} — {song.get('artist', '')}  |  {song.get('file_path', '')}")
            info.setStyleSheet("color: #F5F5F7; font-size: 12px;")
            info.setWordWrap(True)
            row.addWidget(info, stretch=1)

            layout.addLayout(row)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("background: #FFFFFF14; max-height: 1px; margin: 4px 0;")
        layout.addWidget(line)

    def get_songs_to_delete(self) -> List[int]:
        return [
            song["id"]
            for song, cb in zip(self.songs, self.checkboxes)
            if cb.isChecked()
        ]


class DuplicateCleanerDialog(QDialog):
    """Kopya şarkı temizleyici ana diyaloğu."""

    songs_deleted = Signal(int)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Kopya Şarkı Temizleyici")
        self.setMinimumSize(700, 500)
        self.setModal(True)
        self._groups: List[DuplicateGroup] = []
        self._build_ui()
        self._find_duplicates()

    def _build_ui(self):
        self.setStyleSheet("""
            QDialog { background: #141416; }
            QLabel { color: #F5F5F7; }
            QScrollArea { background: transparent; border: none; }
            QPushButton { 
                background: #232328; border: none; border-radius: 8px;
                color: #F5F5F7; padding: 8px 16px; font-size: 13px;
            }
            QPushButton:hover { background: #2E2E34; }
            QPushButton#deleteBtn { background: #FF4D5E; }
            QPushButton#deleteBtn:hover { background: #FF6670; }
            QCheckBox { color: #F5F5F7; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        hdr = QHBoxLayout()
        ico = QLabel()
        ico.setPixmap(IconRenderer.get_pixmap("library", 24, "#FF4D5E"))
        hdr.addWidget(ico)

        title = QLabel("Kopya Şarkı Temizleyici")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #F5F5F7;")
        hdr.addWidget(title)
        hdr.addStretch()
        layout.addLayout(hdr)

        self.info_lbl = QLabel("Kopya şarkılar aranıyor…")
        self.info_lbl.setStyleSheet("color: #A1A1AA; font-size: 13px;")
        layout.addWidget(self.info_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.scroll_content.setStyleSheet("background: transparent;")
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll_layout.setSpacing(8)
        self.scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll.setWidget(self.scroll_content)
        layout.addWidget(scroll, stretch=1)

        btn_row = QHBoxLayout()

        self.btn_select_all = QPushButton("Tümünü Seç")
        self.btn_select_all.clicked.connect(self._select_all)
        btn_row.addWidget(self.btn_select_all)

        self.btn_select_none = QPushButton("Seçimi Kaldır")
        self.btn_select_none.clicked.connect(self._select_none)
        btn_row.addWidget(self.btn_select_none)

        btn_row.addStretch()

        self.btn_delete = QPushButton("Seçilenleri Sil")
        self.btn_delete.setObjectName("deleteBtn")
        self.btn_delete.clicked.connect(self._delete_selected)
        btn_row.addWidget(self.btn_delete)

        btn_close = QPushButton("Kapat")
        btn_close.clicked.connect(self.reject)
        btn_row.addWidget(btn_close)

        layout.addLayout(btn_row)

    def _find_duplicates(self):
        all_songs = self.db.get_songs()
        seen: Dict[str, List] = {}

        for song in all_songs:
            key = f"{song.get('title', '').lower().strip()}|{song.get('artist', '').lower().strip()}"
            if key not in seen:
                seen[key] = []
            seen[key].append(song)

        duplicates = {k: v for k, v in seen.items() if len(v) > 1}

        if not duplicates:
            self.info_lbl.setText("Harika! Kitaplığınızda kopya şarkı bulunamadı.")
            self.btn_delete.setEnabled(False)
            return

        total = sum(len(v) - 1 for v in duplicates.values())
        self.info_lbl.setText(
            f"{len(duplicates)} kopya grup bulundu — {total} şarkı silinebilir. "
            "Silmek istediklerinizi işaretleyin:"
        )

        for songs in duplicates.values():
            group = DuplicateGroup(songs, self.scroll_content)
            self._groups.append(group)
            self.scroll_layout.addWidget(group)

    def _select_all(self):
        for group in self._groups:
            for cb in group.checkboxes:
                cb.setChecked(True)

    def _select_none(self):
        for group in self._groups:
            for cb in group.checkboxes:
                cb.setChecked(False)

    def _delete_selected(self):
        ids_to_delete = []
        for group in self._groups:
            ids_to_delete.extend(group.get_songs_to_delete())

        if not ids_to_delete:
            return

        reply = QMessageBox.question(
            self,
            "Şarkıları Sil",
            f"{len(ids_to_delete)} şarkıyı kalıcı olarak silmek istiyor musunuz?"
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.db.delete_songs(ids_to_delete, remove_file=True)
            self.songs_deleted.emit(len(ids_to_delete))
            self.accept()
