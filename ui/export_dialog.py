"""
Pikap - USB / Harici Klasöre Dışa Aktarma Diyaloğu
Kitaplıktaki şarkıları veya seçilenleri USB belleğe / klasöre kopyalar.
"""

import os
import shutil
from pathlib import Path
from typing import List, Dict, Any

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QProgressBar, QMessageBox, QRadioButton, QButtonGroup
)
from PySide6.QtCore import Qt, QThread, Signal

from ui.icons import IconRenderer


class ExportWorker(QThread):
    progress = Signal(int, int, str)
    finished = Signal(int, int)

    def __init__(self, songs: List[Dict[str, Any]], target_dir: str, parent=None):
        super().__init__(parent)
        self.songs = songs
        self.target_dir = target_dir
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        total = len(self.songs)
        success = 0
        failed = 0

        for i, song in enumerate(self.songs):
            if self._is_cancelled:
                break
            src = song.get("file_path", "")
            title = song.get("title", "Şarkı")
            self.progress.emit(i + 1, total, title)

            if not src or not os.path.exists(src):
                failed += 1
                continue

            try:
                dest = os.path.join(self.target_dir, os.path.basename(src))
                shutil.copy2(src, dest)
                success += 1
            except Exception:
                failed += 1

        self.finished.emit(success, failed)


class ExportDialog(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("USB / Telefona Dışa Aktar")
        self.setFixedSize(520, 360)
        self.setModal(True)
        self._worker = None
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet("""
            QDialog { background: #141416; }
            QLabel { color: #F5F5F7; }
            QPushButton { 
                background: #232328; border: none; border-radius: 8px;
                color: #F5F5F7; padding: 8px 16px; font-size: 13px;
            }
            QPushButton:hover { background: #2E2E34; }
            QPushButton#actionBtn { background: #FF4D5E; }
            QPushButton#actionBtn:hover { background: #FF6670; }
            QRadioButton { color: #F5F5F7; font-size: 13px; spacing: 8px; }
            QProgressBar {
                background: #1B1B1F; border: none; border-radius: 4px;
                text-align: center; color: #FFFFFF; font-size: 11px;
            }
            QProgressBar::chunk { background: #FF4D5E; border-radius: 4px; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        hdr = QHBoxLayout()
        ico = QLabel()
        ico.setPixmap(IconRenderer.get_pixmap("library", 22, "#FF4D5E"))
        hdr.addWidget(ico)

        title = QLabel("USB / Klasöre Aktar")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #F5F5F7;")
        hdr.addWidget(title)
        hdr.addStretch()
        layout.addLayout(hdr)

        self.rb_all = QRadioButton("Tüm Kitaplığı Aktar")
        self.rb_favs = QRadioButton("Sadece Favorileri Aktar")
        self.rb_all.setChecked(True)

        self.bg = QButtonGroup(self)
        self.bg.addButton(self.rb_all)
        self.bg.addButton(self.rb_favs)

        layout.addWidget(self.rb_all)
        layout.addWidget(self.rb_favs)

        dir_box = QHBoxLayout()
        self.lbl_path = QLabel("Hedef klasör seçilmedi")
        self.lbl_path.setStyleSheet("color: #A1A1AA; font-size: 12px; background: #1B1B1F; border-radius: 6px; padding: 8px;")
        dir_box.addWidget(self.lbl_path, stretch=1)

        self.btn_browse = QPushButton("Klasör Seç…")
        self.btn_browse.clicked.connect(self._choose_folder)
        dir_box.addWidget(self.btn_browse)
        layout.addLayout(dir_box)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(12)
        layout.addWidget(self.progress_bar)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #A1A1AA; font-size: 12px;")
        layout.addWidget(self.status_lbl)

        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_export = QPushButton("Aktarmayı Başlat")
        self.btn_export.setObjectName("actionBtn")
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._start_export)
        btn_row.addWidget(self.btn_export)

        self.btn_close = QPushButton("Kapat")
        self.btn_close.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_close)

        layout.addLayout(btn_row)

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Hedef Klasör veya USB Seç", str(Path.home()))
        if folder:
            self._target_dir = folder
            self.lbl_path.setText(folder)
            self.btn_export.setEnabled(True)

    def _start_export(self):
        if not hasattr(self, "_target_dir") or not os.path.exists(self._target_dir):
            return

        if self.rb_favs.isChecked():
            songs = self.db.get_songs(favorites_only=True)
        else:
            songs = self.db.get_songs()

        if not songs:
            QMessageBox.warning(self, "Uyarı", "Dışa aktarılacak şarkı bulunamadı.")
            return

        self.btn_export.setEnabled(False)
        self.btn_browse.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(songs))
        self.progress_bar.setValue(0)

        self._worker = ExportWorker(songs, self._target_dir, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_progress(self, current: int, total: int, title: str):
        self.progress_bar.setValue(current)
        self.status_lbl.setText(f"Aktarılıyor ({current}/{total}): {title[:30]}…")

    def _on_finished(self, success: int, failed: int):
        self.status_lbl.setText(f"Tamamlandı! {success} şarkı aktarıldı, {failed} hata.")
        QMessageBox.information(
            self,
            "Aktarma Tamamlandı",
            f"Toplam {success} şarkı hedef klasöre başarıyla kopyalandı."
        )
        self.accept()
