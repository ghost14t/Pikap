"""
Pikap - Modern Şarkı Tablosu Delegate'i
Apple Music & Spotify standartlarında 56 px satır yüksekliği,
hover'da beliren Play ikonu ve kalp, çalan parçada hareketli ses çubukları.
"""

import os
import json
import math
from collections import OrderedDict
from typing import Optional, Dict, List
from PySide6.QtWidgets import (
    QStyledItemDelegate, QStyleOptionViewItem, QStyle, QListView, QApplication, QWidget
)
from PySide6.QtGui import (
    QPainter, QColor, QFont, QPen, QBrush, QPixmap,
    QPainterPath, QCursor, QDrag
)
from PySide6.QtCore import (
    Qt, QRectF, QPointF, QPoint, QModelIndex, QSize, QTimer,
    QVariantAnimation, QEasingCurve, QMimeData, Signal
)

from ui.icons import IconRenderer
from ui.theme import is_light_mode
from tagger import crop_to_square, get_fallback_cover_pixmap


def format_duration_sec(sec: int) -> str:
    if sec <= 0:
        return "0:00"
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


class ModernTrackDelegate(QStyledItemDelegate):
    """56 px satırlı modern şarkı listesi delegate'i (LRU kapak önbelleği ve seçilebilir sütunlar)."""

    _cover_cache: "OrderedDict[str, QPixmap]" = OrderedDict()
    _MAX_CACHE = 400

    def __init__(self, parent=None):
        super().__init__(parent)
        self.playing_song_id: Optional[int] = None
        self.is_playing: bool = False
        self.accent_color = QColor("#FF4D5E")
        self.hovered_row: int = -1
        self.visible_columns: Dict[str, bool] = {
            "year": False,
            "genre": False,
            "bitrate": False,
            "rating": True,
        }
        self._upscaled_ids: set = set()

        # Ses çubukları animasyon zamanlayıcısı (30 FPS)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._on_anim_tick)
        self._anim_phase: float = 0.0

        # Favori kalp "Pop" mikro-animasyonu (1.0 -> 1.40 -> 1.0 + vurgu halkası)
        self._pop_song_id: Optional[int] = None
        self._pop_progress: float = 0.0
        self._pop_scale: float = 1.0
        self._pop_anim = QVariantAnimation(self)
        self._pop_anim.setDuration(280)
        self._pop_anim.setStartValue(0.0)
        self._pop_anim.setEndValue(1.0)
        self._pop_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pop_anim.valueChanged.connect(self._on_heart_pop_step)
        self._pop_anim.finished.connect(self._on_heart_pop_done)

    def trigger_heart_pop(self, song_id: Optional[int]):
        if song_id is None:
            return
        self._pop_song_id = song_id
        self._pop_progress = 0.0
        self._pop_scale = 1.0
        self._pop_anim.stop()
        self._pop_anim.start()

    def _on_heart_pop_step(self, val):
        t = float(val)
        self._pop_progress = t
        self._pop_scale = 1.0 + 0.40 * math.sin(math.pi * t)
        if self.parent() and hasattr(self.parent(), "viewport"):
            self.parent().viewport().update()

    def _on_heart_pop_done(self):
        self._pop_song_id = None
        self._pop_progress = 0.0
        self._pop_scale = 1.0
        if self.parent() and hasattr(self.parent(), "viewport"):
            self.parent().viewport().update()

    def set_upscaled_ids(self, ids: set):
        self._upscaled_ids = set(ids)
        if self.parent():
            self.parent().viewport().update()

    def set_visible_columns(self, cols: Dict[str, bool]):
        self.visible_columns.update(cols)
        if self.parent():
            self.parent().viewport().update()

    def set_playing_track(self, song_id: Optional[int], is_playing: bool):
        self.playing_song_id = song_id
        self.is_playing = is_playing
        if is_playing:
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()

        if self.parent():
            self.parent().viewport().update()

    def set_accent_color(self, color: QColor):
        self.accent_color = color
        if self.parent():
            self.parent().viewport().update()

    def set_hovered_row(self, row: int):
        if self.hovered_row != row:
            self.hovered_row = row
            if self.parent():
                self.parent().viewport().update()

    def _on_anim_tick(self):
        self._anim_phase += 0.20
        if self.parent():
            self.parent().viewport().update()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        if self.parent() and hasattr(self.parent(), "viewport"):
            vw = self.parent().viewport().width()
            if vw > 100:
                return QSize(vw, 56)
        w = option.rect.width() if option and hasattr(option, "rect") and option.rect.isValid() and option.rect.width() > 0 else 200
        return QSize(w, 56)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        song = index.data(Qt.ItemDataRole.UserRole)
        if not song:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = option.rect
        x = float(rect.x())
        y = float(rect.y())
        w = float(rect.width())
        h = float(rect.height())

        row = index.row()
        is_hover = (row == self.hovered_row)
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        song_id = song.get("id")
        is_current = (self.playing_song_id is not None and song_id == self.playing_song_id)

        # 1. Satır Arka Planı
        bg_rect = QRectF(x + 4, y + 2, w - 8, h - 4)
        is_l = is_light_mode()
        if is_selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 18) if is_l else QColor("#232328")))
            painter.drawRoundedRect(bg_rect, 8, 8)
        elif is_hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 10) if is_l else QColor("#1B1B1F")))
            painter.drawRoundedRect(bg_rect, 8, 8)

        # 2. Sütun # / Play İkonu / Ses Çubukları (Genişlik: 40px)
        col_idx_w = 40.0
        center_idx_x = x + 10 + (col_idx_w / 2.0)
        center_y = y + (h / 2.0)

        if is_hover:
            # Çalan şarkı üzerindeyken Duraklat, diğerlerinde Oynat ikonu göster
            icon_name = "pause" if (is_current and self.is_playing) else "play"
            hover_pix = IconRenderer.get_pixmap(icon_name, 16, "#1C1C1E" if is_l else "#FFFFFF")
            painter.drawPixmap(int(center_idx_x - 8), int(center_y - 8), hover_pix)
        elif is_current:
            # Çalan satırda 4 çubuklu akıcı mini ekolayzır
            bar_color = QColor(self.accent_color)
            import math
            heights = []
            for b_idx in range(4):
                if self.is_playing:
                    wave = math.sin(self._anim_phase * 1.15 + (b_idx * 1.35))
                    wave2 = math.cos(self._anim_phase * 0.75 - (b_idx * 0.9))
                    bh = 4.0 + (abs(wave * 0.65 + wave2 * 0.35) * 11.0)
                else:
                    bh = (4.5, 8.0, 5.5, 3.5)[b_idx]
                heights.append(bh)

            # Hafif arka parıltı (oynatılıyorken)
            if self.is_playing:
                glow = QColor(bar_color)
                glow.setAlpha(45)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(glow))
                painter.drawRoundedRect(QRectF(center_idx_x - 10, center_y - 9, 20, 18), 5.0, 5.0)
            else:
                bar_color.setAlpha(190)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bar_color))
            for b_idx, bh in enumerate(heights):
                bx = center_idx_x - 7.5 + (b_idx * 4.2)
                painter.drawRoundedRect(QRectF(bx, center_y - (bh / 2.0), 2.4, bh), 1.2, 1.2)
        else:
            # Normal sıra numarası
            painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Medium))
            painter.setPen(QColor("#6B6B73"))
            painter.drawText(QRectF(x + 10, y, col_idx_w, h), Qt.AlignmentFlag.AlignCenter, str(row + 1))

        # 3. Şarkı Kapağı (44x44 px, 6 px köşe yuvarlatma)
        cover_x = x + 10 + col_idx_w + 4
        cover_y = y + 6
        cover_rect = QRectF(cover_x, cover_y, 44, 44)

        cover_path = song.get("cover_path")
        pix = self._get_cached_cover(cover_path, song.get("title", ""), song.get("artist", ""))

        path = QPainterPath()
        path.addRoundedRect(cover_rect, 6, 6)
        painter.save()
        painter.setClipPath(path)
        painter.drawPixmap(int(cover_x), int(cover_y), 44, 44, pix)
        painter.restore()

        # 4. Şarkı Başlığı ve Sanatçı
        text_x = cover_x + 44 + 14
        extra_w = 0.0
        if self.visible_columns.get("rating", True) and w > 760:
            extra_w += 78.0
        if self.visible_columns.get("year") and w > 840:
            extra_w += 52.0
        if self.visible_columns.get("genre") and w > 920:
            extra_w += 95.0
        if self.visible_columns.get("bitrate") and w > 1000:
            extra_w += 62.0

        # Sağdan süre ve kalp için yer bırak: ~120px + ekstra sütunlar
        right_reserved = 120.0 + extra_w
        album_w = 175.0 if w > 650 else 0.0
        title_max_w = max(100.0, w - text_x - right_reserved - album_w)

        title = song.get("title") or "Bilinmeyen Başlık"
        artist = song.get("artist") or "Bilinmeyen sanatçı"

        # Başlık rengi: Çalıyorsa vurgu rengi, değilse beyaz
        painter.setFont(QFont("Segoe UI", 12.5, QFont.Weight.DemiBold))
        painter.setPen(self.accent_color if is_current else (QColor("#1C1C1E") if is_l else QColor("#F5F5F7")))
        title_rect = QRectF(text_x, y + 10, title_max_w, 18)
        elided_title = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, int(title_max_w))
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_title)

        # Sanatçı rengi (ikincil gri) + düşük kalite / şişirilmiş rozeti
        br = int(song.get("bitrate") or 0)
        is_upscaled = song_id in self._upscaled_ids
        is_lq = (0 < br < 128) or is_upscaled
        badge_w = 34.0 if is_lq else 0.0
        if is_lq:
            b_rect = QRectF(text_x, y + 30, 28, 14)
            bp = QPainterPath()
            bp.addRoundedRect(b_rect, 3, 3)
            painter.fillPath(bp, QColor(245, 158, 11, 200))
            painter.setFont(QFont("Segoe UI", 7.5, QFont.Weight.Bold))
            painter.setPen(QColor("#111113"))
            painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, "UPS" if is_upscaled else "LQ")

        painter.setFont(QFont("Segoe UI", 11.5, QFont.Weight.Normal))
        painter.setPen(QColor("#636366") if is_l else QColor("#A1A1AA"))
        artist_rect = QRectF(text_x + badge_w, y + 29, max(40.0, title_max_w - badge_w), 16)
        elided_artist = painter.fontMetrics().elidedText(artist, Qt.TextElideMode.ElideRight, int(max(40.0, title_max_w - badge_w)))
        painter.drawText(artist_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_artist)

        # 5. Albüm Adı Sütunu
        album_x = text_x + title_max_w + 16
        album = song.get("album") or ""
        if album and w > 650:
            painter.setFont(QFont("Segoe UI", 11.5, QFont.Weight.Normal))
            painter.setPen(QColor("#636366") if is_l else QColor("#A1A1AA"))
            album_rect = QRectF(album_x, y, album_w - 20, h)
            elided_album = painter.fontMetrics().elidedText(album, Qt.TextElideMode.ElideRight, int(album_w - 20))
            painter.drawText(album_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_album)

        # 5b. Opsiyonel Sütunlar (Tür, Yıl, Bit Hızı, Yıldız Puanı)
        cur_right = x + w - 105.0
        if self.visible_columns.get("rating", True) and w > 760:
            rating = int(song.get("rating") or 0)
            if rating > 0 or is_hover:
                stars = ("★" * rating) + ("☆" * (5 - rating))
                painter.setFont(QFont("Segoe UI", 10))
                painter.setPen(QColor("#F59E0B") if rating > 0 else QColor("#52525B"))
                painter.drawText(QRectF(cur_right - 74, y, 70, h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, stars)
            cur_right -= 78.0

        if self.visible_columns.get("bitrate") and w > 1000:
            br = int(song.get("bitrate") or 0)
            if br > 0:
                painter.setFont(QFont("Segoe UI", 10))
                painter.setPen(QColor("#71717A"))
                painter.drawText(QRectF(cur_right - 58, y, 54, h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{br}k")
            cur_right -= 62.0

        if self.visible_columns.get("year") and w > 840:
            yr = str(song.get("year") or "")
            if yr:
                painter.setFont(QFont("Segoe UI", 10.5))
                painter.setPen(QColor("#A1A1AA"))
                painter.drawText(QRectF(cur_right - 48, y, 44, h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, yr)
            cur_right -= 52.0

        if self.visible_columns.get("genre") and w > 920:
            gn = str(song.get("genre") or "")
            if gn:
                painter.setFont(QFont("Segoe UI", 10.5))
                painter.setPen(QColor("#A1A1AA"))
                elided_gn = painter.fontMetrics().elidedText(gn, Qt.TextElideMode.ElideRight, 90)
                painter.drawText(QRectF(cur_right - 92, y, 90, h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_gn)

        # 6. Favori Kalp İkonu (Pop mikro-animasyonu destekli)
        is_fav = bool(song.get("favorite"))
        heart_x = x + w - 90.0
        is_popping = (self._pop_song_id is not None and song_id == self._pop_song_id and self._pop_progress > 0.0)
        if is_fav or is_hover or is_popping:
            cx_h = heart_x + 8.0
            cy_h = center_y
            if is_popping:
                ring_r = 7.0 + (11.0 * self._pop_progress)
                ring_alpha = int(145 * (1.0 - self._pop_progress))
                if ring_alpha > 0:
                    ring_col = QColor(self.accent_color)
                    ring_col.setAlpha(ring_alpha)
                    painter.setPen(QPen(ring_col, 1.8))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(cx_h, cy_h), ring_r, ring_r)

            heart_color = self.accent_color if is_fav else QColor("#A1A1AA")
            icon_name = "heart_filled" if is_fav else "heart"
            draw_sz = int(round(16.0 * (self._pop_scale if is_popping else 1.0)))
            heart_pix = IconRenderer.get_pixmap(icon_name, max(12, draw_sz), heart_color)
            painter.drawPixmap(int(round(cx_h - draw_sz / 2.0)), int(round(cy_h - draw_sz / 2.0)), heart_pix)

        # 7. Süre Sütunu (Sağa dayalı)
        duration_ms = song.get("duration", 0)
        dur_str = format_duration_sec(duration_ms // 1000)
        painter.setFont(QFont("Segoe UI", 11.5, QFont.Weight.Normal))
        painter.setPen(QColor("#6B6B73"))
        dur_rect = QRectF(x + w - 65, y, 45, h)
        painter.drawText(dur_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, dur_str)

        painter.restore()

    def _get_cached_cover(self, cover_path: Optional[str], title: str = "", artist: str = "") -> QPixmap:
        if not cover_path or not os.path.exists(cover_path):
            return get_fallback_cover_pixmap(title, artist, 88)

        if cover_path in self._cover_cache:
            self._cover_cache.move_to_end(cover_path)
            return self._cover_cache[cover_path]

        pix = QPixmap(cover_path)
        if not pix.isNull():
            squared = crop_to_square(pix, 88, trim_border_percent=0.03)
            self._cover_cache[cover_path] = squared
            if len(self._cover_cache) > self._MAX_CACHE:
                self._cover_cache.popitem(last=False)
            return squared
        else:
            return get_fallback_cover_pixmap(title, artist, 88)


def make_drag_pill_pixmap(label: str, accent_color: QColor = QColor("#FF4D5E")) -> QPixmap:
    """Sürükleme sırasında imlecin yanında görünen yarı saydam modern hap etiket çizer."""
    font = QFont("Segoe UI", 10, QFont.Weight.Bold)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(font)
    text = label if len(label) <= 34 else (label[:33] + "…")
    tw = fm.horizontalAdvance(text)
    w = max(90, tw + 34)
    h = 32
    pix = QPixmap(w, h)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
    p.setBrush(QBrush(QColor(24, 24, 29, 235)))
    p.setPen(QPen(accent_color, 1.5))
    p.drawRoundedRect(rect, 15.0, 15.0)

    # Sol küçük vurgu noktası
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(accent_color))
    p.drawEllipse(QPointF(14.0, h / 2.0), 4.0, 4.0)

    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(24.0, 0.0, w - 32.0, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
    p.end()
    return pix


class DraggableTrackListView(QListView):
    """
    Sol menüdeki çalma listelerine şarkı sürüklemeyi ve çalma listesi görünümündeyken
    satırları sürükleyerek yeniden sıralamayı destekleyen QListView.
    """

    tracks_reordered = Signal(list)  # Yeni sıralı [song_id, ...] listesi

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_start_pos: Optional[QPoint] = None
        self._reorder_enabled: bool = False
        self._drop_indicator_y: Optional[int] = None
        self._accent_color = QColor("#FF4D5E")

    def set_accent_color(self, color: QColor):
        self._accent_color = QColor(color)

    def set_reorder_enabled(self, enabled: bool):
        self._reorder_enabled = bool(enabled)
        self.setAcceptDrops(self._reorder_enabled)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if (event.buttons() & Qt.MouseButton.LeftButton) and self._drag_start_pos is not None:
            dist = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
            if dist >= max(10, QApplication.startDragDistance()):
                self._start_song_drag()
                self._drag_start_pos = None
                return
        super().mouseMoveEvent(event)

    def _start_song_drag(self):
        indexes = self.selectedIndexes()
        if not indexes and self._drag_start_pos is not None:
            idx_at = self.indexAt(self._drag_start_pos)
            if idx_at.isValid():
                indexes = [idx_at]
        songs = []
        seen = set()
        for idx in sorted(indexes, key=lambda i: i.row()):
            s = idx.data(Qt.ItemDataRole.UserRole)
            if s and s.get("id") is not None and s["id"] not in seen:
                seen.add(s["id"])
                songs.append(s)
        if not songs:
            return

        ids = [int(s["id"]) for s in songs]
        mime = QMimeData()
        mime.setData("application/x-pikap-songs", json.dumps(ids).encode("utf-8"))

        from i18n import get_language
        is_en = (get_language() == "en")
        if len(songs) == 1:
            lbl = songs[0].get("title") or ("1 Song" if is_en else "1 Şarkı")
        else:
            lbl = f"{len(songs)} songs" if is_en else f"{len(songs)} şarkı"

        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(make_drag_pill_pixmap(lbl, self._accent_color))
        drag.setHotSpot(QPoint(16, 16))
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)

    def _compute_drop_row(self, pos: QPoint) -> int:
        model = self.model()
        total = model.rowCount() if model else 0
        if total == 0:
            return 0
        idx = self.indexAt(pos)
        if not idx.isValid():
            return total
        rect = self.visualRect(idx)
        if pos.y() > rect.center().y():
            return idx.row() + 1
        return idx.row()

    def dragEnterEvent(self, event):
        if self._reorder_enabled and event.source() is self and event.mimeData().hasFormat("application/x-pikap-songs"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._reorder_enabled and event.source() is self and event.mimeData().hasFormat("application/x-pikap-songs"):
            pos = event.position().toPoint()
            target_row = self._compute_drop_row(pos)
            model = self.model()
            total = model.rowCount() if model else 0
            if total > 0:
                if target_row < total:
                    r = self.visualRect(model.index(target_row, 0))
                    self._drop_indicator_y = r.top()
                else:
                    r = self.visualRect(model.index(total - 1, 0))
                    self._drop_indicator_y = r.bottom()
                self.viewport().update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._drop_indicator_y = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._drop_indicator_y = None
        self.viewport().update()
        if not (self._reorder_enabled and event.source() is self and event.mimeData().hasFormat("application/x-pikap-songs")):
            event.ignore()
            return
        try:
            moved_ids = [int(x) for x in json.loads(bytes(event.mimeData().data("application/x-pikap-songs")).decode("utf-8"))]
        except Exception:
            event.ignore()
            return

        model = self.model()
        if not model or not moved_ids:
            event.ignore()
            return

        target_row = self._compute_drop_row(event.position().toPoint())
        all_songs: List[dict] = []
        for r in range(model.rowCount()):
            s = model.index(r, 0).data(Qt.ItemDataRole.UserRole)
            if s:
                all_songs.append(s)

        moved_set = set(moved_ids)
        moving_songs = [s for s in all_songs if s.get("id") in moved_set]
        before_count = sum(1 for s in all_songs[:target_row] if s.get("id") not in moved_set)
        remaining = [s for s in all_songs if s.get("id") not in moved_set]
        new_list = remaining[:before_count] + moving_songs + remaining[before_count:]

        new_ids = [int(s["id"]) for s in new_list if s.get("id") is not None]
        old_ids = [int(s["id"]) for s in all_songs if s.get("id") is not None]
        if new_ids and new_ids != old_ids:
            self.tracks_reordered.emit(new_ids)
        event.acceptProposedAction()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_indicator_y is not None:
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            y = float(self._drop_indicator_y)
            vw = float(self.viewport().width())
            p.setPen(QPen(self._accent_color, 2.2))
            p.drawLine(QPointF(12.0, y), QPointF(vw - 12.0, y))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(self._accent_color))
            p.drawEllipse(QPointF(12.0, y), 4.0, 4.0)
            p.end()


class AZFastScroller(QWidget):
    """A–Z Hızlı Atlama Çubuğu (Fast Scroller)."""

    letter_selected = Signal(str)

    LETTERS = list("ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ#")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(18)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._active_idx: int = -1
        self._accent = QColor("#FF4D5E")

    def set_accent_color(self, color: QColor):
        self._accent = QColor(color)
        self.update()

    def _idx_for_y(self, y: float) -> int:
        h = max(1.0, float(self.height()))
        idx = int((y / h) * len(self.LETTERS))
        return max(0, min(len(self.LETTERS) - 1, idx))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._idx_for_y(event.position().y())
            self._active_idx = idx
            self.letter_selected.emit(self.LETTERS[idx])
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            idx = self._idx_for_y(event.position().y())
            if idx != self._active_idx:
                self._active_idx = idx
                self.letter_selected.emit(self.LETTERS[idx])
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._active_idx = -1
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        step = h / float(len(self.LETTERS))
        p.setFont(QFont("Segoe UI", 7.5, QFont.Weight.Bold))
        for i, ch in enumerate(self.LETTERS):
            r = QRectF(0.0, i * step, w, step)
            p.setPen(self._accent if i == self._active_idx else QColor(161, 161, 170, 170))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, ch)
        p.end()
