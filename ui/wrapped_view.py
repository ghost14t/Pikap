"""
Pikap - Wrapped İstatistik Sayfası
Yıllık/aylık dinleme istatistiklerini modern kartlarla gösterir.
"""

from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QScrollArea, QFrame, QPushButton, QSizePolicy
)
from PySide6.QtCore import Qt, Signal

from ui.icons import IconRenderer
from ui.track_delegate import format_duration_sec
from tagger import clean_title_string


def clear_layout(layout):
    """Layout içindeki tüm widget ve alt layout'ları temizler."""
    if layout is None:
        return
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class StatCard(QFrame):
    """Tek istatistik kartı."""

    def __init__(self, title: str, value: str, subtitle: str = "", color: str = "#FF4D5E", parent=None):
        super().__init__(parent)
        self.setMinimumHeight(105)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setObjectName("statCard")
        self.setStyleSheet(f"""
            QFrame#statCard {{
                background-color: #1B1B1F;
                border-radius: 12px;
                border-left: 4px solid {color};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(4)

        title_lbl = QLabel(title, self)
        title_lbl.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 700; letter-spacing: 0.6px; border: none; background: transparent;")
        layout.addWidget(title_lbl)

        value_lbl = QLabel(value, self)
        value_lbl.setStyleSheet(f"color: {color}; font-size: 26px; font-weight: 800; border: none; background: transparent;")
        layout.addWidget(value_lbl)

        if subtitle:
            sub_lbl = QLabel(subtitle, self)
            sub_lbl.setStyleSheet("color: #6B6B73; font-size: 11.5px; border: none; background: transparent;")
            layout.addWidget(sub_lbl)

        layout.addStretch()


class RankItem(QWidget):
    """Top liste satırı (tıklanabilir)."""

    clicked = Signal(dict)

    def __init__(self, rank: int, title: str, subtitle: str, count: str, color: str = "#FF4D5E", song_data: Optional[dict] = None, parent=None):
        super().__init__(parent)
        self.song_data = song_data
        self.setFixedHeight(50)
        self.setCursor(Qt.CursorShape.PointingHandCursor if song_data else Qt.CursorShape.ArrowCursor)
        self.setStyleSheet("""
            QWidget {
                background: transparent;
                border-radius: 6px;
            }
            QWidget:hover {
                background-color: #232328;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 12, 4)
        layout.setSpacing(12)

        rank_lbl = QLabel(f"#{rank}")
        rank_lbl.setFixedWidth(32)
        rank_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if rank == 1:
            rank_lbl.setStyleSheet(f"color: {color}; font-size: 14px; font-weight: 700; background: transparent;")
        else:
            rank_lbl.setStyleSheet("color: #6B6B73; font-size: 13px; font-weight: 600; background: transparent;")
        layout.addWidget(rank_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("color: #F5F5F7; font-size: 13px; font-weight: 600; background: transparent;")
        title_lbl.setMaximumWidth(400)
        title_lbl.setWordWrap(False)
        text_col.addWidget(title_lbl)

        if subtitle:
            sub_lbl = QLabel(subtitle)
            sub_lbl.setStyleSheet("color: #A1A1AA; font-size: 11px; background: transparent;")
            text_col.addWidget(sub_lbl)

        layout.addLayout(text_col, stretch=1)

        count_lbl = QLabel(count)
        count_lbl.setStyleSheet("color: #6B6B73; font-size: 11.5px; font-weight: 500; background: transparent;")
        count_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(count_lbl)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.song_data:
            self.clicked.emit(self.song_data)
        super().mousePressEvent(event)


class WrappedViewWidget(QWidget):
    """Pikap Wrapped istatistik sayfası."""

    play_song_requested = Signal(dict)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet("background: transparent;")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent; border: none;")

        self.scroll_content = QWidget()
        self.scroll_content.setStyleSheet("background: transparent;")
        self.layout_main = QVBoxLayout(self.scroll_content)
        self.layout_main.setContentsMargins(28, 16, 28, 32)
        self.layout_main.setSpacing(24)

        scroll.setWidget(self.scroll_content)
        outer.addWidget(scroll)

    def refresh(self):
        # Önceki tüm kartları ve layout'ları temizle
        for child in self.scroll_content.findChildren(QWidget):
            child.hide()
            child.setParent(None)
            child.deleteLater()
        clear_layout(self.layout_main)

        all_songs = self.db.get_songs()
        top_songs = self.db.get_top_played_songs(10)
        top_artists_raw: Dict[str, int] = {}
        total_plays = 0
        total_listen_secs = 0

        for s in all_songs:
            plays = s.get("play_count", 0) or 0
            duration_ms = s.get("duration", 0) or 0
            artist = s.get("artist") or "Bilinmeyen Sanatçı"
            total_plays += plays
            total_listen_secs += (plays * duration_ms) // 1000
            if artist:
                top_artists_raw[artist] = top_artists_raw.get(artist, 0) + plays

        top_artists = sorted(top_artists_raw.items(), key=lambda x: x[1], reverse=True)[:10]
        total_songs = len(all_songs)
        total_hours = total_listen_secs // 3600
        total_minutes = (total_listen_secs % 3600) // 60

        accent = "#FF4D5E"
        accent2 = "#6366F1"
        accent3 = "#10B981"

        # 1. Üst özet kartları
        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)

        cards_row.addWidget(StatCard(
            "TOPLAM ŞARKI", str(total_songs), "kitaplığınızda", accent
        ))

        time_str = f"{total_hours} sa {total_minutes} dk" if total_hours else f"{total_minutes} dk"
        cards_row.addWidget(StatCard(
            "DİNLEME SÜRESİ", time_str, "toplam müzik", accent2
        ))

        cards_row.addWidget(StatCard(
            "TOPLAM ÇALMA", str(total_plays), "tekrar dinleme", accent3
        ))

        cards_row.addWidget(StatCard(
            "SANATÇI SAYISI", str(len(top_artists_raw)), "farklı sanatçı", "#F59E0B"
        ))

        self.layout_main.addLayout(cards_row)

        # 2. En Çok Dinlenen Şarkılar
        if top_songs:
            sec_lbl = QLabel("En Çok Dinlenen Şarkılar")
            sec_lbl.setStyleSheet("color: #F5F5F7; font-size: 16px; font-weight: 700;")
            self.layout_main.addWidget(sec_lbl)

            songs_card = QWidget()
            songs_card.setStyleSheet("background-color: #1B1B1F; border-radius: 12px;")
            songs_layout = QVBoxLayout(songs_card)
            songs_layout.setContentsMargins(16, 12, 16, 12)
            songs_layout.setSpacing(2)

            for i, s in enumerate(top_songs[:10]):
                plays = s.get("play_count", 0) or 0
                dur = format_duration_sec(s.get("duration", 0) // 1000)
                clean_t = clean_title_string(s.get("title", "")) or s.get("title", "Şarkı")
                clean_a = clean_title_string(s.get("artist", "")) or s.get("artist", "Bilinmeyen Sanatçı")

                ri = RankItem(
                    i + 1,
                    clean_t,
                    clean_a,
                    f"{plays} çalma · {dur}",
                    accent,
                    song_data=s,
                    parent=songs_card
                )
                ri.clicked.connect(self.play_song_requested.emit)
                songs_layout.addWidget(ri)

                if i < len(top_songs) - 1:
                    line = QFrame()
                    line.setFrameShape(QFrame.Shape.HLine)
                    line.setStyleSheet("background-color: #FFFFFF08; max-height: 1px;")
                    songs_layout.addWidget(line)

            self.layout_main.addWidget(songs_card)

        # 3. En Çok Dinlenen Sanatçılar
        if top_artists:
            sec_lbl2 = QLabel("En Çok Dinlenen Sanatçılar")
            sec_lbl2.setStyleSheet("color: #F5F5F7; font-size: 16px; font-weight: 700;")
            self.layout_main.addWidget(sec_lbl2)

            artists_card = QWidget()
            artists_card.setStyleSheet("background-color: #1B1B1F; border-radius: 12px;")
            artists_layout = QVBoxLayout(artists_card)
            artists_layout.setContentsMargins(16, 12, 16, 12)
            artists_layout.setSpacing(2)

            for i, (name, plays) in enumerate(top_artists[:10]):
                clean_name = clean_title_string(name) or name
                ri = RankItem(
                    i + 1, clean_name, "",
                    f"{plays} çalma",
                    accent2,
                    parent=artists_card
                )
                artists_layout.addWidget(ri)

                if i < len(top_artists) - 1:
                    line = QFrame()
                    line.setFrameShape(QFrame.Shape.HLine)
                    line.setStyleSheet("background-color: #FFFFFF08; max-height: 1px;")
                    artists_layout.addWidget(line)

            self.layout_main.addWidget(artists_card)

        if not top_songs and not top_artists:
            empty = QLabel("Henüz yeterli dinleme verisi yok.\nMüzik dinledikçe istatistikleriniz burada güzelce listelenecektir.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #6B6B73; font-size: 13px; padding: 48px;")
            self.layout_main.addWidget(empty)

        self.layout_main.addStretch()
