"""
Pikap - Sanatçılar & Albümler Görünümü ve Detay Sayfası
Büyük kapak, şarkı/süre bilgisi, 'Tümünü Çal' butonu ve parçalar listesi.
"""

import json
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QGridLayout, QListView, QAbstractItemView, QMenu,
    QGraphicsDropShadowEffect, QApplication, QLineEdit
)
from PySide6.QtGui import (
    QStandardItemModel, QStandardItem, QPixmap, QColor, QFont,
    QPainter, QPainterPath, QLinearGradient, QBrush, QCursor, QDrag
)
from PySide6.QtCore import Qt, Signal, QSize, QRectF, QPoint, QMimeData, QVariantAnimation, QEasingCurve

from ui.icons import IconRenderer
from ui.theme import is_light_mode, colors as theme_colors
from ui.track_delegate import ModernTrackDelegate, DraggableTrackListView, make_drag_pill_pixmap, format_duration_sec
from tagger import crop_to_square, extract_dominant_color


class ArtistAlbumGridItem(QFrame):
    """Sanatçı veya Albüm Izgara Kartı."""

    clicked = Signal(str, str)  # (item_type, name)
    play_requested = Signal(str, str)  # (item_type, name)
    edit_requested = Signal(str, str)  # (item_type, name)
    context_menu_requested = Signal(str, str, object)  # (item_type, name, global_pos)

    def __init__(self, item_type: str, data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.item_type = item_type
        self.data = data
        self.setFixedSize(164, 214)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("artistAlbumCard")
        self.setStyleSheet("""
            QFrame#artistAlbumCard {
                background-color: rgba(255, 255, 255, 0.03);
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 12px;
            }
            QFrame#artistAlbumCard:hover {
                background-color: rgba(255, 255, 255, 0.08);
                border-color: rgba(255, 255, 255, 0.16);
            }
        """)

        from i18n import get_language
        is_en = (get_language() == "en")
        self.name = data.get("artist_name") if item_type == "artist" else data.get("album_name")
        cnt = data.get('song_count', 0)
        self.subtitle = f"{cnt} songs" if is_en else f"{cnt} şarkı"
        self._is_hover = False
        self._glow_color = QColor("#FF4D5E")
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # Kapak Resmi (Sanatçı için daire, Albüm için 10px rounded)
        self.lbl_cover = QLabel(self)
        self.lbl_cover.setFixedSize(144, 144)
        self.lbl_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        is_artist = (self.item_type == "artist")
        radius_str = "72px" if is_artist else "10px"
        self.lbl_cover.setStyleSheet(f"border-radius: {radius_str}; background-color: #1B1B1F;")

        cover_path = self.data.get("cover_path")
        if cover_path:
            p = QPixmap(cover_path)
            if not p.isNull():
                self._glow_color = extract_dominant_color(cover_path)
                if is_artist:
                    self.lbl_cover.setPixmap(_make_circular_pixmap(p, 144))
                else:
                    self.lbl_cover.setPixmap(crop_to_square(p, 144))
            else:
                self.lbl_cover.setPixmap(IconRenderer.get_pixmap("artist" if is_artist else "album", 50, "#383842"))
        else:
            self.lbl_cover.setPixmap(IconRenderer.get_pixmap("artist" if is_artist else "album", 50, "#383842"))

        layout.addWidget(self.lbl_cover)

        # Hover Hızlı Oynat Butonu (sağ alt köşe)
        self.btn_quick_play = QPushButton(self.lbl_cover)
        self.btn_quick_play.setFixedSize(34, 34)
        self.btn_quick_play.move(144 - 40, 144 - 40)
        self.btn_quick_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_play.setToolTip("Tümünü Çal")
        self.btn_quick_play.setIcon(IconRenderer.get_icon("play", 15, "#0E0E10"))
        self.btn_quick_play.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                border: none;
                border-radius: 17px;
            }
            QPushButton:hover {
                background-color: #F2F2F7;
            }
        """)
        self.btn_quick_play.clicked.connect(lambda: self.play_requested.emit(self.item_type, self.name))
        self.btn_quick_play.hide()

        # Hover Albüm Düzenle Butonu (sağ üst köşe, sadece albümlerde)
        self.btn_quick_edit = None
        if not is_artist:
            self.btn_quick_edit = QPushButton(self.lbl_cover)
            self.btn_quick_edit.setFixedSize(28, 28)
            self.btn_quick_edit.move(144 - 34, 6)
            self.btn_quick_edit.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_quick_edit.setToolTip("Albümü Düzenle")
            self.btn_quick_edit.setIcon(IconRenderer.get_icon("edit", 13, "#FFFFFF"))
            self.btn_quick_edit.setStyleSheet("""
                QPushButton {
                    background-color: rgba(14, 14, 16, 0.78);
                    border: 1px solid rgba(255, 255, 255, 0.22);
                    border-radius: 14px;
                }
                QPushButton:hover {
                    background-color: rgba(35, 35, 42, 0.95);
                    border-color: rgba(255, 255, 255, 0.45);
                }
            """)
            self.btn_quick_edit.clicked.connect(lambda: self.edit_requested.emit(self.item_type, self.name))
            self.btn_quick_edit.hide()

        tc = theme_colors()
        # Başlık
        self.lbl_name = QLabel(self.name, self)
        self.lbl_name.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {tc['text']}; background: transparent;")
        layout.addWidget(self.lbl_name)

        # Alt Bilgi
        self.lbl_sub = QLabel(self.subtitle, self)
        self.lbl_sub.setStyleSheet(f"font-size: 11.5px; color: {tc['text_secondary']}; background: transparent;")
        layout.addWidget(self.lbl_sub)

    def enterEvent(self, event):
        self._is_hover = True
        self.btn_quick_play.show()
        if self.btn_quick_edit is not None:
            self.btn_quick_edit.show()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._is_hover = False
        self.btn_quick_play.hide()
        if self.btn_quick_edit is not None:
            self.btn_quick_edit.hide()
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not hasattr(self, "lbl_cover"):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        crect = QRectF(self.lbl_cover.geometry())
        gc = self._glow_color
        alphas = (42, 26, 14) if self._is_hover else (20, 12, 6)
        is_artist = (self.item_type == "artist")
        for idx_g, (pad, dy) in enumerate(((2.0, 2.5), (4.5, 4.5), (7.0, 6.5))):
            painter.setBrush(QBrush(QColor(gc.red(), gc.green(), gc.blue(), alphas[idx_g])))
            r_adj = crect.adjusted(-pad, -pad * 0.2 + dy, pad, pad * 0.5 + dy)
            if is_artist:
                painter.drawEllipse(r_adj)
            else:
                painter.drawRoundedRect(r_adj, 12.0 + idx_g, 12.0 + idx_g)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.position().toPoint()
        elif event.button() == Qt.MouseButton.RightButton:
            self.context_menu_requested.emit(self.item_type, self.name, event.globalPosition().toPoint())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        orig = getattr(self, "_drag_origin", None)
        if (event.buttons() & Qt.MouseButton.LeftButton) and orig is not None:
            if (event.position().toPoint() - orig).manhattanLength() >= max(10, QApplication.startDragDistance()):
                self._drag_origin = None
                mime = QMimeData()
                payload = json.dumps({"kind": self.item_type, "name": self.name or ""}).encode("utf-8")
                mime.setData("application/x-pikap-entity", payload)
                drag = QDrag(self)
                drag.setMimeData(mime)
                drag.setPixmap(make_drag_pill_pixmap(self.name or "Albüm", self._glow_color))
                drag.setHotSpot(QPoint(16, 16))
                drag.exec(Qt.DropAction.CopyAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        orig = getattr(self, "_drag_origin", None)
        self._drag_origin = None
        if event.button() == Qt.MouseButton.LeftButton and orig is not None:
            if (event.position().toPoint() - orig).manhattanLength() < max(10, QApplication.startDragDistance()):
                self.clicked.emit(self.item_type, self.name)
        super().mouseReleaseEvent(event)


class HeroBannerFrame(QFrame):
    """Sanatçı/Albüm detay sayfası için bulanık kapaklı ve dinamik renk geçişli Hero Banner."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bg_pixmap: Optional[QPixmap] = None
        self._accent = QColor("#FF4D5E")
        self.setMinimumHeight(210)

    def set_banner_cover(self, cover_path: Optional[str]):
        if cover_path:
            pix = QPixmap(cover_path)
            if not pix.isNull():
                self._bg_pixmap = pix.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                self._accent = extract_dominant_color(cover_path)
                self.update()
                return
        self._bg_pixmap = None
        self._accent = QColor("#FF4D5E")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 16, 16)
        painter.setClipPath(clip)

        painter.fillRect(0, 0, w, h, QColor("#161619"))

        if self._bg_pixmap and not self._bg_pixmap.isNull():
            painter.save()
            painter.setOpacity(0.32)
            painter.drawPixmap(0, 0, w, h, self._bg_pixmap)
            painter.restore()

        # Sol üstten sağ alta dinamik vurgu & okunabilirlik gradyanı
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 85))
        grad.setColorAt(0.5, QColor(20, 20, 24, 150))
        grad.setColorAt(1.0, QColor(14, 14, 16, 235))
        painter.fillRect(0, 0, w, h, QBrush(grad))

        painter.setPen(QColor(255, 255, 255, 22))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 16, 16)
        painter.end()


def _make_circular_pixmap(pix: QPixmap, size: int) -> QPixmap:
    """Kare görseli pürüzsüz daire maskesiyle keser (Sanatçı Hero Banner için)."""
    sq = crop_to_square(pix, size)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = QPainterPath()
    path.addEllipse(0, 0, size, size)
    p.setClipPath(path)
    p.drawPixmap(0, 0, sq)
    p.end()
    return out


class ArtistAlbumDetailView(QWidget):
    """Sanatçı veya Albüm Detay Sayfası."""

    back_clicked = Signal()
    play_all_clicked = Signal(list)
    shuffle_all_clicked = Signal(list)
    song_clicked = Signal(dict)
    song_double_clicked = Signal(dict)
    song_favorite_toggled = Signal(dict)
    edit_album_clicked = Signal(str, str, list)  # (album_name, artist_name, songs)
    add_songs_to_album_clicked = Signal(str)     # (album_name)
    delete_album_clicked = Signal(str, list)     # (album_name, songs)
    song_context_menu_requested = Signal(dict, object)  # (song, global_pos)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._songs: List[dict] = []
        self._sticky_collapsed: bool = False
        self._sticky_anim: Optional[QVariantAnimation] = None
        self._hero_expanded_h: int = 230
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 16, 28, 20)
        layout.setSpacing(14)

        # 0. Kaydırınca Sabitlenen Kompakt Üst Bar (Sticky Mini Header)
        self.sticky_bar = QFrame(self)
        self.sticky_bar.setObjectName("stickyAlbumBar")
        self.sticky_bar.setMaximumHeight(0)
        self.sticky_bar.hide()
        self.sticky_bar.setStyleSheet("""
            QFrame#stickyAlbumBar {
                background-color: rgba(24, 24, 29, 0.94);
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 12px;
            }
        """)
        sticky_layout = QHBoxLayout(self.sticky_bar)
        sticky_layout.setContentsMargins(12, 7, 14, 7)
        sticky_layout.setSpacing(12)

        self.btn_sticky_back = QPushButton(self.sticky_bar)
        self.btn_sticky_back.setFixedSize(32, 32)
        self.btn_sticky_back.setIcon(IconRenderer.get_icon("prev", 14, "#FFFFFF"))
        self.btn_sticky_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sticky_back.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.14); border-radius: 16px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.18); }"
        )
        self.btn_sticky_back.clicked.connect(self.back_clicked.emit)
        sticky_layout.addWidget(self.btn_sticky_back)

        self.lbl_sticky_cover = QLabel(self.sticky_bar)
        self.lbl_sticky_cover.setFixedSize(36, 36)
        self.lbl_sticky_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_sticky_cover.setStyleSheet("border-radius: 6px; background-color: #1B1B1F;")
        sticky_layout.addWidget(self.lbl_sticky_cover)

        self.lbl_sticky_name = QLabel("", self.sticky_bar)
        self.lbl_sticky_name.setStyleSheet("font-size: 15.5px; font-weight: 800; color: #FFFFFF; background: transparent;")
        sticky_layout.addWidget(self.lbl_sticky_name)

        self.lbl_sticky_info = QLabel("", self.sticky_bar)
        self.lbl_sticky_info.setStyleSheet("font-size: 12px; color: #A1A1AA; background: transparent;")
        sticky_layout.addWidget(self.lbl_sticky_info)

        sticky_layout.addStretch()

        self.btn_sticky_edit = QPushButton(self.sticky_bar)
        self.btn_sticky_edit.setFixedSize(32, 32)
        self.btn_sticky_edit.setIcon(IconRenderer.get_icon("edit", 14, "#FFFFFF"))
        self.btn_sticky_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sticky_edit.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.14); border-radius: 16px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.20); }"
        )
        self.btn_sticky_edit.clicked.connect(self._on_edit_album_clicked)
        sticky_layout.addWidget(self.btn_sticky_edit)

        self.btn_sticky_shuffle = QPushButton(self.sticky_bar)
        self.btn_sticky_shuffle.setFixedSize(34, 34)
        self.btn_sticky_shuffle.setIcon(IconRenderer.get_icon("shuffle", 15, "#FFFFFF"))
        self.btn_sticky_shuffle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sticky_shuffle.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.10); border: 1px solid rgba(255,255,255,0.16); border-radius: 17px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.22); }"
        )
        self.btn_sticky_shuffle.clicked.connect(lambda: self.shuffle_all_clicked.emit(self._songs))
        sticky_layout.addWidget(self.btn_sticky_shuffle)

        self.btn_sticky_play = QPushButton(self.sticky_bar)
        self.btn_sticky_play.setFixedSize(36, 36)
        self.btn_sticky_play.setIcon(IconRenderer.get_icon("play", 16, "#0E0E10"))
        self.btn_sticky_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sticky_play.setStyleSheet(
            "QPushButton { background-color: #1ED760; border: none; border-radius: 18px; }"
            "QPushButton:hover { background-color: #3BE477; }"
        )
        self.btn_sticky_play.clicked.connect(lambda: self.play_all_clicked.emit(self._songs))
        sticky_layout.addWidget(self.btn_sticky_play)

        layout.addWidget(self.sticky_bar)

        # Hero Banner Alanı
        self.hero_banner = HeroBannerFrame(self)
        hero_layout = QVBoxLayout(self.hero_banner)
        hero_layout.setContentsMargins(20, 14, 24, 20)
        hero_layout.setSpacing(14)

        # 1. Üst Geri Butonu
        self.btn_back = QPushButton("  Geri", self.hero_banner)
        self.btn_back.setIcon(IconRenderer.get_icon("prev", 14, "#FFFFFF"))
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 0.35);
                border: 1px solid rgba(255, 255, 255, 0.16);
                border-radius: 14px;
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 600;
                padding: 5px 14px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.14);
            }
        """)
        self.btn_back.clicked.connect(self.back_clicked.emit)
        hero_layout.addWidget(self.btn_back, alignment=Qt.AlignmentFlag.AlignLeft)

        # 2. Başlık Alanı (Büyük Kapak / Dairesel Foto + Başlık + Çal / Karıştır)
        header_row = QHBoxLayout()
        header_row.setSpacing(22)

        self.lbl_cover = QLabel(self.hero_banner)
        self.lbl_cover.setFixedSize(144, 144)
        self.lbl_cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_cover.setStyleSheet("border-radius: 14px; background-color: rgba(27, 27, 31, 0.8);")
        self.lbl_cover.installEventFilter(self)

        self._hero_cover_shadow = QGraphicsDropShadowEffect(self.hero_banner)
        self._hero_cover_shadow.setBlurRadius(38)
        self._hero_cover_shadow.setColor(QColor(255, 77, 94, 130))
        self._hero_cover_shadow.setOffset(0, 10)
        self.lbl_cover.setGraphicsEffect(self._hero_cover_shadow)

        # Spotify tarzı kapak hover düzenleme katmanı (albümlerde)
        self._cover_edit_overlay = QWidget(self.lbl_cover)
        self._cover_edit_overlay.setGeometry(0, 0, 144, 144)
        self._cover_edit_overlay.setStyleSheet("background-color: rgba(0, 0, 0, 0.62); border-radius: 14px;")
        ov_l = QVBoxLayout(self._cover_edit_overlay)
        ov_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_l.setSpacing(4)
        ov_ico = QLabel(self._cover_edit_overlay)
        ov_ico.setPixmap(IconRenderer.get_pixmap("edit", 24, "#FFFFFF"))
        ov_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_ico.setStyleSheet("background: transparent;")
        ov_l.addWidget(ov_ico)
        ov_txt = QLabel("Fotoğraf seç", self._cover_edit_overlay)
        ov_txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_txt.setStyleSheet("color: #FFFFFF; font-size: 12px; font-weight: 600; background: transparent;")
        ov_l.addWidget(ov_txt)
        self._cover_edit_overlay.hide()
        header_row.addWidget(self.lbl_cover)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(6)
        meta_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_type = QLabel("SANATÇI", self.hero_banner)
        self.lbl_type.setStyleSheet("font-size: 11px; font-weight: 800; color: rgba(255, 255, 255, 0.72); letter-spacing: 1.2px; background: transparent;")
        meta_col.addWidget(self.lbl_type)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.lbl_name = QLabel("", self.hero_banner)
        self.lbl_name.setStyleSheet("font-size: 30px; font-weight: 800; color: #FFFFFF; background: transparent;")
        self.lbl_name.installEventFilter(self)
        title_row.addWidget(self.lbl_name)

        self.btn_title_pencil = QPushButton(self.hero_banner)
        self.btn_title_pencil.setFixedSize(28, 28)
        self.btn_title_pencil.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_title_pencil.setIcon(IconRenderer.get_icon("edit", 15, "#FFFFFF"))
        self.btn_title_pencil.setToolTip("Ayrıntıları düzenle")
        self.btn_title_pencil.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.12); border: none; border-radius: 14px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.24); }"
        )
        self.btn_title_pencil.clicked.connect(self._on_edit_album_clicked)
        self.btn_title_pencil.hide()
        title_row.addWidget(self.btn_title_pencil)
        title_row.addStretch()
        meta_col.addLayout(title_row)

        self.lbl_info = QLabel("", self.hero_banner)
        self.lbl_info.setStyleSheet("font-size: 13px; color: rgba(255, 255, 255, 0.78); font-weight: 500; background: transparent;")
        meta_col.addWidget(self.lbl_info)

        # Spotify Tarzı Aksiyon Çubuğu
        btn_action_row = QHBoxLayout()
        btn_action_row.setSpacing(10)

        self.btn_play_all = QPushButton(self.hero_banner)
        self.btn_play_all.setFixedSize(46, 46)
        self.btn_play_all.setToolTip("Tümünü Çal")
        self.btn_play_all.setIcon(IconRenderer.get_icon("play", 19, "#0E0E10"))
        self.btn_play_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_all.setStyleSheet("""
            QPushButton {
                background-color: #1ED760;
                border: none;
                border-radius: 23px;
            }
            QPushButton:hover {
                background-color: #3BE477;
            }
        """)
        self.btn_play_all.clicked.connect(lambda: self.play_all_clicked.emit(self._songs))
        btn_action_row.addWidget(self.btn_play_all)

        self.btn_shuffle_all = QPushButton("  Karıştır", self.hero_banner)
        self.btn_shuffle_all.setIcon(IconRenderer.get_icon("shuffle", 15, "#FFFFFF"))
        self.btn_shuffle_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_shuffle_all.setStyleSheet("""
            QPushButton {
                background: rgba(255, 255, 255, 0.14);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.22);
                border-radius: 18px;
                font-size: 13px;
                font-weight: 600;
                padding: 8px 18px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.24);
            }
        """)
        self.btn_shuffle_all.clicked.connect(lambda: self.shuffle_all_clicked.emit(self._songs))
        btn_action_row.addWidget(self.btn_shuffle_all)

        self.btn_edit_album = QPushButton("  Düzenle", self.hero_banner)
        self.btn_edit_album.setIcon(IconRenderer.get_icon("edit", 14, "#FFFFFF"))
        self.btn_edit_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit_album.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 0.35);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 18px;
                font-size: 12.5px;
                font-weight: 600;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.16);
                border-color: rgba(255, 255, 255, 0.32);
            }
        """)
        self.btn_edit_album.clicked.connect(self._on_edit_album_clicked)
        btn_action_row.addWidget(self.btn_edit_album)

        self.btn_add_to_album = QPushButton("  Şarkı Ekle", self.hero_banner)
        self.btn_add_to_album.setIcon(IconRenderer.get_icon("plus", 14, "#FFFFFF"))
        self.btn_add_to_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_to_album.setStyleSheet("""
            QPushButton {
                background: rgba(0, 0, 0, 0.35);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 18px;
                font-size: 12.5px;
                font-weight: 600;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.16);
                border-color: rgba(255, 255, 255, 0.32);
            }
        """)
        self.btn_add_to_album.clicked.connect(lambda: self.add_songs_to_album_clicked.emit(self._name))
        btn_action_row.addWidget(self.btn_add_to_album)

        self.btn_delete_album = QPushButton("  Albümü Sil", self.hero_banner)
        self.btn_delete_album.setIcon(IconRenderer.get_icon("trash", 14, "#FF6B78"))
        self.btn_delete_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete_album.setStyleSheet("""
            QPushButton {
                background: rgba(255, 77, 94, 0.14);
                color: #FF8A94;
                border: 1px solid rgba(255, 77, 94, 0.30);
                border-radius: 18px;
                font-size: 12.5px;
                font-weight: 600;
                padding: 8px 16px;
            }
            QPushButton:hover {
                background: rgba(255, 77, 94, 0.28);
                color: #FFFFFF;
                border-color: rgba(255, 77, 94, 0.55);
            }
        """)
        self.btn_delete_album.clicked.connect(lambda: self.delete_album_clicked.emit(self._name, self._songs))
        btn_action_row.addWidget(self.btn_delete_album)

        self.btn_more_album = QPushButton(self.hero_banner)
        self.btn_more_album.setFixedSize(36, 36)
        self.btn_more_album.setToolTip("Diğer seçenekler")
        self.btn_more_album.setIcon(IconRenderer.get_icon("more", 16, "#FFFFFF"))
        self.btn_more_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more_album.setStyleSheet("""
            QPushButton {
                background: rgba(255, 255, 255, 0.10);
                border: 1px solid rgba(255, 255, 255, 0.16);
                border-radius: 18px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.20);
            }
        """)
        self.btn_more_album.clicked.connect(self._show_album_more_menu)
        btn_action_row.addWidget(self.btn_more_album)

        meta_col.addLayout(btn_action_row)

        header_row.addLayout(meta_col)
        header_row.addStretch()
        hero_layout.addLayout(header_row)
        layout.addWidget(self.hero_banner)

        # Liste İçi Anlık Arama Çubuğu
        self.detail_search_input = QLineEdit(self)
        self.detail_search_input.setPlaceholderText("Bu listede ara…")
        self.detail_search_input.setClearButtonEnabled(True)
        tc = theme_colors()
        self.detail_search_input.setStyleSheet(
            f"QLineEdit {{ background: {tc['bg_input']}; border: 1px solid {tc['border']}; "
            f"border-radius: 8px; color: {tc['text']}; font-size: 12.5px; padding: 6px 12px; }}"
            f"QLineEdit:focus {{ border-color: {tc['border_strong']}; }}"
        )
        self.detail_search_input.textChanged.connect(self._filter_detail_songs)
        layout.addWidget(self.detail_search_input)

        # Tablo Sütun Başlıkları
        col_header = QHBoxLayout()
        col_header.setContentsMargins(14, 0, 14, 2)
        col_header.setSpacing(10)

        lbl_num = QLabel("#", self)
        lbl_num.setObjectName("tableHeaderLabel")
        lbl_num.setFixedWidth(40)
        lbl_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col_header.addWidget(lbl_num)

        self.lbl_col_title = QLabel("BAŞLIK", self)
        self.lbl_col_title.setObjectName("tableHeaderLabel")
        col_header.addWidget(self.lbl_col_title, stretch=1)

        self.lbl_col_album = QLabel("ALBÜM", self)
        self.lbl_col_album.setObjectName("tableHeaderLabel")
        self.lbl_col_album.setFixedWidth(180)
        col_header.addWidget(self.lbl_col_album)

        self.lbl_col_dur = QLabel("SÜRE", self)
        self.lbl_col_dur.setObjectName("tableHeaderLabel")
        self.lbl_col_dur.setFixedWidth(65)
        self.lbl_col_dur.setAlignment(Qt.AlignmentFlag.AlignRight)
        col_header.addWidget(self.lbl_col_dur)

        layout.addLayout(col_header)

        # 3. Şarkı Listesi (Sol menüye sürükle-bırak destekli)
        self.track_list = DraggableTrackListView(self)
        self.track_list.setObjectName("trackTable")
        self.track_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.track_list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.track_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.track_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.track_list.setUniformItemSizes(True)
        self.track_list.setMouseTracking(True)
        self.track_list.entered.connect(lambda idx: self.track_delegate.set_hovered_row(idx.row()))

        self.track_model = QStandardItemModel(self)
        self.track_list.setModel(self.track_model)
        self.track_delegate = ModernTrackDelegate(self.track_list)
        self.track_list.setItemDelegate(self.track_delegate)

        self.track_list.clicked.connect(self._on_track_clicked)
        self.track_list.doubleClicked.connect(self._on_track_double_clicked)
        self.track_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.track_list.customContextMenuRequested.connect(self._on_context_menu)
        self.track_list.verticalScrollBar().valueChanged.connect(self._on_tracks_scrolled)
        layout.addWidget(self.track_list, stretch=1)

    def _reset_sticky_header(self):
        if self._sticky_anim is not None:
            self._sticky_anim.stop()
            self._sticky_anim.deleteLater()
            self._sticky_anim = None
        self._sticky_collapsed = False
        self.sticky_bar.hide()
        self.sticky_bar.setMaximumHeight(0)
        self.hero_banner.show()
        self.hero_banner.setMinimumHeight(210)
        self.hero_banner.setMaximumHeight(16777215)

    def _set_sticky_collapsed(self, collapse: bool):
        if self._sticky_collapsed == collapse:
            return
        self._sticky_collapsed = collapse

        if self._sticky_anim is not None:
            self._sticky_anim.stop()
            self._sticky_anim.deleteLater()
            self._sticky_anim = None

        if collapse:
            self._hero_expanded_h = max(210, self.hero_banner.height())
            self.hero_banner.setMinimumHeight(0)
            self.sticky_bar.show()
        else:
            self.hero_banner.setMinimumHeight(0)
            self.hero_banner.show()

        start_t = 0.0 if collapse else 1.0
        end_t = 1.0 if collapse else 0.0
        hero_h = self._hero_expanded_h

        anim = QVariantAnimation(self)
        anim.setDuration(180)
        anim.setStartValue(start_t)
        anim.setEndValue(end_t)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _step(val):
            t = float(val)
            self.sticky_bar.setMaximumHeight(int(round(52 * t)))
            self.hero_banner.setMaximumHeight(max(0, int(round(hero_h * (1.0 - t)))))

        def _done():
            self._sticky_anim = None
            if self._sticky_collapsed:
                self.sticky_bar.setMaximumHeight(52)
                self.hero_banner.setMaximumHeight(0)
                self.hero_banner.hide()
            else:
                self.sticky_bar.setMaximumHeight(0)
                self.sticky_bar.hide()
                self.hero_banner.setMinimumHeight(210)
                self.hero_banner.setMaximumHeight(16777215)

        anim.valueChanged.connect(_step)
        anim.finished.connect(_done)
        self._sticky_anim = anim
        anim.start()

    def _on_tracks_scrolled(self, val: int):
        sb = self.track_list.verticalScrollBar()
        if not self._sticky_collapsed:
            if val > 42 and sb.maximum() > 235:
                self._set_sticky_collapsed(True)
        else:
            if val <= 6:
                self._set_sticky_collapsed(False)

    def retranslate_ui(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.btn_back.setText("  Back" if is_en else "  Geri")
        self.btn_sticky_back.setToolTip("Back" if is_en else "Geri")
        self.btn_sticky_play.setToolTip("Play All" if is_en else "Tümünü Çal")
        self.btn_sticky_shuffle.setToolTip("Shuffle" if is_en else "Karıştır")
        self.btn_sticky_edit.setToolTip("Edit Details" if is_en else "Ayrıntıları düzenle")
        self.btn_shuffle_all.setText("  Shuffle" if is_en else "  Karıştır")
        self.detail_search_input.setPlaceholderText("Filter tracks in this view…" if is_en else "Bu listede ara…")
        self.btn_edit_album.setText("  Edit" if is_en else "  Düzenle")
        self.btn_add_to_album.setText("  Add Song" if is_en else "  Şarkı Ekle")
        self.btn_delete_album.setText("  Delete Album" if is_en else "  Albümü Sil")
        self.lbl_col_title.setText("TITLE" if is_en else "BAŞLIK")
        self.lbl_col_album.setText("ALBUM" if is_en else "ALBÜM")
        self.lbl_col_dur.setText("DURATION" if is_en else "SÜRE")
        if hasattr(self, "_item_type"):
            self.lbl_type.setText(
                ("ARTIST" if is_en else "SANATÇI") if self._item_type == "artist" else ("ALBUM" if is_en else "ALBÜM")
            )
            total_sec = sum(s.get("duration", 0) for s in self._songs) // 1000
            dur_str = format_duration_sec(total_sec)
            info_txt = f"{len(self._songs)} songs · {dur_str}" if is_en else f"{len(self._songs)} şarkı · {dur_str}"
            self.lbl_info.setText(info_txt)
            self.lbl_sticky_info.setText(f"·  {info_txt}")

    def load_details(self, item_type: str, name: str, songs: List[dict]):
        from i18n import get_language
        is_en = (get_language() == "en")
        self._reset_sticky_header()
        self.track_list.verticalScrollBar().setValue(0)
        self._item_type = item_type
        self._name = name
        self._songs = list(songs)
        self.detail_search_input.blockSignals(True)
        self.detail_search_input.clear()
        self.detail_search_input.blockSignals(False)
        self.btn_back.setText("  Back" if is_en else "  Geri")
        self.lbl_type.setText(
            ("ARTIST" if is_en else "SANATÇI") if item_type == "artist" else ("ALBUM" if is_en else "ALBÜM")
        )
        self.lbl_name.setText(name)
        self.lbl_sticky_name.setText(name)
        is_album = (item_type == "album")
        self.btn_edit_album.setVisible(is_album)
        self.btn_sticky_edit.setVisible(is_album)
        self.btn_add_to_album.setVisible(is_album)
        self.btn_delete_album.setVisible(is_album)
        self.btn_more_album.setVisible(is_album)
        self.btn_title_pencil.hide()
        self.lbl_cover.setCursor(Qt.CursorShape.PointingHandCursor if is_album else Qt.CursorShape.ArrowCursor)
        self.lbl_name.setCursor(Qt.CursorShape.PointingHandCursor if is_album else Qt.CursorShape.ArrowCursor)
        self._cover_edit_overlay.hide()

        total_sec = sum(s.get("duration", 0) for s in songs) // 1000
        dur_str = format_duration_sec(total_sec)
        info_txt = f"{len(songs)} songs · {dur_str}" if is_en else f"{len(songs)} şarkı · {dur_str}"
        self.lbl_info.setText(info_txt)
        self.lbl_sticky_info.setText(f"·  {info_txt}")

        # Kapak & Hero Banner
        is_artist = (item_type == "artist")
        self.lbl_cover.setStyleSheet(
            f"border-radius: {'72px' if is_artist else '14px'}; background-color: rgba(27, 27, 31, 0.8);"
        )
        self.lbl_sticky_cover.setStyleSheet(
            f"border-radius: {'18px' if is_artist else '6px'}; background-color: #1B1B1F;"
        )
        first_cover = next((s.get("cover_path") for s in songs if s.get("cover_path")), None)
        self.hero_banner.set_banner_cover(first_cover)
        acc = self.hero_banner._accent
        if hasattr(self, "_hero_cover_shadow") and self._hero_cover_shadow is not None:
            self._hero_cover_shadow.setColor(QColor(acc.red(), acc.green(), acc.blue(), 150))
        self.sticky_bar.setStyleSheet(f"""
            QFrame#stickyAlbumBar {{
                background-color: rgba({max(18, int(acc.red() * 0.16))}, {max(18, int(acc.green() * 0.16))}, {max(22, int(acc.blue() * 0.16))}, 238);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 12px;
            }}
        """)
        if first_cover:
            p = QPixmap(first_cover)
            if not p.isNull():
                if is_artist:
                    self.lbl_cover.setPixmap(_make_circular_pixmap(p, 144))
                    self.lbl_sticky_cover.setPixmap(_make_circular_pixmap(p, 36))
                else:
                    self.lbl_cover.setPixmap(crop_to_square(p, 144))
                    self.lbl_sticky_cover.setPixmap(crop_to_square(p, 36))
            else:
                self.lbl_cover.setPixmap(IconRenderer.get_pixmap("artist" if is_artist else "album", 56, "#555562"))
                self.lbl_sticky_cover.setPixmap(IconRenderer.get_pixmap("artist" if is_artist else "album", 20, "#555562"))
        else:
            self.lbl_cover.setPixmap(IconRenderer.get_pixmap("artist" if is_artist else "album", 56, "#555562"))
            self.lbl_sticky_cover.setPixmap(IconRenderer.get_pixmap("artist" if is_artist else "album", 20, "#555562"))

        # Listeyi doldur
        self._render_song_rows(self._songs)

    def _render_song_rows(self, songs_to_show: List[dict]):
        self.track_model.clear()
        for song in songs_to_show:
            item = QStandardItem()
            item.setData(song, Qt.ItemDataRole.UserRole)
            self.track_model.appendRow(item)

    def _filter_detail_songs(self, text: str):
        from db import tr_lower
        q = tr_lower(text).strip()
        if not q:
            self._render_song_rows(self._songs)
            return
        filtered = [
            s for s in self._songs
            if q in tr_lower(s.get("title") or "") or q in tr_lower(s.get("artist") or "")
        ]
        self._render_song_rows(filtered)

    def set_playing_track(self, song_id: Optional[int], is_playing: bool):
        self.track_delegate.set_playing_track(song_id, is_playing)
        self.track_list.viewport().update()

    def set_accent_color(self, color: QColor):
        self.track_delegate.set_accent_color(color)
        self.track_list.viewport().update()

    def _on_track_clicked(self, index):
        song = index.data(Qt.ItemDataRole.UserRole)
        if not song:
            return
        pos = self.track_list.mapFromGlobal(QCursor.pos())
        rect = self.track_list.visualRect(index)
        if rect.right() - 100 <= pos.x() <= rect.right() - 65:
            self.song_favorite_toggled.emit(song)
            self.track_model.itemFromIndex(index).setData(song, Qt.ItemDataRole.UserRole)
            self.track_delegate.trigger_heart_pop(song.get("id"))
            self.track_list.viewport().update()
        else:
            self.song_clicked.emit(song)

    def _on_track_double_clicked(self, index):
        song = index.data(Qt.ItemDataRole.UserRole)
        if song:
            self.song_double_clicked.emit(song)

    def _on_edit_album_clicked(self):
        artist = self._songs[0].get("artist", "") if self._songs else ""
        self.edit_album_clicked.emit(self._name, artist, self._songs)

    def _show_album_more_menu(self):
        if getattr(self, "_item_type", "") != "album":
            return
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        act_edit = menu.addAction("Ayrıntıları düzenle…")
        act_add = menu.addAction("Albüme şarkı ekle…")
        menu.addSeparator()
        act_del = menu.addAction("Albümü kitaplıktan sil…")
        action = menu.exec(self.btn_more_album.mapToGlobal(self.btn_more_album.rect().bottomLeft()))
        if action == act_edit:
            self._on_edit_album_clicked()
        elif action == act_add:
            self.add_songs_to_album_clicked.emit(self._name)
        elif action == act_del:
            self.delete_album_clicked.emit(self._name, self._songs)

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if getattr(self, "_item_type", "") == "album":
            if obj is self.lbl_cover:
                if event.type() == QEvent.Type.Enter:
                    self._cover_edit_overlay.show()
                elif event.type() == QEvent.Type.Leave:
                    self._cover_edit_overlay.hide()
                elif event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick) and event.button() == Qt.MouseButton.LeftButton:
                    self._on_edit_album_clicked()
                    return True
            elif obj is self.lbl_name:
                if event.type() == QEvent.Type.Enter:
                    self.btn_title_pencil.show()
                elif event.type() == QEvent.Type.Leave:
                    self.btn_title_pencil.hide()
                elif event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick) and event.button() == Qt.MouseButton.LeftButton:
                    self._on_edit_album_clicked()
                    return True
        return super().eventFilter(obj, event)

    def _on_context_menu(self, pos):
        idx = self.track_list.indexAt(pos)
        if idx.isValid():
            song = idx.data(Qt.ItemDataRole.UserRole)
            if song:
                global_pos = self.track_list.viewport().mapToGlobal(pos)
                self.song_context_menu_requested.emit(song, global_pos)
