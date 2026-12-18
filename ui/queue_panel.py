"""
Pikap - Spotify Tarzı Gelişmiş Sıradaki Parçalar Kuyruk Paneli (Smart Queue Panel)
Şu anda çalan parça, kullanıcının eklediği sıradakiler ve çalma listesinden gelecek
şarkıları net bölümler halinde gösterir, tek tıkla atlamayı ve çıkarmayı destekler.
"""

from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QApplication
)
from PySide6.QtGui import QColor, QFont, QPixmap, QDrag
from PySide6.QtCore import Qt, Signal, QSize, QMimeData, QPoint

from ui.icons import IconRenderer
from ui.theme import is_light_mode, colors as theme_colors
from tagger import crop_to_square, get_fallback_cover_pixmap


class QueueTrackItem(QWidget):
    """Kuyruktaki tek bir parça satırı (sürükle-bırak sıralama destekli)."""
    clicked = Signal()
    remove_clicked = Signal()
    reordered = Signal(int, int)  # (from_idx, to_idx)

    def __init__(self, song: dict, is_current: bool = False, can_remove: bool = False,
                 accent_color: str = "#FF4D5E", queue_index: int = -1, parent=None):
        super().__init__(parent)
        self.song = song
        self.is_current = is_current
        self.can_remove = can_remove
        self.accent_color = accent_color
        self.queue_index = queue_index
        self._drag_start_pos: Optional[QPoint] = None

        if self.can_remove and self.queue_index >= 0:
            self.setAcceptDrops(True)

        self.setFixedHeight(50)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._build_ui()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(10)

        if self.can_remove and self.queue_index >= 0:
            grip = QLabel("⋮⋮", self)
            grip.setFixedWidth(14)
            grip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grip.setStyleSheet("color: #52525B; font-size: 13px; font-weight: 700; background: transparent;")
            grip.setToolTip("Sıralamak için sürükleyin")
            layout.addWidget(grip)

        # 1. Mini Kapak (36x36)
        lbl_cov = QLabel(self)
        lbl_cov.setFixedSize(36, 36)
        lbl_cov.setStyleSheet("border-radius: 4px; background-color: #1B1B1F;")

        c_path = self.song.get("cover_path")
        title = self.song.get("title") or "Bilinmeyen Başlık"
        artist = self.song.get("artist") or "Bilinmeyen Sanatçı"

        if c_path and os.path.exists(c_path):
            pix = crop_to_square(QPixmap(c_path), 36)
        else:
            pix = get_fallback_cover_pixmap(title, artist, 36)
        lbl_cov.setPixmap(pix)
        layout.addWidget(lbl_cov)

        # 2. Başlık ve Sanatçı
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(2)

        tc = theme_colors()
        lbl_t = QLabel(title, self)
        if self.is_current:
            lbl_t.setStyleSheet(f"color: {self.accent_color}; font-size: 13px; font-weight: 700;")
        else:
            lbl_t.setStyleSheet(f"color: {tc['text']}; font-size: 13px; font-weight: 500;")
        info_col.addWidget(lbl_t)

        lbl_a = QLabel(artist, self)
        lbl_a.setStyleSheet(f"color: {tc['text_secondary']}; font-size: 11px;")
        info_col.addWidget(lbl_a)

        layout.addLayout(info_col, stretch=1)

        # 3. Eğer çalıyorsa ses çubukları / değilse Sil Butonu
        if self.is_current:
            badge = QLabel("Çalıyor", self)
            badge.setStyleSheet(f"color: {self.accent_color}; font-size: 10px; font-weight: 700; padding: 2px 6px; background: rgba(255, 77, 94, 0.12); border-radius: 4px;")
            layout.addWidget(badge)
        elif self.can_remove:
            btn_del = QPushButton(self)
            btn_del.setFixedSize(24, 24)
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.setIcon(IconRenderer.get_icon("trash", 12, "#A1A1AA"))
            btn_del.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
            btn_del.clicked.connect(self.remove_clicked.emit)
            layout.addWidget(btn_del)

        self.setStyleSheet("""
            QueueTrackItem {
                background-color: transparent;
                border-radius: 6px;
            }
            QueueTrackItem:hover {
                background-color: #1B1B1F;
            }
        """)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start_pos is not None:
            if (event.pos() - self._drag_start_pos).manhattanLength() < QApplication.startDragDistance():
                self.clicked.emit()
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if not (self.can_remove and self.queue_index >= 0):
            return
        if not (event.buttons() & Qt.MouseButton.LeftButton) or self._drag_start_pos is None:
            return
        if (event.pos() - self._drag_start_pos).manhattanLength() < QApplication.startDragDistance():
            return

        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-pikap-queue-index", str(self.queue_index).encode("utf-8"))
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)
        self._drag_start_pos = None

    def dragEnterEvent(self, event):
        if self.can_remove and self.queue_index >= 0 and event.mimeData().hasFormat("application/x-pikap-queue-index"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if self.can_remove and self.queue_index >= 0 and event.mimeData().hasFormat("application/x-pikap-queue-index"):
            try:
                from_idx = int(bytes(event.mimeData().data("application/x-pikap-queue-index")).decode("utf-8"))
                if from_idx != self.queue_index:
                    self.reordered.emit(from_idx, self.queue_index)
                event.acceptProposedAction()
                return
            except Exception:
                pass
        event.ignore()


import os


class QueuePanelWidget(QWidget):
    """Spotify standartlarında gelişmiş Sıradaki Parçalar Çekmecesi."""

    close_requested = Signal()
    song_selected = Signal(int)             # Çalma listesi indeksi
    queue_song_selected = Signal(int)       # Kullanıcı kuyruğu indeksi
    queue_cleared = Signal()
    queue_item_removed = Signal(int)
    queue_item_moved = Signal(int, int)     # (from_idx, to_idx)
    history_song_clicked = Signal(dict)
    history_tab_opened = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(320)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("""
            QueuePanelWidget {
                background-color: #141416;
                border-left: 1px solid rgba(255, 255, 255, 0.08);
            }
        """)
        self._drawer_body = QWidget(self)
        self._drawer_body.setFixedWidth(320)
        self._drawer_body.setStyleSheet("background: transparent;")
        self._accent_color = "#FF4D5E"
        self._active_tab = "queue"  # "queue" | "history"
        self._last_queue_args = (None, [], [])
        self._history_songs: List[dict] = []
        self._build_ui()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_drawer_body"):
            self._drawer_body.setGeometry(0, 0, 320, self.height())

    def _build_ui(self):
        root = QVBoxLayout(self._drawer_body)
        root.setContentsMargins(16, 20, 16, 16)
        root.setSpacing(12)

        # 1. Başlık ve Kapat Butonu
        header_row = QHBoxLayout()
        self.title_lbl = QLabel("Sıradaki Parçalar", self._drawer_body)
        self.title_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFFFFF; background: transparent;")
        header_row.addWidget(self.title_lbl)

        header_row.addStretch()

        btn_close = QPushButton(self._drawer_body)
        btn_close.setFixedSize(28, 28)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setIcon(IconRenderer.get_icon("close", 14, "#A1A1AA"))
        btn_close.setStyleSheet("background: transparent; border: none;")
        btn_close.clicked.connect(self.close_requested.emit)
        header_row.addWidget(btn_close)

        root.addLayout(header_row)

        # 1b. Kuyruk / Dinleme Geçmişi Sekmeleri
        tab_row = QHBoxLayout()
        tab_row.setSpacing(6)
        self.btn_tab_queue = QPushButton("Sıradakiler", self._drawer_body)
        self.btn_tab_queue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_queue.setFixedHeight(28)
        self.btn_tab_queue.clicked.connect(lambda: self._switch_tab("queue"))
        tab_row.addWidget(self.btn_tab_queue, stretch=1)

        self.btn_tab_history = QPushButton("Geçmiş", self._drawer_body)
        self.btn_tab_history.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_history.setFixedHeight(28)
        self.btn_tab_history.clicked.connect(lambda: self._switch_tab("history"))
        tab_row.addWidget(self.btn_tab_history, stretch=1)
        root.addLayout(tab_row)
        self._refresh_tab_styles()

        # 2. Kaydırılabilir İçerik Alanı
        scroll = QScrollArea(self._drawer_body)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent; border: none;")

        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(self.container)
        self.content_layout.setContentsMargins(0, 0, 0, 16)
        self.content_layout.setSpacing(10)
        self.content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll.setWidget(self.container)
        root.addWidget(scroll, stretch=1)

    def set_accent_color(self, hex_color: str):
        self._accent_color = hex_color

    def set_theme_mode(self, theme: str):
        tc = theme_colors()
        self.setStyleSheet(f"""
            QueuePanel {{
                background-color: {tc['bg_elevated']};
                border-left: 1px solid {tc['border']};
            }}
        """)
        self.title_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {tc['text']}; background: transparent;")
        self._refresh_tab_styles()

    def _refresh_tab_styles(self):
        tc = theme_colors()
        is_l = is_light_mode()
        act_bg = "#1C1C1E" if is_l else "#FFFFFF"
        act_fg = "#FFFFFF" if is_l else "#0E0E10"
        for tab_id, btn in (("queue", self.btn_tab_queue), ("history", self.btn_tab_history)):
            if tab_id == self._active_tab:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {act_bg}; color: {act_fg}; border: none; border-radius: 7px; font-size: 12px; font-weight: 700; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {tc['bg_pill']}; color: {tc['text_secondary']}; border: none; border-radius: 7px; font-size: 12px; font-weight: 600; }}"
                    f"QPushButton:hover {{ color: {tc['text']}; background: {tc['bg_pill_hover']}; }}"
                )

    def _switch_tab(self, tab_id: str):
        self._active_tab = tab_id
        self._refresh_tab_styles()
        if tab_id == "history":
            self.history_tab_opened.emit()
            self._render_history()
        else:
            cs, uq, up = self._last_queue_args
            self.update_queue(cs, uq, up)

    def set_history_songs(self, songs: List[dict]):
        self._history_songs = list(songs or [])
        if self._active_tab == "history":
            self._render_history()

    def _render_history(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self._clear_layout(self.content_layout)
        sec = QLabel("PLAYBACK HISTORY" if is_en else "DİNLEME GEÇMİŞİ", self.container)
        sec.setStyleSheet("color: #6B6B73; font-size: 10.5px; font-weight: 700; letter-spacing: 0.8px; margin-top: 6px;")
        self.content_layout.addWidget(sec)
        if not self._history_songs:
            empty = QLabel("No listening history yet." if is_en else "Henüz dinleme geçmişi yok.", self.container)
            empty.setStyleSheet("color: #6B6B73; font-size: 12px; font-style: italic;")
            self.content_layout.addWidget(empty)
            return
        for s in self._history_songs[:30]:
            it = QueueTrackItem(s, is_current=False, can_remove=False, accent_color=self._accent_color, parent=self.container)
            it.clicked.connect(lambda song=s: self.history_song_clicked.emit(song))
            self.content_layout.addWidget(it)

    def retranslate_ui(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.title_lbl.setText("Up Next" if is_en else "Sıradaki Parçalar")
        self.btn_tab_queue.setText("Queue" if is_en else "Sıradakiler")
        self.btn_tab_history.setText("History" if is_en else "Geçmiş")

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                QueuePanelWidget._clear_layout(item.layout())
                item.layout().deleteLater()

    def update_queue(self, current_song: Optional[dict], user_queue: List[dict],
                     upcoming_playlist: List[dict]):
        self._last_queue_args = (current_song, list(user_queue), list(upcoming_playlist))
        if self._active_tab == "history":
            self._render_history()
            return
        from i18n import get_language
        is_en = (get_language() == "en")
        self.title_lbl.setText("Up Next" if is_en else "Sıradaki Parçalar")
        self._clear_layout(self.content_layout)

        # 1. BÖLÜM: Şu Anda Çalıyor
        sec1 = QLabel("NOW PLAYING" if is_en else "ŞU ANDA ÇALIYOR", self.container)
        sec1.setStyleSheet("color: #6B6B73; font-size: 10.5px; font-weight: 700; letter-spacing: 0.8px; margin-top: 6px;")
        self.content_layout.addWidget(sec1)

        if current_song:
            item = QueueTrackItem(current_song, is_current=True, can_remove=False,
                                  accent_color=self._accent_color, parent=self.container)
            self.content_layout.addWidget(item)
        else:
            empty = QLabel("Nothing playing" if is_en else "Hiçbir parça çalmıyor", self.container)
            empty.setStyleSheet("color: #6B6B73; font-size: 12px; font-style: italic;")
            self.content_layout.addWidget(empty)

        # 2. BÖLÜM: Kullanıcı Kuyruğu (Sırada Bekleyenler)
        row_q = QHBoxLayout()
        sec2 = QLabel("UP NEXT" if is_en else "SIRADA BEKLEYENLER", self.container)
        sec2.setStyleSheet("color: #6B6B73; font-size: 10.5px; font-weight: 700; letter-spacing: 0.8px; margin-top: 14px;")
        row_q.addWidget(sec2)
        row_q.addStretch()

        if user_queue:
            btn_clear = QPushButton("Clear" if is_en else "Temizle", self.container)
            btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_clear.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 600; background: transparent; border: none;")
            btn_clear.clicked.connect(self.queue_cleared.emit)
            row_q.addWidget(btn_clear)

        self.content_layout.addLayout(row_q)

        if user_queue:
            for idx, s in enumerate(user_queue):
                it = QueueTrackItem(s, is_current=False, can_remove=True,
                                    accent_color=self._accent_color, queue_index=idx, parent=self.container)
                it.clicked.connect(lambda i=idx: self.queue_song_selected.emit(i))
                it.remove_clicked.connect(lambda i=idx: self.queue_item_removed.emit(i))
                it.reordered.connect(self.queue_item_moved.emit)
                self.content_layout.addWidget(it)
        else:
            lbl_none = QLabel("No tracks in queue." if is_en else "Kuyrukta bekleyen parça yok.", self.container)
            lbl_none.setStyleSheet("color: #6B6B73; font-size: 12px; font-style: italic;")
            self.content_layout.addWidget(lbl_none)

        # 3. BÖLÜM: Kitaplıktan / Listeden Sıradakiler
        if upcoming_playlist:
            sec3 = QLabel("NEXT FROM PLAYLIST" if is_en else "LİSTEDEN SIRADAKİLER", self.container)
            sec3.setStyleSheet("color: #6B6B73; font-size: 10.5px; font-weight: 700; letter-spacing: 0.8px; margin-top: 14px;")
            self.content_layout.addWidget(sec3)

            for idx, s in enumerate(upcoming_playlist[:15]):  # En fazla 15 parça listele
                it = QueueTrackItem(s, is_current=False, can_remove=False,
                                    accent_color=self._accent_color, parent=self.container)
                it.clicked.connect(lambda i=idx: self.song_selected.emit(i))
                self.content_layout.addWidget(it)
