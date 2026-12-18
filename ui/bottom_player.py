"""
Pikap - Modern Alt Oynatıcı Çubuğu (Bottom Player Bar)
Apple Music & Spotify standartlarında 88 px yükseklik, büyük dolu daire oynat butonu,
tıklanabilir kapak (Tam Ekran Modu) ve araç kontrolleri.
"""

from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QPushButton,
    QAbstractButton, QFrame
)
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QPixmap, QPainterPath, QLinearGradient, QIcon
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize, QVariantAnimation, QEasingCurve

from ui.icons import IconRenderer
from tagger import crop_to_square, get_fallback_cover_pixmap
from ui.visualizer import SpectrumVisualizerWidget
from ui.waveform_slider import WaveformSeekBar


def format_time_ms(ms: int) -> str:
    if ms <= 0:
        return "0:00"
    total_sec = int(ms // 1000)
    m, s = divmod(total_sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


class _CrossfadeCoverButton(QPushButton):
    """Şarkı değişirken 220 ms yumuşak geçiş (crossfade) yapan kapak butonu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._old_pix: Optional[QPixmap] = None
        self._curr_pix: Optional[QPixmap] = None
        self._blend: float = 1.0
        self._hovered: bool = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(220)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_val)

    def _on_anim_val(self, val):
        self._blend = float(val)
        self.update()

    def set_cover_pixmap(self, pix: QPixmap, animate: bool = True):
        if animate and self._curr_pix is not None and not self._curr_pix.isNull():
            self._old_pix = self._curr_pix
            self._curr_pix = pix
            self._blend = 0.0
            self._anim.stop()
            self._anim.start()
        else:
            self._old_pix = None
            self._curr_pix = pix
            self._blend = 1.0
            self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(r, 8.0, 8.0)
        p.save()
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("#1B1B1F"))
        if self._old_pix and self._blend < 1.0:
            p.setOpacity(1.0 - self._blend)
            p.drawPixmap(0, 0, self.width(), self.height(), self._old_pix)
        if self._curr_pix:
            p.setOpacity(self._blend)
            p.drawPixmap(0, 0, self.width(), self.height(), self._curr_pix)
        p.restore()
        border_alpha = 110 if self._hovered else 32
        p.setPen(QPen(QColor(255, 255, 255, border_alpha), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 8.0, 8.0)
        p.end()


class ModernClickableSlider(QSlider):
    """Tıklandığı noktaya anında atlayan ve sürüklenebilen ince slider."""
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            w = self.width()
            if w > 0:
                pos = event.position().x()
                ratio = max(0.0, min(1.0, pos / float(w)))
                val = int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))
                self.setValue(val)
                self.sliderMoved.emit(val)
        super().mousePressEvent(event)


class BottomPlayerBar(QWidget):
    """Alt oynatıcı çubuğu."""

    play_pause_clicked = Signal()
    next_clicked = Signal()
    prev_clicked = Signal()
    shuffle_clicked = Signal()
    repeat_clicked = Signal()
    seek_requested = Signal(int)
    volume_changed = Signal(int)
    mute_clicked = Signal()

    cover_clicked = Signal()       # Çalan şarkı tam ekranını açmak için
    lyrics_clicked = Signal()      # Şarkı sözleri panelini aç
    queue_clicked = Signal()       # Sıradaki kuyruk panelini aç
    eq_clicked = Signal()          # 10-bant Ekolayzerı aç
    sleep_clicked = Signal()       # Uyku zamanlayıcısını aç
    mini_player_clicked = Signal() # Mini oynatıcıya geç
    speed_clicked = Signal()       # Çalma hızı (0.5x - 2.0x)
    ab_loop_clicked = Signal()     # A-B tekrar noktası
    audio_device_clicked = Signal() # Ses çıkış cihazı seçimi
    dj_studio_clicked = Signal()   # DJ Mix & Ton Stüdyosu
    private_session_clicked = Signal() # Gizli Dinleme Oturumu
    sleep_extend_clicked = Signal()    # Uyku +10 dk uzat
    sleep_cancel_clicked = Signal()    # Uyku zamanlayıcısını kapat

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bottomPlayerBar")
        self.setFixedHeight(96)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._duration_ms = 0
        self._is_seeking = False
        self._accent_color = QColor("#FF4D5E")
        self._theme_mode = "dark"
        self._is_playing = False
        self._last_song_id = None
        self._text_fade_anim = QVariantAnimation(self)
        self._text_fade_anim.setDuration(220)
        self._text_fade_anim.setStartValue(0.18)
        self._text_fade_anim.setEndValue(1.0)
        self._text_fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._text_fade_anim.valueChanged.connect(self._apply_text_opacity)

        self._build_ui()

    def _apply_text_opacity(self, alpha: float):
        a = max(0.0, min(1.0, float(alpha)))
        self.lbl_title.setStyleSheet(f"color: rgba(255, 255, 255, {a:.2f}); background: transparent;")
        self.lbl_artist.setStyleSheet(f"color: rgba(161, 161, 170, {a:.2f}); background: transparent;")

    def _build_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(28, 10, 28, 16)
        main_layout.setSpacing(16)

        # ---------------------------------------------------------
        # SOL: Kapak + Başlık / Sanatçı (Genişlik: ~260 px)
        # ---------------------------------------------------------
        left_widget = QWidget(self)
        left_widget.setFixedWidth(260)
        left_layout = QHBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)

        self.btn_cover = _CrossfadeCoverButton(left_widget)
        self.btn_cover.setObjectName("bottomCoverBtn")
        self.btn_cover.setFixedSize(52, 52)
        self.btn_cover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cover.setToolTip("Şu An Çalıyor Tam Ekranını Aç")
        self.btn_cover.clicked.connect(self.cover_clicked.emit)
        left_layout.addWidget(self.btn_cover)

        track_labels = QVBoxLayout()
        track_labels.setSpacing(2)
        track_labels.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title_row.setContentsMargins(0, 0, 0, 0)

        self.lbl_title = QLabel("Müzik seçilmedi", left_widget)
        self.lbl_title.setObjectName("bottomPlayerTitle")
        title_row.addWidget(self.lbl_title)

        self.lbl_badge = QLabel("LOSSLESS", left_widget)
        self.lbl_badge.setObjectName("audioQualityBadge")
        self.lbl_badge.setFixedHeight(16)
        self.lbl_badge.setStyleSheet("""
            QLabel#audioQualityBadge {
                background: rgba(255, 255, 255, 0.12);
                color: #FFFFFF;
                font-size: 8.5px;
                font-weight: 800;
                letter-spacing: 0.5px;
                padding: 1px 5px;
                border-radius: 4px;
                border: 1px solid rgba(255, 255, 255, 0.18);
            }
        """)
        self.lbl_badge.setVisible(False)
        title_row.addWidget(self.lbl_badge)
        title_row.addStretch()

        track_labels.addLayout(title_row)

        self.lbl_artist = QLabel("Pikap", left_widget)
        self.lbl_artist.setObjectName("bottomPlayerArtist")
        track_labels.addWidget(self.lbl_artist)

        left_layout.addLayout(track_labels)
        main_layout.addWidget(left_widget)

        # ---------------------------------------------------------
        # ORTA: Çalma Butonları ve İlerleme Çubuğu (Genişletilebilir)
        # ---------------------------------------------------------
        center_widget = QWidget(self)
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(6)
        center_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Butonlar Satırı
        btn_row = QHBoxLayout()
        btn_row.setSpacing(16)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Karıştır
        self.btn_shuffle = QPushButton(center_widget)
        self.btn_shuffle.setFixedSize(28, 28)
        self.btn_shuffle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_shuffle.setIcon(IconRenderer.get_icon("shuffle", 16, "#A1A1AA"))
        self.btn_shuffle.setStyleSheet("background: transparent; border: none;")
        self.btn_shuffle.clicked.connect(self.shuffle_clicked.emit)
        btn_row.addWidget(self.btn_shuffle)

        # Önceki
        self.btn_prev = QPushButton(center_widget)
        self.btn_prev.setFixedSize(32, 32)
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.setIcon(IconRenderer.get_icon("prev", 18, "#F5F5F7"))
        self.btn_prev.setStyleSheet("background: transparent; border: none;")
        self.btn_prev.clicked.connect(self.prev_clicked.emit)
        btn_row.addWidget(self.btn_prev)

        # OYNAT / DURAKLAT (Büyük Beyaz Daire)
        self.btn_play_pause = QPushButton(center_widget)
        self.btn_play_pause.setObjectName("mainPlayPauseBtn")
        self.btn_play_pause.setFixedSize(40, 40)
        self.btn_play_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_pause.setIcon(IconRenderer.get_icon("play", 18, "#0E0E10"))
        self.btn_play_pause.clicked.connect(self.play_pause_clicked.emit)
        btn_row.addWidget(self.btn_play_pause)

        # Sonraki
        self.btn_next = QPushButton(center_widget)
        self.btn_next.setFixedSize(32, 32)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setIcon(IconRenderer.get_icon("next", 18, "#F5F5F7"))
        self.btn_next.setStyleSheet("background: transparent; border: none;")
        self.btn_next.clicked.connect(self.next_clicked.emit)
        btn_row.addWidget(self.btn_next)

        # Tekrar
        self.btn_repeat = QPushButton(center_widget)
        self.btn_repeat.setFixedSize(28, 28)
        self.btn_repeat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_repeat.setIcon(IconRenderer.get_icon("repeat", 16, "#A1A1AA"))
        self.btn_repeat.setStyleSheet("background: transparent; border: none;")
        self.btn_repeat.clicked.connect(self.repeat_clicked.emit)
        btn_row.addWidget(self.btn_repeat)

        center_layout.addLayout(btn_row)

        # İlerleme Çubuğu Satırı
        seek_row = QHBoxLayout()
        seek_row.setSpacing(8)

        self.lbl_elapsed = QLabel("0:00", center_widget)
        self.lbl_elapsed.setObjectName("playerTimeLabel")
        self.lbl_elapsed.setFixedWidth(36)
        self.lbl_elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        seek_row.addWidget(self.lbl_elapsed)

        self.seek_slider = WaveformSeekBar(center_widget, bar_height=22)
        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        self.seek_slider.seek_requested.connect(self.seek_requested.emit)
        seek_row.addWidget(self.seek_slider)

        self.lbl_total = QLabel("0:00", center_widget)
        self.lbl_total.setObjectName("playerTimeLabel")
        self.lbl_total.setFixedWidth(36)
        self.lbl_total.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        seek_row.addWidget(self.lbl_total)

        center_layout.addLayout(seek_row)
        main_layout.addWidget(center_widget, stretch=1)

        # ---------------------------------------------------------
        # SAĞ: Sözler, Ekolayzer, Sıradaki, Uyku, Mini Oynatıcı, Spektrum, Ses
        # ---------------------------------------------------------
        right_widget = QWidget(self)
        right_widget.setMinimumWidth(465)
        right_layout = QHBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)
        right_layout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # Uyku Zamanlayıcısı Canlı Geri Sayım Hapı
        self.sleep_pill = QFrame(right_widget)
        self.sleep_pill.setStyleSheet(
            "QFrame { background: rgba(255, 77, 94, 0.14); border: 1px solid rgba(255, 77, 94, 0.36); border-radius: 11px; }"
        )
        sp_l = QHBoxLayout(self.sleep_pill)
        sp_l.setContentsMargins(7, 2, 5, 2)
        sp_l.setSpacing(4)
        self.lbl_sleep_cd = QLabel("00:00", self.sleep_pill)
        self.lbl_sleep_cd.setStyleSheet("color: #FFFFFF; font-size: 10.5px; font-weight: 700; background: transparent; border: none;")
        sp_l.addWidget(self.lbl_sleep_cd)
        btn_sp_ext = QPushButton("+10dk", self.sleep_pill)
        btn_sp_ext.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sp_ext.setStyleSheet("QPushButton { background: rgba(255,255,255,0.14); color: #FFFFFF; border: none; border-radius: 5px; font-size: 9.5px; font-weight: 700; padding: 2px 5px; }")
        btn_sp_ext.clicked.connect(self.sleep_extend_clicked.emit)
        sp_l.addWidget(btn_sp_ext)
        btn_sp_off = QPushButton("×", self.sleep_pill)
        btn_sp_off.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sp_off.setStyleSheet("QPushButton { background: transparent; color: #D4D4D8; border: none; font-size: 12px; font-weight: 700; padding: 0 3px; }")
        btn_sp_off.clicked.connect(self.sleep_cancel_clicked.emit)
        sp_l.addWidget(btn_sp_off)
        self.sleep_pill.hide()
        right_layout.addWidget(self.sleep_pill)

        # Gizli Dinleme Oturumu Rozeti
        self.btn_private = QPushButton("Gizli", right_widget)
        self.btn_private.setFixedHeight(24)
        self.btn_private.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_private.setToolTip("Gizli Dinleme Oturumu (İstatistiklere ve geçmişe kaydedilmez)")
        self.btn_private.setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); color: #A1A1AA; border: none; border-radius: 5px; font-size: 10px; font-weight: 700; padding: 0 6px; } QPushButton:hover { color: #FFFFFF; }")
        self.btn_private.clicked.connect(self.private_session_clicked.emit)
        right_layout.addWidget(self.btn_private)

        # Şarkı Sözleri
        self.btn_lyrics = QPushButton(right_widget)
        self.btn_lyrics.setFixedSize(30, 30)
        self.btn_lyrics.setToolTip("Şarkı Sözleri")
        self.btn_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lyrics.setIcon(IconRenderer.get_icon("lyrics", 16, "#A1A1AA"))
        self.btn_lyrics.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
        self.btn_lyrics.clicked.connect(self.lyrics_clicked.emit)
        right_layout.addWidget(self.btn_lyrics)

        # Ekolayzer
        self.btn_eq = QPushButton(right_widget)
        self.btn_eq.setFixedSize(30, 30)
        self.btn_eq.setToolTip("Ekolayzer (Ses Profili)")
        self.btn_eq.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eq.setIcon(IconRenderer.get_icon("equalizer", 16, "#A1A1AA"))
        self.btn_eq.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
        self.btn_eq.clicked.connect(self.eq_clicked.emit)
        right_layout.addWidget(self.btn_eq)

        # DJ Mix & Ton Stüdyosu
        self.btn_dj = QPushButton("DJ", right_widget)
        self.btn_dj.setFixedSize(28, 24)
        self.btn_dj.setToolTip("DJ Mix & Ton Stüdyosu (Punch, Tempo, Ambiyans)")
        self.btn_dj.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dj.setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); color: #A1A1AA; border: none; border-radius: 5px; font-size: 10px; font-weight: 800; } QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.14); }")
        self.btn_dj.clicked.connect(self.dj_studio_clicked.emit)
        right_layout.addWidget(self.btn_dj)

        # Sıradaki Kuyruk
        self.btn_queue = QPushButton(right_widget)
        self.btn_queue.setFixedSize(30, 30)
        self.btn_queue.setToolTip("Sıradaki Şarkılar")
        self.btn_queue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_queue.setIcon(IconRenderer.get_icon("queue", 16, "#A1A1AA"))
        self.btn_queue.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
        self.btn_queue.clicked.connect(self.queue_clicked.emit)
        right_layout.addWidget(self.btn_queue)

        # Uyku Zamanlayıcısı
        self.btn_sleep = QPushButton(right_widget)
        self.btn_sleep.setFixedSize(30, 30)
        self.btn_sleep.setToolTip("Uyku Zamanlayıcısı")
        self.btn_sleep.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sleep.setIcon(IconRenderer.get_icon("clock", 16, "#A1A1AA"))
        self.btn_sleep.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
        self.btn_sleep.clicked.connect(self.sleep_clicked.emit)
        right_layout.addWidget(self.btn_sleep)

        # Mini Oynatıcı
        self.btn_mini = QPushButton(right_widget)
        self.btn_mini.setFixedSize(30, 30)
        self.btn_mini.setToolTip("Yüzen Mini Oynatıcı (Ctrl+M)")
        self.btn_mini.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mini.setIcon(IconRenderer.get_icon("mini_player", 16, "#A1A1AA"))
        self.btn_mini.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
        self.btn_mini.clicked.connect(self.mini_player_clicked.emit)
        right_layout.addWidget(self.btn_mini)

        # Çalma Hızı (0.5x - 2.0x)
        self.btn_speed = QPushButton("1.0x", right_widget)
        self.btn_speed.setFixedSize(36, 24)
        self.btn_speed.setToolTip("Çalma Hızı (0.5x – 2.0x)")
        self.btn_speed.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_speed.setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); color: #A1A1AA; border: none; border-radius: 5px; font-size: 10.5px; font-weight: 700; } QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.12); }")
        self.btn_speed.clicked.connect(self.speed_clicked.emit)
        right_layout.addWidget(self.btn_speed)

        # A-B Tekrarı
        self.btn_ab = QPushButton("A-B", right_widget)
        self.btn_ab.setFixedSize(32, 24)
        self.btn_ab.setToolTip("A-B Tekrar Noktası (A koy -> B koy -> Temizle)")
        self.btn_ab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ab.setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); color: #A1A1AA; border: none; border-radius: 5px; font-size: 10px; font-weight: 700; } QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.12); }")
        self.btn_ab.clicked.connect(self.ab_loop_clicked.emit)
        right_layout.addWidget(self.btn_ab)

        # Canlı Spektrum Analizörü
        self.visualizer = SpectrumVisualizerWidget(bar_count=14, parent=right_widget)
        self.visualizer.setFixedSize(56, 26)
        self.visualizer.setToolTip("Canlı Frekans Spektrumu")
        right_layout.addWidget(self.visualizer)

        # Ses İkonu (Sol tık: Sessize al, Sağ tık: Ses çıkış cihazı seç)
        self.btn_volume = QPushButton(right_widget)
        self.btn_volume.setFixedSize(28, 28)
        self.btn_volume.setToolTip("Ses (Sağ tık: Çıkış Cihazı Seç)")
        self.btn_volume.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_volume.setIcon(IconRenderer.get_icon("volume", 16, "#A1A1AA"))
        self.btn_volume.setStyleSheet("background: transparent; border: none;")
        self.btn_volume.clicked.connect(self.mute_clicked.emit)
        self.btn_volume.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_volume.customContextMenuRequested.connect(lambda _: self.audio_device_clicked.emit())
        right_layout.addWidget(self.btn_volume)

        # Ses Slider'ı
        self.vol_slider = ModernClickableSlider(Qt.Orientation.Horizontal, right_widget)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(70)
        self.vol_slider.setFixedWidth(75)
        self.vol_slider.valueChanged.connect(self.volume_changed.emit)
        right_layout.addWidget(self.vol_slider)

        main_layout.addWidget(right_widget)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        # Yüzen Cam Alt Oynatıcı (Floating Glass Bar)
        dock_rect = QRectF(10.0, 2.0, max(40.0, w - 20.0), max(40.0, h - 10.0))

        # Yumuşak alt gölge halesi
        painter.setPen(Qt.PenStyle.NoPen)
        for pad, dy, alpha in ((4.0, 3.0, 24), (2.0, 2.0, 42)):
            painter.setBrush(QBrush(QColor(0, 0, 0, alpha)))
            painter.drawRoundedRect(dock_rect.adjusted(-pad, dy, pad, pad + dy), 18.0, 18.0)

        clip = QPainterPath()
        clip.addRoundedRect(dock_rect, 16.0, 16.0)
        painter.save()
        painter.setClipPath(clip)

        # Yarı saydam koyu cam zemin
        painter.fillRect(dock_rect, QColor(20, 20, 24, 236))

        # Vurgu rengi üst yansıması
        c = self._accent_color
        grad = QLinearGradient(dock_rect.left(), dock_rect.top(), dock_rect.left(), dock_rect.bottom())
        grad.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), 36))
        grad.setColorAt(0.65, QColor(c.red(), c.green(), c.blue(), 12))
        grad.setColorAt(1.0, QColor(14, 14, 16, 8))
        painter.fillRect(dock_rect, QBrush(grad))
        painter.restore()

        # İnce 1px cam kenarlık
        painter.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(dock_rect, 16.0, 16.0)
        painter.end()

    def set_spectrum_levels(self, bands: list):
        if hasattr(self, "visualizer"):
            self.visualizer.set_spectrum_levels(bands)

    def set_eq_active(self, active: bool):
        self._eq_is_active = bool(active)
        col = self._accent_color.name() if self._eq_is_active else "#A1A1AA"
        bg = "rgba(255,255,255,0.10)" if self._eq_is_active else "transparent"
        self.btn_eq.setIcon(IconRenderer.get_icon("equalizer", 16, col))
        self.btn_eq.setStyleSheet(f"background: {bg}; border: none; border-radius: 6px;")

    def set_private_session_ui(self, enabled: bool):
        acc = self._accent_color.name()
        if enabled:
            self.btn_private.setStyleSheet(
                f"QPushButton {{ background: rgba({self._accent_color.red()}, {self._accent_color.green()}, {self._accent_color.blue()}, 0.22); "
                f"color: #FFFFFF; border: 1px solid {acc}; border-radius: 5px; font-size: 10px; font-weight: 800; padding: 0 7px; }}"
            )
        else:
            self.btn_private.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.06); color: #A1A1AA; border: none; "
                "border-radius: 5px; font-size: 10px; font-weight: 700; padding: 0 6px; } QPushButton:hover { color: #FFFFFF; }"
            )

    def set_sleep_countdown(self, seconds_left: int):
        if seconds_left > 0:
            m, s = divmod(int(seconds_left), 60)
            self.lbl_sleep_cd.setText(f"{m:02d}:{s:02d}")
            self.sleep_pill.show()
        else:
            self.sleep_pill.hide()

    def set_theme_mode(self, theme: str):
        is_light = (theme == "light")
        self._theme_mode = "light" if is_light else "dark"
        title_col = "#1C1C1E" if is_light else "#F5F5F7"
        artist_col = "#636366" if is_light else "#A1A1AA"
        self.lbl_title.setStyleSheet(f"color: {title_col}; background: transparent;")
        self.lbl_artist.setStyleSheet(f"color: {artist_col}; background: transparent;")
        if hasattr(self, "btn_prev"):
            self.btn_prev.setIcon(IconRenderer.get_icon("prev", 18, title_col))
        if hasattr(self, "btn_next"):
            self.btn_next.setIcon(IconRenderer.get_icon("next", 18, title_col))
        self.update()

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        hex_color = color.name()
        self.seek_slider.set_accent_color(color)
        if hasattr(self, "vol_slider"):
            self.vol_slider.set_accent_color(color)
        # Oynat butonunu vurgu rengiyle donat
        self.btn_play_pause.setStyleSheet(f"""
            QPushButton#mainPlayPauseBtn {{
                background-color: {hex_color};
                border: none;
                border-radius: 20px;
            }}
            QPushButton#mainPlayPauseBtn:hover {{
                background-color: {hex_color};
                padding: 1px;
            }}
        """)
        if hasattr(self, "visualizer"):
            self.visualizer.set_accent_color(color)
        if getattr(self, "_eq_is_active", False):
            self.btn_eq.setIcon(IconRenderer.get_icon("equalizer", 16, hex_color))
        self.update()

    def retranslate_ui(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.btn_cover.setToolTip("Open Now Playing" if is_en else "Şu An Çalıyor Tam Ekranını Aç")
        self.btn_lyrics.setToolTip("Lyrics" if is_en else "Şarkı Sözleri")
        self.btn_eq.setToolTip("Equalizer (Sound Profile)" if is_en else "Ekolayzer (Ses Profili)")
        self.btn_queue.setToolTip("Queue" if is_en else "Sıradaki Şarkılar")
        self.btn_sleep.setToolTip("Sleep Timer" if is_en else "Uyku Zamanlayıcısı")
        self.btn_mini.setToolTip("Floating Mini Player (Ctrl+M)" if is_en else "Yüzen Mini Oynatıcı (Ctrl+M)")
        self.btn_speed.setToolTip("Playback Speed (0.5x – 2.0x)" if is_en else "Çalma Hızı (0.5x – 2.0x)")
        self.btn_ab.setToolTip("A-B Loop (Set A -> Set B -> Clear)" if is_en else "A-B Tekrar Noktası (A koy -> B koy -> Temizle)")
        self.visualizer.setToolTip("Live Frequency Spectrum" if is_en else "Canlı Frekans Spektrumu")
        self.btn_volume.setToolTip("Volume (Right-click: Output Device)" if is_en else "Ses (Sağ tık: Çıkış Cihazı Seç)")
        if self.lbl_title.text() in ("Müzik seçilmedi", "No song selected"):
            self.lbl_title.setText("No song selected" if is_en else "Müzik seçilmedi")

    def update_track_info(self, song: Optional[dict]):
        from i18n import get_language
        is_en = (get_language() == "en")
        if not song:
            self._last_song_id = None
            self.lbl_title.setText("No song selected" if is_en else "Müzik seçilmedi")
            self.lbl_title.setToolTip("")
            self.lbl_badge.setVisible(False)
            self.lbl_artist.setText("Pikap")
            self.lbl_artist.setToolTip("")
            fb = get_fallback_cover_pixmap("Pikap", "", 52)
            self.btn_cover.set_cover_pixmap(fb, animate=False)
            self.lbl_elapsed.setText("0:00")
            self.lbl_total.setText("0:00")
            self.seek_slider.setValue(0)
            return

        sid = song.get("id")
        changed = (sid is not None and sid != self._last_song_id)
        self._last_song_id = sid

        title = song.get("title") or "Bilinmeyen Başlık"
        artist = song.get("artist") or "Bilinmeyen sanatçı"

        # Ses Kalitesi / Format Rozeti
        fp = (song.get("file_path") or "").lower()
        if fp.endswith((".flac", ".wav", ".alac", ".aiff")):
            self.lbl_badge.setText("LOSSLESS")
            self.lbl_badge.setStyleSheet("QLabel#audioQualityBadge { background: rgba(255, 255, 255, 0.16); color: #FFFFFF; font-size: 8px; font-weight: 800; padding: 1px 4px; border-radius: 4px; border: 1px solid rgba(255, 255, 255, 0.25); }")
            self.lbl_badge.setVisible(True)
        elif fp.endswith((".m4a", ".aac")):
            self.lbl_badge.setText("AAC")
            self.lbl_badge.setStyleSheet("QLabel#audioQualityBadge { background: rgba(255, 255, 255, 0.08); color: #D1D1D6; font-size: 8px; font-weight: 700; padding: 1px 4px; border-radius: 4px; border: 1px solid rgba(255, 255, 255, 0.10); }")
            self.lbl_badge.setVisible(True)
        elif fp.endswith((".mp3", ".ogg")):
            self.lbl_badge.setText("320 KBPS")
            self.lbl_badge.setStyleSheet("QLabel#audioQualityBadge { background: rgba(255, 255, 255, 0.08); color: #A1A1AA; font-size: 8px; font-weight: 700; padding: 1px 4px; border-radius: 4px; border: 1px solid rgba(255, 255, 255, 0.08); }")
            self.lbl_badge.setVisible(True)
        else:
            self.lbl_badge.setVisible(False)

        # Tam başlığı tooltip olarak ata
        self.lbl_title.setToolTip(title)
        self.lbl_artist.setToolTip(artist)

        # Taşan metinleri elide et
        max_title_w = 140 if self.lbl_badge.isVisible() else 185
        fm_title = self.lbl_title.fontMetrics()
        self.lbl_title.setText(fm_title.elidedText(title, Qt.TextElideMode.ElideRight, max_title_w))

        fm_artist = self.lbl_artist.fontMetrics()
        self.lbl_artist.setText(fm_artist.elidedText(artist, Qt.TextElideMode.ElideRight, 185))

        cover_path = song.get("cover_path")
        if cover_path:
            pix = QPixmap(cover_path)
            if not pix.isNull():
                sq = crop_to_square(pix, 52, trim_border_percent=0.03)
                self.btn_cover.set_cover_pixmap(sq, animate=changed)
            else:
                fb = get_fallback_cover_pixmap(title, artist, 52)
                self.btn_cover.set_cover_pixmap(fb, animate=changed)
        else:
            fb = get_fallback_cover_pixmap(title, artist, 52)
            self.btn_cover.set_cover_pixmap(fb, animate=changed)

        if changed:
            self._text_fade_anim.stop()
            self._text_fade_anim.start()

    def set_playback_state(self, is_playing: bool):
        self._is_playing = is_playing
        icon_name = "pause" if is_playing else "play"
        self.btn_play_pause.setIcon(IconRenderer.get_icon(icon_name, 18, "#0E0E10"))
        if hasattr(self, "visualizer"):
            self.visualizer.set_playing(is_playing)

    def set_position(self, current_ms: int, duration_ms: int):
        self._duration_ms = duration_ms
        self.lbl_total.setText(format_time_ms(duration_ms))
        self.seek_slider.set_position(current_ms, duration_ms)

        if not self._is_seeking:
            self.lbl_elapsed.setText(format_time_ms(current_ms))

    def set_progress_bar_style(self, style: str):
        self.seek_slider.set_style_mode(style)

    def set_waveform_data(self, blob: Optional[bytes]):
        self.seek_slider.set_waveform_data(blob)

    def set_volume(self, volume: int):
        self.vol_slider.blockSignals(True)
        self.vol_slider.setValue(volume)
        self.vol_slider.blockSignals(False)

    def set_muted(self, is_muted: bool):
        icon_name = "volume_mute" if is_muted else "volume"
        self.btn_volume.setIcon(IconRenderer.get_icon(icon_name, 16, "#A1A1AA"))

    def set_shuffle(self, is_shuffle: bool):
        color = self._accent_color.name() if is_shuffle else "#A1A1AA"
        self.btn_shuffle.setIcon(IconRenderer.get_icon("shuffle", 16, color))

    def set_repeat(self, mode: str):
        if mode == "one":
            self.btn_repeat.setIcon(IconRenderer.get_icon("repeat_one", 16, self._accent_color.name()))
        elif mode == "all":
            self.btn_repeat.setIcon(IconRenderer.get_icon("repeat", 16, self._accent_color.name()))
        else:
            self.btn_repeat.setIcon(IconRenderer.get_icon("repeat", 16, "#A1A1AA"))

    def _on_seek_pressed(self):
        self._is_seeking = True

    def _on_seek_moved(self, value: int):
        if self._duration_ms > 0:
            current_ms = int((value / 1000.0) * self._duration_ms)
            self.lbl_elapsed.setText(format_time_ms(current_ms))

    def _on_seek_released(self):
        self._is_seeking = False

    def set_playback_rate_ui(self, rate: float):
        self.btn_speed.setText(f"{rate:.2g}x")
        active = abs(rate - 1.0) > 0.01
        col = self._accent_color.name() if active else "#A1A1AA"
        self.btn_speed.setStyleSheet(
            f"QPushButton {{ background: rgba(255,255,255,0.08); color: {col}; border: none; border-radius: 5px; font-size: 10.5px; font-weight: 700; }}"
            "QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.14); }"
        )

    def set_ab_loop_ui(self, a_ms, b_ms):
        if a_ms is not None and b_ms is not None:
            self.btn_ab.setText("A-B")
            col = self._accent_color.name()
            bg = "rgba(255, 77, 94, 0.22)"
        elif a_ms is not None:
            self.btn_ab.setText("A-?")
            col = "#F59E0B"
            bg = "rgba(245, 158, 11, 0.20)"
        else:
            self.btn_ab.setText("A-B")
            col = "#A1A1AA"
            bg = "rgba(255,255,255,0.06)"
        self.btn_ab.setStyleSheet(
            f"QPushButton {{ background: {bg}; color: {col}; border: none; border-radius: 5px; font-size: 10px; font-weight: 700; }}"
            "QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.14); }"
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        # Yüzen Cam (Floating Glass Dock) geometri: kenarlardan 10px, alttan 8px içeride, 16px köşe
        dock_rect = QRectF(10.0, 2.0, max(20.0, w - 20.0), max(20.0, h - 10.0))

        is_light = (getattr(self, "_theme_mode", "dark") == "light")
        # Alt yumuşak ortam gölgesi
        shadow_path = QPainterPath()
        shadow_path.addRoundedRect(dock_rect.adjusted(-1, 2, 1, 3), 17.0, 17.0)
        painter.fillPath(shadow_path, QColor(0, 0, 0, 28 if is_light else 95))

        dock_path = QPainterPath()
        dock_path.addRoundedRect(dock_rect, 16.0, 16.0)

        # Yarı saydam cam zemin
        painter.fillPath(dock_path, QColor(255, 255, 255, 238) if is_light else QColor(20, 20, 24, 232))

        # Sol taraftan yayılan kapak vurgu rengi cam parıltısı
        grad = QLinearGradient(dock_rect.left(), dock_rect.top(), dock_rect.left() + dock_rect.width() * 0.55, dock_rect.bottom())
        c1 = QColor(self._accent_color)
        c1.setAlpha(24 if is_light else 38)
        c2 = QColor(self._accent_color)
        c2.setAlpha(6 if is_light else 10)
        grad.setColorAt(0.0, c1)
        grad.setColorAt(0.5, c2)
        grad.setColorAt(1.0, QColor(255, 255, 255, 0) if is_light else QColor(20, 20, 24, 0))
        painter.fillPath(dock_path, QBrush(grad))

        # İnce cam çerçevesi
        painter.setPen(QPen(QColor(0, 0, 0, 22) if is_light else QColor(255, 255, 255, 26), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(dock_rect, 16.0, 16.0)
        painter.end()
