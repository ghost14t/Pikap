"""
Pikap - Apple Music Tarzı Modern Yüzen Mini Oynatıcı (MiniPlayer)
Masaüstünde her zaman üstte kalabilen (Always on Top), 1:1 kare kapaklı,
tıklanabilir ilerleme çubuklu ve kompakt kontrollere sahip çerçevesiz pencere.
"""

import os
from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QSlider,
    QGraphicsOpacityEffect, QMenu
)
from PySide6.QtGui import (
    QMouseEvent, QPainter, QColor, QPen, QBrush, QPixmap, QPainterPath, QCursor
)
from PySide6.QtCore import Qt, Signal, QPoint, QRectF, QPropertyAnimation, QEasingCurve

from ui.icons import IconRenderer
from ui.bottom_player import ModernClickableSlider, format_time_ms
from tagger import crop_to_square, get_fallback_cover_pixmap


class MiniPlayerWindow(QWidget):
    """
    Apple Music tarzı zarif masaüstü yüzen mini oynatıcı.
    """
    restore_requested = Signal()
    play_pause_clicked = Signal()
    next_clicked = Signal()
    prev_clicked = Signal()
    seek_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("miniPlayerWindow")
        self.setFixedSize(360, 90)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._drag_pos: Optional[QPoint] = None
        self._duration_ms = 0
        self._accent_color = QColor("#FF4D5E")
        self._is_playing = False
        self._song: Optional[dict] = None

        self._build_ui()

    def _build_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(12, 10, 14, 10)
        main_layout.setSpacing(12)

        # 1. 1:1 Kare Kapak (56x56 px)
        self.lbl_cover = QLabel(self)
        self.lbl_cover.setFixedSize(56, 56)
        self.lbl_cover.setStyleSheet("border-radius: 8px; background-color: #1B1B1F;")
        main_layout.addWidget(self.lbl_cover)

        # 2. Şarkı Bilgileri + İlerleme Çubuğu
        center_layout = QVBoxLayout()
        center_layout.setContentsMargins(0, 2, 0, 2)
        center_layout.setSpacing(3)
        center_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_title = QLabel("Müzik seçilmedi", self)
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF;")
        center_layout.addWidget(self.lbl_title)

        self.lbl_artist = QLabel("Pikap", self)
        self.lbl_artist.setStyleSheet("font-size: 11.5px; color: #A1A1AA;")
        center_layout.addWidget(self.lbl_artist)

        # Mini İlerleme Çubuğu
        self.seek_slider = ModernClickableSlider(Qt.Orientation.Horizontal, self)
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.setFixedHeight(12)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        center_layout.addWidget(self.seek_slider)

        main_layout.addLayout(center_layout, stretch=1)

        # 3. Kontroller (Önceki, Oynat/Duraklat, Sonraki, Genişlet)
        ctrl_layout = QHBoxLayout()
        ctrl_layout.setSpacing(6)
        ctrl_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.btn_prev = QPushButton(self)
        self.btn_prev.setFixedSize(26, 26)
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.setIcon(IconRenderer.get_icon("prev", 14, "#A1A1AA"))
        self.btn_prev.setStyleSheet("background: transparent; border: none;")
        self.btn_prev.clicked.connect(self.prev_clicked.emit)
        ctrl_layout.addWidget(self.btn_prev)

        self.btn_play = QPushButton(self)
        self.btn_play.setFixedSize(32, 32)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.setIcon(IconRenderer.get_icon("play", 16, "#0E0E10"))
        self.btn_play.setStyleSheet("background: #FFFFFF; border: none; border-radius: 16px;")
        self.btn_play.clicked.connect(self.play_pause_clicked.emit)
        ctrl_layout.addWidget(self.btn_play)

        self.btn_next = QPushButton(self)
        self.btn_next.setFixedSize(26, 26)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setIcon(IconRenderer.get_icon("next", 14, "#A1A1AA"))
        self.btn_next.setStyleSheet("background: transparent; border: none;")
        self.btn_next.clicked.connect(self.next_clicked.emit)
        ctrl_layout.addWidget(self.btn_next)

        btn_expand = QPushButton(self)
        btn_expand.setFixedSize(24, 24)
        btn_expand.setToolTip("Pikap Ana Penceresini Aç")
        btn_expand.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_expand.setIcon(IconRenderer.get_icon("expand", 14, "#A1A1AA"))
        btn_expand.setStyleSheet("background: transparent; border: none;")
        btn_expand.clicked.connect(self.restore_requested.emit)
        ctrl_layout.addWidget(btn_expand)

        main_layout.addLayout(ctrl_layout)

        # Sağ üst köşe: Hover'da beliren Gizle (X) butonu
        self.btn_close = QPushButton(self)
        self.btn_close.setFixedSize(18, 18)
        self.btn_close.setToolTip("Gizle")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setIcon(IconRenderer.get_icon("close", 11, "#D1D1D6"))
        self.btn_close.setStyleSheet("""
            QPushButton {
                background: rgba(255, 255, 255, 0.08);
                border: none;
                border-radius: 9px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.20);
            }
        """)
        self.btn_close.move(self.width() - 22, 4)
        self.btn_close.clicked.connect(self.hide)
        self.btn_close.raise_()

        self._close_eff = QGraphicsOpacityEffect(self.btn_close)
        self._close_eff.setOpacity(0.0)
        self.btn_close.setGraphicsEffect(self._close_eff)
        self._close_anim = QPropertyAnimation(self._close_eff, b"opacity", self)
        self._close_anim.setDuration(150)
        self._close_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def enterEvent(self, event):
        self._close_anim.stop()
        self._close_anim.setStartValue(self._close_eff.opacity())
        self._close_anim.setEndValue(1.0)
        self._close_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._close_anim.stop()
        self._close_anim.setStartValue(self._close_eff.opacity())
        self._close_anim.setEndValue(0.0)
        self._close_anim.start()
        super().leaveEvent(event)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        act_hide = menu.addAction("Gizle")
        act_hide.triggered.connect(self.hide)
        act_restore = menu.addAction("Ana Pencereyi Aç")
        act_restore.triggered.connect(self.restore_requested.emit)
        menu.exec(QCursor.pos())

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self.seek_slider.setStyleSheet(f"""
            QSlider::sub-page:horizontal {{
                background: {color.name()};
            }}
        """)
        self.update()

    def update_track(self, song: Optional[dict], is_playing: bool = False):
        self._song = song
        self._is_playing = is_playing

        if not song:
            self.lbl_title.setText("Müzik seçilmedi")
            self.lbl_artist.setText("Pikap")
            self.lbl_cover.setPixmap(get_fallback_cover_pixmap("Pikap", "", 56))
            self.btn_play.setIcon(IconRenderer.get_icon("play", 16, "#0E0E10"))
            return

        title = song.get("title") or "Bilinmeyen Başlık"
        artist = song.get("artist") or "Bilinmeyen Sanatçı"
        self.lbl_title.setText(title if len(title) <= 22 else title[:20] + "…")
        self.lbl_artist.setText(artist if len(artist) <= 24 else artist[:22] + "…")

        cover_path = song.get("cover_path")
        if cover_path and os.path.exists(cover_path):
            pix = crop_to_square(QPixmap(cover_path), 56)
        else:
            pix = get_fallback_cover_pixmap(title, artist, 56)

        # Yuvarlak köşeli kapak
        rounded = QPixmap(56, 56)
        rounded.fill(Qt.GlobalColor.transparent)
        p = QPainter(rounded)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(0, 0, 56, 56, 8, 8)
        p.setClipPath(path)
        p.drawPixmap(0, 0, pix)
        p.end()
        self.lbl_cover.setPixmap(rounded)

        self.set_playback_state(is_playing)

    def set_playback_state(self, is_playing: bool):
        self._is_playing = is_playing
        icon_name = "pause" if is_playing else "play"
        self.btn_play.setIcon(IconRenderer.get_icon(icon_name, 16, "#0E0E10"))

    def set_position(self, current_ms: int, duration_ms: int):
        self._duration_ms = duration_ms
        if duration_ms > 0:
            pos = int((current_ms / float(duration_ms)) * 1000)
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(pos)
            self.seek_slider.blockSignals(False)

    def _on_seek_released(self):
        val = self.seek_slider.value()
        if self._duration_ms > 0:
            target_ms = int((val / 1000.0) * self._duration_ms)
            self.seek_requested.emit(target_ms)

    # Çerçevesiz pencereyi sürükleyerek taşıma
    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() == Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._drag_pos = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)

        # Apple Music derin grafit zemin + ince beyaz çizgi
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.2))
        painter.setBrush(QBrush(QColor("#141416")))
        painter.drawRoundedRect(rect, 14, 14)
        painter.end()
