"""
Pikap - Spotify & Apple Music Tarzı Estetik Müzik Paylaşım Kartı (Story Share Card)
Şarkının kapağını, başlığını, sanatçısını ve ses dalgalarını içeren estetik
bir görsel üretir; tek tıkla panoya kopyalanabilir veya PNG olarak kaydedilebilir.
"""

import os
from pathlib import Path
from typing import Optional, List
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QWidget, QFrame, QApplication, QLineEdit
)
from PySide6.QtGui import (
    QPainter, QColor, QFont, QPixmap, QPainterPath, QLinearGradient,
    QRadialGradient, QBrush, QPen, QImage, QGuiApplication
)
from PySide6.QtCore import Qt, QRectF, QPointF

from ui.icons import IconRenderer
from tagger import crop_to_square, get_fallback_cover_pixmap, get_track_lyrics


class ShareCardPreviewWidget(QWidget):
    """Estetik Paylaşım Kartı Çizim Widget'ı."""

    def __init__(self, song: dict, accent_color: QColor, parent=None):
        super().__init__(parent)
        self.song = song
        self.accent_color = accent_color
        self._lyric_quote: str = ""
        self.setFixedSize(380, 520)

        # Kapak hazırla
        cover_path = song.get("cover_path")
        if cover_path and os.path.exists(cover_path):
            self.cover_pix = crop_to_square(QPixmap(cover_path), 240)
        else:
            self.cover_pix = get_fallback_cover_pixmap(
                song.get("title", ""), song.get("artist", ""), 240
            )

    def set_lyric_quote(self, quote: str):
        self._lyric_quote = (quote or "").strip()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        rect = QRectF(0, 0, w, h)

        # 1. Kart Kenar Yarıçapı & Kırpma Yolu
        card_path = QPainterPath()
        card_path.addRoundedRect(rect, 20.0, 20.0)
        painter.setClipPath(card_path)

        # 2. Arka Plan: Koyu Zemin + Bulanık Kapak Işıması
        painter.fillRect(rect, QColor("#121215"))

        if self.cover_pix and not self.cover_pix.isNull():
            painter.save()
            painter.setOpacity(0.25)
            small_blur = self.cover_pix.scaled(60, 60, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
            painter.drawPixmap(0, 0, int(w), int(h), small_blur)
            painter.restore()

        # Renk aurası
        grad = QRadialGradient(w / 2.0, h * 0.35, w * 0.7)
        c = self.accent_color
        grad.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), 70))
        grad.setColorAt(0.7, QColor(c.red(), c.green(), c.blue(), 15))
        grad.setColorAt(1.0, QColor(14, 14, 16, 240))
        painter.fillRect(rect, QBrush(grad))

        # 3. Ortalanmış Kare Kapak (220x220)
        cov_size = 210.0
        cov_x = (w - cov_size) / 2.0
        cov_y = 44.0
        cov_rect = QRectF(cov_x, cov_y, cov_size, cov_size)

        # Gölge
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 140))
        painter.drawRoundedRect(QRectF(cov_x - 4, cov_y + 8, cov_size + 8, cov_size + 8), 16.0, 16.0)
        painter.restore()

        # Kapak Çizimi
        cov_path = QPainterPath()
        cov_path.addRoundedRect(cov_rect, 14.0, 14.0)
        painter.save()
        painter.setClipPath(cov_path)
        if self.cover_pix and not self.cover_pix.isNull():
            painter.drawPixmap(int(cov_x), int(cov_y), int(cov_size), int(cov_size), self.cover_pix)
        else:
            painter.fillRect(cov_rect, QColor("#1B1B1F"))
        painter.restore()

        # 4. Şarkı Başlığı ve Sanatçı
        title = self.song.get("title") or "Bilinmeyen Başlık"
        artist = self.song.get("artist") or "Bilinmeyen Sanatçı"
        album = self.song.get("album") or ""

        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        text_y = cov_y + cov_size + 34.0

        title_rect = QRectF(24.0, text_y, w - 48.0, 26.0)
        elided_title = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, int(w - 48.0))
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, elided_title)

        painter.setPen(QColor("#A1A1AA"))
        painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Medium))
        artist_rect = QRectF(24.0, text_y + 28.0, w - 48.0, 22.0)
        elided_artist = painter.fontMetrics().elidedText(artist, Qt.TextElideMode.ElideRight, int(w - 48.0))
        painter.drawText(artist_rect, Qt.AlignmentFlag.AlignCenter, elided_artist)

        # 5. Lirik Alıntı Kartı (varsa) veya Spotify Tarzı Ses Dalgaları + Kalite Rozeti
        if self._lyric_quote:
            q_rect = QRectF(28.0, text_y + 58.0, w - 56.0, 62.0)
            painter.setBrush(QColor(255, 255, 255, 16))
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            painter.drawRoundedRect(q_rect, 10.0, 10.0)
            painter.setPen(QColor("#F5F5F7"))
            painter.setFont(QFont("Segoe UI", 10.5, QFont.Weight.DemiBold))
            painter.drawText(
                q_rect.adjusted(10, 6, -10, -6),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                f"“{self._lyric_quote}”"
            )
        else:
            wave_y = text_y + 70.0
            bar_count = 28
            bar_w = 4.0
            spacing = 5.0
            total_w = (bar_count * bar_w) + ((bar_count - 1) * spacing)
            start_x = (w - total_w) / 2.0

            painter.setPen(Qt.PenStyle.NoPen)
            import math
            for i in range(bar_count):
                bx = start_x + (i * (bar_w + spacing))
                h_ratio = 0.25 + 0.75 * abs(math.sin((i * 0.45) + 1.2) * math.cos(i * 0.25))
                bh = 6.0 + (h_ratio * 30.0)
                by = wave_y + (36.0 - bh) / 2.0
                painter.setBrush(QColor(self.accent_color))
                painter.drawRoundedRect(QRectF(bx, by, bar_w, bh), 2.0, 2.0)

        # 6. Alt Marka + Ses Kalitesi Rozeti
        ext = Path(str(self.song.get("file_path") or "")).suffix.lower()
        br = int(self.song.get("bitrate") or 0)
        q_label = "LOSSLESS" if ext in (".flac", ".wav") else (f"{br} KBPS" if br > 0 else "HI-FI")
        badge_rect = QRectF((w - 190.0) / 2.0, h - 38.0, 190.0, 22.0)
        painter.setBrush(QColor(255, 255, 255, 18))
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        painter.drawRoundedRect(badge_rect, 11.0, 11.0)

        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, f"♫ Pikap  ·  {q_label}")

        # Kenar Çizgisi
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1.2))
        painter.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), 20.0, 20.0)
        painter.end()


class ShareCardDialog(QDialog):
    """Spotify & Apple Music Hikaye Paylaşım Kartı İletişim Kutusu."""

    def __init__(self, song: dict, accent_color: QColor, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lirik & Müzik Paylaşım Kartı — Pikap")
        self.setFixedSize(440, 700)
        self.setStyleSheet("""
            QDialog {
                background-color: #0E0E10;
            }
        """)

        self.song = song
        self.accent_color = accent_color

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 24, 30, 24)
        root.setSpacing(18)

        # Kart Önizlemesi
        self.card_widget = ShareCardPreviewWidget(self.song, self.accent_color, self)
        root.addWidget(self.card_widget, alignment=Qt.AlignmentFlag.AlignCenter)

        # Lirik Alıntı Seçici / Özel Söz Satırı
        from PySide6.QtWidgets import QComboBox
        self.combo_lyric = QComboBox(self)
        self.combo_lyric.addItem("Ses Dalgası (Sözsüz)", "")
        fp = self.song.get("file_path") or ""
        if fp:
            is_sync, lines = get_track_lyrics(fp)
            for item in lines[:35]:
                txt = item[1] if (is_sync and isinstance(item, tuple)) else str(item)
                txt = txt.strip()
                if txt:
                    self.combo_lyric.addItem(txt[:48] + ("…" if len(txt) > 48 else ""), txt)
        self.combo_lyric.currentIndexChanged.connect(
            lambda _: self._on_lyric_combo_changed()
        )
        root.addWidget(self.combo_lyric)

        self.input_quote = QLineEdit(self)
        self.input_quote.setPlaceholderText("Veya kartta görünecek özel söz satırı yazın…")
        self.input_quote.setStyleSheet(
            "QLineEdit { background: #1B1B1F; color: #FFFFFF; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 7px; padding: 6px 10px; font-size: 12px; }"
        )
        self.input_quote.textChanged.connect(self.card_widget.set_lyric_quote)
        root.addWidget(self.input_quote)

        # Butonlar Satırı
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        # Panoya Kopyala
        btn_copy = QPushButton("📋 Panoya Kopyala", self)
        btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copy.setStyleSheet("""
            QPushButton {
                background-color: #1B1B1F;
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 8px;
                padding: 10px 16px;
                font-weight: 600;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #26262C;
                border-color: rgba(255, 255, 255, 0.25);
            }
        """)
        btn_copy.clicked.connect(self._copy_to_clipboard)
        btn_row.addWidget(btn_copy)

        # PNG Kaydet
        btn_save = QPushButton("💾 Resmi Kaydet", self)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {self.accent_color.name()};
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                padding: 10px 18px;
                font-weight: 700;
                font-size: 13px;
            }}
            QPushButton:hover {{
                opacity: 0.90;
            }}
        """)
        btn_save.clicked.connect(self._save_image)
        btn_row.addWidget(btn_save)

        root.addLayout(btn_row)

    def _on_lyric_combo_changed(self):
        val = str(self.combo_lyric.currentData() or "")
        self.input_quote.setText(val)

    def _render_pixmap(self) -> QPixmap:
        # 2x süper çözünürlükte çizim
        scale = 2.0
        w = int(self.card_widget.width() * scale)
        h = int(self.card_widget.height() * scale)
        pix = QPixmap(w, h)
        pix.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pix)
        painter.scale(scale, scale)
        self.card_widget.render(painter)
        painter.end()
        return pix

    def _copy_to_clipboard(self):
        pix = self._render_pixmap()
        QGuiApplication.clipboard().setPixmap(pix)
        self.accept()

    def _save_image(self):
        title = self.song.get("title", "sarki").replace(" ", "_")
        default_name = f"Pikap_{title}_paylasim.png"
        path, _ = QFileDialog.getSaveFileName(
            self, "Paylaşım Kartını Kaydet", default_name, "PNG Resmi (*.png)"
        )
        if path:
            pix = self._render_pixmap()
            pix.save(path, "PNG")
            self.accept()
