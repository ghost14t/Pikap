"""
Pikap - Spotify Tarzı Ortak "Ayrıntıları Düzenle" Penceresi (Albüm & Çalma Listesi)
Kare kapak kırpma, sürükle-bırak, Ctrl+V yapıştırma, canlı baskın renk önizleme,
yüzen etiketli alanlar, parça tablosu, arka plan QRunnable yazma ve Geri Al desteği.
"""

import re
import uuid
import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QPushButton, QFileDialog, QMessageBox, QMenu, QSlider, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QCompleter, QScrollArea,
    QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QGraphicsBlurEffect,
    QApplication, QSizePolicy
)
from PySide6.QtGui import (
    QPixmap, QImage, QColor, QPainter, QPainterPath, QPen, QBrush, QFont,
    QKeySequence, QShortcut, QIntValidator, QDragEnterEvent, QDropEvent
)
from PySide6.QtCore import (
    Qt, Signal, QObject, QRunnable, QRect, QRectF, QPoint, QSize,
    QPropertyAnimation, QVariantAnimation, QEasingCurve, QParallelAnimationGroup,
    QEvent
)

from i18n import t
from ui.icons import IconRenderer
from ui.toggle import AnimatedToggle as ModernToggle
from tagger import (
    crop_to_square, extract_dominant_color, get_fallback_cover_pixmap,
    read_raw_cover_bytes, write_full_metadata_to_file
)


def clean_field_text(text: str) -> str:
    """Baştaki/sondaki boşlukları, çift boşlukları ve kontrol karakterlerini temizler."""
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text))
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    return cleaned.strip()


# =====================================================================
# 1. Yüzen Etiketli Giriş Kutuları (Floating Label Inputs)
# =====================================================================
class FloatingLineEdit(QWidget):
    """Spotify/Material tarzı 48px yüzen etiketli tek satır giriş kutusu."""

    textChanged = Signal(str)

    def __init__(self, label: str, max_length: int = 0, show_counter: bool = False,
                 parent=None):
        super().__init__(parent)
        self._label_text = label
        self._max_length = max_length
        self._show_counter = show_counter
        self._accent = QColor("#1ED760")
        self._error_text = ""
        self._focused = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self.box = QFrame(self)
        self.box.setFixedHeight(48)
        self.box.setObjectName("floatingBox")
        box_layout = QVBoxLayout(self.box)
        box_layout.setContentsMargins(12, 16, 12, 4)
        box_layout.setSpacing(0)

        self.edit = QLineEdit(self.box)
        self.edit.setFrame(False)
        if max_length > 0:
            self.edit.setMaxLength(max_length)
        self.edit.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #FFFFFF; "
            "font-size: 13.5px; font-weight: 500; padding: 0px; }"
        )
        self.edit.installEventFilter(self)
        self.edit.textChanged.connect(self._on_text_changed)
        box_layout.addWidget(self.edit)

        self.lbl_float = QLabel(label, self.box)
        self.lbl_float.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_float.setStyleSheet("color: #A1A1AA; font-size: 13px; background: transparent;")
        self.lbl_float.move(12, 15)
        self.lbl_float.adjustSize()

        self._label_anim = QPropertyAnimation(self.lbl_float, b"pos", self)
        self._label_anim.setDuration(150)
        self._label_anim.setEasingCurve(QEasingCurve.Type.OutQuad)

        root.addWidget(self.box)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(4, 0, 4, 0)
        self.lbl_error = QLabel("", self)
        self.lbl_error.setStyleSheet("color: #FF6B78; font-size: 11px; background: transparent;")
        self.lbl_error.hide()
        meta_row.addWidget(self.lbl_error)
        meta_row.addStretch()

        self.lbl_counter = QLabel("", self)
        self.lbl_counter.setStyleSheet("color: #7E7E87; font-size: 11px; background: transparent;")
        if not show_counter:
            self.lbl_counter.hide()
        meta_row.addWidget(self.lbl_counter)
        root.addLayout(meta_row)

        self._apply_box_style()
        self._update_counter()

    def set_accent_color(self, color: QColor):
        self._accent = color
        self._apply_box_style()

    def set_completer(self, items: List[str]):
        comp = QCompleter(items, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        self.edit.setCompleter(comp)

    def set_validator(self, validator):
        self.edit.setValidator(validator)

    def text(self) -> str:
        return self.edit.text()

    def setText(self, val: str):
        self.edit.setText(val or "")
        self._update_float_state(animate=False)
        self._update_counter()

    def set_error(self, msg: str):
        self._error_text = msg
        if msg:
            self.lbl_error.setText(msg)
            self.lbl_error.show()
        else:
            self.lbl_error.hide()
        self._apply_box_style()

    def _apply_box_style(self):
        if self._error_text:
            border = "2px solid #FF6B78"
        elif self._focused:
            border = f"2px solid {self._accent.name()}"
        else:
            border = "1px solid rgba(255, 255, 255, 0.08)"
        self.box.setStyleSheet(
            f"QFrame#floatingBox {{ background-color: #232328; border-radius: 10px; border: {border}; }}"
        )

    def _update_counter(self):
        if self._show_counter and self._max_length > 0:
            self.lbl_counter.setText(f"{len(self.edit.text())}/{self._max_length}")

    def _on_text_changed(self, txt: str):
        self._update_counter()
        self._update_float_state(animate=True)
        self.textChanged.emit(txt)

    def _update_float_state(self, animate: bool = True):
        up = self._focused or bool(self.edit.text())
        target = QPoint(12, 4) if up else QPoint(12, 15)
        color = self._accent.name() if (self._focused and not self._error_text) else (
            "#FF6B78" if self._error_text else "#9A9AA3"
        )
        size = "10.5px" if up else "13px"
        weight = "600" if up else "500"
        self.lbl_float.setStyleSheet(
            f"color: {color}; font-size: {size}; font-weight: {weight}; background: transparent;"
        )
        self.lbl_float.adjustSize()
        if animate:
            self._label_anim.stop()
            self._label_anim.setStartValue(self.lbl_float.pos())
            self._label_anim.setEndValue(target)
            self._label_anim.start()
        else:
            self.lbl_float.move(target)

    def eventFilter(self, obj, event):
        if obj is self.edit:
            if event.type() == QEvent.Type.FocusIn:
                self._focused = True
                self._apply_box_style()
                self._update_float_state(animate=True)
            elif event.type() == QEvent.Type.FocusOut:
                self._focused = False
                self._apply_box_style()
                self._update_float_state(animate=True)
        return super().eventFilter(obj, event)


class FloatingTextEdit(QWidget):
    """Çok satırlı, karakter sayaçlı, özel QSS'li metin alanı."""

    textChanged = Signal(str)

    def __init__(self, label: str, placeholder: str = "", max_length: int = 300,
                 height: int = 86, parent=None):
        super().__init__(parent)
        self._max_length = max_length
        self._accent = QColor("#1ED760")
        self._focused = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self.box = QFrame(self)
        self.box.setFixedHeight(height)
        self.box.setObjectName("floatingTextBox")
        box_layout = QVBoxLayout(self.box)
        box_layout.setContentsMargins(12, 6, 12, 6)
        box_layout.setSpacing(2)

        self.lbl_title = QLabel(label, self.box)
        self.lbl_title.setStyleSheet("color: #9A9AA3; font-size: 10.5px; font-weight: 600; background: transparent;")
        box_layout.addWidget(self.lbl_title)

        self.edit = QTextEdit(self.box)
        self.edit.setFrameShape(QFrame.Shape.NoFrame)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setAcceptRichText(False)
        self.edit.setStyleSheet(
            "QTextEdit { background: transparent; border: none; color: #FFFFFF; "
            "font-size: 13px; font-weight: 400; padding: 0px; }"
        )
        self.edit.installEventFilter(self)
        self.edit.textChanged.connect(self._on_text_changed)
        box_layout.addWidget(self.edit)
        root.addWidget(self.box)

        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(4, 0, 4, 0)
        meta_row.addStretch()
        self.lbl_counter = QLabel("", self)
        self.lbl_counter.setStyleSheet("color: #7E7E87; font-size: 11px; background: transparent;")
        if max_length <= 0:
            self.lbl_counter.hide()
        meta_row.addWidget(self.lbl_counter)
        root.addLayout(meta_row)

        self._apply_box_style()
        self._update_counter()

    def set_accent_color(self, color: QColor):
        self._accent = color
        self._apply_box_style()

    def toPlainText(self) -> str:
        return self.edit.toPlainText()

    def setPlainText(self, val: str):
        self.edit.setPlainText(val or "")
        self._update_counter()

    def _apply_box_style(self):
        border = f"2px solid {self._accent.name()}" if self._focused else "1px solid rgba(255, 255, 255, 0.08)"
        self.box.setStyleSheet(
            f"QFrame#floatingTextBox {{ background-color: #232328; border-radius: 10px; border: {border}; }}"
        )
        if self._focused:
            self.lbl_title.setStyleSheet(
                f"color: {self._accent.name()}; font-size: 10.5px; font-weight: 600; background: transparent;"
            )
        else:
            self.lbl_title.setStyleSheet("color: #9A9AA3; font-size: 10.5px; font-weight: 600; background: transparent;")

    def _update_counter(self):
        if self._max_length > 0:
            self.lbl_counter.setText(f"{len(self.edit.toPlainText())}/{self._max_length}")

    def _on_text_changed(self):
        txt = self.edit.toPlainText()
        if self._max_length > 0 and len(txt) > self._max_length:
            cur = self.edit.textCursor()
            pos = cur.position()
            self.edit.blockSignals(True)
            self.edit.setPlainText(txt[:self._max_length])
            cur.setPosition(min(pos, self._max_length))
            self.edit.setTextCursor(cur)
            self.edit.blockSignals(False)
            txt = txt[:self._max_length]
        self._update_counter()
        self.textChanged.emit(txt)

    def eventFilter(self, obj, event):
        if obj is self.edit:
            if event.type() == QEvent.Type.FocusIn:
                self._focused = True
                self._apply_box_style()
            elif event.type() == QEvent.Type.FocusOut:
                self._focused = False
                self._apply_box_style()
        return super().eventFilter(obj, event)


# =====================================================================
# 2. Kare Kapak Kırpma Diyaloğu (1000x1000 JPEG @ Q90)
# =====================================================================
class _CropCanvas(QWidget):
    """Sürükleyerek konumlandırma ve yakınlaştırmalı kare kırpma alanı."""

    def __init__(self, image: QImage, parent=None):
        super().__init__(parent)
        self.setFixedSize(320, 320)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._image = image
        self._zoom = 1.0
        self._offset = QPoint(0, 0)
        self._drag_start: Optional[QPoint] = None
        self._offset_start = QPoint(0, 0)
        self._crop_size = 260

    def set_zoom(self, zoom: float):
        self._zoom = max(1.0, min(3.0, zoom))
        self._clamp_offset()
        self.update()

    def _base_scale(self) -> float:
        iw, ih = max(1, self._image.width()), max(1, self._image.height())
        return max(self._crop_size / iw, self._crop_size / ih)

    def _clamp_offset(self):
        scale = self._base_scale() * self._zoom
        sw = self._image.width() * scale
        sh = self._image.height() * scale
        max_x = max(0, int((sw - self._crop_size) / 2))
        max_y = max(0, int((sh - self._crop_size) / 2))
        self._offset.setX(max(-max_x, min(max_x, self._offset.x())))
        self._offset.setY(max(-max_y, min(max_y, self._offset.y())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.pos()
            self._offset_start = QPoint(self._offset)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag_start is not None:
            delta = event.pos() - self._drag_start
            self._offset = self._offset_start + delta
            self._clamp_offset()
            self.update()

    def mouseReleaseEvent(self, event):
        self._drag_start = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        painter.fillRect(self.rect(), QColor("#111114"))
        scale = self._base_scale() * self._zoom
        sw = self._image.width() * scale
        sh = self._image.height() * scale
        cx = self.width() / 2.0 + self._offset.x()
        cy = self.height() / 2.0 + self._offset.y()
        target = QRectF(cx - sw / 2.0, cy - sh / 2.0, sw, sh)
        painter.drawImage(target, self._image)

        # Dış karartma maskesi
        margin = (self.width() - self._crop_size) / 2.0
        crop_rect = QRectF(margin, margin, self._crop_size, self._crop_size)
        outer = QPainterPath()
        outer.addRect(QRectF(self.rect()))
        inner = QPainterPath()
        inner.addRoundedRect(crop_rect, 8, 8)
        painter.fillPath(outer.subtracted(inner), QColor(0, 0, 0, 155))

        painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
        painter.drawRoundedRect(crop_rect, 8, 8)
        painter.end()

    def export_1000x1000(self) -> QImage:
        """Seçili kareyi 1000x1000 px olarak render eder."""
        out = QImage(1000, 1000, QImage.Format.Format_RGB32)
        out.fill(QColor("#000000"))
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        factor = 1000.0 / float(self._crop_size)
        scale = self._base_scale() * self._zoom * factor
        sw = self._image.width() * scale
        sh = self._image.height() * scale
        cx = 500.0 + self._offset.x() * factor
        cy = 500.0 + self._offset.y() * factor
        p.drawImage(QRectF(cx - sw / 2.0, cy - sh / 2.0, sw, sh), self._image)
        p.end()
        return out


class CoverCropDialog(QDialog):
    """Kare kapak kırpma ekranı."""

    def __init__(self, image: QImage, covers_dir: Path, accent: QColor, parent=None):
        super().__init__(parent)
        self._image = image
        self._covers_dir = covers_dir
        self._accent = accent
        self.output_path: Optional[str] = None

        self.setWindowTitle(t("crop_title", "Kapağı kırp"))
        self.setFixedSize(380, 470)
        self.setStyleSheet("""
            QDialog {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 14px;
            }
            QLabel { color: #FFFFFF; background: transparent; }
        """)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        hdr = QLabel(t("crop_title", "Kapağı kırp"), self)
        hdr.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(hdr)

        if min(self._image.width(), self._image.height()) < 512:
            warn = QLabel(f"⚠  {t('low_res_warning', 'Düşük çözünürlük (<512 px)')}", self)
            warn.setStyleSheet(
                "background-color: rgba(245, 158, 11, 0.16); color: #FBBF24; "
                "border: 1px solid rgba(245, 158, 11, 0.35); border-radius: 8px; "
                "padding: 5px 10px; font-size: 11.5px; font-weight: 600;"
            )
            layout.addWidget(warn)

        self.canvas = _CropCanvas(self._image, self)
        layout.addWidget(self.canvas, alignment=Qt.AlignmentFlag.AlignCenter)

        zoom_row = QHBoxLayout()
        lbl_z = QLabel("1.0x", self)
        lbl_z.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(100, 300)
        slider.setValue(100)
        slider.valueChanged.connect(lambda v: (
            self.canvas.set_zoom(v / 100.0),
            lbl_z.setText(f"{v / 100.0:.1f}x")
        ))
        zoom_row.addWidget(slider)
        zoom_row.addWidget(lbl_z)
        layout.addLayout(zoom_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton(t("cancel", "Vazgeç"), self)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet(
            "QPushButton { background: transparent; color: #D4D4D8; border: 1px solid rgba(255,255,255,0.16); "
            "border-radius: 18px; padding: 8px 18px; font-size: 12.5px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(255,255,255,0.08); }"
        )
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_apply = QPushButton(t("apply", "Uygula"), self)
        btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_apply.setStyleSheet(
            f"QPushButton {{ background-color: {self._accent.name()}; color: #0E0E10; border: none; "
            "border-radius: 18px; padding: 8px 22px; font-size: 12.5px; font-weight: 700; }}"
        )
        btn_apply.clicked.connect(self._on_apply)
        btn_row.addWidget(btn_apply)
        layout.addLayout(btn_row)

    def _on_apply(self):
        self._covers_dir.mkdir(parents=True, exist_ok=True)
        out_path = self._covers_dir / f"cover_edit_{uuid.uuid4().hex[:12]}.jpg"
        cropped = self.canvas.export_1000x1000()
        if cropped.save(str(out_path), "JPEG", 90):
            self.output_path = str(out_path)
            self.accept()
        else:
            self.reject()


# =====================================================================
# 3. 180x180 Spotify Kapak Kutusu (Hover, Sürükle-Bırak, Menü)
# =====================================================================
class SpotifyCoverBox(QLabel):
    """180x180 kare kapak alanı: 150ms hover overlay, sürükle-bırak, menü, klavye."""

    choose_requested = Signal()
    remove_requested = Signal()
    revert_requested = Signal()
    file_dropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(180, 180)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._accent = QColor("#1ED760")
        self._can_remove = False
        self._can_revert = False
        self._dragging = False
        self._apply_frame_style()

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 130))
        self.setGraphicsEffect(shadow)

        # Hover overlay (150ms solma)
        self.overlay = QWidget(self)
        self.overlay.setGeometry(0, 0, 180, 180)
        self.overlay.setStyleSheet("background-color: rgba(0, 0, 0, 0.65); border-radius: 8px;")
        ov_l = QVBoxLayout(self.overlay)
        ov_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_l.setSpacing(6)

        ico = QLabel(self.overlay)
        ico.setPixmap(IconRenderer.get_pixmap("edit", 28, "#FFFFFF"))
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setStyleSheet("background: transparent;")
        ov_l.addWidget(ico)

        txt = QLabel(t("choose_photo", "Fotoğraf seç"), self.overlay)
        txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        txt.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 600; background: transparent;")
        ov_l.addWidget(txt)

        self._ov_eff = QGraphicsOpacityEffect(self.overlay)
        self.overlay.setGraphicsEffect(self._ov_eff)
        self._ov_eff.setOpacity(0.0)
        self.overlay.hide()

        self._ov_anim = QPropertyAnimation(self._ov_eff, b"opacity", self)
        self._ov_anim.setDuration(150)
        self._ov_anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        self._ov_anim.finished.connect(self._on_ov_anim_done)

    def set_accent_color(self, color: QColor):
        self._accent = color
        self._apply_frame_style()

    def set_menu_capabilities(self, can_remove: bool, can_revert: bool):
        self._can_remove = can_remove
        self._can_revert = can_revert

    def _apply_frame_style(self):
        if self._dragging:
            border = f"2px dashed {self._accent.name()}"
        elif self.hasFocus():
            border = f"2px solid {self._accent.name()}"
        else:
            border = "1px solid rgba(255, 255, 255, 0.10)"
        self.setStyleSheet(f"border-radius: 8px; background-color: #232328; border: {border};")

    def _on_ov_anim_done(self):
        if self._ov_eff.opacity() <= 0.01:
            self.overlay.hide()

    def enterEvent(self, event):
        self.overlay.show()
        self._ov_anim.stop()
        self._ov_anim.setStartValue(self._ov_eff.opacity())
        self._ov_anim.setEndValue(1.0)
        self._ov_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._ov_anim.stop()
        self._ov_anim.setStartValue(self._ov_eff.opacity())
        self._ov_anim.setEndValue(0.0)
        self._ov_anim.start()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self._apply_frame_style()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._apply_frame_style()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._open_cover_menu()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._open_cover_menu()
        super().mousePressEvent(event)

    def _open_cover_menu(self):
        menu = QMenu(self)
        menu.setObjectName("contextMenu")
        act_pick = menu.addAction(t("choose_photo_dots", "Fotoğraf seç…"))
        act_rem = menu.addAction(t("remove_photo", "Fotoğrafı kaldır"))
        act_rem.setEnabled(self._can_remove)
        act_rev = menu.addAction(t("revert_original", "Orijinale döndür"))
        act_rev.setEnabled(self._can_revert)

        pos = self.mapToGlobal(QPoint(0, self.height() + 4))
        act = menu.exec(pos)
        if act == act_pick:
            self.choose_requested.emit()
        elif act == act_rem:
            self.remove_requested.emit()
        elif act == act_rev:
            self.revert_requested.emit()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for u in event.mimeData().urls():
                if u.isLocalFile() and u.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                    self._dragging = True
                    self._apply_frame_style()
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._dragging = False
        self._apply_frame_style()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        self._dragging = False
        self._apply_frame_style()
        for u in event.mimeData().urls():
            if u.isLocalFile() and u.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                self.file_dropped.emit(u.toLocalFile())
                event.acceptProposedAction()
                return


# =====================================================================
# 4. Arka Plan QRunnable Etiket Yazıcı & Geri Al Desteği
# =====================================================================
class AlbumSaveSignals(QObject):
    progress = Signal(int, int)
    finished = Signal(dict)  # {ok_count, failed_files, missing_files, undo_snapshot, ...}


class AlbumSaveWorker(QRunnable):
    """Uzun albümlerde donmayı önlemek için etiketleri arka planda yazar."""

    def __init__(self, tasks: List[Dict[str, Any]], write_files: bool,
                 cover_bytes: Optional[bytes], clear_cover: bool,
                 album_artist: str, year: str, genre: str,
                 total_tracks: int, total_discs: int,
                 signals: AlbumSaveSignals):
        super().__init__()
        self.tasks = tasks
        self.write_files = write_files
        self.cover_bytes = cover_bytes
        self.clear_cover = clear_cover
        self.album_artist = album_artist
        self.year = year
        self.genre = genre
        self.total_tracks = total_tracks
        self.total_discs = total_discs
        self.signals = signals

    def run(self):
        failed_files: List[str] = []
        missing_files: List[str] = []
        undo_files: List[Dict[str, Any]] = []
        ok_count = 0
        total = len(self.tasks)

        for idx, task in enumerate(self.tasks):
            fp = task.get("file_path", "")
            if self.write_files:
                old_cover_bytes = read_raw_cover_bytes(fp) if fp else None
                undo_files.append({
                    "song_id": task["id"],
                    "file_path": fp,
                    "old_title": task["old_title"],
                    "old_artist": task["old_artist"],
                    "old_album": task["old_album"],
                    "old_year": task["old_year"],
                    "old_genre": task["old_genre"],
                    "old_cover_path": task["old_cover_path"],
                    "old_track_number": task["old_track_number"],
                    "old_disc_number": task["old_disc_number"],
                    "old_cover_bytes": old_cover_bytes,
                })
                ok, reason = write_full_metadata_to_file(
                    file_path=fp,
                    title=task["title"],
                    artist=task["artist"],
                    album=task["album"],
                    album_artist=self.album_artist,
                    year=self.year,
                    genre=self.genre,
                    track_number=task["track_number"],
                    total_tracks=self.total_tracks,
                    disc_number=task["disc_number"],
                    total_discs=self.total_discs,
                    cover_data=self.cover_bytes,
                    clear_cover=self.clear_cover,
                )
                if ok:
                    ok_count += 1
                elif reason == "missing":
                    missing_files.append(fp)
                else:
                    failed_files.append(fp)
            else:
                ok_count += 1

            self.signals.progress.emit(idx + 1, total)

        self.signals.finished.emit({
            "ok_count": ok_count,
            "failed_files": failed_files,
            "missing_files": missing_files,
            "undo_files": undo_files,
        })


# =====================================================================
# 5. Ana Ortak Modal: EditDetailsDialog
# =====================================================================
class EditDetailsDialog(QDialog):
    """Spotify 'Ayrıntıları düzenle' tarzında Albüm & Çalma Listesi ortak düzenleme penceresi."""

    saved = Signal(dict)  # Kayıt payload'u MainWindow'a gider

    def __init__(self, mode: str, db, payload: Dict[str, Any],
                 accent_color: Optional[QColor] = None, parent=None):
        super().__init__(parent)
        self.mode = mode  # "album" veya "playlist"
        self.db = db
        self.payload = payload
        self._accent = QColor(accent_color) if accent_color else QColor("#1ED760")
        self._accent_anim: Optional[QVariantAnimation] = None
        self._backdrop: Optional[QWidget] = None
        self._blur_target: Optional[QWidget] = None

        # Kapak durumu
        self._original_cover_path: Optional[str] = payload.get("cover_path") or None
        self._current_cover_path: Optional[str] = self._original_cover_path
        self._cover_removed: bool = False
        self._songs: List[Dict[str, Any]] = list(payload.get("songs") or [])
        self._initial_state: Dict[str, Any] = {}

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)

        parent_w = parent.width() if parent else 900
        self._narrow = (parent_w < 640)
        dlg_w = min(560, max(360, parent_w - 40)) if self._narrow else 560
        self.setFixedWidth(dlg_w)

        self._build_ui()
        self._load_initial_values()
        self._setup_shortcuts()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)

        self.card = QFrame(self)
        self.card.setObjectName("editDetailsCard")
        self.card.setStyleSheet("""
            QFrame#editDetailsCard {
                background-color: #1B1B1F;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 16px;
            }
            QLabel { background: transparent; }
        """)
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 14)
        shadow.setColor(QColor(0, 0, 0, 180))
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(16)

        # 1. Başlık Satırı
        hdr = QHBoxLayout()
        lbl_title = QLabel(t("edit_details_title", "Ayrıntıları düzenle"), self.card)
        lbl_title.setStyleSheet("font-size: 20px; font-weight: 800; color: #FFFFFF;")
        hdr.addWidget(lbl_title)
        hdr.addStretch()

        self.btn_close = QPushButton(self.card)
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setIcon(IconRenderer.get_icon("close", 15, "#A1A1AA"))
        self.btn_close.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 16px; }"
            "QPushButton:hover { background: rgba(255, 255, 255, 0.10); }"
        )
        self.btn_close.clicked.connect(self._request_close)
        hdr.addWidget(self.btn_close)
        card_layout.addLayout(hdr)

        # 2. Kaydırılabilir İçerik (İki Sütun / Dar Ekranda Tek Sütun)
        scroll = QScrollArea(self.card)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        body_w = QWidget()
        body_w.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body_w)
        body_layout.setContentsMargins(0, 0, 2, 0)
        body_layout.setSpacing(14)

        if self._narrow:
            top_layout = QVBoxLayout()
        else:
            top_layout = QHBoxLayout()
        top_layout.setSpacing(18)

        # Sol: 180x180 Kapak
        self.cover_box = SpotifyCoverBox(body_w)
        self.cover_box.choose_requested.connect(self._pick_cover_file)
        self.cover_box.remove_requested.connect(self._remove_cover)
        self.cover_box.revert_requested.connect(self._revert_cover)
        self.cover_box.file_dropped.connect(self._open_crop_from_path)
        top_layout.addWidget(self.cover_box, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        # Sağ: Alanlar
        fields_col = QVBoxLayout()
        fields_col.setSpacing(10)

        if self.mode == "playlist":
            self.inp_name = FloatingLineEdit(t("playlist_name_label", "Ad"), max_length=100, show_counter=True, parent=body_w)
            self.inp_name.textChanged.connect(self._on_any_field_changed)
            fields_col.addWidget(self.inp_name)

            self.inp_desc = FloatingTextEdit(
                t("playlist_desc_label", "Açıklama"),
                placeholder=t("playlist_desc_placeholder", "Açıklama ekle"),
                max_length=300,
                height=112,
                parent=body_w,
            )
            self.inp_desc.textChanged.connect(self._on_any_field_changed)
            fields_col.addWidget(self.inp_desc)
        else:
            self.inp_album = FloatingLineEdit(t("album_name_label", "Albüm adı"), max_length=140, parent=body_w)
            self.inp_album.textChanged.connect(self._on_any_field_changed)
            fields_col.addWidget(self.inp_album)

            self.inp_artist = FloatingLineEdit(t("album_artist_label", "Albüm sanatçısı"), max_length=140, parent=body_w)
            self.inp_artist.textChanged.connect(self._on_any_field_changed)
            fields_col.addWidget(self.inp_artist)

            row_yg = QHBoxLayout()
            row_yg.setSpacing(10)
            self.inp_year = FloatingLineEdit(t("year_label", "Yıl"), max_length=4, parent=body_w)
            self.inp_year.set_validator(QIntValidator(0, 9999, self))
            self.inp_year.textChanged.connect(self._on_any_field_changed)
            row_yg.addWidget(self.inp_year, stretch=1)

            self.inp_genre = FloatingLineEdit(t("genre_label", "Tür"), max_length=60, parent=body_w)
            self.inp_genre.set_completer(self.db.get_distinct_genres())
            self.inp_genre.textChanged.connect(self._on_any_field_changed)
            row_yg.addWidget(self.inp_genre, stretch=2)
            fields_col.addLayout(row_yg)

        top_layout.addLayout(fields_col, stretch=1)
        body_layout.addLayout(top_layout)

        # Albüme özel ek alanlar + Parçalar daraltılabilir bölüm
        if self.mode == "album":
            row_dt = QHBoxLayout()
            row_dt.setSpacing(10)
            self.inp_disc_count = FloatingLineEdit(t("disc_count_label", "Disk sayısı"), max_length=2, parent=body_w)
            self.inp_disc_count.set_validator(QIntValidator(0, 99, self))
            self.inp_disc_count.textChanged.connect(self._on_any_field_changed)
            row_dt.addWidget(self.inp_disc_count)

            self.inp_track_count = FloatingLineEdit(t("track_count_label", "Toplam parça"), max_length=3, parent=body_w)
            self.inp_track_count.set_validator(QIntValidator(0, 999, self))
            self.inp_track_count.textChanged.connect(self._on_any_field_changed)
            row_dt.addWidget(self.inp_track_count)
            body_layout.addLayout(row_dt)

            self.inp_notes = FloatingTextEdit(
                t("notes_label", "Açıklama / Not"),
                placeholder=t("playlist_desc_placeholder", "Açıklama ekle"),
                max_length=300,
                height=72,
                parent=body_w,
            )
            self.inp_notes.textChanged.connect(self._on_any_field_changed)
            body_layout.addWidget(self.inp_notes)

            # Daraltılabilir Parçalar Bölümü
            self.btn_toggle_tracks = QPushButton(f"▸  {t('tracks_section', 'Parçalar')} ({len(self._songs)})", body_w)
            self.btn_toggle_tracks.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_toggle_tracks.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.05); color: #E4E4E7; border: 1px solid rgba(255,255,255,0.08); "
                "border-radius: 8px; padding: 8px 12px; font-size: 12.5px; font-weight: 700; text-align: left; }"
                "QPushButton:hover { background: rgba(255,255,255,0.09); }"
            )
            self.btn_toggle_tracks.clicked.connect(self._toggle_tracks_section)
            body_layout.addWidget(self.btn_toggle_tracks)

            self.tracks_table = QTableWidget(len(self._songs), 3, body_w)
            self.tracks_table.setHorizontalHeaderLabels([
                t("col_track_no", "#"),
                t("col_title", "Başlık"),
                t("col_artist", "Sanatçı"),
            ])
            self.tracks_table.verticalHeader().setVisible(False)
            self.tracks_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            self.tracks_table.setColumnWidth(0, 38)
            self.tracks_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            self.tracks_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            self.tracks_table.setDragEnabled(True)
            self.tracks_table.setAcceptDrops(True)
            self.tracks_table.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
            self.tracks_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.tracks_table.setFixedHeight(min(180, max(90, len(self._songs) * 32 + 32)))
            self.tracks_table.setStyleSheet("""
                QTableWidget {
                    background-color: #232328;
                    border: 1px solid rgba(255, 255, 255, 0.08);
                    border-radius: 8px;
                    color: #FFFFFF;
                    font-size: 12px;
                    gridline-color: rgba(255, 255, 255, 0.05);
                }
                QHeaderView::section {
                    background-color: #1F1F24;
                    color: #A1A1AA;
                    border: none;
                    padding: 6px;
                    font-size: 11px;
                    font-weight: 700;
                }
            """)
            self.tracks_table.itemChanged.connect(lambda _: self._on_any_field_changed())
            self.tracks_table.hide()
            body_layout.addWidget(self.tracks_table)

            # Anahtarlar: Tüm parçalara uygula & Etiketleri dosyalara da yaz
            self.chk_apply_all = ModernToggle(checked=True, parent=body_w)
            self.chk_write_files = ModernToggle(checked=True, parent=body_w)
            self.chk_apply_all.toggled.connect(lambda _: self._on_any_field_changed())
            self.chk_write_files.toggled.connect(lambda _: self._on_any_field_changed())

            for lbl_txt, tog in [
                (t("apply_all_tracks", "Albüm bilgilerini tüm parçalara uygula"), self.chk_apply_all),
                (t("write_tags_files", "Etiketleri dosyalara da yaz"), self.chk_write_files),
            ]:
                r = QHBoxLayout()
                l = QLabel(lbl_txt, body_w)
                l.setStyleSheet("color: #D4D4D8; font-size: 12.5px; font-weight: 500;")
                r.addWidget(l)
                r.addStretch()
                r.addWidget(tog)
                body_layout.addLayout(r)

        scroll.setWidget(body_w)
        scroll.setMaximumHeight(460)
        card_layout.addWidget(scroll)

        # 3. Alt Çubuk: Sıfırla | Vazgeç | Kaydet
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.btn_reset = QPushButton(t("reset_changes", "Değişiklikleri sıfırla"), self.card)
        self.btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #9A9AA3; font-size: 12px; font-weight: 600; }"
            "QPushButton:hover { color: #FFFFFF; }"
        )
        self.btn_reset.clicked.connect(self._reset_changes)
        footer.addWidget(self.btn_reset)
        footer.addStretch()

        self.btn_cancel = QPushButton(t("cancel", "Vazgeç"), self.card)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background: transparent; color: #E4E4E7; border: 1px solid rgba(255,255,255,0.16); "
            "border-radius: 20px; padding: 9px 20px; font-size: 13px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(255,255,255,0.08); }"
        )
        self.btn_cancel.clicked.connect(self._request_close)
        footer.addWidget(self.btn_cancel)

        self.btn_save = QPushButton(t("save", "Kaydet"), self.card)
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.setEnabled(False)
        self.btn_save.clicked.connect(self._on_save_clicked)
        footer.addWidget(self.btn_save)
        card_layout.addLayout(footer)

        outer.addWidget(self.card)
        self._apply_accent_widgets(self._accent)
        self._setup_tab_order()

    def _setup_tab_order(self):
        if self.mode == "playlist":
            self.setTabOrder(self.cover_box, self.inp_name.edit)
            self.setTabOrder(self.inp_name.edit, self.inp_desc.edit)
            self.setTabOrder(self.inp_desc.edit, self.btn_save)
        else:
            self.setTabOrder(self.cover_box, self.inp_album.edit)
            self.setTabOrder(self.inp_album.edit, self.inp_artist.edit)
            self.setTabOrder(self.inp_artist.edit, self.inp_year.edit)
            self.setTabOrder(self.inp_year.edit, self.inp_genre.edit)
            self.setTabOrder(self.inp_genre.edit, self.inp_disc_count.edit)
            self.setTabOrder(self.inp_disc_count.edit, self.inp_track_count.edit)
            self.setTabOrder(self.inp_track_count.edit, self.inp_notes.edit)
            self.setTabOrder(self.inp_notes.edit, self.btn_save)

    def _setup_shortcuts(self):
        sc_paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        sc_paste.activated.connect(self._paste_cover_from_clipboard)
        sc_save = QShortcut(QKeySequence("Ctrl+Return"), self)
        sc_save.activated.connect(self._on_save_clicked)
        sc_save2 = QShortcut(QKeySequence("Ctrl+Enter"), self)
        sc_save2.activated.connect(self._on_save_clicked)

    # -----------------------------------------------------------------
    # Yükleme & Durum Yönetimi
    # -----------------------------------------------------------------
    def _load_initial_values(self):
        if self.mode == "playlist":
            name = self.payload.get("name", "")
            desc = self.payload.get("description", "")
            self.inp_name.setText(name)
            self.inp_desc.setPlainText(desc)
            self._initial_state = {
                "name": name,
                "description": desc,
                "cover_path": self._original_cover_path,
                "cover_removed": False,
            }
        else:
            album_name = self.payload.get("album_name", "")
            artist_name = self.payload.get("artist_name", "")
            notes_info = self.db.get_album_notes(album_name) if album_name else {}
            first_song = self._songs[0] if self._songs else {}
            year = (first_song.get("year") or "").strip()
            genre = (first_song.get("genre") or "").strip()
            disc_count = str(notes_info.get("disc_count") or "") if notes_info.get("disc_count") else ""
            track_count = str(notes_info.get("track_count") or len(self._songs) or "")
            notes = notes_info.get("notes") or ""
            eff_artist = notes_info.get("album_artist") or artist_name

            self.inp_album.setText(album_name)
            self.inp_artist.setText(eff_artist)
            self.inp_year.setText(year)
            self.inp_genre.setText(genre)
            self.inp_disc_count.setText(disc_count)
            self.inp_track_count.setText(track_count)
            self.inp_notes.setPlainText(notes)
            self._populate_tracks_table()

            self._initial_state = {
                "album_name": album_name,
                "artist_name": eff_artist,
                "year": year,
                "genre": genre,
                "disc_count": disc_count,
                "track_count": track_count,
                "notes": notes,
                "cover_path": self._original_cover_path,
                "cover_removed": False,
                "tracks": [(s["id"], s.get("title", ""), s.get("artist", "")) for s in self._songs],
            }

        self._refresh_cover_preview()
        self._update_save_enabled()

    def _populate_tracks_table(self):
        self.tracks_table.blockSignals(True)
        self.tracks_table.setRowCount(len(self._songs))
        for r, s in enumerate(self._songs):
            no_item = QTableWidgetItem(str(s.get("track_number") or (r + 1)))
            no_item.setFlags(no_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            no_item.setData(Qt.ItemDataRole.UserRole, s["id"])
            title_item = QTableWidgetItem(s.get("title", ""))
            art_item = QTableWidgetItem(s.get("artist", ""))
            self.tracks_table.setItem(r, 0, no_item)
            self.tracks_table.setItem(r, 1, title_item)
            self.tracks_table.setItem(r, 2, art_item)
        self.tracks_table.blockSignals(False)

    def _toggle_tracks_section(self):
        vis = not self.tracks_table.isVisible()
        self.tracks_table.setVisible(vis)
        arrow = "▾" if vis else "▸"
        self.btn_toggle_tracks.setText(f"{arrow}  {t('tracks_section', 'Parçalar')} ({len(self._songs)})")
        self.adjustSize()

    # -----------------------------------------------------------------
    # Kapak İşlemleri + 400ms Canlı Vurgu Geçişi
    # -----------------------------------------------------------------
    def _refresh_cover_preview(self):
        title = self.payload.get("name") or self.payload.get("album_name") or "Pikap"
        sub = self.payload.get("artist_name") or ""
        if not self._cover_removed and self._current_cover_path and Path(self._current_cover_path).exists():
            pix = QPixmap(self._current_cover_path)
            if not pix.isNull():
                self.cover_box.setPixmap(crop_to_square(pix, 180))
            else:
                self.cover_box.setPixmap(get_fallback_cover_pixmap(title, sub, 180))
        else:
            self.cover_box.setPixmap(get_fallback_cover_pixmap(title, sub, 180))

        has_cover = bool(not self._cover_removed and self._current_cover_path)
        changed_cover = (self._current_cover_path != self._original_cover_path) or self._cover_removed
        self.cover_box.set_menu_capabilities(can_remove=has_cover, can_revert=changed_cover)

    def _animate_accent_to(self, target_color: QColor):
        if self._accent_anim:
            self._accent_anim.stop()
        start = QColor(self._accent)
        anim = QVariantAnimation(self)
        anim.setDuration(400)
        anim.setStartValue(start)
        anim.setEndValue(target_color)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(lambda c: self._apply_accent_widgets(c))
        self._accent_anim = anim
        anim.start()

    def _apply_accent_widgets(self, color: QColor):
        self._accent = color
        self.cover_box.set_accent_color(color)
        if self.mode == "playlist":
            self.inp_name.set_accent_color(color)
            self.inp_desc.set_accent_color(color)
        else:
            for w in (self.inp_album, self.inp_artist, self.inp_year, self.inp_genre,
                      self.inp_disc_count, self.inp_track_count, self.inp_notes):
                w.set_accent_color(color)
        self.btn_save.setStyleSheet(
            f"QPushButton {{ background-color: {color.name()}; color: #0E0E10; border: none; "
            f"border-radius: 20px; padding: 9px 26px; font-size: 13px; font-weight: 700; }}"
            f"QPushButton:disabled {{ background-color: rgba(255,255,255,0.12); color: rgba(255,255,255,0.35); }}"
        )

    def _pick_cover_file(self):
        f, _ = QFileDialog.getOpenFileName(
            self, t("choose_photo", "Fotoğraf seç"), "", "Resim Dosyaları (*.png *.jpg *.jpeg *.webp)"
        )
        if f:
            self._open_crop_from_path(f)

    def _open_crop_from_path(self, file_path: str):
        img = QImage(file_path)
        if img.isNull():
            return
        self._launch_crop_dialog(img)

    def _paste_cover_from_clipboard(self):
        cb = QApplication.clipboard()
        img = cb.image()
        if not img.isNull():
            self._launch_crop_dialog(img)

    def _launch_crop_dialog(self, img: QImage):
        dlg = CoverCropDialog(img, self.db.covers_dir, self._accent, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.output_path:
            self._current_cover_path = dlg.output_path
            self._cover_removed = False
            self._refresh_cover_preview()
            dom = extract_dominant_color(dlg.output_path)
            self._animate_accent_to(dom)
            self._on_any_field_changed()

    def _remove_cover(self):
        self._cover_removed = True
        self._current_cover_path = None
        self._refresh_cover_preview()
        self._on_any_field_changed()

    def _revert_cover(self):
        self._cover_removed = False
        self._current_cover_path = self._original_cover_path
        self._refresh_cover_preview()
        if self._original_cover_path:
            self._animate_accent_to(extract_dominant_color(self._original_cover_path))
        self._on_any_field_changed()

    # -----------------------------------------------------------------
    # Doğrulama & Değişiklik Takibi
    # -----------------------------------------------------------------
    def _validate_all(self) -> bool:
        ok = True
        if self.mode == "playlist":
            name = clean_field_text(self.inp_name.text())
            if not name:
                self.inp_name.set_error(t("name_required", "Ad alanı boş bırakılamaz."))
                ok = False
            else:
                self.inp_name.set_error("")
        else:
            alb = clean_field_text(self.inp_album.text())
            if not alb:
                self.inp_album.set_error(t("name_required", "Ad alanı boş bırakılamaz."))
                ok = False
            else:
                self.inp_album.set_error("")

            yr_str = clean_field_text(self.inp_year.text())
            max_yr = datetime.datetime.now().year
            if yr_str:
                if not (yr_str.isdigit() and len(yr_str) == 4 and 1900 <= int(yr_str) <= max_yr):
                    self.inp_year.set_error(t("year_invalid", f"Yıl 1900–{max_yr} arası 4 haneli olmalı.", max_year=max_yr))
                    ok = False
                else:
                    self.inp_year.set_error("")
            else:
                self.inp_year.set_error("")
        return ok

    def has_unsaved_changes(self) -> bool:
        if not self._initial_state:
            return False
        if (self._current_cover_path != self._initial_state["cover_path"]) or self._cover_removed:
            return True
        if self.mode == "playlist":
            return (
                self.inp_name.text() != self._initial_state["name"]
                or self.inp_desc.toPlainText() != self._initial_state["description"]
            )
        cur_tracks = []
        for r in range(self.tracks_table.rowCount()):
            sid = self.tracks_table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            tt = self.tracks_table.item(r, 1).text()
            ar = self.tracks_table.item(r, 2).text()
            cur_tracks.append((sid, tt, ar))
        return (
            self.inp_album.text() != self._initial_state["album_name"]
            or self.inp_artist.text() != self._initial_state["artist_name"]
            or self.inp_year.text() != self._initial_state["year"]
            or self.inp_genre.text() != self._initial_state["genre"]
            or self.inp_disc_count.text() != self._initial_state["disc_count"]
            or self.inp_track_count.text() != self._initial_state["track_count"]
            or self.inp_notes.toPlainText() != self._initial_state["notes"]
            or cur_tracks != self._initial_state["tracks"]
        )

    def _on_any_field_changed(self, *_):
        self._update_save_enabled()

    def _update_save_enabled(self):
        valid = self._validate_all()
        dirty = self.has_unsaved_changes()
        self.btn_save.setEnabled(valid and dirty)

    def _reset_changes(self):
        self._cover_removed = False
        self._current_cover_path = self._original_cover_path
        self._load_initial_values()

    # -----------------------------------------------------------------
    # Açılış Animasyonu & Karartılmış Arka Plan
    # -----------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        p = self.parentWidget()
        if p:
            if not self._backdrop:
                self._backdrop = QWidget(p)
                self._backdrop.setGeometry(p.rect())
                self._backdrop.setStyleSheet("background-color: rgba(0, 0, 0, 0.60);")
                self._backdrop.installEventFilter(self)
                self._backdrop.show()
                self._backdrop.raise_()
                cw = p.centralWidget() if hasattr(p, "centralWidget") else None
                if cw:
                    blur = QGraphicsBlurEffect(cw)
                    blur.setBlurRadius(5.0)
                    cw.setGraphicsEffect(blur)
                    self._blur_target = cw
            # Ortala
            geo = p.geometry()
            self.adjustSize()
            self.move(
                geo.x() + (geo.width() - self.width()) // 2,
                geo.y() + (geo.height() - self.height()) // 2,
            )

        # 180ms solma + %96 -> %100 ölçek animasyonu
        eff = QGraphicsOpacityEffect(self.card)
        self.card.setGraphicsEffect(eff)
        eff.setOpacity(0.0)
        fade = QPropertyAnimation(eff, b"opacity", self)
        fade.setDuration(180)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutQuad)

        end_geo = self.geometry()
        start_geo = QRect(
            end_geo.x() + int(end_geo.width() * 0.02),
            end_geo.y() + int(end_geo.height() * 0.02),
            int(end_geo.width() * 0.96),
            int(end_geo.height() * 0.96),
        )
        scale_anim = QPropertyAnimation(self, b"geometry", self)
        scale_anim.setDuration(180)
        scale_anim.setStartValue(start_geo)
        scale_anim.setEndValue(end_geo)
        scale_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        grp = QParallelAnimationGroup(self)
        grp.addAnimation(fade)
        grp.addAnimation(scale_anim)
        grp.finished.connect(self._restore_card_shadow)
        self._open_anim = grp
        grp.start()

    def _restore_card_shadow(self):
        shadow = QGraphicsDropShadowEffect(self.card)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 14)
        shadow.setColor(QColor(0, 0, 0, 180))
        self.card.setGraphicsEffect(shadow)

    def _cleanup_backdrop(self):
        if self._blur_target:
            self._blur_target.setGraphicsEffect(None)
            self._blur_target = None
        if self._backdrop:
            self._backdrop.hide()
            self._backdrop.deleteLater()
            self._backdrop = None

    def eventFilter(self, obj, event):
        if obj is self._backdrop and event.type() == QEvent.Type.MouseButtonPress:
            self._request_close()
            return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._request_close()
            return
        super().keyPressEvent(event)

    def _request_close(self):
        if self.has_unsaved_changes():
            res = QMessageBox.question(
                self,
                t("discard_title", "Kaydedilmemiş değişiklikler"),
                t("discard_msg", "Kaydedilmemiş değişiklikler silinsin mi?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        self._cleanup_backdrop()
        self.reject()

    def closeEvent(self, event):
        self._cleanup_backdrop()
        super().closeEvent(event)

    # -----------------------------------------------------------------
    # Kaydet
    # -----------------------------------------------------------------
    def _on_save_clicked(self):
        if not self.btn_save.isEnabled() or not self._validate_all():
            return

        if self.mode == "playlist":
            data = {
                "mode": "playlist",
                "playlist_id": self.payload["playlist_id"],
                "old_name": self._initial_state["name"],
                "old_description": self._initial_state["description"],
                "old_cover_path": self._initial_state["cover_path"],
                "name": clean_field_text(self.inp_name.text()),
                "description": clean_field_text(self.inp_desc.toPlainText()),
                "cover_path": "" if self._cover_removed else self._current_cover_path,
                "cover_removed": self._cover_removed,
            }
            self._cleanup_backdrop()
            self.saved.emit(data)
            self.accept()
            return

        new_album = clean_field_text(self.inp_album.text())
        old_album = self._initial_state["album_name"]
        if new_album.lower() != old_album.lower() and self.db.album_exists(new_album, exclude_album=old_album):
            ans = QMessageBox.question(
                self,
                t("merge_album_title", "Albümleri Birleştir"),
                t("merge_album_msg", f"'{new_album}' adlı bir albüm zaten var. Bu albümle birleştirilsin mi?", name=new_album),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        edited_tracks = []
        song_map = {s["id"]: s for s in self._songs}
        for r in range(self.tracks_table.rowCount()):
            sid = self.tracks_table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            orig = song_map.get(sid, {})
            edited_tracks.append({
                "id": sid,
                "file_path": orig.get("file_path", ""),
                "title": clean_field_text(self.tracks_table.item(r, 1).text()) or orig.get("title", ""),
                "artist": clean_field_text(self.tracks_table.item(r, 2).text()),
                "track_number": r + 1,
                "disc_number": orig.get("disc_number") or 1,
                "old_title": orig.get("title", ""),
                "old_artist": orig.get("artist", ""),
                "old_album": orig.get("album", ""),
                "old_year": orig.get("year", ""),
                "old_genre": orig.get("genre", ""),
                "old_cover_path": orig.get("cover_path"),
                "old_track_number": orig.get("track_number") or 0,
                "old_disc_number": orig.get("disc_number") or 0,
            })

        data = {
            "mode": "album",
            "old_album": old_album,
            "album_name": new_album,
            "album_artist": clean_field_text(self.inp_artist.text()),
            "year": clean_field_text(self.inp_year.text()),
            "genre": clean_field_text(self.inp_genre.text()),
            "disc_count": int(self.inp_disc_count.text() or 0),
            "track_count": int(self.inp_track_count.text() or len(edited_tracks)),
            "notes": clean_field_text(self.inp_notes.toPlainText()),
            "cover_path": None if self._cover_removed else self._current_cover_path,
            "cover_removed": self._cover_removed,
            "apply_all_tracks": self.chk_apply_all.isChecked(),
            "write_files": self.chk_write_files.isChecked(),
            "tracks": edited_tracks,
            "old_notes": self._initial_state["notes"],
            "old_album_artist": self._initial_state["artist_name"],
            "old_disc_count": int(self._initial_state["disc_count"] or 0),
            "old_track_count": int(self._initial_state["track_count"] or 0),
        }
        self._cleanup_backdrop()
        self.saved.emit(data)
        self.accept()
