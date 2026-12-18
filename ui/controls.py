"""
Pikap - Alt Oynatıcı Kontrol Çubuğu
Tıklanıp sürüklenebilen ince ilerleme ve ses çubukları, vektörel çizilmiş butonlar.
"""

from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QPushButton,
    QAbstractButton, QStyle, QStyleOptionSlider, QSizePolicy
)
from PySide6.QtGui import (
    QPainter, QColor, QFont, QPen, QBrush, QPixmap,
    QPainterPath, QPolygonF
)
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize


def format_time_ms(ms: int) -> str:
    """Milisaniyeyi 'DD:SS' formatına dönüştürür."""
    if ms <= 0:
        return "00:00"
    total_sec = int(ms // 1000)
    m, s = divmod(total_sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class ClickableSlider(QSlider):
    """
    Tıklandığı yere doğrudan atlayan (seek) ve sürüklenebilen özel slider.
    """
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            width = self.width()
            if width > 0:
                pos = event.position().x()
                ratio = max(0.0, min(1.0, pos / float(width)))
                val = int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))
                self.setValue(val)
                self.sliderMoved.emit(val)
        super().mousePressEvent(event)


class VectorIconButton(QAbstractButton):
    """
    Emojiler yerine QPainter ile piksel hassasiyetinde çizilen,
    özel geometrik simgelere sahip kontrol butonu.
    """
    def __init__(self, icon_type: str, size: int = 34, parent=None):
        super().__init__(parent)
        self.icon_type = icon_type  # 'play', 'pause', 'next', 'prev', 'shuffle', 'repeat', 'volume'
        self.btn_size = size
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        # Durumlar
        self.is_active_indicator: bool = False
        self.repeat_badge: Optional[str] = None  # None, 'all', 'one'

    def sizeHint(self) -> QSize:
        return QSize(self.btn_size, self.btn_size)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        is_hover = self.underMouse()
        is_down = self.isDown()
        w = float(self.width())
        h = float(self.height())
        cx = w / 2.0
        cy = h / 2.0

        # Renkler
        accent_color = QColor("#c85a32")       # Terracotta
        cream_color = QColor("#f3eee8")        # Sıcak krem
        muted_color = QColor("#998d80")        # Pasif krem-gri
        hover_bg = QColor(255, 255, 255, 14)

        if self.icon_type in ("play", "pause"):
            # Büyük dairesel ana buton
            bg = accent_color if not is_hover else QColor("#d9683e")
            if is_down:
                bg = QColor("#b24e28")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bg))
            painter.drawEllipse(QRectF(1, 1, w - 2, h - 2))

            painter.setBrush(QBrush(cream_color))
            if self.icon_type == "play":
                # Oynat üçgeni
                tri = QPolygonF([
                    QPointF(cx - 3.5, cy - 6.5),
                    QPointF(cx + 6.0, cy),
                    QPointF(cx - 3.5, cy + 6.5)
                ])
                painter.drawPolygon(tri)
            else:
                # Duraklat çubukları
                painter.drawRoundedRect(QRectF(cx - 5.0, cy - 6.5, 3.2, 13.0), 1.0, 1.0)
                painter.drawRoundedRect(QRectF(cx + 1.8, cy - 6.5, 3.2, 13.0), 1.0, 1.0)

        else:
            # Standart ikincil butonlar
            if is_hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(hover_bg))
                painter.drawRoundedRect(QRectF(0, 0, w, h), 4, 4)

            icon_color = cream_color if is_hover else muted_color
            if self.is_active_indicator:
                icon_color = accent_color

            painter.setPen(QPen(icon_color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(QBrush(icon_color))

            if self.icon_type == "next":
                # Şarkı atla: Üçgen + Çizgi
                tri = QPolygonF([
                    QPointF(cx - 4.5, cy - 5.5),
                    QPointF(cx + 2.5, cy),
                    QPointF(cx - 4.5, cy + 5.5)
                ])
                painter.drawPolygon(tri)
                painter.drawLine(QPointF(cx + 4.5, cy - 5.5), QPointF(cx + 4.5, cy + 5.5))

            elif self.icon_type == "prev":
                # Önceki şarkı: Çizgi + Üçgen
                painter.drawLine(QPointF(cx - 4.5, cy - 5.5), QPointF(cx - 4.5, cy + 5.5))
                tri = QPolygonF([
                    QPointF(cx + 4.5, cy - 5.5),
                    QPointF(cx - 2.5, cy),
                    QPointF(cx + 4.5, cy + 5.5)
                ])
                painter.drawPolygon(tri)

            elif self.icon_type == "shuffle":
                # Karıştır: İki çapraz ok
                painter.setBrush(Qt.BrushStyle.NoBrush)
                p1 = QPainterPath()
                p1.moveTo(cx - 6, cy - 4)
                p1.cubicTo(cx - 1, cy - 4, cx + 1, cy + 4, cx + 6, cy + 4)
                painter.drawPath(p1)

                p2 = QPainterPath()
                p2.moveTo(cx - 6, cy + 4)
                p2.cubicTo(cx - 1, cy + 4, cx + 1, cy - 4, cx + 6, cy - 4)
                painter.drawPath(p2)

                # Üst ok ucu
                painter.drawLine(QPointF(cx + 3.5, cy - 4), QPointF(cx + 6, cy - 4))
                painter.drawLine(QPointF(cx + 4.5, cy - 6), QPointF(cx + 6, cy - 4))

                # Aktifse altta küçük nokta
                if self.is_active_indicator:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(accent_color))
                    painter.drawEllipse(QPointF(cx, h - 3.5), 1.5, 1.5)

            elif self.icon_type == "repeat":
                # Tekrar: Dairesel ok döngüsü
                painter.setBrush(Qt.BrushStyle.NoBrush)
                path = QPainterPath()
                path.moveTo(cx + 5, cy - 4)
                path.arcTo(QRectF(cx - 6, cy - 6, 12, 12), 45, 270)
                painter.drawPath(path)

                # Ok başı
                painter.drawLine(QPointF(cx + 5, cy - 4), QPointF(cx + 2, cy - 6.5))
                painter.drawLine(QPointF(cx + 5, cy - 4), QPointF(cx + 5, cy - 1))

                # Tek şarkı modu ise rozet ("1")
                if self.repeat_badge == "one":
                    painter.setPen(accent_color)
                    font = QFont("Segoe UI", 7, QFont.Weight.Bold)
                    painter.setFont(font)
                    painter.drawText(QRectF(cx - 4, cy - 5, 8, 10), Qt.AlignmentFlag.AlignCenter, "1")
                elif self.is_active_indicator:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(accent_color))
                    painter.drawEllipse(QPointF(cx, h - 3.5), 1.5, 1.5)

            elif self.icon_type == "volume":
                # Hoparlör ve ses dalgası
                painter.setBrush(QBrush(icon_color))
                spk = QPolygonF([
                    QPointF(cx - 6, cy - 2.5),
                    QPointF(cx - 3.5, cy - 2.5),
                    QPointF(cx - 0.5, cy - 5.5),
                    QPointF(cx - 0.5, cy + 5.5),
                    QPointF(cx - 3.5, cy + 2.5),
                    QPointF(cx - 6, cy + 2.5)
                ])
                painter.drawPolygon(spk)

                painter.setBrush(Qt.BrushStyle.NoBrush)
                if not self.is_active_indicator:  # Muted değilse ses dalgaları
                    # Küçük dalga
                    painter.drawArc(QRectF(cx - 2, cy - 3.5, 5, 7), -60 * 16, 120 * 16)
                    # Büyük dalga
                    painter.drawArc(QRectF(cx - 1, cy - 6, 8, 12), -60 * 16, 120 * 16)
                else:
                    # Sessiz (X işareti)
                    painter.setPen(QPen(accent_color, 1.5))
                    painter.drawLine(QPointF(cx + 1.5, cy - 3), QPointF(cx + 6, cy + 3))
                    painter.drawLine(QPointF(cx + 6, cy - 3), QPointF(cx + 1.5, cy + 3))


class PlayerControlBar(QWidget):
    """
    Ekranın altında sabit duran, sade ve zarif oynatıcı çubuğu.
    """
    play_pause_clicked = Signal()
    next_clicked = Signal()
    prev_clicked = Signal()
    shuffle_clicked = Signal()
    repeat_clicked = Signal()
    seek_requested = Signal(int)       # Milisaniye
    volume_changed = Signal(int)       # 0 - 100
    mute_clicked = Signal()

    # Yeni Vintage ve Sistem Kontrolleri
    crackle_clicked = Signal()
    rpm_clicked = Signal()
    sleep_clicked = Signal()
    lyrics_clicked = Signal()
    mini_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("playerControlBar")
        self.setFixedHeight(84)

        self._duration_ms: int = 0
        self._is_user_seeking: bool = False

        self._build_ui()

    def _build_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(18, 8, 20, 8)
        main_layout.setSpacing(16)

        # ---------------------------------------------------------
        # SOL: Küçük Çalan Şarkı Bilgisi (Mini Preview)
        # ---------------------------------------------------------
        self.mini_info_widget = QWidget(self)
        self.mini_info_widget.setFixedWidth(240)
        mini_layout = QHBoxLayout(self.mini_info_widget)
        mini_layout.setContentsMargins(0, 0, 0, 0)
        mini_layout.setSpacing(10)

        self.mini_cover = QLabel(self)
        self.mini_cover.setFixedSize(44, 44)
        self.mini_cover.setObjectName("miniCover")
        mini_layout.addWidget(self.mini_cover)

        labels_layout = QVBoxLayout()
        labels_layout.setContentsMargins(0, 2, 0, 2)
        labels_layout.setSpacing(2)

        self.mini_title = QLabel("Müzik seçilmedi", self)
        self.mini_title.setObjectName("miniTitle")
        labels_layout.addWidget(self.mini_title)

        self.mini_artist = QLabel("Pikap", self)
        self.mini_artist.setObjectName("miniArtist")
        labels_layout.addWidget(self.mini_artist)

        mini_layout.addLayout(labels_layout)
        main_layout.addWidget(self.mini_info_widget)

        # ---------------------------------------------------------
        # ORTA: Çalma Butonları ve İlerleme Çubuğu
        # ---------------------------------------------------------
        center_widget = QWidget(self)
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(4)
        center_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Üst Satır: Butonlar
        buttons_row = QHBoxLayout()
        buttons_row.setContentsMargins(0, 0, 0, 0)
        buttons_row.setSpacing(14)
        buttons_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_shuffle = VectorIconButton("shuffle", 30, self)
        self.btn_shuffle.clicked.connect(self.shuffle_clicked.emit)
        buttons_row.addWidget(self.btn_shuffle)

        self.btn_prev = VectorIconButton("prev", 32, self)
        self.btn_prev.clicked.connect(self.prev_clicked.emit)
        buttons_row.addWidget(self.btn_prev)

        self.btn_play_pause = VectorIconButton("play", 40, self)
        self.btn_play_pause.clicked.connect(self.play_pause_clicked.emit)
        buttons_row.addWidget(self.btn_play_pause)

        self.btn_next = VectorIconButton("next", 32, self)
        self.btn_next.clicked.connect(self.next_clicked.emit)
        buttons_row.addWidget(self.btn_next)

        self.btn_repeat = VectorIconButton("repeat", 30, self)
        self.btn_repeat.clicked.connect(self.repeat_clicked.emit)
        buttons_row.addWidget(self.btn_repeat)

        center_layout.addLayout(buttons_row)

        # Alt Satır: Geçen Süre - İlerleme Slider - Toplam Süre
        seek_row = QHBoxLayout()
        seek_row.setContentsMargins(0, 0, 0, 0)
        seek_row.setSpacing(8)

        self.lbl_elapsed = QLabel("00:00", self)
        self.lbl_elapsed.setObjectName("timeLabel")
        self.lbl_elapsed.setFixedWidth(40)
        self.lbl_elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        seek_row.addWidget(self.lbl_elapsed)

        self.seek_slider = ClickableSlider(Qt.Orientation.Horizontal, self)
        self.seek_slider.setObjectName("seekSlider")
        self.seek_slider.setRange(0, 1000)
        self.seek_slider.setValue(0)
        self.seek_slider.sliderPressed.connect(self._on_seek_pressed)
        self.seek_slider.sliderReleased.connect(self._on_seek_released)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        seek_row.addWidget(self.seek_slider)

        self.lbl_total = QLabel("00:00", self)
        self.lbl_total.setObjectName("timeLabel")
        self.lbl_total.setFixedWidth(40)
        self.lbl_total.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        seek_row.addWidget(self.lbl_total)

        center_layout.addLayout(seek_row)
        main_layout.addWidget(center_widget, stretch=1)

        # ---------------------------------------------------------
        # SAĞ: Ses ve Vintage / Sistem Araçları
        # ---------------------------------------------------------
        right_widget = QWidget(self)
        right_widget.setFixedWidth(330)
        right_layout = QHBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        right_layout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # Çıtırtı Butonu
        self.btn_crackle = QPushButton("Çıtırtı", self)
        self.btn_crackle.setObjectName("toolChipBtn")
        self.btn_crackle.setToolTip("Vinil Yüzey Çıtırtısı Efekti")
        self.btn_crackle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_crackle.clicked.connect(self.crackle_clicked.emit)
        right_layout.addWidget(self.btn_crackle)

        # RPM Butonu
        self.btn_rpm = QPushButton("33 RPM", self)
        self.btn_rpm.setObjectName("toolChipBtn")
        self.btn_rpm.setToolTip("Devir Hızı: 33 ⅓ veya 45 RPM")
        self.btn_rpm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rpm.clicked.connect(self.rpm_clicked.emit)
        right_layout.addWidget(self.btn_rpm)

        # Uyku Zamanlayıcı Butonu
        self.btn_sleep = QPushButton("⏰", self)
        self.btn_sleep.setObjectName("toolChipBtn")
        self.btn_sleep.setToolTip("Uyku Zamanlayıcısı")
        self.btn_sleep.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sleep.clicked.connect(self.sleep_clicked.emit)
        right_layout.addWidget(self.btn_sleep)

        # Sözler Butonu
        self.btn_lyrics = QPushButton("Sözler", self)
        self.btn_lyrics.setObjectName("toolChipBtn")
        self.btn_lyrics.setToolTip("Şarkı Sözleri Paneli")
        self.btn_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lyrics.clicked.connect(self.lyrics_clicked.emit)
        right_layout.addWidget(self.btn_lyrics)

        # Mini Oynatıcı Butonu
        self.btn_mini = QPushButton("⤢", self)
        self.btn_mini.setObjectName("toolChipBtn")
        self.btn_mini.setToolTip("Kompakt Mini Oynatıcı Modu")
        self.btn_mini.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mini.clicked.connect(self.mini_clicked.emit)
        right_layout.addWidget(self.btn_mini)

        # Ses Kontrolleri
        self.btn_volume = VectorIconButton("volume", 28, self)
        self.btn_volume.clicked.connect(self.mute_clicked.emit)
        right_layout.addWidget(self.btn_volume)

        self.vol_slider = ClickableSlider(Qt.Orientation.Horizontal, self)
        self.vol_slider.setObjectName("volumeSlider")
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(70)
        self.vol_slider.setFixedWidth(70)
        self.vol_slider.valueChanged.connect(self.volume_changed.emit)
        right_layout.addWidget(self.vol_slider)

        main_layout.addWidget(right_widget)

    def set_crackle_active(self, active: bool):
        self.btn_crackle.setObjectName("toolChipBtnActive" if active else "toolChipBtn")
        self.btn_crackle.style().unpolish(self.btn_crackle)
        self.btn_crackle.style().polish(self.btn_crackle)

    def set_rpm_label(self, label: str):
        self.btn_rpm.setText(label)

    def set_sleep_timer_label(self, label: str):
        self.btn_sleep.setText(label)

    def set_lyrics_active(self, active: bool):
        self.btn_lyrics.setObjectName("toolChipBtnActive" if active else "toolChipBtn")
        self.btn_lyrics.style().unpolish(self.btn_lyrics)
        self.btn_lyrics.style().polish(self.btn_lyrics)

    # -------------------------------------------------------------
    # Seek Olayları
    # -------------------------------------------------------------

    def _on_seek_pressed(self):
        self._is_user_seeking = True

    def _on_seek_moved(self, value: int):
        if self._duration_ms > 0:
            current_ms = int((value / 1000.0) * self._duration_ms)
            self.lbl_elapsed.setText(format_time_ms(current_ms))

    def _on_seek_released(self):
        self._is_user_seeking = False
        val = self.seek_slider.value()
        if self._duration_ms > 0:
            target_ms = int((val / 1000.0) * self._duration_ms)
            self.seek_requested.emit(target_ms)

    # -------------------------------------------------------------
    # Durum Güncelleme Metodları
    # -------------------------------------------------------------

    def update_track_info(self, song: Optional[dict]):
        """Alt çubuktaki şarkı başlığı ve mini kapağı günceller."""
        if not song:
            self.mini_title.setText("Müzik seçilmedi")
            self.mini_artist.setText("Pikap")
            self.mini_cover.clear()
            self.lbl_elapsed.setText("00:00")
            self.lbl_total.setText("00:00")
            self.seek_slider.setValue(0)
            return

        title = song.get("title") or "Bilinmeyen Başlık"
        artist = song.get("artist") or "Bilinmeyen Sanatçı"
        self.mini_title.setText(title)
        self.mini_artist.setText(artist)

        cover_path = song.get("cover_path")
        if cover_path and QPixmap(cover_path).isNull() is False:
            pix = QPixmap(cover_path).scaled(
                44, 44,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation
            )
            self.mini_cover.setPixmap(pix)
        else:
            self.mini_cover.clear()

    def set_playback_state(self, is_playing: bool):
        """Oynat/Duraklat butonunun simgesini değiştirir."""
        self.btn_play_pause.icon_type = "pause" if is_playing else "play"
        self.btn_play_pause.update()

    def set_position(self, current_ms: int, duration_ms: int):
        """Geçen süreyi ve slider konumunu günceller."""
        self._duration_ms = duration_ms
        self.lbl_total.setText(format_time_ms(duration_ms))

        if not self._is_user_seeking:
            self.lbl_elapsed.setText(format_time_ms(current_ms))
            if duration_ms > 0:
                slider_pos = int((current_ms / float(duration_ms)) * 1000)
                self.seek_slider.setValue(slider_pos)
            else:
                self.seek_slider.setValue(0)

    def set_volume(self, volume: int):
        """Ses seviyesini slider üzerinde günceller."""
        self.vol_slider.blockSignals(True)
        self.vol_slider.setValue(volume)
        self.vol_slider.blockSignals(False)

    def set_muted(self, is_muted: bool):
        """Sessiz modunu günceller."""
        self.btn_volume.is_active_indicator = is_muted
        self.btn_volume.update()

    def set_shuffle(self, is_shuffle: bool):
        """Karıştırma modunu günceller."""
        self.btn_shuffle.is_active_indicator = is_shuffle
        self.btn_shuffle.update()

    def set_repeat(self, mode: str):
        """Tekrar modunu ("off", "all", "one") günceller."""
        if mode == "one":
            self.btn_repeat.is_active_indicator = True
            self.btn_repeat.repeat_badge = "one"
        elif mode == "all":
            self.btn_repeat.is_active_indicator = True
            self.btn_repeat.repeat_badge = "all"
        else:
            self.btn_repeat.is_active_indicator = False
            self.btn_repeat.repeat_badge = None
        self.btn_repeat.update()
