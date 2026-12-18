"""
Pikap - Sanallaştırılmış Kapak Duvarı Görünümü (Cover Wall View)
Kitaplık, Albümler ve Sanatçılar için 10.000+ öğede akıcı kaydırmalı QListView IconMode ızgarası.
"""

import os
import json
from collections import OrderedDict
from typing import List, Dict, Any, Optional, Set

from PySide6.QtWidgets import QListView, QStyledItemDelegate, QAbstractItemView, QStyle, QApplication
from PySide6.QtGui import (
    QPainter, QColor, QFont, QPixmap, QPainterPath, QBrush, QPen,
    QStandardItemModel, QStandardItem, QFontMetrics, QDrag
)
from PySide6.QtCore import Qt, Signal, QSize, QRectF, QPoint, QEvent, QMimeData
from ui.track_delegate import make_drag_pill_pixmap

from tagger import crop_to_square, get_fallback_cover_pixmap


_WALL_COVER_CACHE: OrderedDict[str, QPixmap] = OrderedDict()
_WALL_GLOW_CACHE: OrderedDict[str, QColor] = OrderedDict()
_MAX_WALL_CACHE = 500


def clear_wall_cover_cache():
    _WALL_COVER_CACHE.clear()
    _WALL_GLOW_CACHE.clear()


def _sample_wall_glow(pix: QPixmap) -> QColor:
    if pix is None or pix.isNull():
        return QColor("#FF4D5E")
    img = pix.toImage().scaled(10, 10, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    best = None
    best_score = -1.0
    for y in range(2, 8, 2):
        for x in range(2, 8, 2):
            c = img.pixelColor(x, y)
            v = c.valueF()
            s = c.saturationF()
            if v < 0.16:
                continue
            sc = (s * 1.7) + (v * 0.6)
            if sc > best_score:
                best_score = sc
                best = c
    if best is None:
        return QColor("#FF4D5E")
    hue = best.hue() if best.hue() >= 0 else 350
    return QColor.fromHsv(hue, int(max(120, min(230, best.saturation()))), int(max(165, min(245, best.value()))))


def _get_wall_cover_256(cover_path: Optional[str], title: str, subtitle: str):
    key = cover_path if (cover_path and os.path.exists(cover_path)) else f"__fb__{title}__{subtitle}"
    if key in _WALL_COVER_CACHE:
        _WALL_COVER_CACHE.move_to_end(key)
        glow = _WALL_GLOW_CACHE.get(key) or QColor("#FF4D5E")
        return _WALL_COVER_CACHE[key], glow

    pix = None
    if cover_path and os.path.exists(cover_path):
        raw = QPixmap(cover_path)
        if not raw.isNull():
            pix = crop_to_square(raw, 256)
    if pix is None:
        pix = get_fallback_cover_pixmap(title, subtitle, 256)

    glow = _sample_wall_glow(pix)
    _WALL_COVER_CACHE[key] = pix
    _WALL_GLOW_CACHE[key] = glow
    if len(_WALL_COVER_CACHE) > _MAX_WALL_CACHE:
        old_k, _ = _WALL_COVER_CACHE.popitem(last=False)
        _WALL_GLOW_CACHE.pop(old_k, None)
    return pix, glow


class CoverWallDelegate(QStyledItemDelegate):
    """150-200 px uyarlanabilir kart genişliği, 10 px köşe, hover'da 2 px yükselme & oynat butonu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._card_w: int = 172
        self._card_h: int = 228
        self._hovered_row: int = -1
        self._accent_color: QColor = QColor("#FF4D5E")
        self._playing_id: Optional[int] = None
        self._upscaled_ids: Set[int] = set()
        self._light_mode: bool = False

    def set_card_size(self, w: int, h: int):
        self._card_w = w
        self._card_h = h

    def set_hovered_row(self, row: int):
        if self._hovered_row != row:
            self._hovered_row = row

    def set_accent_color(self, color: QColor):
        self._accent_color = color

    def set_playing_id(self, song_id: Optional[int]):
        self._playing_id = song_id

    def set_upscaled_ids(self, ids: Set[int]):
        self._upscaled_ids = ids

    def set_light_mode(self, is_light: bool):
        self._light_mode = is_light

    def sizeHint(self, option, index) -> QSize:
        return QSize(self._card_w, self._card_h)

    def play_button_rect(self, item_rect: QRectF) -> QRectF:
        card_rect = QRectF(item_rect.x() + 2, item_rect.y() + 4, item_rect.width() - 4, item_rect.height() - 6)
        cover_size = card_rect.width() - 12
        cover_rect = QRectF(card_rect.x() + 6, card_rect.y() + 6, cover_size, cover_size)
        return QRectF(cover_rect.right() - 42, cover_rect.bottom() - 42, 38, 38)

    def paint(self, painter: QPainter, option, index):
        data = index.data(Qt.ItemDataRole.UserRole)
        if not data:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        is_hovered = (index.row() == self._hovered_row)
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)

        rect = QRectF(option.rect)
        y_shift = -2.0 if is_hovered else 0.0
        card_rect = QRectF(rect.x() + 2, rect.y() + 4 + y_shift, rect.width() - 4, rect.height() - 6)

        # Kart arka planı (hover veya seçiliyse hafif vurgu)
        if is_selected:
            bg = QColor(self._accent_color.red(), self._accent_color.green(), self._accent_color.blue(), 42)
            border = self._accent_color
        elif is_hovered:
            bg = QColor("#E5E5EA") if self._light_mode else QColor(255, 255, 255, 16)
            border = QColor(0, 0, 0, 28) if self._light_mode else QColor(255, 255, 255, 36)
        else:
            bg = QColor("#FFFFFF") if self._light_mode else QColor(255, 255, 255, 6)
            border = QColor(0, 0, 0, 15) if self._light_mode else QColor(255, 255, 255, 12)

        path = QPainterPath()
        path.addRoundedRect(card_rect, 12, 12)
        painter.fillPath(path, QBrush(bg))
        painter.setPen(QPen(border, 1.0))
        painter.drawPath(path)

        # 1:1 Kapak (köşe 10 px)
        cover_size = card_rect.width() - 12
        cover_rect = QRectF(card_rect.x() + 6, card_rect.y() + 6, cover_size, cover_size)

        kind = data.get("_wall_kind", "song")
        if kind == "artist":
            title = data.get("artist_name") or "Bilinmeyen Sanatçı"
            subtitle = f"{data.get('song_count', 0)} şarkı"
        elif kind == "album":
            title = data.get("album_name") or "Bilinmeyen Albüm"
            subtitle = data.get("artist_name") or f"{data.get('song_count', 0)} şarkı"
        else:
            title = data.get("title") or "Bilinmeyen Başlık"
            subtitle = data.get("artist") or "Pikap"

        pix, glow_col = _get_wall_cover_256(data.get("cover_path"), title, subtitle)

        # Kapak Altı Renkli Ortam Gölgesi
        alphas = (40, 24, 12) if (is_hovered or is_selected) else (18, 10, 5)
        painter.setPen(Qt.PenStyle.NoPen)
        for idx_g, (pad, dy, rad) in enumerate(((1.5, 2.5, 11.0), (3.5, 4.5, 12.5), (5.5, 6.5, 14.0))):
            painter.setBrush(QBrush(QColor(glow_col.red(), glow_col.green(), glow_col.blue(), alphas[idx_g])))
            painter.drawRoundedRect(
                cover_rect.adjusted(-pad, -pad * 0.2 + dy, pad, pad * 0.5 + dy),
                rad, rad
            )

        cov_clip = QPainterPath()
        cov_clip.addRoundedRect(cover_rect, 10, 10)
        painter.save()
        painter.setClipPath(cov_clip)
        painter.drawPixmap(cover_rect.toRect(), pix)
        painter.restore()

        # Düşük kalite / Şişirilmiş rozeti (sadece şarkılarda)
        if kind == "song":
            sid = data.get("id")
            br = int(data.get("bitrate") or 0)
            is_lq = (0 < br < 128) or (sid in self._upscaled_ids)
            if is_lq:
                badge_rect = QRectF(cover_rect.x() + 6, cover_rect.y() + 6, 32, 16)
                bp = QPainterPath()
                bp.addRoundedRect(badge_rect, 4, 4)
                painter.fillPath(bp, QColor(245, 158, 11, 215))
                painter.setPen(QColor("#111113"))
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, "UPS" if sid in self._upscaled_ids else "LQ")

        # Hover'da sağ altta vurgu renginde yuvarlak oynat butonu
        if is_hovered or (kind == "song" and data.get("id") == self._playing_id):
            btn_r = QRectF(cover_rect.right() - 40, cover_rect.bottom() - 40, 34, 34)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self._accent_color))
            painter.drawEllipse(btn_r)
            # Beyaz üçgen Play ikonu
            cx, cy = btn_r.center().x(), btn_r.center().y()
            tri = QPainterPath()
            tri.moveTo(cx - 4, cy - 6)
            tri.lineTo(cx + 7, cy)
            tri.lineTo(cx - 4, cy + 6)
            tri.closeSubpath()
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawPath(tri)

        # Başlık & Sanatçı metni ("..." ile kesilir)
        text_x = card_rect.x() + 8
        text_w = int(card_rect.width() - 16)
        title_y = cover_rect.bottom() + 8

        f_title = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        painter.setFont(f_title)
        title_color = self._accent_color if (kind == "song" and data.get("id") == self._playing_id) else (
            QColor("#141416") if self._light_mode else QColor("#F5F5F7")
        )
        painter.setPen(title_color)
        elided_title = QFontMetrics(f_title).elidedText(title, Qt.TextElideMode.ElideRight, text_w)
        painter.drawText(QRectF(text_x, title_y, text_w, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_title)

        f_sub = QFont("Segoe UI", 9)
        painter.setFont(f_sub)
        painter.setPen(QColor("#6B6B73") if self._light_mode else QColor("#A1A1AA"))
        elided_sub = QFontMetrics(f_sub).elidedText(subtitle, Qt.TextElideMode.ElideRight, text_w)
        painter.drawText(QRectF(text_x, title_y + 19, text_w, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_sub)

        painter.restore()


class CoverWallView(QListView):
    """Sanallaştırılmış Kapak Duvarı ListView."""

    song_play_requested = Signal(dict)
    album_or_artist_clicked = Signal(str, str)  # (kind, name)
    album_or_artist_play_requested = Signal(str, str)  # (kind, name)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setWordWrap(False)
        self.setSpacing(12)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setStyleSheet("QListView { background: transparent; border: none; padding: 12px 20px; }")

        self.wall_model = QStandardItemModel(self)
        self.setModel(self.wall_model)

        self.wall_delegate = CoverWallDelegate(self)
        self.setItemDelegate(self.wall_delegate)

        self._items_data: List[Dict[str, Any]] = []
        self._kind: str = "song"
        self._drag_start_pos: Optional[QPoint] = None

        self.entered.connect(self._on_entered)
        self.clicked.connect(self._on_clicked)
        self.doubleClicked.connect(self._on_double_clicked)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if (event.buttons() & Qt.MouseButton.LeftButton) and self._drag_start_pos is not None:
            if (event.position().toPoint() - self._drag_start_pos).manhattanLength() >= max(10, QApplication.startDragDistance()):
                idx = self.indexAt(self._drag_start_pos)
                self._drag_start_pos = None
                if idx.isValid():
                    data = idx.data(Qt.ItemDataRole.UserRole) or {}
                    kind = data.get("_wall_kind", "song")
                    mime = QMimeData()
                    if kind == "song":
                        sel = self.selectedIndexes() or [idx]
                        ids = []
                        for si in sel:
                            sd = si.data(Qt.ItemDataRole.UserRole)
                            if sd and sd.get("id") is not None and sd["id"] not in ids:
                                ids.append(int(sd["id"]))
                        if ids:
                            mime.setData("application/x-pikap-songs", json.dumps(ids).encode("utf-8"))
                            lbl = data.get("title", "1 Şarkı") if len(ids) == 1 else f"{len(ids)} şarkı"
                            drag = QDrag(self)
                            drag.setMimeData(mime)
                            drag.setPixmap(make_drag_pill_pixmap(lbl, self.wall_delegate._accent_color))
                            drag.setHotSpot(QPoint(16, 16))
                            drag.exec(Qt.DropAction.CopyAction)
                            return
                    else:
                        name = data.get("artist_name") if kind == "artist" else data.get("album_name")
                        if name is not None:
                            mime.setData("application/x-pikap-entity", json.dumps({"kind": kind, "name": name}).encode("utf-8"))
                            drag = QDrag(self)
                            drag.setMimeData(mime)
                            drag.setPixmap(make_drag_pill_pixmap(str(name or "Albüm"), self.wall_delegate._accent_color))
                            drag.setHotSpot(QPoint(16, 16))
                            drag.exec(Qt.DropAction.CopyAction)
                            return
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.wall_delegate.set_hovered_row(-1)
        self.viewport().update()
        super().leaveEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_adaptive_card_size()

    def _update_adaptive_card_size(self):
        vw = max(320, self.viewport().width() - 40)
        spacing = self.spacing()
        # 150-200 px aralığında hedef kart genişliği
        cols = max(2, vw // (180 + spacing))
        card_w = (vw - (cols - 1) * spacing) // cols
        card_w = max(150, min(200, card_w))
        card_h = card_w + 52
        self.wall_delegate.set_card_size(card_w, card_h)
        self.setGridSize(QSize(card_w + spacing, card_h + spacing))

    def _on_entered(self, index):
        self.wall_delegate.set_hovered_row(index.row())
        self.viewport().update()

    def set_items(self, items: List[Dict[str, Any]], kind: str = "song"):
        self._kind = kind
        self._items_data = items
        self.wall_model.clear()
        for row_data in items:
            d = dict(row_data)
            d["_wall_kind"] = kind
            it = QStandardItem()
            it.setData(d, Qt.ItemDataRole.UserRole)
            self.wall_model.appendRow(it)
        self._update_adaptive_card_size()

    def set_accent_color(self, color: QColor):
        self.wall_delegate.set_accent_color(color)
        self.viewport().update()

    def set_playing_id(self, song_id: Optional[int]):
        self.wall_delegate.set_playing_id(song_id)
        self.viewport().update()

    def set_upscaled_ids(self, ids: Set[int]):
        self.wall_delegate.set_upscaled_ids(ids)
        self.viewport().update()

    def _on_clicked(self, index):
        data = index.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind = data.get("_wall_kind", "song")
        rect = QRectF(self.visualRect(index))
        pos = self.viewport().mapFromGlobal(self.cursor().pos())
        on_play_btn = self.wall_delegate.play_button_rect(rect).contains(pos)

        if kind == "artist":
            name = data.get("artist_name", "")
            if on_play_btn:
                self.album_or_artist_play_requested.emit("artist", name)
            else:
                self.album_or_artist_clicked.emit("artist", name)
        elif kind == "album":
            name = data.get("album_name", "")
            if on_play_btn:
                self.album_or_artist_play_requested.emit("album", name)
            else:
                self.album_or_artist_clicked.emit("album", name)
        else:
            if on_play_btn:
                self.song_play_requested.emit(data)

    def _on_double_clicked(self, index):
        data = index.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        if data.get("_wall_kind", "song") == "song":
            self.song_play_requested.emit(data)
