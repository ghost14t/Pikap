"""
Pikap - Dinleme İstatistikleri İletişim Kutusu (Listening Statistics)
Toplam dinleme saati, en çok dinlenen şarkılar ve sanatçıları gösterir.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame
)
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt

from db import Database


class StatsDialog(QDialog):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dinleme İstatistikleri")
        self.setFixedSize(480, 420)
        self.db = db

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)

        stats = self.db.get_listening_stats()

        # Üst Başlık
        title_lbl = QLabel("Pikap Dinleme Günlüğü", self)
        title_lbl.setObjectName("statsHeader")
        layout.addWidget(title_lbl)

        # 3 Özet Sayaç Kartı
        summary_row = QHBoxLayout()
        summary_row.setSpacing(12)

        # 1. Toplam Şarkı
        summary_row.addWidget(self._create_stat_card("Kitaplık", f"{stats['total_songs']} şarkı"))

        # 2. Toplam Çalma
        summary_row.addWidget(self._create_stat_card("Çalma Sayısı", f"{stats['total_plays']} kez"))

        # 3. Toplam Dinleme Süresi
        total_sec = stats["total_listen_seconds"]
        hours = total_sec // 3600
        mins = (total_sec % 3600) // 60
        time_str = f"{hours}s {mins}d" if hours > 0 else f"{mins} dakika"
        summary_row.addWidget(self._create_stat_card("Toplam Süre", time_str))

        layout.addLayout(summary_row)

        # En Çok Çalınan 5 Şarkı
        sec_title1 = QLabel("En Çok Çalınan Şarkılar", self)
        sec_title1.setObjectName("statsSubheader")
        layout.addWidget(sec_title1)

        top_songs = stats["top_songs"]
        if top_songs:
            for i, s in enumerate(top_songs):
                t_row = QHBoxLayout()
                lbl_num = QLabel(f"{i+1}.", self)
                lbl_num.setFixedWidth(20)
                lbl_num.setStyleSheet("color: #c85a32; font-weight: bold;")
                t_row.addWidget(lbl_num)

                lbl_track = QLabel(f"{s['title']} — {s['artist']}", self)
                lbl_track.setStyleSheet("color: #f3eee8;")
                t_row.addWidget(lbl_track, stretch=1)

                lbl_count = QLabel(f"{s['play_count']} defa", self)
                lbl_count.setStyleSheet("color: #998d80;")
                t_row.addWidget(lbl_count)
                layout.addLayout(t_row)
        else:
            layout.addWidget(QLabel("Henüz çalınan şarkı kaydı yok.", self))

        # En Çok Dinlenen Sanatçılar
        sec_title2 = QLabel("En Çok Dinlenen Sanatçılar", self)
        sec_title2.setObjectName("statsSubheader")
        layout.addWidget(sec_title2)

        top_artists = stats["top_artists"]
        if top_artists:
            for i, a in enumerate(top_artists):
                a_row = QHBoxLayout()
                lbl_num = QLabel(f"{i+1}.", self)
                lbl_num.setFixedWidth(20)
                lbl_num.setStyleSheet("color: #c85a32; font-weight: bold;")
                a_row.addWidget(lbl_num)

                lbl_art = QLabel(a["artist"], self)
                lbl_art.setStyleSheet("color: #f3eee8;")
                a_row.addWidget(lbl_art, stretch=1)

                lbl_cnt = QLabel(f"{a['artist_plays']} çalma", self)
                lbl_cnt.setStyleSheet("color: #998d80;")
                a_row.addWidget(lbl_cnt)
                layout.addLayout(a_row)
        else:
            layout.addWidget(QLabel("Henüz veri oluşmadı.", self))

        layout.addStretch()

        # Kapat Butonu
        btn_close = QPushButton("Kapat", self)
        btn_close.setObjectName("primaryButtonSmall")
        btn_close.setFixedWidth(90)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _create_stat_card(self, label: str, value: str) -> QFrame:
        card = QFrame(self)
        card.setObjectName("statCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(10, 10, 10, 10)
        c_layout.setSpacing(4)

        lbl_desc = QLabel(label.upper(), card)
        lbl_desc.setStyleSheet("color: #8c7f70; font-size: 9.5px; font-weight: bold; letter-spacing: 1px;")
        c_layout.addWidget(lbl_desc)

        lbl_val = QLabel(value, card)
        lbl_val.setStyleSheet("color: #f5eee6; font-size: 15px; font-family: 'Georgia'; font-weight: bold;")
        c_layout.addWidget(lbl_val)

        return card
