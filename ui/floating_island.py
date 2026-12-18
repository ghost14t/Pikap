"""
Pikap - Masaüstü Yüzen Mini Ada (Floating Dynamic Island Widget)
Masaüstünde sürüklenebilen, canlı şarkı sözü, hover'da beliren kapat (X) butonu
ve sağ tık bağlam menüsü içeren mini widget.
"""

from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton,
    QGraphicsOpacityEffect, QMenu
)
from PySide6.QtGui import (
    QPainter, QColor, QPixmap, QPainterPath, QMouseEvent,
    QBrush, QPen, QLinearGradient, QGuiApplication, QCursor
)
from PySide6.QtCore import Qt, Signal, QPoint, QRectF, QPropertyAnimation, QEasingCurve

from ui.icons import IconRenderer


class FloatingIslandWidget(QWidget):
    """Masaüstü Yüzen Cam Efektli Mini Oynatıcı Widget'ı (Compact Floating Bar)."""

    restore_main_window = Signal()
    play_pause_clicked = Signal()
    next_clicked = Signal()
    prev_clicked = Signal()
    hide_requested = Signal()
    always_on_top_changed = Signal(bool)
    position_changed = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(None)  # Bağımsız masaüstü penceresi
        self._always_on_top = True
        self._apply_window_flags(show_after=False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(376, 68)

        self._drag_pos = QPoint()
        self._dragging = False
        self._is_playing = False
        self._has_positioned = False
        self._pixmap: Optional[QPixmap] = None

        self._build_ui()

    def _apply_window_flags(self, show_after: bool = True):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_vis = self.isVisible()
        self.setWindowFlags(flags)
        if show_after and was_vis:
            self.show()

    def set_always_on_top(self, enabled: bool):
        self._always_on_top = bool(enabled)
        self._apply_window_flags(show_after=True)

    def restore_position(self, x: int, y: int):
        self.move(int(x), int(y))
        self._has_positioned = True
        self._clamp_to_screen()

    def showEvent(self, event):
        if not self._has_positioned:
            self._dock_bottom_right()
            self._has_positioned = True
        else:
            self._clamp_to_screen()
        super().showEvent(event)

    def _clamp_to_screen(self):
        screen = QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            nx = max(geo.left() + 8, min(self.x(), geo.right() - self.width() - 8))
            ny = max(geo.top() + 8, min(self.y(), geo.bottom() - self.height() - 8))
            self.move(nx, ny)

    def _dock_bottom_right(self, anchor_widget=None):
        screen = None
        if anchor_widget is not None and anchor_widget.screen():
            screen = anchor_widget.screen()
        if not screen:
            screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.right() - self.width() - 20
            y = geo.bottom() - self.height() - 20
            self.move(x, y)
            self._has_positioned = True

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 10, 8)
        layout.setSpacing(8)

        # 1. Kapak Resmi (44x44, 10px radius)
        self.lbl_cover = QLabel(self)
        self.lbl_cover.setFixedSize(44, 44)
        self.lbl_cover.setStyleSheet("border-radius: 10px; background: rgba(35, 35, 40, 180);")
        self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 24, "#6B6B73"))
        layout.addWidget(self.lbl_cover)

        # 2. Şarkı Bilgisi & Canlı Söz Satırı
        meta_col = QVBoxLayout()
        meta_col.setSpacing(2)
        meta_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_title = QLabel("Müzik seçilmedi", self)
        self.lbl_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #FFFFFF; background: transparent;")
        meta_col.addWidget(self.lbl_title)

        self.lbl_artist_lyric = QLabel("Pikap", self)
        self.lbl_artist_lyric.setStyleSheet("font-size: 11px; color: #B4B4BE; background: transparent;")
        meta_col.addWidget(self.lbl_artist_lyric)

        layout.addLayout(meta_col, stretch=1)

        # 3. Kontroller (Önceki, Oynat/Duraklat, Sonraki, Büyüt, Kapat)
        btn_prev = QPushButton(self)
        btn_prev.setFixedSize(26, 26)
        btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_prev.setIcon(IconRenderer.get_icon("prev", 13, "#D4D4D8"))
        btn_prev.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 13px; } QPushButton:hover { background: rgba(255,255,255,0.12); }")
        btn_prev.clicked.connect(self.prev_clicked.emit)
        layout.addWidget(btn_prev)

        self.btn_play = QPushButton(self)
        self.btn_play.setFixedSize(32, 32)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.setIcon(IconRenderer.get_icon("play", 15, "#0E0E10"))
        self.btn_play.setStyleSheet("QPushButton { background: #FFFFFF; border: none; border-radius: 16px; } QPushButton:hover { background: #E4E4E7; }")
        self.btn_play.clicked.connect(self.play_pause_clicked.emit)
        layout.addWidget(self.btn_play)

        btn_next = QPushButton(self)
        btn_next.setFixedSize(26, 26)
        btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_next.setIcon(IconRenderer.get_icon("next", 13, "#D4D4D8"))
        btn_next.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 13px; } QPushButton:hover { background: rgba(255,255,255,0.12); }")
        btn_next.clicked.connect(self.next_clicked.emit)
        layout.addWidget(btn_next)

        btn_restore = QPushButton(self)
        btn_restore.setFixedSize(24, 24)
        btn_restore.setToolTip("Pikap Penceresini Aç")
        btn_restore.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_restore.setIcon(IconRenderer.get_icon("chevron_up", 13, "#A1A1AA"))
        btn_restore.setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); border: none; border-radius: 12px; } QPushButton:hover { background: rgba(255,255,255,0.18); }")
        btn_restore.clicked.connect(self.restore_main_window.emit)
        layout.addWidget(btn_restore)

        # Hover'da beliren küçük Kapat (X) butonu (150 ms solma)
        self.btn_close = QPushButton(self)
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setToolTip("Gizle")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setIcon(IconRenderer.get_icon("close", 14, "#A1A1AA"))
        self.btn_close.setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); border: none; border-radius: 11px; } QPushButton:hover { background: rgba(255,255,255,0.18); }")
        self.btn_close.clicked.connect(self._on_close_clicked)

        self._close_opacity = QGraphicsOpacityEffect(self.btn_close)
        self._close_opacity.setOpacity(0.0)
        self.btn_close.setGraphicsEffect(self._close_opacity)

        self._close_anim = QPropertyAnimation(self._close_opacity, b"opacity", self)
        self._close_anim.setDuration(150)
        self._close_anim.setEasingCurve(QEasingCurve.Type.OutQuad)

        layout.addWidget(self.btn_close, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)

    def _on_close_clicked(self):
        self.hide()
        self.hide_requested.emit()

    def enterEvent(self, event):
        self._close_anim.stop()
        self._close_anim.setStartValue(self._close_opacity.opacity())
        self._close_anim.setEndValue(1.0)
        self._close_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._close_anim.stop()
        self._close_anim.setStartValue(self._close_opacity.opacity())
        self._close_anim.setEndValue(0.0)
        self._close_anim.start()
        super().leaveEvent(event)

    def update_track(self, song: Optional[dict], is_playing: bool):
        self._is_playing = is_playing
        self.btn_play.setIcon(IconRenderer.get_icon("pause" if is_playing else "play", 15, "#0E0E10"))

        if not song:
            self.lbl_title.setText("Müzik seçilmedi")
            self.lbl_artist_lyric.setText("Pikap")
            self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 26, "#383842"))
            return

        title = song.get("title", "Şarkı")
        artist = song.get("artist", "")
        self.lbl_title.setText(self.lbl_title.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 138))
        self.lbl_artist_lyric.setText(self.lbl_artist_lyric.fontMetrics().elidedText(artist, Qt.TextElideMode.ElideRight, 138))

        cover_path = song.get("cover_path")
        if cover_path:
            p = QPixmap(cover_path)
            if not p.isNull():
                self.lbl_cover.setPixmap(p.scaled(44, 44, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            else:
                self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 26, "#383842"))
        else:
            self.lbl_cover.setPixmap(IconRenderer.get_pixmap("album", 26, "#383842"))

    def set_lyric_line(self, lyric_text: str):
        if lyric_text.strip():
            self.lbl_artist_lyric.setText(self.lbl_artist_lyric.fontMetrics().elidedText(lyric_text, Qt.TextElideMode.ElideRight, 138))
            self.lbl_artist_lyric.setStyleSheet("font-size: 11px; font-weight: 600; color: #FF4D5E;")

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._dragging = True
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() == Qt.MouseButton.LeftButton and self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._clamp_to_screen()
            self.position_changed.emit(self.x(), self.y())
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        self.restore_main_window.emit()
        super().mouseDoubleClickEvent(event)

    def _show_context_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #18181C;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 8px;
                padding: 4px;
            }
            QMenu::item {
                color: #FFFFFF;
                padding: 6px 18px 6px 12px;
                border-radius: 4px;
                font-size: 12px;
            }
            QMenu::item:selected {
                background-color: rgba(255, 255, 255, 0.10);
            }
        """)
        act_hide = menu.addAction("Gizle")
        act_top = menu.addAction("Her zaman üstte")
        act_top.setCheckable(True)
        act_top.setChecked(self._always_on_top)
        act_reset = menu.addAction("Konumu sıfırla")

        action = menu.exec(QCursor.pos())
        if action == act_hide:
            self._on_close_clicked()
        elif action == act_top:
            self.set_always_on_top(act_top.isChecked())
            self.always_on_top_changed.emit(self._always_on_top)
        elif action == act_reset:
            self._dock_bottom_right()
            self.position_changed.emit(self.x(), self.y())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Acrylic / Glassmorphism Cam Efekti
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        path = QPainterPath()
        path.addRoundedRect(rect, 20, 20)

        glass_grad = QLinearGradient(0, 0, 0, self.height())
        glass_grad.setColorAt(0.0, QColor(34, 34, 40, 224))
        glass_grad.setColorAt(1.0, QColor(16, 16, 20, 236))
        painter.fillPath(path, QBrush(glass_grad))

        # Üst cam parlama çizgisi
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1.1))
        painter.drawPath(path)
        painter.end()
