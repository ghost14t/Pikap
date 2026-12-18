"""
Pikap - Sol Kenar Çubuğu (Sidebar)
Apple Music & Spotify tarzı iki bölümlü navigasyon:
Üst: Ana Sayfa, İndir, Kitaplık
Koleksiyon: Favoriler, Son Eklenenler, Sanatçılar, Albümler
Çalma Listeleri ve Şarkı Ekle Butonu.
"""

import json
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QMenu, QInputDialog, QMessageBox
)
from PySide6.QtGui import QIcon, QAction, QCursor
from PySide6.QtCore import Qt, Signal, QSize

from ui.icons import IconRenderer


class SidebarNavButton(QPushButton):
    """Zarif menü öğesi butonu (20 px ikon, 1.75 px çizgi)."""

    def __init__(self, icon_name: str, label: str, nav_id: str, parent=None):
        super().__init__(parent)
        self.nav_id = nav_id
        self.icon_name = icon_name
        self.raw_label = label
        self.is_active = False
        self._collapsed = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(38)
        self.setIconSize(QSize(20, 20))
        self._update_appearance()

    def set_active(self, active: bool, accent_color: str = "#FF4D5E"):
        self.is_active = active
        self._update_appearance(accent_color)

    def set_collapsed(self, collapsed: bool):
        self._collapsed = collapsed
        if collapsed:
            self.setText("")
            self.setToolTip(self.raw_label)
        else:
            self.setText(f"   {self.raw_label}")
            self.setToolTip("")

    def _update_appearance(self, accent_color: str = "#FF4D5E"):
        if self.is_active:
            self.setProperty("class", "sidebarNavBtnActive")
            self.setIcon(IconRenderer.get_icon(self.icon_name, 20, accent_color))
        else:
            self.setProperty("class", "sidebarNavBtn")
            self.setIcon(IconRenderer.get_icon(self.icon_name, 20, "#A1A1AA"))

        if self._collapsed:
            self.setText("")
        else:
            self.setText(f"   {self.raw_label}")
        self.style().unpolish(self)
        self.style().polish(self)


class PlaylistDropButton(QPushButton):
    """Üzerine şarkı, albüm veya ses dosyası sürüklenip bırakılabilen çalma listesi butonu."""

    songs_dropped = Signal(int, list)          # (playlist_id, [song_id, ...])
    entity_dropped = Signal(int, str, str)     # (playlist_id, kind, name)
    files_dropped = Signal(int, list)          # (playlist_id, [file_path, ...])

    def __init__(self, text: str, playlist_id: int, accent_Getter, parent=None):
        super().__init__(text, parent)
        self.playlist_id = playlist_id
        self._get_accent = accent_Getter
        self.setAcceptDrops(True)

    def _can_accept(self, mime) -> bool:
        return (
            mime.hasFormat("application/x-pikap-songs")
            or mime.hasFormat("application/x-pikap-entity")
            or mime.hasUrls()
        )

    def _set_drop_highlight(self, active: bool):
        if active:
            acc = self._get_accent()
            self.setStyleSheet(
                f"QPushButton {{ border: 1.5px dashed {acc}; background-color: rgba(255, 255, 255, 0.10); "
                f"color: #FFFFFF; border-radius: 6px; text-align: left; padding-left: 8px; font-weight: 600; }}"
            )
        else:
            self.setStyleSheet("")
            self.style().unpolish(self)
            self.style().polish(self)

    def dragEnterEvent(self, event):
        if self._can_accept(event.mimeData()):
            self._set_drop_highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_drop_highlight(False)
        mime = event.mimeData()
        if mime.hasFormat("application/x-pikap-songs"):
            try:
                raw = bytes(mime.data("application/x-pikap-songs")).decode("utf-8")
                ids = [int(x) for x in json.loads(raw) if x is not None]
                if ids:
                    self.songs_dropped.emit(self.playlist_id, ids)
                    event.acceptProposedAction()
                    return
            except Exception:
                pass
        if mime.hasFormat("application/x-pikap-entity"):
            try:
                raw = bytes(mime.data("application/x-pikap-entity")).decode("utf-8")
                info = json.loads(raw)
                if info.get("kind") and info.get("name") is not None:
                    self.entity_dropped.emit(self.playlist_id, info["kind"], info["name"])
                    event.acceptProposedAction()
                    return
            except Exception:
                pass
        if mime.hasUrls():
            paths = [u.toLocalFile() for u in mime.urls() if u.toLocalFile()]
            if paths:
                self.files_dropped.emit(self.playlist_id, paths)
                event.acceptProposedAction()
                return
        event.ignore()


class SidebarWidget(QWidget):
    """Sol Kenar Çubuğu."""

    nav_changed = Signal(str, object)
    add_files_clicked = Signal()
    add_folder_clicked = Signal()
    clean_duplicates_clicked = Signal()
    find_missing_covers_clicked = Signal()
    export_clicked = Signal()
    playlist_created = Signal(str)
    playlist_renamed = Signal(int, str)
    playlist_edit_requested = Signal(int)
    playlist_deleted = Signal(int)
    playlist_pin_toggled = Signal(int)
    songs_dropped_to_playlist = Signal(int, list)
    entity_dropped_to_playlist = Signal(int, str, str)
    files_dropped_to_playlist = Signal(int, list)
    songs_dropped_to_favorites = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(240)

        self._is_collapsed = False
        self._active_nav_id = "library"
        self._buttons: List[SidebarNavButton] = []
        self._playlist_buttons: Dict[int, QPushButton] = {}
        self._accent_color = "#FF4D5E"

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 20, 14, 16)
        layout.setSpacing(8)

        # 1. Logo ve Başlık
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(8, 0, 8, 8)
        brand_row.setSpacing(10)

        self.logo_lbl = QLabel(self)
        self.logo_lbl.setPixmap(IconRenderer.get_pixmap("album", 22, "#FFFFFF", stroke_width=2.0))
        brand_row.addWidget(self.logo_lbl)

        self.title_lbl = QLabel("Pikap", self)
        self.title_lbl.setObjectName("sidebarLogoTitle")
        brand_row.addWidget(self.title_lbl)
        brand_row.addStretch()

        self.btn_collapse = QPushButton(self)
        self.btn_collapse.setFixedSize(28, 28)
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setToolTip("Kenar Çubuğunu Daralt / Genişlet")
        self.btn_collapse.setIcon(IconRenderer.get_icon("sidebar", 16, "#A1A1AA"))
        self.btn_collapse.setStyleSheet("background: transparent; border: none; border-radius: 6px;")
        self.btn_collapse.clicked.connect(self.toggle_collapse)
        brand_row.addWidget(self.btn_collapse)

        layout.addLayout(brand_row)

        # 2. Ana Menü Öğeleri (Üst Kısım)
        self.btn_home = SidebarNavButton("home", "Ana Sayfa", "home", self)
        self.btn_discover = SidebarNavButton("search", "İndir", "discover", self)
        self.btn_library = SidebarNavButton("library", "Kitaplık", "library", self)

        main_navs = [self.btn_home, self.btn_discover, self.btn_library]
        for btn in main_navs:
            btn.clicked.connect(lambda _, b=btn: self._on_nav_btn_clicked(b.nav_id))
            layout.addWidget(btn)

        layout.addSpacing(10)

        # 3. KOLEKSİYON Bölümü
        self.col_title = QLabel("KOLEKSİYON", self)
        self.col_title.setObjectName("sidebarSectionTitle")
        self.col_title.setStyleSheet("color: #6B6B73; font-size: 11px; font-weight: 700; letter-spacing: 0.8px; padding-left: 8px;")
        layout.addWidget(self.col_title)

        self.btn_favs = SidebarNavButton("heart", "Favoriler", "favorites", self)
        self.btn_favs.setAcceptDrops(True)
        self.btn_favs.installEventFilter(self)
        self.btn_recent = SidebarNavButton("clock", "Son Eklenenler", "recent", self)
        self.btn_artists = SidebarNavButton("artist", "Sanatçılar", "artists", self)
        self.btn_albums = SidebarNavButton("album", "Albümler", "albums", self)

        collection_navs = [self.btn_favs, self.btn_recent, self.btn_artists, self.btn_albums]
        for btn in collection_navs:
            btn.clicked.connect(lambda _, b=btn: self._on_nav_btn_clicked(b.nav_id))
            layout.addWidget(btn)

        self._buttons = main_navs + collection_navs

        layout.addSpacing(10)

        # 4. ÇALMA LİSTELERİ Bölümü
        pl_header = QHBoxLayout()
        pl_header.setContentsMargins(8, 0, 4, 0)

        self.pl_title = QLabel("ÇALMA LİSTELERİ", self)
        self.pl_title.setObjectName("sidebarSectionTitle")
        self.pl_title.setStyleSheet("color: #6B6B73; font-size: 11px; font-weight: 700; letter-spacing: 0.8px;")
        pl_header.addWidget(self.pl_title)
        pl_header.addStretch()

        self.btn_new_pl = QPushButton(self)
        self.btn_new_pl.setIcon(IconRenderer.get_icon("plus", 14, "#A1A1AA"))
        self.btn_new_pl.setFixedSize(24, 24)
        self.btn_new_pl.setToolTip("Yeni Çalma Listesi Oluştur")
        self.btn_new_pl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_new_pl.setStyleSheet("background: transparent; border: none; border-radius: 4px;")
        self.btn_new_pl.clicked.connect(self._create_new_playlist_prompt)
        pl_header.addWidget(self.btn_new_pl)

        layout.addLayout(pl_header)

        # Kaydırılabilir Çalma Listesi & Ruh Halleri Alanı
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent; border: none;")

        scroll_inner = QWidget()
        scroll_inner.setStyleSheet("background: transparent;")
        scroll_inner_layout = QVBoxLayout(scroll_inner)
        scroll_inner_layout.setContentsMargins(0, 0, 0, 0)
        scroll_inner_layout.setSpacing(6)
        scroll_inner_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.playlist_container = QWidget()
        self.playlist_container.setStyleSheet("background: transparent;")
        self.playlist_layout = QVBoxLayout(self.playlist_container)
        self.playlist_layout.setContentsMargins(0, 4, 0, 4)
        self.playlist_layout.setSpacing(4)
        self.playlist_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_inner_layout.addWidget(self.playlist_container)

        self._mood_buttons: Dict[str, QPushButton] = {}

        scroll.setWidget(scroll_inner)
        layout.addWidget(scroll, stretch=1)

        # 5. En Altta "Şarkı Ekle" Butonu (İkon + Yazı, çift '+' yok)
        self.btn_add_song = QPushButton("  Şarkı Ekle", self)
        self.btn_add_song.setObjectName("sidebarAddBtn")
        self.btn_add_song.setIcon(IconRenderer.get_icon("plus", 16, "#FFFFFF"))
        self.btn_add_song.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_song.setFixedHeight(42)

        add_menu = QMenu(self)
        add_menu.setObjectName("contextMenu")
        act_add_files = add_menu.addAction("Dosyadan Şarkı Ekle…")
        act_add_files.triggered.connect(self.add_files_clicked.emit)

        act_add_folder = add_menu.addAction("Klasörden Toplu Ekle…")
        act_add_folder.triggered.connect(self.add_folder_clicked.emit)

        add_menu.addSeparator()
        act_clean = add_menu.addAction("Kopya Şarkıları Temizle…")
        act_clean.triggered.connect(self.clean_duplicates_clicked.emit)

        act_covers = add_menu.addAction("Eksik Kapakları Otomatik Bul…")
        act_covers.triggered.connect(self.find_missing_covers_clicked.emit)

        act_export = add_menu.addAction("USB / Telefona Dışa Aktar…")
        act_export.triggered.connect(self.export_clicked.emit)

        self.btn_add_song.setMenu(add_menu)
        layout.addWidget(self.btn_add_song)

        self.set_active_nav("library")

    def toggle_collapse(self):
        """Kenar çubuğunu 240px ile 70px arasında daraltıp genişletir."""
        self._is_collapsed = not self._is_collapsed
        new_width = 70 if self._is_collapsed else 240
        self.setFixedWidth(new_width)

        self.title_lbl.setVisible(not self._is_collapsed)
        self.col_title.setVisible(not self._is_collapsed)
        if hasattr(self, "mood_title") and self.mood_title:
            self.mood_title.setVisible(not self._is_collapsed)
        self.pl_title.setVisible(not self._is_collapsed)
        self.btn_new_pl.setVisible(not self._is_collapsed)

        for btn in self._buttons:
            btn.set_collapsed(self._is_collapsed)
        for mbtn in getattr(self, "_mood_buttons", {}).values():
            mbtn.setVisible(not self._is_collapsed)

        if self._is_collapsed:
            self.btn_add_song.setText("")
            self.btn_add_song.setToolTip("Şarkı Ekle")
        else:
            self.btn_add_song.setText("  Şarkı Ekle")
            self.btn_add_song.setToolTip("")

        for btn in self._playlist_buttons.values():
            btn.setVisible(not self._is_collapsed)

    def set_accent_color(self, hex_color: str):
        self._accent_color = hex_color
        for btn in self._buttons:
            if btn.is_active:
                btn.set_active(True, self._accent_color)

    def set_active_nav(self, nav_id: str, extra_data: Any = None):
        self._active_nav_id = nav_id
        for btn in self._buttons:
            btn.set_active(btn.nav_id == nav_id, self._accent_color)

        for pl_id, btn in self._playlist_buttons.items():
            is_active = (nav_id == "playlist" and extra_data == pl_id)
            btn.setProperty("class", "playlistNavBtnActive" if is_active else "playlistNavBtn")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        for mid, mbtn in getattr(self, "_mood_buttons", {}).items():
            is_active = (nav_id == "mood" and extra_data == mid)
            mbtn.setProperty("class", "playlistNavBtnActive" if is_active else "playlistNavBtn")
            mbtn.style().unpolish(mbtn)
            mbtn.style().polish(mbtn)

    def _on_mood_clicked(self, mood_id: str):
        self.set_active_nav("mood", mood_id)
        self.nav_changed.emit("mood", mood_id)

    def update_mood_counts(self, counts: Dict[str, int], is_en: bool = False):
        from mood_engine import MOOD_METADATA
        for m in MOOD_METADATA:
            mid = m["id"]
            btn = self._mood_buttons.get(mid)
            if btn:
                name = m["name_en"] if is_en else m["name_tr"]
                btn.setText(f"  {name}  ({counts.get(mid, 0)})")

    def _on_nav_btn_clicked(self, nav_id: str):
        self.set_active_nav(nav_id)
        self.nav_changed.emit(nav_id, None)

    def set_playlists(self, playlists: List[Dict[str, Any]]):
        while self.playlist_layout.count():
            item = self.playlist_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._playlist_buttons.clear()

        ordered = sorted(playlists, key=lambda x: (0 if x.get("pinned") else 1, str(x.get("name") or "").lower()))
        for pl in ordered:
            pl_id = pl["id"]
            cnt = pl.get("song_count")
            is_pin = bool(pl.get("pinned"))
            prefix = "📌 " if is_pin else "  "
            label_txt = f"{prefix}{pl['name']}" if not cnt else f"{prefix}{pl['name']}  ({cnt})"
            btn = PlaylistDropButton(label_txt, pl_id, lambda: self._accent_color, self.playlist_container)
            btn.setProperty("class", "playlistNavBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setToolTip(pl["name"])
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.clicked.connect(lambda _, pid=pl_id: self._on_playlist_clicked(pid))
            btn.customContextMenuRequested.connect(lambda pos, pid=pl_id, name=pl["name"], pin=is_pin: self._show_pl_menu(pos, pid, name, pin))
            btn.songs_dropped.connect(self.songs_dropped_to_playlist.emit)
            btn.entity_dropped.connect(self.entity_dropped_to_playlist.emit)
            btn.files_dropped.connect(self.files_dropped_to_playlist.emit)
            self.playlist_layout.addWidget(btn)
            self._playlist_buttons[pl_id] = btn

    def _on_playlist_clicked(self, pl_id: int):
        self.set_active_nav("playlist", pl_id)
        self.nav_changed.emit("playlist", pl_id)

    def _create_new_playlist_prompt(self):
        name, ok = QInputDialog.getText(self, "Yeni Çalma Listesi", "Çalma listesi adı:")
        if ok and name.strip():
            self.playlist_created.emit(name.strip())

    def _show_pl_menu(self, pos, pl_id: int, name: str, is_pinned: bool = False):
        from i18n import t, get_language
        is_en = (get_language() == "en")
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        pin_txt = ("Unpin from Top" if is_en else "Sabitlemeyi Kaldır") if is_pinned else ("Pin to Top & Home" if is_en else "Başa & Ana Sayfaya Sabitle")
        act_pin = menu.addAction(pin_txt)
        act_edit = menu.addAction(t("edit_details_title", "Ayrıntıları düzenle") + "…")
        act_rename = menu.addAction("Rename…" if is_en else "Yeniden Adlandır…")
        act_delete = menu.addAction("Delete Playlist" if is_en else "Listeyi Sil")

        action = menu.exec(QCursor.pos())
        if action == act_pin:
            self.playlist_pin_toggled.emit(pl_id)
        elif action == act_edit:
            self.playlist_edit_requested.emit(pl_id)
        elif action == act_rename:
            new_name, ok = QInputDialog.getText(self, "Yeniden Adlandır", "Yeni liste adı:", text=name)
            if ok and new_name.strip():
                self.playlist_renamed.emit(pl_id, new_name.strip())
        elif action == act_delete:
            if QMessageBox.question(self, "Listeyi Sil", f"'{name}' çalma listesini silmek istiyor musunuz?") == QMessageBox.StandardButton.Yes:
                self.playlist_deleted.emit(pl_id)

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if hasattr(self, "btn_favs") and obj is self.btn_favs:
            et = event.type()
            if et == QEvent.Type.DragEnter:
                if event.mimeData().hasFormat("application/x-pikap-songs"):
                    self.btn_favs.setStyleSheet(
                        f"QPushButton {{ border: 1.5px dashed {self._accent_color}; background: rgba(255,255,255,0.08); border-radius: 8px; text-align: left; padding-left: 10px; color: #FFFFFF; }}"
                    )
                    event.acceptProposedAction()
                    return True
            elif et == QEvent.Type.DragLeave:
                self.btn_favs.setStyleSheet("")
                self.btn_favs._update_appearance(self._accent_color)
            elif et == QEvent.Type.Drop:
                self.btn_favs.setStyleSheet("")
                self.btn_favs._update_appearance(self._accent_color)
                if event.mimeData().hasFormat("application/x-pikap-songs"):
                    try:
                        raw = bytes(event.mimeData().data("application/x-pikap-songs")).decode("utf-8")
                        ids = [int(x) for x in json.loads(raw) if x is not None]
                        if ids:
                            self.songs_dropped_to_favorites.emit(ids)
                            event.acceptProposedAction()
                            return True
                    except Exception:
                        pass
        return super().eventFilter(obj, event)

    def set_theme_mode(self, theme: str):
        is_light = (theme == "light")
        logo_col = "#1C1C1E" if is_light else "#FFFFFF"
        self.logo_lbl.setPixmap(IconRenderer.get_pixmap("album", 22, logo_col, stroke_width=2.0))
        if hasattr(self, "btn_collapse"):
            col_icon = "#636366" if is_light else "#A1A1AA"
            icon_name = "panel_open" if getattr(self, "_collapsed", False) else "panel_close"
            self.btn_collapse.setIcon(IconRenderer.get_icon(icon_name, 16, col_icon))

    def retranslate_ui(self):
        from i18n import t, get_language
        is_en = (get_language() == "en")
        self.btn_home.raw_label = "Home" if is_en else "Ana Sayfa"
        self.btn_discover.raw_label = "Discover & Download" if is_en else "İndir"
        self.btn_library.raw_label = "Songs" if is_en else "Kitaplık"
        self.btn_favs.raw_label = "Favorites" if is_en else "Favoriler"
        self.btn_recent.raw_label = "Recently Added" if is_en else "Son Eklenenler"
        self.btn_artists.raw_label = "Artists" if is_en else "Sanatçılar"
        self.btn_albums.raw_label = "Albums" if is_en else "Albümler"
        if hasattr(self, "btn_add_song"):
            self.btn_add_song.setText("  Add Song" if is_en else "  Şarkı Ekle")
            self.btn_add_song.setToolTip("Add Song" if is_en else "Şarkı Ekle")

        for b in self._buttons:
            b._update_appearance(self._accent_color)

        self.col_title.setText("COLLECTION" if is_en else "KOLEKSİYON")
        self.pl_title.setText("PLAYLISTS" if is_en else "ÇALMA LİSTELERİ")
        if hasattr(self, "btn_add"):
            self.btn_add.setText("  Add Song" if is_en else "  Şarkı Ekle")
