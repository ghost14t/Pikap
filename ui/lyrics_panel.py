"""
Pikap - Apple Music Sing Tarzı Gelişmiş Senkronize Şarkı Sözleri Paneli
Smooth animasyonlu kaydırma, aktif satır zoom efekti, ±0.5 sn zaman kaydırma (offset)
ve canlı satır-satır LRC zaman damgalama stüdyosu (Live LRC Sync).
"""

import os
from pathlib import Path
from typing import List, Tuple, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea,
    QPushButton, QFrame, QSizePolicy, QApplication
)
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtCore import Qt, Signal, QTimer, QPoint

from ui.icons import IconRenderer
from ui.theme import is_light_mode, colors as theme_colors
from tagger import get_track_lyrics


def _format_lrc_ts(ms: int) -> str:
    ms = max(0, int(ms))
    total_cs = ms // 10
    cs = total_cs % 100
    total_sec = total_cs // 100
    sec = total_sec % 60
    mins = total_sec // 60
    return f"[{mins:02d}:{sec:02d}.{cs:02d}]"


class LyricLine(QLabel):
    """Tek bir şarkı sözü satırı - tıklanabilir, vurgulanabilir."""
    clicked = Signal(int)

    def __init__(self, text: str, timestamp_ms: int = -1, parent=None):
        super().__init__(text, parent)
        self.raw_text = text
        self.timestamp_ms = timestamp_ms
        self._is_active = False
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if timestamp_ms >= 0
            else Qt.CursorShape.ArrowCursor
        )
        self._apply_inactive_style()

    def _apply_inactive_style(self):
        self.setStyleSheet(
            "QLabel { color: rgba(255, 255, 255, 0.45); font-size: 14.5px; font-weight: 500; "
            "padding: 5px 12px; background: transparent; border-left: 4px solid transparent; border-radius: 6px; } "
            "QLabel:hover { color: rgba(255, 255, 255, 0.80); background: rgba(255, 255, 255, 0.04); }"
        )

    def _apply_active_style(self, accent_hex: str):
        self.setStyleSheet(
            f"QLabel {{ color: #FFFFFF; font-size: 18.5px; font-weight: 800; "
            f"background: rgba(255, 255, 255, 0.09); border-left: 4px solid {accent_hex}; "
            f"border-radius: 8px; padding: 7px 12px; }}"
        )

    def set_sync_target_style(self, accent_hex: str):
        self.setStyleSheet(
            f"QLabel {{ color: #FFFFFF; font-size: 15.5px; font-weight: 700; "
            f"background: rgba(255, 255, 255, 0.07); border: 1px dashed {accent_hex}; "
            f"border-radius: 8px; padding: 6px 12px; }}"
        )

    def set_active(self, active: bool, accent_hex: str = "#FF4D5E"):
        self._is_active = active
        if active:
            self._apply_active_style(accent_hex)
        else:
            self._apply_inactive_style()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.timestamp_ms >= 0:
            self.clicked.emit(self.timestamp_ms)
        super().mousePressEvent(event)


# Geriye dönük uyumluluk (NowPlayingSheet ve diğer bileşenler için)
ClickableLyricLabel = LyricLine


class LyricsPanel(QWidget):
    """Apple Music Sing tarzı smooth senkronize şarkı sözleri + Offset & Canlı LRC Eşleme paneli."""

    close_requested = Signal()
    seek_requested = Signal(int)
    lyrics_saved = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(320)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "LyricsPanel { background-color: #141416; "
            "border-left: 1px solid rgba(255,255,255,0.08); }"
        )

        self._drawer_body = QWidget(self)
        self._drawer_body.setFixedWidth(320)
        self._drawer_body.setStyleSheet("background: transparent;")

        self._current_file_path: str = ""
        self._last_pos_ms: int = 0
        self._session_offset_ms: int = 0
        self._is_synced: bool = False
        self._lyrics_data: list = []
        self._active_index: int = -1
        self._line_widgets: List[LyricLine] = []
        self._accent_color = QColor("#FF4D5E")

        # Canlı LRC Zamanlama (Sync Studio) durumu
        self._sync_mode: bool = False
        self._sync_cursor_idx: int = 0
        self._sync_plain_lines: List[str] = []
        self._sync_stamped: List[Tuple[int, str]] = []

        # Smooth scroll timer
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(16)
        self._scroll_timer.timeout.connect(self._do_smooth_scroll)
        self._scroll_target = 0
        self._scroll_current = 0.0

        self._build_ui()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "_drawer_body"):
            self._drawer_body.setGeometry(0, 0, 320, self.height())

    def _build_ui(self):
        root = QVBoxLayout(self._drawer_body)
        root.setContentsMargins(16, 18, 16, 14)
        root.setSpacing(10)

        # 1. Başlık satırı
        top_row = QHBoxLayout()
        self.title_lbl = QLabel("Şarkı Sözleri", self._drawer_body)
        self.title_lbl.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #FFFFFF; background: transparent;"
        )
        top_row.addWidget(self.title_lbl)
        top_row.addStretch()

        self.btn_paste = QPushButton("Yapıştır", self._drawer_body)
        self.btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste.setFixedHeight(24)
        self.btn_paste.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.06); color: #A1A1AA; border: 1px solid rgba(255,255,255,0.10); "
            "border-radius: 6px; font-size: 11px; font-weight: 600; padding: 0 8px; }"
            "QPushButton:hover { color: #FFFFFF; background: rgba(255,255,255,0.12); }"
        )
        self.btn_paste.clicked.connect(self._paste_lyrics_from_clipboard)
        top_row.addWidget(self.btn_paste)

        btn_close = QPushButton(self._drawer_body)
        btn_close.setFixedSize(28, 28)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setIcon(IconRenderer.get_icon("close", 14, "#A1A1AA"))
        btn_close.setStyleSheet("background: transparent; border: none;")
        btn_close.clicked.connect(self.close_requested.emit)
        top_row.addWidget(btn_close)
        root.addLayout(top_row)

        # 2. Senkron Kaydırma (±0.5s Offset) & Canlı LRC Zamanlama Araç Şeridi
        self.tools_bar = QFrame(self._drawer_body)
        self.tools_bar.setStyleSheet(
            "QFrame { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.07); border-radius: 8px; }"
        )
        tb_layout = QHBoxLayout(self.tools_bar)
        tb_layout.setContentsMargins(6, 4, 6, 4)
        tb_layout.setSpacing(4)

        chip_qss = (
            "QPushButton { background: rgba(255,255,255,0.06); color: #D4D4D8; border: none; "
            "border-radius: 5px; font-size: 11px; font-weight: 600; padding: 3px 7px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.15); color: #FFFFFF; }"
            "QPushButton:disabled { color: #52525B; background: transparent; }"
        )

        self.btn_off_minus = QPushButton("-0.5s", self.tools_bar)
        self.btn_off_minus.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_off_minus.setStyleSheet(chip_qss)
        self.btn_off_minus.setToolTip("Sözleri 0.5 sn erkene çek")
        self.btn_off_minus.clicked.connect(lambda: self._shift_lyrics_offset(-500))
        tb_layout.addWidget(self.btn_off_minus)

        self.btn_off_badge = QPushButton("0.0s", self.tools_bar)
        self.btn_off_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_off_badge.setStyleSheet(
            "QPushButton { background: transparent; color: #A1A1AA; border: none; font-size: 11px; font-weight: 700; padding: 2px 4px; }"
            "QPushButton:hover { color: #FFFFFF; }"
        )
        self.btn_off_badge.setToolTip("Kaydırmayı sıfırla")
        self.btn_off_badge.clicked.connect(self._reset_session_offset)
        tb_layout.addWidget(self.btn_off_badge)

        self.btn_off_plus = QPushButton("+0.5s", self.tools_bar)
        self.btn_off_plus.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_off_plus.setStyleSheet(chip_qss)
        self.btn_off_plus.setToolTip("Sözleri 0.5 sn ileri kaydır")
        self.btn_off_plus.clicked.connect(lambda: self._shift_lyrics_offset(500))
        tb_layout.addWidget(self.btn_off_plus)

        tb_layout.addStretch()

        self.btn_live_sync = QPushButton("Zamanla", self.tools_bar)
        self.btn_live_sync.setCheckable(True)
        self.btn_live_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_live_sync.setStyleSheet(chip_qss)
        self.btn_live_sync.setToolTip("Şarkıyı dinlerken satır satır zaman damgala (.lrc)")
        self.btn_live_sync.clicked.connect(self._toggle_live_sync_mode)
        tb_layout.addWidget(self.btn_live_sync)

        root.addWidget(self.tools_bar)

        # 3. Canlı Zamanlama Aktifken Görünün "Satırı İşaretle" Butonu
        self.sync_studio_box = QWidget(self._drawer_body)
        ss_layout = QHBoxLayout(self.sync_studio_box)
        ss_layout.setContentsMargins(0, 0, 0, 0)
        ss_layout.setSpacing(6)

        self.btn_stamp = QPushButton("⏎ Satırı İşaretle", self.sync_studio_box)
        self.btn_stamp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stamp.setFixedHeight(32)
        self.btn_stamp.clicked.connect(self._stamp_current_sync_line)
        ss_layout.addWidget(self.btn_stamp, stretch=1)

        self.btn_save_sync = QPushButton("Kaydet", self.sync_studio_box)
        self.btn_save_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_sync.setFixedHeight(32)
        self.btn_save_sync.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.12); color: #FFFFFF; border: none; "
            "border-radius: 7px; font-size: 11.5px; font-weight: 700; padding: 0 12px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.22); }"
        )
        self.btn_save_sync.clicked.connect(self._finish_and_save_live_sync)
        ss_layout.addWidget(self.btn_save_sync)

        self.sync_studio_box.hide()
        root.addWidget(self.sync_studio_box)
        self._update_stamp_btn_style()

        # 4. Scroll alanı
        self.scroll = QScrollArea(self._drawer_body)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("background: transparent; border: none;")

        self.container = QWidget()
        self.container.setStyleSheet("background: transparent;")
        self.content_layout = QVBoxLayout(self.container)
        self.content_layout.setContentsMargins(4, 36, 4, 60)
        self.content_layout.setSpacing(16)
        self.content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, stretch=1)

        # Ctrl+Shift+Space ile canlı satır damgalama kısayolu
        self._stamp_shortcut = QShortcut(QKeySequence("Return"), self)
        self._stamp_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._stamp_shortcut.activated.connect(self._stamp_current_sync_line)

    def _update_stamp_btn_style(self):
        hex_c = self._accent_color.name()
        self.btn_stamp.setStyleSheet(
            f"QPushButton {{ background: {hex_c}; color: #0E0E10; border: none; "
            f"border-radius: 7px; font-size: 12px; font-weight: 800; padding: 0 12px; }}"
            f"QPushButton:hover {{ opacity: 0.92; }}"
        )

    def set_theme_mode(self, theme: str):
        tc = theme_colors()
        self.setStyleSheet(
            f"LyricsPanel {{ background-color: {tc['bg_elevated']}; "
            f"border-left: 1px solid {tc['border']}; }}"
        )
        if hasattr(self, "lbl_header"):
            self.lbl_header.setStyleSheet(
                f"font-size: 15px; font-weight: 700; color: {tc['text']}; background: transparent;"
            )

    def set_accent_color(self, color: QColor):
        self._accent_color = color
        self._update_stamp_btn_style()
        if self._sync_mode and 0 <= self._sync_cursor_idx < len(self._line_widgets):
            self._line_widgets[self._sync_cursor_idx].set_sync_target_style(color.name())
        elif 0 <= self._active_index < len(self._line_widgets):
            self._line_widgets[self._active_index].set_active(True, color.name())

    def retranslate_ui(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        self.title_lbl.setText("Lyrics" if is_en else "Şarkı Sözleri")
        self.btn_paste.setText("Paste" if is_en else "Yapıştır")
        self.btn_live_sync.setText(
            ("Cancel" if is_en else "İptal") if self._sync_mode else ("Sync LRC" if is_en else "Zamanla")
        )
        self.btn_stamp.setText("⏎ Stamp Line" if is_en else "⏎ Satırı İşaretle")
        self.btn_save_sync.setText("Save" if is_en else "Kaydet")
        self.btn_off_minus.setToolTip("Shift lyrics 0.5s earlier" if is_en else "Sözleri 0.5 sn erkene çek")
        self.btn_off_plus.setToolTip("Shift lyrics 0.5s later" if is_en else "Sözleri 0.5 sn ileri kaydır")
        self.btn_off_badge.setToolTip("Reset offset" if is_en else "Kaydırmayı sıfırla")

    # ---------------------------------------------------------
    # ±0.5 sn Offset Kaydırma & .lrc Kayıt
    # ---------------------------------------------------------
    def _lrc_path_for_current(self) -> Optional[Path]:
        if not self._current_file_path:
            return None
        return Path(self._current_file_path).with_suffix(".lrc")

    def _write_synced_lrc_file(self, entries: List[Tuple[int, str]]) -> bool:
        lrc_p = self._lrc_path_for_current()
        if lrc_p is None or not entries:
            return False
        try:
            lines_out = [f"{_format_lrc_ts(ts)}{txt}" for ts, txt in entries]
            lrc_p.write_text("\n".join(lines_out) + "\n", encoding="utf-8")
            none_marker = Path(str(lrc_p) + ".none")
            if none_marker.exists():
                try:
                    none_marker.unlink()
                except Exception:
                    pass
            return True
        except Exception:
            return False

    def _shift_lyrics_offset(self, delta_ms: int):
        if not self._is_synced or not self._lyrics_data:
            return
        self._session_offset_ms += delta_ms
        sec = self._session_offset_ms / 1000.0
        sign = "+" if sec > 0 else ""
        self.btn_off_badge.setText(f"{sign}{sec:.1f}s")

        shifted: List[Tuple[int, str]] = []
        for idx, (ts, txt) in enumerate(self._lyrics_data):
            # +0.5s = sözler 500 ms daha geç çıksın; -0.5s = sözler 500 ms daha erken çıksın
            new_ts = max(0, int(ts) + int(delta_ms))
            shifted.append((new_ts, txt))
            if idx < len(self._line_widgets):
                self._line_widgets[idx].timestamp_ms = new_ts

        self._lyrics_data = shifted
        self._write_synced_lrc_file(self._lyrics_data)
        self._active_index = -1
        for lw in self._line_widgets:
            lw.set_active(False)
        self.update_position(self._last_pos_ms)

    def _reset_session_offset(self):
        if self._session_offset_ms == 0 or not self._is_synced:
            return
        revert = -self._session_offset_ms
        self._shift_lyrics_offset(revert)
        self.btn_off_badge.setText("0.0s")

    # ---------------------------------------------------------
    # Canlı LRC Zaman Damgalama Stüdyosu & Panodan Yapıştırma
    # ---------------------------------------------------------
    def _paste_lyrics_from_clipboard(self):
        if not self._current_file_path:
            return
        cb = QApplication.clipboard()
        raw_txt = (cb.text() if cb else "").strip()
        if not raw_txt:
            return
        lrc_p = self._lrc_path_for_current()
        if lrc_p is None:
            return
        try:
            lrc_p.write_text(raw_txt + "\n", encoding="utf-8")
            self.load_track(self._current_file_path)
            self.lyrics_saved.emit(str(lrc_p))
        except Exception:
            pass

    def _toggle_live_sync_mode(self):
        from i18n import get_language
        is_en = (get_language() == "en")

        if self._sync_mode:
            self._sync_mode = False
            self.btn_live_sync.setChecked(False)
            self.btn_live_sync.setText("Sync LRC" if is_en else "Zamanla")
            self.sync_studio_box.hide()
            if self._current_file_path:
                self.load_track(self._current_file_path)
            return

        if not self._line_widgets:
            self.btn_live_sync.setChecked(False)
            return

        self._sync_mode = True
        self.btn_live_sync.setChecked(True)
        self.btn_live_sync.setText("Cancel" if is_en else "İptal")
        self._sync_cursor_idx = 0
        self._sync_stamped = []
        self._sync_plain_lines = [lw.raw_text for lw in self._line_widgets]

        for i, lw in enumerate(self._line_widgets):
            lw.setText(lw.raw_text)
            if i == 0:
                lw.set_sync_target_style(self._accent_color.name())
            else:
                lw._apply_inactive_style()

        self.sync_studio_box.show()
        self.scroll.verticalScrollBar().setValue(0)
        self.btn_stamp.setFocus()

    def _stamp_current_sync_line(self):
        if not self._sync_mode or not self._sync_plain_lines:
            return
        if self._sync_cursor_idx >= len(self._sync_plain_lines):
            self._finish_and_save_live_sync()
            return

        ts = max(0, int(self._last_pos_ms))
        txt = self._sync_plain_lines[self._sync_cursor_idx]
        self._sync_stamped.append((ts, txt))

        lw = self._line_widgets[self._sync_cursor_idx]
        lw.timestamp_ms = ts
        lw.setText(f"{_format_lrc_ts(ts)} {txt}")
        lw.set_active(True, self._accent_color.name())

        if self._sync_cursor_idx > 0:
            self._line_widgets[self._sync_cursor_idx - 1].set_active(False)

        self._sync_cursor_idx += 1
        if self._sync_cursor_idx < len(self._line_widgets):
            nxt = self._line_widgets[self._sync_cursor_idx]
            nxt.set_sync_target_style(self._accent_color.name())
            widget_y = nxt.mapTo(self.container, QPoint(0, 0)).y()
            viewport_h = self.scroll.viewport().height()
            self._scroll_target = max(0, widget_y - viewport_h // 3)
            self._scroll_current = float(self.scroll.verticalScrollBar().value())
            if not self._scroll_timer.isActive():
                self._scroll_timer.start()
        else:
            self._finish_and_save_live_sync()

    def _finish_and_save_live_sync(self):
        from i18n import get_language
        is_en = (get_language() == "en")
        if not self._sync_stamped:
            self._toggle_live_sync_mode()
            return

        # Kalan işaretlenmemiş satırlar varsa son damgadan +2.5 sn aralıklarla ekle
        last_ts = self._sync_stamped[-1][0]
        for rem_idx in range(len(self._sync_stamped), len(self._sync_plain_lines)):
            last_ts += 2500
            self._sync_stamped.append((last_ts, self._sync_plain_lines[rem_idx]))

        ok = self._write_synced_lrc_file(self._sync_stamped)
        self._sync_mode = False
        self.btn_live_sync.setChecked(False)
        self.btn_live_sync.setText("Sync LRC" if is_en else "Zamanla")
        self.sync_studio_box.hide()
        if self._current_file_path:
            self.load_track(self._current_file_path)
            self.update_position(self._last_pos_ms)
        if ok:
            lrc_p = self._lrc_path_for_current()
            self.lyrics_saved.emit(str(lrc_p) if lrc_p else "")

    # ---------------------------------------------------------
    # Yükleme & Konum Senkronu
    # ---------------------------------------------------------
    def _clear_lines(self):
        self._scroll_timer.stop()
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().setParent(None)
                item.widget().deleteLater()
        self._line_widgets.clear()
        self._active_index = -1

    def show_status_message(self, message: str):
        self._clear_lines()
        lbl = QLabel(message, self.container)
        lbl.setStyleSheet(
            "color: #A1A1AA; font-size: 13px; font-style: italic; background: transparent; padding: 12px;"
        )
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        self.content_layout.addWidget(lbl)

    def load_track(self, file_path: str):
        from i18n import get_language
        is_en = (get_language() == "en")

        self._current_file_path = file_path or ""
        self._session_offset_ms = 0
        self.btn_off_badge.setText("0.0s")
        if self._sync_mode:
            self._sync_mode = False
            self.btn_live_sync.setChecked(False)
            self.btn_live_sync.setText("Sync LRC" if is_en else "Zamanla")
            self.sync_studio_box.hide()

        self._clear_lines()
        self._scroll_current = 0.0
        self._scroll_target = 0
        self.scroll.verticalScrollBar().setValue(0)

        is_synced, lines = get_track_lyrics(file_path)
        self._is_synced = is_synced
        if is_synced:
            filtered = [(ts, txt) for ts, txt in lines if txt and txt.strip()]
        else:
            filtered = [
                (txt if isinstance(txt, str) else str(txt))
                for txt in lines
                if (txt if isinstance(txt, str) else str(txt)).strip()
            ]
        self._lyrics_data = filtered

        self.btn_off_minus.setEnabled(bool(is_synced and filtered))
        self.btn_off_plus.setEnabled(bool(is_synced and filtered))
        self.btn_off_badge.setEnabled(bool(is_synced and filtered))
        self.btn_live_sync.setEnabled(bool(filtered))

        if not filtered:
            msg = (
                "No lyrics found for this song.\n(Paste lyrics above or place a .lrc file next to the track)"
                if is_en else
                "Bu şarkı için şarkı sözü bulunamadı.\n(Üstten söz yapıştırabilir veya .lrc dosyası ekleyebilirsiniz)"
            )
            lbl = QLabel(msg, self.container)
            lbl.setStyleSheet(
                "color: #6B6B73; font-size: 12px; font-style: italic; background: transparent; padding: 16px;"
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            self.content_layout.addWidget(lbl)
            return

        for item in filtered:
            if is_synced:
                ts, text = item
                lw = LyricLine(text, timestamp_ms=ts, parent=self.container)
                lw.clicked.connect(self.seek_requested.emit)
            else:
                lw = LyricLine(item, timestamp_ms=-1, parent=self.container)

            self.content_layout.addWidget(lw)
            self._line_widgets.append(lw)

    def update_position(self, current_ms: int):
        self._last_pos_ms = max(0, int(current_ms))
        if self._sync_mode or not self._is_synced or not self._lyrics_data or not self._line_widgets:
            return

        new_idx = -1
        for i, (ts, _) in enumerate(self._lyrics_data):
            if current_ms >= ts:
                new_idx = i
            else:
                break

        if new_idx != self._active_index and new_idx >= 0:
            if 0 <= self._active_index < len(self._line_widgets):
                self._line_widgets[self._active_index].set_active(False)

            self._active_index = new_idx
            if new_idx < len(self._line_widgets):
                self._line_widgets[new_idx].set_active(True, self._accent_color.name())

                target_widget = self._line_widgets[new_idx]
                widget_y = target_widget.mapTo(self.container, QPoint(0, 0)).y()
                viewport_h = self.scroll.viewport().height()
                self._scroll_target = max(0, widget_y - viewport_h // 3)

                self._scroll_current = float(self.scroll.verticalScrollBar().value())
                if not self._scroll_timer.isActive():
                    self._scroll_timer.start()

    def _do_smooth_scroll(self):
        diff = self._scroll_target - self._scroll_current
        if abs(diff) < 1.0:
            self.scroll.verticalScrollBar().setValue(int(self._scroll_target))
            self._scroll_timer.stop()
            return
        self._scroll_current += diff * 0.18
        self._scroll_current = max(0.0, self._scroll_current)
        self.scroll.verticalScrollBar().setValue(int(self._scroll_current))
