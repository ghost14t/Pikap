"""
Pikap - Keşfet, İndir, 4-Motorlu Şarkı Tanıma ("Bu Şarkı Ne?") ve Liste Takip Merkezi
- DownloadDeduplicator ile aynı şarkıdan yalnızca 1 adet indirme (yeşil onay rozeti)
- Semaphore(2) kuyruk, kesin İptal + yarım dosya temizliği + İndirilenler kart/toplu silme
- Spotify/YouTube Çalma Listesi Takip Et & Güncelle (sadece yeni eklenen şarkıları indirir)
- 4-Motorlu Şarkı Tanıma (Genius + YouTube Lyrics + LRCLIB + iTunes) + Canlı Mikrofon Ses Dalgası
- YouTube akışı başarısız olursa anlık iTunes 30 sn AAC ön dinleme yedeği ve canlı Duraklat göstergesi
"""

import math
import threading
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QFrame, QProgressBar, QStackedWidget
)
from PySide6.QtGui import QPixmap, QColor, QPainter, QBrush, QLinearGradient
from PySide6.QtCore import Qt, Signal, QThread, QRectF, QTimer

from ui.icons import IconRenderer
from ui.theme import is_light_mode, colors as theme_colors
from ui.track_delegate import format_duration_sec
from downloader import (
    search_youtube_with_meta,
    get_stream_audio_url,
    resolve_spotify_track_audio,
    resolve_spotify_collection,
    fetch_itunes_preview_url,
    secure_http_get,
    DownloadDeduplicator,
    DownloadQueueManager,
    parse_spotify_link,
)
from song_recognizer import SongRecognitionWorker, MicrophoneWaveMonitor


class _MicWaveWidget(QWidget):
    """Canlı mikrofon dinleme sırasında hareketli 20-bant ses dalgası göstergesi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(36)
        self._bars: List[float] = [0.08] * 20
        self._active: bool = False
        self._accent = QColor("#FF4D5E")
        self._phase: float = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick_idle)

    def set_accent_color(self, color: QColor):
        self._accent = QColor(color)
        self.update()

    def set_active(self, active: bool):
        self._active = bool(active)
        if self._active:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self._bars = [0.08] * 20
        self.update()

    def set_levels(self, levels: List[float]):
        if not levels:
            return
        self._bars = [max(0.06, min(1.0, float(v))) for v in levels[:20]]
        self.update()

    def _tick_idle(self):
        self._phase += 0.16
        # Mikrofon verisi gelmezse veya sessizse hafif nefes alan dalga göster
        self._bars = [
            max(0.08, min(0.85, (self._bars[i] * 0.65) + (0.12 + 0.08 * math.sin(self._phase + i * 0.5)) * 0.35))
            for i in range(20)
        ]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        n = len(self._bars)
        gap = 4.0
        bw = max(3.0, (w - gap * (n - 1)) / float(n))
        c1 = self._accent if self._active else QColor("#52525B")
        c2 = QColor(c1.red(), c1.green(), c1.blue(), 110)

        for i, v in enumerate(self._bars):
            bh = max(4.0, (h - 6.0) * v)
            bx = i * (bw + gap)
            by = (h - bh) / 2.0
            grad = QLinearGradient(bx, by, bx, by + bh)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(QRectF(bx, by, bw, bh), bw / 2.0, bw / 2.0)
        p.end()


class StreamResolverWorker(QThread):
    """Ön dinleme için önce YouTube ses akışını dener; başarısız olursa iTunes 30 sn AAC ön izlemeye düşer."""

    resolved = Signal(str, dict)   # (stream_url, video_data)
    failed = Signal(str)

    def __init__(self, video_data: dict, parent=None):
        super().__init__(parent)
        self.video_data = dict(video_data)

    def run(self):
        try:
            vd = self.video_data
            if vd.get("preview_url") and not vd.get("url") and not vd.get("is_spotify"):
                self.resolved.emit(vd["preview_url"], vd)
                return

            if not vd.get("url") and vd.get("is_spotify"):
                vd = resolve_spotify_track_audio(vd)

            stream_url = None
            if vd.get("url"):
                stream_url = get_stream_audio_url(vd["url"])

            if stream_url:
                self.resolved.emit(stream_url, vd)
                return

            # Anlık iTunes 30 sn AAC ön dinleme yedeği
            it_prev = fetch_itunes_preview_url(vd.get("title", ""), vd.get("artist", ""))
            if it_prev and it_prev.get("preview_url"):
                vd["is_itunes_preview"] = True
                if not vd.get("thumbnail") and it_prev.get("thumbnail"):
                    vd["thumbnail"] = it_prev["thumbnail"]
                self.resolved.emit(it_prev["preview_url"], vd)
                return

            self.failed.emit("Ses akışı veya ön izleme bulunamadı.")
        except Exception as e:
            self.failed.emit(str(e))


class SearchWorker(QThread):
    """Arka planda müzik / Spotify / YouTube listesi arayan iş parçacığı."""

    results_ready = Signal(dict)   # {'tracks': [...], 'collection': {...}}
    search_failed = Signal(str)

    def __init__(self, query: str, parent=None):
        super().__init__(parent)
        self.query = query

    def run(self):
        try:
            payload = search_youtube_with_meta(self.query)
            self.results_ready.emit(payload)
        except Exception as e:
            self.search_failed.emit(str(e))


class PlaylistSyncWorker(QThread):
    """Takip edilen Spotify/YouTube çalma listesini kontrol edip yalnızca yeni şarkıları döndürür."""

    sync_ready = Signal(dict, list, list)  # (followed_row, all_tracks, new_tracks)
    sync_failed = Signal(str)

    def __init__(self, followed_row: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.followed_row = dict(followed_row)

    def run(self):
        try:
            url = self.followed_row.get("source_url", "")
            known = set(self.followed_row.get("known_signatures") or [])
            if parse_spotify_link(url) is not None:
                col = resolve_spotify_collection(url)
                tracks = col.get("tracks", [])
            else:
                res = search_youtube_with_meta(url)
                tracks = res.get("tracks", [])

            new_tracks = []
            for tr in tracks:
                sig = DownloadDeduplicator.compute_signature(tr.get("title", ""), tr.get("artist", ""))
                if sig and sig not in known:
                    new_tracks.append(tr)
            self.sync_ready.emit(self.followed_row, tracks, new_tracks)
        except Exception as e:
            self.sync_failed.emit(str(e))


class DiscoverResultItem(QWidget):
    """Tekil Arama, Tanıma ve İndirme Sonucu Satırı."""

    play_stream_requested = Signal(dict)
    pause_stream_requested = Signal()
    download_requested = Signal(dict, object)

    def __init__(self, video_data: Dict[str, Any], is_downloaded: bool = False,
                 is_queued: bool = False, parent=None):
        super().__init__(parent)
        self.video_data = video_data
        self.video_id = str(video_data.get("id") or "")
        self.signature = DownloadDeduplicator.compute_signature(
            video_data.get("title", ""), video_data.get("artist", "")
        )
        self.is_downloaded = is_downloaded
        self.is_queued = is_queued
        self._is_preview_playing = False
        self.setFixedHeight(66)
        self._build_ui()
        self.apply_theme()

    def apply_theme(self):
        c = theme_colors()
        is_l = is_light_mode()
        self.setStyleSheet(f"""
            DiscoverResultItem {{
                background-color: {c['bg_card']};
                border-radius: 10px;
                border: 1px solid {c['border']};
            }}
            DiscoverResultItem:hover {{
                background-color: {c['bg_card_hover']};
                border-color: {c['border_strong']};
            }}
        """)
        self.lbl_title.setStyleSheet(f"font-size: 13.5px; font-weight: 600; color: {c['text']}; background: transparent;")
        self.lbl_artist.setStyleSheet(f"font-size: 12px; color: {c['text_secondary']}; background: transparent;")
        if hasattr(self, "lbl_dur"):
            self.lbl_dur.setStyleSheet(f"font-size: 12px; color: {c['text_muted']}; background: transparent;")
        self.btn_play.setIcon(IconRenderer.get_icon("pause" if self._is_preview_playing else "play", 13, c['text']))
        self.btn_play.setStyleSheet(f"""
            QPushButton {{
                background: {c['bg_pill']};
                border: 1px solid {c['border']};
                border-radius: 6px;
                color: {c['text']};
                font-size: 12px;
                font-weight: 500;
                padding: 6px 12px;
            }}
            QPushButton:hover {{ background: {c['bg_pill_hover']}; }}
        """)
        if not self.is_downloaded and not self.is_queued:
            dl_bg = "#1C1C1E" if is_l else "#FFFFFF"
            dl_fg = "#FFFFFF" if is_l else "#0E0E10"
            self.btn_download.setIcon(IconRenderer.get_icon("download", 13, dl_fg))
            self.btn_download.setStyleSheet(
                f"QPushButton {{ background: {dl_bg}; border: none; border-radius: 6px; color: {dl_fg}; font-size: 12px; font-weight: 700; padding: 6px 14px; }}"
                f"QPushButton:hover {{ opacity: 0.9; }}"
            )

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(14)

        # 1. Küçük Resim (Thumbnail)
        self.lbl_thumb = QLabel(self)
        self.lbl_thumb.setFixedSize(52, 52)
        self.lbl_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_thumb.setStyleSheet("border-radius: 6px; background-color: #1B1B1F;")
        self.lbl_thumb.setPixmap(IconRenderer.get_pixmap("album", 28, "#383842"))
        layout.addWidget(self.lbl_thumb)
        self._load_thumbnail_async(self.video_data.get("thumbnail"))

        # 2. Başlık, Sanatçı & Motor Rozeti
        meta_col = QVBoxLayout()
        meta_col.setSpacing(3)
        meta_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        title = self.video_data.get("title", "Şarkı")
        self.lbl_title = QLabel(title, self)
        self.lbl_title.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #FFFFFF; background: transparent;")
        meta_col.addWidget(self.lbl_title)

        artist = self.video_data.get("artist", "")
        eng_badge = self.video_data.get("engine_badge", "")
        sub_txt = f"{artist}  ·  {eng_badge}" if eng_badge else artist
        self.lbl_artist = QLabel(sub_txt, self)
        self.lbl_artist.setStyleSheet("font-size: 12px; color: #A1A1AA; background: transparent;")
        meta_col.addWidget(self.lbl_artist)

        layout.addLayout(meta_col, stretch=1)

        # 3. Süre
        dur_sec = int(self.video_data.get("duration") or 0)
        self.lbl_dur = QLabel(format_duration_sec(dur_sec) if dur_sec > 0 else "--:--", self)
        self.lbl_dur.setStyleSheet("font-size: 12px; color: #6B6B73; background: transparent;")
        self.lbl_dur.setFixedWidth(48)
        self.lbl_dur.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.lbl_dur)

        # 4. İlerleme Çubuğu
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedWidth(96)
        self.progress_bar.setFixedHeight(7)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar { background: #232328; border-radius: 3px; }
            QProgressBar::chunk { background: #FF4D5E; border-radius: 3px; }
        """)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

        # 5. Ön Dinle / Duraklat Butonu
        self.btn_play = QPushButton("  Ön Dinle", self)
        self.btn_play.setIcon(IconRenderer.get_icon("play", 13, "#FFFFFF"))
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.setStyleSheet("""
            QPushButton {
                background: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                color: #FFFFFF;
                font-size: 12px;
                font-weight: 500;
                padding: 6px 12px;
            }
            QPushButton:hover { background: #232328; }
        """)
        self.btn_play.clicked.connect(self._on_preview_clicked)
        layout.addWidget(self.btn_play)

        # 6. İndir / Kitaplıkta Rozeti
        self.btn_download = QPushButton(self)
        self.btn_download.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download.clicked.connect(lambda: self.download_requested.emit(self.video_data, self))
        layout.addWidget(self.btn_download)
        self._apply_download_btn_state()

    def _on_preview_clicked(self):
        if self._is_preview_playing:
            self.pause_stream_requested.emit()
        else:
            self.play_stream_requested.emit(self.video_data)

    def set_preview_playing(self, playing: bool):
        self._is_preview_playing = bool(playing)
        if self._is_preview_playing:
            self.btn_play.setText("  Duraklat")
            self.btn_play.setIcon(IconRenderer.get_icon("pause", 13, "#0E0E10"))
            self.btn_play.setStyleSheet("""
                QPushButton {
                    background: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    color: #0E0E10;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 12px;
                }
            """)
        else:
            self.btn_play.setText("  Ön Dinle")
            self.btn_play.setIcon(IconRenderer.get_icon("play", 13, "#FFFFFF"))
            self.btn_play.setStyleSheet("""
                QPushButton {
                    background: #1B1B1F;
                    border: 1px solid rgba(255, 255, 255, 0.12);
                    border-radius: 6px;
                    color: #FFFFFF;
                    font-size: 12px;
                    font-weight: 500;
                    padding: 6px 12px;
                }
                QPushButton:hover { background: #232328; }
            """)

    def _apply_download_btn_state(self):
        if self.is_downloaded:
            self.progress_bar.hide()
            self.btn_download.show()
            self.btn_download.setText("✓ Kitaplıkta")
            self.btn_download.setEnabled(False)
            self.btn_download.setIcon(IconRenderer.get_icon("check", 0, "#2ECC71") if False else self.btn_download.icon())
            self.btn_download.setStyleSheet("""
                QPushButton {
                    background: rgba(46, 204, 113, 0.18);
                    color: #2ECC71;
                    border: 1px solid #2ECC71;
                    border-radius: 6px;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 12px;
                }
            """)
        elif self.is_queued:
            self.btn_download.hide()
            self.progress_bar.show()
        else:
            self.progress_bar.hide()
            self.btn_download.show()
            self.btn_download.setEnabled(True)
            self.btn_download.setText("  İndir")
            self.btn_download.setIcon(IconRenderer.get_icon("chevron_down", 13, "#0E0E10"))
            self.btn_download.setStyleSheet("""
                QPushButton {
                    background: #FFFFFF;
                    color: #0E0E10;
                    border: none;
                    border-radius: 6px;
                    font-size: 12px;
                    font-weight: 700;
                    padding: 6px 14px;
                }
                QPushButton:hover { background: #F5F5F7; }
            """)

    def _load_thumbnail_async(self, url: Optional[str]):
        if not url or not str(url).startswith(("http://", "https://")):
            return

        def _worker():
            try:
                raw = secure_http_get(str(url), timeout=4.5)
                if raw:
                    QTimer.singleShot(0, lambda b=raw: self._apply_thumb_bytes(b))
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_thumb_bytes(self, data: bytes):
        try:
            pix = QPixmap()
            pix.loadFromData(data)
            if not pix.isNull():
                self.lbl_thumb.setPixmap(
                    pix.scaled(52, 52, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                )
        except Exception:
            pass

    def set_downloading(self, progress: float):
        self.is_queued = True
        self.btn_download.hide()
        self.progress_bar.show()
        self.progress_bar.setValue(max(0, min(100, int(progress))))

    def set_download_cancelled_or_failed(self):
        self.is_queued = False
        self._apply_download_btn_state()

    def set_download_finished(self):
        self.is_queued = False
        self.is_downloaded = True
        self._apply_download_btn_state()


class DownloadJobCard(QFrame):
    """'İndirilenler' sekmesindeki her şarkı için canlı ilerleme, İptal ve Sil butonlu kart."""

    cancel_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, job_record: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.job_id = job_record["job_id"]
        self.setFixedHeight(64)
        self._build_ui(job_record)
        self.apply_theme()

    def apply_theme(self):
        c = theme_colors()
        self.setStyleSheet(f"""
            DownloadJobCard {{
                background-color: {c['bg_card']};
                border: 1px solid {c['border']};
                border-radius: 10px;
            }}
        """)
        self.lbl_title.setStyleSheet(f"color: {c['text']}; font-size: 13px; font-weight: 600; background: transparent;")
        self.lbl_status.setStyleSheet(f"color: {c['text_secondary']}; font-size: 11.5px; background: transparent;")

    def _build_ui(self, rec: Dict[str, Any]):
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 12, 8)
        row.setSpacing(12)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.lbl_title = QLabel(rec.get("title") or "Şarkı", self)
        self.lbl_title.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 600; background: transparent;")
        info_col.addWidget(self.lbl_title)

        self.lbl_status = QLabel(rec.get("artist") or "İndiriliyor…", self)
        self.lbl_status.setStyleSheet("color: #A1A1AA; font-size: 11.5px; background: transparent;")
        info_col.addWidget(self.lbl_status)
        row.addLayout(info_col, stretch=1)

        self.bar = QProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setValue(int(rec.get("progress") or 0))
        self.bar.setFixedWidth(130)
        self.bar.setFixedHeight(7)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet("""
            QProgressBar { background: #232328; border-radius: 3px; }
            QProgressBar::chunk { background: #FF4D5E; border-radius: 3px; }
        """)
        row.addWidget(self.bar)

        self.btn_cancel = QPushButton("İptal", self)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background: rgba(255,77,94,0.14); color: #FF8A94; border: 1px solid rgba(255,77,94,0.32); "
            "border-radius: 6px; font-size: 11.5px; font-weight: 700; padding: 5px 12px; }"
            "QPushButton:hover { background: rgba(255,77,94,0.28); color: #FFFFFF; }"
        )
        self.btn_cancel.clicked.connect(lambda: self.cancel_requested.emit(self.job_id))
        row.addWidget(self.btn_cancel)

        self.btn_delete = QPushButton("Sil", self)
        self.btn_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.06); color: #D4D4D8; border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 6px; font-size: 11.5px; font-weight: 600; padding: 5px 10px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.14); color: #FFFFFF; }"
        )
        self.btn_delete.clicked.connect(lambda: self.delete_requested.emit(self.job_id))
        row.addWidget(self.btn_delete)

        self.sync_status(rec)

    def sync_status(self, rec: Dict[str, Any]):
        st = rec.get("status", "downloading")
        pct = int(rec.get("progress") or 0)
        artist = rec.get("artist") or ""
        if st == "downloading":
            self.bar.show()
            self.bar.setValue(pct)
            self.btn_cancel.show()
            self.lbl_status.setText(f"{artist}  ·  %{pct}" if artist else f"İndiriliyor… %{pct}")
            self.lbl_status.setStyleSheet("color: #A1A1AA; font-size: 11.5px; background: transparent;")
        elif st == "completed":
            self.bar.hide()
            self.btn_cancel.hide()
            self.lbl_status.setText(f"{artist}  ·  ✓ Tamamlandı" if artist else "✓ Tamamlandı")
            self.lbl_status.setStyleSheet("color: #2ECC71; font-size: 11.5px; font-weight: 600; background: transparent;")
        elif st == "cancelled":
            self.bar.hide()
            self.btn_cancel.hide()
            self.lbl_status.setText(f"{artist}  ·  İptal edildi" if artist else "İptal edildi")
            self.lbl_status.setStyleSheet("color: #F59E0B; font-size: 11.5px; background: transparent;")
        else:
            self.bar.hide()
            self.btn_cancel.hide()
            err = rec.get("error") or "Hata"
            self.lbl_status.setText(f"Başarısız: {err[:60]}")
            self.lbl_status.setStyleSheet("color: #FF6B78; font-size: 11.5px; background: transparent;")


YouTubeResultItem = DiscoverResultItem


class DiscoverViewWidget(QWidget):
    """Keşfet, İndir, 4-Motorlu Şarkı Tanıma ve Çalma Listesi Takip Ekranı."""

    play_online_stream = Signal(str, dict)    # (stream_url, metadata)
    pause_online_stream = Signal()
    song_downloaded = Signal(dict)            # Kitaplığa eklenen şarkı bilgisi

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.download_manager = DownloadQueueManager(self.db, max_concurrent=2, parent=self)
        self._search_worker: Optional[SearchWorker] = None
        self._rec_worker: Optional[SongRecognitionWorker] = None
        self._sync_worker: Optional[PlaylistSyncWorker] = None
        self._stream_workers: List[StreamResolverWorker] = []

        self._result_items: List[tuple] = []
        self._rec_items: List[tuple] = []
        self._job_cards: Dict[str, DownloadJobCard] = {}
        self._last_collection_meta: Dict[str, Any] = {}
        self._active_preview_sig: str = ""

        self._mic_monitor = MicrophoneWaveMonitor(self)
        self._mic_monitor.levels_updated.connect(self._on_mic_levels)
        self._mic_monitor.status_changed.connect(self._on_mic_status)

        self._connect_download_manager()
        self._build_ui()

    def _connect_download_manager(self):
        dm = self.download_manager
        dm.job_added.connect(self._on_dm_job_added)
        dm.job_progress.connect(self._on_dm_job_progress)
        dm.job_completed.connect(self._on_dm_job_completed)
        dm.job_failed.connect(self._on_dm_job_failed)
        dm.job_cancelled.connect(self._on_dm_job_cancelled)
        dm.job_removed.connect(self._on_dm_job_removed)
        dm.jobs_changed.connect(self._refresh_downloads_toolbar)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 14, 28, 18)
        root.setSpacing(14)

        # 1. Üst Başlık & Sekme Geçiş Çubuğu
        top_bar = QHBoxLayout()
        header_box = QVBoxLayout()
        header_box.setSpacing(2)

        self.lbl_main_title = QLabel("Keşfet & İndir", self)
        self.lbl_main_title.setStyleSheet("font-size: 25px; font-weight: 800; color: #FFFFFF;")
        header_box.addWidget(self.lbl_main_title)

        self.lbl_main_desc = QLabel(
            "Şarkı arayın, Spotify/YouTube listesi takip edin, 4 motorla şarkı tanıyın veya indirmeleri yönetin.",
            self,
        )
        self.lbl_main_desc.setStyleSheet("font-size: 12.5px; color: #A1A1AA;")
        header_box.addWidget(self.lbl_main_desc)
        top_bar.addLayout(header_box, stretch=1)

        self._subtab_btns: List[QPushButton] = []
        tab_specs = [
            (0, "Ara & Keşfet"),
            (1, "Bu Şarkı Ne?"),
            (2, "Takip Edilenler"),
            (3, "İndirilenler"),
        ]
        for idx, lbl in tab_specs:
            tb = QPushButton(lbl, self)
            tb.setCursor(Qt.CursorShape.PointingHandCursor)
            tb.setFixedHeight(32)
            tb.clicked.connect(lambda _, i=idx: self._switch_subtab(i))
            top_bar.addWidget(tb)
            self._subtab_btns.append(tb)

        root.addLayout(top_bar)

        self.sub_stack = QStackedWidget(self)
        root.addWidget(self.sub_stack, stretch=1)

        # -----------------------------------------------------
        # SEKME 0: ARA & KEŞFET
        # -----------------------------------------------------
        page_search = QWidget()
        ps_l = QVBoxLayout(page_search)
        ps_l.setContentsMargins(0, 4, 0, 0)
        ps_l.setSpacing(12)

        search_card = QFrame(page_search)
        self._search_card = search_card
        search_card.setStyleSheet(
            "QFrame { background-color: #141416; border: 1px solid rgba(255,255,255,0.12); border-radius: 12px; padding: 3px; }"
        )
        search_layout = QHBoxLayout(search_card)
        search_layout.setContentsMargins(12, 4, 8, 4)
        search_layout.setSpacing(10)

        icon_lbl = QLabel(search_card)
        icon_lbl.setPixmap(IconRenderer.get_pixmap("search", 18, "#A1A1AA"))
        search_layout.addWidget(icon_lbl)

        self.input_search = QLineEdit(search_card)
        self.input_search.setPlaceholderText(
            "Şarkı, sanatçı ara veya Spotify / YouTube linki yapıştır (spotify:playlist:... veya open.spotify.com/...)"
        )
        self.input_search.setStyleSheet("QLineEdit { background: transparent; border: none; color: #FFFFFF; font-size: 13.5px; padding: 7px 4px; }")
        self.input_search.returnPressed.connect(self._start_search)
        search_layout.addWidget(self.input_search, stretch=1)

        self.btn_search = QPushButton("Ara / Getir", search_card)
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.setStyleSheet(
            "QPushButton { background-color: #FFFFFF; color: #0E0E10; border: none; border-radius: 8px; "
            "font-size: 13px; font-weight: 700; padding: 8px 18px; }"
            "QPushButton:hover { background-color: #F5F5F7; }"
        )
        self.btn_search.clicked.connect(self._start_search)
        search_layout.addWidget(self.btn_search)
        ps_l.addWidget(search_card)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        self.lbl_quick = QLabel("Popüler:", page_search)
        self.lbl_quick.setStyleSheet("color: #6B6B73; font-size: 12px; font-weight: 600;")
        chips_row.addWidget(self.lbl_quick)
        self._chip_btns: List[QPushButton] = []
        for chip in ["Spotify Trendleri", "Türkçe Pop", "Akustik", "Rock Klasikleri", "Lofi Hip Hop", "90'lar Türkçe", "Caz & Chill"]:
            bc = QPushButton(chip, page_search)
            bc.setCursor(Qt.CursorShape.PointingHandCursor)
            bc.setStyleSheet(
                "QPushButton { background-color: #1B1B1F; border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; "
                "color: #A1A1AA; font-size: 11.5px; font-weight: 500; padding: 5px 12px; }"
                "QPushButton:hover { background-color: #232328; color: #FFFFFF; }"
            )
            bc.clicked.connect(lambda _, c=chip: self._search_chip(c))
            chips_row.addWidget(bc)
            self._chip_btns.append(bc)
        chips_row.addStretch()
        ps_l.addLayout(chips_row)

        status_row = QHBoxLayout()
        self.lbl_status = QLabel("", page_search)
        self.lbl_status.setStyleSheet("color: #A1A1AA; font-size: 12.5px; font-style: italic;")
        status_row.addWidget(self.lbl_status, stretch=1)

        self.btn_follow_playlist = QPushButton("＋ Takip Et", page_search)
        self.btn_follow_playlist.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_follow_playlist.setStyleSheet(
            "QPushButton { background-color: rgba(255,255,255,0.10); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.20); "
            "border-radius: 8px; font-size: 12.5px; font-weight: 700; padding: 7px 14px; }"
            "QPushButton:hover { background-color: rgba(255,255,255,0.18); }"
        )
        self.btn_follow_playlist.hide()
        self.btn_follow_playlist.clicked.connect(self._on_follow_current_collection)
        status_row.addWidget(self.btn_follow_playlist)

        self.btn_download_all = QPushButton("⬇ Hepsini İndir", page_search)
        self.btn_download_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_all.setStyleSheet(
            "QPushButton { background-color: #2ECC71; color: #FFFFFF; border: none; border-radius: 8px; "
            "font-size: 12.5px; font-weight: 700; padding: 7px 18px; }"
            "QPushButton:hover { background-color: #27AE60; }"
            "QPushButton:disabled { background-color: rgba(46,204,113,0.25); color: #7DCEA0; }"
        )
        self.btn_download_all.hide()
        self.btn_download_all.clicked.connect(self._start_download_all)
        status_row.addWidget(self.btn_download_all)
        ps_l.addLayout(status_row)

        scroll0 = QScrollArea(page_search)
        scroll0.setWidgetResizable(True)
        scroll0.setFrameShape(QFrame.Shape.NoFrame)
        scroll0.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll0.setStyleSheet("background: transparent; border: none;")
        self.results_container = QWidget()
        self.results_container.setStyleSheet("background: transparent;")
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 10)
        self.results_layout.setSpacing(8)
        self.results_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll0.setWidget(self.results_container)
        ps_l.addWidget(scroll0, stretch=1)
        self.sub_stack.addWidget(page_search)

        # -----------------------------------------------------
        # SEKME 1: BU ŞARKI NE? (4-MOTORLU ŞARKI TANIMA)
        # -----------------------------------------------------
        page_rec = QWidget()
        pr_l = QVBoxLayout(page_rec)
        pr_l.setContentsMargins(0, 4, 0, 0)
        pr_l.setSpacing(12)

        rec_card = QFrame(page_rec)
        self._rec_card = rec_card
        rec_card.setStyleSheet(
            "QFrame { background-color: #141416; border: 1px solid rgba(255,255,255,0.12); border-radius: 14px; }"
        )
        rc_l = QVBoxLayout(rec_card)
        rc_l.setContentsMargins(16, 14, 16, 14)
        rc_l.setSpacing(10)

        rec_top = QHBoxLayout()
        self.btn_mic_listen = QPushButton("  Mikrofonla Dinle", rec_card)
        self.btn_mic_listen.setIcon(IconRenderer.get_icon("mic", 16, "#0E0E10"))
        self.btn_mic_listen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mic_listen.setFixedHeight(38)
        self.btn_mic_listen.setStyleSheet(
            "QPushButton { background: #FF4D5E; color: #0E0E10; border: none; border-radius: 19px; "
            "font-size: 13px; font-weight: 800; padding: 0 18px; }"
        )
        self.btn_mic_listen.clicked.connect(self._toggle_mic_listen)
        rec_top.addWidget(self.btn_mic_listen)

        self.mic_wave = _MicWaveWidget(rec_card)
        rec_top.addWidget(self.mic_wave, stretch=1)
        rc_l.addLayout(rec_top)

        rec_input_row = QHBoxLayout()
        self.input_recognize = QLineEdit(rec_card)
        self.input_recognize.setPlaceholderText("Duyduğunuz nakaratı veya söz parçasını yazın (Genius + YouTube + LRCLIB + iTunes paralel arar)…")
        self.input_recognize.setStyleSheet(
            "QLineEdit { background: #1B1B1F; border: 1px solid rgba(255,255,255,0.10); border-radius: 8px; "
            "color: #FFFFFF; font-size: 13.5px; padding: 9px 12px; }"
        )
        self.input_recognize.returnPressed.connect(self._start_recognition)
        rec_input_row.addWidget(self.input_recognize, stretch=1)

        self.btn_recognize = QPushButton("4 Motorla Tanı", rec_card)
        self.btn_recognize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recognize.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #0E0E10; border: none; border-radius: 8px; "
            "font-size: 13px; font-weight: 700; padding: 9px 18px; }"
        )
        self.btn_recognize.clicked.connect(self._start_recognition)
        rec_input_row.addWidget(self.btn_recognize)
        rc_l.addLayout(rec_input_row)

        self.lbl_rec_status = QLabel("Mikrofonu başlatın veya duyduğunuz sözlerden birkaç kelime yazın.", rec_card)
        self.lbl_rec_status.setStyleSheet("color: #A1A1AA; font-size: 12px; background: transparent;")
        rc_l.addWidget(self.lbl_rec_status)
        pr_l.addWidget(rec_card)

        scroll_rec = QScrollArea(page_rec)
        scroll_rec.setWidgetResizable(True)
        scroll_rec.setFrameShape(QFrame.Shape.NoFrame)
        scroll_rec.setStyleSheet("background: transparent; border: none;")
        self.rec_container = QWidget()
        self.rec_container.setStyleSheet("background: transparent;")
        self.rec_layout = QVBoxLayout(self.rec_container)
        self.rec_layout.setContentsMargins(0, 0, 0, 10)
        self.rec_layout.setSpacing(8)
        self.rec_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_rec.setWidget(self.rec_container)
        pr_l.addWidget(scroll_rec, stretch=1)
        self.sub_stack.addWidget(page_rec)

        # -----------------------------------------------------
        # SEKME 2: TAKİP EDİLEN ÇALMA LİSTELERİ (FOLLOW & SYNC)
        # -----------------------------------------------------
        page_follow = QWidget()
        pf_l = QVBoxLayout(page_follow)
        pf_l.setContentsMargins(0, 4, 0, 0)
        pf_l.setSpacing(10)

        pf_head = QHBoxLayout()
        self.lbl_follow_info = QLabel("Takip ettiğiniz Spotify ve YouTube çalma listeleri — 'Güncelle' dediğinizde yalnızca yeni şarkılar indirilir.", page_follow)
        self.lbl_follow_info.setStyleSheet("color: #A1A1AA; font-size: 12.5px;")
        pf_head.addWidget(self.lbl_follow_info, stretch=1)
        pf_l.addLayout(pf_head)

        scroll_fol = QScrollArea(page_follow)
        scroll_fol.setWidgetResizable(True)
        scroll_fol.setFrameShape(QFrame.Shape.NoFrame)
        scroll_fol.setStyleSheet("background: transparent; border: none;")
        self.follow_container = QWidget()
        self.follow_container.setStyleSheet("background: transparent;")
        self.follow_layout = QVBoxLayout(self.follow_container)
        self.follow_layout.setContentsMargins(0, 0, 0, 10)
        self.follow_layout.setSpacing(8)
        self.follow_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_fol.setWidget(self.follow_container)
        pf_l.addWidget(scroll_fol, stretch=1)
        self.sub_stack.addWidget(page_follow)

        # -----------------------------------------------------
        # SEKME 3: İNDİRİLENLER YÖNETİMİ
        # -----------------------------------------------------
        page_dl = QWidget()
        pd_l = QVBoxLayout(page_dl)
        pd_l.setContentsMargins(0, 4, 0, 0)
        pd_l.setSpacing(10)

        dl_toolbar = QHBoxLayout()
        self.lbl_dl_summary = QLabel("İndirme kuyruğu boş.", page_dl)
        self.lbl_dl_summary.setStyleSheet("color: #A1A1AA; font-size: 12.5px;")
        dl_toolbar.addWidget(self.lbl_dl_summary, stretch=1)

        self.btn_clear_finished = QPushButton("Bitenleri Sil", page_dl)
        self.btn_clear_finished.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_finished.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.08); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 7px; font-size: 12px; font-weight: 600; padding: 6px 14px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.16); }"
        )
        self.btn_clear_finished.clicked.connect(self._on_clear_finished_clicked)
        self.btn_clear_finished.hide()
        dl_toolbar.addWidget(self.btn_clear_finished)

        self.btn_clear_all_dl = QPushButton("Tümünü Sil", page_dl)
        self.btn_clear_all_dl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_all_dl.setStyleSheet(
            "QPushButton { background: rgba(255,77,94,0.15); color: #FF8A94; border: 1px solid rgba(255,77,94,0.32); "
            "border-radius: 7px; font-size: 12px; font-weight: 700; padding: 6px 14px; }"
            "QPushButton:hover { background: rgba(255,77,94,0.30); color: #FFFFFF; }"
        )
        self.btn_clear_all_dl.clicked.connect(self._on_clear_all_dl_clicked)
        self.btn_clear_all_dl.hide()
        dl_toolbar.addWidget(self.btn_clear_all_dl)
        pd_l.addLayout(dl_toolbar)

        scroll_dl = QScrollArea(page_dl)
        scroll_dl.setWidgetResizable(True)
        scroll_dl.setFrameShape(QFrame.Shape.NoFrame)
        scroll_dl.setStyleSheet("background: transparent; border: none;")
        self.downloads_container = QWidget()
        self.downloads_container.setStyleSheet("background: transparent;")
        self.downloads_layout = QVBoxLayout(self.downloads_container)
        self.downloads_layout.setContentsMargins(0, 0, 0, 10)
        self.downloads_layout.setSpacing(8)
        self.downloads_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_dl.setWidget(self.downloads_container)
        pd_l.addWidget(scroll_dl, stretch=1)
        self.sub_stack.addWidget(page_dl)

        self._switch_subtab(0)
        self._refresh_followed_list()

    def set_theme_mode(self, theme: str):
        c = theme_colors()
        is_l = (theme == "light")
        self.lbl_main_title.setStyleSheet(f"font-size: 25px; font-weight: 800; color: {c['text']};")
        self.lbl_main_desc.setStyleSheet(f"font-size: 12.5px; color: {c['text_secondary']};")
        self._search_card.setStyleSheet(
            f"QFrame {{ background-color: {c['bg_input']}; border: 1px solid {c['border']}; border-radius: 12px; padding: 3px; }}"
        )
        self.input_search.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; color: {c['text']}; font-size: 13.5px; padding: 7px 4px; }}"
        )
        pri_bg = "#1C1C1E" if is_l else "#FFFFFF"
        pri_fg = "#FFFFFF" if is_l else "#0E0E10"
        self.btn_search.setStyleSheet(
            f"QPushButton {{ background-color: {pri_bg}; color: {pri_fg}; border: none; border-radius: 8px; "
            f"font-size: 13px; font-weight: 700; padding: 8px 18px; }}"
        )
        self.lbl_quick.setStyleSheet(f"color: {c['text_muted']}; font-size: 12px; font-weight: 600;")
        for bc in getattr(self, "_chip_btns", []):
            bc.setStyleSheet(
                f"QPushButton {{ background-color: {c['bg_pill']}; border: 1px solid {c['border']}; border-radius: 14px; "
                f"color: {c['text_secondary']}; font-size: 11.5px; font-weight: 500; padding: 5px 12px; }}"
                f"QPushButton:hover {{ background-color: {c['bg_pill_hover']}; color: {c['text']}; }}"
            )
        self.lbl_status.setStyleSheet(f"color: {c['text_secondary']}; font-size: 12.5px; font-style: italic;")
        self.btn_follow_playlist.setStyleSheet(
            f"QPushButton {{ background-color: {c['bg_pill']}; color: {c['text']}; border: 1px solid {c['border_strong']}; "
            f"border-radius: 8px; font-size: 12.5px; font-weight: 700; padding: 7px 14px; }}"
            f"QPushButton:hover {{ background-color: {c['bg_pill_hover']}; }}"
        )
        self._rec_card.setStyleSheet(
            f"QFrame {{ background-color: {c['bg_card']}; border: 1px solid {c['border']}; border-radius: 14px; }}"
        )
        self.input_recognize.setStyleSheet(
            f"QLineEdit {{ background: {c['bg_input']}; border: 1px solid {c['border']}; border-radius: 8px; "
            f"color: {c['text']}; font-size: 13.5px; padding: 9px 12px; }}"
        )
        self.btn_recognize.setStyleSheet(
            f"QPushButton {{ background: {pri_bg}; color: {pri_fg}; border: none; border-radius: 8px; "
            f"font-size: 13px; font-weight: 700; padding: 9px 18px; }}"
        )
        for item in self.findChildren(DiscoverResultItem):
            item.apply_theme()
        for card in self.findChildren(DownloadJobCard):
            card.apply_theme()
        self._switch_subtab(self.sub_stack.currentIndex())

    def _switch_subtab(self, idx: int):
        self.sub_stack.setCurrentIndex(idx)
        c = theme_colors()
        is_l = is_light_mode()
        act_bg = "#1C1C1E" if is_l else "#FFFFFF"
        act_fg = "#FFFFFF" if is_l else "#0E0E10"
        for i, btn in enumerate(self._subtab_btns):
            if i == idx:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {act_bg}; color: {act_fg}; border: none; border-radius: 16px; "
                    f"font-size: 12.5px; font-weight: 700; padding: 0 16px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {c['bg_pill']}; color: {c['text_secondary']}; border: 1px solid {c['border']}; "
                    f"border-radius: 16px; font-size: 12.5px; font-weight: 600; padding: 0 15px; }}"
                    f"QPushButton:hover {{ background: {c['bg_pill_hover']}; color: {c['text']}; }}"
                )
        if idx == 2:
            self._refresh_followed_list()
        if idx != 1 and self._mic_monitor.is_listening():
            self._mic_monitor.stop_listening()

    def _clear_layout(self, layout):
        while layout.count():
            it = layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    # ---------------------------------------------------------
    # Arama & Çalma Listesi Takip
    # ---------------------------------------------------------
    def _search_chip(self, query: str):
        self.input_search.setText(query)
        self._start_search()

    def _start_search(self):
        query = self.input_search.text().strip()
        if not query:
            return
        self.btn_search.setEnabled(False)
        self.btn_download_all.hide()
        self.btn_follow_playlist.hide()
        self._result_items = []
        self._last_collection_meta = {}
        self.lbl_status.setText("Şarkı aranıyor ve çözümleniyor, lütfen bekleyin…")
        self._clear_layout(self.results_layout)

        self._search_worker = SearchWorker(query, self)
        self._search_worker.results_ready.connect(self._on_results_ready)
        self._search_worker.search_failed.connect(self._on_search_failed)
        self._search_worker.start()

    def _on_results_ready(self, payload: dict):
        self.btn_search.setEnabled(True)
        results = payload.get("tracks") or []
        col = payload.get("collection") or {}
        self._last_collection_meta = col

        if not results:
            self.lbl_status.setText("Sonuç bulunamadı.")
            self.btn_download_all.hide()
            self.btn_follow_playlist.hide()
            return

        self.lbl_status.setText(f"{len(results)} şarkı listelendi. Ön dinleyebilir veya kitaplığınıza indirebilirsiniz:")
        self._result_items = []
        for video in results:
            sig = DownloadDeduplicator.compute_signature(video.get("title", ""), video.get("artist", ""))
            is_dl = self.db.is_song_in_library(video.get("title", ""), video.get("artist", ""))
            is_q = self.download_manager.is_signature_queued_or_active(sig)
            item = DiscoverResultItem(video, is_downloaded=is_dl, is_queued=is_q, parent=self.results_container)
            item.play_stream_requested.connect(self._on_play_stream)
            item.pause_stream_requested.connect(self._on_pause_stream_clicked)
            item.download_requested.connect(self._on_download_requested)
            self.results_layout.addWidget(item)
            self._result_items.append((video, item))

        if col.get("followable") and col.get("source_url"):
            already_followed = self.db.is_playlist_followed(col["source_url"])
            self.btn_follow_playlist.setText("✓ Takip Ediliyor" if already_followed else "＋ Takip Et")
            self.btn_follow_playlist.setEnabled(not already_followed)
            self.btn_follow_playlist.show()
        else:
            self.btn_follow_playlist.hide()

        if len(self._result_items) > 1:
            pending = [p for p in self._result_items if not p[1].is_downloaded and not p[1].is_queued]
            if pending:
                self.btn_download_all.setText(f"⬇ Hepsini İndir ({len(pending)} Yeni)")
                self.btn_download_all.setEnabled(True)
            else:
                self.btn_download_all.setText("✓ Tüm Şarkılar Kitaplıkta")
                self.btn_download_all.setEnabled(False)
            self.btn_download_all.show()
        else:
            self.btn_download_all.hide()

    def _on_search_failed(self, error: str):
        self.btn_search.setEnabled(True)
        self.lbl_status.setText(f"Arama sırasında hata oluştu: {error}")

    def _start_download_all(self):
        items = [vd for vd, _ in self._result_items]
        stats = self.download_manager.enqueue_batch(items)
        self._sync_result_cards_from_manager()
        self.lbl_status.setText(
            f"{stats['enqueued']} yeni şarkı indirme kuyruğuna eklendi "
            f"({stats['skipped_library']} zaten kitaplıkta, {stats['skipped_active']} kuyrukta atlandı)."
        )
        self.btn_download_all.setEnabled(False)

    def _on_follow_current_collection(self):
        col = self._last_collection_meta or {}
        if not col.get("followable") or not col.get("source_url"):
            return
        sigs = [
            DownloadDeduplicator.compute_signature(vd.get("title", ""), vd.get("artist", ""))
            for vd, _ in self._result_items
        ]
        sigs = [s for s in sigs if s]
        self.db.upsert_followed_playlist(
            source_url=col["source_url"],
            platform=col.get("platform", "spotify"),
            title=col.get("title", "Çalma Listesi"),
            cover_url=col.get("cover_url", ""),
            signatures=sigs,
            track_count=len(self._result_items),
        )
        self.btn_follow_playlist.setText("✓ Takip Ediliyor")
        self.btn_follow_playlist.setEnabled(False)
        self._refresh_followed_list()
        self.lbl_status.setText(f"'{col.get('title')}' takip edilen listelere kaydedildi.")

    # ---------------------------------------------------------
    # Takip Edilen Listeler & Senkronizasyon
    # ---------------------------------------------------------
    def _refresh_followed_list(self):
        self._clear_layout(self.follow_layout)
        rows = self.db.get_followed_playlists()
        if not rows:
            lbl = QLabel("Henüz takip edilen bir çalma listesi yok. Ara & Keşfet sekmesinden Spotify/YouTube listesi açıp 'Takip Et'e tıklayın.", self.follow_container)
            lbl.setStyleSheet("color: #6B6B73; font-size: 13px; padding: 24px;")
            lbl.setWordWrap(True)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.follow_layout.addWidget(lbl)
            return

        for rec in rows:
            card = QFrame(self.follow_container)
            card.setFixedHeight(68)
            card.setStyleSheet(
                "QFrame { background-color: #141416; border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; }"
            )
            cl = QHBoxLayout(card)
            cl.setContentsMargins(14, 8, 12, 8)
            cl.setSpacing(12)

            info = QVBoxLayout()
            info.setSpacing(2)
            t = QLabel(rec.get("title") or "Liste", card)
            t.setStyleSheet("color: #FFFFFF; font-size: 13.5px; font-weight: 700; background: transparent;")
            info.addWidget(t)
            plat = str(rec.get("platform") or "spotify").upper()
            sub = QLabel(f"{plat}  ·  {rec.get('track_count', 0)} parça  ·  Son kontrol: {str(rec.get('last_synced') or '')[:16]}", card)
            sub.setStyleSheet("color: #A1A1AA; font-size: 11.5px; background: transparent;")
            info.addWidget(sub)
            cl.addLayout(info, stretch=1)

            btn_sync = QPushButton("Güncelle", card)
            btn_sync.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_sync.setStyleSheet(
                "QPushButton { background: #FFFFFF; color: #0E0E10; border: none; border-radius: 7px; "
                "font-size: 12px; font-weight: 700; padding: 6px 14px; }"
                "QPushButton:hover { background: #F5F5F7; }"
            )
            btn_sync.clicked.connect(lambda _, r=rec, b=btn_sync: self._sync_followed_playlist(r, b))
            cl.addWidget(btn_sync)

            btn_unfollow = QPushButton("Bırak", card)
            btn_unfollow.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_unfollow.setStyleSheet(
                "QPushButton { background: rgba(255,77,94,0.14); color: #FF8A94; border: 1px solid rgba(255,77,94,0.28); "
                "border-radius: 7px; font-size: 12px; font-weight: 600; padding: 6px 12px; }"
            )
            btn_unfollow.clicked.connect(lambda _, fid=rec["id"]: (self.db.remove_followed_playlist(fid), self._refresh_followed_list()))
            cl.addWidget(btn_unfollow)
            self.follow_layout.addWidget(card)

    def _sync_followed_playlist(self, rec: Dict[str, Any], btn: QPushButton):
        btn.setEnabled(False)
        btn.setText("Kontrol ediliyor…")
        self._sync_worker = PlaylistSyncWorker(rec, self)
        self._sync_worker.sync_ready.connect(lambda r, all_tr, new_tr, b=btn: self._on_playlist_synced(r, all_tr, new_tr, b))
        self._sync_worker.sync_failed.connect(lambda err, b=btn: (b.setEnabled(True), b.setText("Güncelle"), self.lbl_follow_info.setText(f"Güncelleme hatası: {err}")))
        self._sync_worker.start()

    def _on_playlist_synced(self, rec: Dict[str, Any], all_tracks: list, new_tracks: list, btn: QPushButton):
        btn.setEnabled(True)
        btn.setText("Güncelle")
        all_sigs = [
            DownloadDeduplicator.compute_signature(t.get("title", ""), t.get("artist", ""))
            for t in all_tracks
        ]
        all_sigs = [s for s in all_sigs if s]
        self.db.upsert_followed_playlist(
            source_url=rec["source_url"],
            platform=rec.get("platform", "spotify"),
            title=rec.get("title", "Liste"),
            cover_url=rec.get("cover_url", ""),
            signatures=all_sigs,
            track_count=len(all_tracks),
        )
        if new_tracks:
            stats = self.download_manager.enqueue_batch(new_tracks)
            self.lbl_follow_info.setText(
                f"'{rec.get('title')}' güncellendi: {stats['enqueued']} yeni şarkı indirilmeye başlandı!"
            )
            self._switch_subtab(3)
        else:
            self.lbl_follow_info.setText(f"'{rec.get('title')}' güncel — yeni eklenen şarkı yok.")
        self._refresh_followed_list()

    # ---------------------------------------------------------
    # 4-Motorlu Şarkı Tanıma ("Bu Şarkı Ne?")
    # ---------------------------------------------------------
    def _toggle_mic_listen(self):
        if self._mic_monitor.is_listening():
            self._mic_monitor.stop_listening()
        else:
            self._mic_monitor.start_listening()

    def _on_mic_levels(self, levels: List[float]):
        self.mic_wave.set_levels(levels)

    def _on_mic_status(self, listening: bool, msg: str):
        self.mic_wave.set_active(listening)
        self.btn_mic_listen.setText("  Dinlemeyi Durdur" if listening else "  Mikrofonla Dinle")
        self.lbl_rec_status.setText(msg)

    def _start_recognition(self):
        q = self.input_recognize.text().strip()
        if len(q) < 2:
            self.lbl_rec_status.setText("Lütfen en az birkaç kelime söz veya şarkı ipucu girin.")
            return
        self.btn_recognize.setEnabled(False)
        self.lbl_rec_status.setText("Genius, YouTube Lyrics, LRCLIB ve iTunes paralel taranıyor…")
        self._clear_layout(self.rec_layout)
        self._rec_items = []

        self._rec_worker = SongRecognitionWorker(q, self)
        self._rec_worker.results_ready.connect(self._on_recognition_ready)
        self._rec_worker.failed.connect(self._on_recognition_failed)
        self._rec_worker.start()

    def _on_recognition_ready(self, matches: List[Dict[str, Any]]):
        self.btn_recognize.setEnabled(True)
        if not matches:
            self.lbl_rec_status.setText("Eşleşme bulunamadı. Farklı bir nakarat cümlesi deneyin.")
            return
        self.lbl_rec_status.setText(f"4 motorda {len(matches)} olası şarkı eşleşmesi bulundu:")
        for vd in matches:
            sig = DownloadDeduplicator.compute_signature(vd.get("title", ""), vd.get("artist", ""))
            is_dl = self.db.is_song_in_library(vd.get("title", ""), vd.get("artist", ""))
            is_q = self.download_manager.is_signature_queued_or_active(sig)
            item = DiscoverResultItem(vd, is_downloaded=is_dl, is_queued=is_q, parent=self.rec_container)
            item.play_stream_requested.connect(self._on_play_stream)
            item.pause_stream_requested.connect(self._on_pause_stream_clicked)
            item.download_requested.connect(self._on_download_requested)
            self.rec_layout.addWidget(item)
            self._rec_items.append((vd, item))

    def _on_recognition_failed(self, err: str):
        self.btn_recognize.setEnabled(True)
        self.lbl_rec_status.setText(f"Tanıma hatası: {err}")

    # ---------------------------------------------------------
    # Ön Dinleme (YouTube + iTunes 30sn AAC Fallback) & Duraklat Senkronu
    # ---------------------------------------------------------
    def _on_play_stream(self, video_data: dict):
        self.lbl_status.setText(f"'{video_data.get('title')}' ses akışı alınıyor…")
        sig = DownloadDeduplicator.compute_signature(video_data.get("title", ""), video_data.get("artist", ""))
        self._active_preview_sig = sig
        self._sync_preview_playing_state(True)

        worker = StreamResolverWorker(video_data, self)
        worker.resolved.connect(lambda url, vd: (
            self.lbl_status.setText(
                f"Ön izleme (iTunes 30 sn AAC): {vd.get('title')}"
                if vd.get("is_itunes_preview")
                else f"Çevrim içi çalınıyor: {vd.get('title')}"
            ),
            self.play_online_stream.emit(url, vd)
        ))
        worker.failed.connect(lambda err: (
            self._sync_preview_playing_state(False),
            self.lbl_status.setText(f"Ses akışı başlatılamadı: {err}")
        ))
        self._stream_workers.append(worker)
        worker.start()

    def _on_pause_stream_clicked(self):
        self._sync_preview_playing_state(False)
        self.pause_online_stream.emit()

    def sync_external_playback_state(self, is_playing: bool):
        if not is_playing:
            self._sync_preview_playing_state(False)
        elif self._active_preview_sig:
            self._sync_preview_playing_state(True)

    def _sync_preview_playing_state(self, is_playing: bool):
        for _, item in self._result_items + self._rec_items:
            match = bool(is_playing and self._active_preview_sig and item.signature == self._active_preview_sig)
            item.set_preview_playing(match)

    # ---------------------------------------------------------
    # İndirme Kuyruğu, İptal & Kart Silme
    # ---------------------------------------------------------
    def _on_download_requested(self, video_data: dict, widget: DiscoverResultItem):
        code, _ = self.download_manager.enqueue(video_data)
        if code == "already_in_library":
            widget.set_download_finished()
            self.lbl_status.setText("Bu şarkı zaten kitaplığınızda mevcut.")
        elif code == "already_active":
            widget.set_downloading(5.0)
            self.lbl_status.setText("Bu şarkı zaten indirme kuyruğunda.")
        else:
            widget.set_downloading(2.0)

    def _sync_result_cards_from_manager(self):
        for vd, w in self._result_items + self._rec_items:
            sig = DownloadDeduplicator.compute_signature(vd.get("title", ""), vd.get("artist", ""))
            if self.db.is_song_in_library(vd.get("title", ""), vd.get("artist", "")):
                w.set_download_finished()
            elif self.download_manager.is_signature_queued_or_active(sig):
                w.set_downloading(4.0)
            else:
                w.set_download_cancelled_or_failed()

    def _on_dm_job_added(self, rec: Dict[str, Any]):
        card = DownloadJobCard(rec, self.downloads_container)
        card.cancel_requested.connect(self.download_manager.cancel_job)
        card.delete_requested.connect(self.download_manager.remove_job)
        self.downloads_layout.insertWidget(0, card)
        self._job_cards[rec["job_id"]] = card

    def _on_dm_job_progress(self, job_id: str, pct: float):
        card = self._job_cards.get(job_id)
        rec = self.download_manager._jobs.get(job_id)
        if card and rec:
            card.sync_status(rec)
        sig = rec.get("signature") if rec else ""
        if sig:
            for _, w in self._result_items + self._rec_items:
                if w.signature == sig:
                    w.set_downloading(pct)

    def _on_dm_job_completed(self, job_id: str, meta: dict):
        card = self._job_cards.get(job_id)
        rec = self.download_manager._jobs.get(job_id)
        if card and rec:
            card.sync_status(rec)
        sig = meta.get("signature") or (rec.get("signature") if rec else "")
        for _, w in self._result_items + self._rec_items:
            if w.signature == sig:
                w.set_download_finished()
        self.song_downloaded.emit(meta)

    def _on_dm_job_failed(self, job_id: str, err: str):
        card = self._job_cards.get(job_id)
        rec = self.download_manager._jobs.get(job_id)
        if card and rec:
            card.sync_status(rec)
        sig = rec.get("signature") if rec else ""
        for _, w in self._result_items + self._rec_items:
            if w.signature == sig:
                w.set_download_cancelled_or_failed()

    def _on_dm_job_cancelled(self, job_id: str):
        card = self._job_cards.get(job_id)
        rec = self.download_manager._jobs.get(job_id)
        if card and rec:
            card.sync_status(rec)
        sig = rec.get("signature") if rec else ""
        for _, w in self._result_items + self._rec_items:
            if w.signature == sig:
                w.set_download_cancelled_or_failed()

    def _on_dm_job_removed(self, job_id: str):
        card = self._job_cards.pop(job_id, None)
        if card is not None:
            card.hide()
            card.setParent(None)
            card.deleteLater()

    def _on_clear_finished_clicked(self):
        self.download_manager.clear_finished_jobs()
        self._refresh_downloads_toolbar()

    def _on_clear_all_dl_clicked(self):
        self.download_manager.clear_all_jobs()
        self._sync_result_cards_from_manager()
        self._refresh_downloads_toolbar()

    def _refresh_downloads_toolbar(self):
        jobs = self.download_manager.get_jobs()
        active_cnt = sum(1 for j in jobs if j.get("status") in ("queued", "downloading"))
        done_cnt = sum(1 for j in jobs if j.get("status") in ("completed", "cancelled", "failed"))

        if len(self._subtab_btns) >= 4:
            self._subtab_btns[3].setText(f"İndirilenler ({active_cnt})" if active_cnt > 0 else "İndirilenler")

        if not jobs:
            self.lbl_dl_summary.setText("İndirme kuyruğu boş.")
            self.btn_clear_finished.hide()
            self.btn_clear_all_dl.hide()
        else:
            self.lbl_dl_summary.setText(f"{active_cnt} aktif  ·  {done_cnt} biten / iptal edilen")
            self.btn_clear_finished.setVisible(done_cnt > 0)
            self.btn_clear_all_dl.setVisible(True)
