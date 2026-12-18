"""
Pikap - Modern Ana Sayfa (Home View)
Spotify standartlarında saate göre selamlama, 2x4 hızlı erişim kartları,
2 px hover kalkma animasyonu ve yatay kart şeritleri.
"""

from datetime import datetime
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea,
    QFrame, QPushButton, QGridLayout, QDialog, QLineEdit
)
from PySide6.QtGui import QPainter, QColor, QFont, QPixmap, QPainterPath, QCursor, QBrush, QPen
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize

from ui.icons import IconRenderer
from ui.theme import is_light_mode, colors as theme_colors
from ui.toggle import AnimatedToggle
from tagger import crop_to_square, get_fallback_cover_pixmap


def make_playlist_collage_pixmap(cover_paths: List[str], title: str = "", size: int = 140) -> QPixmap:
    """Özel kapağı olmayan sabitlenmiş çalma listeleri için ilk 4 şarkıdan 2x2 kolaj kapak üretir."""
    valid = [p for p in (cover_paths or []) if p]
    if not valid:
        return get_fallback_cover_pixmap(title, "Playlist", size)
    if len(valid) == 1:
        px = QPixmap(valid[0])
        return crop_to_square(px, size) if not px.isNull() else get_fallback_cover_pixmap(title, "Playlist", size)

    out = QPixmap(size, size)
    out.fill(QColor("#1B1B1F"))
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    half = size // 2
    slots = [(0, 0), (half, 0), (0, half), (half, half)]
    for idx, (ox, oy) in enumerate(slots):
        src = valid[idx % len(valid)]
        tile = QPixmap(src)
        if not tile.isNull():
            sq = crop_to_square(tile, half)
            p.drawPixmap(ox, oy, half, half, sq)
        else:
            fb = get_fallback_cover_pixmap(title, str(idx), half)
            p.drawPixmap(ox, oy, half, half, fb)
    p.end()
    return out


class HomeLayoutDialog(QDialog):
    """Ana Sayfa bölüm görünürlüğü ve özel isimlendirme yöneticisi (HomeLayoutStore)."""

    layout_saved = Signal(list)

    def __init__(self, config: List[Dict[str, Any]], is_en: bool = False, parent=None):
        super().__init__(parent)
        self._config = [dict(c) for c in config]
        self._is_en = is_en
        self._rows: List[tuple] = []
        self.setWindowTitle("Customize Home" if is_en else "Ana Sayfayı Özelleştir")
        self.setFixedSize(480, 470)
        self.setStyleSheet("""
            QDialog { background-color: #141416; border: 1px solid rgba(255,255,255,0.12); border-radius: 14px; }
            QLabel { color: #F5F5F7; background: transparent; }
            QLineEdit { background: #1B1B1F; color: #FFFFFF; border: 1px solid rgba(255,255,255,0.12); border-radius: 7px; padding: 6px 10px; font-size: 13px; }
        """)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(10)

        t = QLabel("Home Sections & Custom Names" if self._is_en else "Ana Sayfa Bölümleri ve Başlıklar", self)
        t.setStyleSheet("font-size: 17px; font-weight: 800;")
        root.addWidget(t)

        sub = QLabel(
            "Toggle sections on/off and rename any section." if self._is_en
            else "İstediğiniz bölümleri açıp kapatabilir ve başlıklarını yeniden adlandırabilirsiniz.",
            self
        )
        sub.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        root.addWidget(sub)

        for cfg in self._config:
            row = QHBoxLayout()
            row.setSpacing(10)
            key_name = "title_en" if self._is_en else "title_tr"
            inp = QLineEdit(cfg.get(key_name, ""), self)
            row.addWidget(inp, stretch=1)

            tg = AnimatedToggle(self)
            tg.setChecked(bool(cfg.get("visible", True)))
            row.addWidget(tg)
            root.addLayout(row)
            self._rows.append((cfg, key_name, inp, tg))

        bot = QHBoxLayout()
        btn_rst = QPushButton("Reset" if self._is_en else "Varsayılana Dön", self)
        btn_rst.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rst.setStyleSheet("QPushButton { background: transparent; color: #A1A1AA; border: 1px solid rgba(255,255,255,0.12); border-radius: 7px; padding: 7px 12px; }")
        btn_rst.clicked.connect(self._reset_defaults)
        bot.addWidget(btn_rst)
        bot.addStretch()

        btn_save = QPushButton("Save" if self._is_en else "Kaydet", self)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("QPushButton { background: #FFFFFF; color: #0E0E10; border: none; border-radius: 7px; font-weight: 700; padding: 7px 20px; }")
        btn_save.clicked.connect(self._on_save)
        bot.addWidget(btn_save)
        root.addLayout(bot)

    def _reset_defaults(self):
        from db import Database
        defs = {d["id"]: d for d in Database.default_home_layout()}
        for cfg, key_name, inp, tg in self._rows:
            d = defs.get(cfg["id"])
            if d:
                inp.setText(d[key_name])
                tg.setChecked(True)

    def _on_save(self):
        out = []
        for cfg, key_name, inp, tg in self._rows:
            item = dict(cfg)
            txt = inp.text().strip()
            if txt:
                item[key_name] = txt
            item["visible"] = tg.isChecked()
            out.append(item)
        self.layout_saved.emit(out)
        self.accept()


class QuickAccessCard(QWidget):
    """Spotify tarzı 2x4 hızlı erişim kartı (Kapak + Başlık + Hover Play Butonu)."""

    clicked = Signal(dict)
    play_clicked = Signal(dict)

    def __init__(self, data: Dict[str, Any], accent_color: QColor = QColor("#FF4D5E"), parent=None):
        super().__init__(parent)
        self.data = data
        self.accent_color = accent_color
        self.setFixedHeight(56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._is_hover = False

        self._pixmap = self._load_cover()

    def _load_cover(self) -> QPixmap:
        p_str = self.data.get("cover_path")
        title = self.data.get("title") or self.data.get("name") or ""
        artist = self.data.get("artist") or ""
        if p_str:
            p = QPixmap(p_str)
            if not p.isNull():
                return crop_to_square(p, 56, trim_border_percent=0.03)
        return get_fallback_cover_pixmap(title, artist, 56)

    def enterEvent(self, event):
        self._is_hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._is_hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            # Sağdaki play butonuna mı basıldı?
            if self._is_hover and pos.x() >= self.width() - 48:
                self.play_clicked.emit(self.data)
            else:
                self.clicked.emit(self.data)
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())

        # 2 px yukarı kalkma efekti hover'da
        y_offset = -2.0 if self._is_hover else 0.0

        # Kart arka planı
        c = theme_colors()
        bg_color = c["q_card_hover"] if self._is_hover else c["q_card"]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg_color))
        painter.drawRoundedRect(QRectF(0, y_offset, w, h), 6, 6)

        # Kapak Resmi (56x56, sol kenar yuvarlatılmış)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, y_offset, 56, 56), 6, 6)
        painter.save()
        painter.setClipPath(path)
        painter.drawPixmap(0, int(y_offset), 56, 56, self._pixmap)
        painter.restore()

        # Başlık Metni
        title = self.data.get("title") or self.data.get("name") or "Şarkı"
        painter.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        painter.setPen(c["q_text"])

        max_text_w = w - 56 - 50 if self._is_hover else w - 56 - 16
        elided = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, int(max_text_w))
        painter.drawText(QRectF(68, y_offset, max_text_w, h), Qt.AlignmentFlag.AlignVCenter, elided)

        # Hover'da sağda beliren yuvarlak vurgu renkli oynat butonu
        if self._is_hover:
            btn_x = w - 44
            btn_y = (h - 34) / 2 + y_offset
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self.accent_color))
            painter.drawEllipse(QRectF(btn_x, btn_y, 34, 34))

            play_icon = IconRenderer.get_pixmap("play", 15, "#0E0E10")
            painter.drawPixmap(int(btn_x + 10), int(btn_y + 9), play_icon)

        painter.end()


def _sample_pixmap_glow(pix: QPixmap, fallback: QColor) -> QColor:
    """Kapak pixmap'inden hızlı (bellek içi 12x12) baskın parıltı rengi çıkarır."""
    if pix is None or pix.isNull():
        return QColor(fallback)
    img = pix.toImage().scaled(12, 12, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    best = None
    best_score = -1.0
    for y in range(2, 10, 2):
        for x in range(2, 10, 2):
            c = img.pixelColor(x, y)
            v = c.valueF()
            s = c.saturationF()
            if v < 0.16:
                continue
            score = (s * 1.7) + (v * 0.6)
            if score > best_score:
                best_score = score
                best = c
    if best is None:
        return QColor(fallback)
    hue = best.hue() if best.hue() >= 0 else 350
    sat = int(max(120, min(230, best.saturation())))
    val = int(max(165, min(245, best.value())))
    return QColor.fromHsv(hue, sat, val)


class MusicCardWidget(QWidget):
    """Tekil şarkı / albüm dikey kartı (Hover'da 2px yukarı kalkar, renkli kapak gölgesi ve Play butonu çıkar)."""

    card_clicked = Signal(dict)
    play_clicked = Signal(dict)

    def __init__(self, data: Dict[str, Any], accent_color: QColor = QColor("#FF4D5E"), parent=None):
        super().__init__(parent)
        self.data = data
        self.accent_color = accent_color
        self.setFixedWidth(160)
        self.setFixedHeight(215)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._is_hover = False
        self._pixmap = self._load_cover()
        self._glow_color = _sample_pixmap_glow(self._pixmap, self.accent_color)

    def _load_cover(self) -> QPixmap:
        collage = self.data.get("collage_covers")
        p_str = self.data.get("cover_path")
        title = self.data.get("title") or self.data.get("name") or ""
        artist = self.data.get("artist") or ""
        if p_str:
            p = QPixmap(p_str)
            if not p.isNull():
                return crop_to_square(p, 140, trim_border_percent=0.03)
        if collage:
            return make_playlist_collage_pixmap(collage, title, 140)
        return get_fallback_cover_pixmap(title, artist, 140)

    def enterEvent(self, event):
        self._is_hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._is_hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._is_hover and (96 <= pos.x() <= 140 and 96 <= pos.y() <= 140):
                self.play_clicked.emit(self.data)
            else:
                self.card_clicked.emit(self.data)
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # 2 px yukarı kalkma efekti
        y_offset = -2.0 if self._is_hover else 0.0

        c = theme_colors()
        if self._is_hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(c["q_card_hover"]))
            painter.drawRoundedRect(QRectF(0, y_offset, 160, 215), 10, 10)

        # Kapak Altı Renkli Ortam Gölgesi (Ambient Drop Shadow)
        cover_rect = QRectF(10, 10 + y_offset, 140, 140)
        gc = self._glow_color
        base_alphas = (38, 24, 13) if self._is_hover else (20, 12, 6)
        painter.setPen(Qt.PenStyle.NoPen)
        for idx_g, (pad, dy, rad) in enumerate(((2.0, 3.0, 9.5), (4.5, 5.5, 11.5), (7.5, 8.0, 14.0))):
            c_sh = QColor(gc.red(), gc.green(), gc.blue(), base_alphas[idx_g])
            painter.setBrush(QBrush(c_sh))
            painter.drawRoundedRect(
                cover_rect.adjusted(-pad, -pad * 0.3 + dy, pad, pad * 0.6 + dy),
                rad, rad
            )

        # Kapak Resmi (140x140, 8 px radius, 1:1 kare ortadan kırpılmış)
        path = QPainterPath()
        path.addRoundedRect(cover_rect, 8, 8)
        painter.save()
        painter.setClipPath(path)
        painter.drawPixmap(10, int(10 + y_offset), 140, 140, self._pixmap)
        painter.restore()

        # Hover olunca sağ altta beliren vurgu renkli oynat butonu
        if self._is_hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self.accent_color))
            painter.drawEllipse(QRectF(104, 104 + y_offset, 38, 38))
            play_icon = IconRenderer.get_pixmap("play", 16, "#0E0E10")
            painter.drawPixmap(116, int(114 + y_offset), play_icon)

        # Başlık
        title = self.data.get("title") or self.data.get("name") or "Şarkı"
        painter.setFont(QFont("Segoe UI", 11.5, QFont.Weight.DemiBold))
        painter.setPen(c["q_text"])
        elided_title = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 140)
        painter.drawText(QRectF(10, 158 + y_offset, 140, 18), Qt.AlignmentFlag.AlignLeft, elided_title)

        # Sanatçı
        subtitle = self.data.get("artist") or self.data.get("artist_name") or ""
        painter.setFont(QFont("Segoe UI", 10.5, QFont.Weight.Normal))
        painter.setPen(c["q_sub"])
        elided_sub = painter.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, 140)
        painter.drawText(QRectF(10, 178 + y_offset, 140, 16), Qt.AlignmentFlag.AlignLeft, elided_sub)

        painter.end()


class HomeViewWidget(QWidget):
    """Ana Sayfa Bileşeni."""

    song_selected = Signal(dict)
    play_song_requested = Signal(dict)
    play_all_requested = Signal(list)
    mood_play_requested = Signal(str)
    edit_layout_clicked = Signal()
    pinned_playlist_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accent_color = QColor("#FF4D5E")
        self._build_ui()

    def set_accent_color(self, color: QColor):
        self._accent_color = color

    def _get_greeting(self) -> str:
        from i18n import get_language
        is_en = (get_language() == "en")
        hour = datetime.now().hour
        if 5 <= hour < 12:
            return "Good Morning" if is_en else "Günaydın"
        elif 12 <= hour < 18:
            return "Good Afternoon" if is_en else "İyi günler"
        elif 18 <= hour < 22:
            return "Good Evening" if is_en else "İyi akşamlar"
        else:
            return "Good Night" if is_en else "İyi geceler"

    @staticmethod
    def _clear_layout(layout):
        """Tüm iç içe layout'ları ve widget'ları özyinelemeli olarak temizler."""
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                HomeViewWidget._clear_layout(item.layout())
                item.layout().deleteLater()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 14, 28, 20)
        root.setSpacing(20)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent; border: none;")

        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(self.container)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(28)

        scroll.setWidget(self.container)
        root.addWidget(scroll)

    def populate(self, recent_played: List[dict], recent_added: List[dict], top_played: List[dict],
                 mood_items: Optional[List[dict]] = None,
                 year_ago: Optional[List[dict]] = None,
                 forgotten: Optional[List[dict]] = None,
                 show_moods: bool = True,
                 show_year_ago: bool = True,
                 show_forgotten: bool = True,
                 home_layout: Optional[List[Dict[str, Any]]] = None,
                 pinned_playlists: Optional[List[Dict[str, Any]]] = None,
                 section_tracks: Optional[Dict[str, List[dict]]] = None):
        # Mevcut içerikleri (iç içe layout'lar dahil) tamamen temizle
        self._clear_layout(self.content_layout)

        from i18n import get_language
        is_en = (get_language() == "en")

        tc = theme_colors()
        # 1. En Üstte Saate Göre Selamlama + Özelleştir ("Düzenle") Butonu
        greet_row = QHBoxLayout()
        greeting = self._get_greeting()
        lbl_greet = QLabel(greeting, self.container)
        lbl_greet.setStyleSheet(f"font-size: 28px; font-weight: 800; color: {tc['text']}; letter-spacing: -0.5px;")
        greet_row.addWidget(lbl_greet)
        greet_row.addStretch()

        btn_edit_home = QPushButton("Edit" if is_en else "Düzenle", self.container)
        btn_edit_home.setIcon(IconRenderer.get_icon("edit", 13, tc["text_secondary"]))
        btn_edit_home.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_edit_home.setStyleSheet(
            f"QPushButton {{ background: {tc['bg_pill']}; border: 1px solid {tc['border']}; "
            f"border-radius: 14px; color: {tc['text']}; font-size: 12px; font-weight: 600; padding: 6px 14px; }}"
            f"QPushButton:hover {{ background: {tc['bg_pill_hover']}; color: {tc['text']}; }}"
        )
        btn_edit_home.clicked.connect(self.edit_layout_clicked.emit)
        greet_row.addWidget(btn_edit_home)
        self.content_layout.addLayout(greet_row)

        # 2. Spotify Tarzı 2x4 Hızlı Erişim Kartları
        quick_items = (recent_played[:4] + top_played[:4])[:8]
        if not quick_items:
            quick_items = recent_added[:8]

        if quick_items:
            grid_widget = QWidget(self.container)
            grid_layout = QGridLayout(grid_widget)
            grid_layout.setContentsMargins(0, 0, 0, 8)
            grid_layout.setSpacing(10)

            for idx, item in enumerate(quick_items):
                r = idx // 4
                c = idx % 4
                card = QuickAccessCard(item, self._accent_color, grid_widget)
                card.clicked.connect(self.song_selected.emit)
                card.play_clicked.connect(self.play_song_requested.emit)
                grid_layout.addWidget(card, r, c)

            self.content_layout.addWidget(grid_widget)

        # 2b. Sabitlenen Çalma Listeleri (2x2 Otomatik Kolaj Kapaklı, maks 4)
        if pinned_playlists:
            pl_cards = [
                {
                    "id": pl["id"],
                    "title": pl["name"],
                    "artist": f"{pl.get('song_count', 0)} " + ("songs" if is_en else "şarkı"),
                    "cover_path": pl.get("cover_path") or "",
                    "collage_covers": pl.get("collage_covers") or [],
                    "_is_pinned_pl": True,
                }
                for pl in pinned_playlists[:4]
            ]
            self._add_section(
                "Pinned Playlists" if is_en else "Sabitlenen Çalma Listeleri",
                "Quick access from your sidebar" if is_en else "Hızlı erişim için başa sabitlenen listeler",
                pl_cards,
                is_pinned_pl=True,
            )

        # 3. Özelleştirilebilir 8 Ana Sayfa Bölümü (HomeLayoutStore)
        sec_map = section_tracks or {}
        layout_cfg = home_layout if home_layout is not None else [
            {"id": "for_you", "title_tr": "Sizin İçin", "title_en": "For You", "visible": True},
            {"id": "personal_mix", "title_tr": "Sana Özel Miks", "title_en": "Made For You", "visible": True},
            {"id": "morning_energy", "title_tr": "Sabah Enerjisi", "title_en": "Morning Energy", "visible": True},
            {"id": "night_drive", "title_tr": "Gece Sürüşü", "title_en": "Night Drive", "visible": True},
            {"id": "forgotten", "title_tr": "Unuttukların", "title_en": "Forgotten Gems", "visible": True},
            {"id": "continue", "title_tr": "Devam Et", "title_en": "Continue Listening", "visible": True},
            {"id": "recent_added", "title_tr": "Son Eklenenler", "title_en": "Recently Added", "visible": True},
            {"id": "most_played", "title_tr": "En Çok Dinlenenler", "title_en": "Most Played", "visible": True},
        ]

        data_by_id = {
            "for_you": (sec_map.get("for_you") or top_played or recent_added, "Selected for your taste" if is_en else "Dinleme zevkinize göre seçilenler", True),
            "personal_mix": (sec_map.get("personal_mix") or recent_added, "Daily curated mix" if is_en else "Gününüz için özenle hazırlanan miks", True),
            "morning_energy": (sec_map.get("morning_energy") or [], "Upbeat tracks to start the day" if is_en else "Güne zinde başlamak için ritmik parçalar", True),
            "night_drive": (sec_map.get("night_drive") or [], "Smooth tracks for late hours" if is_en else "Gece saatleri için akıcı seçkiler", True),
            "forgotten": (forgotten or [], "Played 5+ times, resting for over 90 days" if is_en else "En az 5 kez dinleyip 90+ gündür açmadığın parçalar", True),
            "continue": (recent_played or [], "Pick up where you left off" if is_en else "Kaldığınız yerden dinlemeye devam edin", False),
            "recent_added": (recent_added or [], "Latest additions to your library" if is_en else "Kitaplığınıza en son eklenen parçalar", False),
            "most_played": (top_played or [], "Your all-time favorite tracks" if is_en else "En sevdiğiniz favori parçalar", False),
        }

        for cfg in layout_cfg:
            if not cfg.get("visible", True):
                continue
            sid = cfg["id"]
            if sid == "forgotten" and not show_forgotten:
                continue
            items, sub_txt, play_all_flag = data_by_id.get(sid, ([], "", False))
            if not items:
                continue
            sec_title = cfg["title_en"] if is_en else cfg["title_tr"]
            self._add_section(sec_title, sub_txt, items, show_play_all=play_all_flag)

        # Geçen yıl bu zamanlar (isteğe bağlı ek bölüm)
        if show_year_ago and year_ago:
            self._add_section(
                "On This Day Last Year" if is_en else "Geçen yıl bu zamanlar",
                "Most played tracks around this week a year ago" if is_en else "Bir yıl önce bu hafta en çok dinlediklerin",
                year_ago,
                show_play_all=True,
            )

        self.content_layout.addStretch(1)

    def _add_mood_strip(self, title: str, subtitle: str, mood_items: List[dict], is_en: bool):
        section_box = QVBoxLayout()
        section_box.setSpacing(10)

        t_lbl = QLabel(title, self.container)
        t_lbl.setStyleSheet("font-size: 20px; font-weight: 700; color: #FFFFFF;")
        section_box.addWidget(t_lbl)

        sub_lbl = QLabel(subtitle, self.container)
        sub_lbl.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        section_box.addWidget(sub_lbl)

        h_scroll = QScrollArea(self.container)
        h_scroll.setWidgetResizable(True)
        h_scroll.setFixedHeight(108)
        h_scroll.setFrameShape(QFrame.Shape.NoFrame)
        h_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        h_scroll.setStyleSheet("background: transparent; border: none;")

        h_widget = QWidget()
        h_widget.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(h_widget)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(12)
        h_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        for m in mood_items:
            card = QFrame(h_widget)
            card.setFixedSize(196, 92)
            col = m.get("color", "#FF4D5E")
            card.setStyleSheet(f"""
                QFrame {{
                    background: #1B1B1F;
                    border: 1px solid rgba(255,255,255,0.08);
                    border-left: 4px solid {col};
                    border-radius: 12px;
                }}
                QFrame:hover {{
                    background: #232328;
                    border-color: rgba(255,255,255,0.22);
                }}
            """)
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 10, 12, 10)
            cl.setSpacing(8)

            txt_col = QVBoxLayout()
            txt_col.setSpacing(2)
            name = m["name_en"] if is_en else m["name_tr"]
            lbl_n = QLabel(name, card)
            lbl_n.setStyleSheet("font-size: 14.5px; font-weight: 700; color: #FFFFFF; border: none; background: transparent;")
            txt_col.addWidget(lbl_n)

            cnt = int(m.get("count", 0))
            lbl_c = QLabel(f"{cnt} songs" if is_en else f"{cnt} şarkı", card)
            lbl_c.setStyleSheet("font-size: 11.5px; color: #A1A1AA; border: none; background: transparent;")
            txt_col.addWidget(lbl_c)
            cl.addLayout(txt_col, stretch=1)

            btn_play = QPushButton(card)
            btn_play.setFixedSize(34, 34)
            btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_play.setEnabled(cnt > 0)
            btn_play.setIcon(IconRenderer.get_icon("play", 15, "#FFFFFF"))
            btn_play.setStyleSheet(f"QPushButton {{ background: {col}; border: none; border-radius: 17px; }} QPushButton:disabled {{ background: #2E2E36; }}")
            btn_play.clicked.connect(lambda _, mid=m["id"]: self.mood_play_requested.emit(mid))
            cl.addWidget(btn_play)

            h_layout.addWidget(card)

        h_scroll.setWidget(h_widget)
        section_box.addWidget(h_scroll)
        self.content_layout.addLayout(section_box)

    def _add_section(self, title: str, subtitle: str, items: List[dict], show_play_all: bool = False, is_pinned_pl: bool = False):
        section_box = QVBoxLayout()
        section_box.setSpacing(10)

        top_row = QHBoxLayout()
        header_row = QVBoxLayout()
        header_row.setSpacing(2)

        tc = theme_colors()
        t_lbl = QLabel(title, self.container)
        t_lbl.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {tc['text']};")
        header_row.addWidget(t_lbl)

        sub_lbl = QLabel(subtitle, self.container)
        sub_lbl.setStyleSheet(f"font-size: 12px; color: {tc['text_secondary']};")
        header_row.addWidget(sub_lbl)
        top_row.addLayout(header_row, stretch=1)

        if show_play_all and items:
            from i18n import get_language
            btn_all = QPushButton("Play All" if get_language() == "en" else "Hepsini çal", self.container)
            btn_all.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_all.setStyleSheet(f"""
                QPushButton {{
                    background: {tc['bg_pill']};
                    border: 1px solid {tc['border']};
                    border-radius: 14px;
                    color: {tc['text']};
                    font-size: 11.5px;
                    font-weight: 700;
                    padding: 5px 14px;
                }}
                QPushButton:hover {{
                    background: {self._accent_color.name()};
                    border-color: {self._accent_color.name()};
                    color: #FFFFFF;
                }}
            """)
            btn_all.clicked.connect(lambda _, lst=list(items): self.play_all_requested.emit(lst))
            top_row.addWidget(btn_all, alignment=Qt.AlignmentFlag.AlignVCenter)

        section_box.addLayout(top_row)

        # Yatay Kaydırma Kart Şeridi
        h_scroll = QScrollArea(self.container)
        h_scroll.setWidgetResizable(True)
        h_scroll.setFixedHeight(230)
        h_scroll.setFrameShape(QFrame.Shape.NoFrame)
        h_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        h_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        h_scroll.setStyleSheet("background: transparent; border: none;")

        h_widget = QWidget()
        h_widget.setStyleSheet("background: transparent;")
        h_layout = QHBoxLayout(h_widget)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(14)
        h_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        for song in items:
            card = MusicCardWidget(song, self._accent_color, h_widget)
            if is_pinned_pl or song.get("_is_pinned_pl"):
                card.card_clicked.connect(lambda d: self.pinned_playlist_clicked.emit(int(d["id"])))
                card.play_clicked.connect(lambda d: self.pinned_playlist_clicked.emit(int(d["id"])))
            else:
                card.card_clicked.connect(self.song_selected.emit)
                card.play_clicked.connect(self.play_song_requested.emit)
            h_layout.addWidget(card)

        h_scroll.setWidget(h_widget)
        section_box.addWidget(h_scroll)

        self.content_layout.addLayout(section_box)
