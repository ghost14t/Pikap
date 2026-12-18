"""
Pikap - Windows System Media Transport Controls (SMTC) Entegrasyonu
Kilit ekranı (Win+L), klavye multimedya tuşları, ses paneli ve Bluetooth kulaklık kontrollerini yönetir.
"""

import sys
import os
import ctypes
from pathlib import Path
from typing import Optional, Dict, Any

from PySide6.QtCore import QObject, Signal

# Sadece Windows'ta çalışır
IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    try:
        # Windows AppUserModelID ayarla ("python.exe" yerine "Pikap" görünsün)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.pikap.player")
    except Exception:
        pass


class WindowsMediaManager(QObject):
    """Windows SMTC (System Media Transport Controls) Yöneticisi."""

    # UI thread'ine aktarılacak sinyaller
    play_requested = Signal()
    pause_requested = Signal()
    toggle_play_pause_requested = Signal()
    next_requested = Signal()
    previous_requested = Signal()
    stop_requested = Signal()
    seek_requested = Signal(int)  # ms cinsinden

    def __init__(self, parent=None):
        super().__init__(parent)
        self._is_available = False
        self._player = None
        self._smtc = None
        self._token_button = None
        self._token_seek = None
        self._enabled = True

        if IS_WINDOWS:
            self._init_smtc()

    @property
    def is_available(self) -> bool:
        return self._is_available

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        if self._smtc:
            try:
                self._smtc.is_enabled = enabled
            except Exception:
                pass

    def _init_smtc(self):
        try:
            import winrt.windows.media.playback as wmp
            import winrt.windows.media as wm

            self._player = wmp.MediaPlayer()
            # Kendi ses motorumuz (Qt) olduğu için dahili ses komutlarını devre dışı bırak
            self._player.command_manager.is_enabled = False

            self._smtc = self._player.system_media_transport_controls
            self._smtc.is_enabled = True
            self._smtc.is_play_enabled = True
            self._smtc.is_pause_enabled = True
            self._smtc.is_next_enabled = True
            self._smtc.is_previous_enabled = True
            self._smtc.is_stop_enabled = True

            # Olay dinleyicileri
            self._token_button = self._smtc.add_button_pressed(self._on_button_pressed)
            self._token_seek = self._smtc.add_playback_position_change_requested(self._on_position_change_requested)

            self._is_available = True
        except Exception:
            self._is_available = False

    def _on_button_pressed(self, sender, args):
        """Windows SMTC buton olayları (arka plan thread'inde çağrılır)."""
        if not self._enabled:
            return

        try:
            import winrt.windows.media as wm
            btn = args.button
            if btn == wm.SystemMediaTransportControlsButton.PLAY:
                self.play_requested.emit()
            elif btn == wm.SystemMediaTransportControlsButton.PAUSE:
                self.pause_requested.emit()
            elif btn == wm.SystemMediaTransportControlsButton.NEXT:
                self.next_requested.emit()
            elif btn == wm.SystemMediaTransportControlsButton.PREVIOUS:
                self.previous_requested.emit()
            elif btn == wm.SystemMediaTransportControlsButton.STOP:
                self.stop_requested.emit()
        except Exception:
            pass

    def _on_position_change_requested(self, sender, args):
        """Kilit ekranında veya ses panelinde sarma yapıldığında."""
        if not self._enabled:
            return

        try:
            offset_seconds = args.requested_offset.total_seconds()
            self.seek_requested.emit(int(offset_seconds * 1000))
        except Exception:
            pass

    def update_metadata(self, song: Dict[str, Any]):
        """Şarkı bilgisi değiştiğinde SMTC kartını günceller."""
        if not self._is_available or not self._smtc or not self._enabled:
            return

        try:
            import winrt.windows.media as wm
            import winrt.windows.foundation as wf
            import winrt.windows.storage.streams as wss

            du = self._smtc.display_updater
            du.type = wm.MediaPlaybackType.MUSIC

            mp = du.music_properties
            title = song.get("title", "") or "Pikap"
            artist = song.get("artist", "") or ""
            album = song.get("album", "") or ""

            mp.title = title
            mp.artist = artist
            mp.album_title = album
            mp.album_artist = artist

            # Kapak resmi
            cover_path = song.get("cover_path")
            if cover_path and Path(cover_path).exists():
                try:
                    uri = wf.Uri(Path(cover_path).resolve().as_uri())
                    du.thumbnail = wss.RandomAccessStreamReference.create_from_uri(uri)
                except Exception:
                    du.thumbnail = None
            else:
                du.thumbnail = None

            du.update()
        except Exception:
            pass

    def update_playback_state(self, is_playing: bool):
        """Oynatma durumunu (Çalıyor / Duraklatıldı) günceller."""
        if not self._is_available or not self._smtc:
            return

        try:
            import winrt.windows.media as wm
            if is_playing:
                self._smtc.playback_status = wm.MediaPlaybackStatus.PLAYING
            else:
                self._smtc.playback_status = wm.MediaPlaybackStatus.PAUSED
        except Exception:
            pass

    def update_timeline(self, position_ms: int, duration_ms: int):
        """İlerleme çubuğunu günceller."""
        if not self._is_available or not self._smtc:
            return

        try:
            import winrt.windows.media as wm
            import datetime

            tl = wm.SystemMediaTransportControlsTimelineProperties()
            pos_sec = max(0, position_ms / 1000.0)
            dur_sec = max(pos_sec, duration_ms / 1000.0)

            tl.start_time = datetime.timedelta(seconds=0)
            tl.end_time = datetime.timedelta(seconds=dur_sec)
            tl.position = datetime.timedelta(seconds=pos_sec)
            tl.min_seek_time = datetime.timedelta(seconds=0)
            tl.max_seek_time = datetime.timedelta(seconds=dur_sec)

            self._smtc.update_timeline_properties(tl)
        except Exception:
            pass
