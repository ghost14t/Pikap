"""
Pikap - Windows Global Multimedya Tuşları ve SMTC Dinleyicisi
Win+L (Kilit ekranı), arka plan ve tüm pencereler üzerinde klavye medya tuşlarını
(Oynat/Durdur, Sonraki Parça, Önceki Parça) yakalar.
"""

import sys
import ctypes
from ctypes import wintypes
from PySide6.QtCore import QObject, Signal, QAbstractNativeEventFilter
from PySide6.QtWidgets import QApplication

# Windows Sabitleri
WM_HOTKEY = 0x0312
WM_APPCOMMAND = 0x0319

VK_MEDIA_NEXT_TRACK = 0xB0  # 176
VK_MEDIA_PREV_TRACK = 0xB1  # 177
VK_MEDIA_STOP = 0xB2        # 178
VK_MEDIA_PLAY_PAUSE = 0xB3  # 179

APPCOMMAND_MEDIA_NEXTTRACK = 11
APPCOMMAND_MEDIA_PREVIOUSTRACK = 12
APPCOMMAND_MEDIA_STOP = 13
APPCOMMAND_MEDIA_PLAY_PAUSE = 14
APPCOMMAND_MEDIA_PLAY = 46
APPCOMMAND_MEDIA_PAUSE = 47

MOD_NOREPEAT = 0x4000

HOTKEY_ID_PLAY_PAUSE = 9001
HOTKEY_ID_NEXT = 9002
HOTKEY_ID_PREV = 9003


class MediaKeyEventFilter(QAbstractNativeEventFilter):
    """Windows native pencerelerinden gelen medya mesajlarını süzer."""

    def __init__(self, callback_play_pause, callback_next, callback_prev):
        super().__init__()
        self.callback_play_pause = callback_play_pause
        self.callback_next = callback_next
        self.callback_prev = callback_prev

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG" or event_type == "windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))

            # 1. WM_HOTKEY
            if msg.message == WM_HOTKEY:
                hk_id = msg.wParam
                if hk_id == HOTKEY_ID_PLAY_PAUSE:
                    self.callback_play_pause()
                    return True, 0
                elif hk_id == HOTKEY_ID_NEXT:
                    self.callback_next()
                    return True, 0
                elif hk_id == HOTKEY_ID_PREV:
                    self.callback_prev()
                    return True, 0

            # 2. WM_APPCOMMAND (Klavyeler, kulaklıklar ve Windows Media kontrolleri)
            elif msg.message == WM_APPCOMMAND:
                # lParam üst 16 bitinde komut kodu bulunur
                cmd = (msg.lParam >> 16) & 0x7FFF
                if cmd in (APPCOMMAND_MEDIA_PLAY_PAUSE, APPCOMMAND_MEDIA_PLAY, APPCOMMAND_MEDIA_PAUSE):
                    self.callback_play_pause()
                    return True, 1
                elif cmd == APPCOMMAND_MEDIA_NEXTTRACK:
                    self.callback_next()
                    return True, 1
                elif cmd == APPCOMMAND_MEDIA_PREVIOUSTRACK:
                    self.callback_prev()
                    return True, 1

        return False, 0


class GlobalMediaKeyManager(QObject):
    """Masaüstü, kilit ekranı ve arka planda çalışan medya kontrolleri."""

    play_pause_triggered = Signal()
    next_triggered = Signal()
    prev_triggered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._filter = None
        self._registered = False

    def start(self):
        """Global medya tuşlarını kaydeder ve dinlemeye başlar."""
        user32 = ctypes.windll.user32

        # Hotkey'leri kaydet (fail olsa bile WM_APPCOMMAND çalışır)
        try:
            user32.RegisterHotKey(None, HOTKEY_ID_PLAY_PAUSE, MOD_NOREPEAT, VK_MEDIA_PLAY_PAUSE)
            user32.RegisterHotKey(None, HOTKEY_ID_NEXT, MOD_NOREPEAT, VK_MEDIA_NEXT_TRACK)
            user32.RegisterHotKey(None, HOTKEY_ID_PREV, MOD_NOREPEAT, VK_MEDIA_PREV_TRACK)
            self._registered = True
        except Exception:
            pass

        self._filter = MediaKeyEventFilter(
            self.play_pause_triggered.emit,
            self.next_triggered.emit,
            self.prev_triggered.emit
        )
        app = QApplication.instance()
        if app:
            app.installNativeEventFilter(self._filter)

    def stop(self):
        """Kayıtları temizler."""
        if self._registered:
            user32 = ctypes.windll.user32
            try:
                user32.UnregisterHotKey(None, HOTKEY_ID_PLAY_PAUSE)
                user32.UnregisterHotKey(None, HOTKEY_ID_NEXT)
                user32.UnregisterHotKey(None, HOTKEY_ID_PREV)
            except Exception:
                pass
            self._registered = False

        app = QApplication.instance()
        if app and self._filter:
            app.removeNativeEventFilter(self._filter)
