"""
Pikap - Albüm Düzenleme ve Şarkıyı Başka Albüme Aktarma Diyalogları
"""

from pathlib import Path
from typing import Dict, Any, Optional, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QComboBox, QPushButton, QFileDialog, QFrame, QMessageBox,
    QListWidget, QListWidgetItem
)
from PySide6.QtGui import QPixmap, QColor
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer
from tagger import write_metadata_to_file


class MoveToAlbumDialog(QDialog):
    """Bir veya birden fazla şarkıyı başka bir albüme aktarma penceresi."""

    moved = Signal(str)  # Yeni albüm adı

    def __init__(self, song: Dict[str, Any], db, parent=None):
        super().__init__(parent)
        self.song = song
        self.db = db
        self.setWindowTitle("Şarkıyı Başka Albüme Aktar")
        self.setFixedSize(460, 310)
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
            QLineEdit, QComboBox {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 6px;
                padding: 8px 12px;
                color: #FFFFFF;
                font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus {
                border-color: rgba(255, 255, 255, 0.28);
                background-color: #232328;
            }
        """)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title_lbl = QLabel("Şarkıyı Başka Albüme Aktar", self)
        title_lbl.setStyleSheet("font-size: 17px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(title_lbl)

        song_info = QLabel(f"Şarkı: <b style='color:#FFFFFF;'>{self.song.get('title')}</b><br>"
                           f"Mevcut Albüm: <b style='color:#FF4D5E;'>{self.song.get('album') or 'Bilinmeyen Albüm'}</b>", self)
        song_info.setStyleSheet("color: #A1A1AA; font-size: 12.5px;")
        layout.addWidget(song_info)

        # Mevcut Albümlerden Seç
        layout.addWidget(QLabel("Mevcut Bir Albüm Seçin:", self))
        self.combo_albums = QComboBox(self)
        self.combo_albums.addItem("-- Yeni Bir Albüm Yazın --", "")

        albums = self.db.get_albums()
        for alb in albums:
            name = alb.get("album_name", "")
            if name and name != "Bilinmeyen Albüm" and name != self.song.get("album"):
                self.combo_albums.addItem(f"{name} ({alb.get('artist_name', '')})", name)

        self.combo_albums.currentIndexChanged.connect(self._on_combo_changed)
        layout.addWidget(self.combo_albums)

        # Veya Yeni Albüm Adı Gir
        layout.addWidget(QLabel("Veya Yeni Albüm Adı:", self))
        self.input_new_album = QLineEdit(self)
        self.input_new_album.setPlaceholderText("Yeni albüm adı yazın…")
        layout.addWidget(self.input_new_album)

        layout.addStretch()

        # Butonlar
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("İptal", self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background: transparent; color: #A1A1AA;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px; padding: 7px 16px; font-size: 12px;
            }
            QPushButton:hover { background: #1B1B1F; color: #FFFFFF; }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_save = QPushButton("Albüme Aktar", self)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #0E0E10;
                border: none; border-radius: 6px; padding: 7px 20px;
                font-weight: 700; font-size: 12px;
            }
            QPushButton:hover { background-color: #F5F5F7; }
        """)
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_save)

        layout.addLayout(btn_row)

    def _on_combo_changed(self, idx: int):
        val = self.combo_albums.currentData()
        if val:
            self.input_new_album.setText(val)

    def _save(self):
        new_album = self.input_new_album.text().strip()
        if not new_album:
            QMessageBox.warning(self, "Hata", "Lütfen bir albüm adı seçin veya yazın.")
            return

        song_id = self.song.get("id")
        file_path = self.song.get("file_path", "")

        # Veritabanında güncelle
        self.db.update_song_metadata(
            song_id,
            self.song.get("title", ""),
            self.song.get("artist", ""),
            new_album,
            self.song.get("cover_path")
        )

        # Fiziksel dosyaya da ID3/M4A etiketi yaz
        if file_path and Path(file_path).exists():
            write_metadata_to_file(
                file_path,
                self.song.get("title", ""),
                self.song.get("artist", ""),
                new_album
            )

        self.moved.emit(new_album)
        self.accept()


class _ClickableCoverBox(QLabel):
    """Spotify tarzı üzerine gelince 'Fotoğraf seç' çıkan kare kapak alanı."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(170, 170)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("border-radius: 8px; background-color: #28282D;")

        self._overlay = QWidget(self)
        self._overlay.setGeometry(0, 0, 170, 170)
        self._overlay.setStyleSheet("background-color: rgba(0, 0, 0, 0.65); border-radius: 8px;")
        ov_layout = QVBoxLayout(self._overlay)
        ov_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_layout.setSpacing(6)

        ico = QLabel(self._overlay)
        ico.setPixmap(IconRenderer.get_pixmap("edit", 28, "#FFFFFF"))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setStyleSheet("background: transparent;")
        ov_layout.addWidget(ico)

        txt = QLabel("Fotoğraf seç", self._overlay)
        txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        txt.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 600; background: transparent;")
        ov_layout.addWidget(txt)

        self._overlay.hide()

    def enterEvent(self, event):
        self._overlay.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._overlay.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class AlbumEditorDialog(QDialog):
    """Spotify 'Ayrıntıları Düzenle' tarzı albüm düzenleme penceresi."""

    album_updated = Signal(str, str)  # (eski_ad, yeni_ad)

    def __init__(self, album_name: str, artist_name: str, songs: List[Dict[str, Any]], db, parent=None):
        super().__init__(parent)
        self.old_album_name = album_name
        self.artist_name = artist_name
        self.songs = songs
        self.db = db
        self.new_cover_path: Optional[str] = None

        self.setWindowTitle("Ayrıntıları düzenle")
        self.setFixedSize(524, 340)
        self.setStyleSheet("""
            QDialog {
                background-color: #202024;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }
            QLabel {
                color: #B3B3B8;
                font-size: 12px;
                font-weight: 600;
            }
            QLineEdit {
                background-color: #2E2E34;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 10px 12px;
                color: #FFFFFF;
                font-size: 14px;
                font-weight: 500;
            }
            QLineEdit:focus {
                border: 1px solid rgba(255, 255, 255, 0.35);
                background-color: #36363D;
            }
        """)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        # Üst Başlık Satırı
        header = QHBoxLayout()
        title_lbl = QLabel("Ayrıntıları düzenle", self)
        title_lbl.setStyleSheet("font-size: 20px; font-weight: 800; color: #FFFFFF; background: transparent;")
        header.addWidget(title_lbl)
        header.addStretch()

        btn_close = QPushButton(self)
        btn_close.setFixedSize(30, 30)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setIcon(IconRenderer.get_icon("close", 15, "#A1A1AA"))
        btn_close.setStyleSheet("""
            QPushButton { background: transparent; border: none; border-radius: 15px; }
            QPushButton:hover { background: rgba(255, 255, 255, 0.10); }
        """)
        btn_close.clicked.connect(self.reject)
        header.addWidget(btn_close)
        layout.addLayout(header)

        # Orta Alan: Sol 170x170 Kapak + Sağ Form
        mid_row = QHBoxLayout()
        mid_row.setSpacing(18)

        self.lbl_cover = _ClickableCoverBox(self)
        current_cover = next((s.get("cover_path") for s in self.songs if s.get("cover_path")), None)
        if current_cover and Path(current_cover).exists():
            p = QPixmap(current_cover)
            if not p.isNull():
                self.lbl_cover.setPixmap(p.scaled(170, 170, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            else:
                self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 56, "#555562"))
        else:
            self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 56, "#555562"))
        self.lbl_cover.clicked.connect(self._choose_cover)
        mid_row.addWidget(self.lbl_cover)

        fields_col = QVBoxLayout()
        fields_col.setSpacing(10)
        fields_col.setAlignment(Qt.AlignmentFlag.AlignTop)

        lbl_alb = QLabel("Albüm adı", self)
        fields_col.addWidget(lbl_alb)
        self.input_album = QLineEdit(self)
        self.input_album.setPlaceholderText("Albüm adı ekle")
        self.input_album.setText(self.old_album_name)
        fields_col.addWidget(self.input_album)

        lbl_art = QLabel("Sanatçı", self)
        fields_col.addWidget(lbl_art)
        self.input_artist = QLineEdit(self)
        self.input_artist.setPlaceholderText("Sanatçı adı ekle")
        self.input_artist.setText(self.artist_name)
        fields_col.addWidget(self.input_artist)

        info_lbl = QLabel(f"{len(self.songs)} şarkı güncellenecek", self)
        info_lbl.setStyleSheet("color: #7E7E87; font-size: 11.5px; font-weight: 500; margin-top: 4px;")
        fields_col.addWidget(info_lbl)

        mid_row.addLayout(fields_col, stretch=1)
        layout.addLayout(mid_row)

        # Alt Satır: Açıklama + Beyaz Pill Kaydet Butonu
        bottom_row = QHBoxLayout()
        desc = QLabel("Kaydederek albümdeki tüm şarkı etiketlerini güncellersiniz.", self)
        desc.setStyleSheet("color: #7E7E87; font-size: 11px; font-weight: 400;")
        bottom_row.addWidget(desc)
        bottom_row.addStretch()

        btn_save = QPushButton("Kaydet", self)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #0E0E10;
                border: none; border-radius: 20px; padding: 10px 28px;
                font-weight: 700; font-size: 13.5px;
            }
            QPushButton:hover { background-color: #F2F2F7; }
        """)
        btn_save.clicked.connect(self._save)
        bottom_row.addWidget(btn_save)
        layout.addLayout(bottom_row)

    def _choose_cover(self):
        f, _ = QFileDialog.getOpenFileName(self, "Albüm Kapağı Seç", "", "Resim Dosyaları (*.jpg *.jpeg *.png *.webp)")
        if f:
            self.new_cover_path = f
            p = QPixmap(f)
            self.lbl_cover.setPixmap(p.scaled(170, 170, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))

    def _save(self):
        new_album = self.input_album.text().strip()
        new_artist = self.input_artist.text().strip()

        if not new_album:
            QMessageBox.warning(self, "Hata", "Albüm adı boş olamaz.")
            return

        cover_data = None
        if self.new_cover_path and Path(self.new_cover_path).exists():
            try:
                with open(self.new_cover_path, "rb") as cf:
                    cover_data = cf.read()
            except Exception:
                pass

        # Albümdeki tüm şarkıları güncelle
        for s in self.songs:
            sid = s.get("id")
            file_path = s.get("file_path", "")
            title = s.get("title", "")
            artist = new_artist or s.get("artist", "")
            cpath = self.new_cover_path or s.get("cover_path")

            self.db.update_song_metadata(sid, title, artist, new_album, cpath)
            if file_path and Path(file_path).exists():
                write_metadata_to_file(file_path, title, artist, new_album, cover_data)

        self.album_updated.emit(self.old_album_name, new_album)
        self.accept()


class AddSongsToAlbumDialog(QDialog):
    """Kitaplıktaki şarkılardan seçip mevcut bir albüme ekleme penceresi."""

    songs_added = Signal(int)  # Eklenen şarkı sayısı

    def __init__(self, album_name: str, db, parent=None):
        super().__init__(parent)
        self.album_name = album_name
        self.db = db
        self._all_songs: List[Dict[str, Any]] = []
        self.setWindowTitle(f"'{album_name}' Albümüne Şarkı Ekle")
        self.setFixedSize(500, 480)
        self.setStyleSheet("""
            QDialog {
                background-color: #141416;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }
            QLabel { color: #A1A1AA; font-size: 12px; }
            QLineEdit {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
                padding: 8px 12px;
                color: #FFFFFF;
                font-size: 13px;
            }
            QLineEdit:focus { border-color: rgba(255, 255, 255, 0.28); background-color: #232328; }
            QListWidget {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                color: #FFFFFF;
                font-size: 12.5px;
                padding: 4px;
            }
            QListWidget::item {
                padding: 7px 10px;
                border-radius: 6px;
            }
            QListWidget::item:hover { background-color: rgba(255, 255, 255, 0.06); }
            QListWidget::item:selected { background-color: rgba(255, 77, 94, 0.20); color: #FFFFFF; }
        """)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        title_lbl = QLabel(f"'{self.album_name}' Albümüne Şarkı Ekle", self)
        title_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(title_lbl)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Şarkı veya sanatçı ara…")
        self.search_input.textChanged.connect(self._filter_list)
        layout.addWidget(self.search_input)

        self.list_widget = QListWidget(self)
        layout.addWidget(self.list_widget, stretch=1)

        all_songs = self.db.get_songs()
        target_lower = self.album_name.strip().lower()
        self._all_songs = [
            s for s in all_songs
            if (s.get("album") or "").strip().lower() != target_lower
        ]
        self._populate_list("")

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("İptal", self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton {
                background: transparent; color: #A1A1AA;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px; padding: 7px 16px; font-size: 12px;
            }
            QPushButton:hover { background: #1B1B1F; color: #FFFFFF; }
        """)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_add = QPushButton("Seçilenleri Ekle", self)
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF; color: #0E0E10;
                border: none; border-radius: 6px; padding: 7px 18px;
                font-weight: 700; font-size: 12px;
            }
            QPushButton:hover { background-color: #F5F5F7; }
        """)
        btn_add.clicked.connect(self._save)
        btn_row.addWidget(btn_add)

        layout.addLayout(btn_row)

    def _populate_list(self, query: str):
        self.list_widget.clear()
        q = query.strip().lower()
        for s in self._all_songs:
            title = s.get("title") or "Bilinmeyen Başlık"
            artist = s.get("artist") or "Bilinmeyen Sanatçı"
            album = s.get("album") or "Bilinmeyen Albüm"
            if q and q not in title.lower() and q not in artist.lower() and q not in album.lower():
                continue
            item = QListWidgetItem(f"{title} — {artist}  ({album})")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, s)
            self.list_widget.addItem(item)

    def _filter_list(self, text: str):
        self._populate_list(text)

    def _save(self):
        selected = []
        for i in range(self.list_widget.count()):
            it = self.list_widget.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                selected.append(it.data(Qt.ItemDataRole.UserRole))

        if not selected:
            QMessageBox.information(self, "Bilgi", "Lütfen en az bir şarkı işaretleyin.")
            return

        for s in selected:
            sid = s.get("id")
            fp = s.get("file_path", "")
            title = s.get("title", "")
            artist = s.get("artist", "")
            self.db.update_song_metadata(sid, title, artist, self.album_name, s.get("cover_path"))
            if fp and Path(fp).exists():
                write_metadata_to_file(fp, title, artist, self.album_name)

        self.songs_added.emit(len(selected))
        self.accept()
