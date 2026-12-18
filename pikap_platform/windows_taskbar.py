"""
Pikap - Windows Görev Çubuğu Küçük Önizleme Kontrolleri & İlerleme Çubuğu (ITaskbarList3)
Görev çubuğundaki Pikap simgesinin üzerine gelindiğinde açılan küçük önizlemeye
Önceki / Oynat-Duraklat / Sonraki butonları ve simge üzerine canlı şarkı ilerleme durumu ekler.
"""

import sys
import ctypes
from ctypes import wintypes
from typing import Optional

from PySide6.QtCore import Qt, QObject, Signal, QAbstractNativeEventFilter
from PySide6.QtGui import QImage, QPainter, QColor, QBrush
from PySide6.QtWidgets import QApplication

from ui.icons import IconRenderer

# ITaskbarList3 Sabitleri
TBPF_NOPROGRESS = 0x0
TBPF_INDETERMINATE = 0x1
TBPF_NORMAL = 0x2
TBPF_ERROR = 0x4
TBPF_PAUSED = 0x8

THB_ICON = 0x2
THB_TOOLTIP = 0x4
THB_FLAGS = 0x8
THBF_ENABLED = 0x0

THBN_CLICKED = 0x1800
WM_COMMAND = 0x0111

BTN_ID_PREV = 1001
BTN_ID_PLAY = 1002
BTN_ID_NEXT = 1003


if sys.platform == "win32":
    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class ICONINFO(ctypes.Structure):
        _fields_ = [
            ("fIcon", wintypes.BOOL),
            ("xHotspot", wintypes.DWORD),
            ("yHotspot", wintypes.DWORD),
            ("hbmMask", wintypes.HBITMAP),
            ("hbmColor", wintypes.HBITMAP),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class THUMBBUTTON(ctypes.Structure):
        _pack_ = 8
        _fields_ = [
            ("dwMask", wintypes.DWORD),
            ("iId", wintypes.UINT),
            ("iBitmap", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 260),
            ("dwFlags", wintypes.DWORD),
        ]

    CLSID_TaskbarList = GUID(
        0x56FDF344, 0xFD6D, 0x11D0,
        (ctypes.c_ubyte * 8)(0x95, 0x8A, 0x00, 0x60, 0x97, 0xC9, 0xA0, 0x90)
    )
    IID_ITaskbarList3 = GUID(
        0xEA1AFB91, 0x9E28, 0x4B86,
        (ctypes.c_ubyte * 8)(0x90, 0xE9, 0x9E, 0x9F, 0x8A, 0x5E, 0xEF, 0xAF)
    )


def _qimage_to_hicon(icon_name: str, size: int = 24) -> Optional[int]:
    """IconRenderer vektör ikonunu 32-bit ARGB Win32 HICON nesnesine dönüştürür."""
    if sys.platform != "win32":
        return None
    try:
        canvas = QImage(size, size, QImage.Format.Format_ARGB32)
        canvas.fill(0x00000000)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(24, 24, 29, 220)))
        p.drawEllipse(1, 1, size - 2, size - 2)
        pix = IconRenderer.get_pixmap(icon_name, size - 10, "#FFFFFF")
        p.drawPixmap(5, 5, pix)
        p.end()

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = size
        bmi.biHeight = -size  # Top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        bits_ptr = ctypes.c_void_p()
        hdc = ctypes.windll.user32.GetDC(0)
        hbm_color = ctypes.windll.gdi32.CreateDIBSection(
            hdc, ctypes.byref(bmi), 0, ctypes.byref(bits_ptr), None, 0
        )
        ctypes.windll.user32.ReleaseDC(0, hdc)
        if not hbm_color or not bits_ptr.value:
            return None

        raw_bytes = bytes(canvas.bits())[: size * size * 4]
        ctypes.memmove(bits_ptr.value, raw_bytes, len(raw_bytes))

        hbm_mask = ctypes.windll.gdi32.CreateBitmap(size, size, 1, 1, None)
        ii = ICONINFO(True, 0, 0, hbm_mask, hbm_color)
        hicon = ctypes.windll.user32.CreateIconIndirect(ctypes.byref(ii))

        ctypes.windll.gdi32.DeleteObject(hbm_color)
        ctypes.windll.gdi32.DeleteObject(hbm_mask)
        return int(hicon) if hicon else None
    except Exception:
        return None


class _WinTaskbarEventFilter(QAbstractNativeEventFilter):
    def __init__(self, controller: "WindowsTaskbarController"):
        super().__init__()
        self._ctrl = controller

    def nativeEventFilter(self, eventType, message):
        if sys.platform != "win32" or not message:
            return False, 0
        try:
            msg = wintypes.MSG.from_address(int(message))
            if self._ctrl._hwnd and int(msg.hwnd) == self._ctrl._hwnd:
                if self._ctrl._msg_taskbar_created and msg.message == self._ctrl._msg_taskbar_created:
                    self._ctrl._buttons_added = False
                    self._ctrl.ensure_initialized()
                elif msg.message == WM_COMMAND:
                    wparam = int(msg.wParam)
                    hi = (wparam >> 16) & 0xFFFF
                    lo = wparam & 0xFFFF
                    if hi == THBN_CLICKED:
                        if lo == BTN_ID_PREV:
                            self._ctrl.prev_clicked.emit()
                            return True, 0
                        elif lo == BTN_ID_PLAY:
                            self._ctrl.play_pause_clicked.emit()
                            return True, 0
                        elif lo == BTN_ID_NEXT:
                            self._ctrl.next_clicked.emit()
                            return True, 0
        except Exception:
            pass
        return False, 0


class WindowsTaskbarController(QObject):
    """Windows 10/11 Görev Çubuğu Küçük Önizleme Butonları ve İlerleme Durumu Yöneticisi."""

    prev_clicked = Signal()
    play_pause_clicked = Signal()
    next_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hwnd: int = 0
        self._tbl_ptr = ctypes.c_void_p()
        self._vtable = None
        self._buttons_added: bool = False
        self._is_playing: bool = False
        self._msg_taskbar_created: int = 0

        self._hicon_prev: Optional[int] = None
        self._hicon_play: Optional[int] = None
        self._hicon_pause: Optional[int] = None
        self._hicon_next: Optional[int] = None
        self._native_filter: Optional[_WinTaskbarEventFilter] = None

        if sys.platform == "win32":
            try:
                self._msg_taskbar_created = int(
                    ctypes.windll.user32.RegisterWindowMessageW("TaskbarButtonCreated")
                )
            except Exception:
                self._msg_taskbar_created = 0

    def attach_window(self, hwnd: int):
        if sys.platform != "win32" or not hwnd:
            return
        self._hwnd = int(hwnd)
        if self._native_filter is None:
            app = QApplication.instance()
            if app is not None:
                self._native_filter = _WinTaskbarEventFilter(self)
                app.installNativeEventFilter(self._native_filter)
        self.ensure_initialized()

    def _init_com_interface(self) -> bool:
        if self._tbl_ptr.value and self._vtable is not None:
            return True
        try:
            ctypes.windll.ole32.CoInitialize(None)
            CLSCTX_INPROC_SERVER = 0x1
            hr = ctypes.windll.ole32.CoCreateInstance(
                ctypes.byref(CLSID_TaskbarList),
                None,
                CLSCTX_INPROC_SERVER,
                ctypes.byref(IID_ITaskbarList3),
                ctypes.byref(self._tbl_ptr),
            )
            if hr != 0 or not self._tbl_ptr.value:
                return False

            vtbl_addr = ctypes.cast(self._tbl_ptr, ctypes.POINTER(ctypes.c_void_p))[0]
            self._vtable = ctypes.cast(vtbl_addr, ctypes.POINTER(ctypes.c_void_p * 21)).contents

            hr_init_fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(self._vtable[3])
            if hr_init_fn(self._tbl_ptr) != 0:
                return False
            return True
        except Exception:
            return False

    def ensure_initialized(self):
        if sys.platform != "win32" or not self._hwnd:
            return
        if not self._init_com_interface():
            return
        if self._hicon_prev is None:
            self._hicon_prev = _qimage_to_hicon("prev", 24)
            self._hicon_play = _qimage_to_hicon("play", 24)
            self._hicon_pause = _qimage_to_hicon("pause", 24)
            self._hicon_next = _qimage_to_hicon("next", 24)

        if not self._buttons_added:
            self._add_or_update_buttons(add=True)

    def _add_or_update_buttons(self, add: bool = False):
        if sys.platform != "win32" or not self._hwnd or not self._tbl_ptr.value or self._vtable is None:
            return
        try:
            from i18n import get_language
            is_en = (get_language() == "en")
            arr = (THUMBBUTTON * 3)()

            mask = THB_ICON | THB_TOOLTIP | THB_FLAGS
            arr[0].dwMask = mask
            arr[0].iId = BTN_ID_PREV
            arr[0].hIcon = self._hicon_prev or 0
            arr[0].szTip = "Previous" if is_en else "Önceki"
            arr[0].dwFlags = THBF_ENABLED

            arr[1].dwMask = mask
            arr[1].iId = BTN_ID_PLAY
            arr[1].hIcon = (self._hicon_pause if self._is_playing else self._hicon_play) or 0
            arr[1].szTip = (
                ("Pause" if is_en else "Duraklat")
                if self._is_playing
                else ("Play" if is_en else "Oynat")
            )
            arr[1].dwFlags = THBF_ENABLED

            arr[2].dwMask = mask
            arr[2].iId = BTN_ID_NEXT
            arr[2].hIcon = self._hicon_next or 0
            arr[2].szTip = "Next" if is_en else "Sonraki"
            arr[2].dwFlags = THBF_ENABLED

            vt_idx = 15 if add else 16  # 15: ThumbBarAddButtons, 16: ThumbBarUpdateButtons
            fn = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.HWND, wintypes.UINT, ctypes.POINTER(THUMBBUTTON)
            )(self._vtable[vt_idx])
            hr = fn(self._tbl_ptr, self._hwnd, 3, arr)
            if add and hr == 0:
                self._buttons_added = True
        except Exception:
            pass

    def update_playback_state(self, is_playing: bool):
        self._is_playing = bool(is_playing)
        if not self._buttons_added:
            self.ensure_initialized()
        else:
            self._add_or_update_buttons(add=False)
        self._set_progress_state(TBPF_NORMAL if self._is_playing else TBPF_PAUSED)

    def update_progress(self, current_ms: int, total_ms: int):
        if sys.platform != "win32" or not self._hwnd or not self._tbl_ptr.value or self._vtable is None:
            return
        if total_ms <= 0:
            self._set_progress_state(TBPF_NOPROGRESS)
            return
        try:
            fn_val = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.HWND, ctypes.c_ulonglong, ctypes.c_ulonglong
            )(self._vtable[9])
            fn_val(self._tbl_ptr, self._hwnd, max(0, int(current_ms)), max(1, int(total_ms)))
            self._set_progress_state(TBPF_NORMAL if self._is_playing else TBPF_PAUSED)
        except Exception:
            pass

    def clear_progress(self):
        self._set_progress_state(TBPF_NOPROGRESS)

    def _set_progress_state(self, flags: int):
        if sys.platform != "win32" or not self._hwnd or not self._tbl_ptr.value or self._vtable is None:
            return
        try:
            fn_state = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, wintypes.HWND, ctypes.c_int
            )(self._vtable[10])
            fn_state(self._tbl_ptr, self._hwnd, int(flags))
        except Exception:
            pass
