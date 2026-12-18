"""
Pikap - Şu An Çalıyor Tam Ekran Görünümü (Now Playing Sheet)
Apple Music tarzı dinamik bulanık kapak & aurora arka planı, 360 px nefes alan kapak,
Apple Music Sing (etkileşimli zaman senkronize karaoke şarkı sözleri) ve paylaşım kartı entegrasyonu.
"""

import os
import math
from typing import Optional, List, Tuple
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGraphicsDropShadowEffect, QSlider, QStackedWidget, QScrollArea, QFrame
)
from PySide6.QtGui import (
    QPainter, QColor, QFont, QPixmap, QPainterPath, QLinearGradient,
    QRadialGradient, QBrush, QPen, QImage
)
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QTimer, QSize, QVariantAnimation, QEasingCurve

from ui.icons import IconRenderer
from ui.bottom_player import ModernClickableSlider, format_time_ms
from ui.waveform_slider import WaveformSeekBar
from ui.lyrics_panel import ClickableLyricLabel
from ui.vinyl_widget import VinylRecordWidget
from ui.visualizer import SpectrumVisualizerWidget
from tagger import crop_to_square, get_fallback_cover_pixmap, get_track_lyrics


class _CrossfadeSheetCover(QWidget):
    """Yuvarlatılmış köşeli, nefes alan ve şarkı değişiminde 220ms yumuşak geçiş yapan büyük kapak."""

    def __init__(self, base_size: int = 360, radius: float = 14.0, parent=None):
        super().__init__(parent)
        self._base_size = base_size
        self._radius = radius
        self._curr_pix: Optional[QPixmap] = None
        self._prev_pix: Optional[QPixmap] = None
        self._blend: float = 1.0
        self._scale: float = 1.0
        self.setFixedSize(base_size + 10, base_size + 10)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(220)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_val)
        self._anim.finished.connect(self._on_anim_done)

    def _on_anim_val(self, val):
        self._blend = float(val)
        self.update()

    def _on_anim_done(self):
        self._prev_pix = None
        self._blend = 1.0
        self.update()

    def set_breathe_scale(self, scale: float):
        self._scale = scale
        self.update()

    def clear(self):
        self._anim.stop()
        self._prev_pix = None
        self._curr_pix = None
        self._blend = 1.0
        self.update()

    def setPixmap(self, pix: QPixmap, animate: bool = True):
        if animate and self._curr_pix is not None and not self._curr_pix.isNull():
            self._prev_pix = self._curr_pix
            self._curr_pix = pix
            self._blend = 0.0
            self._anim.stop()
            self._anim.start()
        else:
            self._anim.stop()
            self._prev_pix = None
            self._curr_pix = pix
            self._blend = 1.0
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        draw_sz = self._base_size * self._scale
        ox = (self.width() - draw_sz) / 2.0
        oy = (self.height() - draw_sz) / 2.0
        target_rect = QRectF(ox, oy, draw_sz, draw_sz)

        clip = QPainterPath()
        clip.addRoundedRect(target_rect, self._radius, self._radius)
        painter.setClipPath(clip)

        painter.fillRect(target_rect, QColor("#1B1B1F"))
        if self._prev_pix is not None and not self._prev_pix.isNull() and self._blend < 1.0:
            painter.setOpacity(1.0 - self._blend)
            painter.drawPixmap(target_rect.toRect(), self._prev_pix)
        if self._curr_pix is not None and not self._curr_pix.isNull():
            painter.setOpacity(self._blend)
            painter.drawPixmap(target_rect.toRect(), self._curr_pix)
        painter.end()


class NowPlayingSheet(QWidget):
    """Tam ekran Apple Music tarzı 'Şu An Çalıyor' paneli."""

    close_requested = Signal()
    play_pause_clicked = Signal()
    next_clicked = Signal()
    prev_clicked = Signal()
    seek_requested = Signal(int)
    share_requested = Signal(dict)
    similar_song_clicked = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("nowPlayingSheet")

        self._song: Optional[dict] = None
        self._last_song_id = None
        self._is_playing: bool = False
        self._current_ms: int = 0
        self._duration_ms: int = 0
        self._accent_color = QColor("#FF4D5E")
        self._bg_pixmap: Optional[QPixmap] = None
        self._mesh_colors: List[QColor] = [
            QColor("#FF4D5E"), QColor("#6366F1"), QColor("#EC4899"), QColor("#14B8A6")
        ]

        # Şarkı sözü durumu
        self._lyrics_mode: bool = False
        self._is_synced: bool = False
        self._lyrics_data: list = []
        self._active_lyrics_index: int = -1
        self._lyrics_labels: List[ClickableLyricLabel] = []

        # Nefes alma (breathe) animasyonu (1.0 -> 1.02)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(40)  # ~25 FPS
        self._anim_timer.timeout.connect(self._on_breathe_tick)
        self._breathe_phase = 0.0
        self._scale = 1.0

        # Apple Music Sing akıcı kaydırma zamanlayıcısı (60 FPS)
        self._lyrics_scroll_timer = QTimer(self)
        self._lyrics_scroll_timer.setInterval(16)
        self._lyrics_scroll_timer.timeout.connect(self._do_lyrics_smooth_scroll)
        self._lyrics_scroll_target = 0
        self._lyrics_scroll_current = 0.0

        self._build_ui()

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(40, 24, 40, 30)
        root_layout.setSpacing(12)

        # 1. Üst Çubuk (Kapat, Paylaşım Kartı, Apple Music Sing Butonu)
        top_row = QHBoxLayout()

        btn_close = QPushButton(self)
        btn_close.setFixedSize(36, 36)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setIcon(IconRenderer.get_icon("chevron_down", 22, "#FFFFFF"))
        btn_close.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
        btn_close.clicked.connect(self.close_requested.emit)
        top_row.addWidget(btn_close)

        top_row.addStretch()

        # Paylaşım Kartı Butonu
        btn_share = QPushButton(self)
        btn_share.setFixedSize(36, 36)
        btn_share.setToolTip("Müzik Paylaşım Kartı Oluştur (Story / Instagram)")
        btn_share.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_share.setIcon(IconRenderer.get_icon("share", 18, "#FFFFFF"))
        btn_share.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
        btn_share.clicked.connect(self._on_share_clicked)
        top_row.addWidget(btn_share)

        top_row.addSpacing(8)

        # Dönen Plak / Pikap Modu Butonu
        self.btn_vinyl = QPushButton(self)
        self.btn_vinyl.setFixedSize(36, 36)
        self.btn_vinyl.setToolTip("Pikap & Dönen Plak Modu (Vinyl Turntable)")
        self.btn_vinyl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vinyl.setIcon(IconRenderer.get_icon("disc", 18, "#FFFFFF"))
        self.btn_vinyl.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
        self.btn_vinyl.clicked.connect(self._toggle_vinyl_mode)
        top_row.addWidget(self.btn_vinyl)

        top_row.addSpacing(8)

        # Apple Music Sing / Karaoke Sözler Butonu
        self.btn_sing = QPushButton(self)
        self.btn_sing.setFixedSize(36, 36)
        self.btn_sing.setToolTip("Apple Music Sing: Şarkı Sözleri (Karaoke)")
        self.btn_sing.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sing.setIcon(IconRenderer.get_icon("mic", 18, "#FFFFFF"))
        self.btn_sing.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
        self.btn_sing.clicked.connect(self._toggle_lyrics_mode)
        top_row.addWidget(self.btn_sing)

        root_layout.addLayout(top_row)

        # 2. Orta Alan: Stacked Widget (Mod 0: Büyük Kapak, Mod 1: Apple Music Sing Split Görünümü)
        self.stack = QStackedWidget(self)

        # --- MOD 0: Klasik Büyük Kapak ---
        self.view_cover = QWidget()
        v0_layout = QVBoxLayout(self.view_cover)
        v0_layout.setContentsMargins(0, 0, 0, 0)
        v0_layout.setSpacing(14)
        v0_layout.addStretch(1)

        self.cover_container = QWidget(self.view_cover)
        self.cover_container.setFixedSize(372, 372)
        self.cover_layout = QVBoxLayout(self.cover_container)
        self.cover_layout.setContentsMargins(0, 0, 0, 0)
        self.cover_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_cover = _CrossfadeSheetCover(base_size=360, radius=14.0, parent=self.cover_container)

        self._cover_shadow = QGraphicsDropShadowEffect(self)
        self._cover_shadow.setBlurRadius(48)
        self._cover_shadow.setColor(QColor(255, 77, 94, 130))
        self._cover_shadow.setOffset(0, 14)
        self.lbl_cover.setGraphicsEffect(self._cover_shadow)
        self.cover_layout.addWidget(self.lbl_cover)
        v0_layout.addWidget(self.cover_container, alignment=Qt.AlignmentFlag.AlignCenter)

        v0_layout.addSpacing(16)

        self.lbl_title = QLabel("Müzik seçilmedi", self.view_cover)
        self.lbl_title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v0_layout.addWidget(self.lbl_title)

        self.lbl_artist = QLabel("Pikap", self.view_cover)
        self.lbl_artist.setStyleSheet("font-size: 16px; color: #A1A1AA;")
        self.lbl_artist.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v0_layout.addWidget(self.lbl_artist)

        v0_layout.addSpacing(14)

        # İlerleme Çubuğu
        progress_widget = QWidget(self.view_cover)
        progress_widget.setFixedWidth(440)
        p_layout = QVBoxLayout(progress_widget)
        p_layout.setContentsMargins(0, 0, 0, 0)
        p_layout.setSpacing(6)

        self.seek_slider = WaveformSeekBar(progress_widget, bar_height=30)
        self.seek_slider.seek_requested.connect(self.seek_requested.emit)
        p_layout.addWidget(self.seek_slider)

        time_row = QHBoxLayout()
        self.lbl_elapsed = QLabel("0:00", progress_widget)
        self.lbl_elapsed.setStyleSheet("color: #6B6B73; font-size: 11.5px;")
        time_row.addWidget(self.lbl_elapsed)
        time_row.addStretch()
        self.lbl_total = QLabel("0:00", progress_widget)
        self.lbl_total.setStyleSheet("color: #6B6B73; font-size: 11.5px;")
        time_row.addWidget(self.lbl_total)
        p_layout.addLayout(time_row)
        v0_layout.addWidget(progress_widget, alignment=Qt.AlignmentFlag.AlignCenter)

        v0_layout.addSpacing(8)

        # Oynatma Butonları
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(28)
        ctrl_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_prev = QPushButton(self.view_cover)
        btn_prev.setFixedSize(48, 48)
        btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_prev.setIcon(IconRenderer.get_icon("prev", 26, "#FFFFFF"))
        btn_prev.setStyleSheet("background: transparent; border: none;")
        btn_prev.clicked.connect(self.prev_clicked.emit)
        ctrl_row.addWidget(btn_prev)

        self.btn_play = QPushButton(self.view_cover)
        self.btn_play.setFixedSize(64, 64)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.setIcon(IconRenderer.get_icon("play", 28, "#0E0E10"))
        self.btn_play.setStyleSheet("background: #FFFFFF; border: none; border-radius: 32px;")
        self.btn_play.clicked.connect(self.play_pause_clicked.emit)
        ctrl_row.addWidget(self.btn_play)

        btn_next = QPushButton(self.view_cover)
        btn_next.setFixedSize(48, 48)
        btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_next.setIcon(IconRenderer.get_icon("next", 26, "#FFFFFF"))
        btn_next.setStyleSheet("background: transparent; border: none;")
        btn_next.clicked.connect(self.next_clicked.emit)
        ctrl_row.addWidget(btn_next)

        v0_layout.addLayout(ctrl_row)
        v0_layout.addSpacing(10)

        # Canlı Frekans Spektrumu
        self.visualizer_np = SpectrumVisualizerWidget(bar_count=24, parent=self.view_cover)
        self.visualizer_np.setFixedSize(260, 24)
        v0_layout.addWidget(self.visualizer_np, alignment=Qt.AlignmentFlag.AlignCenter)

        # Kompakt "Benzer" Şarkılar Şeridi
        self.similar_box = QWidget(self.view_cover)
        self.similar_layout = QHBoxLayout(self.similar_box)
        self.similar_layout.setContentsMargins(0, 4, 0, 0)
        self.similar_layout.setSpacing(8)
        self.similar_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.similar_box.setVisible(False)
        v0_layout.addWidget(self.similar_box, alignment=Qt.AlignmentFlag.AlignCenter)

        v0_layout.addStretch(1)

        self.stack.addWidget(self.view_cover)

        # --- MOD 1: Apple Music Sing (Karaoke Split Görünümü) ---
        self.view_lyrics = QWidget()
        v1_layout = QHBoxLayout(self.view_lyrics)
        v1_layout.setContentsMargins(20, 10, 20, 10)
        v1_layout.setSpacing(40)

        # Sol Kolon: Kompakt Kapak ve Oynatıcı Kontrolleri
        left_col = QVBoxLayout()
        left_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_col.setSpacing(14)

        self.lbl_sing_cover = _CrossfadeSheetCover(base_size=260, radius=12.0, parent=self.view_lyrics)
        self._sing_cover_shadow = QGraphicsDropShadowEffect(self)
        self._sing_cover_shadow.setBlurRadius(36)
        self._sing_cover_shadow.setColor(QColor(255, 77, 94, 115))
        self._sing_cover_shadow.setOffset(0, 10)
        self.lbl_sing_cover.setGraphicsEffect(self._sing_cover_shadow)
        left_col.addWidget(self.lbl_sing_cover, alignment=Qt.AlignmentFlag.AlignCenter)

        self.lbl_sing_title = QLabel("Müzik seçilmedi", self.view_lyrics)
        self.lbl_sing_title.setStyleSheet("font-size: 20px; font-weight: 700; color: #FFFFFF;")
        self.lbl_sing_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_col.addWidget(self.lbl_sing_title)

        self.lbl_sing_artist = QLabel("Pikap", self.view_lyrics)
        self.lbl_sing_artist.setStyleSheet("font-size: 14px; color: #A1A1AA;")
        self.lbl_sing_artist.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_col.addWidget(self.lbl_sing_artist)

        # Sing İlerleme Çubuğu
        sing_prog_widget = QWidget(self.view_lyrics)
        sing_prog_widget.setFixedWidth(320)
        sp_layout = QVBoxLayout(sing_prog_widget)
        sp_layout.setContentsMargins(0, 0, 0, 0)
        sp_layout.setSpacing(4)

        self.sing_seek_slider = ModernClickableSlider(Qt.Orientation.Horizontal, sing_prog_widget)
        self.sing_seek_slider.setRange(0, 1000)
        self.sing_seek_slider.sliderReleased.connect(self._on_sing_slider_released)
        sp_layout.addWidget(self.sing_seek_slider)

        st_row = QHBoxLayout()
        self.lbl_sing_elapsed = QLabel("0:00", sing_prog_widget)
        self.lbl_sing_elapsed.setStyleSheet("color: #6B6B73; font-size: 11px;")
        st_row.addWidget(self.lbl_sing_elapsed)
        st_row.addStretch()
        self.lbl_sing_total = QLabel("0:00", sing_prog_widget)
        self.lbl_sing_total.setStyleSheet("color: #6B6B73; font-size: 11px;")
        st_row.addWidget(self.lbl_sing_total)
        sp_layout.addLayout(st_row)
        left_col.addWidget(sing_prog_widget, alignment=Qt.AlignmentFlag.AlignCenter)

        # Sing Oynatıcı Kontrolleri
        s_ctrl = QHBoxLayout()
        s_ctrl.setSpacing(20)
        s_ctrl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        btn_sprev = QPushButton(self.view_lyrics)
        btn_sprev.setFixedSize(40, 40)
        btn_sprev.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sprev.setIcon(IconRenderer.get_icon("prev", 20, "#FFFFFF"))
        btn_sprev.setStyleSheet("background: transparent; border: none;")
        btn_sprev.clicked.connect(self.prev_clicked.emit)
        s_ctrl.addWidget(btn_sprev)

        self.btn_sing_play = QPushButton(self.view_lyrics)
        self.btn_sing_play.setFixedSize(52, 52)
        self.btn_sing_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sing_play.setIcon(IconRenderer.get_icon("play", 22, "#0E0E10"))
        self.btn_sing_play.setStyleSheet("background: #FFFFFF; border: none; border-radius: 26px;")
        self.btn_sing_play.clicked.connect(self.play_pause_clicked.emit)
        s_ctrl.addWidget(self.btn_sing_play)

        btn_snext = QPushButton(self.view_lyrics)
        btn_snext.setFixedSize(40, 40)
        btn_snext.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_snext.setIcon(IconRenderer.get_icon("next", 20, "#FFFFFF"))
        btn_snext.setStyleSheet("background: transparent; border: none;")
        btn_snext.clicked.connect(self.next_clicked.emit)
        s_ctrl.addWidget(btn_snext)

        left_col.addLayout(s_ctrl)
        v1_layout.addLayout(left_col, stretch=1)

        # Sağ Kolon: Büyük Apple Music Sing Şarkı Sözleri Alanı
        self.lyrics_scroll = QScrollArea(self.view_lyrics)
        self.lyrics_scroll.setWidgetResizable(True)
        self.lyrics_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.lyrics_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lyrics_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lyrics_scroll.setStyleSheet("background: transparent; border: none;")

        self.lyrics_container = QWidget()
        self.lyrics_container.setStyleSheet("background: transparent;")
        self.lyrics_layout = QVBoxLayout(self.lyrics_container)
        self.lyrics_layout.setContentsMargins(20, 60, 20, 100)
        self.lyrics_layout.setSpacing(22)
        self.lyrics_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.lyrics_scroll.setWidget(self.lyrics_container)
        v1_layout.addWidget(self.lyrics_scroll, stretch=2)

        self.stack.addWidget(self.view_lyrics)

        # --- MOD 2: Pikap / Dönen Vinil Plak & İğne ---
        self.view_vinyl = QWidget()
        v2_layout = QVBoxLayout(self.view_vinyl)
        v2_layout.setContentsMargins(0, 0, 0, 0)
        v2_layout.setSpacing(14)
        v2_layout.addStretch(1)

        self.vinyl_widget = VinylRecordWidget(self.view_vinyl)
        self.vinyl_widget.setFixedSize(320, 320)
        v2_layout.addWidget(self.vinyl_widget, alignment=Qt.AlignmentFlag.AlignCenter)

        v2_layout.addSpacing(14)

        self.lbl_vinyl_title = QLabel("Müzik seçilmedi", self.view_vinyl)
        self.lbl_vinyl_title.setStyleSheet("font-size: 24px; font-weight: 700; color: #FFFFFF;")
        self.lbl_vinyl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v2_layout.addWidget(self.lbl_vinyl_title)

        self.lbl_vinyl_artist = QLabel("Pikap", self.view_vinyl)
        self.lbl_vinyl_artist.setStyleSheet("font-size: 16px; color: #A1A1AA;")
        self.lbl_vinyl_artist.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v2_layout.addWidget(self.lbl_vinyl_artist)

        # Plak Teması Seçim Butonları (Klasik, Amber, Terracotta)
        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        theme_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        for theme_code, theme_label in [("classic", "Klasik Siyah"), ("amber", "Amber Plak"), ("terracotta", "Terracotta")]:
            btn_th = QPushButton(theme_label, self.view_vinyl)
            btn_th.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_th.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.08);
                    border: 1px solid rgba(255, 255, 255, 0.12);
                    border-radius: 12px;
                    color: #D1D1D6;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 4px 12px;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.18);
                    color: #FFFFFF;
                }
            """)
            btn_th.clicked.connect(lambda _, t=theme_code: self.vinyl_widget.set_theme(t))
            theme_row.addWidget(btn_th)

        v2_layout.addLayout(theme_row)
        v2_layout.addSpacing(10)

        # Canlı Frekans Spektrumu (Plak Altı)
        self.visualizer_vinyl = SpectrumVisualizerWidget(bar_count=24, parent=self.view_vinyl)
        self.visualizer_vinyl.setFixedSize(260, 24)
        v2_layout.addWidget(self.visualizer_vinyl, alignment=Qt.AlignmentFlag.AlignCenter)

        v2_layout.addStretch(1)

        self.stack.addWidget(self.view_vinyl)
        root_layout.addWidget(self.stack, stretch=1)

    def _toggle_vinyl_mode(self):
        # 0: Kapak, 1: Lirikler, 2: Pikap Plak
        if self.stack.currentIndex() == 2:
            self.stack.setCurrentIndex(0)
            self.btn_vinyl.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
        else:
            self.stack.setCurrentIndex(2)
            self._lyrics_mode = False
            self.btn_sing.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
            self.btn_vinyl.setStyleSheet(f"background: {self._accent_color.name()}; border: none; border-radius: 18px;")

    def _toggle_lyrics_mode(self):
        if self.stack.currentIndex() == 1:
            self.stack.setCurrentIndex(0)
            self._lyrics_mode = False
            self.btn_sing.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
        else:
            self.stack.setCurrentIndex(1)
            self._lyrics_mode = True
            self.btn_vinyl.setStyleSheet("background: rgba(255, 255, 255, 0.08); border: none; border-radius: 18px;")
            self.btn_sing.setStyleSheet(f"background: {self._accent_color.name()}; border: none; border-radius: 18px;")
            self._load_sing_lyrics()
            self._sync_lyrics_to_position(self._current_ms)

    def _on_share_clicked(self):
        if self._song:
            self.share_requested.emit(self._song)

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        hex_c = color.name()
        if hasattr(self, "_cover_shadow") and self._cover_shadow is not None:
            self._cover_shadow.setColor(QColor(color.red(), color.green(), color.blue(), 135))
        if hasattr(self, "_sing_cover_shadow") and self._sing_cover_shadow is not None:
            self._sing_cover_shadow.setColor(QColor(color.red(), color.green(), color.blue(), 115))
        self.seek_slider.set_accent_color(color)
        self.sing_seek_slider.setStyleSheet(f"QSlider::sub-page:horizontal {{ background: {hex_c}; }}")
        if self._lyrics_mode:
            self.btn_sing.setStyleSheet(f"background: {hex_c}; border: none; border-radius: 18px;")
        if 0 <= self._active_lyrics_index < len(self._lyrics_labels):
            self._lyrics_labels[self._active_lyrics_index].setStyleSheet(
                f"color: #FFFFFF; font-size: 27px; font-weight: 800; background: rgba(255, 255, 255, 0.11); "
                f"border-left: 4px solid {hex_c}; border-radius: 10px; padding: 8px 16px;"
            )
        if hasattr(self, "visualizer_np"):
            self.visualizer_np.set_accent_color(self._accent_color)
        if hasattr(self, "visualizer_vinyl"):
            self.visualizer_vinyl.set_accent_color(self._accent_color)
        self.update()

    def update_track(self, song: Optional[dict], is_playing: bool):
        self._song = song
        self._is_playing = is_playing

        if not song:
            self.lbl_title.setText("Müzik seçilmedi")
            self.lbl_artist.setText("Pikap")
            self.lbl_sing_title.setText("Müzik seçilmedi")
            self.lbl_sing_artist.setText("Pikap")
            self.lbl_vinyl_title.setText("Müzik seçilmedi")
            self.lbl_vinyl_artist.setText("Pikap")
            self.lbl_cover.clear()
            self.lbl_sing_cover.clear()
            self.vinyl_widget.set_cover(None)
            self.vinyl_widget.set_playing(False)
            self._bg_pixmap = None
            self._anim_timer.stop()
            if hasattr(self, "visualizer_np"):
                self.visualizer_np.set_playback_state(False)
            if hasattr(self, "visualizer_vinyl"):
                self.visualizer_vinyl.set_playback_state(False)
            self.update()
            return

        title = song.get("title") or "Bilinmeyen Başlık"
        artist = song.get("artist") or "Bilinmeyen sanatçı"
        self.lbl_title.setText(title)
        self.lbl_artist.setText(artist)
        self.lbl_sing_title.setText(title)
        self.lbl_sing_artist.setText(artist)
        self.lbl_vinyl_title.setText(title)
        self.lbl_vinyl_artist.setText(artist)

        cover_path = song.get("cover_path")
        self.vinyl_widget.set_cover(cover_path)
        self.vinyl_widget.set_playing(is_playing)
        if hasattr(self, "visualizer_np"):
            self.visualizer_np.set_playing(is_playing)
        if hasattr(self, "visualizer_vinyl"):
            self.visualizer_vinyl.set_playing(is_playing)
        new_song_id = song.get("id") or song.get("file_path") or song.get("title")
        song_changed = (self._last_song_id is not None and new_song_id != self._last_song_id)
        self._last_song_id = new_song_id

        if cover_path and os.path.exists(cover_path):
            pix = QPixmap(cover_path)
            if not pix.isNull():
                sq_pix = crop_to_square(pix, 360)
                self.lbl_cover.setPixmap(sq_pix, animate=song_changed)
                self.lbl_sing_cover.setPixmap(
                    sq_pix.scaled(260, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation),
                    animate=song_changed
                )
                self._bg_pixmap = sq_pix.scaled(80, 80, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
                self._mesh_colors = self._extract_mesh_palette(sq_pix)
            else:
                fallback = get_fallback_cover_pixmap(title, artist, 360)
                self.lbl_cover.setPixmap(fallback, animate=song_changed)
                self.lbl_sing_cover.setPixmap(
                    fallback.scaled(260, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation),
                    animate=song_changed
                )
                self._bg_pixmap = None
                self._mesh_colors = [self._accent_color, QColor("#6366F1"), QColor("#EC4899"), QColor("#14B8A6")]
        else:
            fallback = get_fallback_cover_pixmap(title, artist, 360)
            self.lbl_cover.setPixmap(fallback, animate=song_changed)
            self.lbl_sing_cover.setPixmap(
                fallback.scaled(260, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation),
                animate=song_changed
            )
            self._bg_pixmap = None
            self._mesh_colors = [self._accent_color, QColor("#6366F1"), QColor("#EC4899"), QColor("#14B8A6")]

        if self._lyrics_mode:
            self._load_sing_lyrics()

        self.set_playback_state(is_playing)
        if hasattr(self, "visualizer_np"):
            self.visualizer_np.set_accent_color(self._accent_color)
        if hasattr(self, "visualizer_vinyl"):
            self.visualizer_vinyl.set_accent_color(self._accent_color)
        self.update()

    def _extract_mesh_palette(self, pixmap: QPixmap) -> List[QColor]:
        """Albüm kapağının 4 farklı bölgesinden Apple Music Mesh Gradient için 4 zengin renk çıkarır."""
        img = pixmap.toImage().scaled(24, 24, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
        quads = [(0, 12, 0, 12), (12, 24, 0, 12), (0, 12, 12, 24), (12, 24, 12, 24)]
        palette: List[QColor] = []

        for x0, x1, y0, y1 in quads:
            best = None
            best_score = -1.0
            for y in range(y0, y1, 2):
                for x in range(x0, x1, 2):
                    c = img.pixelColor(x, y)
                    s = c.saturationF()
                    v = c.valueF()
                    if v < 0.12 or v > 0.96:
                        continue
                    score = (s * 1.8) + (v * 0.7)
                    if score > best_score:
                        best_score = score
                        best = c
            if best is None:
                best = self._accent_color
            hue = best.hue() if best.hue() >= 0 else 350
            sat = int(max(130, min(235, best.saturation())))
            val = int(max(165, min(245, best.value())))
            palette.append(QColor.fromHsv(hue, sat, val))

        return palette

    def _load_sing_lyrics(self):
        while self.lyrics_layout.count():
            item = self.lyrics_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._lyrics_labels.clear()
        self._active_lyrics_index = -1

        if not self._song:
            return

        is_synced, lines = get_track_lyrics(self._song.get("file_path", ""))
        self._is_synced = is_synced
        if is_synced:
            filtered = [(ts, txt) for ts, txt in lines if txt and txt.strip()]
        else:
            filtered = [
                (txt if isinstance(txt, str) else str(txt))
                for txt in lines
                if (txt if isinstance(txt, str) else str(txt)).strip()
            ]
        self._lyrics_data = filtered

        if not filtered:
            lbl = QLabel("Bu şarkı için şarkı sözü bulunamadı.\nApple Music Sing için şarkının yanına .lrc dosyası ekleyebilirsiniz.", self.lyrics_container)
            lbl.setStyleSheet("color: #6B6B73; font-size: 16px; font-style: italic; padding: 40px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            self.lyrics_layout.addWidget(lbl)
            return

        for item in filtered:
            if is_synced:
                ts, text = item
                lbl = ClickableLyricLabel(text, timestamp_ms=ts, parent=self.lyrics_container)
                lbl.clicked.connect(self.seek_requested.emit)
            else:
                lbl = ClickableLyricLabel(item, timestamp_ms=-1, parent=self.lyrics_container)

            lbl.setGraphicsEffect(None)
            lbl.setStyleSheet(
                "QLabel { color: rgba(255, 255, 255, 0.34); font-size: 21px; font-weight: 600; "
                "padding: 6px 16px; background: transparent; border-left: 4px solid transparent; border-radius: 10px; } "
                "QLabel:hover { color: rgba(255, 255, 255, 0.72); background: rgba(255, 255, 255, 0.04); }"
            )
            self.lyrics_layout.addWidget(lbl)
            self._lyrics_labels.append(lbl)

    def set_playback_state(self, is_playing: bool):
        self._is_playing = is_playing
        icon_name = "pause" if is_playing else "play"
        self.btn_play.setIcon(IconRenderer.get_icon(icon_name, 28, "#0E0E10"))
        self.btn_sing_play.setIcon(IconRenderer.get_icon(icon_name, 22, "#0E0E10"))
        self.vinyl_widget.set_playing(is_playing)
        if hasattr(self, "visualizer_np"):
            self.visualizer_np.set_playing(is_playing)
        if hasattr(self, "visualizer_vinyl"):
            self.visualizer_vinyl.set_playing(is_playing)

        if is_playing:
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()

    def set_position(self, current_ms: int, duration_ms: int):
        self._current_ms = current_ms
        self._duration_ms = duration_ms
        t_str = format_time_ms(duration_ms)
        e_str = format_time_ms(current_ms)

        self.lbl_total.setText(t_str)
        self.lbl_elapsed.setText(e_str)
        self.lbl_sing_total.setText(t_str)
        self.lbl_sing_elapsed.setText(e_str)

        if duration_ms > 0:
            self.vinyl_widget.set_progress(current_ms / float(duration_ms))
            pos = int((current_ms / float(duration_ms)) * 1000)
            self.seek_slider.set_position(current_ms, duration_ms)

            self.sing_seek_slider.blockSignals(True)
            self.sing_seek_slider.setValue(pos)
            self.sing_seek_slider.blockSignals(False)

        # Apple Music Sing sözlerini takip et
        self._sync_lyrics_to_position(current_ms)

    def _sync_lyrics_to_position(self, current_ms: int):
        if not (self._lyrics_mode and self._is_synced and self._lyrics_data and self._lyrics_labels):
            return

        new_idx = -1
        for i, (ts, _) in enumerate(self._lyrics_data):
            if current_ms >= ts:
                new_idx = i
            else:
                break

        if new_idx != self._active_lyrics_index and new_idx >= 0:
            if 0 <= self._active_lyrics_index < len(self._lyrics_labels):
                self._lyrics_labels[self._active_lyrics_index].setStyleSheet(
                    "QLabel { color: rgba(255, 255, 255, 0.34); font-size: 21px; font-weight: 600; "
                    "padding: 6px 16px; background: transparent; border-left: 4px solid transparent; border-radius: 10px; } "
                    "QLabel:hover { color: rgba(255, 255, 255, 0.72); background: rgba(255, 255, 255, 0.04); }"
                )

            self._active_lyrics_index = new_idx
            target = self._lyrics_labels[new_idx]
            target.setStyleSheet(
                f"color: #FFFFFF; font-size: 27px; font-weight: 800; background: rgba(255, 255, 255, 0.11); "
                f"border-left: 4px solid {self._accent_color.name()}; border-radius: 10px; padding: 8px 16px;"
            )
            vp_h = self.lyrics_scroll.viewport().height()
            center_y = target.y() + (target.height() // 2) - (vp_h // 2)
            sb = self.lyrics_scroll.verticalScrollBar()
            self._lyrics_scroll_target = max(0, min(sb.maximum(), center_y))
            self._lyrics_scroll_current = float(sb.value())
            if not self._lyrics_scroll_timer.isActive():
                self._lyrics_scroll_timer.start()

    def _do_lyrics_smooth_scroll(self):
        sb = self.lyrics_scroll.verticalScrollBar()
        diff = self._lyrics_scroll_target - self._lyrics_scroll_current
        if abs(diff) < 1.0:
            sb.setValue(int(self._lyrics_scroll_target))
            self._lyrics_scroll_timer.stop()
            return
        self._lyrics_scroll_current += diff * 0.18
        sb.setValue(int(round(self._lyrics_scroll_current)))

    def set_progress_bar_style(self, style: str):
        self.seek_slider.set_style_mode(style)

    def set_waveform_data(self, blob: Optional[bytes]):
        self.seek_slider.set_waveform_data(blob)

    def set_spectrum_levels(self, bands: list):
        if hasattr(self, "visualizer_np"):
            self.visualizer_np.set_spectrum_levels(bands)
        if hasattr(self, "visualizer_vinyl"):
            self.visualizer_vinyl.set_spectrum_levels(bands)

    def set_similar_songs(self, songs: List[dict]):
        while self.similar_layout.count():
            it = self.similar_layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not songs:
            self.similar_box.setVisible(False)
            return
        lbl = QLabel("Benzer:", self.similar_box)
        lbl.setStyleSheet("color: #A1A1AA; font-size: 11px; font-weight: 700; border: none; background: transparent;")
        self.similar_layout.addWidget(lbl)
        for s in songs[:4]:
            t_txt = s.get("title") or ""
            if len(t_txt) > 20:
                t_txt = t_txt[:19] + "…"
            btn = QPushButton(t_txt, self.similar_box)
            btn.setToolTip(f"{s.get('title', '')} — {s.get('artist', '')}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.08);
                    border: 1px solid rgba(255, 255, 255, 0.12);
                    border-radius: 12px;
                    color: #E4E4E7;
                    font-size: 11px;
                    font-weight: 600;
                    padding: 4px 10px;
                }
                QPushButton:hover {
                    background: rgba(255, 255, 255, 0.18);
                    color: #FFFFFF;
                }
            """)
            btn.clicked.connect(lambda _, song=s: self.similar_song_clicked.emit(song))
            self.similar_layout.addWidget(btn)
        self.similar_box.setVisible(True)

    def _on_slider_released(self):
        val = self.seek_slider.value()
        if self._duration_ms > 0:
            target_ms = int((val / 1000.0) * self._duration_ms)
            self.seek_requested.emit(target_ms)

    def _on_sing_slider_released(self):
        val = self.sing_seek_slider.value()
        if self._duration_ms > 0:
            target_ms = int((val / 1000.0) * self._duration_ms)
            self.seek_requested.emit(target_ms)

    def _on_breathe_tick(self):
        self._breathe_phase += 0.03
        self._scale = 1.0 + (math.sin(self._breathe_phase) * 0.015)
        self.lbl_cover.set_breathe_scale(self._scale)
        if hasattr(self, "visualizer_np"):
            self.visualizer_np.set_accent_color(self._accent_color)
        if hasattr(self, "visualizer_vinyl"):
            self.visualizer_vinyl.set_accent_color(self._accent_color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        h = self.height()

        # 1. Koyu Zemin
        painter.fillRect(0, 0, w, h, QColor("#0E0E10"))

        # 2. Bulanıklaştırılmış Kapak Arka Planı
        if self._bg_pixmap and not self._bg_pixmap.isNull():
            painter.save()
            painter.setOpacity(0.20)
            painter.drawPixmap(0, 0, w, h, self._bg_pixmap)
            painter.restore()

        # 3. Canlı Sıvı Arka Plan (Apple Music 4-Renkli Mesh Gradient)
        c_list = self._mesh_colors if len(self._mesh_colors) >= 4 else [
            self._accent_color, QColor("#6366F1"), QColor("#EC4899"), QColor("#14B8A6")
        ]
        ph = self._breathe_phase
        blobs = [
            (0.28 + math.sin(ph * 0.55) * 0.16, 0.30 + math.cos(ph * 0.45) * 0.14, 0.58, c_list[0], 68 if self._is_playing else 42),
            (0.72 + math.cos(ph * 0.48) * 0.15, 0.34 + math.sin(ph * 0.62) * 0.14, 0.56, c_list[1], 56 if self._is_playing else 35),
            (0.35 + math.cos(ph * 0.65) * 0.14, 0.72 + math.sin(ph * 0.50) * 0.12, 0.60, c_list[2], 52 if self._is_playing else 32),
            (0.68 + math.sin(ph * 0.42) * 0.16, 0.68 + math.cos(ph * 0.58) * 0.14, 0.62, c_list[3], 48 if self._is_playing else 28),
        ]
        base_dim = max(w, h)
        for bx, by, br, col, alpha in blobs:
            cx = w * bx
            cy = h * by
            rad = base_dim * br
            mgrad = QRadialGradient(cx, cy, rad)
            mgrad.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), alpha))
            mgrad.setColorAt(0.45, QColor(col.red(), col.green(), col.blue(), int(alpha * 0.35)))
            mgrad.setColorAt(1.0, QColor(14, 14, 16, 0))
            painter.fillRect(0, 0, w, h, QBrush(mgrad))

        # 4. Alt Karartma Gradyanı
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, QColor(14, 14, 16, 20))
        grad.setColorAt(0.6, QColor(14, 14, 16, 60))
        grad.setColorAt(1.0, QColor(14, 14, 16, 220))
        painter.fillRect(0, 0, w, h, QBrush(grad))
        painter.end()
