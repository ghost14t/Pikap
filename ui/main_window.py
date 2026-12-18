"""
Pikap - Ana Uygulama Penceresi (Main Window)
Apple Music & Spotify standartlarında modern, minimalist, akıcı masaüstü müzik çalar.
"""

import os
import sys
import shutil
from pathlib import Path
from typing import List, Optional, Dict, Any

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QListView, QStackedWidget, QFileDialog, QMessageBox, QMenu,
    QAbstractItemView, QAbstractScrollArea, QSystemTrayIcon, QStyle, QScrollArea, QFrame,
    QGridLayout, QPushButton, QGraphicsOpacityEffect
)
from PySide6.QtGui import (
    QStandardItemModel, QStandardItem, QShortcut, QKeySequence,
    QIcon, QPixmap, QColor, QCursor
)
from PySide6.QtCore import Qt, QSize, QUrl, QPoint, QTimer, QVariantAnimation, QPropertyAnimation, QEasingCurve, QEvent

from db import Database, get_app_dir
from player import PlayerController, RepeatMode
from tagger import (
    is_supported_file, read_track_metadata, extract_dominant_color,
    fetch_itunes_cover, crop_to_square, get_fallback_cover_pixmap,
    write_metadata_to_file, find_and_embed_missing_cover
)
from bgs import BackgroundWidget

from ui.icons import IconRenderer
from ui.sidebar import SidebarWidget
from ui.top_header import TopHeaderBar
from ui.track_delegate import ModernTrackDelegate, DraggableTrackListView, AZFastScroller, format_duration_sec
from pikap_platform.windows_taskbar import WindowsTaskbarController
from ui.bottom_player import BottomPlayerBar
from ui.empty_state import EmptyStateWidget
from ui.now_playing_sheet import NowPlayingSheet
from ui.home_view import HomeViewWidget
from ui.discover_view import DiscoverViewWidget
from ui.queue_panel import QueuePanelWidget
from ui.lyrics_panel import LyricsPanel
from ui.artist_album_view import ArtistAlbumGridItem, ArtistAlbumDetailView
from ui.command_palette import CommandPaletteDialog
from ui.equalizer_dialog import EqualizerDialog
from ui.settings_dialog import SettingsDialog
from ui.tag_editor_dialog import TagEditorDialog
from ui.playlist_dialog import AddToPlaylistDialog
from ui.toast import ToastNotification
from ui.floating_island import FloatingIslandWidget
from ui.wrapped_view import WrappedViewWidget
from ui.duplicate_cleaner import DuplicateCleanerDialog
from ui.export_dialog import ExportDialog
from ui.album_dialogs import MoveToAlbumDialog, AlbumEditorDialog, AddSongsToAlbumDialog
from ui.edit_details_dialog import EditDetailsDialog, AlbumSaveWorker, AlbumSaveSignals
from media_keys import GlobalMediaKeyManager
from pikap_platform.windows_media import WindowsMediaManager
from ui.settings_dialog import SettingsOverlay
from ui.smart_playlists import SMART_PLAYLISTS, get_smart_playlist_songs
from ui.mini_player import MiniPlayerWindow
from ui.share_card_dialog import ShareCardDialog
from lyrics_fetcher import AutoLyricsWorker
from remote_server import RemoteControlServer
from ui.cover_wall_view import CoverWallView, clear_wall_cover_cache
from ui.library_health_view import LibraryHealthView
from ui.title_bar import CustomTitleBar
from audio_analyzer import AnalysisManager
from mood_engine import get_mood_songs, get_all_mood_counts, find_similar_songs, MOOD_METADATA


class MainWindow(QMainWindow):
    """Modern Pikap Masaüstü Müzik Çalar Ana Penceresi."""

    def __init__(self, initial_files: Optional[List[str]] = None):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("Pikap")
        self.setMinimumSize(940, 620)
        self.setAcceptDrops(True)
        self._dwm_applied = False
        self._accent_anim: Optional[QVariantAnimation] = None

        # Çekirdek modüller
        self.db = Database()
        self.player = PlayerController(self)
        self.player.set_database(self.db)
        self.analysis_manager = AnalysisManager(self.db, self)
        self._initial_files = initial_files or []

        # Durum değişkenleri
        self._current_nav = "library"          # "home", "library", "favorites", "recent", "artists", "albums", "playlist", "mood", "health"
        self._current_playlist_id: Optional[int] = None
        self._current_mood_id: Optional[str] = None
        self._play_recorded_for_id: Optional[int] = None
        self._last_pos_ms: int = 0
        self._play_accum_ms: int = 0
        self._current_sort: str = "date_desc"
        self._search_text: str = ""
        self._songs_cache: List[dict] = []
        self._accent_color = QColor("#FF4D5E") # Varsayılan vurgu
        self._force_quit: bool = False
        self._bg_playback_notified: bool = False
        self._private_session: bool = False
        self._library_view_mode: str = "list"
        self._active_library_chip: str = "all"
        self._page_anim: Optional[QPropertyAnimation] = None

        # Windows SMTC Medya Yöneticisi & Görev Çubuğu Önizleme Kontrolleri
        self.windows_media = WindowsMediaManager(self)
        self.win_taskbar = WindowsTaskbarController(self)

        self._build_ui()
        self._setup_shortcuts()
        self._setup_signals()
        self._setup_tray_icon()
        self._restore_app_state()

        # Kitaplığı yükle
        self.refresh_library()
        self._show_page("library")

        # Klasör İzleyici (Arka planda takılmadan hızlı klasör senkronizasyonu)
        try:
            from folder_watcher import FolderWatcherManager
            self.folder_watcher = FolderWatcherManager(self.db, self)
            self.folder_watcher.new_files_detected.connect(self._import_files_chunked)
            QTimer.singleShot(900, self.folder_watcher.start_background_sync)
        except Exception:
            self.folder_watcher = None

        # Komut satırından dosya açıldıysa ("Dosyayla Aç" / çift tıklama)
        if self._initial_files:
            QTimer.singleShot(250, self._open_initial_files)

        # Arka plan şarkı analizi (kaldığı yerden devam eder)
        QTimer.singleShot(2500, self.analysis_manager.start_pending_library_analysis)

    # -------------------------------------------------------------
    # Kullanıcı Arayüzü Kurulumu
    # -------------------------------------------------------------
    def _build_ui(self):
        central_widget = QWidget(self)
        central_widget.setObjectName("centralWidget")
        self.setCentralWidget(central_widget)

        # En altta duran hareketli arka plan sistemi
        self.bg_widget = BackgroundWidget(central_widget)
        self.bg_widget.lower()

        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Özel Koyu Pencere Başlık Çubuğu
        self.title_bar = CustomTitleBar(central_widget)
        root_layout.addWidget(self.title_bar)

        # Ana Gövde: Sol Kenar Çubuğu + Orta İçerik + Sağ Çekmeceler
        main_body = QHBoxLayout()
        main_body.setContentsMargins(0, 0, 0, 0)
        main_body.setSpacing(0)

        # 1. Sol Kenar Çubuğu
        self.sidebar = SidebarWidget(self)
        main_body.addWidget(self.sidebar)

        # 2. Orta İçerik Alanı
        content_area = QWidget(self)
        content_layout = QVBoxLayout(content_area)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        # Üst Başlık & Arama Çubuğu
        self.top_header = TopHeaderBar(self)
        content_layout.addWidget(self.top_header)

        # Sayfalar Stack'i
        self.pages_stack = QStackedWidget(self)

        # Sayfa 0: Boş Kitaplık Karşılama
        self.empty_state = EmptyStateWidget(self)
        self.empty_state.add_files_clicked.connect(self.action_add_files)
        self.pages_stack.addWidget(self.empty_state)

        # Sayfa 1: Ana Sayfa (Home View)
        self.home_view = HomeViewWidget(self)
        self.home_view.song_selected.connect(self._on_home_song_clicked)
        self.home_view.play_song_requested.connect(self._on_home_song_clicked)
        self.home_view.play_all_requested.connect(self._play_all_from_detail)
        self.home_view.mood_play_requested.connect(self._play_mood_playlist)
        self.home_view.edit_layout_clicked.connect(self._open_home_layout_editor)
        self.home_view.pinned_playlist_clicked.connect(lambda pid: self._on_sidebar_nav("playlist", pid))
        self.pages_stack.addWidget(self.home_view)

        # Sayfa 2: Şarkı Görünümü (Hızlı Filtre Hapları + Liste vs Izgara / Kart Modu)
        self.list_container = QWidget(self)
        list_main_layout = QVBoxLayout(self.list_container)
        list_main_layout.setContentsMargins(0, 0, 0, 0)
        list_main_layout.setSpacing(0)

        # Hızlı Filtre Hapları (Filter Chips) & Tek Tıkla Şarkı Radyosu Şeridi
        self.filter_chips_bar = QWidget(self.list_container)
        chips_layout = QHBoxLayout(self.filter_chips_bar)
        chips_layout.setContentsMargins(28, 2, 28, 8)
        chips_layout.setSpacing(7)

        self._chip_buttons: Dict[str, QPushButton] = {}
        self._chip_defs = [
            ("all", "Tümü", "All"),
            ("recent_played", "Son Dinlenenler", "Recently Played"),
            ("most_played", "En Çok Çalınanlar", "Most Played"),
            ("never_played", "Hiç Dinlenmeyenler", "Unplayed"),
            ("hq", "FLAC / Yüksek Kalite", "FLAC / High Quality"),
            ("favs", "Favoriler", "Favorites"),
        ]
        for cid, tr_lbl, _ in self._chip_defs:
            cbtn = QPushButton(tr_lbl, self.filter_chips_bar)
            cbtn.setCursor(Qt.CursorShape.PointingHandCursor)
            cbtn.setFixedHeight(28)
            cbtn.clicked.connect(lambda _, k=cid: self._on_library_chip_clicked(k))
            chips_layout.addWidget(cbtn)
            self._chip_buttons[cid] = cbtn

        chips_layout.addStretch()

        self.btn_song_radio = QPushButton("◉  Şarkı Radyosu", self.filter_chips_bar)
        self.btn_song_radio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_song_radio.setFixedHeight(28)
        self.btn_song_radio.setToolTip("Seçili veya çalan şarkıdan benzer atmosferde otomatik radyo başlat")
        self.btn_song_radio.clicked.connect(lambda: self._start_song_radio())
        chips_layout.addWidget(self.btn_song_radio)

        list_main_layout.addWidget(self.filter_chips_bar)
        self._refresh_filter_chip_styles()

        self.list_sub_stack = QStackedWidget(self.list_container)

        # 2A: Klasik Liste Görünümü
        self.table_widget = QWidget(self.list_container)
        list_layout = QVBoxLayout(self.table_widget)
        list_layout.setContentsMargins(28, 4, 28, 12)
        list_layout.setSpacing(8)

        # Tablo Sütun Başlıkları
        col_header = QHBoxLayout()
        col_header.setContentsMargins(14, 0, 14, 6)
        col_header.setSpacing(10)

        lbl_num = QLabel("#", self.table_widget)
        lbl_num.setObjectName("tableHeaderLabel")
        lbl_num.setFixedWidth(40)
        lbl_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col_header.addWidget(lbl_num)

        self.lbl_col_title = QLabel("BAŞLIK", self.table_widget)
        self.lbl_col_title.setObjectName("tableHeaderLabel")
        col_header.addWidget(self.lbl_col_title, stretch=1)

        self.lbl_col_album = QLabel("ALBÜM", self.table_widget)
        self.lbl_col_album.setObjectName("tableHeaderLabel")
        self.lbl_col_album.setFixedWidth(180)
        col_header.addWidget(self.lbl_col_album)

        self.lbl_col_dur = QLabel("SÜRE", self.table_widget)
        self.lbl_col_dur.setObjectName("tableHeaderLabel")
        self.lbl_col_dur.setFixedWidth(65)
        self.lbl_col_dur.setAlignment(Qt.AlignmentFlag.AlignRight)
        col_header.addWidget(self.lbl_col_dur)

        list_layout.addLayout(col_header)

        # Şarkı Listesi (Sol menüye sürükle-bırak ve çalma listesi sıralama destekli)
        self.track_list = DraggableTrackListView(self.table_widget)
        self.track_list.setObjectName("trackTable")
        self.track_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.track_list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.track_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.track_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.track_list.customContextMenuRequested.connect(self._show_context_menu)
        self.track_list.doubleClicked.connect(self._on_track_double_clicked)
        self.track_list.clicked.connect(self._on_track_single_clicked)
        self.track_list.tracks_reordered.connect(self._on_playlist_tracks_reordered)
        self.track_list.setMouseTracking(True)
        self.track_list.entered.connect(lambda idx: self.track_delegate.set_hovered_row(idx.row()))
        self.track_list.viewport().installEventFilter(self)

        app_inst = QApplication.instance()
        if app_inst:
            app_inst.installEventFilter(self)

        self.track_model = QStandardItemModel(self)
        self.track_list.setModel(self.track_model)
        self.track_delegate = ModernTrackDelegate(self.track_list)
        self.track_list.setItemDelegate(self.track_delegate)
        self.track_list.selectionModel().selectionChanged.connect(self._on_track_selection_changed)

        # Çoklu Seçim Toplu İşlem Çubuğu
        self.multi_action_bar = QFrame(self.table_widget)
        self.multi_action_bar.setStyleSheet(
            "QFrame { background: #1B1B1F; border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; }"
        )
        mab_l = QHBoxLayout(self.multi_action_bar)
        mab_l.setContentsMargins(14, 6, 14, 6)
        mab_l.setSpacing(8)
        self.lbl_multi_count = QLabel("0 şarkı seçildi", self.multi_action_bar)
        self.lbl_multi_count.setStyleSheet("color: #FFFFFF; font-size: 12.5px; font-weight: 700; background: transparent;")
        mab_l.addWidget(self.lbl_multi_count)
        mab_l.addStretch()

        mab_btn_qss = (
            "QPushButton { background: rgba(255,255,255,0.08); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 6px; font-size: 11.5px; font-weight: 600; padding: 5px 10px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.18); }"
        )
        for lbl_b, slot_fn in (
            ("Sıraya Ekle", self._multi_add_to_queue),
            ("Favorilere Ekle", self._multi_add_favorites),
            ("Çalma Listesine Ekle…", self._multi_add_to_playlist),
            ("Kitaplıktan Sil…", self._multi_delete_selected),
        ):
            mb = QPushButton(lbl_b, self.multi_action_bar)
            mb.setCursor(Qt.CursorShape.PointingHandCursor)
            mb.setStyleSheet(mab_btn_qss)
            mb.clicked.connect(slot_fn)
            mab_l.addWidget(mb)
        self.multi_action_bar.hide()
        list_layout.addWidget(self.multi_action_bar)

        track_row_hbox = QHBoxLayout()
        track_row_hbox.setContentsMargins(0, 0, 0, 0)
        track_row_hbox.setSpacing(4)
        track_row_hbox.addWidget(self.track_list, stretch=1)

        self.az_scroller = AZFastScroller(self.table_widget)
        self.az_scroller.letter_selected.connect(self._jump_to_az_letter)
        track_row_hbox.addWidget(self.az_scroller)
        list_layout.addLayout(track_row_hbox, stretch=1)

        # Liste altında hafif "Daha fazla şarkı ekle" satırı
        self.bottom_add_hint = QPushButton("＋ Daha fazla şarkı veya klasör ekle…", self.table_widget)
        self.bottom_add_hint.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bottom_add_hint.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px dashed rgba(255, 255, 255, 0.12);
                border-radius: 8px;
                color: #6B6B73;
                font-size: 12.5px;
                padding: 10px;
                margin-top: 4px;
            }
            QPushButton:hover {
                border-color: rgba(255, 255, 255, 0.28);
                color: #FFFFFF;
                background: #141416;
            }
        """)
        self.bottom_add_hint.clicked.connect(self.action_add_files)
        list_layout.addWidget(self.bottom_add_hint)
        self.list_sub_stack.addWidget(self.table_widget)

        # 2B: Sanallaştırılmış Kapak Duvarı Görünümü (Cover Wall)
        self.song_cover_wall = CoverWallView(self.list_container)
        self.song_cover_wall.song_play_requested.connect(self._on_cover_wall_song_play)
        self.song_cover_wall.customContextMenuRequested.connect(
            lambda pos: self._show_context_menu(pos, source_view=self.song_cover_wall)
        )
        self.list_sub_stack.addWidget(self.song_cover_wall)

        list_main_layout.addWidget(self.list_sub_stack)
        self.pages_stack.addWidget(self.list_container)

        # Sayfa 3: Sanatçılar / Albümler (Liste vs Kapak Duvarı)
        self.entity_stack = QStackedWidget(self)
        self.grid_scroll = QScrollArea(self.entity_stack)
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid_scroll.setStyleSheet("background: transparent; border: none;")

        self.grid_container = QWidget()
        self.grid_container.setStyleSheet("background: transparent;")
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(28, 10, 28, 20)
        self.grid_layout.setSpacing(18)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self.grid_scroll.setWidget(self.grid_container)
        self.entity_stack.addWidget(self.grid_scroll)

        self.entity_cover_wall = CoverWallView(self.entity_stack)
        self.entity_cover_wall.album_or_artist_clicked.connect(self._open_artist_album_details)
        self.entity_cover_wall.album_or_artist_play_requested.connect(self._play_artist_or_album)
        self.entity_cover_wall.customContextMenuRequested.connect(self._show_entity_wall_context_menu)
        self.entity_stack.addWidget(self.entity_cover_wall)
        self.pages_stack.addWidget(self.entity_stack)

        # Sayfa 4: Sanatçı / Albüm Detay Sayfası
        self.detail_view = ArtistAlbumDetailView(self)
        self.detail_view.back_clicked.connect(lambda: self._show_page(self._current_nav))
        self.detail_view.play_all_clicked.connect(self._play_all_from_detail)
        self.detail_view.shuffle_all_clicked.connect(self._shuffle_all_from_detail)
        self.detail_view.song_clicked.connect(self._on_detail_song_clicked)
        self.detail_view.song_favorite_toggled.connect(self._on_detail_song_favorite_toggled)
        self.detail_view.edit_album_clicked.connect(self._open_album_editor)
        self.detail_view.add_songs_to_album_clicked.connect(self._open_add_songs_to_album)
        self.detail_view.delete_album_clicked.connect(self._delete_album)
        self.detail_view.song_context_menu_requested.connect(self._show_song_context_menu)
        self.pages_stack.addWidget(self.detail_view)

        # Sayfa 5: YouTube Keşfet & Çevrim Dışı İndirici
        self.discover_view = DiscoverViewWidget(self.db, self)
        self.discover_view.play_online_stream.connect(self._on_play_online_stream)
        self.discover_view.pause_online_stream.connect(self.player.pause)
        self.discover_view.song_downloaded.connect(self._on_song_downloaded)
        self.pages_stack.addWidget(self.discover_view)

        # Sayfa 6: İstatistikler (Pikap Wrapped)
        self.wrapped_view = WrappedViewWidget(self.db, self)
        self.wrapped_view.play_song_requested.connect(lambda s: self.player.play_song_by_id(s["id"]))
        self.pages_stack.addWidget(self.wrapped_view)

        # Sayfa 7: Kitaplık Sağlığı Paneli
        self.health_view = LibraryHealthView(self.db, self)
        self.health_view.review_songs_requested.connect(self._open_filtered_songs_review)
        self.health_view.open_duplicates_requested.connect(self._open_duplicate_cleaner)
        self.health_view.find_covers_requested.connect(self._start_batch_cover_finder)
        self.health_view.enqueue_analysis_requested.connect(self._enqueue_health_analysis)
        self.health_view.tags_batch_updated.connect(self.refresh_library)
        self.pages_stack.addWidget(self.health_view)

        content_layout.addWidget(self.pages_stack, stretch=1)
        main_body.addWidget(content_area, stretch=1)

        # Yüzen Ada (Floating Island Widget)
        self.floating_island = FloatingIslandWidget()
        self.floating_island.restore_main_window.connect(self._show_window)
        self.floating_island.play_pause_clicked.connect(self.player.toggle_play_pause)
        self.floating_island.next_clicked.connect(self.player.next_track)
        self.floating_island.prev_clicked.connect(self.player.previous_track)
        self.floating_island.hide_requested.connect(self._on_fi_hidden)
        self.floating_island.always_on_top_changed.connect(lambda v: self.db.set_setting("fi_always_on_top", "1" if v else "0"))
        self.floating_island.position_changed.connect(self._on_fi_position_changed)

        # Apple Music Mini Oynatıcı (Always on Top)
        self.mini_player = MiniPlayerWindow()
        self.mini_player.restore_requested.connect(self._restore_from_mini_player)
        self.mini_player.play_pause_clicked.connect(self.player.toggle_play_pause)
        self.mini_player.next_clicked.connect(self.player.next_track)
        self.mini_player.prev_clicked.connect(self.player.previous_track)
        self.mini_player.seek_requested.connect(self.player.seek)

        # 3. Sağ Çekmeceler (Sıradaki Kuyruk ve Şarkı Sözleri - 200ms Kayarak Açılır)
        self._drawer_anims: dict = {}
        self._sb_hide_timers: dict = {}

        self.queue_panel = QueuePanelWidget(self)
        self.queue_panel._drawer_open = False
        self.queue_panel.close_requested.connect(lambda: self._animate_drawer(self.queue_panel, False))
        self.queue_panel.song_selected.connect(self._on_queue_song_selected)
        self.queue_panel.queue_cleared.connect(self.player.clear_queue)
        self.queue_panel.setFixedWidth(0)
        self.queue_panel.hide()
        main_body.addWidget(self.queue_panel)

        self.lyrics_panel = LyricsPanel(self)
        self.lyrics_panel._drawer_open = False
        self.lyrics_panel.close_requested.connect(lambda: self._animate_drawer(self.lyrics_panel, False))
        self.lyrics_panel.setFixedWidth(0)
        self.lyrics_panel.hide()
        main_body.addWidget(self.lyrics_panel)

        root_layout.addLayout(main_body, stretch=1)

        # 4. Alt Sabit Oynatıcı Çubuğu
        self.bottom_player = BottomPlayerBar(self)
        root_layout.addWidget(self.bottom_player)

        # 5. Tam Ekran 'Şu An Çalıyor' Overlay Sheet (Başlangıçta gizli)
        self.now_playing_sheet = NowPlayingSheet(self)
        self.now_playing_sheet.close_requested.connect(self._toggle_now_playing_sheet)
        self.now_playing_sheet.hide()

        # 6. Toast Bildirimi
        self.toast = ToastNotification(self)

        # 7. Modal Katman Ayarlar Penceresi (Overlay)
        self.settings_overlay = SettingsOverlay(self.db, self)
        self.settings_overlay.settings_changed.connect(self._on_settings_changed)
        self.settings_overlay.open_wrapped_clicked.connect(lambda: self._show_page("wrapped"))
        self.settings_overlay.audio_device_changed.connect(self.player.set_audio_output_device)
        self.settings_overlay.watched_folders_changed.connect(self._on_watched_folders_changed)
        self.settings_overlay.backup_requested.connect(self._export_backup_dialog)
        self.settings_overlay.restore_requested.connect(self._import_backup_dialog)
        self.settings_overlay.import_m3u_requested.connect(self._import_m3u_dialog)
        self.settings_overlay.show_missing_songs_requested.connect(lambda: self._load_smart_playlist("sp_missing", "Kayıp Şarkılar"))
        self.settings_overlay.analysis_pause_toggled.connect(self._on_analysis_pause_toggled)
        self.settings_overlay.open_health_requested.connect(lambda: self._on_sidebar_nav("health", None))
        self.settings_overlay.edit_home_layout_requested.connect(self._open_home_layout_editor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "bg_widget"):
            self.bg_widget.setGeometry(0, 0, self.width(), self.height())
            self.bg_widget.lower()
        if hasattr(self, "now_playing_sheet") and self.now_playing_sheet.isVisible():
            self.now_playing_sheet.setGeometry(0, 0, self.width(), self.height())
        if hasattr(self, "settings_overlay"):
            self.settings_overlay.setGeometry(self.rect())

    # -------------------------------------------------------------
    # Sinyal & Slot Bağlantıları
    # -------------------------------------------------------------
    def _setup_signals(self):
        # Kenar Çubuğu
        self.sidebar.nav_changed.connect(self._on_sidebar_nav)
        self.sidebar.add_files_clicked.connect(self.action_add_files)
        self.sidebar.add_folder_clicked.connect(self.action_add_folder)
        self.sidebar.playlist_created.connect(self._on_playlist_created)
        self.sidebar.playlist_renamed.connect(self._on_playlist_renamed)
        self.sidebar.playlist_edit_requested.connect(self._open_playlist_editor)
        self.sidebar.playlist_deleted.connect(self._on_playlist_deleted)
        self.sidebar.playlist_pin_toggled.connect(self._on_playlist_pin_toggled)
        self.sidebar.songs_dropped_to_playlist.connect(self._on_songs_dropped_to_playlist)
        self.sidebar.entity_dropped_to_playlist.connect(self._on_entity_dropped_to_playlist)
        self.sidebar.files_dropped_to_playlist.connect(self._on_files_dropped_to_playlist)
        self.sidebar.songs_dropped_to_favorites.connect(self._on_songs_dropped_to_favorites)
        self.sidebar.clean_duplicates_clicked.connect(self._open_duplicate_cleaner)
        self.sidebar.find_missing_covers_clicked.connect(self._start_batch_cover_finder)
        self.sidebar.export_clicked.connect(self._open_export_dialog)

        # Üst Çubuk
        self.top_header.search_changed.connect(self._on_search_changed)
        self.top_header.sort_changed.connect(self._on_sort_changed)
        self.top_header.view_mode_changed.connect(self._on_view_mode_changed)
        self.top_header.command_palette_clicked.connect(self._open_command_palette)
        self.top_header.settings_clicked.connect(self._open_settings)

        # Alt Oynatıcı Kontrolleri -> Player Controller
        self.bottom_player.play_pause_clicked.connect(self.player.toggle_play_pause)
        self.bottom_player.next_clicked.connect(self.player.next_track)
        self.bottom_player.prev_clicked.connect(self.player.previous_track)
        self.bottom_player.seek_requested.connect(self.player.seek)
        self.bottom_player.volume_changed.connect(self.player.set_volume)
        self.bottom_player.mute_clicked.connect(lambda: self.player.set_muted(not self.player.is_muted()))
        self.bottom_player.shuffle_clicked.connect(self.player.toggle_shuffle)
        self.bottom_player.repeat_clicked.connect(self.player.cycle_repeat_mode)

        # Alt Oynatıcı Panelleri
        self.bottom_player.cover_clicked.connect(self._toggle_now_playing_sheet)
        self.bottom_player.lyrics_clicked.connect(self._toggle_lyrics_panel)
        self.bottom_player.queue_clicked.connect(self._toggle_queue_panel)
        self.bottom_player.eq_clicked.connect(self._open_equalizer)
        self.bottom_player.dj_studio_clicked.connect(self._open_dj_studio)
        self.bottom_player.private_session_clicked.connect(self._toggle_private_session)
        self.bottom_player.sleep_clicked.connect(self._show_sleep_menu)
        self.bottom_player.sleep_extend_clicked.connect(self._extend_sleep_timer)
        self.bottom_player.sleep_cancel_clicked.connect(self.player.cancel_sleep_timer)
        self.bottom_player.mini_player_clicked.connect(self._toggle_mini_player)
        self.bottom_player.speed_clicked.connect(self._show_playback_speed_menu)
        self.bottom_player.ab_loop_clicked.connect(self.player.toggle_ab_point)
        self.bottom_player.audio_device_clicked.connect(self._show_audio_device_menu)
        self.player.playback_rate_changed.connect(self.bottom_player.set_playback_rate_ui)
        self.player.ab_loop_changed.connect(self.bottom_player.set_ab_loop_ui)
        self.lyrics_panel.seek_requested.connect(self.player.seek)
        self.lyrics_panel.lyrics_saved.connect(self._on_lyrics_file_saved)
        self.queue_panel.queue_song_selected.connect(self._on_queue_item_clicked)
        self.queue_panel.queue_item_removed.connect(self._on_queue_item_removed)
        self.queue_panel.queue_item_moved.connect(self.player.move_queue_item)
        self.queue_panel.history_tab_opened.connect(
            lambda: self.queue_panel.set_history_songs(self.db.get_recent_history_songs(30))
        )
        self.queue_panel.history_song_clicked.connect(self._play_single_song_with_library)

        # Now Playing Sheet Kontrolleri
        self.now_playing_sheet.play_pause_clicked.connect(self.player.toggle_play_pause)
        self.now_playing_sheet.next_clicked.connect(self.player.next_track)
        self.now_playing_sheet.prev_clicked.connect(self.player.previous_track)
        self.now_playing_sheet.seek_requested.connect(self.player.seek)
        self.now_playing_sheet.share_requested.connect(self._open_share_card_dialog)
        self.now_playing_sheet.similar_song_clicked.connect(self._play_single_song_with_library)

        # Arka Plan Ses Analizi Sinyalleri
        self.analysis_manager.waveform_ready.connect(self._on_waveform_ready)
        self.analysis_manager.analysis_progress.connect(self._on_analysis_progress)
        self.analysis_manager.analysis_finished.connect(self._on_analysis_finished)
        self.analysis_manager.analysis_error.connect(self.toast.show_message)

        # Player Controller -> UI
        self.player.song_changed.connect(self._on_player_song_changed)
        self.player.playback_state_changed.connect(self._on_playback_state_changed)
        self.player.position_changed.connect(self._on_player_position_changed)
        self.player.spectrum_updated.connect(self._on_live_spectrum)
        self.player.volume_changed.connect(self.bottom_player.set_volume)
        self.player.shuffle_changed.connect(self.bottom_player.set_shuffle)
        self.player.repeat_mode_changed.connect(self.bottom_player.set_repeat)
        self.player.queue_changed.connect(self._on_queue_updated)
        self.player.error_occurred.connect(lambda msg, _: self.toast.show_message(msg))
        self.player.sleep_timer_tick.connect(self._on_sleep_tick)
        self.player.sleep_timer_finished.connect(lambda: self.toast.show_message("Uyku zamanlayıcısı: Çalma durduruldu."))
        self.player.infinite_radio_needed.connect(self._on_infinite_radio_needed)
        self.player.audio_device_changed_auto.connect(self._on_audio_device_changed_auto)

        # Windows SMTC Kilit Ekranı ve Sistem Medya Paneli Bağlantıları
        if hasattr(self, "windows_media") and self.windows_media.is_available:
            self.windows_media.play_requested.connect(self.player.play)
            self.windows_media.pause_requested.connect(self.player.pause)
            self.windows_media.toggle_play_pause_requested.connect(self.player.toggle_play_pause)
            self.windows_media.next_requested.connect(self.player.next_track)
            self.windows_media.previous_requested.connect(self.player.previous_track)
            self.windows_media.stop_requested.connect(self.player.stop)
            self.windows_media.seek_requested.connect(self.player.seek)

        # Windows Görev Çubuğu Küçük Önizleme Kontrolleri
        if hasattr(self, "win_taskbar"):
            self.win_taskbar.prev_clicked.connect(self.player.previous_track)
            self.win_taskbar.play_pause_clicked.connect(self.player.toggle_play_pause)
            self.win_taskbar.next_clicked.connect(self.player.next_track)

        # Wi-Fi Uzaktan Kumanda Sunucusu (varsayılan KAPALI, ayarlardan açılır)
        try:
            self.remote = RemoteControlServer()
            self.remote.bridge.play_pause_requested.connect(self.player.toggle_play_pause)
            self.remote.bridge.next_requested.connect(self.player.next_track)
            self.remote.bridge.prev_requested.connect(self.player.previous_track)
            self.remote.bridge.volume_requested.connect(self.player.set_volume)
            self.remote.bridge.seek_requested.connect(self.player.seek)
            self.remote.bridge.enqueue_song_requested.connect(self._on_remote_enqueue_song)
            self.player.volume_changed.connect(lambda v: self.remote.update_state(volume=v))
            self.remote.update_library_cache(self.db.get_songs())
            if self.db.get_setting("remote_server_enabled", "0") == "1":
                self.remote.start()
        except Exception:
            pass

        # Windows Global Multimedya Tuşları (Win+L Kilit Ekranı & Arka Planda Müzik Değiştirme)
        try:
            self._media_keys = GlobalMediaKeyManager(self)
            self._media_keys.play_pause_triggered.connect(self.player.toggle_play_pause)
            self._media_keys.next_triggered.connect(self.player.next_track)
            self._media_keys.prev_triggered.connect(self.player.previous_track)
            self._media_keys.start()
        except Exception:
            pass

    # -------------------------------------------------------------
    # Klavye Kısayolları (Shortcuts)
    # -------------------------------------------------------------
    def _setup_shortcuts(self):
        # Boşluk veya P = Oynat / Duraklat
        sc_space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        sc_space.activated.connect(self._handle_play_pause_shortcut)

        sc_p = QShortcut(QKeySequence(Qt.Key.Key_P), self)
        sc_p.activated.connect(self._handle_play_pause_shortcut)

        # N = Sonraki Şarkı
        sc_n = QShortcut(QKeySequence(Qt.Key.Key_N), self)
        sc_n.activated.connect(self._handle_next_shortcut)

        # B = Önceki Şarkı
        sc_b = QShortcut(QKeySequence(Qt.Key.Key_B), self)
        sc_b.activated.connect(self._handle_prev_shortcut)

        # ← / → = 5 sn geri / ileri
        sc_left = QShortcut(QKeySequence(Qt.Key.Key_Left), self)
        sc_left.activated.connect(lambda: self.player.seek_relative(-5))

        sc_right = QShortcut(QKeySequence(Qt.Key.Key_Right), self)
        sc_right.activated.connect(lambda: self.player.seek_relative(5))

        # ↑ / ↓ = Ses seviyesi artır / azalt
        sc_up = QShortcut(QKeySequence(Qt.Key.Key_Up), self)
        sc_up.activated.connect(lambda: self.player.change_volume_relative(5))

        sc_down = QShortcut(QKeySequence(Qt.Key.Key_Down), self)
        sc_down.activated.connect(lambda: self.player.change_volume_relative(-5))

        # Ctrl+O = Şarkı ekle
        sc_open = QShortcut(QKeySequence.StandardKey.Open, self)
        sc_open.activated.connect(self.action_add_files)

        # Ctrl+K = Hızlı arama paleti
        sc_cmd = QShortcut(QKeySequence("Ctrl+K"), self)
        sc_cmd.activated.connect(self._open_command_palette)

        # Ctrl+L = Şarkı sözleri
        sc_lyrics = QShortcut(QKeySequence("Ctrl+L"), self)
        sc_lyrics.activated.connect(self._toggle_lyrics_panel)

        # Ctrl+Q = Uygulamadan Çıkış
        sc_quit = QShortcut(QKeySequence("Ctrl+Q"), self)
        sc_quit.activated.connect(self._do_quit)

        # Ctrl+U = Sıradaki kuyruk
        sc_queue = QShortcut(QKeySequence("Ctrl+U"), self)
        sc_queue.activated.connect(self._toggle_queue_panel)

        # Ctrl+E = Ayrıntıları düzenle
        sc_edit = QShortcut(QKeySequence("Ctrl+E"), self)
        sc_edit.activated.connect(self._shortcut_edit_details)

        # Ctrl+M = Apple Music Mini Oynatıcı
        sc_mini = QShortcut(QKeySequence("Ctrl+M"), self)
        sc_mini.activated.connect(self._toggle_mini_player)

        # Ctrl+, = Ayarlar Penceresi
        sc_settings = QShortcut(QKeySequence("Ctrl+,"), self)
        sc_settings.activated.connect(self._open_settings)

    def _handle_play_pause_shortcut(self):
        # Arama kutusuna yazı yazılıyorsa harfi engelleme
        if hasattr(self, "top_header") and self.top_header.search_box.hasFocus():
            return
        self.player.toggle_play_pause()

    def _handle_next_shortcut(self):
        if hasattr(self, "top_header") and self.top_header.search_box.hasFocus():
            return
        self.player.next_track()

    def _handle_prev_shortcut(self):
        if hasattr(self, "top_header") and self.top_header.search_box.hasFocus():
            return
        self.player.previous_track()

    # -------------------------------------------------------------
    # Sayfa ve Navigasyon Yönetimi
    # -------------------------------------------------------------
    def _on_sidebar_nav(self, nav_id: str, extra_data: Any):
        self._current_nav = nav_id
        self._current_mood_id = None
        if nav_id == "playlist":
            self._current_playlist_id = int(extra_data)
        elif nav_id == "mood":
            self._current_playlist_id = None
            self._current_mood_id = str(extra_data)
        else:
            self._current_playlist_id = None
        self._show_page(nav_id)

    def _fade_to_page(self, target_index: int):
        """Sayfalar arası yumuşak 160 ms opaklık geçişi sağlar."""
        if self.pages_stack.currentIndex() == target_index:
            return

        target_widget = self.pages_stack.widget(target_index)
        if not target_widget:
            self.pages_stack.setCurrentIndex(target_index)
            return

        eff = QGraphicsOpacityEffect(target_widget)
        target_widget.setGraphicsEffect(eff)
        eff.setOpacity(0.0)
        self.pages_stack.setCurrentIndex(target_index)

        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(160)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        anim.finished.connect(lambda: target_widget.setGraphicsEffect(None))
        anim.start()
        self._page_anim = anim

    def _on_view_mode_changed(self, mode: str):
        self._library_view_mode = mode
        if self._current_nav in ("artists", "albums"):
            self.db.set_setting(f"view_mode_{self._current_nav}", mode)
            if hasattr(self, "entity_stack"):
                self.entity_stack.setCurrentIndex(1 if mode == "grid" else 0)
                if mode == "grid":
                    kind = "artist" if self._current_nav == "artists" else "album"
                    items = self.db.get_artists() if kind == "artist" else self.db.get_albums()
                    self.entity_cover_wall.set_items(items, kind=kind)
            return

        if self._current_nav == "library":
            self.db.set_setting("view_mode_library", mode)
        if hasattr(self, "list_sub_stack"):
            self.list_sub_stack.setCurrentIndex(0 if mode == "list" else 1)
            if mode == "grid" and hasattr(self, "_songs_cache"):
                self.song_cover_wall.set_items(self._songs_cache, kind="song")
                self.song_cover_wall.set_upscaled_ids(self.db.get_upscaled_song_ids())

    def _on_cover_wall_song_play(self, song: dict):
        if song:
            if hasattr(self, "_songs_cache") and self._songs_cache:
                self.player.set_playlist(self._songs_cache, start_song_id=song["id"])
            self.player.play_song_by_id(song["id"])

    def _show_page(self, page_id: str):
        from i18n import get_language
        is_en = (get_language() == "en")

        total_songs = len(self.db.get_songs())
        if total_songs == 0 and not self._search_text:
            self._fade_to_page(0)
            self.top_header.set_title("Library" if is_en else "Kitaplık", "Add your music" if is_en else "Müziğinizi ekleyin")
            self.top_header.set_search_visible(False)
            return

        self.top_header.set_search_visible(True)
        self.top_header.set_view_mode_visible(page_id in ("library", "albums", "artists"))

        if page_id == "home":
            self.top_header.set_title("Home" if is_en else "Ana Sayfa", "Daily music & recommendations" if is_en else "Günün müziği ve öneriler")
            self.top_header.set_sort_visible(False)
            recent_p = self.db.get_recent_played_songs(10)
            recent_a = self.db.get_recently_added_songs(10)
            top_p = self.db.get_top_played_songs(10)

            counts = get_all_mood_counts(self.db)
            mood_items = []
            year_ago = self.db.get_on_this_day_last_year_songs(12)
            forgotten = self.db.get_forgotten_songs(12)
            home_layout = self.db.get_home_layout_config()
            pinned_pls = self.db.get_pinned_playlists()
            sec_tracks = {
                "for_you": top_p[:12] or recent_a[:12],
                "personal_mix": get_mood_songs(self.db, "focus")[:12] or recent_a[:12],
                "morning_energy": get_mood_songs(self.db, "energetic")[:12],
                "night_drive": get_mood_songs(self.db, "night")[:12] or get_mood_songs(self.db, "calm")[:12],
            }
            self.home_view.populate(
                recent_p, recent_a, top_p,
                mood_items=mood_items,
                year_ago=year_ago,
                forgotten=forgotten,
                show_moods=False,
                show_year_ago=(self.db.get_setting("home_show_year_ago", "1") == "1"),
                show_forgotten=(self.db.get_setting("home_show_forgotten", "1") == "1"),
                home_layout=home_layout,
                pinned_playlists=pinned_pls,
                section_tracks=sec_tracks,
            )
            self._fade_to_page(1)

        elif page_id == "discover":
            self.top_header.set_title("Discover & Download" if is_en else "İndir", "Search and download songs from Spotify or web" if is_en else "Spotify ve web üzerinden şarkı ara veya indir")
            self.top_header.set_search_visible(False)
            self.top_header.set_sort_visible(False)
            self._fade_to_page(5)

        elif page_id == "library":
            self.top_header.set_sort_visible(True)
            saved_mode = self.db.get_setting("view_mode_library", "list")
            self._library_view_mode = saved_mode
            self.top_header.set_view_mode_state(saved_mode)
            self._load_track_table_view("Songs" if is_en else "Kitaplık", favorites_only=False)

        elif page_id == "favorites":
            self.top_header.set_sort_visible(True)
            self._load_track_table_view("Favorites" if is_en else "Favoriler", favorites_only=True)

        elif page_id == "recent":
            self.top_header.set_sort_visible(True)
            self._load_track_table_view("Recently Added" if is_en else "Son Eklenenler", sort_by="date_desc")

        elif page_id == "mood":
            self.top_header.set_sort_visible(False)
            mid = self._current_mood_id or "calm"
            m_meta = next((m for m in MOOD_METADATA if m["id"] == mid), MOOD_METADATA[0])
            m_title = m_meta["name_en"] if is_en else m_meta["name_tr"]
            m_songs = get_mood_songs(self.db, mid)
            self._load_track_table_view(m_title, custom_songs=m_songs)

        elif page_id == "health":
            self.top_header.set_title("Library Health" if is_en else "Kitaplık Sağlığı", "Scan, clean & fix your collection offline" if is_en else "Koleksiyonunuzu çevrim dışı tarayın ve onarın")
            self.top_header.set_search_visible(False)
            self.top_header.set_sort_visible(False)
            self.health_view.refresh()
            self._fade_to_page(7)

        elif page_id == "playlist":
            self.top_header.set_sort_visible(True)
            pl_info = next((p for p in self.db.get_playlists() if p["id"] == self._current_playlist_id), None)
            pl_name = pl_info["name"] if pl_info else ("Playlist" if is_en else "Çalma Listesi")
            self._load_track_table_view(pl_name, playlist_id=self._current_playlist_id)

        elif page_id == "artists":
            self.top_header.set_title("Artists" if is_en else "Sanatçılar", "All artists in your library" if is_en else "Kitaplığınızdaki tüm sanatçılar")
            self.top_header.set_sort_visible(False)
            saved_mode = self.db.get_setting("view_mode_artists", "list")
            self.top_header.set_view_mode_state(saved_mode)
            self._populate_grid_view("artist", use_cover_wall=(saved_mode == "grid"))
            self._fade_to_page(3)

        elif page_id == "albums":
            self.top_header.set_title("Albums" if is_en else "Albümler", "All albums in your library" if is_en else "Kitaplığınızdaki tüm albümler")
            self.top_header.set_sort_visible(False)
            saved_mode = self.db.get_setting("view_mode_albums", "list")
            self.top_header.set_view_mode_state(saved_mode)
            self._populate_grid_view("album", use_cover_wall=(saved_mode == "grid"))
            self._fade_to_page(3)

        elif page_id == "wrapped":
            self.top_header.set_title("Pikap Wrapped", "Dinleme istatistikleriniz ve favorileriniz")
            self.top_header.set_search_visible(False)
            self.top_header.set_sort_visible(False)
            self.wrapped_view.refresh()
            self._fade_to_page(6)

    def _load_track_table_view(self, title: str, favorites_only: bool = False,
                               playlist_id: Optional[int] = None, sort_by: Optional[str] = None,
                               custom_songs: Optional[List[dict]] = None):
        sort = sort_by or self._current_sort
        is_library_main = (self._current_nav == "library" and custom_songs is None and playlist_id is None and not favorites_only)
        if hasattr(self, "filter_chips_bar"):
            self.filter_chips_bar.setVisible(is_library_main)
        if hasattr(self.track_list, "set_reorder_enabled"):
            self.track_list.set_reorder_enabled(playlist_id is not None and not self._search_text.strip())

        if custom_songs is not None:
            songs = list(custom_songs)
            if self._search_text.strip():
                from db import tr_lower
                q = tr_lower(self._search_text)
                songs = [s for s in songs if q in tr_lower(s.get("title", "")) or q in tr_lower(s.get("artist", ""))]
        elif playlist_id:
            songs = self.db.get_playlist_songs(playlist_id)
            if self._search_text.strip():
                from db import tr_lower
                q = tr_lower(self._search_text)
                songs = [s for s in songs if q in tr_lower(s.get("title", "")) or q in tr_lower(s.get("artist", ""))]
        else:
            eff_sort = sort
            if is_library_main:
                if self._active_library_chip == "recent_played":
                    eff_sort = "last_played_desc"
                elif self._active_library_chip == "most_played":
                    eff_sort = "play_count_desc"
            nl_res = None
            if is_library_main and self._search_text.strip():
                from smart_search_parser import execute_natural_search
                nl_res = execute_natural_search(self.db, self._search_text)

            if nl_res is not None:
                songs = nl_res["songs"]
                title = f"{title} · {nl_res['label']}"
            else:
                songs = self.db.get_songs(
                    query=self._search_text,
                    favorites_only=(favorites_only or (is_library_main and self._active_library_chip == "favs")),
                    sort_by=eff_sort
                )
            if is_library_main:
                if self._active_library_chip == "recent_played":
                    songs = [s for s in songs if s.get("last_played")]
                elif self._active_library_chip == "most_played":
                    songs = [s for s in songs if int(s.get("play_count") or 0) > 0]
                elif self._active_library_chip == "never_played":
                    songs = [s for s in songs if int(s.get("play_count") or 0) == 0]
                elif self._active_library_chip == "hq":
                    songs = [
                        s for s in songs
                        if str(s.get("file_path") or "").lower().endswith((".flac", ".wav"))
                        or int(s.get("bitrate") or 0) >= 256
                    ]

        self._songs_cache = songs
        total_sec = sum(s.get("duration", 0) for s in songs) // 1000
        dur_str = format_duration_sec(total_sec)
        from i18n import get_language
        is_en = (get_language() == "en")
        self.top_header.set_title(title, f"{len(songs)} songs · {dur_str}" if is_en else f"{len(songs)} şarkı · {dur_str}")

        upscaled_ids = self.db.get_upscaled_song_ids()
        self.track_delegate.set_upscaled_ids(upscaled_ids)
        self.song_cover_wall.set_upscaled_ids(upscaled_ids)

        if self._library_view_mode == "grid" and self._current_nav == "library":
            self.list_sub_stack.setCurrentIndex(1)
            self.song_cover_wall.set_items(songs, kind="song")
        else:
            self.list_sub_stack.setCurrentIndex(0)
            self.track_model.clear()
            for s in songs:
                item = QStandardItem()
                item.setData(s, Qt.ItemDataRole.UserRole)
                self.track_model.appendRow(item)

        # Görünümdeki çalan şarkı vurgusunu koru (müziği kesinlikle durdurma/kesme)
        curr_song = self.player.get_current_song()
        curr_id = curr_song.get("id") if curr_song else None
        if not self.player.get_playlist() and songs:
            self.player.set_playlist(songs, start_song_id=curr_id)
        self.track_delegate.set_playing_track(curr_id, self.player.is_playing())
        self.song_cover_wall.set_playing_id(curr_id)

        self._fade_to_page(2)

    def _populate_grid_view(self, item_type: str, use_cover_wall: bool = False):
        items = self.db.get_artists() if item_type == "artist" else self.db.get_albums()
        if self._search_text.strip():
            q = self._search_text.strip().lower()
            key = "artist_name" if item_type == "artist" else "album_name"
            items = [it for it in items if q in (it.get(key) or "").lower() or q in (it.get("artist_name") or "").lower()]

        if use_cover_wall:
            self.entity_stack.setCurrentIndex(1)
            self.entity_cover_wall.set_items(items, kind=item_type)
            return

        self.entity_stack.setCurrentIndex(0)
        # Izgarayı temizle
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        cols = 4
        for idx, data in enumerate(items):
            r = idx // cols
            c = idx % cols
            card = ArtistAlbumGridItem(item_type, data, self.grid_container)
            card.clicked.connect(self._open_artist_album_details)
            card.play_requested.connect(self._play_artist_or_album)
            card.edit_requested.connect(self._edit_album_by_name)
            card.context_menu_requested.connect(self._show_entity_context_menu)
            self.grid_layout.addWidget(card, r, c)

    def _play_artist_or_album(self, item_type: str, name: str):
        songs = self.db.get_songs_by_artist(name) if item_type == "artist" else self.db.get_songs_by_album(name)
        if songs:
            self.player.set_playlist(songs, start_song_id=songs[0]["id"])
            self.player.play_song_by_id(songs[0]["id"])
        else:
            self.toast.show_message("Bu albümde çalınacak şarkı bulunamadı.")

    def _edit_album_by_name(self, item_type: str, name: str):
        if item_type != "album":
            return
        songs = self.db.get_songs_by_album(name)
        artist = songs[0].get("artist", "") if songs else ""
        self._open_album_editor(name, artist, songs)

    def _show_entity_wall_context_menu(self, pos: QPoint):
        idx = self.entity_cover_wall.indexAt(pos)
        if not idx.isValid():
            return
        data = idx.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind = data.get("_wall_kind", "album")
        name = data.get("artist_name", "") if kind == "artist" else data.get("album_name", "")
        if name:
            self._show_entity_context_menu(kind, name, self.entity_cover_wall.viewport().mapToGlobal(pos))

    def _show_entity_context_menu(self, item_type: str, name: str, global_pos: QPoint):
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        act_open = menu.addAction("Sanatçıyı Aç" if item_type == "artist" else "Albümü Aç")
        act_play = menu.addAction("Tümünü Çal")
        act_shuffle = menu.addAction("Karıştır ve Çal")
        act_edit = None
        act_add_songs = None
        act_delete = None
        if item_type == "album":
            menu.addSeparator()
            act_add_songs = menu.addAction("Albüme Şarkı Ekle…")
            act_edit = menu.addAction("Ayrıntıları düzenle…")
            act_delete = menu.addAction("Albümü Sil…")

        action = menu.exec(global_pos)
        if action == act_open:
            self._open_artist_album_details(item_type, name)
        elif action == act_play:
            self._play_artist_or_album(item_type, name)
        elif action == act_shuffle:
            songs = self.db.get_songs_by_artist(name) if item_type == "artist" else self.db.get_songs_by_album(name)
            self._shuffle_all_from_detail(songs)
        elif act_add_songs is not None and action == act_add_songs:
            self._open_add_songs_to_album(name)
        elif act_edit is not None and action == act_edit:
            self._edit_album_by_name(item_type, name)
        elif act_delete is not None and action == act_delete:
            songs = self.db.get_songs_by_album(name)
            self._delete_album(name, songs)

    def _open_add_songs_to_album(self, album_name: str):
        dlg = AddSongsToAlbumDialog(album_name, self.db, self)
        if dlg.exec():
            clear_wall_cover_cache()
            self.refresh_library()
            songs = self.db.get_songs_by_album(album_name)
            if self.pages_stack.currentIndex() == 4:
                self.detail_view.load_details("album", album_name, songs)
            if self._current_nav in ("albums", "artists"):
                saved_mode = self.db.get_setting(f"view_mode_{self._current_nav}", "list")
                kind = "artist" if self._current_nav == "artists" else "album"
                self._populate_grid_view(kind, use_cover_wall=(saved_mode == "grid"))
            self.toast.show_message(f"Seçilen şarkılar '{album_name}' albümüne eklendi.")

    def _delete_album(self, album_name: str, songs: list):
        if not songs:
            songs = self.db.get_songs_by_album(album_name)
        if not songs:
            self.toast.show_message("Bu albümde silinecek şarkı bulunamadı.")
            return
        reply = QMessageBox.question(
            self,
            "Albümü Kitaplıktan Sil",
            f"'{album_name}' albümündeki {len(songs)} şarkıyı kitaplıktan silmek istediğinize emin misiniz?\n"
            "(Bilgisayarınızdaki ses dosyaları silinmez)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        for s in songs:
            self.db.delete_song(s["id"])
        clear_wall_cover_cache()
        self.refresh_library()
        self.toast.show_message(f"'{album_name}' albümü kitaplıktan silindi.")
        self._current_nav = "albums"
        self._show_page("albums")

    def _on_detail_song_favorite_toggled(self, song: dict):
        if not song:
            return
        new_fav = self.db.toggle_favorite(song["id"])
        song["favorite"] = 1 if new_fav else 0
        self.refresh_library()

    def _open_artist_album_details(self, item_type: str, name: str):
        songs = self.db.get_songs_by_artist(name) if item_type == "artist" else self.db.get_songs_by_album(name)
        self.detail_view.load_details(item_type, name, songs)
        curr = self.player.get_current_song()
        curr_id = curr.get("id") if curr else None
        self.detail_view.set_playing_track(curr_id, self.player.is_playing())
        self.pages_stack.setCurrentIndex(4)

    def _play_all_from_detail(self, songs: List[dict]):
        if songs:
            self.player.set_playlist(songs, start_song_id=songs[0]["id"])
            self.player.play_song_by_id(songs[0]["id"])

    def _shuffle_all_from_detail(self, songs: List[dict]):
        if songs:
            import random
            shuffled = list(songs)
            random.shuffle(shuffled)
            self.player.set_playlist(shuffled, start_song_id=shuffled[0]["id"])
            self.player.play_song_by_id(shuffled[0]["id"])

    def _on_detail_song_clicked(self, song: dict):
        if not song:
            return
        if hasattr(self.detail_view, "_songs") and self.detail_view._songs:
            self.player.set_playlist(self.detail_view._songs, start_song_id=song.get("id"))
        self.player.play_song_by_id(song["id"])
        self.detail_view.set_playing_track(song["id"], True)

    def _on_play_online_stream(self, stream_url: str, video_data: dict):
        self.player.play_stream_url(stream_url, video_data)
        self.bottom_player.update_track_info(video_data)
        self.now_playing_sheet.update_track(video_data, True)
        self.toast.show_message(f"Çevrim içi çalınıyor: {video_data.get('title')}")

    def _on_song_downloaded(self, meta: dict):
        self.refresh_library()
        self.toast.show_message(f"'{meta.get('title')}' indirildi ve kitaplığınıza eklendi!")

    def _open_duplicate_cleaner(self):
        dlg = DuplicateCleanerDialog(self.db, self)
        dlg.songs_deleted.connect(lambda cnt: (self.refresh_library(), self.toast.show_message(f"{cnt} kopya şarkı temizlendi.")))
        dlg.exec()

    def _open_export_dialog(self):
        dlg = ExportDialog(self.db, self)
        dlg.exec()

    def _start_auto_lyrics_worker(self, file_path: str, title: str, artist: str, duration_ms: int):
        try:
            online_ok = (self.db.get_setting("online_lyrics_enabled", "1") == "1")
            worker = AutoLyricsWorker(file_path, title, artist, duration_ms, online_enabled=online_ok, parent=self)
            worker.lyrics_found.connect(self._on_auto_lyrics_found)
            worker.lyrics_failed.connect(self._on_auto_lyrics_failed)
            worker.start()
            self._lyrics_worker = worker
        except Exception:
            pass

    def _on_auto_lyrics_failed(self):
        if hasattr(self, "lyrics_panel") and self.lyrics_panel.isVisible() and not self.lyrics_panel._lyrics_data:
            self.lyrics_panel.show_status_message(
                "Bu şarkı için şarkı sözü bulunamadı.\n"
                "(.lrc dosyasını şarkıyla aynı klasöre koyabilirsiniz)"
            )

    def _on_auto_lyrics_found(self, lrc_path: str):
        curr = self.player.get_current_song()
        if not curr:
            last_id = self.db.get_setting("last_song_id")
            if last_id:
                try:
                    curr = self.db.get_song_by_id(int(last_id))
                except Exception:
                    curr = None
        if curr:
            self.lyrics_panel.load_track(curr.get("file_path", ""))
            self.lyrics_panel.update_position(self.player.get_position())
            if hasattr(self, "now_playing_sheet"):
                self.now_playing_sheet._load_sing_lyrics()
            if not self.lyrics_panel.isVisible():
                self.toast.show_message("Canlı senkron şarkı sözleri bulundu! (Ctrl+L)")

    # -------------------------------------------------------------
    # Oynatıcı Olayları & Dinamik Vurgu Rengi
    # -------------------------------------------------------------
    def _on_player_song_changed(self, song: dict):
        self.bottom_player.update_track_info(song)
        self.now_playing_sheet.update_track(song, self.player.is_playing())
        self.floating_island.update_track(song, self.player.is_playing())
        self.mini_player.update_track(song, self.player.is_playing())

        song_id = song.get("id")
        self.track_delegate.set_playing_track(song_id, self.player.is_playing())
        self.song_cover_wall.set_playing_id(song_id)
        self.detail_view.set_playing_track(song_id, self.player.is_playing())

        # Dalga formu öncelikli yükle/üret & Benzer şarkılar
        self.bottom_player.set_waveform_data(None)
        self.now_playing_sheet.set_waveform_data(None)
        if song_id:
            self.analysis_manager.prioritize_waveform(song)
            self.now_playing_sheet.set_similar_songs(find_similar_songs(self.db, song_id, limit=4))
        else:
            self.now_playing_sheet.set_similar_songs([])

        if hasattr(self, "remote"):
            self.remote.update_state(
                title=song.get("title", ""),
                artist=song.get("artist", ""),
                is_playing=self.player.is_playing(),
                volume=self.player.get_volume(),
                duration_ms=song.get("duration", 0),
                cover_path=song.get("cover_path"),
            )

        # Kuyruk açıksa güncelle
        if self.queue_panel.isVisible():
            self._on_queue_updated()

        # Otomatik online senkron şarkı sözleri çekme (LRCLIB)
        file_path = song.get("file_path", "")
        title = song.get("title", "")
        artist = song.get("artist", "")
        duration_ms = song.get("duration", 0)
        if file_path and title:
            self._start_auto_lyrics_worker(file_path, title, artist, duration_ms)

        # Kapak resmi yoksa iTunes Search API'den arka planda sessizce ara
        if not song.get("cover_path") and title and artist:
            self._fetch_online_cover_async(song_id, title, artist)

        # Arka Plan Widget'ına kapak ve rengi aktar
        if hasattr(self, "bg_widget"):
            c_path = song.get("cover_path")
            if c_path and os.path.exists(c_path):
                self.bg_widget.set_cover_image(QPixmap(c_path))
            else:
                self.bg_widget.set_cover_image(None)

        # Şarkı sözleri panelini güncelle
        if self.lyrics_panel.isVisible():
            self.lyrics_panel.load_track(song.get("file_path", ""))

        # Dinamik Vurgu Rengi Çıkarımı
        accent_mode = self.db.get_setting("accent_mode", "auto")
        if accent_mode == "auto":
            target_color = extract_dominant_color(song.get("cover_path"))
        else:
            target_color = QColor(accent_mode)

        self._smooth_transition_accent_color(target_color)

        # İstatistik (30 saniyeden uzun dinlenince _on_player_position_changed içinde sayılır)
        if song_id:
            self._play_recorded_for_id = None
            self._play_accum_ms = 0
            self._last_pos_ms = 0
            self.db.set_setting("last_song_id", song_id)

        # Sistem başlığı
        title = song.get("title", "")
        artist = song.get("artist", "")
        self.setWindowTitle(f"Pikap — {title} ({artist})" if artist else f"Pikap — {title}")

        # Windows SMTC Kartını ve Tepsi Menüsünü Güncelle
        if hasattr(self, "windows_media"):
            self.windows_media.update_metadata(song)
        self._update_tray_track_label(song)

    def _fetch_online_cover_async(self, song_id: int, title: str, artist: str):
        import threading
        def worker():
            cov = fetch_itunes_cover(title, artist, self.db.covers_dir)
            if cov and song_id:
                try:
                    s_info = self.db.get_song_by_id(song_id)
                    if s_info and s_info.get("file_path") and os.path.exists(s_info["file_path"]):
                        with open(cov, "rb") as cf:
                            c_bytes = cf.read()
                        write_metadata_to_file(s_info["file_path"], title, artist, s_info.get("album", ""), c_bytes)
                except Exception:
                    pass
                self.db.update_song_metadata(song_id, title, artist, "", cov)
                QTimer.singleShot(0, lambda: self._on_cover_fetched(song_id, cov))
        threading.Thread(target=worker, daemon=True).start()

    def _start_batch_cover_finder(self):
        """Kapağı olmayan tüm şarkılar için internetten otomatik HD kapak indirip dosyaya gömer."""
        all_songs = self.db.get_songs()
        missing = [s for s in all_songs if not s.get("cover_path") or not os.path.exists(s.get("cover_path", ""))]
        if not missing:
            self.toast.show_message("Kütüphanenizdeki tüm şarkıların albüm kapağı mevcut! ✨")
            return

        self.toast.show_message(f"{len(missing)} şarkı için eksik kapaklar taranıyor… ⏳")
        import threading
        def worker():
            found_count = 0
            for s in missing:
                cov = find_and_embed_missing_cover(s, self.db.covers_dir, self.db)
                if cov:
                    found_count += 1
            def done():
                self.refresh_library()
                self.toast.show_message(f"{found_count} eksik albüm kapağı başarıyla indirildi ve gömüldü! 🎨")
            QTimer.singleShot(0, done)
        threading.Thread(target=worker, daemon=True).start()

    def _on_cover_fetched(self, song_id: int, cov_path: str):
        curr = self.player.get_current_song()
        if curr and curr.get("id") == song_id:
            curr["cover_path"] = cov_path
            self.bottom_player.update_track_info(curr)
            self.now_playing_sheet.update_track(curr, self.player.is_playing())
            self.floating_island.update_track(curr, self.player.is_playing())
            if hasattr(self, "az_scroller"):
                self.az_scroller.set_accent_color(c)
            if hasattr(self, "bg_widget"):
                self.bg_widget.set_cover_image(QPixmap(cov_path))

    def _smooth_transition_accent_color(self, target_color: QColor):
        """Vurgu rengini 480 ms içinde yumuşakça hedefe geçirir."""
        if self._accent_anim is not None:
            self._accent_anim.stop()
            self._accent_anim.deleteLater()
            self._accent_anim = None

        start_color = QColor(self._accent_color)
        anim = QVariantAnimation(self)
        anim.setDuration(480)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(start_color)
        anim.setEndValue(target_color)

        def on_step(val):
            c = QColor(val)
            self._accent_color = c
            self.sidebar.set_accent_color(c.name())
            self.track_delegate.set_accent_color(c)
            if hasattr(self.track_list, "set_accent_color"):
                self.track_list.set_accent_color(c)
            if hasattr(self, "_refresh_filter_chip_styles"):
                self._refresh_filter_chip_styles()
            self.bottom_player.set_accent_color(c)
            self.now_playing_sheet.set_accent_color(c)
            self.lyrics_panel.set_accent_color(c)
            self.home_view.set_accent_color(c)
            self.mini_player.set_accent_color(c)
            self.queue_panel.set_accent_color(c.name())
            self.song_cover_wall.set_accent_color(c)
            self.entity_cover_wall.set_accent_color(c)
            self.detail_view.set_accent_color(c)
            if hasattr(self, "remote"):
                self.remote.update_state(accent=c.name())
            if hasattr(self, "az_scroller"):
                self.az_scroller.set_accent_color(c)
            if hasattr(self, "bg_widget"):
                self.bg_widget.set_palette([c])
                self.bg_widget.update()

        anim.valueChanged.connect(on_step)
        self._accent_anim = anim
        anim.start()

    def _on_playback_state_changed(self, is_playing: bool):
        self.bottom_player.set_playback_state(is_playing)
        self.now_playing_sheet.set_playback_state(is_playing)
        self.mini_player.set_playback_state(is_playing)
        curr = self.player.get_current_song()
        curr_id = curr.get("id") if curr else None
        self.track_delegate.set_playing_track(curr_id, is_playing)
        self.detail_view.set_playing_track(curr_id, is_playing)
        self.floating_island.update_track(curr, is_playing)

        # Windows SMTC Durumu, Görev Çubuğu Kontrolleri ve Uyku Önleyiciyi Güncelle
        if hasattr(self, "windows_media"):
            self.windows_media.update_playback_state(is_playing)
        if hasattr(self, "win_taskbar"):
            self.win_taskbar.update_playback_state(is_playing)
        if hasattr(self, "discover_view"):
            self.discover_view.sync_external_playback_state(is_playing)
        self._update_keep_awake(is_playing)
        if hasattr(self, "remote"):
            self.remote.update_library_cache(self.db.get_songs())
        if hasattr(self, "analysis_manager"):
            self.analysis_manager.set_playing_state(is_playing)
        if hasattr(self, "remote"):
            self.remote.update_state(is_playing=is_playing)

    def _on_player_position_changed(self, current_ms: int, total_ms: int):
        self.bottom_player.set_position(current_ms, total_ms)
        self.now_playing_sheet.set_position(current_ms, total_ms)
        self.mini_player.set_position(current_ms, total_ms)
        if self.lyrics_panel.isVisible():
            self.lyrics_panel.update_position(current_ms)

        # 30 saniyeden uzun dinlenince dinleme geçmişine kaydet (Gizli Oturum kapalıysa)
        curr = self.player.get_current_song()
        if not self._private_session and curr and curr.get("id") and self.player.is_playing():
            sid = curr["id"]
            if self._play_recorded_for_id != sid:
                delta = current_ms - self._last_pos_ms
                if 0 < delta < 2500:
                    self._play_accum_ms += delta
                self._last_pos_ms = current_ms
                if self._play_accum_ms >= 30000:
                    self._play_recorded_for_id = sid
                    self.db.record_song_played(sid)

        # Windows SMTC & Görev Çubuğu İlerleme Güncellemesi (Saniyede bir)
        if current_ms % 1000 < 100:
            if hasattr(self, "windows_media"):
                self.windows_media.update_timeline(current_ms, total_ms)
            if hasattr(self, "win_taskbar"):
                self.win_taskbar.update_progress(current_ms, total_ms)
            if hasattr(self, "remote"):
                self.remote.update_state(position_ms=current_ms, duration_ms=total_ms)

    def _on_live_spectrum(self, bands: list):
        self.bottom_player.set_spectrum_levels(bands)
        if self.now_playing_sheet.isVisible():
            self.now_playing_sheet.set_spectrum_levels(bands)

    def _on_lyrics_file_saved(self, lrc_path: str):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.toast.show_message("Lyrics saved (.lrc)" if is_en else "Şarkı sözleri kaydedildi (.lrc)")
        if self.now_playing_sheet.isVisible() and self.now_playing_sheet._lyrics_mode:
            self.now_playing_sheet._load_sing_lyrics()

    def _toggle_now_playing_sheet(self):
        if self.now_playing_sheet.isVisible():
            self.now_playing_sheet.hide()
        else:
            self.now_playing_sheet.setGeometry(0, 0, self.width(), self.height())
            curr_song = self.player.get_current_song()
            self.now_playing_sheet.update_track(curr_song, self.player.is_playing())
            self.now_playing_sheet.show()
            self.now_playing_sheet.raise_()

    def _animate_drawer(self, panel: QWidget, open_drawer: bool, target_w: int = 320):
        """Sağ çekmece panellerini (Sözler / Kuyruk) 200 ms OutCubic ile kaydırarak açar/kapatır."""
        prev_anim = self._drawer_anims.get(panel)
        if prev_anim is not None:
            prev_anim.stop()
            prev_anim.deleteLater()
            self._drawer_anims.pop(panel, None)

        panel._drawer_open = open_drawer
        start_w = panel.width() if panel.isVisible() else 0
        end_w = target_w if open_drawer else 0

        if open_drawer and not panel.isVisible():
            panel.setFixedWidth(0)
            panel.show()

        if start_w == end_w:
            if not open_drawer:
                panel.hide()
            return

        anim = QVariantAnimation(self)
        anim.setDuration(200)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(start_w)
        anim.setEndValue(end_w)
        anim.valueChanged.connect(lambda val, p=panel: p.setFixedWidth(int(val)))

        def _on_done(p=panel, opening=open_drawer):
            self._drawer_anims.pop(p, None)
            if not opening:
                p.setFixedWidth(0)
                p.hide()
            else:
                p.setFixedWidth(target_w)

        anim.finished.connect(_on_done)
        self._drawer_anims[panel] = anim
        anim.start()

    def _toggle_lyrics_panel(self):
        want_open = not getattr(self.lyrics_panel, "_drawer_open", self.lyrics_panel.isVisible())
        self._animate_drawer(self.lyrics_panel, want_open)
        if want_open:
            curr = self.player.get_current_song()
            if not curr:
                last_id = self.db.get_setting("last_song_id")
                if last_id:
                    try:
                        curr = self.db.get_song_by_id(int(last_id))
                    except Exception:
                        curr = None
            if curr:
                fp = curr.get("file_path", "")
                self.lyrics_panel.load_track(fp)
                self.lyrics_panel.update_position(self.player.get_position())
                if not self.lyrics_panel._lyrics_data and fp and curr.get("title"):
                    self.lyrics_panel.show_status_message("Şarkı sözleri çevrim içi aranıyor…")
                    self._start_auto_lyrics_worker(
                        fp, curr.get("title", ""), curr.get("artist", ""), curr.get("duration", 0)
                    )

    def _toggle_queue_panel(self):
        want_open = not getattr(self.queue_panel, "_drawer_open", self.queue_panel.isVisible())
        if want_open:
            self._on_queue_updated()
        self._animate_drawer(self.queue_panel, want_open)

    def _on_queue_updated(self):
        curr_song = self.player.get_current_song()
        user_queue = self.player.get_queue()
        upcoming = []
        curr_idx = self.player._current_index
        pl = self.player.get_playlist()
        if 0 <= curr_idx < len(pl):
            upcoming = pl[curr_idx + 1:curr_idx + 16]
        self.queue_panel.update_queue(curr_song, user_queue, upcoming)
        if hasattr(self, "remote"):
            self.remote.update_queue_cache((user_queue or []) + (upcoming or []))

    def _on_remote_enqueue_song(self, song_id: int):
        song = self.db.get_song_by_id(song_id)
        if song:
            self.player.add_to_queue(song)
            self._on_queue_updated()
            self.toast.show_message(f"Pikap Jam: {song.get('title', '')} sıraya eklendi")

    def _on_queue_item_clicked(self, index: int):
        self.player.play_queue_index(index)

    def _on_queue_item_removed(self, index: int):
        self.player.remove_from_queue(index)

    def _on_queue_song_selected(self, index: int):
        # Listeden sıradaki parçaya atla
        curr_idx = self.player._current_index
        pl = self.player.get_playlist()
        target_idx = curr_idx + 1 + index
        if 0 <= target_idx < len(pl):
            self.player.play_song_by_id(pl[target_idx]["id"])

    def _toggle_mini_player(self):
        if self.mini_player.isVisible():
            self._restore_from_mini_player()
        else:
            self.mini_player.update_track(self.player.get_current_song(), self.player.is_playing())
            self.mini_player.set_accent_color(self._accent_color)
            curr_pos = self.player.media_player.position()
            curr_dur = self.player.media_player.duration()
            self.mini_player.set_position(curr_pos, curr_dur)
            self.hide()
            self.mini_player.show()

    def _restore_from_mini_player(self):
        self.mini_player.hide()
        self.show()
        self.activateWindow()

    def _open_share_card_dialog(self, song: Optional[dict] = None):
        target = song or self.player.get_current_song()
        if not target:
            self.toast.show_message("Paylaşılacak bir şarkı seçilmedi.")
            return
        dlg = ShareCardDialog(target, self._accent_color, self)
        dlg.exec()

    def _open_equalizer(self):
        import json
        eq_on = (self.db.get_setting("eq_enabled", "0") == "1")
        eq_preset = self.db.get_setting("eq_preset", "Düz (Flat)") or "Düz (Flat)"
        try:
            eq_gains = json.loads(self.db.get_setting("eq_gains_json", "[0,0,0,0,0,0,0,0,0,0]"))
            if not isinstance(eq_gains, list) or len(eq_gains) != 10:
                eq_gains = [0] * 10
        except Exception:
            eq_gains = [0] * 10

        dlg = EqualizerDialog(
            current_gains=[int(x) for x in eq_gains],
            is_enabled=eq_on,
            current_preset=eq_preset,
            accent_color=self._accent_color,
            parent=self,
        )
        dlg.eq_settings_changed.connect(self._on_eq_settings_changed)
        dlg.exec()

    def _on_eq_settings_changed(self, enabled: bool, gains: list, preset_name: str):
        import json
        clean_g = [int(x) for x in (gains or [0] * 10)][:10]
        self.db.set_setting("eq_enabled", "1" if enabled else "0")
        self.db.set_setting("eq_gains_json", json.dumps(clean_g))
        self.db.set_setting("eq_preset", str(preset_name or "Düz (Flat)"))
        self.player.set_equalizer(bool(enabled), clean_g)
        self.bottom_player.set_eq_active(self.player.is_eq_active())
        self._save_current_device_profile()

    def _save_current_device_profile(self):
        try:
            import json
            dev_id = self.player.get_current_audio_device_id()
            if not dev_id:
                return
            dev_name = ""
            for did, dname in self.player.get_audio_output_devices():
                if did == dev_id:
                    dev_name = dname
                    break
            dsp = self.player.get_dsp_state()
            eq_preset = self.db.get_setting("eq_preset", "Düz (Flat)") or "Düz (Flat)"
            self.db.save_device_audio_profile(
                dev_id, dev_name,
                dsp["eq_enabled"], eq_preset, dsp["eq_gains"],
                dsp["punch_enabled"], dsp["bass_db"], dsp["vocal_db"], dsp["treble_db"]
            )
        except Exception:
            pass

    def _on_audio_device_changed_auto(self, device_id: str, dev_name: str):
        prof = self.db.get_device_audio_profile(device_id)
        if prof:
            import json
            self.db.set_setting("eq_enabled", "1" if prof.get("eq_enabled") else "0")
            self.db.set_setting("eq_gains_json", json.dumps(prof.get("eq_gains") or [0] * 10))
            self.db.set_setting("eq_preset", prof.get("eq_preset") or "Düz (Flat)")
            self.player.set_equalizer(bool(prof.get("eq_enabled")), prof.get("eq_gains") or [0] * 10)
            self.player.set_studio_dsp(
                punch_enabled=bool(prof.get("punch_enabled")),
                bass_db=float(prof.get("bass_db") or 0.0),
                vocal_db=float(prof.get("vocal_db") or 0.0),
                treble_db=float(prof.get("treble_db") or 0.0),
            )
            self.bottom_player.set_eq_active(self.player.is_eq_active())
            self.toast.show_message(f"Cihaz profili uygulandı: {dev_name or 'Ses Çıkışı'}")

    def _open_dj_studio(self):
        from ui.dj_studio_dialog import DJStudioDialog
        dsp = self.player.get_dsp_state()
        dsp["tempo"] = self.player.get_playback_rate()
        dsp["crossfade"] = self.player._crossfade_sec
        dsp["ambience_mode"] = self.player.ambience.get_mode() if self.player.ambience else "off"
        dsp["ambience_vol"] = self.player.ambience.get_volume() if self.player.ambience else 35

        dlg = DJStudioDialog(dsp, accent_color=self._accent_color, parent=self)
        dlg.dsp_changed.connect(self._on_dj_dsp_changed)
        dlg.tempo_changed.connect(self.player.set_playback_rate)
        dlg.crossfade_changed.connect(self._on_dj_crossfade_changed)
        dlg.ambience_changed.connect(self._on_ambience_changed)
        dlg.exec()

    def _on_dj_dsp_changed(self, data: dict):
        self.player.set_studio_dsp(**data)
        self.bottom_player.set_eq_active(self.player.is_eq_active())
        for k in ("punch_enabled", "karaoke_enabled", "spatial_enabled", "skip_silence_enabled", "bpm_automix"):
            if k in data:
                self.db.set_setting(f"dsp_{k}", "1" if data[k] else "0")
        for k in ("bass_db", "vocal_db", "treble_db"):
            if k in data:
                self.db.set_setting(f"dsp_{k}", str(data[k]))
        self._save_current_device_profile()

    def _on_dj_crossfade_changed(self, sec: int):
        self.player.set_crossfade(sec)
        self.db.set_setting("crossfade", str(int(sec)))

    def _on_ambience_changed(self, mode: str, vol: int):
        if self.player.ambience is not None:
            self.player.ambience.set_volume(vol)
            self.player.ambience.set_mode(mode)
        self.db.set_setting("ambience_mode", mode)
        self.db.set_setting("ambience_vol", str(int(vol)))

    def _toggle_private_session(self):
        self._private_session = not self._private_session
        self.db.set_setting("private_session", "1" if self._private_session else "0")
        self.bottom_player.set_private_session_ui(self._private_session)
        self.toast.show_message(
            "Gizli Oturum Açık — dinlemeler geçmişe ve istatistiklere kaydedilmeyecek."
            if self._private_session
            else "Gizli Oturum Kapatıldı."
        )

    def _extend_sleep_timer(self):
        cur_sec = max(0, int(getattr(self.player, "_sleep_seconds_left", 0)))
        new_mins = max(10, (cur_sec // 60) + 10)
        self.player.start_sleep_timer(new_mins)

    def _on_infinite_radio_needed(self, last_song: dict):
        import threading
        from downloader import search_youtube, get_stream_audio_url
        q = f"{last_song.get('artist', '')} {last_song.get('title', '')} mix".strip()
        if not q:
            return
        self.toast.show_message("Sonsuz Radyo: Benzer parça bulunuyor…")

        def _worker():
            try:
                res = search_youtube(q, max_results=5)
                for cand in res:
                    if cand.get("url"):
                        s_url = get_stream_audio_url(cand["url"])
                        if s_url:
                            QTimer.singleShot(0, lambda u=s_url, vd=cand: self._on_play_online_stream(u, vd))
                            return
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _open_settings(self):
        if hasattr(self, "settings_overlay"):
            self.settings_overlay.open_overlay()

    def _on_settings_changed(self, data: dict):
        if "crossfade" in data:
            self.player.set_crossfade(int(data["crossfade"]))
        if "bg_type" in data and hasattr(self, "bg_widget"):
            self.bg_widget.set_fps(int(data.get("bg_fps", 30)))
            self.bg_widget.set_intensity(float(data.get("bg_intensity", 0.6)))
            self.bg_widget.set_type(data["bg_type"], data.get("bg_custom_path", ""))
        if "accent_mode" in data and data["accent_mode"] != "auto":
            self._smooth_transition_accent_color(QColor(data["accent_mode"]))
        if "visualizer_enabled" in data:
            vis = bool(data["visualizer_enabled"])
            if hasattr(self.bottom_player, "visualizer"):
                self.bottom_player.visualizer.setVisible(vis)
        # Yeni akıllı özellik ayarları
        if "normalize_enabled" in data:
            if hasattr(self.player, "set_normalize_enabled"):
                self.player.set_normalize_enabled(bool(data["normalize_enabled"]))
        if "smart_autoplay" in data:
            if hasattr(self.player, "set_smart_autoplay"):
                self.player.set_smart_autoplay(bool(data["smart_autoplay"]))
        if "theme_mode" in data:
            self._apply_theme_mode(data["theme_mode"])
        if "language" in data:
            from i18n import set_language
            set_language(data["language"])
            self.retranslate_ui()
            self.toast.show_message("Language set to English 🇬🇧" if data["language"] == "en" else "Dil Türkçe olarak ayarlandı 🇹🇷")
        if "progress_bar_style" in data:
            pstyle = data["progress_bar_style"]
            self.bottom_player.set_progress_bar_style(pstyle)
            self.now_playing_sheet.set_progress_bar_style(pstyle)
        if "analysis_enabled" in data:
            self.analysis_manager.set_enabled(bool(data["analysis_enabled"]))
            if data["analysis_enabled"]:
                self.analysis_manager.start_pending_library_analysis()
        if "analysis_idle_only" in data:
            self.analysis_manager.set_idle_only(bool(data["analysis_idle_only"]))
        if "analysis_cpu_priority" in data:
            self.analysis_manager.set_cpu_priority(str(data["analysis_cpu_priority"]))
        if data.get("key_changed") in ("home_show_moods", "home_show_year_ago", "home_show_forgotten", "mood_thresholds_json"):
            self._refresh_mood_counts()
            if self._current_nav == "home":
                self._show_page("home")
        if "remote_server_enabled" in data and hasattr(self, "remote"):
            if data["remote_server_enabled"]:
                if self.remote.start():
                    self.remote.update_library_cache(self.db.get_songs())
                    self.toast.show_message(f"Wi-Fi Kumanda açıldı: {self.remote.get_url()}")
            else:
                self.remote.stop()
                self.toast.show_message("Wi-Fi Kumanda kapatıldı.")

    def retranslate_ui(self):
        """Uygulamanın tüm metinlerini seçilen dile canlı olarak çevirir."""
        from i18n import get_language
        is_en = (get_language() == "en")
        if hasattr(self, "lbl_col_title"):
            self.lbl_col_title.setText("TITLE" if is_en else "BAŞLIK")
            self.lbl_col_album.setText("ALBUM" if is_en else "ALBÜM")
            self.lbl_col_dur.setText("DURATION" if is_en else "SÜRE")
        if hasattr(self, "bottom_add_hint"):
            self.bottom_add_hint.setText("＋ Add more songs or folders…" if is_en else "＋ Daha fazla şarkı veya klasör ekle…")
        if hasattr(self, "_chip_defs"):
            for cid, tr_lbl, en_lbl in self._chip_defs:
                b = self._chip_buttons.get(cid)
                if b:
                    b.setText(en_lbl if is_en else tr_lbl)
            self.btn_song_radio.setText("◉  Song Radio" if is_en else "◉  Şarkı Radyosu")
            self.btn_song_radio.setToolTip(
                "Start an automatic radio station based on the selected or playing track"
                if is_en else
                "Seçili veya çalan şarkıdan benzer atmosferde otomatik radyo başlat"
            )
            self._refresh_filter_chip_styles()
        if hasattr(self, "win_taskbar"):
            self.win_taskbar.update_playback_state(self.player.is_playing())
        for attr in ("sidebar", "top_header", "settings_overlay", "bottom_player",
                     "lyrics_panel", "queue_panel", "detail_view", "empty_state"):
            w = getattr(self, attr, None)
            if w and hasattr(w, "retranslate_ui"):
                w.retranslate_ui()
        self._show_page(self._current_nav)

    def _resolve_theme_mode(self, theme: str) -> str:
        if theme == "system":
            try:
                import winreg
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                ) as key:
                    val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                    return "light" if int(val) == 1 else "dark"
            except Exception:
                return "dark"
        return "light" if theme == "light" else "dark"

    def _apply_theme_mode(self, theme: str):
        from PySide6.QtWidgets import QApplication
        from ui.theme import set_theme_mode as set_global_theme
        resolved = self._resolve_theme_mode(theme)
        set_global_theme(resolved)
        qss_file = "styles_light.qss" if resolved == "light" else "styles.qss"
        if hasattr(sys, "_MEIPASS"):
            base_dir = Path(sys._MEIPASS)
        else:
            base_dir = Path(__file__).resolve().parent.parent
        qss_path = base_dir / qss_file
        if qss_path.exists():
            try:
                with open(qss_path, "r", encoding="utf-8") as f:
                    QApplication.instance().setStyleSheet(f.read())
                if hasattr(self, "bg_widget"):
                    self.bg_widget.set_theme_mode(resolved)
                if hasattr(self, "title_bar"):
                    self.title_bar.set_theme_mode(resolved)
                if hasattr(self, "sidebar"):
                    self.sidebar.set_theme_mode(resolved)
                if hasattr(self, "top_header"):
                    self.top_header.set_theme_mode(resolved)
                if hasattr(self, "bottom_player"):
                    self.bottom_player.set_theme_mode(resolved)
                if hasattr(self, "settings_overlay") and hasattr(self.settings_overlay, "set_theme_mode"):
                    self.settings_overlay.set_theme_mode(resolved)
                if hasattr(self, "discover_view") and hasattr(self.discover_view, "set_theme_mode"):
                    self.discover_view.set_theme_mode(resolved)
                if hasattr(self, "queue_panel") and hasattr(self.queue_panel, "set_theme_mode"):
                    self.queue_panel.set_theme_mode(resolved)
                if hasattr(self, "lyrics_panel") and hasattr(self.lyrics_panel, "set_theme_mode"):
                    self.lyrics_panel.set_theme_mode(resolved)
                if hasattr(self, "cover_wall_view") and hasattr(self.cover_wall_view, "set_light_mode"):
                    self.cover_wall_view.set_light_mode(resolved == "light")
                if hasattr(self, "library_health_view"):
                    self.library_health_view.refresh()
                self._refresh_filter_chip_styles()
                if hasattr(self, "track_list"):
                    self.track_list.viewport().update()
                if getattr(self, "_current_nav", "") == "home":
                    self._load_home_view()
                elif getattr(self, "_current_nav", "") in ("artists", "albums"):
                    self._show_page(self._current_nav)
                self.toast.show_message("Açık Beyaz Tema Aktif ☀️" if resolved == "light" else "Koyu Grafit Tema Aktif 🌙")
            except Exception:
                pass

    def _open_command_palette(self):
        dlg = CommandPaletteDialog(self.db, self)
        dlg.item_selected.connect(self._on_command_palette_selected)
        dlg.exec()

    def _on_command_palette_selected(self, action_type: str, data: Any):
        if action_type == "song":
            self.player.play_song_by_id(data["id"])
        elif action_type == "artist":
            self._open_artist_album_details("artist", data)
        elif action_type == "album":
            self._open_artist_album_details("album", data)

    def _show_sleep_menu(self):
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        for mins in (15, 30, 45, 60):
            act = menu.addAction(f"{mins} dakika sonra kapat")
            act.triggered.connect(lambda _, m=mins: self._start_sleep_timer(m))
        menu.addSeparator()
        act_cancel = menu.addAction("Zamanlayıcıyı İptal Et")
        act_cancel.triggered.connect(self.player.cancel_sleep_timer)

        btn_pos = self.bottom_player.btn_sleep.mapToGlobal(QPoint(0, -menu.sizeHint().height()))
        menu.exec(btn_pos)

    def _start_sleep_timer(self, minutes: int):
        self.player.start_sleep_timer(minutes)
        self.toast.show_message(f"Uyku zamanlayıcısı kuruldu: {minutes} dakika.")

    def _on_sleep_tick(self, sec_left: int):
        self.bottom_player.set_sleep_countdown(sec_left)
        if sec_left > 0:
            m = (sec_left + 59) // 60
            self.bottom_player.btn_sleep.setToolTip(f"Uyku: {m} dk kaldı")
        else:
            self.bottom_player.btn_sleep.setToolTip("Uyku Zamanlayıcısı")

    # -------------------------------------------------------------
    # Şarkı Listesi Etkileşimi & Bağlam Menüsü
    # -------------------------------------------------------------
    def _on_track_double_clicked(self, index):
        song = index.data(Qt.ItemDataRole.UserRole)
        if song:
            if self._songs_cache:
                self.player.set_playlist(self._songs_cache, start_song_id=song["id"])
            self.player.play_song_by_id(song["id"])

    def _on_track_single_clicked(self, index):
        song = index.data(Qt.ItemDataRole.UserRole)
        if not song:
            return
        # Kalp tıklama bölgesi kontrolü (sağdan 95-75 px arası)
        pos = self.track_list.mapFromGlobal(QCursor.pos())
        rect = self.track_list.visualRect(index)
        if rect.right() - 100 <= pos.x() <= rect.right() - 65:
            new_fav = self.db.toggle_favorite(song["id"])
            song["favorite"] = 1 if new_fav else 0
            self.track_model.itemFromIndex(index).setData(song, Qt.ItemDataRole.UserRole)
            self.track_delegate.trigger_heart_pop(song["id"])
            self.track_list.viewport().update()
        else:
            # Satıra tıklandığında parçayı başlat ve sırayı ayarla
            if self._songs_cache:
                self.player.set_playlist(self._songs_cache, start_song_id=song["id"])
            self.player.play_song_by_id(song["id"])

    def _on_home_song_clicked(self, song: dict):
        self.player.play_song_by_id(song["id"])

    def _show_context_menu(self, pos: QPoint, source_view=None):
        view = source_view or self.track_list
        selected_indexes = view.selectedIndexes()
        if not selected_indexes:
            return

        menu = QMenu(self)
        menu.setObjectName("contextMenu")

        if len(selected_indexes) == 1:
            song = selected_indexes[0].data(Qt.ItemDataRole.UserRole)
            act_play = menu.addAction("Şimdi Çal")
            act_queue = menu.addAction("Sıradaki Olarak Ekle")
            act_queue_end = menu.addAction("Kuyruğun Sonuna Ekle")
            act_radio = menu.addAction("◉ Şarkı Radyosu Başlat")
            act_similar = menu.addAction("Benzerlerini Çal")
            menu.addSeparator()

            fav_str = "Favorilerden Çıkar" if song.get("favorite") else "Favorilere Ekle"
            act_fav = menu.addAction(fav_str)
            act_add_pl = menu.addAction("Çalma Listesine Ekle…")
            act_move_album = menu.addAction("Başka Albüme Aktar…")
            act_edit = menu.addAction("Bilgileri Düzenle (Etiket/Kapak)…")
            act_edit_album = menu.addAction("Ayrıntıları düzenle…")
            act_trim = menu.addAction("Intro / Outro Kırp…")
            act_share = menu.addAction("Müzik Paylaşım Kartı Oluştur (Story)…")
            act_show_folder = menu.addAction("Dosyayı Klasörde Göster")

            # 1-5 Yıldız Puanlama Alt Menüsü
            rate_menu = menu.addMenu("Puan Ver (1–5 Yıldız)")
            rate_actions = {}
            curr_rating = int(song.get("rating") or 0)
            for r in range(5, 0, -1):
                mark = " ✓" if curr_rating == r else ""
                rate_actions[rate_menu.addAction(("★" * r) + ("☆" * (5 - r)) + mark)] = r
            rate_actions[rate_menu.addAction("Puanı Kaldır")] = 0

            # Eksik dosya ise Yeniden Bağla
            act_relink = None
            if not song.get("file_path") or not os.path.exists(song.get("file_path", "")):
                act_relink = menu.addAction("⚠ Kayıp Dosyayı Yeniden Bağla…")

            col_menu = menu.addMenu("Sütunları Seç")
            col_actions = {}
            vc = self.track_delegate.visible_columns
            for ck, clabel in [("rating", "Yıldız Puanı"), ("year", "Yıl"), ("genre", "Tür"), ("bitrate", "Bit Hızı (kbps)")]:
                act_c = col_menu.addAction(clabel)
                act_c.setCheckable(True)
                act_c.setChecked(bool(vc.get(ck, False)))
                col_actions[act_c] = ck

            menu.addSeparator()
            act_delete = menu.addAction("Kitaplıktan Sil…")

            action = menu.exec(view.viewport().mapToGlobal(pos))
            if action in rate_actions:
                r_val = rate_actions[action]
                self.db.set_song_rating(song["id"], r_val)
                self.refresh_library()
                self.toast.show_message(f"Puan güncellendi: {'★' * r_val if r_val else 'Kaldırıldı'}")
            elif action in col_actions:
                ck = col_actions[action]
                self.track_delegate.set_visible_columns({ck: action.isChecked()})
                self.db.set_setting(f"col_{ck}", "1" if action.isChecked() else "0")
            elif act_relink and action == act_relink:
                self._relink_missing_song(song)
            elif action == act_play:
                self.player.play_song_by_id(song["id"])
            elif action == act_radio:
                self._start_song_radio(song)
            elif action == act_similar:
                self._play_similar_to(song)
            elif action == act_queue:
                self.player.add_to_queue(song, play_next=True)
                self.toast.show_message("Sıradaki olarak eklendi.")
            elif action == act_queue_end:
                self.player.add_to_queue(song, play_next=False)
                self.toast.show_message("Kuyruğun sonuna eklendi.")
            elif action == act_fav:
                self.db.toggle_favorite(song["id"])
                self.refresh_library()
            elif action == act_add_pl:
                dlg = AddToPlaylistDialog(self.db, song["id"], self)
                dlg.exec()
                self._refresh_playlists()
            elif action == act_move_album:
                dlg = MoveToAlbumDialog(song, self.db, self)
                dlg.moved.connect(self._on_song_moved_album)
                dlg.exec()
            elif action == act_edit:
                dlg = TagEditorDialog(song, self.db.covers_dir, self)
                dlg.tags_updated.connect(self._on_tags_updated)
                dlg.exec()
            elif action == act_edit_album:
                alb = (song.get("album") or "").strip() or "Bilinmeyen Albüm"
                alb_songs = self.db.get_songs_by_album(alb) or [song]
                self._open_album_editor(alb, song.get("artist", ""), alb_songs)
            elif action == act_trim:
                from ui.dj_studio_dialog import TrackTrimDialog
                s_ms, e_ms = self.db.get_track_trim(song["id"])
                dlg = TrackTrimDialog(song, s_ms, e_ms, self)
                dlg.trim_saved.connect(lambda sid, sm, em: (
                    self.db.set_track_trim(sid, sm, em),
                    self.toast.show_message("Şarkı kırpma noktaları kaydedildi.")
                ))
                dlg.exec()
            elif action == act_share:
                self._open_share_card_dialog(song)
            elif action == act_show_folder:
                p = song.get("file_path", "")
                if p and os.path.exists(p):
                    import subprocess
                    subprocess.Popen(f'explorer /select,"{os.path.normpath(p)}"')
            elif action == act_delete:
                self._delete_songs_prompt([song["id"]])

        else:
            # Çoklu seçim (Toplu İşlemler)
            count = len(selected_indexes)
            menu.addAction(f"{count} şarkı seçildi").setEnabled(False)
            menu.addSeparator()
            act_queue_all = menu.addAction("Tümünü Sıradakilere Ekle")
            batch_rate_menu = menu.addMenu("Toplu Puan Ver (1–5 Yıldız)")
            batch_rates = {batch_rate_menu.addAction(("★" * r) + ("☆" * (5 - r))): r for r in range(5, 0, -1)}
            act_delete_all = menu.addAction("Seçilenleri Kitaplıktan Sil…")

            action = menu.exec(view.viewport().mapToGlobal(pos))
            if action == act_queue_all:
                for idx in selected_indexes:
                    s = idx.data(Qt.ItemDataRole.UserRole)
                    if s:
                        self.player.add_to_queue(s)
                self.toast.show_message(f"{count} şarkı sıraya eklendi.")
            elif action in batch_rates:
                r_val = batch_rates[action]
                for idx in selected_indexes:
                    s = idx.data(Qt.ItemDataRole.UserRole)
                    if s:
                        self.db.set_song_rating(s["id"], r_val)
                self.refresh_library()
                self.toast.show_message(f"{count} şarkıya {r_val} yıldız verildi.")
            elif action == act_delete_all:
                ids = [idx.data(Qt.ItemDataRole.UserRole)["id"] for idx in selected_indexes if idx.data(Qt.ItemDataRole.UserRole)]
                self._delete_songs_prompt(ids)

    def _delete_songs_prompt(self, song_ids: List[int]):
        count = len(song_ids)
        msg = f"Seçilen {count} şarkıyı kitaplığınızdan silmek istediğinize emin misiniz?" if count > 1 else "Bu şarkıyı kitaplığınızdan silmek istediğinize emin misiniz?"
        if QMessageBox.question(self, "Şarkıyı Sil", msg) == QMessageBox.StandardButton.Yes:
            self.db.delete_songs(song_ids, remove_file=True)
            self.refresh_library()
            self._show_page(self._current_nav)
            self.toast.show_message(f"{count} şarkı silindi.")

    def _on_tags_updated(self, updated_song: dict):
        self.db.update_song_metadata(
            updated_song["id"],
            updated_song["title"],
            updated_song["artist"],
            updated_song["album"],
            updated_song.get("cover_path")
        )
        self.refresh_library()
        curr = self.player.get_current_song()
        if curr and curr.get("id") == updated_song["id"]:
            self.bottom_player.update_track_info(updated_song)
            self.now_playing_sheet.update_track(updated_song, self.player.is_playing())

    def _on_song_moved_album(self, new_album: str):
        self.refresh_library()
        self.toast.show_message(f"Şarkı '{new_album}' albümüne aktarıldı.")
        if self._current_nav in ("albums", "artists"):
            self._show_page(self._current_nav)

    def _shortcut_edit_details(self):
        if self.pages_stack.currentIndex() == 4 and getattr(self.detail_view, "_item_type", "") == "album":
            name = getattr(self.detail_view, "_name", "")
            songs = getattr(self.detail_view, "_songs", [])
            artist = songs[0].get("artist", "") if songs else ""
            self._open_album_editor(name, artist, songs)
        elif self._current_nav == "playlist" and self._current_playlist_id:
            self._open_playlist_editor(self._current_playlist_id)
        elif hasattr(self, "track_list") and self.track_list.selectedIndexes():
            song = self.track_list.selectedIndexes()[0].data(Qt.ItemDataRole.UserRole)
            if song and song.get("album"):
                alb = song["album"]
                songs = self.db.get_songs_by_album(alb)
                self._open_album_editor(alb, song.get("artist", ""), songs)

    def _open_playlist_editor(self, playlist_id: int):
        pl = self.db.get_playlist_by_id(playlist_id)
        if not pl:
            return
        dlg = EditDetailsDialog("playlist", self.db, {
            "playlist_id": pl["id"],
            "name": pl["name"],
            "description": pl.get("description", ""),
            "cover_path": pl.get("cover_path", ""),
        }, accent_color=self._accent_color, parent=self)
        dlg.saved.connect(self._on_edit_details_saved)
        dlg.exec()

    def _open_album_editor(self, album_name: str, artist_name: str, songs: list):
        first_cover = next((s.get("cover_path") for s in songs if s.get("cover_path")), None)
        dlg = EditDetailsDialog("album", self.db, {
            "album_name": album_name,
            "artist_name": artist_name,
            "cover_path": first_cover,
            "songs": songs,
        }, accent_color=self._accent_color, parent=self)
        dlg.saved.connect(self._on_edit_details_saved)
        dlg.exec()

    def _on_edit_details_saved(self, data: dict):
        from i18n import t
        if data.get("mode") == "playlist":
            ok = self.db.update_playlist_details(
                data["playlist_id"], data["name"], data["description"], data.get("cover_path")
            )
            if not ok:
                self.toast.show_message(t("playlist_name_exists", "Bu adda bir çalma listesi zaten var."))
                return
            self._refresh_playlists()
            if self._current_nav == "playlist" and self._current_playlist_id == data["playlist_id"]:
                self._show_page("playlist")
            self.toast.show_message(
                t("playlist_updated", "Çalma listesi güncellendi"),
                duration_ms=8000,
                action_text=t("undo", "Geri al"),
                action_callback=lambda d=data: self._undo_playlist_edit(d),
            )
            return

        # Albüm kayıt akışı
        from PySide6.QtCore import QThreadPool, QUrl
        new_album = data["album_name"]
        album_artist = data["album_artist"]
        year = data["year"]
        genre = data["genre"]
        cover_path = data.get("cover_path")
        cover_removed = bool(data.get("cover_removed"))
        apply_all = bool(data.get("apply_all_tracks", True))
        write_files = bool(data.get("write_files", True))
        tracks = data.get("tracks", [])

        self.db.set_album_notes(
            new_album, data.get("notes", ""),
            data.get("disc_count", 0), data.get("track_count", 0), album_artist
        )

        tasks = []
        for tr in tracks:
            eff_album = new_album if apply_all else tr["old_album"]
            eff_artist = tr["artist"] or (album_artist if apply_all else tr["old_artist"])
            eff_year = year if apply_all else tr["old_year"]
            eff_genre = genre if apply_all else tr["old_genre"]
            self.db.update_song_full_metadata(
                tr["id"], tr["title"], eff_artist, eff_album,
                eff_year, eff_genre, cover_path,
                tr["track_number"], tr["disc_number"],
                clear_cover=cover_removed
            )
            tasks.append({
                **tr,
                "artist": eff_artist,
                "album": eff_album,
            })

        cover_bytes = None
        if not cover_removed and cover_path and Path(cover_path).exists():
            try:
                cover_bytes = Path(cover_path).read_bytes()
            except Exception:
                cover_bytes = None

        # Çalan dosya kilitliyse geçici bırak
        curr_song = self.player.get_current_song()
        resume_info = None
        if write_files and curr_song and any(t_item["id"] == curr_song.get("id") for t_item in tasks):
            resume_info = {
                "song_id": curr_song["id"],
                "pos_ms": self.player.get_position(),
                "was_playing": self.player.is_playing(),
            }
            try:
                self.player.media_player.setSource(QUrl())
            except Exception:
                pass

        self.toast.show_message(t("saving_progress", f"Etiketler kaydediliyor (0/{len(tasks)})…", done=0, total=len(tasks)), duration_ms=4000)

        signals = AlbumSaveSignals(self)
        signals.finished.connect(
            lambda res, d=data, ri=resume_info, sig=signals: self._on_album_save_finished(d, res, ri)
        )
        worker = AlbumSaveWorker(
            tasks=tasks,
            write_files=write_files,
            cover_bytes=cover_bytes,
            clear_cover=cover_removed,
            album_artist=album_artist,
            year=year,
            genre=genre,
            total_tracks=data.get("track_count", 0),
            total_discs=data.get("disc_count", 0),
            signals=signals,
        )
        QThreadPool.globalInstance().start(worker)

    def _on_album_save_finished(self, data: dict, res: dict, resume_info: Optional[dict]):
        from i18n import t
        clear_wall_cover_cache()

        if resume_info:
            try:
                self.player.play_song_by_id(resume_info["song_id"])
                if resume_info["pos_ms"] > 0:
                    self.player.seek(resume_info["pos_ms"])
                if not resume_info["was_playing"]:
                    self.player.media_player.pause()
            except Exception:
                pass

        self._refresh_all_views_after_album_edit(data["album_name"])

        failed = res.get("failed_files") or []
        missing = res.get("missing_files") or []
        msg = t("album_updated", "Albüm güncellendi")
        if failed:
            msg += " · " + t("files_failed_summary", f"{len(failed)} dosya yazılamadı", count=len(failed))
        if missing:
            msg += " · " + t("missing_files_summary", f"{len(missing)} dosya diskte bulunamadı", count=len(missing))

        undo_payload = {**data, "undo_files": res.get("undo_files") or []}
        self.toast.show_message(
            msg,
            duration_ms=8000,
            action_text=t("undo", "Geri al"),
            action_callback=lambda u=undo_payload: self._undo_album_edit(u),
        )

    def _refresh_all_views_after_album_edit(self, album_name: str):
        self.refresh_library()
        songs = self.db.get_songs_by_album(album_name)
        if hasattr(self, "detail_view") and self.pages_stack.currentIndex() == 4:
            self.detail_view.load_details("album", album_name, songs)
        if self._current_nav in ("albums", "artists"):
            saved_mode = self.db.get_setting(f"view_mode_{self._current_nav}", "list")
            kind = "artist" if self._current_nav == "artists" else "album"
            self._populate_grid_view(kind, use_cover_wall=(saved_mode == "grid"))
        curr = self.player.get_current_song()
        if curr:
            fresh = self.db.get_song_by_id(curr["id"])
            if fresh:
                self.bottom_player.update_track_info(fresh)
                self.now_playing_sheet.update_track(fresh, self.player.is_playing())
                self.floating_island.update_track(fresh, self.player.is_playing())
                self.mini_player.update_track(fresh, self.player.is_playing())
                if hasattr(self, "windows_media"):
                    self.windows_media.update_metadata(fresh)

    def _undo_playlist_edit(self, data: dict):
        self.db.update_playlist_details(
            data["playlist_id"],
            data["old_name"],
            data.get("old_description", ""),
            data.get("old_cover_path") or "",
        )
        self._refresh_playlists()
        if self._current_nav == "playlist" and self._current_playlist_id == data["playlist_id"]:
            self._show_page("playlist")
        self.toast.show_message("Değişiklikler geri alındı.")

    def _undo_album_edit(self, data: dict):
        from tagger import write_full_metadata_to_file
        self.db.set_album_notes(
            data["old_album"], data.get("old_notes", ""),
            data.get("old_disc_count", 0), data.get("old_track_count", 0),
            data.get("old_album_artist", ""),
        )
        for uf in data.get("undo_files") or []:
            self.db.update_song_full_metadata(
                uf["song_id"], uf["old_title"], uf["old_artist"], uf["old_album"],
                uf["old_year"], uf["old_genre"], uf["old_cover_path"],
                uf["old_track_number"], uf["old_disc_number"],
                clear_cover=(uf["old_cover_path"] is None),
            )
            if data.get("write_files") and uf.get("file_path"):
                write_full_metadata_to_file(
                    uf["file_path"], uf["old_title"], uf["old_artist"], uf["old_album"],
                    year=uf["old_year"], genre=uf["old_genre"],
                    track_number=uf["old_track_number"], disc_number=uf["old_disc_number"],
                    cover_data=uf.get("old_cover_bytes"),
                    clear_cover=(uf.get("old_cover_bytes") is None),
                )
        clear_wall_cover_cache()
        self._refresh_all_views_after_album_edit(data["old_album"])
        self.toast.show_message("Albüm değişiklikleri geri alındı.")

    def _on_album_edited(self, old_name: str, new_name: str):
        clear_wall_cover_cache()
        self.refresh_library()
        self.toast.show_message(f"'{new_name}' albümü güncellendi.")
        songs = self.db.get_songs_by_album(new_name)
        if hasattr(self, "detail_view") and self.pages_stack.currentIndex() == 4:
            self.detail_view.load_details("album", new_name, songs)
        if self._current_nav in ("albums", "artists"):
            saved_mode = self.db.get_setting(f"view_mode_{self._current_nav}", "list")
            kind = "artist" if self._current_nav == "artists" else "album"
            self._populate_grid_view(kind, use_cover_wall=(saved_mode == "grid"))

    def _show_song_context_menu(self, song: dict, global_pos: QPoint):
        """Albüm veya Sanatçı detay sayfasından gelen sağ tık menüsü."""
        menu = QMenu(self)
        menu.setObjectName("contextMenu")

        act_play = menu.addAction("Şimdi Çal")
        act_queue = menu.addAction("Sıradaki Olarak Ekle")
        act_queue_end = menu.addAction("Kuyruğun Sonuna Ekle")
        menu.addSeparator()

        fav_str = "Favorilerden Çıkar" if song.get("favorite") else "Favorilere Ekle"
        act_fav = menu.addAction(fav_str)
        act_add_pl = menu.addAction("Çalma Listesine Ekle…")
        act_move_album = menu.addAction("Başka Albüme Aktar…")
        act_remove_from_album = None
        if getattr(self.detail_view, "_item_type", "") == "album":
            act_remove_from_album = menu.addAction("Bu Albümden Çıkar")
        act_edit = menu.addAction("Bilgileri Düzenle (Etiket/Kapak)…")
        act_share = menu.addAction("Müzik Paylaşım Kartı Oluştur…")
        act_show_folder = menu.addAction("Dosyayı Klasörde Göster")
        menu.addSeparator()
        act_delete = menu.addAction("Kitaplıktan Sil…")

        action = menu.exec(global_pos)
        if action == act_play:
            self.player.play_song_by_id(song["id"])
        elif action == act_queue:
            self.player.add_to_queue(song, play_next=True)
            self.toast.show_message("Sıradaki olarak eklendi.")
        elif action == act_queue_end:
            self.player.add_to_queue(song, play_next=False)
            self.toast.show_message("Kuyruğun sonuna eklendi.")
        elif action == act_fav:
            self.db.toggle_favorite(song["id"])
            self.refresh_library()
        elif action == act_add_pl:
            dlg = AddToPlaylistDialog(self.db, song["id"], self)
            dlg.exec()
            self._refresh_playlists()
        elif action == act_move_album:
            dlg = MoveToAlbumDialog(song, self.db, self)
            dlg.moved.connect(self._on_song_moved_album)
            dlg.exec()
        elif act_remove_from_album is not None and action == act_remove_from_album:
            self.db.update_song_metadata(
                song["id"],
                song.get("title", ""),
                song.get("artist", ""),
                "",
                song.get("cover_path")
            )
            fp = song.get("file_path", "")
            if fp and Path(fp).exists():
                from tagger import write_metadata_to_file
                write_metadata_to_file(fp, song.get("title", ""), song.get("artist", ""), "")
            curr_album = getattr(self.detail_view, "_name", "")
            songs = self.db.get_songs_by_album(curr_album)
            self.detail_view.load_details("album", curr_album, songs)
            self.refresh_library()
            self.toast.show_message(f"'{song.get('title')}' albümden çıkarıldı.")
        elif action == act_edit:
            dlg = TagEditorDialog(song, self.db.covers_dir, self)
            dlg.tags_updated.connect(self._on_tags_updated)
            dlg.exec()
        elif action == act_share:
            self._open_share_card_dialog(song)
        elif action == act_show_folder:
            p = song.get("file_path", "")
            if p and os.path.exists(p):
                import subprocess
                subprocess.Popen(f'explorer /select,"{os.path.normpath(p)}"')
        elif action == act_delete:
            self._delete_songs_prompt([song["id"]])

    # -------------------------------------------------------------
    # Şarkı & Klasör Ekleme
    # -------------------------------------------------------------
    def action_add_files(self):
        filters = "Ses Dosyaları (*.mp3 *.m4a *.flac *.wav *.ogg *.opus *.aac);;Tüm Dosyalar (*.*)"
        files, _ = QFileDialog.getOpenFileNames(self, "Şarkı Ekle", str(Path.home()), filters)
        if files:
            self._import_files(files)

    def action_add_folder(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Müzik Klasörü Ekle", str(Path.home()))
        if dir_path:
            collected = []
            for root, _, files in os.walk(dir_path):
                for f in files:
                    full_p = os.path.join(root, f)
                    if is_supported_file(full_p):
                        collected.append(full_p)
            if collected:
                self._import_files(collected)

    # -------------------------------------------------------------
    # 0 ms Renk Önyükleme, HiDPI Ekran Profili, Ana Sayfa Düzenleyici, Çoklu Seçim & A-Z Atlama
    # -------------------------------------------------------------
    def _apply_accent_immediate(self, c: QColor):
        self._accent_color = c
        self.sidebar.set_accent_color(c.name())
        self.track_delegate.set_accent_color(c)
        if hasattr(self.track_list, "set_accent_color"):
            self.track_list.set_accent_color(c)
        if hasattr(self, "az_scroller"):
            self.az_scroller.set_accent_color(c)
        if hasattr(self, "_refresh_filter_chip_styles"):
            self._refresh_filter_chip_styles()
        self.bottom_player.set_accent_color(c)
        self.now_playing_sheet.set_accent_color(c)
        self.lyrics_panel.set_accent_color(c)
        self.home_view.set_accent_color(c)
        self.mini_player.set_accent_color(c)
        self.queue_panel.set_accent_color(c.name())
        self.song_cover_wall.set_accent_color(c)
        self.entity_cover_wall.set_accent_color(c)
        self.detail_view.set_accent_color(c)

    def _detect_display_profile(self) -> str:
        from PySide6.QtGui import QGuiApplication
        scr = QGuiApplication.primaryScreen()
        if not scr:
            return "1080p · 60 Hz · 512px"
        geo = scr.size()
        dpr = scr.devicePixelRatio()
        phys_w = int(geo.width() * dpr)
        phys_h = int(geo.height() * dpr)
        hz = int(round(scr.refreshRate() or 60.0))
        if phys_w >= 3600 or phys_h >= 2000:
            tier, cov_px = "4K+", 1440
        elif phys_w >= 2400 or phys_h >= 1350:
            tier, cov_px = "2K QHD", 1080
        elif dpr >= 1.25:
            tier, cov_px = "HiDPI 1080p", 720
        else:
            tier, cov_px = "1080p", 512
        profile_str = f"{tier} ({phys_w}×{phys_h}) · {hz} Hz · {cov_px}px"
        self.db.set_setting("display_profile", profile_str)
        self.db.set_setting("optimal_cover_px", str(cov_px))
        if hasattr(self, "bg_widget") and hz >= 100:
            self.bg_widget.set_fps(min(60, int(self.db.get_setting("bg_fps", "30") or 30)))
        return profile_str

    def _open_home_layout_editor(self):
        from ui.home_view import HomeLayoutDialog
        from i18n import get_language
        is_en = (get_language() == "en")
        cfg = self.db.get_home_layout_config()
        dlg = HomeLayoutDialog(cfg, is_en=is_en, parent=self)
        dlg.layout_saved.connect(lambda new_cfg: (
            self.db.save_home_layout_config(new_cfg),
            self._show_page("home") if self._current_nav == "home" else None,
            self.toast.show_message("Ana sayfa düzeni kaydedildi.")
        ))
        dlg.exec()

    def _on_playlist_pin_toggled(self, pl_id: int):
        ok = self.db.toggle_playlist_pinned(pl_id)
        self._refresh_playlists()
        if self._current_nav == "home":
            self._show_page("home")
        if ok:
            self.toast.show_message("Çalma listesi başa & Ana Sayfaya sabitlendi.")
        else:
            self.toast.show_message("Sabitleme güncellendi (en fazla 4 liste sabitlenebilir).")

    def _on_track_selection_changed(self, *_):
        if not hasattr(self, "multi_action_bar"):
            return
        sel = self.track_list.selectedIndexes()
        cnt = len(sel)
        if cnt > 1:
            from i18n import get_language
            is_en = (get_language() == "en")
            self.lbl_multi_count.setText(f"{cnt} tracks selected" if is_en else f"{cnt} şarkı seçildi")
            self.multi_action_bar.show()
        else:
            self.multi_action_bar.hide()

    def _selected_songs_from_list(self) -> List[dict]:
        out = []
        seen = set()
        for idx in self.track_list.selectedIndexes():
            s = idx.data(Qt.ItemDataRole.UserRole)
            if s and s.get("id") not in seen:
                seen.add(s["id"])
                out.append(s)
        return out

    def _multi_add_to_queue(self):
        songs = self._selected_songs_from_list()
        for s in songs:
            self.player.add_to_queue(s, play_next=False)
        if songs:
            self.toast.show_message(f"{len(songs)} şarkı sıraya eklendi.")

    def _multi_add_favorites(self):
        songs = self._selected_songs_from_list()
        cnt = 0
        for s in songs:
            if not s.get("favorite"):
                self.db.toggle_favorite(s["id"])
                cnt += 1
        if cnt > 0:
            self.refresh_library()
            self._show_page(self._current_nav)
            self.toast.show_message(f"{cnt} şarkı favorilere eklendi.")

    def _multi_add_to_playlist(self):
        songs = self._selected_songs_from_list()
        if not songs:
            return
        pls = self.db.get_playlists()
        if not pls:
            self.toast.show_message("Önce bir çalma listesi oluşturun.")
            return
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        actions = {menu.addAction(p["name"]): p["id"] for p in pls}
        act = menu.exec(QCursor.pos())
        if act in actions:
            pid = actions[act]
            self._on_songs_dropped_to_playlist(pid, [s["id"] for s in songs])

    def _multi_delete_selected(self):
        songs = self._selected_songs_from_list()
        if songs:
            self._delete_songs_prompt([s["id"] for s in songs])

    def _jump_to_az_letter(self, letter: str):
        from db import tr_lower
        target = tr_lower(letter)
        for row in range(self.track_model.rowCount()):
            idx = self.track_model.index(row, 0)
            s = idx.data(Qt.ItemDataRole.UserRole)
            if not s:
                continue
            t = tr_lower((s.get("title") or "").strip())
            if not t:
                continue
            first = t[0]
            if (letter == "#" and not first.isalpha()) or first == target:
                self.track_list.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtTop)
                return

    # -------------------------------------------------------------
    # Hızlı Filtre Hapları, Şarkı Radyosu, Sürükle-Bırak Çalma Listesi & Arka Plan İçe Aktarma
    # -------------------------------------------------------------
    def _refresh_filter_chip_styles(self):
        if not hasattr(self, "_chip_buttons"):
            return
        from ui.theme import is_light_mode, colors as theme_colors
        tc = theme_colors()
        is_l = is_light_mode()
        acc = self._accent_color.name()
        for cid, btn in self._chip_buttons.items():
            if cid == self._active_library_chip:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {acc}; color: {'#FFFFFF' if is_l else '#0E0E10'}; border: none; "
                    f"border-radius: 14px; font-size: 12px; font-weight: 700; padding: 0 14px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {tc['bg_pill']}; color: {tc['text_secondary']}; "
                    f"border: 1px solid {tc['border']}; border-radius: 14px; "
                    f"font-size: 12px; font-weight: 600; padding: 0 13px; }}"
                    f"QPushButton:hover {{ background-color: {tc['bg_pill_hover']}; color: {tc['text']}; }}"
                )
        if hasattr(self, "btn_song_radio"):
            self.btn_song_radio.setStyleSheet(
                f"QPushButton {{ background-color: rgba({self._accent_color.red()}, {self._accent_color.green()}, {self._accent_color.blue()}, 0.16); "
                f"color: {tc['text']}; border: 1px solid {acc}; border-radius: 14px; "
                f"font-size: 12px; font-weight: 700; padding: 0 14px; }}"
                f"QPushButton:hover {{ background-color: {acc}; color: {'#FFFFFF' if is_l else '#0E0E10'}; }}"
            )

    def _on_library_chip_clicked(self, chip_id: str):
        self._active_library_chip = chip_id
        self._refresh_filter_chip_styles()
        if self._current_nav == "library":
            from i18n import get_language
            is_en = (get_language() == "en")
            self._load_track_table_view("Songs" if is_en else "Kitaplık", favorites_only=False)

    def _start_song_radio(self, seed_song: Optional[dict] = None):
        from i18n import get_language
        is_en = (get_language() == "en")
        all_songs = self.db.get_songs()
        if not all_songs:
            return

        seed = seed_song
        if not seed and hasattr(self, "track_list") and self.track_list.selectedIndexes():
            seed = self.track_list.selectedIndexes()[0].data(Qt.ItemDataRole.UserRole)
        if not seed:
            seed = self.player.get_current_song()
        if not seed or seed.get("id") is None:
            top = self.db.get_top_played_songs(5)
            seed = top[0] if top else all_songs[0]

        scored = [
            (s, self.player.score_song_similarity(s, seed))
            for s in all_songs
            if s.get("id") != seed.get("id")
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        radio_tracks = [seed] + [pair[0] for pair in scored[:29]]

        self.player.set_playlist(radio_tracks, start_song_id=seed["id"])
        self.player.play_song_by_id(seed["id"])
        title = seed.get("title") or "Pikap"
        msg = (
            f"◉ '{title}' Radio started ({len(radio_tracks)} tracks)"
            if is_en else
            f"◉ '{title}' Radyosu başlatıldı ({len(radio_tracks)} parça)"
        )
        self.toast.show_message(msg)

    def _on_songs_dropped_to_playlist(self, playlist_id: int, song_ids: List[int]):
        from i18n import get_language
        is_en = (get_language() == "en")
        added = self.db.add_songs_to_playlist_bulk(playlist_id, song_ids)
        self._refresh_playlists()
        if self._current_nav == "playlist" and self._current_playlist_id == playlist_id:
            self._show_page("playlist")
        pl = self.db.get_playlist_by_id(playlist_id)
        pl_name = pl["name"] if pl else ("Playlist" if is_en else "Çalma Listesi")
        if added > 0:
            self.toast.show_message(
                f"{added} songs added to '{pl_name}'" if is_en else f"{added} şarkı '{pl_name}' listesine eklendi."
            )
        else:
            self.toast.show_message(
                f"Already in '{pl_name}'" if is_en else f"Şarkılar zaten '{pl_name}' listesinde mevcut."
            )

    def _on_entity_dropped_to_playlist(self, playlist_id: int, kind: str, name: str):
        songs = self.db.get_songs_by_artist(name) if kind == "artist" else self.db.get_songs_by_album(name)
        ids = [int(s["id"]) for s in songs if s.get("id") is not None]
        if ids:
            self._on_songs_dropped_to_playlist(playlist_id, ids)

    def _on_files_dropped_to_playlist(self, playlist_id: int, paths: List[str]):
        collected: List[str] = []
        for p in paths:
            if os.path.isfile(p) and is_supported_file(p):
                collected.append(p)
            elif os.path.isdir(p):
                for r, _, files in os.walk(p):
                    for f in files:
                        fp = os.path.join(r, f)
                        if is_supported_file(fp):
                            collected.append(fp)
        if not collected:
            return
        self._import_files(collected, silent=True)
        names = {Path(cp).name for cp in collected}
        matched_ids = [int(s["id"]) for s in self.db.get_songs() if s.get("original_name") in names]
        if matched_ids:
            self._on_songs_dropped_to_playlist(playlist_id, matched_ids)

    def _on_songs_dropped_to_favorites(self, song_ids: List[int]):
        from i18n import get_language
        is_en = (get_language() == "en")
        added = 0
        for sid in song_ids:
            s = self.db.get_song_by_id(int(sid))
            if s and not s.get("favorite"):
                self.db.toggle_favorite(int(sid))
                added += 1
        self.refresh_library()
        if self._current_nav in ("favorites", "library"):
            self._show_page(self._current_nav)
        if added > 0:
            self.toast.show_message(
                f"{added} songs added to Favorites" if is_en else f"{added} şarkı Favorilere eklendi."
            )

    def _on_playlist_tracks_reordered(self, ordered_song_ids: List[int]):
        if self._current_nav != "playlist" or not self._current_playlist_id:
            return
        self.db.reorder_playlist_songs(self._current_playlist_id, ordered_song_ids)
        songs = self.db.get_playlist_songs(self._current_playlist_id)
        self._songs_cache = songs
        self.track_model.clear()
        for s in songs:
            it = QStandardItem()
            it.setData(s, Qt.ItemDataRole.UserRole)
            self.track_model.appendRow(it)
        curr = self.player.get_current_song()
        self.player.set_playlist(songs, start_song_id=curr.get("id") if curr else None)

    def _import_files_chunked(self, file_paths: List[str]):
        """İzlenen klasörlerden gelen çok sayıda dosyayı arayüzü dondurmadan 8'erli dilimler halinde ekler."""
        queue = [fp for fp in file_paths if fp]
        if not queue:
            return
        state = {"added": 0}

        def _step():
            batch = queue[:8]
            del queue[:8]
            before = len(self.db.get_songs())
            self._import_files(batch, silent=True)
            after = len(self.db.get_songs())
            state["added"] += max(0, after - before)
            if queue:
                QTimer.singleShot(35, _step)
            elif state["added"] > 0:
                self.refresh_library()
                if self._current_nav == "library":
                    self._show_page("library")

        QTimer.singleShot(20, _step)

    def _import_files(self, file_paths: List[str], silent: bool = False):
        added = 0
        skipped = 0
        library_dir = self.db.library_dir
        covers_dir = self.db.covers_dir

        for src in file_paths:
            p = Path(src)
            if not p.is_file() or not is_supported_file(str(p)):
                continue

            orig_name = p.name
            size = p.stat().st_size

            if self.db.is_duplicate(orig_name, size):
                skipped += 1
                continue

            dest = library_dir / orig_name
            counter = 1
            while dest.exists() and dest.stat().st_size != size:
                dest = library_dir / f"{p.stem}_{counter}{p.suffix}"
                counter += 1

            if not dest.exists():
                try:
                    shutil.copy2(src, dest)
                except Exception:
                    continue

            meta = read_track_metadata(str(dest), covers_dir)
            row_id = self.db.add_song(
                title=meta["title"],
                artist=meta["artist"],
                album=meta["album"],
                duration=meta["duration"],
                file_path=str(dest),
                original_name=orig_name,
                file_size=size,
                cover_path=meta["cover_path"],
                year=meta.get("year", ""),
                genre=meta.get("genre", ""),
                bitrate=meta.get("bitrate", 0)
            )
            if row_id:
                added += 1
            else:
                skipped += 1

        if added > 0:
            self.refresh_library()
            if not silent:
                self._show_page("library")

        if not silent:
            if added > 0:
                self.toast.show_message(f"{added} şarkı kitaplığa eklendi.")
            elif skipped > 0:
                self.toast.show_message(f"{skipped} kopya şarkı atlandı.")
        elif added > 0:
            self.toast.show_message(f"İzlenen klasörden {added} yeni şarkı otomatik eklendi.")

    # Sürükle - Bırak Desteği
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        target_files = []
        for u in urls:
            lp = u.toLocalFile()
            if os.path.isfile(lp) and is_supported_file(lp):
                target_files.append(lp)
            elif os.path.isdir(lp):
                for root, _, files in os.walk(lp):
                    for f in files:
                        p = os.path.join(root, f)
                        if is_supported_file(p):
                            target_files.append(p)
        if target_files:
            self._import_files(target_files)

    # -------------------------------------------------------------
    # Çalma Listesi Olayları
    # -------------------------------------------------------------
    def _on_playlist_created(self, name: str):
        new_id = self.db.create_playlist(name)
        if new_id:
            self._refresh_playlists()
            self._on_sidebar_nav("playlist", new_id)
            self.toast.show_message(f"'{name}' listesi oluşturuldu.")

    def _on_playlist_renamed(self, pl_id: int, new_name: str):
        if self.db.rename_playlist(pl_id, new_name):
            self._refresh_playlists()
            self._show_page("playlist")

    def _on_playlist_deleted(self, pl_id: int):
        self.db.delete_playlist(pl_id)
        self._refresh_playlists()
        self._on_sidebar_nav("library", None)
        self.toast.show_message("Çalma listesi silindi.")

    def _refresh_playlists(self):
        self.sidebar.set_playlists(self.db.get_playlists())

    def refresh_library(self):
        self._refresh_playlists()
        self._refresh_mood_counts()
        if hasattr(self, "remote"):
            self.remote.update_library_cache(self.db.get_songs())
        if hasattr(self, "analysis_manager"):
            self.analysis_manager.start_pending_library_analysis()

    def _refresh_mood_counts(self):
        try:
            from i18n import get_language
            counts = get_all_mood_counts(self.db)
            self.sidebar.update_mood_counts(counts, is_en=(get_language() == "en"))
        except Exception:
            pass

    def _on_waveform_ready(self, song_id: int, blob: bytes):
        curr = self.player.get_current_song()
        if curr and curr.get("id") == song_id:
            self.bottom_player.set_waveform_data(blob)
            self.now_playing_sheet.set_waveform_data(blob)

    def _on_analysis_progress(self, analyzed: int, total: int):
        if hasattr(self, "settings_overlay"):
            self.settings_overlay.update_analysis_progress(analyzed, total)
        self._refresh_mood_counts()
        self.player._analyses_cache.clear()

    def _on_analysis_finished(self, analyzed: int):
        _, total = self.db.get_analysis_counts()
        if hasattr(self, "settings_overlay"):
            self.settings_overlay.update_analysis_progress(analyzed, total)
        self._refresh_mood_counts()
        upscaled = self.db.get_upscaled_song_ids()
        self.track_delegate.set_upscaled_ids(upscaled)
        self.song_cover_wall.set_upscaled_ids(upscaled)

    def _on_analysis_pause_toggled(self, paused: bool):
        if paused:
            self.analysis_manager.pause()
        else:
            self.analysis_manager.resume()

    def _play_mood_playlist(self, mood_id: str):
        songs = get_mood_songs(self.db, mood_id)
        if songs:
            self.player.set_playlist(songs, start_song_id=songs[0]["id"])
            self.player.play_song_by_id(songs[0]["id"])
        else:
            self.toast.show_message("Bu ruh hali için henüz analiz edilmiş şarkı yok.")

    def _play_similar_to(self, song: dict):
        sim = find_similar_songs(self.db, song["id"], limit=20)
        if sim:
            queue_list = [song] + sim
            self.player.set_playlist(queue_list, start_song_id=song["id"])
            self.player.play_song_by_id(song["id"])
            self.toast.show_message(f"'{song.get('title', '')}' için {len(sim)} benzer şarkı sıraya alındı.")
        else:
            self.toast.show_message("Benzer şarkı bulunamadı.")

    def _play_single_song_with_library(self, song: dict):
        if not song:
            return
        all_songs = self.db.get_songs()
        self.player.set_playlist(all_songs, start_song_id=song["id"])
        self.player.play_song_by_id(song["id"])

    def _open_filtered_songs_review(self, title: str, songs: list):
        self._load_track_table_view(title, custom_songs=songs)

    def _enqueue_health_analysis(self, songs: list):
        self.analysis_manager.enqueue_songs(songs)
        self.toast.show_message(f"{len(songs)} şarkı arka plan analiz kuyruğuna eklendi.")

    def _on_search_changed(self, text: str):
        self._search_text = text
        self._show_page(self._current_nav)

    def _on_sort_changed(self, sort_by: str):
        self._current_sort = sort_by
        self._show_page(self._current_nav)

    # -------------------------------------------------------------
    # Sistem Tepsisi ve Durum Hatırlama
    # -------------------------------------------------------------
    def _setup_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        base_dir = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parent.parent
        ico_path = base_dir / "pikap.ico"
        if ico_path.exists():
            self.tray_icon.setIcon(QIcon(str(ico_path)))
        else:
            self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))

        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        menu.setStyleSheet("""
            QMenu#contextMenu {
                background-color: #18181C;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 8px;
                padding: 4px;
            }
            QMenu#contextMenu::item {
                color: #FFFFFF;
                padding: 6px 20px 6px 12px;
                border-radius: 4px;
            }
            QMenu#contextMenu::item:disabled {
                color: #8E8E93;
                font-weight: 700;
            }
            QMenu#contextMenu::item:selected {
                background-color: rgba(255, 255, 255, 0.08);
            }
            QMenu#contextMenu::separator {
                height: 1px;
                background: rgba(255, 255, 255, 0.08);
                margin: 4px 6px;
            }
        """)

        # 1. Şarkı adı (devre dışı satır)
        self.act_tray_track = menu.addAction("Pikap")
        self.act_tray_track.setEnabled(False)
        menu.addSeparator()

        act_play = menu.addAction("Oynat / Duraklat")
        act_play.triggered.connect(self.player.toggle_play_pause)
        act_prev = menu.addAction("Önceki")
        act_prev.triggered.connect(self.player.previous_track)
        act_next = menu.addAction("Sonraki")
        act_next.triggered.connect(self.player.next_track)
        menu.addSeparator()

        act_fi = menu.addAction("Mini Oynatıcıyı Göster/Gizle")
        act_fi.triggered.connect(self._toggle_floating_island)
        act_show = menu.addAction("Pencereyi Göster")
        act_show.triggered.connect(self._show_window)
        act_quit = menu.addAction("Çıkış")
        act_quit.triggered.connect(self._do_quit)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _update_tray_track_label(self, song: dict):
        if hasattr(self, "act_tray_track"):
            title = song.get("title", "")
            artist = song.get("artist", "")
            txt = f"{title} - {artist}" if artist else title
            self.act_tray_track.setText(txt[:35] + ("…" if len(txt) > 35 else "") or "Pikap")

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_window_visibility()

    def _show_window(self):
        self.showNormal()
        self.activateWindow()
        if hasattr(self, "bg_widget"):
            self.bg_widget.resume_animation()

    def _toggle_window_visibility(self):
        if self.isVisible():
            self.hide()
            if hasattr(self, "bg_widget"):
                self.bg_widget.pause_animation()
        else:
            self._show_window()

    def setWindowTitle(self, title: str):
        super().setWindowTitle(title)
        if hasattr(self, "title_bar"):
            self.title_bar.set_title(title)

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, "win_taskbar"):
            try:
                self.win_taskbar.attach_window(int(self.winId()))
            except Exception:
                pass
        if not self._dwm_applied and sys.platform == "win32":
            self._dwm_applied = True
            try:
                import ctypes
                hwnd = int(self.winId())
                # DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2
                pref = ctypes.c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref)
                )
            except Exception:
                pass

    def _edge_at(self, global_pos: QPoint):
        if self.isMaximized() or self.isFullScreen():
            return Qt.Edge(0)
        pos = self.mapFromGlobal(global_pos)
        m = 6
        w, h = self.width(), self.height()
        edges = Qt.Edge(0)
        if pos.x() <= m:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= w - m:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= m:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= h - m:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _pulse_scrollbar(self, sb):
        if sb is None or sb.maximum() <= 0:
            return
        if not bool(sb.property("activeScroll")):
            sb.setProperty("activeScroll", True)
            sb.style().unpolish(sb)
            sb.style().polish(sb)
            sb.update()

        tm = self._sb_hide_timers.get(sb)
        if tm is None:
            tm = QTimer(self)
            tm.setSingleShot(True)

            def _hide_sb(bar=sb):
                try:
                    if bar and not bar.underMouse():
                        bar.setProperty("activeScroll", False)
                        bar.style().unpolish(bar)
                        bar.style().polish(bar)
                        bar.update()
                except RuntimeError:
                    pass
                self._sb_hide_timers.pop(bar, None)

            tm.timeout.connect(_hide_sb)
            self._sb_hide_timers[sb] = tm
        tm.start(950)

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QEvent.Type.Wheel and isinstance(obj, QWidget):
            p = obj
            while isinstance(p, QWidget):
                if isinstance(p, QAbstractScrollArea):
                    self._pulse_scrollbar(p.verticalScrollBar())
                    self._pulse_scrollbar(p.horizontalScrollBar())
                    break
                p = p.parentWidget()
        if hasattr(self, "track_list") and obj is self.track_list.viewport():
            if etype == QEvent.Type.Leave:
                self.track_delegate.set_hovered_row(-1)
        elif isinstance(obj, QWidget) and obj.window() is self:
            if etype == QEvent.Type.MouseMove and not event.buttons():
                edges = self._edge_at(event.globalPosition().toPoint())
                if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeBDiagCursor)
                elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
                    self.setCursor(Qt.CursorShape.SizeVerCursor)
                elif self.cursor().shape() != Qt.CursorShape.ArrowCursor:
                    self.unsetCursor()
            elif etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                edges = self._edge_at(event.globalPosition().toPoint())
                if edges and self.windowHandle():
                    self.windowHandle().startSystemResize(edges)
                    return True
        return super().eventFilter(obj, event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            if hasattr(self, "title_bar"):
                self.title_bar.sync_maximized_state()
            if self.isMinimized():
                if hasattr(self, "bg_widget"):
                    self.bg_widget.pause_animation()
                # Sadece ayar açıksa otomatik göster
                fi_auto = (self.db.get_setting("fi_auto_show_on_minimize", "0") == "1")
                if fi_auto:
                    curr = self.player.get_current_song()
                    if curr and hasattr(self, "floating_island") and not self.mini_player.isVisible():
                        self.floating_island.update_track(curr, self.player.is_playing())
                        self.floating_island._dock_bottom_right(self)
                        self.floating_island.show()
            else:
                if hasattr(self, "bg_widget"):
                    self.bg_widget.resume_animation()
                # Otomatik açılmışsa geri kapat, elle açılmışsa dokunma
                fi_auto = (self.db.get_setting("fi_auto_show_on_minimize", "0") == "1")
                if fi_auto and hasattr(self, "floating_island") and self.floating_island.isVisible():
                    self.floating_island.hide()
        super().changeEvent(event)

    def _update_keep_awake(self, is_playing: bool):
        """Müzik çalarken bilgisayarı uyanık tut (Sleep Prevention)."""
        if sys.platform != "win32":
            return
        try:
            enabled = (self.db.get_setting("keep_awake_enabled", "0") == "1")
            if enabled and is_playing:
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
            else:
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        except Exception:
            pass

    def _do_quit(self):
        """Uygulamadan tam çıkış yapar (Tepsi menüsü veya Ctrl+Q ile)."""
        self._force_quit = True
        self._update_keep_awake(False)
        if hasattr(self, "remote"):
            self.remote.stop()
        self.close()

    def _toggle_floating_island(self):
        if self.floating_island.isVisible():
            self.floating_island.hide()
            self.db.set_setting("fi_visible", "0")
        else:
            curr = self.player.get_current_song()
            self.floating_island.update_track(curr, self.player.is_playing())
            self.floating_island.show()
            self.db.set_setting("fi_visible", "1")

    def _on_fi_hidden(self):
        self.db.set_setting("fi_visible", "0")

    def _on_fi_position_changed(self, x: int, y: int):
        self.db.set_setting("fi_pos_x", str(x))
        self.db.set_setting("fi_pos_y", str(y))

    def closeEvent(self, event):
        bg_playback = (self.db.get_setting("bg_playback_enabled", "1") == "1")
        if not self._force_quit and bg_playback:
            event.ignore()
            self.hide()
            if hasattr(self, "bg_widget"):
                self.bg_widget.pause_animation()
            if not self._bg_playback_notified:
                self._bg_playback_notified = True
                self.tray_icon.showMessage(
                    "Pikap",
                    "Pikap arka planda çalmaya devam ediyor.",
                    QSystemTrayIcon.MessageIcon.Information,
                    2500
                )
            return

        # Tam Çıkış İşlemleri
        try:
            if hasattr(self, "remote"):
                self.remote.stop()
        except Exception:
            pass

        try:
            if hasattr(self, "_media_keys"):
                self._media_keys.stop()
        except Exception:
            pass

        try:
            if hasattr(self, "floating_island"):
                self.db.set_setting("fi_visible", "1" if self.floating_island.isVisible() else "0")
                self.floating_island.close()
        except Exception:
            pass

        self._update_keep_awake(False)

        # Son çalma konumu ve kuyruğu kaydet (Cold-Start Resume, maks 200 parça)
        try:
            curr_pos = self.player.get_position()
            self.db.set_setting("last_position_ms", str(curr_pos))
            queue_ids = [s.get("id") for s in self.player.get_queue() if s.get("id")][:200]
            import json
            self.db.set_setting("last_queue_ids", json.dumps(queue_ids))
        except Exception:
            pass

        self.db.set_setting("volume", self.player.get_volume())
        self.db.set_setting("repeat_mode", self.player._repeat_mode.value)
        self.db.set_setting("shuffle_mode", "1" if self.player._shuffle_enabled else "0")
        if not self.isMaximized():
            self.db.set_setting("window_width", self.width())
            self.db.set_setting("window_height", self.height())
        event.accept()

    def _restore_app_state(self):
        vol = self.db.get_setting("volume")
        if vol:
            try:
                self.player.set_volume(int(vol))
            except ValueError:
                pass

        saved_repeat = self.db.get_setting("repeat_mode", "off")
        try:
            self.player.set_repeat_mode(RepeatMode(saved_repeat))
        except Exception:
            pass

        if self.db.get_setting("shuffle_mode", "0") == "1":
            self.player.toggle_shuffle()

        cf = self.db.get_setting("crossfade", "0")
        try:
            self.player.set_crossfade(int(cf))
        except ValueError:
            pass

        # Akıllı özellik ayarlarını uygula
        if hasattr(self.player, "set_normalize_enabled"):
            self.player.set_normalize_enabled(
                self.db.get_setting("normalize_enabled", "0") == "1"
            )
        if hasattr(self.player, "set_smart_autoplay"):
            self.player.set_smart_autoplay(
                self.db.get_setting("smart_autoplay", "1") == "1"
            )
        if hasattr(self.bottom_player, "visualizer"):
            self.bottom_player.visualizer.setVisible(
                self.db.get_setting("visualizer_enabled", "1") == "1"
            )

        # 10-Bant Gerçek DSP Ekolayzer + Stüdyo DSP + Ambiyans + Gizli Oturum ayarlarını geri yükle
        try:
            import json
            eq_on = (self.db.get_setting("eq_enabled", "0") == "1")
            eq_gains = json.loads(self.db.get_setting("eq_gains_json", "[0,0,0,0,0,0,0,0,0,0]"))
            if isinstance(eq_gains, list) and len(eq_gains) == 10:
                self.player.set_equalizer(eq_on, [int(x) for x in eq_gains])
            self.player.set_studio_dsp(
                punch_enabled=(self.db.get_setting("dsp_punch_enabled", "0") == "1"),
                karaoke_enabled=(self.db.get_setting("dsp_karaoke_enabled", "0") == "1"),
                spatial_enabled=(self.db.get_setting("dsp_spatial_enabled", "0") == "1"),
                skip_silence_enabled=(self.db.get_setting("dsp_skip_silence_enabled", "0") == "1"),
                bpm_automix=(self.db.get_setting("dsp_bpm_automix", "0") == "1"),
                bass_db=float(self.db.get_setting("dsp_bass_db", "0.0") or 0.0),
                vocal_db=float(self.db.get_setting("dsp_vocal_db", "0.0") or 0.0),
                treble_db=float(self.db.get_setting("dsp_treble_db", "0.0") or 0.0),
            )
            self.player.set_infinite_online_radio(self.db.get_setting("infinite_online_radio", "0") == "1")
            self.bottom_player.set_eq_active(self.player.is_eq_active())

            if self.player.ambience is not None:
                self.player.ambience.set_volume(int(self.db.get_setting("ambience_vol", "35") or 35))
                self.player.ambience.set_mode(self.db.get_setting("ambience_mode", "off") or "off")

            self._private_session = (self.db.get_setting("private_session", "0") == "1")
            self.bottom_player.set_private_session_ui(self._private_session)
        except Exception:
            pass

        # 0 ms Açılış Renk & Tema Önyüklemesi + HiDPI Ekran Profili
        try:
            saved_acc = self.db.get_setting("accent_mode", "auto")
            if saved_acc and saved_acc != "auto":
                c0 = QColor(saved_acc)
                if c0.isValid():
                    self._apply_accent_immediate(c0)
            self._detect_display_profile()
        except Exception:
            pass

        # Dil ve Tema ayarlarını geri yükle
        saved_lang = self.db.get_setting("language", "tr")
        from i18n import set_language
        set_language(saved_lang)
        if saved_lang == "en":
            self.retranslate_ui()

        saved_theme = self.db.get_setting("theme_mode", "dark")
        if saved_theme == "light":
            self._apply_theme_mode("light")

        w = self.db.get_setting("window_width")
        h = self.db.get_setting("window_height")
        if w and h:
            try:
                self.resize(int(w), int(h))
            except ValueError:
                pass

        last_id = self.db.get_setting("last_song_id")
        if last_id:
            try:
                s = self.db.get_song_by_id(int(last_id))
                if s and os.path.exists(s.get("file_path", "")):
                    all_songs = self.db.get_songs()
                    if all_songs:
                        self.player.set_playlist(all_songs, start_song_id=s["id"])
                    self.bottom_player.update_track_info(s)
                    last_pos = int(self.db.get_setting("last_position_ms", "0") or 0)
                    if last_pos > 1000:
                        QTimer.singleShot(180, lambda p=last_pos: self.player.seek(p))
            except Exception:
                pass

        # Kuyruk (Cold-Start Resume, maks 200 parça) geri yükle
        try:
            import json
            q_raw = self.db.get_setting("last_queue_ids", "[]")
            q_ids = json.loads(q_raw) if q_raw else []
            for qid in q_ids[:200]:
                qs = self.db.get_song_by_id(int(qid))
                if qs:
                    self.player.add_to_queue(qs, play_next=False)
        except Exception:
            pass

        # Arka Plan Sistemini Geri Yükle
        bg_type = self.db.get_setting("bg_type", "off")
        bg_int = float(self.db.get_setting("bg_intensity", "0.6"))
        bg_fps = int(self.db.get_setting("bg_fps", "30"))
        bg_custom = self.db.get_setting("bg_custom_path", "")
        if hasattr(self, "bg_widget"):
            self.bg_widget.set_fps(bg_fps)
            self.bg_widget.set_intensity(bg_int)
            self.bg_widget.set_type(bg_type, bg_custom)

        # Ses çıkış cihazı & Görünür sütunları geri yükle
        saved_dev = self.db.get_setting("audio_device_id", "")
        if saved_dev:
            self.player.set_audio_output_device(saved_dev)
        self.track_delegate.set_visible_columns({
            "rating": self.db.get_setting("col_rating", "0") == "1",
            "year": self.db.get_setting("col_year", "0") == "1",
            "genre": self.db.get_setting("col_genre", "0") == "1",
            "bitrate": self.db.get_setting("col_bitrate", "0") == "1",
        })

        pstyle = self.db.get_setting("progress_bar_style", "waveform")
        self.bottom_player.set_progress_bar_style(pstyle)
        self.now_playing_sheet.set_progress_bar_style(pstyle)
        self.analysis_manager.set_enabled(self.db.get_setting("analysis_enabled", "1") == "1")
        self.analysis_manager.set_idle_only(self.db.get_setting("analysis_idle_only", "0") == "1")
        self.analysis_manager.set_cpu_priority(self.db.get_setting("analysis_cpu_priority", "lowest"))
        self._refresh_mood_counts()

        # Yüzen Ada (Floating Island) konumu ve always-on-top durumu
        fi_top = self.db.get_setting("fi_always_on_top", "1")
        self.floating_island.set_always_on_top(fi_top == "1")
        fi_x = self.db.get_setting("fi_pos_x")
        fi_y = self.db.get_setting("fi_pos_y")
        if fi_x and fi_y:
            try:
                self.floating_island.restore_position(int(fi_x), int(fi_y))
            except (ValueError, TypeError):
                pass

    # -------------------------------------------------------------
    # Yeni Yardımcılar (Dosyayla Aç, Hız, Cihaz, Yedek, M3U, Kayıp Dosya)
    # -------------------------------------------------------------
    def _open_initial_files(self):
        self.open_external_files(self._initial_files)

    def open_external_files(self, files: List[str]):
        """Komut satırından veya ikinci örnekten gelen ses dosyalarını kitaplığa ekleyip ilkini çalar."""
        valid = [f for f in files if is_supported_file(f)]
        if not valid:
            return
        self._import_files(valid, silent=True)
        first = Path(valid[0])
        songs = self.db.get_songs()
        target = next((s for s in songs if s.get("original_name") == first.name), None)
        if target:
            self.player.set_playlist(songs, start_song_id=target["id"])
            self.player.play_song_by_id(target["id"])

    def _show_playback_speed_menu(self):
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        curr = self.player.get_playback_rate()
        for r in [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]:
            mark = " ✓" if abs(curr - r) < 0.01 else ""
            act = menu.addAction(f"{r:.2g}x{mark}")
            act.triggered.connect(lambda _, val=r: self.player.set_playback_rate(val))
        menu.exec(QCursor.pos())

    def _show_audio_device_menu(self):
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        curr_id = self.player.get_current_audio_device_id()
        devices = self.player.get_audio_output_devices()
        if not devices:
            menu.addAction("Ses cihazı bulunamadı").setEnabled(False)
        else:
            for dev_id, desc in devices:
                mark = " ✓" if dev_id == curr_id else ""
                act = menu.addAction(f"{desc}{mark}")
                act.triggered.connect(lambda _, did=dev_id, dname=desc: (
                    self.player.set_audio_output_device(did),
                    self.db.set_setting("audio_device_id", did),
                    self.toast.show_message(f"Ses çıkışı: {dname}")
                ))
        menu.exec(QCursor.pos())

    def _on_watched_folders_changed(self):
        if getattr(self, "folder_watcher", None):
            self.folder_watcher.refresh_watches()
            self.folder_watcher.scan_all_watched()

    def _export_backup_dialog(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Yedek Dosyasını Kaydet", str(Path.home() / "pikap_yedek.json"),
            "JSON Yedeği (*.json);;Pikap Tam Yedeği (*.pikapbak *.zip)"
        )
        if path:
            if path.lower().endswith(".json"):
                ok = self.db.export_json_backup(path)
                msg = "JSON kütüphane yedeği kaydedildi! 💾"
            else:
                ok = self.db.export_backup(path)
                msg = "Tam veritabanı ve ayar yedeği kaydedildi! 💾"
            if ok:
                self.toast.show_message(msg)
            else:
                QMessageBox.warning(self, "Hata", "Yedek dosyası oluşturulamadı.")

    def _import_backup_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Yedek Dosyası Seç", str(Path.home()),
            "Pikap Yedeği (*.json *.pikapbak *.zip)"
        )
        if path:
            if path.lower().endswith(".json"):
                res = self.db.import_json_backup(path)
                ok = bool(res.get("songs_updated", 0) or res.get("playlists_added", 0) or res.get("settings_restored", 0))
            else:
                ok = self.db.import_backup(path)
            if ok:
                self.refresh_library()
                self._refresh_playlists()
                self.toast.show_message("Yedek başarıyla geri yüklendi! ✨")
            else:
                QMessageBox.warning(self, "Hata", "Geçersiz veya bozuk yedek dosyası.")

    def _import_m3u_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "M3U / M3U8 Çalma Listesi Seç", str(Path.home()),
            "M3U Listeleri (*.m3u *.m3u8)"
        )
        if path:
            pl_id, added = self.db.import_m3u(path)
            self._refresh_playlists()
            self.toast.show_message(f"M3U listesi içe aktarıldı ({added} parça eşleştirildi).")

    def _relink_missing_song(self, song: dict):
        new_path, _ = QFileDialog.getOpenFileName(
            self, f"'{song.get('title', '')}' Dosyasını Seç", str(Path.home()),
            "Ses Dosyaları (*.mp3 *.m4a *.flac *.wav *.ogg *.opus *.aac)"
        )
        if new_path and os.path.exists(new_path):
            self.db.update_song_file_path(song["id"], new_path)
            self.refresh_library()
            self.toast.show_message("Şarkı dosyası yeniden bağlandı! ✓")
